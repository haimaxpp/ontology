"""Load the active release-set registry. Drafts and labels are never execution sources."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow

from app.model.draft_changes import GovernanceProblem


def load_active_registry(conn: Connection[TupleRow]) -> dict[str, Any]:
    if conn.execute("SELECT to_regclass('public.runtime_pointer')").fetchone()[0] is None:
        raise GovernanceProblem("dependency_unavailable", "尚未配置运行集合")
    pointer = conn.execute(
        "SELECT release_set_id, pointer_version FROM runtime_pointer WHERE label = 'current'",
    ).fetchone()
    if pointer is None:
        raise GovernanceProblem("release_changed", "当前没有活动运行集合")
    members = conn.execute("""
        SELECT p.package_key, r.id, r.version, r.registry_json
        FROM release_set_member m
        JOIN release r ON r.id = m.release_id
        JOIN package p ON p.id = m.package_id
        WHERE m.release_set_id = %s
        ORDER BY p.package_key
    """, (pointer[0],)).fetchall()
    if {row[0] for row in members} != {"core", "itsm"}:
        raise GovernanceProblem("release_changed", "活动集合成员不完整，拒绝加载")
    packages = {}
    functions: dict[str, dict[str, Any]] = {}
    actions: dict[str, dict[str, Any]] = {}
    scenarios: dict[str, dict[str, Any]] = {}
    types: dict[str, dict[str, Any]] = {}
    properties: dict[str, dict[str, Any]] = {}
    links: dict[str, dict[str, Any]] = {}
    resolvers: dict[str, dict[str, Any]] = {}
    bindings: dict[str, dict[str, Any]] = {}
    functions_by_id: dict[str, dict[str, Any]] = {}
    query_routes: list[dict[str, Any]] = []
    data_bindings: list[dict[str, Any]] = []
    tags = []
    for package_key, release_id, version, registry in members:
        tags.append(version)
        packages[package_key] = {
            "packageKey": package_key,
            "releaseId": str(release_id),
            "version": version,
            "registry": registry,
        }
        for item in registry.get("functions") or []:
            loaded = {**item, "packageKey": package_key}
            functions[f"{package_key}.{item['localName']}"] = loaded
            functions_by_id[str(item["elementId"])] = loaded
        for item in registry.get("resolvers") or []:
            resolvers[str(item["objectTypeId"])] = {**item, "packageKey": package_key}
        for item in registry.get("actions") or []:
            actions[f"{package_key}.{item['localName']}"] = {**item, "packageKey": package_key}
        for item in registry.get("scenarios") or []:
            scenarios[item.get("scenarioKey") or item["localName"]] = {**item, "packageKey": package_key}
        for item in registry.get("objectTypes") or []:
            types[item["elementId"]] = {**item, "packageKey": package_key}
        for item in registry.get("properties") or []:
            properties[item["elementId"]] = {**item, "packageKey": package_key}
        for item in registry.get("linkTypes") or []:
            links[item["elementId"]] = {**item, "packageKey": package_key}
        for item in registry.get("bindings") or []:
            bindings[str(item["linkTypeId"])] = {**item, "packageKey": package_key}
        for item in registry.get("queryRoutes") or []:
            query_routes.append({**item, "packageKey": package_key})
        for item in registry.get("dataBindings") or []:
            data_bindings.append({**item, "packageKey": package_key})
    release_tag = tags[0] if tags and len(set(tags)) == 1 else None
    return {
        "releaseSetId": str(pointer[0]),
        "pointerVersion": pointer[1],
        "releaseTag": release_tag,
        "packages": packages,
        "functions": functions,
        "actions": actions,
        "scenarios": scenarios,
        "types": types,
        "properties": properties,
        "links": links,
        "resolvers": resolvers,
        "bindings": bindings,
        "functionsById": functions_by_id,
        "queryRoutes": query_routes,
        "dataBindings": data_bindings,
    }


def require_scenario(registry: dict[str, Any], scenario_key: str, roles: frozenset[str]) -> dict[str, Any]:
    scenario = registry["scenarios"].get(scenario_key)
    if scenario is None:
        raise GovernanceProblem("not_authorized", "当前集合没有该场景")
    needed = set(scenario.get("roles") or [])
    if needed and not needed.intersection(roles):
        raise GovernanceProblem("not_authorized", "当前主体不满足场景角色门槛")
    return scenario


def require_function(
    registry: dict[str, Any], scenario: dict[str, Any], package_key: str, name: str, roles: frozenset[str],
) -> dict[str, Any]:
    function = registry["functions"].get(f"{package_key}.{name}")
    if function is None:
        raise GovernanceProblem("not_found", "当前集合未登记该 Function")
    if function.get("sideEffect") is not False:
        raise GovernanceProblem("not_authorized", "Function 必须只读")
    allowed = set(function.get("roles") or [])
    if not allowed or not allowed.intersection(roles):
        raise GovernanceProblem("not_authorized", "当前主体无权调用该能力")
    included = {str(item) for item in scenario.get("includeFunctionIds") or []}
    if str(function.get("elementId")) not in included:
        raise GovernanceProblem("not_authorized", "场景未包含该能力")
    return function
