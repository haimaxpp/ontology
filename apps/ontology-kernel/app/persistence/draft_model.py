"""Read live draft heads and layout for modeling projections."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from app.model.draft_changes import GovernanceProblem

LOCAL_NAME = r"^[A-Za-z][A-Za-z0-9_-]*$"
RESERVED_DOMAIN_TYPES = frozenset({"Employee", "Organization"})
BUILTIN_INTERFACES = ("Identifiable", "HasLifecycle", "HasOwner")


@dataclass(frozen=True, slots=True)
class WorkingDraft:
    id: UUID
    package_id: UUID
    package_key: str
    space: str
    label: str
    maintainer_key: str
    namespace: str
    scope: str | None
    etag: int
    status: str
    layout: dict


def find_working_draft(conn: Connection[TupleRow], package_key: str) -> WorkingDraft:
    row = conn.execute("""
        SELECT d.id, p.id, p.package_key, p.space, p.label, p.maintainer_key, p.namespace,
               p.scope, d.etag, d.status, d.layout_json
        FROM package p
        JOIN draft d ON d.package_id = p.id
        WHERE p.package_key = %s AND p.deleted_at IS NULL AND d.status <> 'released'
        ORDER BY (
          SELECT count(*) FROM draft_element h
          JOIN element_revision r ON r.id = h.revision_id
          WHERE h.draft_id = d.id AND r.deleted_at IS NULL
        ) DESC, d.created_at, d.id
        LIMIT 1
    """, (package_key,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "该包没有可打开的工作草稿")
    return WorkingDraft(*row)


def list_live_packages(conn: Connection[TupleRow]) -> list[WorkingDraft]:
    keys = conn.execute("""
        SELECT package_key FROM package WHERE deleted_at IS NULL ORDER BY space, package_key
    """).fetchall()
    drafts: list[WorkingDraft] = []
    for (package_key,) in keys:
        try:
            drafts.append(find_working_draft(conn, package_key))
        except GovernanceProblem:
            continue
    return drafts


def draft_imports(conn: Connection[TupleRow], draft_id: UUID) -> list[str]:
    return [row[0] for row in conn.execute("""
        SELECT p.package_key
        FROM draft_import i JOIN package p ON p.id = i.imported_package_id
        WHERE i.draft_id = %s AND p.deleted_at IS NULL
        ORDER BY p.package_key
    """, (draft_id,)).fetchall()]


def visible_draft_ids(conn: Connection[TupleRow], draft_id: UUID) -> list[UUID]:
    return [row[0] for row in conn.execute("""
        WITH RECURSIVE visible(id) AS (
          SELECT %s::uuid
          UNION
          SELECT i.imported_draft_id FROM draft_import i JOIN visible v ON v.id = i.draft_id
        )
        SELECT id FROM visible
    """, (draft_id,)).fetchall()]


def imported_draft_ids(conn: Connection[TupleRow], draft_id: UUID) -> list[UUID]:
    return [item for item in visible_draft_ids(conn, draft_id) if item != draft_id]


def count_kinds(conn: Connection[TupleRow], draft_id: UUID) -> dict[str, int]:
    rows = conn.execute("""
        SELECT e.kind, count(*)
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND r.deleted_at IS NULL
        GROUP BY e.kind
    """, (draft_id,)).fetchall()
    counts = {kind: total for kind, total in rows}
    return {
        "objectTypes": counts.get("object_type", 0),
        "linkTypes": counts.get("link_type", 0),
        "functions": counts.get("function", 0),
        "actions": counts.get("action", 0),
    }


def _heads(conn: Connection[TupleRow], draft_ids: list[UUID], kind: str) -> list[tuple]:
    return conn.execute("""
        SELECT e.id, e.package_id, p.package_key, p.space, e.kind, e.local_name, e.owner_type_id,
               r.id, r.label, r.definition, d.id
        FROM draft_element h
        JOIN draft d ON d.id = h.draft_id
        JOIN package p ON p.id = d.package_id
        JOIN element e ON e.id = h.element_id AND e.package_id = d.package_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = ANY(%s) AND e.kind = %s AND r.deleted_at IS NULL AND p.deleted_at IS NULL
        ORDER BY p.package_key, e.local_name
    """, (draft_ids, kind)).fetchall()


def load_object_types(conn: Connection[TupleRow], draft_ids: list[UUID]) -> list[dict]:
    items = []
    for row in _heads(conn, draft_ids, "object_type"):
        payload = conn.execute("""
            SELECT o.primary_key_prop_id, o.color_token, o.interfaces, o.access_mode, pk.local_name
            FROM object_type o JOIN element pk ON pk.id = o.primary_key_prop_id
            WHERE o.revision_id = %s
        """, (row[7],)).fetchone()
        properties = conn.execute("""
            SELECT e.local_name, pr.data_type, pr.required
            FROM draft_element h
            JOIN element e ON e.id = h.element_id
            JOIN element_revision r ON r.id = h.revision_id
            JOIN property pr ON pr.revision_id = r.id
            WHERE h.draft_id = %s AND e.owner_type_id = %s AND r.deleted_at IS NULL
            ORDER BY e.local_name
        """, (row[10], row[0])).fetchall()
        items.append({
            "elementId": str(row[0]),
            "revisionId": str(row[7]),
            "packageKey": row[2],
            "space": row[3],
            "localName": row[5],
            "label": row[8],
            "definition": row[9],
            "synonyms": list(conn.execute(
                "SELECT synonyms FROM element_revision WHERE id = %s", (row[7],)
            ).fetchone()[0] or []),
            "primaryKey": payload[4],
            "primaryKeyPropertyId": str(payload[0]),
            "colorToken": payload[1],
            "interfaces": [str(item) for item in payload[2]],
            "accessMode": payload[3],
            "properties": [
                {"name": name, "dataType": data_type, "required": required}
                for name, data_type, required in properties
            ],
            "propertyCount": len(properties),
            "draftId": str(row[10]),
        })
    return items


def load_properties(conn: Connection[TupleRow], draft_id: UUID) -> list[dict]:
    rows = conn.execute("""
        SELECT e.id, e.local_name, e.owner_type_id, r.id, r.label, pr.data_type, pr.required, pr.enum_values
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN property pr ON pr.revision_id = r.id
        WHERE h.draft_id = %s AND e.kind = 'property' AND r.deleted_at IS NULL
        ORDER BY e.local_name
    """, (draft_id,)).fetchall()
    return [{
        "elementId": str(element_id), "localName": local_name, "ownerTypeId": str(owner),
        "revisionId": str(revision_id), "label": label, "dataType": data_type,
        "required": required, "enumValues": enum_values,
    } for element_id, local_name, owner, revision_id, label, data_type, required, enum_values in rows]


def load_link_types(conn: Connection[TupleRow], draft_ids: list[UUID]) -> list[dict]:
    items = []
    for row in _heads(conn, draft_ids, "link_type"):
        payload = conn.execute("""
            SELECT source_type_id, target_type_id, cardinality, directed, inverse_link_id, temporal_flag
            FROM link_type WHERE revision_id = %s
        """, (row[7],)).fetchone()
        items.append({
            "elementId": str(row[0]),
            "revisionId": str(row[7]),
            "packageKey": row[2],
            "localName": row[5],
            "label": row[8],
            "sourceTypeId": str(payload[0]),
            "targetTypeId": str(payload[1]),
            "cardinality": payload[2],
            "directed": payload[3],
            "inverseLinkId": str(payload[4]) if payload[4] else None,
            "temporal": payload[5],
            "draftId": str(row[10]),
        })
    return items


def load_interfaces(conn: Connection[TupleRow], draft_ids: list[UUID]) -> list[dict]:
    items = []
    for row in _heads(conn, draft_ids, "interface"):
        payload = conn.execute("""
            SELECT required_props, required_links, builtin FROM interface_def WHERE revision_id = %s
        """, (row[7],)).fetchone()
        if payload is None:
            continue
        items.append({
            "elementId": str(row[0]),
            "revisionId": str(row[7]),
            "packageKey": row[2],
            "localName": row[5],
            "label": row[8],
            "requiredProps": payload[0],
            "requiredLinks": payload[1],
            "builtin": payload[2],
        })
    return items


def load_constraints(conn: Connection[TupleRow], draft_id: UUID) -> list[dict]:
    items = []
    for row in _heads(conn, [draft_id], "constraint"):
        payload = conn.execute("""
            SELECT target_kind, target_id, kind, payload FROM constraint_def WHERE revision_id = %s
        """, (row[7],)).fetchone()
        if payload is None:
            continue
        items.append({
            "elementId": str(row[0]),
            "revisionId": str(row[7]),
            "localName": row[5],
            "label": row[8],
            "targetKind": payload[0],
            "targetId": str(payload[1]),
            "constraintKind": payload[2],
            "payload": payload[3],
        })
    return items


def node_position(layout: dict, element_id: str) -> dict[str, float]:
    nodes = layout.get("nodes") if isinstance(layout, dict) else None
    stored = nodes.get(element_id) if isinstance(nodes, dict) else None
    if isinstance(stored, dict) and "x" in stored and "y" in stored:
        return {"x": stored["x"], "y": stored["y"]}
    return {"x": 0, "y": 0}


def save_layout(
    conn: Connection[TupleRow], draft: WorkingDraft, etag: int, nodes: list[dict],
    viewport: dict | None = None,
) -> dict:
    if draft.etag != etag:
        raise GovernanceProblem("draft_conflict", "草稿已被更新，请刷新", etag=draft.etag)
    if draft.status not in {"editing", "publishable"}:
        raise GovernanceProblem("draft_conflict", "草稿当前不可编辑")
    layout = dict(draft.layout or {})
    positions = dict(layout.get("nodes") or {})
    for item in nodes:
        positions[item["id"]] = {"x": item["position"]["x"], "y": item["position"]["y"]}
    layout["nodes"] = positions
    if viewport is not None:
        layout["viewport"] = viewport
    updated = conn.execute("""
        UPDATE draft SET layout_json = %s
        WHERE id = %s AND etag = %s AND status IN ('editing', 'publishable')
        RETURNING layout_json, etag
    """, (Jsonb(layout), draft.id, etag)).fetchone()
    if updated is None:
        raise GovernanceProblem("draft_conflict", "草稿已被更新或不可编辑", etag=draft.etag)
    return updated[0]


def find_link_draft(conn: Connection[TupleRow], element_id: UUID) -> WorkingDraft:
    row = conn.execute("""
        SELECT p.package_key
        FROM element e
        JOIN package p ON p.id = e.package_id
        JOIN draft d ON d.package_id = p.id
        JOIN draft_element h ON h.draft_id = d.id AND h.element_id = e.id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE e.id = %s AND e.kind = 'link_type' AND r.deleted_at IS NULL
          AND p.deleted_at IS NULL AND d.status <> 'released'
        ORDER BY d.created_at, d.id
        LIMIT 1
    """, (element_id,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "关系类型不存在")
    return find_working_draft(conn, row[0])


def find_object_draft(conn: Connection[TupleRow], element_id: UUID) -> tuple[WorkingDraft, dict]:
    row = conn.execute("""
        SELECT d.id, p.package_key
        FROM element e
        JOIN package p ON p.id = e.package_id
        JOIN draft d ON d.package_id = p.id
        JOIN draft_element h ON h.draft_id = d.id AND h.element_id = e.id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE e.id = %s AND e.kind = 'object_type' AND r.deleted_at IS NULL
          AND p.deleted_at IS NULL AND d.status <> 'released'
        ORDER BY d.created_at, d.id
        LIMIT 1
    """, (element_id,)).fetchone()
    if row is None:
        raise GovernanceProblem("not_found", "对象类型不存在")
    draft = find_working_draft(conn, row[1])
    objects = {item["elementId"]: item for item in load_object_types(conn, visible_draft_ids(conn, draft.id))}
    found = objects.get(str(element_id))
    if found is None:
        raise GovernanceProblem("not_found", "对象类型不存在")
    return draft, found


def resolve_interfaces(conn: Connection[TupleRow], draft_ids: list[UUID], refs: list[str] | None) -> list[str]:
    if not refs:
        return []
    items = load_interfaces(conn, draft_ids)
    by_id = {item["elementId"]: item for item in items}
    by_name: dict[str, list[dict]] = {}
    for item in items:
        by_name.setdefault(item["localName"], []).append(item)
    resolved: list[str] = []
    for ref in refs:
        if ref in by_id:
            resolved.append(ref)
            continue
        matches = by_name.get(ref, [])
        if len(matches) != 1:
            raise GovernanceProblem("impact_blocked", "接口引用无法在当前草稿及其导入中唯一解析")
        resolved.append(matches[0]["elementId"])
    return resolved


def name_taken(conn: Connection[TupleRow], package_id: UUID, local_name: str, owner_type_id: UUID | None) -> bool:
    if owner_type_id is None:
        row = conn.execute(
            "SELECT 1 FROM element WHERE package_id = %s AND local_name = %s AND owner_type_id IS NULL",
            (package_id, local_name),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM element WHERE owner_type_id = %s AND local_name = %s",
            (owner_type_id, local_name),
        ).fetchone()
    return row is not None
