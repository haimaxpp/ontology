"""Read-only mapping inventory and request preview. Portal cannot write here."""

from __future__ import annotations

from typing import Any

from psycopg import Connection
from psycopg.rows import TupleRow

from app.adapters.middle_platform.read_plan import compile_incident_plan
from app.model.draft_changes import GovernanceProblem
from app.persistence import draft_model as store
from app.persistence.query_routes import load_data_bindings, load_query_routes
from app.runtime.read_routing import resolve_query_route
from app.runtime.registry import load_active_registry

CONNECTIONS = (
    {"alias": "itsm-catalog", "purpose": "中台目录元数据", "scope": "表列定义", "status": "未联调"},
    {"alias": "itsm-sql-readonly", "purpose": "中台只读实例查询", "scope": "已发布对象与字段", "status": "未联调"},
    {"alias": "itsm-api", "purpose": "ITSM 业务 API", "scope": "精确读、列表与动作", "status": "未联调"},
    {"alias": "core-api", "purpose": "主数据业务 API", "scope": "组织与员工", "status": "未联调"},
)


def _live_registry(conn: Connection[TupleRow]) -> dict[str, Any] | None:
    try:
        return load_active_registry(conn)
    except GovernanceProblem:
        return None


def _channel(routes: list[dict[str, Any]], type_id: str, package_key: str) -> tuple[str, str]:
    registry = {"queryRoutes": [{**item, "packageKey": package_key} for item in routes]}
    channel = resolve_query_route(registry, type_id, package_key)
    inheritance = "default"
    for item in routes:
        if item.get("scope") == "object" and str(item.get("objectTypeId") or "") == type_id:
            return channel, "object"
        if item.get("scope") == "domain":
            inheritance = "domain"
    return channel, inheritance


def _draft_api_resolver(conn: Connection[TupleRow], revision_id: str) -> tuple[str | None, str | None]:
    if not conn.execute("SELECT to_regclass('public.object_resolver')").fetchone()[0]:
        return None, None
    resolver = conn.execute(
        "SELECT exact_function_id, list_function_id FROM object_resolver WHERE revision_id = %s",
        (revision_id,),
    ).fetchone()
    exact, listed = resolver or (None, None)
    return str(exact) if exact else None, str(listed) if listed else None


def _binding_signature(bindings: list[dict[str, Any]]) -> set[tuple]:
    return {
        tuple(item.get(key) for key in ("targetKind", "targetId", "path", "tableId", "columnId", "snapshotId"))
        for item in bindings
    }


def inventory(
    conn: Connection[TupleRow], package_key: str | None, query: str, route: str | None,
    *, visible_packages: set[str],
) -> dict[str, Any]:
    visible = [item for item in store.list_live_packages(conn) if item.package_key in visible_packages]
    packages = [item.package_key for item in visible if package_key is None or item.package_key == package_key]
    live = _live_registry(conn)
    items = []
    for key in packages:
        draft = store.find_working_draft(conn, key)
        objects = store.load_object_types(conn, store.visible_draft_ids(conn, draft.id))
        properties = store.load_properties(conn, draft.id)
        bindings = load_data_bindings(conn, draft.id)
        routes = load_query_routes(conn, draft.id)
        for obj in objects:
            if obj["packageKey"] not in visible_packages:
                continue
            type_id = obj["elementId"]
            owner_draft = draft if obj["packageKey"] == key else store.find_working_draft(conn, obj["packageKey"])
            owner_routes = routes if obj["packageKey"] == key else load_query_routes(conn, owner_draft.id)
            owner_bindings = bindings if obj["packageKey"] == key else load_data_bindings(conn, owner_draft.id)
            owner_properties = properties if obj["packageKey"] == key else store.load_properties(conn, owner_draft.id)
            owned = [prop for prop in owner_properties if prop["ownerTypeId"] == type_id]
            bound = [
                item for item in owner_bindings
                if item.get("ownerTypeId") == type_id or item.get("targetId") in {prop["elementId"] for prop in owned}
            ]
            draft_channel, inheritance = _channel(owner_routes, type_id, obj["packageKey"])
            domain_channel = next((item["channel"] for item in owner_routes if item["scope"] == "domain"), "api")
            live_channel, live_inheritance = "unpublished", None
            live_bindings = []
            if live is not None and type_id in live["types"]:
                live_routes = [item for item in live.get("queryRoutes", []) if item.get("packageKey") == obj["packageKey"]]
                live_channel, live_inheritance = _channel(live_routes, type_id, obj["packageKey"])
                live_bindings = [
                    binding for binding in live.get("dataBindings", [])
                    if binding.get("packageKey") == obj["packageKey"] and binding.get("ownerTypeId") == type_id
                ]
            tables = sorted({str(item.get("tableId") or "") for item in bound if item.get("tableId")})
            api_resolver = _draft_api_resolver(conn, obj["revisionId"])
            published_resolver = ((live or {}).get("resolvers") or {}).get(type_id, {})
            resolver_changed = api_resolver != (published_resolver.get("exactFunctionId"), published_resolver.get("listFunctionId"))
            instance_source = "configured" if any(api_resolver) else "none"
            row = {
                "packageKey": obj["packageKey"],
                "typeId": type_id,
                "localName": obj["localName"],
                "label": obj["label"],
                "qualifiedName": f"{obj['packageKey']}:{obj['localName']}",
                "imported": obj["packageKey"] != key,
                "tables": tables,
                "boundCount": len(bound),
                "propertyCount": obj.get("propertyCount") or len(owned),
                "draftChannel": draft_channel,
                "liveChannel": live_channel,
                "instanceSource": instance_source,
                "routeCategory": "none" if draft_channel == "api" and instance_source == "none" else draft_channel,
                "inheritance": inheritance,
                "domainChannel": domain_channel,
                "pendingPublish": (live_channel == "unpublished" or draft_channel != live_channel
                                   or inheritance != live_inheritance or resolver_changed
                                   or _binding_signature(bound) != _binding_signature(live_bindings)),
                "draftId": str(owner_draft.id),
                "etag": owner_draft.etag,
            }
            haystack = " ".join([
                row["label"] or "", row["localName"] or "", row["qualifiedName"], " ".join(tables),
            ]).lower()
            if query and query.lower() not in haystack:
                continue
            if route not in {None, "all", ""} and route != row["routeCategory"]:
                continue
            items.append(row)
    return {
        "releaseSetId": None if live is None else live["releaseSetId"],
        "draftVersions": [
            {"packageKey": item.package_key, "draftId": str(item.id), "etag": item.etag}
            for item in visible
        ],
        "items": items,
        "nextCursor": None,
    }


def preview_request(
    conn: Connection[TupleRow], body: dict[str, Any], *, visible_packages: set[str],
) -> dict[str, Any]:
    type_id = body["typeId"]
    mode = body["mode"]
    for package in store.list_live_packages(conn):
        if package.package_key not in visible_packages:
            continue
        objects = store.load_object_types(conn, [package.id])
        item = next((obj for obj in objects if obj["elementId"] == type_id), None)
        if item is not None:
            return _preview_draft(conn, body, package, item, mode)
    raise GovernanceProblem("not_found", "可见草稿中没有该对象类型")


def _preview_draft(
    conn: Connection[TupleRow], body: dict[str, Any], package: store.WorkingDraft, item: dict, mode: str,
) -> dict[str, Any]:
    draft_id = body.get("draftId")
    if draft_id and str(package.id) != draft_id:
        raise GovernanceProblem("draft_conflict", "预览草稿与对象所属草稿不一致")
    if body.get("etag") is not None and body["etag"] != package.etag:
        raise GovernanceProblem("draft_conflict", "草稿已变化", etag=package.etag)
    channel, _ = _channel(load_query_routes(conn, package.id), item["elementId"], item["packageKey"])
    statement, reason = None, None
    if channel == "api":
        exact, listed = _draft_api_resolver(conn, item["revisionId"])
        if not (exact if mode == "exact" else listed):
            reason = "没有配置该查询方式所需的业务 API 解析器。"
    if channel == "sql":
        snapshot = {
            "objectTypes": [item], "properties": store.load_properties(conn, package.id),
            "dataBindings": load_data_bindings(conn, package.id),
        }
        try:
            statement = compile_incident_plan(snapshot, item).statement(mode=mode)
        except GovernanceProblem as problem:
            reason = str(problem)
    local_name = item["localName"]
    summary = (
        f"草稿范围暂不能按 {channel} 读取 {local_name}。" if reason else
        f"草稿范围按 {channel} 读取 {local_name}；查询浏览仍只使用当前上线集合。"
    )
    return {
        "scope": "draft", "channel": channel, "summary": summary, "statementTemplate": statement,
        "reason": reason, "releaseSetId": None, "mode": mode,
    }


def connections() -> dict[str, Any]:
    return {"items": [dict(item) for item in CONNECTIONS], "environment": "sample"}
