"""Resolve released sample read capabilities without borrowing grants from another type."""

from __future__ import annotations

from typing import Any

from app.model.draft_changes import GovernanceProblem
from app.model.incident_fields import ASSIGNEE_KEYS, REPORTER_KEYS
from app.runtime.registry import require_function

_SAMPLE_EXACT = {
    ("core", "Employee"): "get_employee",
    ("core", "Organization"): "get_organization",
    ("itsm", "Incident"): "get_incident",
    ("itsm", "ConfigurationItem"): "get_configuration_item",
}


def require_type(registry: dict, scenario: dict, type_id: str) -> dict[str, Any]:
    item = registry["types"].get(type_id)
    if item is None:
        raise GovernanceProblem("not_found", "当前集合未登记该对象类型")
    if type_id not in (scenario.get("includeTypeIds") or []):
        raise GovernanceProblem("not_authorized", "场景未包含该对象类型")
    return item


def require_reader(
    registry: dict, scenario: dict, item: dict, roles: frozenset[str], mode: str = "exact",
) -> dict[str, Any]:
    owner, name = item["packageKey"], item["localName"]
    read_key = (owner, name)
    if mode == "exact":
        supported = _SAMPLE_EXACT.get(read_key)
    elif mode == "related":
        supported = "list_employees_by_org" if read_key == ("core", "Employee") else None
    else:
        supported = "query_incidents" if read_key == ("itsm", "Incident") else None
    resolver = registry.get("resolvers", {}).get(item["elementId"]) or {}
    function_id = resolver.get("exactFunctionId" if mode == "exact" else "listFunctionId")
    function = registry.get("functionsById", {}).get(function_id) or {}
    if not supported or function.get("localName") != supported or function.get("packageKey") != owner:
        raise GovernanceProblem("not_found", "当前集合未登记受支持的读取解析器")
    if mode == "related" and function.get("adapter") != "core.list_employees_by_org":
        raise GovernanceProblem("adapter_not_ready", "组织员工查询适配器未登记")
    require_function(registry, scenario, owner, supported, roles)
    return resolver


def relation_key_value(registry: dict, item: dict, record: dict, field: str, channel: str) -> Any:
    """Use only the published API alias for a current Incident personnel key."""
    if channel == "api" and (item["packageKey"], item["localName"]) == ("itsm", "Incident"):
        for source, semantic in (ASSIGNEE_KEYS, REPORTER_KEYS):
            if field == semantic:
                resolver = registry.get("resolvers", {}).get(item["elementId"]) or {}
                if (resolver.get("resultMap") or {}).get(source) != field:
                    return None
                return record.get(source)
    return record.get(field)


def project_fields(
    registry: dict, scenario: dict, item: dict, record: dict, *, channel: str = "api",
) -> dict[str, Any]:
    primary = item.get("primaryKey")
    included = set(scenario.get("includePropertyIds") or [])
    visible = {
        prop["localName"] for prop_id, prop in registry["properties"].items()
        if prop_id in included and prop.get("ownerTypeId") == item["elementId"]
    }
    resolver = registry.get("resolvers", {}).get(item["elementId"]) or {}
    aliases = resolver.get("resultMap") or {}
    if channel == "sql":
        # Physical plans already alias to the logical property, not the API field name.
        aliases = {field: field for field in aliases.values()}
    mapped = {
        field: record[source] for source, field in aliases.items()
        if field in visible and source in record
    }
    return {**mapped, **({primary: record[primary]} if primary in record else {})}
