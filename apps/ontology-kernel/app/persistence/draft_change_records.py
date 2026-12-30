"""Persistence for the applied draft change, its preimage, and its audit."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.model.draft_changes import (
    Dependencies, GovernanceProblem, cardinality_diff, change_impact,
)
from app.model.link_changes import LinkCardinalityPreview


@dataclass(frozen=True, slots=True)
class StoredChange:
    source: str
    status: str
    actor_id: str
    base_etag: int
    operation_count: int
    kind: str | None
    element_id: UUID | None
    base_revision_id: UUID | None
    cardinality: str | None
    dependencies: Dependencies | None
    operation: dict
    candidate_ref: dict | None


@dataclass(frozen=True, slots=True)
class AppliedItem:
    element_id: UUID
    after_revision_id: UUID
    before_cardinality: str


def find_change_draft(conn: Connection[TupleRow], change_id: UUID) -> UUID:
    row = conn.execute("SELECT draft_id FROM change_set WHERE id = %s", (change_id,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "变更集不存在")
    return row[0]


def load_change(conn: Connection[TupleRow], change_id: UUID) -> StoredChange:
    row = conn.execute("""
        SELECT source, status, actor_id, base_etag, jsonb_array_length(operations),
               operations->0->>'kind', (operations->0->>'elementId')::uuid,
               (operations->0->>'baseRevisionId')::uuid,
               operations->0->>'cardinality', source_ref->'dependencies', operations->0,
               source_ref->'candidateSelection'
        FROM change_set WHERE id = %s
    """, (change_id,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "变更集不存在")
    return StoredChange(*row)


def load_applied_item(conn: Connection[TupleRow], change_id: UUID) -> AppliedItem:
    rows = conn.execute("""
        SELECT element_id, after_revision_id, before_json->'linkType'->>'cardinality'
        FROM change_item WHERE change_set_id = %s ORDER BY seq LIMIT 2
    """, (change_id,)).fetchall()
    if len(rows) != 1 or rows[0][2] is None:
        raise GovernanceProblem("draft_conflict", "变更没有可用的单项撤销记录")
    return AppliedItem(*rows[0])


def has_undo(conn: Connection[TupleRow], change_id: UUID) -> bool:
    return conn.execute("""
        SELECT 1 FROM change_set WHERE undo_of = %s AND status = 'confirmed'
    """, (change_id,)).fetchone() is not None


def stage_change(
    conn: Connection[TupleRow], delta: LinkCardinalityPreview, dependencies: Dependencies,
    actor_id: str, trace_id: str, undo_of: UUID | None = None,
) -> UUID:
    change_id = uuid4()
    operations = [{
        "kind": "update_link_cardinality", "elementId": str(delta.element_id),
        "baseRevisionId": str(delta.base_revision_id), "cardinality": delta.after,
    }]
    conn.execute("""
        INSERT INTO change_set (
          id, draft_id, source, source_ref, base_etag, status,
          operations, diff, impact, undo_of, actor_id, trace_id
        ) VALUES (%s, %s, %s, %s, %s, 'preview', %s, %s, %s, %s, %s, %s)
    """, (
        change_id, delta.draft_id, "manual" if undo_of is None else "undo",
        Jsonb({"dependencies": dependencies}), delta.base_etag, Jsonb(operations),
        Jsonb([cardinality_diff(delta)]), Jsonb(change_impact(delta)), undo_of, actor_id, trace_id,
    ))
    return change_id


def append_link_revision(conn: Connection[TupleRow], delta: LinkCardinalityPreview) -> UUID:
    revision_id = uuid4()
    conn.execute("""
        INSERT INTO element_revision (
          id, package_id, draft_id, element_id, parent_revision_id, label, definition,
          synonyms, semantic_owner, tech_owner, source_ref
        ) SELECT %s, package_id, draft_id, element_id, id, label, definition,
                 synonyms, semantic_owner, tech_owner, source_ref
          FROM element_revision WHERE id = %s AND deleted_at IS NULL
    """, (revision_id, delta.base_revision_id))
    conn.execute("""
        INSERT INTO link_type (
          revision_id, source_type_id, target_type_id, cardinality, directed,
          inverse_link_id, temporal_flag, deferred_reason
        ) SELECT %s, source_type_id, target_type_id, %s, directed,
                 inverse_link_id, temporal_flag, deferred_reason
          FROM link_type WHERE revision_id = %s
    """, (revision_id, delta.after, delta.base_revision_id))
    if conn.execute("SELECT to_regclass('public.relation_binding')").fetchone()[0]:
        conn.execute("""
            INSERT INTO relation_binding (
              revision_id, direction, resolver_kind, source_key_id, target_key_id, function_id,
              param_map, result_key, projection_spec_id, projection_source_key,
              projection_target_key, max_age_seconds
            ) SELECT %s, direction, resolver_kind, source_key_id, target_key_id, function_id,
                     param_map, result_key, projection_spec_id, projection_source_key,
                     projection_target_key, max_age_seconds
              FROM relation_binding WHERE revision_id = %s
        """, (revision_id, delta.base_revision_id))
    return revision_id


def advance_head(
    conn: Connection[TupleRow], delta: LinkCardinalityPreview, revision_id: UUID,
) -> int:
    head = conn.execute("""
        UPDATE draft_element SET revision_id = %s
        WHERE draft_id = %s AND element_id = %s AND revision_id = %s
    """, (revision_id, delta.draft_id, delta.element_id, delta.base_revision_id))
    if head.rowcount != 1:
        raise GovernanceProblem("draft_conflict", "关系修订已变化，请重新预览")
    draft = conn.execute("""
        UPDATE draft SET etag = etag + 1, status = 'editing'
        WHERE id = %s AND etag = %s AND status IN ('editing', 'publishable') RETURNING etag
    """, (delta.draft_id, delta.base_etag)).fetchone()
    if draft is None:
        raise GovernanceProblem("draft_conflict", "草稿已被更新或不可编辑")
    # P1-07 owns joint validation membership. Invalidate it in this transaction
    # when that schema lands; imports alone do not identify a validated peer.
    return draft[0]


def record_applied_change(
    conn: Connection[TupleRow], delta: LinkCardinalityPreview, change_id: UUID,
    revision_id: UUID, etag: int,
) -> None:
    row = conn.execute("""
        UPDATE change_set SET status = 'confirmed', applied_etag = %s, confirmed_at = now()
        WHERE id = %s AND status = 'preview'
    """, (etag, change_id))
    if row.rowcount != 1:
        raise GovernanceProblem("draft_conflict", "变更预览已处理")
    conn.execute("""
        INSERT INTO change_item (
          change_set_id, draft_id, seq, element_id, before_revision_id,
          after_revision_id, before_json, after_json
        ) SELECT %s, old.draft_id, 1, old.element_id, old.id, new.id,
                 jsonb_build_object('revision', to_jsonb(old), 'linkType', to_jsonb(before_link)),
                 jsonb_build_object('revision', to_jsonb(new), 'linkType', to_jsonb(after_link))
        FROM element_revision old JOIN link_type before_link ON before_link.revision_id = old.id
        JOIN element_revision new ON new.parent_revision_id = old.id
        JOIN link_type after_link ON after_link.revision_id = new.id
        WHERE old.id = %s AND new.id = %s
    """, (change_id, delta.base_revision_id, revision_id))


def record_change_audit(
    conn: Connection[TupleRow], delta: LinkCardinalityPreview, change_id: UUID,
    actor_id: str, trace_id: str, undo_of: UUID | None,
) -> None:
    conn.execute("""
        INSERT INTO governance_audit (
          event_type, draft_id, change_set_id, actor_id, trace_id, outcome, detail
        ) VALUES (%s, %s, %s, %s, %s, 'success', %s)
    """, (
        "change_undone" if undo_of else "change_confirmed", delta.draft_id,
        change_id, actor_id, trace_id,
        Jsonb({"elementId": str(delta.element_id), "baseEtag": delta.base_etag,
               "undoOf": str(undo_of) if undo_of else None}),
    ))
