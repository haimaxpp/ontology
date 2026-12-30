"""Compare exact, append-only definition revisions without their storage identities."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem


def _contents(conn: Connection[TupleRow], revision_ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    if not revision_ids:
        return {}
    # These tables are part of the restore migration's baseline. Only stable
    # definition/configuration fields participate, never fork or audit metadata.
    rows = conn.execute("""
        SELECT r.id, jsonb_build_object(
          'label', r.label, 'definition', r.definition, 'synonyms', r.synonyms,
          'semanticOwner', r.semantic_owner, 'techOwner', r.tech_owner,
          'objectType', to_jsonb(o) - 'revision_id', 'property', to_jsonb(p) - 'revision_id',
          'linkType', to_jsonb(l) - 'revision_id', 'interface', to_jsonb(i) - 'revision_id',
          'constraint', to_jsonb(c) - 'revision_id', 'resolver', to_jsonb(res) - 'revision_id',
          'relationshipBinding', to_jsonb(rel) - 'revision_id', 'function', to_jsonb(f) - 'revision_id',
          'action', to_jsonb(a) - 'revision_id', 'businessRule', to_jsonb(b) - 'revision_id',
          'scenario', to_jsonb(s) - 'revision_id', 'dataBinding', to_jsonb(d) - 'revision_id',
          'projection', to_jsonb(j) - 'revision_id', 'queryRoute', to_jsonb(q) - 'revision_id'
        ) FROM element_revision r
        LEFT JOIN object_type o ON o.revision_id = r.id
        LEFT JOIN property p ON p.revision_id = r.id
        LEFT JOIN link_type l ON l.revision_id = r.id
        LEFT JOIN interface_def i ON i.revision_id = r.id
        LEFT JOIN constraint_def c ON c.revision_id = r.id
        LEFT JOIN object_resolver res ON res.revision_id = r.id
        LEFT JOIN relation_binding rel ON rel.revision_id = r.id
        LEFT JOIN function_def f ON f.revision_id = r.id
        LEFT JOIN action_def a ON a.revision_id = r.id
        LEFT JOIN business_rule b ON b.revision_id = r.id
        LEFT JOIN scenario s ON s.revision_id = r.id
        LEFT JOIN data_binding d ON d.revision_id = r.id
        LEFT JOIN projection_spec j ON j.revision_id = r.id
        LEFT JOIN query_route_def q ON q.revision_id = r.id
        WHERE r.id = ANY(%s) AND r.deleted_at IS NULL
    """, (list(revision_ids),)).fetchall()
    contents = dict(rows)
    if contents.keys() != revision_ids:
        raise GovernanceProblem("dependency_unavailable", "无法读取完整的定义修订")
    return contents


_SUMMARY_FIELDS = {
    "dataBinding": {"column_id", "column_name", "mode", "snapshot_id", "table_id"},
    "linkType": {"cardinality", "directed", "inverse_link_id", "source_type_id", "target_type_id", "temporal_flag"},
    "objectType": {"access_mode", "color_token", "interfaces", "primary_key_prop_id", "super_type_id"},
    "property": {"data_type", "deferred", "required", "semantic_role", "sensitivity", "unit"},
    "queryRoute": {"channel", "object_type_id", "scope"},
    "relationshipBinding": {"direction", "resolver_kind", "source_key_id", "target_key_id"},
}
_VISIBLE_FIELDS = {"definition", "label", "semanticOwner", "synonyms", "techOwner"}


def _display(value: Any) -> Any:
    if isinstance(value, list):
        return "、".join(str(item) for item in value)
    return value


def _field_changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for field in sorted(set(before) | set(after)):
        old, new = before.get(field), after.get(field)
        if old == new:
            continue
        if field in _VISIBLE_FIELDS:
            changes.append({"path": field, "label": field, "before": _display(old), "after": _display(new)})
            continue
        keys = _SUMMARY_FIELDS.get(field, set())
        if keys and (isinstance(old, dict) or isinstance(new, dict)):
            left, right = old or {}, new or {}
            visible = [
                {"path": f"{field}.{key}", "label": key, "before": left.get(key), "after": right.get(key)}
                for key in sorted(keys) if left.get(key) != right.get(key)
            ]
            if visible:
                changes.extend(visible)
                continue
        # Rich configuration (adapter parameters, schemas, etc.) is not echoed.
        changes.append({"path": field, "label": field, "before": None, "after": None})
    return changes


def compare_definitions(
    conn: Connection[TupleRow], current: dict[str, Any], target: dict[str, Any],
) -> list[dict[str, Any]]:
    before = {item["elementId"]: item for item in current["revisions"]}
    after = {item["elementId"]: item for item in target["revisions"]}
    changed = {
        key: (UUID(before[key]["revisionId"]), UUID(after[key]["revisionId"]))
        for key in before.keys() & after.keys() if before[key]["revisionId"] != after[key]["revisionId"]
    }
    contents = _contents(conn, {revision for pair in changed.values() for revision in pair})
    items = []
    for key in sorted(before.keys() | after.keys()):
        item = after.get(key) or before[key]
        entry = {"elementId": key, "kind": item["kind"], "localName": item["localName"]}
        if key not in before:
            items.append({**entry, "change": "restore"})
        elif key not in after:
            items.append({**entry, "change": "remove"})
        elif key in changed:
            first, second = (contents[revision] for revision in changed[key])
            fields = _field_changes(first, second)
            if fields:
                items.append({**entry, "change": "replace", "fields": fields})
    return items
