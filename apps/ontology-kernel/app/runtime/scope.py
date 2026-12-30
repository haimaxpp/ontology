"""Crop catalog and Context Pack by registry ∩ scenario ∩ principal."""

from __future__ import annotations

from typing import Any

from app.config import settings
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.runtime.registry import require_scenario


def pick_scenario(registry: dict[str, Any], scenario_key: str | None, roles: frozenset[str]) -> dict[str, Any]:
    if scenario_key:
        return require_scenario(registry, scenario_key, roles)
    visible = []
    for key, scenario in registry["scenarios"].items():
        needed = set(scenario.get("roles") or [])
        if not needed or needed.intersection(roles):
            visible.append((key, scenario))
    if not visible:
        raise GovernanceProblem("not_authorized", "当前主体没有可用运行场景")
    visible.sort(key=lambda item: item[0])
    return visible[0][1]


def crop_capabilities(
    registry: dict[str, Any],
    scenario: dict[str, Any],
    principal: IdentityPrincipal,
    *,
    object_focus: dict[str, Any] | None = None,
) -> dict[str, Any]:
    include_types = {str(item) for item in scenario.get("includeTypeIds") or []}
    include_properties = {str(item) for item in scenario.get("includePropertyIds") or []}
    include_links = {str(item) for item in scenario.get("includeLinkIds") or []}
    include_functions = {str(item) for item in scenario.get("includeFunctionIds") or []}
    include_actions = {str(item) for item in scenario.get("includeActionIds") or []}
    focus_type = None
    if object_focus:
        focus_type = str(object_focus.get("type") or "")
        focus_package = str(object_focus.get("packageKey") or scenario.get("packageKey") or "")
    types = []
    for type_id, item in registry["types"].items():
        if type_id not in include_types:
            continue
        if focus_type and (item.get("localName") != focus_type or item.get("packageKey") != focus_package):
            continue
        types.append(_type_view(registry, item, include_properties, include_links, include_types))
    functions = []
    for function in registry["functions"].values():
        if str(function.get("elementId")) not in include_functions:
            continue
        allowed = set(function.get("roles") or [])
        if function.get("sideEffect") is not False or not allowed.intersection(principal.roles):
            continue
        functions.append({
            "packageKey": function["packageKey"],
            "localName": function["localName"],
            "name": function["localName"],
        })
    actions = []
    for action in registry["actions"].values():
        if str(action.get("elementId")) not in include_actions:
            continue
        allowed = set(action.get("roles") or [])
        if not allowed.intersection(principal.roles):
            continue
        actions.append({
            "packageKey": action["packageKey"],
            "localName": action["localName"],
            "name": action["localName"],
            "risk": action.get("risk"),
            "roles": list(action.get("roles") or []),
        })
    types.sort(key=lambda item: (item["packageKey"], item["localName"]))
    functions.sort(key=lambda item: (item["packageKey"], item["localName"]))
    actions.sort(key=lambda item: (item["packageKey"], item["localName"]))
    return {"types": types, "functions": functions, "actions": actions}


def catalog_payload(
    registry: dict[str, Any], scenario: dict[str, Any], principal: IdentityPrincipal,
) -> dict[str, Any]:
    cropped = crop_capabilities(registry, scenario, principal)
    return {
        "tools": [
            {"name": name, "sideEffect": name == "execute_action"}
            for name in settings.mcp_tools
        ],
        "releaseSetId": registry["releaseSetId"],
        "releaseTag": registry.get("releaseTag"),
        "scenarioKey": scenario.get("scenarioKey") or scenario.get("localName"),
        "functions": cropped["functions"],
        "actions": cropped["actions"],
        "environment": "sample",
        "scenarios": [
            {
                "scenarioKey": key,
                "packageKey": item.get("packageKey"),
                "title": item.get("title") or item.get("label") or key,
            }
            for key, item in sorted(registry["scenarios"].items())
            if not (item.get("roles") or []) or set(item.get("roles") or []).intersection(principal.roles)
        ],
    }


def context_pack_payload(
    registry: dict[str, Any],
    scenario: dict[str, Any],
    principal: IdentityPrincipal,
    *,
    object_focus: dict[str, Any] | None = None,
    trace_id: str,
) -> dict[str, Any]:
    cropped = crop_capabilities(registry, scenario, principal, object_focus=object_focus)
    return {
        "releaseSetId": registry["releaseSetId"],
        "releaseTag": registry.get("releaseTag"),
        "ontologyVersion": registry.get("releaseTag"),
        "scenarioKey": scenario.get("scenarioKey") or scenario.get("localName"),
        "types": cropped["types"],
        "functions": [item["name"] for item in cropped["functions"]],
        "actions": cropped["actions"],
        "constraintsNote": "完整单号禁止相似检索；E2 禁止业务写",
        "evidenceRequirements": ["读取须带来源、时间和 sample 环境"],
        "traceId": trace_id,
        "environment": "sample",
    }


def _type_view(
    registry: dict[str, Any],
    item: dict[str, Any],
    include_properties: set[str],
    include_links: set[str],
    include_types: set[str],
) -> dict[str, Any]:
    names = []
    for prop in registry["properties"].values():
        if prop.get("ownerTypeId") != item["elementId"]:
            continue
        if prop["elementId"] not in include_properties:
            continue
        names.append(prop["localName"])
    primary = item.get("primaryKey")
    if primary and primary not in names:
        names.append(primary)
    ordered = ([primary] if primary in names else []) + [name for name in names if name != primary]
    links = []
    for link_id, link in registry["links"].items():
        if link_id not in include_links:
            continue
        if link.get("sourceTypeId") != item["elementId"]:
            continue
        if link.get("targetTypeId") not in include_types:
            continue
        links.append(link["localName"])
    return {
        "packageKey": item["packageKey"],
        "localName": item["localName"],
        "iri": f"https://omp.local/ontology/{item['packageKey']}#{item['localName']}",
        "label": item.get("label") or item["localName"],
        "primaryKey": primary,
        "properties": ordered[:8],
        "links": sorted(links),
        "synonyms": [],
    }
