"""Resolve published query channels. Drafts and unpublished sets never apply."""

from __future__ import annotations

from typing import Any


def resolve_query_route(
    registry: dict[str, Any], object_type_id: str, package_key: str | None = None,
) -> str:
    routes = [
        item for item in registry.get("queryRoutes") or []
        if not item.get("draft")
        and (package_key is None or not item.get("packageKey") or item.get("packageKey") == package_key)
    ]
    object_id = str(object_type_id)
    for item in routes:
        if item.get("scope") == "object" and str(item.get("objectTypeId") or "") == object_id:
            channel = item.get("channel")
            if channel in {"api", "sql"}:
                return channel
    for item in routes:
        if item.get("scope") == "domain" and item.get("channel") in {"api", "sql"}:
            return str(item["channel"])
    return "api"


def type_id_for(registry: dict[str, Any], package_key: str, local_name: str) -> str | None:
    matched = [
        str(item["elementId"])
        for item in registry.get("types", {}).values()
        if item.get("localName") == local_name and item.get("packageKey") == package_key
    ]
    if len(matched) == 1:
        return matched[0]
    fallback = [
        str(item["elementId"])
        for item in registry.get("types", {}).values()
        if item.get("localName") == local_name
    ]
    return fallback[0] if len(fallback) == 1 else None
