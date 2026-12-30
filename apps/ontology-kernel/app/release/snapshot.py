"""Load a frozen member snapshot from the selected working draft."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem
from app.persistence import draft_model as store


CORE_B = ("Customer", "Contract", "Product", "Order", "Project", "Asset")
REQUIRED_CHECKS = (
    "parse", "space_deps", "meta_complete", "mapping", "shacl", "registry",
    "canvas_consistency", "core_a", "no_dup_person",
)


def load_member_snapshot(conn: Connection[TupleRow], draft_id: UUID) -> dict[str, Any]:
    draft = conn.execute("""
        SELECT d.id, d.etag, d.status, d.layout_json, d.based_on_release_id, p.package_key, p.namespace, p.id
        FROM draft d JOIN package p ON p.id = d.package_id WHERE d.id = %s
    """, (draft_id,)).fetchone()
    if draft is None:
        raise GovernanceProblem("not_found", "草稿不存在")
    revisions = [
        {"elementId": str(element_id), "revisionId": str(revision_id), "kind": kind, "localName": local_name}
        for element_id, revision_id, kind, local_name in conn.execute("""
            SELECT e.id, r.id, e.kind, e.local_name
            FROM draft_element h
            JOIN element e ON e.id = h.element_id
            JOIN element_revision r ON r.id = h.revision_id
            WHERE h.draft_id = %s AND r.deleted_at IS NULL
            ORDER BY e.kind, e.local_name
        """, (draft_id,))
    ]
    snapshot = {
        "packageKey": draft[5],
        "namespace": draft[6],
        "packageId": str(draft[7]),
        "draftId": str(draft[0]),
        "etag": draft[1],
        "status": draft[2],
        "layout": draft[3],
        "basedOnReleaseId": str(draft[4]) if draft[4] else None,
        "imports": store.draft_imports(conn, draft_id),
        "revisions": revisions,
        "objectTypes": store.load_object_types(conn, [draft_id]),
        "properties": store.load_properties(conn, draft_id),
        "linkTypes": store.load_link_types(conn, [draft_id]),
        "interfaces": store.load_interfaces(conn, [draft_id]),
        "functions": _kind_rows(conn, draft_id, "function"),
        "actions": _kind_rows(conn, draft_id, "action"),
        "scenarios": _kind_rows(conn, draft_id, "scenario"),
        "constraints": store.load_constraints(conn, draft_id),
        "resolvers": _resolvers(conn, draft_id),
        "bindings": _bindings(conn, draft_id),
        "dataBindings": _data_bindings(conn, draft_id),
        "queryRoutes": _query_routes(conn, draft_id),
    }
    return snapshot


def _kind_rows(conn: Connection[TupleRow], draft_id: UUID, kind: str) -> list[dict[str, Any]]:
    table = {"function": "function_def", "action": "action_def", "scenario": "scenario"}[kind]
    if conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] is None:
        return []
    rows = conn.execute("""
        SELECT e.id, e.local_name, r.id, r.label
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        WHERE h.draft_id = %s AND e.kind = %s AND r.deleted_at IS NULL
    """, (draft_id, kind)).fetchall()
    items = []
    for element_id, local_name, revision_id, label in rows:
        item = {"elementId": str(element_id), "localName": local_name, "revisionId": str(revision_id), "label": label}
        if kind == "function":
            payload = conn.execute(
                "SELECT side_effect, roles, adapter FROM function_def WHERE revision_id = %s", (revision_id,),
            ).fetchone()
            item.update({"sideEffect": payload[0], "roles": payload[1], "adapter": payload[2]})
        elif kind == "action":
            payload = conn.execute(
                "SELECT risk, roles, adapter FROM action_def WHERE revision_id = %s", (revision_id,),
            ).fetchone()
            item.update({"risk": payload[0], "roles": payload[1], "adapter": payload[2]})
        else:
            payload = conn.execute("""
                SELECT roles, include_type_ids, include_property_ids, include_link_ids,
                       include_function_ids, include_action_ids, relation_paths
                FROM scenario WHERE revision_id = %s
            """, (revision_id,)).fetchone()
            item.update({
                "scenarioKey": local_name,
                "roles": payload[0],
                "includeTypeIds": [str(value) for value in payload[1]],
                "includePropertyIds": [str(value) for value in payload[2]],
                "includeLinkIds": [str(value) for value in payload[3]],
                "includeFunctionIds": [str(value) for value in payload[4]],
                "includeActionIds": [str(value) for value in payload[5]],
                "relationPaths": payload[6],
            })
        items.append(item)
    return items


def _resolvers(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    if conn.execute("SELECT to_regclass('public.object_resolver')").fetchone()[0] is None:
        return []
    rows = conn.execute("""
        SELECT e.id, o.exact_function_id, o.list_function_id, o.filter_map, o.result_map
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN object_resolver o ON o.revision_id = h.revision_id
        WHERE h.draft_id = %s AND e.kind = 'object_type'
    """, (draft_id,)).fetchall()
    return [{
        "objectTypeId": str(object_id),
        "exactFunctionId": str(exact) if exact else None,
        "listFunctionId": str(listed) if listed else None,
        "filterMap": filters,
        "resultMap": results,
    } for object_id, exact, listed, filters, results in rows]


def _data_bindings(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    from app.persistence.query_routes import load_data_bindings
    return load_data_bindings(conn, draft_id)


def _query_routes(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    from app.persistence.query_routes import load_query_routes
    return load_query_routes(conn, draft_id)


def _bindings(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    if conn.execute("SELECT to_regclass('public.relation_binding')").fetchone()[0] is None:
        return []
    rows = conn.execute("""
        SELECT e.id, b.resolver_kind, b.direction, src.owner_type_id, dst.owner_type_id,
               src.id, dst.id, src.local_name, dst.local_name
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN relation_binding b ON b.revision_id = h.revision_id
        JOIN element src ON src.id = b.source_key_id
        JOIN element dst ON dst.id = b.target_key_id
        WHERE h.draft_id = %s AND e.kind = 'link_type'
    """, (draft_id,)).fetchall()
    return [{
        "linkTypeId": str(link_id), "kind": kind, "direction": direction,
        "sourceTypeId": str(source), "targetTypeId": str(target),
        "sourceKeyId": str(source_key), "targetKeyId": str(target_key),
        "sourceProperty": source_property, "targetPrimaryKey": target_primary_key,
    } for link_id, kind, direction, source, target, source_key, target_key, source_property, target_primary_key in rows]
