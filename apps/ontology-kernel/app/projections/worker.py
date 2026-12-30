"""Sample projection worker. Live ITSM sync stays out of this slice."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app.adapters.sample.history import list_closed_incidents, list_knowledge
from app.governance import ConnectionFactory, _transaction
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.projections.embedder import Embedder
from app.projections.filters import (
    eligible_closed_incident, eligible_knowledge, incident_text, knowledge_text, redact,
)
from app.runtime.registry import load_active_registry

SPECS = {
    "itsm.closed_incident": "closed",
    "itsm.knowledge": "knowledge",
}
MAX_AGE_SECONDS = 600


class ProjectionWorker:
    def __init__(self, connect: ConnectionFactory, principal: IdentityPrincipal, embedder: Embedder) -> None:
        self.connect = connect
        self.principal = principal
        self.embedder = embedder

    def status(self, spec_key: str) -> dict[str, Any]:
        self.principal.require_engineer()
        spec_key = _spec(spec_key)
        with _transaction(self.connect) as conn:
            _require_tables(conn)
            job = conn.execute("""
                SELECT last_success_batch_id, last_status, last_error, updated_at
                FROM projection_job WHERE spec_key = %s AND environment = 'sample'
            """, (spec_key,)).fetchone()
            running = conn.execute("""
                SELECT id, started_at FROM projection_batch
                WHERE spec_key = %s AND environment = 'sample' AND status = 'running'
            """, (spec_key,)).fetchone()
        return {
            "specKey": spec_key,
            "environment": "sample",
            "status": "running" if running else (job[1] if job else "idle"),
            "lastSuccessBatchId": str(job[0]) if job and job[0] else None,
            "lastError": job[2] if job else None,
            "updatedAt": job[3].isoformat() if job and job[3] else None,
            "runningBatchId": str(running[0]) if running else None,
        }

    def sync(self, spec_key: str) -> dict[str, Any]:
        self.principal.require_engineer()
        spec_key = _spec(spec_key)
        if getattr(self.embedder, "model_name", "") == "unavailable":
            raise GovernanceProblem("dependency_unavailable", "Embedding 网关尚未配置")
        trace_id = str(uuid4())
        with _transaction(self.connect) as conn:
            _require_tables(conn)
            registry = load_active_registry(conn)
            conn.execute("""
                UPDATE projection_batch
                SET status = 'failed', error_reason = 'stale running batch', finished_at = now()
                WHERE spec_key = %s AND environment = 'sample' AND status = 'running'
                  AND started_at < now() - interval '2 minutes'
            """, (spec_key,))
            batch_id = uuid4()
            try:
                conn.execute("""
                    INSERT INTO projection_batch (
                      id, spec_key, release_set_id, environment, model_name, dimensions, status, trace_id
                    ) VALUES (%s, %s, %s, 'sample', %s, %s, 'running', %s)
                """, (
                    batch_id, spec_key, UUID(registry["releaseSetId"]),
                    self.embedder.model_name, max(self.embedder.dimensions, 1), trace_id,
                ))
            except UniqueViolation as exc:
                raise GovernanceProblem("draft_conflict", "该规格已有同步任务在运行") from exc
        try:
            docs = _collect(spec_key)
            texts = [item["text"] for item in docs]
            vectors = self.embedder.embed(texts) if texts else []
            if texts and (len(vectors) != len(texts) or any(len(item) != len(vectors[0]) for item in vectors)):
                raise GovernanceProblem("dependency_unavailable", "Embedding 返回条数或维度异常")
            dimensions = len(vectors[0]) if vectors else self.embedder.dimensions
            with _transaction(self.connect) as conn:
                previous = conn.execute("""
                    SELECT last_success_batch_id FROM projection_job
                    WHERE spec_key = %s AND environment = 'sample'
                """, (spec_key,)).fetchone()
                for item, vector in zip(docs, vectors, strict=True):
                    conn.execute("""
                        INSERT INTO vector_doc (
                          batch_id, spec_key, object_type, business_key, text, payload,
                          embedding, withdrawn, source_updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, false, %s)
                    """, (
                        batch_id, spec_key, item["objectType"], item["businessKey"], item["text"],
                        Jsonb(item["payload"]), vector, item.get("sourceUpdatedAt"),
                    ))
                kept = {item["businessKey"] for item in docs}
                if previous and previous[0]:
                    old_keys = [
                        row[0] for row in conn.execute(
                            "SELECT business_key FROM vector_doc WHERE batch_id = %s AND NOT withdrawn",
                            (previous[0],),
                        )
                    ]
                    for key in old_keys:
                        if key not in kept:
                            conn.execute(
                                "UPDATE vector_doc SET withdrawn = true WHERE business_key = %s AND spec_key = %s",
                                (key, spec_key),
                            )
                conn.execute("""
                    UPDATE projection_batch
                    SET status = 'success', dimensions = %s, finished_at = now(),
                        checkpoint = %s
                    WHERE id = %s
                """, (dimensions, Jsonb({"count": len(docs), "collectedAt": datetime.now(UTC).isoformat()}), batch_id))
                conn.execute("""
                    INSERT INTO projection_job (spec_key, environment, last_success_batch_id, last_status, last_error, updated_at)
                    VALUES (%s, 'sample', %s, 'success', NULL, now())
                    ON CONFLICT (spec_key, environment) DO UPDATE
                    SET last_success_batch_id = EXCLUDED.last_success_batch_id,
                        last_status = 'success', last_error = NULL, updated_at = now()
                """, (spec_key, batch_id))
        except Exception as exc:
            reason = str(exc) if not isinstance(exc, GovernanceProblem) else str(exc)
            with _transaction(self.connect) as conn:
                conn.execute("""
                    UPDATE projection_batch
                    SET status = 'failed', error_reason = %s, finished_at = now()
                    WHERE id = %s
                """, (reason[:240], batch_id))
                conn.execute("""
                    INSERT INTO projection_job (spec_key, environment, last_status, last_error, updated_at)
                    VALUES (%s, 'sample', 'failed', %s, now())
                    ON CONFLICT (spec_key, environment) DO UPDATE
                    SET last_status = 'failed', last_error = EXCLUDED.last_error, updated_at = now()
                """, (spec_key, reason[:240]))
            if isinstance(exc, GovernanceProblem):
                raise
            raise GovernanceProblem("dependency_unavailable", "投影同步失败，未推进检查点") from exc
        return {
            "specKey": spec_key,
            "batchId": str(batch_id),
            "status": "success",
            "environment": "sample",
            "count": len(docs),
            "traceId": trace_id,
            "releaseSetId": registry["releaseSetId"],
        }


def _spec(spec_key: str) -> str:
    if spec_key not in SPECS:
        raise GovernanceProblem("not_found", "未登记该投影规格")
    return spec_key


def _require_tables(conn) -> None:
    if conn.execute("SELECT to_regclass('public.projection_batch')").fetchone()[0] is None:
        raise GovernanceProblem("dependency_unavailable", "尚未配置投影存储")


def _collect(spec_key: str) -> list[dict[str, Any]]:
    if spec_key == "itsm.closed_incident":
        items = []
        for record in list_closed_incidents():
            if not eligible_closed_incident(record):
                continue
            items.append({
                "objectType": "Incident",
                "businessKey": record["ticketNo"],
                "text": incident_text(record),
                "payload": {
                    "ticketNo": record["ticketNo"],
                    "title": redact(str(record.get("title") or "")),
                    "resolution": redact(str(record.get("closeNotes") or "")),
                    "knowledgeId": record.get("knowledgeId"),
                    "closedAt": record.get("closedAt"),
                    "reporterCode": record.get("reporterCode"),
                    "rawStatus": record.get("rawStatus"),
                },
                "sourceUpdatedAt": record.get("closedAt"),
            })
        return items
    items = []
    for record in list_knowledge():
        if not eligible_knowledge(record):
            continue
        items.append({
            "objectType": "Knowledge",
            "businessKey": record["knowledgeId"],
            "text": knowledge_text(record),
            "payload": {
                "knowledgeId": record["knowledgeId"],
                "title": redact(str(record.get("title") or "")),
                "summary": redact(str(record.get("summary") or "")),
            },
            "sourceUpdatedAt": None,
        })
    return items
