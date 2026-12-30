"""Authorized similar search over successful sample projection batches."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.adapters.sample.history import closed_record, knowledge_record, read_close_notes
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.projections.embedder import Embedder, cosine
from app.projections.filters import is_exact_ticket, is_incomplete_ticket, redact
from app.projections.worker import MAX_AGE_SECONDS
from app.runtime.context import RequestContext

THRESHOLD = 0.75


def search_sample(
    conn, registry: dict[str, Any], ctx: RequestContext, principal: IdentityPrincipal,
    embedder: Embedder, text: str, top_k: int,
) -> dict[str, Any]:
    if is_incomplete_ticket(text):
        raise GovernanceProblem("validation_error", "请输入完整单号")
    if is_exact_ticket(text):
        raise GovernanceProblem("validation_error", "完整单号必须走精确读")
    if "itsm_user" not in principal.roles and "itsm_ops" not in principal.roles:
        raise GovernanceProblem("not_authorized", "当前主体没有检索权限")
    if getattr(embedder, "model_name", "") == "unavailable":
        raise GovernanceProblem("dependency_unavailable", "Embedding 网关尚未配置")
    if conn.execute("SELECT to_regclass('public.projection_batch')").fetchone()[0] is None:
        raise GovernanceProblem("dependency_unavailable", "尚未配置投影存储")
    query = redact(text.strip())
    if not query:
        raise GovernanceProblem("validation_error", "检索文本不能为空")
    vector = embedder.embed([query])[0]
    batches = _fresh_batches(conn, registry["releaseSetId"], embedder.model_name)
    if not batches:
        raise GovernanceProblem("dependency_unavailable", "没有可用的兼容检索批次")
    rows = conn.execute("""
        SELECT spec_key, object_type, business_key, payload, embedding, withdrawn, indexed_at, batch_id
        FROM vector_doc
        WHERE batch_id = ANY(%s) AND NOT withdrawn
    """, (list(batches),)).fetchall()
    scored = []
    for spec_key, object_type, business_key, payload, embedding, _withdrawn, indexed_at, batch_id in rows:
        score = cosine(vector, list(embedding))
        scored.append((score, spec_key, object_type, business_key, payload, indexed_at, batch_id))
    scored.sort(key=lambda item: item[0], reverse=True)
    candidates = []
    for score, spec_key, object_type, business_key, payload, indexed_at, batch_id in scored:
        verified = _verify(principal, object_type, business_key, payload)
        if verified is None:
            continue
        candidates.append({
            **verified,
            "score": round(score, 4),
            "aboveThreshold": score >= THRESHOLD,
            "specKey": spec_key,
            "batchId": str(batch_id),
            "indexedAt": indexed_at.isoformat() if indexed_at else None,
            "environment": "sample",
            "sameAs": False,
        })
        if len(candidates) >= top_k:
            break
    return {
        "route": "similar",
        "threshold": THRESHOLD,
        "candidates": candidates,
        "environment": "sample",
    }


def knowledge_evidence(principal: IdentityPrincipal, knowledge_id: str) -> dict[str, Any]:
    if "itsm_user" not in principal.roles and "itsm_ops" not in principal.roles:
        raise GovernanceProblem("not_authorized", "当前主体没有检索权限")
    record = knowledge_record(knowledge_id)
    if record is None or record.get("withdrawn"):
        raise GovernanceProblem("not_found", "知识证据不存在或已撤回")
    return {
        "knowledgeId": knowledge_id,
        "title": record.get("title"),
        "summary": record.get("summary"),
        "environment": "sample",
        "source": record.get("source"),
        "sameAs": False,
    }


def _fresh_batches(conn, release_set_id: str, model_name: str) -> list:
    rows = conn.execute("""
        SELECT j.last_success_batch_id, b.release_set_id, b.model_name, b.finished_at, b.environment
        FROM projection_job j
        JOIN projection_batch b ON b.id = j.last_success_batch_id
        WHERE j.environment = 'sample' AND b.status = 'success'
    """).fetchall()
    now = datetime.now(UTC)
    kept = []
    for batch_id, batch_set, batch_model, finished_at, environment in rows:
        if str(batch_set) != str(release_set_id) or batch_model != model_name or environment != "sample":
            continue
        if finished_at is None:
            continue
        age = (now - finished_at.astimezone(UTC)).total_seconds()
        if age > MAX_AGE_SECONDS:
            continue
        kept.append(batch_id)
    return kept


def _verify(principal: IdentityPrincipal, object_type: str, business_key: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    if object_type == "Knowledge":
        record = knowledge_record(business_key)
        if record is None or record.get("withdrawn"):
            return None
        return {
            "knowledgeId": business_key,
            "title": record.get("title"),
            "summary": record.get("summary"),
        }
    if object_type != "Incident":
        return None
    try:
        notes = read_close_notes(business_key)
    except RuntimeError:
        return None
    record = closed_record(business_key)
    if record is None or notes is None or not str(notes).strip():
        return None
    if int(record.get("rawStatus") or 0) not in {4, 5}:
        return None
    if "itsm_ops" not in principal.roles:
        if record.get("reporterCode") != principal.employee_code:
            return None
        return {
            "ticketNo": business_key,
            "title": record.get("title"),
            "knowledgeId": record.get("knowledgeId"),
        }
    return {
        "ticketNo": business_key,
        "title": record.get("title"),
        "resolution": redact(str(notes)),
        "knowledgeId": record.get("knowledgeId"),
        "closedAt": record.get("closedAt"),
    }
