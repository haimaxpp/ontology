"""Server-owned candidate confirmation context and shared review projection."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem
from app.persistence.draft_model import imported_draft_ids, list_live_packages


def import_revisions(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, int | str]]:
    rows = conn.execute("""
        SELECT d.id, d.etag FROM draft d JOIN package p ON p.id = d.package_id
        WHERE d.id = ANY(%s) AND p.deleted_at IS NULL ORDER BY d.id
    """, (imported_draft_ids(conn, draft_id),)).fetchall()
    return [{"draftId": str(imported), "etag": etag} for imported, etag in rows]


@dataclass(frozen=True, slots=True)
class CandidateSelection:
    batch_id: UUID
    ids: tuple[UUID, ...]

    def reference(self) -> dict:
        return {"batchId": str(self.batch_id), "candidateIds": [str(item) for item in self.ids]}

    @classmethod
    def from_reference(cls, value: dict | None) -> "CandidateSelection":
        if not value or not value.get("candidateIds"):
            raise GovernanceProblem("draft_conflict", "旧候选预览缺少确认依据，请重新预览")
        return cls(UUID(value["batchId"]), tuple(UUID(item) for item in value["candidateIds"]))


def require_same_imports(conn: Connection[TupleRow], draft_id: UUID, source: dict) -> None:
    if (source.get("importRevisions") or []) != import_revisions(conn, draft_id):
        raise GovernanceProblem("draft_conflict", "候选引用的草稿已变化，请重新生成")


def check_selection(
    conn: Connection[TupleRow], selection: CandidateSelection, *, draft_id: UUID,
    package_key: str, etag: int, actor_id: str,
) -> None:
    row = conn.execute("""
        SELECT base_etag, source_ref FROM ai_candidate_batch
        WHERE id = %s AND draft_id = %s AND actor_id = %s AND status = 'ready'
        FOR UPDATE
    """, (selection.batch_id, draft_id, actor_id)).fetchone()
    if row is None or row[0] != etag:
        raise GovernanceProblem("draft_conflict", "候选所依据的草稿已变化，请重新生成")
    source = row[1] or {}
    require_same_imports(conn, draft_id, source)
    snapshots = source.get("snapshotIds") or []
    if snapshots:
        catalog = conn.execute("""
            SELECT c.complete_snapshot_id, s.collection_status
            FROM catalog_cursor c JOIN catalog_snapshot s ON s.id = c.last_observation_id
            WHERE c.package_key = %s FOR SHARE OF c
        """, (package_key,)).fetchone()
        if not catalog or catalog[1] != "complete" or any(str(catalog[0]) != value for value in snapshots):
            raise GovernanceProblem("catalog_stale", "目录快照已过期或采集未完成，请重新生成")
    pending = conn.execute("""
        SELECT count(*) FROM ai_candidate WHERE batch_id = %s AND id = ANY(%s) AND status = 'pending'
    """, (selection.batch_id, list(selection.ids))).fetchone()[0]
    if pending != len(selection.ids):
        raise GovernanceProblem("draft_conflict", "候选已处理，请重新打开任务")


def finish_selection(
    conn: Connection[TupleRow], selection: CandidateSelection, etag: int, *, undo: bool = False,
) -> None:
    conn.execute("""
        UPDATE ai_candidate SET status = %s WHERE batch_id = %s AND id = ANY(%s)
    """, ("undone" if undo else "accepted", selection.batch_id, list(selection.ids)))
    if not undo:
        # Only this batch can follow its own successful edit. Other batches
        # remain tied to their original draft revision and become stale.
        conn.execute("UPDATE ai_candidate_batch SET base_etag = %s WHERE id = %s", (etag, selection.batch_id))


def review_states(rows: Iterable[tuple]) -> dict[str, str]:
    """A pending item is selectable only if all transitive prerequisites can be selected or reused."""
    items = {str(item): (status, {str(dep) for dep in dependencies}) for item, status, dependencies in rows}
    available = {item for item, (status, _) in items.items() if status == "accepted"}
    waiting = {item: deps for item, (status, deps) in items.items() if status == "pending"}
    while waiting:
        ready = {item for item, deps in waiting.items() if deps <= available}
        if not ready:
            break
        available |= ready
        waiting = {item: deps for item, deps in waiting.items() if item not in ready}
    return {
        item: ("blocked_dependency" if item in waiting else "ready") if status == "pending" else status
        for item, (status, _) in items.items()
    }


def batch_summaries(
    conn: Connection[TupleRow], actor_id: str, writable: frozenset[str], *, batch_id: UUID | None = None,
) -> list[dict]:
    if not writable or conn.execute("SELECT to_regclass('public.ai_candidate_batch')").fetchone()[0] is None:
        return []
    working = {
        draft.package_key: (draft.id, draft.etag) for draft in list_live_packages(conn)
        if draft.package_key in writable and draft.status in {"editing", "publishable"}
    }
    catalog_available = conn.execute("SELECT to_regclass('public.catalog_cursor')").fetchone()[0]
    catalogs = {} if catalog_available is None else {
        key: (str(snapshot_id), status) for key, snapshot_id, status in conn.execute("""
            SELECT c.package_key, c.complete_snapshot_id, s.collection_status
            FROM catalog_cursor c JOIN catalog_snapshot s ON s.id = c.last_observation_id
            WHERE c.package_key = ANY(%s)
        """, (sorted(writable),))
    }
    rows = conn.execute("""
        SELECT b.id, p.package_key, b.draft_id, b.base_etag, b.goal, b.status, b.created_at, b.source_ref,
               COALESCE(jsonb_agg(jsonb_build_array(c.id, c.status, c.depends_on_candidate_ids))
                        FILTER (WHERE c.id IS NOT NULL), '[]'::jsonb)
        FROM ai_candidate_batch b JOIN draft d ON d.id = b.draft_id JOIN package p ON p.id = d.package_id
        LEFT JOIN ai_candidate c ON c.batch_id = b.id
        WHERE b.actor_id = %s AND p.package_key = ANY(%s) AND p.deleted_at IS NULL
          AND (%s::uuid IS NULL OR b.id = %s)
        GROUP BY b.id, p.package_key ORDER BY b.created_at DESC, b.id
    """, (actor_id, sorted(writable), batch_id, batch_id)).fetchall()
    current_imports = {draft_id: import_revisions(conn, draft_id) for draft_id, _ in working.values()}
    return [_summary(row, working, catalogs, current_imports) for row in rows]


def _summary(row: tuple, working: dict, catalogs: dict, current_imports: dict) -> dict:
    batch, key, draft_id, etag, goal, status, created, source, candidates = row
    source = source or {}
    pending = any(state == "pending" for _, state, _ in candidates)
    fresh = (
        working.get(key) == (draft_id, etag)
        and current_imports.get(draft_id) == (source.get("importRevisions") or [])
        and all(catalogs.get(key) == (snapshot, "complete") for snapshot in source.get("snapshotIds") or [])
    )
    if status == "ready":
        status = "completed" if not pending else "pending_review" if fresh else "stale"
    count = sum(value == "ready" for value in review_states(candidates).values()) if status == "pending_review" else 0
    return {
        "batchId": str(batch), "packageKey": key, "draftId": str(draft_id), "baseEtag": etag,
        "goal": goal, "status": status, "sourceRef": {k: v for k, v in source.items() if k != "importRevisions"},
        "pendingCount": count, "candidateCount": len(candidates),
        "taskKind": source.get("taskKind") or ("update" if "catalog_table" in source.get("kinds", []) else "create"),
        "createdAt": created.isoformat(),
    }
