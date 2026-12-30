"""Bounded traversal over released, scenario-visible links."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from app.model.draft_changes import GovernanceProblem
from app.runtime.read_permissions import project_fields

MAX_GRAPH_NODES = 12
MAX_LINK_TARGETS = 5
_STOP_MESSAGES = {
    "adapter_error": "关系目标读取失败",
    "adapter_not_ready": "关系目标的数据通道未就绪",
    "catalog_stale": "目标中台 SQL 映射与最新目录不兼容，已停止此分支",
    "missing_key": "关系未绑定或缺少稳定业务键",
    "not_authorized": "关系目标不在当前可读范围内",
    "not_found": "关系目标未登记或不存在",
    "truncated": "已达到图谱节点或关系数量上限",
}


@dataclass(frozen=True)
class DirectedLink:
    id: str
    name: str
    direction: str
    source: str
    target: str


@dataclass(frozen=True)
class Visit:
    type: dict[str, Any]
    key: str
    record: dict[str, Any]
    channel: str
    as_of: str | None = None

    @property
    def identity(self) -> tuple[str, str]:
        return self.type["elementId"], self.key


@dataclass(frozen=True, slots=True)
class Neighbors:
    visits: tuple[Visit, ...] = ()
    truncated: bool = False


def declared_paths(registry: dict, scenario: dict) -> Iterator[tuple[DirectedLink, ...]]:
    included = set(scenario.get("includeLinkIds") or [])
    links = registry["links"]
    for path in scenario.get("relationPaths") or []:
        hops = []
        for raw in path:
            link_id = raw.get("linkTypeId")
            direction = raw.get("direction")
            if link_id not in included or link_id not in links or direction not in {"forward", "reverse"}:
                break
            link = links[link_id]
            pair = (link["sourceTypeId"], link["targetTypeId"])
            source, target = pair if direction == "forward" else pair[::-1]
            if hops and hops[-1].target != source:
                break
            hops.append(DirectedLink(link_id, link["localName"], direction, source, target))
        else:
            if hops:
                yield tuple(hops)


def key_binding(registry: dict, hop: DirectedLink, *, inverted: bool = False) -> dict[str, Any]:
    binding = registry.get("bindings", {}).get(hop.id) or {}
    source, target = (hop.target, hop.source) if inverted else (hop.source, hop.target)
    direction = "forward" if inverted else hop.direction
    properties = registry["properties"]
    source_key = properties.get(binding.get("sourceKeyId")) or {}
    target_key = properties.get(binding.get("targetKeyId")) or {}
    primary = registry["types"].get(target, {}).get("primaryKeyPropertyId")
    if not (
        binding.get("kind") == "key" and binding.get("direction") == direction
        and binding.get("sourceTypeId") == source and binding.get("targetTypeId") == target
        and source_key.get("ownerTypeId") == source and target_key.get("ownerTypeId") == target
        and source_key.get("localName") == binding.get("sourceProperty")
        and target_key.get("localName") == binding.get("targetPrimaryKey")
        and primary and binding.get("targetKeyId") == primary
    ):
        raise GovernanceProblem("missing_key", "当前集合未发布可用的关系键绑定")
    return binding


def stop_reason(hop: DirectedLink, origin: Visit, code: str) -> dict[str, str]:
    safe = code if code in _STOP_MESSAGES else "adapter_error"
    return {"linkTypeId": hop.id, "fromId": origin.key, "code": safe, "message": _STOP_MESSAGES[safe]}


def build_graph(
    registry: dict,
    scenario: dict,
    root: Visit,
    depth: int,
    load_neighbors: Callable[[Visit, DirectedLink], Neighbors],
) -> dict[str, Any]:
    paths = tuple(dict.fromkeys(
        path for path in declared_paths(registry, scenario) if path[0].source == root.identity[0]
    ))
    visited = {root.identity: root}
    edges = {}
    stops = {}
    cache: dict[tuple[tuple[str, str], DirectedLink], tuple[Visit, ...]] = {}
    frontier = [(root, path) for path in paths]
    for _ in range(depth):
        next_frontier = []
        for origin, (hop, *remaining) in frontier:
            branch = (origin.identity, hop)
            if branch not in cache:
                try:
                    targets = load_neighbors(origin, hop)
                except GovernanceProblem as problem:
                    stops[branch] = stop_reason(hop, origin, problem.code)
                    targets = Neighbors()
                if targets.truncated or len(targets.visits) > MAX_LINK_TARGETS:
                    stops[branch] = stop_reason(hop, origin, "truncated")
                cache[branch] = targets.visits[:MAX_LINK_TARGETS]
            for target in cache[branch]:
                if target.identity not in visited and len(visited) >= MAX_GRAPH_NODES:
                    stops[branch] = stop_reason(hop, origin, "truncated")
                    break
                visited.setdefault(target.identity, target)
                edges[hop.id, origin.identity, target.identity] = {
                    "linkTypeId": hop.id, "from": origin.key, "to": target.key,
                }
                if remaining:
                    next_frontier.append((target, tuple(remaining)))
        frontier = next_frontier
    return {
        "nodes": [
            {
                "typeId": node.identity[0], "id": node.key,
                "fields": project_fields(registry, scenario, node.type, node.record, channel=node.channel),
                "channel": node.channel, "asOf": node.as_of,
            }
            for node in visited.values()
        ],
        "edges": list(edges.values()), "stops": list(stops.values()),
        "truncated": any(stop["code"] == "truncated" for stop in stops.values()),
    }
