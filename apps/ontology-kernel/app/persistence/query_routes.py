"""Load draft query routes for snapshot and publish."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem
from app.persistence.draft_change_scope import DraftScope

QUERY_ROUTE_KINDS = {"create_query_route", "put_query_route", "inherit_query_route"}


def plan_query_route(conn: Connection[TupleRow], scope: DraftScope, package_id: UUID, operation: dict) -> dict:
    from app.persistence.draft_model import name_taken
    from app.persistence.draft_model_changes import live_object

    if conn.execute("SELECT to_regclass('public.query_route_def')").fetchone()[0] is None:
        raise GovernanceProblem("dependency_unavailable", "查询路由尚未迁移")
    inherit = operation["kind"] == "inherit_query_route"
    scope_name = "object" if inherit else operation.get("scope") or "object"
    channel = operation.get("channel")
    if scope_name not in {"domain", "object"} or (not inherit and channel not in {"api", "sql"}):
        raise GovernanceProblem("validation_error", "路由范围或渠道不正确")
    object_id = None
    if scope_name == "object":
        try:
            object_id = UUID(str(operation.get("objectTypeId")))
        except ValueError as error:
            raise GovernanceProblem("validation_error", "对象路由缺少有效对象 ID") from error
        if live_object(conn, scope, object_id)[4] != scope.target.id:
            raise GovernanceProblem("not_authorized", "不能更改导入对象的路由")
    local_name = f"ObjectRoute{object_id.hex}" if object_id else "DomainRoute"
    head = _route_head(conn, package_id, scope.target.id, local_name)
    live = bool(head and head[1] and not head[2])
    if inherit and not live:
        raise GovernanceProblem("draft_conflict", "此对象没有可清除的路由覆盖")
    if not head and name_taken(conn, package_id, local_name, None):
        raise GovernanceProblem("validation_error", "路由标识已被其他定义占用")
    kind = "inherit_query_route" if inherit else "put_query_route" if live else "create_query_route"
    element_id = head[0] if head else uuid4()
    return {
        "kind": kind, "draftId": str(scope.target.id), "elementId": str(element_id),
        "baseRevisionId": str(head[1]) if head and head[1] else None,
        "reuseElement": bool(head), "scope": scope_name, "channel": channel,
        "objectTypeId": str(object_id) if object_id else None,
        "localName": local_name, "label": operation.get("label") or local_name,
    }


def _route_head(conn: Connection[TupleRow], package_id: UUID, draft_id: UUID, local_name: str) -> tuple | None:
    return conn.execute("""
        SELECT e.id, h.revision_id, r.deleted_at
        FROM element e
        LEFT JOIN draft_element h ON h.element_id = e.id AND h.draft_id = %s
        LEFT JOIN element_revision r ON r.id = h.revision_id
        WHERE e.package_id = %s AND e.kind = 'query_route' AND e.local_name = %s
    """, (draft_id, package_id, local_name)).fetchone()


def apply_query_route(
    conn: Connection[TupleRow], scope: DraftScope, package_id: UUID, operation: dict,
    insert_revision: Callable[..., UUID], put_head: Callable[..., None],
) -> list[dict]:
    element_id = UUID(operation["elementId"])
    deleted = operation["kind"] == "inherit_query_route"
    if not operation["reuseElement"]:
        conn.execute("""
            INSERT INTO element (id, package_id, kind, local_name) VALUES (%s, %s, 'query_route', %s)
        """, (element_id, package_id, operation["localName"]))
    parent = operation["baseRevisionId"]
    revision = insert_revision(
        conn, package_id, scope.target.id, element_id, operation["label"],
        UUID(parent) if parent else None, deleted=deleted,
    )
    if not deleted:
        conn.execute("""
            INSERT INTO query_route_def (revision_id, scope, object_type_id, channel) VALUES (%s, %s, %s, %s)
        """, (revision, operation["scope"], operation["objectTypeId"], operation["channel"]))
    put_head(conn, scope.target.id, element_id, revision)
    return [{"elementId": str(element_id), "revisionId": str(revision), "kind": "query_route"}]


def load_query_routes(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    if conn.execute("SELECT to_regclass('public.query_route_def')").fetchone()[0] is None:
        return []
    rows = conn.execute("""
        SELECT d.scope, d.object_type_id, d.channel
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN query_route_def d ON d.revision_id = r.id
        WHERE h.draft_id = %s AND e.kind = 'query_route' AND r.deleted_at IS NULL
        ORDER BY d.scope, d.object_type_id
    """, (draft_id,)).fetchall()
    return [
        {
            "scope": scope,
            "objectTypeId": str(object_id) if object_id else None,
            "channel": channel,
        }
        for scope, object_id, channel in rows
    ]


def load_data_bindings(conn: Connection[TupleRow], draft_id: UUID) -> list[dict[str, Any]]:
    if conn.execute("SELECT to_regclass('public.data_binding')").fetchone()[0] is None:
        return []
    has_catalog = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'data_binding' AND column_name = 'table_id'
        """
    ).fetchone()
    catalog_select = ", b.table_id, b.snapshot_id, b.column_id, b.column_name" if has_catalog else ", NULL, NULL, NULL, NULL"
    rows = conn.execute(f"""
        SELECT e.id, b.target_kind, b.target_id, b.path, owner.owner_type_id, r.id
               {catalog_select}
        FROM draft_element h
        JOIN element e ON e.id = h.element_id
        JOIN element_revision r ON r.id = h.revision_id
        JOIN data_binding b ON b.revision_id = r.id
        LEFT JOIN element owner ON owner.id = b.target_id
        WHERE h.draft_id = %s AND e.kind = 'data_binding' AND r.deleted_at IS NULL
    """, (draft_id,)).fetchall()
    items = []
    for row in rows:
        items.append({
            "elementId": str(row[0]),
            "targetKind": row[1],
            "targetId": str(row[2]),
            "path": row[3],
            "ownerTypeId": str(row[4]) if row[4] else None,
            "revisionId": str(row[5]),
            "tableId": row[6],
            "snapshotId": str(row[7]) if row[7] else None,
            "columnId": row[8],
            "columnName": row[9],
        })
    return items


def sql_bindings_ready(snapshot: dict[str, Any], object_type_id: str) -> bool:
    object_type = next((item for item in snapshot.get("objectTypes", []) if item["elementId"] == object_type_id), None)
    key_property = (object_type or {}).get("primaryKeyPropertyId")
    if not key_property:
        return False
    return any(
        item.get("ownerTypeId") == object_type_id and item.get("targetKind") == "property"
        and item.get("targetId") == key_property and item.get("tableId") == "itsm.ws_order_instance"
        and item.get("columnName") == "number" and item.get("columnId") and item.get("snapshotId")
        for item in snapshot.get("dataBindings", [])
    )
