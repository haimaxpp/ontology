"""Joint Core + ITSM checks against frozen member snapshots."""

from __future__ import annotations

from typing import Any

from app.release.gates import normalize_item
from app.release.snapshot import CORE_B


def validate_members(members: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    core = members.get("core") or {}
    itsm = members.get("itsm") or {}
    items = [
        _parse(members),
        _space_deps(core, itsm),
        _meta_complete(members),
        _mapping(members),
        _sql_bindings(members),
        _shacl(members),
        normalize_item("reasoning", "na", "P1 默认不适用", required=False, applicable=False),
        _registry(members),
        _canvas(members),
        _core_a(core),
        _core_b(core),
        _deferred(members),
        _no_dup_person(itsm),
        _coverage(core, itsm),
    ]
    present = {item["key"] for item in items}
    for key in ("parse", "core_a"):
        if key not in present:
            items.append(normalize_item(key, "skipped", "必检缺失", required=True, applicable=True))
    return items


def _parse(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if set(members) != {"core", "itsm"}:
        return normalize_item("parse", "fail", "在线成员必须恰为 core 与 itsm", required=True, applicable=True)
    for snapshot in members.values():
        ids = [item["elementId"] for item in snapshot.get("revisions", [])]
        if len(ids) != len(set(ids)):
            return normalize_item("parse", "fail", "elementId 到 revisionId 必须唯一", required=True, applicable=True)
    return normalize_item("parse", "pass", "", required=True, applicable=True)


def _space_deps(core: dict[str, Any], itsm: dict[str, Any]) -> dict[str, Any]:
    if "core" in (core.get("imports") or []):
        return normalize_item("space_deps", "fail", "Core 不得 imports Domain 或自身", required=True, applicable=True)
    if "core" not in (itsm.get("imports") or []):
        return normalize_item("space_deps", "fail", "itsm 必须 imports Core", required=True, applicable=True)
    return normalize_item("space_deps", "pass", "", required=True, applicable=True)


def _meta_complete(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    for snapshot in members.values():
        for item in snapshot.get("objectTypes", []):
            if not item.get("primaryKey"):
                return normalize_item("meta_complete", "fail", f"{item.get('localName')} 缺少主键", required=True, applicable=True)
    return normalize_item("meta_complete", "pass", "", required=True, applicable=True)


def _sql_bindings(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from app.adapters.middle_platform.read_plan import compile_incident_plan
    from app.model.draft_changes import GovernanceProblem
    from app.runtime.read_routing import resolve_query_route

    blocked = []
    for snapshot in members.values():
        registry = {"queryRoutes": snapshot.get("queryRoutes") or []}
        for item in snapshot.get("objectTypes") or []:
            type_id = str(item["elementId"])
            if resolve_query_route(registry, type_id) != "sql":
                continue
            try:
                compile_incident_plan(snapshot, item)
            except GovernanceProblem as problem:
                blocked.append(f"{item.get('localName') or type_id}：{problem}")
    if blocked:
        return normalize_item("sql_bindings", "fail", "SQL 路由不可编译：" + "；".join(blocked), required=True, applicable=True)
    return normalize_item("sql_bindings", "pass", "", required=False, applicable=True)


def _mapping(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    bound = {item["linkTypeId"] for snapshot in members.values() for item in snapshot.get("bindings", [])}
    required_links = []
    for snapshot in members.values():
        for link in snapshot.get("linkTypes", []):
            if link["localName"] in {"assignedTo", "worksIn"}:
                required_links.append(link)
    missing = [link["localName"] for link in required_links if link["elementId"] not in bound]
    if missing:
        return normalize_item("mapping", "fail", "必需关系未绑定：" + "、".join(missing), required=True, applicable=True)
    resolvers = {item["objectTypeId"] for snapshot in members.values() for item in snapshot.get("resolvers", [])}
    for snapshot in members.values():
        for item in snapshot.get("objectTypes", []):
            if item["localName"] in {"Employee", "Organization", "Incident"} and item["elementId"] not in resolvers:
                return normalize_item("mapping", "fail", f"{item['localName']} 缺少解析器", required=True, applicable=True)
    return normalize_item("mapping", "pass", "", required=True, applicable=True)


def _shacl(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if any(not snapshot.get("objectTypes") for snapshot in members.values()):
        return normalize_item("shacl", "fail", "必检形状无法从空模型编译", required=True, applicable=True)
    return normalize_item("shacl", "pass", "", required=True, applicable=True)


def _registry(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    functions = [item for snapshot in members.values() for item in snapshot.get("functions", [])]
    if not functions:
        return normalize_item("registry", "fail", "未登记只读 Function", required=True, applicable=True)
    for item in functions:
        if item.get("sideEffect") is not False:
            return normalize_item("registry", "fail", "Function 必须只读", required=True, applicable=True)
        if not item.get("roles"):
            return normalize_item("registry", "fail", "能力角色为空，不能发布", required=True, applicable=True)
    for item in (item for snapshot in members.values() for item in snapshot.get("actions", [])):
        if not item.get("roles"):
            return normalize_item("registry", "fail", "能力角色为空，不能发布", required=True, applicable=True)
    return normalize_item("registry", "pass", "", required=True, applicable=True)


def _canvas(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    for snapshot in members.values():
        names = {item["localName"] for item in snapshot.get("objectTypes", [])}
        if snapshot.get("packageKey") == "core" and not {"Employee", "Organization"} <= names:
            return normalize_item("canvas_consistency", "fail", "Core 画布缺少员工或组织", required=True, applicable=True)
    return normalize_item("canvas_consistency", "pass", "", required=True, applicable=True)


def _core_a(core: dict[str, Any]) -> dict[str, Any]:
    types = {item["localName"]: item for item in core.get("objectTypes", [])}
    employee = types.get("Employee")
    organization = types.get("Organization")
    if not employee or employee.get("primaryKey") != "employeeCode":
        return normalize_item("core_a", "fail", "Employee.employeeCode 必须是字符串主键", required=True, applicable=True)
    if not organization or organization.get("primaryKey") != "orgCode":
        return normalize_item("core_a", "fail", "Organization.orgCode 必须是字符串主键", required=True, applicable=True)
    for item in (employee, organization):
        props = {prop["name"] for prop in item.get("properties") or []}
        if "name" not in props:
            return normalize_item("core_a", "fail", f"{item['localName']}.name 缺失", required=True, applicable=True)
    links = {item["localName"] for item in core.get("linkTypes", [])}
    if "worksIn" not in links:
        return normalize_item("core_a", "fail", "缺少 worksIn", required=True, applicable=True)
    if "partOf" not in links:
        return normalize_item("core_a", "fail", "缺少 partOf", required=True, applicable=True)
    return normalize_item("core_a", "pass", "", required=True, applicable=True)


def leftover_legacy_core_types(core: dict[str, Any]) -> list[str]:
    names = {item["localName"] for item in core.get("objectTypes", [])}
    return [name for name in CORE_B if name in names]


def _core_b(core: dict[str, Any]) -> dict[str, Any]:
    leftover = leftover_legacy_core_types(core)
    message = "ADR-006：新发布不再要求客户/合同/产品/订单/项目/资产骨架"
    if leftover:
        message += "；草稿仍保留历史类型：" + "、".join(leftover) + "，不自动删除稳定 ID"
    return normalize_item("core_b", "na", message, required=False, applicable=False)


def _deferred(members: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return normalize_item("deferred", "warn", "未承诺的扩展域接入不对外暴露", required=False, applicable=True)


def _no_dup_person(itsm: dict[str, Any]) -> dict[str, Any]:
    names = {item["localName"] for item in itsm.get("objectTypes", [])}
    if names & {"Employee", "Organization"}:
        return normalize_item("no_dup_person", "fail", "Domain 不得平行定义员工或组织", required=True, applicable=True)
    return normalize_item("no_dup_person", "pass", "", required=True, applicable=True)


def _coverage(core: dict[str, Any], itsm: dict[str, Any]) -> dict[str, Any]:
    names = {item["localName"] for item in core.get("objectTypes", [])} | {
        item["localName"] for item in itsm.get("objectTypes", [])
    }
    if {"Employee", "Organization", "Incident"} <= names:
        return normalize_item("pq_aq_coverage", "pass", "", required=False, applicable=True)
    return normalize_item("pq_aq_coverage", "warn", "必达剧本锚点不完整", required=False, applicable=True)
