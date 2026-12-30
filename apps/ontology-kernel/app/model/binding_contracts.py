"""Locked P1-05 DTOs and contract checks for bindings, resolvers and scenarios.

These validators are the editing/publish contract. They do not persist drafts,
register HTTP routes, or execute source adapters.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

NAME_JOIN_KEYS = frozenset({
    "assigneeName",
    "displayName",
    "employeeName",
    "label",
    "name",
    "orgName",
})
REGISTERED_TRANSFORMS = frozenset({"as_string", "enum_map"})
READINESS = frozenset({"defined", "bound", "verified"})
ENVIRONMENTS = frozenset({"sample", "live"})
MAX_SCENARIO_HOPS = 3
# Syntax is not registration: the adapter catalog must still resolve a logical path.
_LOGICAL_PATH = re.compile(r"/?[\w-]+(?:[./](?:[\w-]+|\{[a-zA-Z_]\w*\}))*")
_STRATEGY_FIELDS = {
    "key": frozenset(),
    "function": frozenset({"functionId", "paramMap", "resultKey"}),
    "projection": frozenset({
        "projectionSpecId", "projectionSourceKey", "projectionTargetKey", "maxAgeSeconds",
    }),
}


class ContractRejected(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class Freshness:
    kind: Literal["live", "maxAge"]
    max_age_seconds: int | None = None


@dataclass(frozen=True, slots=True)
class DataBinding:
    target_kind: Literal["property", "objectType"]
    target_id: UUID
    system: str
    path: str
    mode: Literal["virtual", "projection", "hybrid"]
    freshness: Freshness
    owner_type_id: UUID | None = None
    transform: str | None = None
    deferred: bool = False
    deferred_reason: str | None = None
    projection_spec_id: UUID | None = None
    inherit_from: Literal["objectType"] | None = None


@dataclass(frozen=True, slots=True)
class ObjectResolver:
    object_type_id: UUID
    exact_function_id: UUID | None
    list_function_id: UUID | None
    key_map: dict[str, str]
    filter_map: dict[str, str]
    page_map: dict[str, str]
    result_map: dict[str, str]


@dataclass(frozen=True, slots=True)
class RelationBinding:
    link_type_id: UUID
    direction: Literal["forward", "reverse"]
    source_type_id: UUID
    target_type_id: UUID
    source_key_id: UUID
    target_key_id: UUID
    resolver_kind: Literal["key", "function", "projection"]
    source_property: str
    target_primary_key: str
    function_id: UUID | None = None
    param_map: dict[str, str] | None = None
    result_key: str | None = None
    projection_spec_id: UUID | None = None
    projection_source_key: str | None = None
    projection_target_key: str | None = None
    max_age_seconds: int | None = None


@dataclass(frozen=True, slots=True)
class ScenarioPathHop:
    link_type_id: UUID
    direction: Literal["forward", "reverse"]


@dataclass(frozen=True, slots=True)
class Scenario:
    scenario_key: str
    package_key: str
    title: str
    summary: str
    roles: tuple[str, ...]
    include_type_ids: tuple[UUID, ...]
    include_property_ids: tuple[UUID, ...]
    include_link_ids: tuple[UUID, ...]
    include_function_ids: tuple[UUID, ...]
    include_action_ids: tuple[UUID, ...]
    include_rule_ids: tuple[UUID, ...]
    include_knowledge_ref_ids: tuple[UUID, ...]
    relation_paths: tuple[tuple[ScenarioPathHop, ...], ...]
    evidence_requirements: dict[str, Any]


def _uuid(value: Any, field: str) -> UUID:
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ContractRejected("validation_error", f"{field} 必须是稳定 UUID", {"field": field}) from exc


def _require_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ContractRejected("validation_error", f"{field} 不能为空", {"field": field})
    return value.strip()


def _string_map(payload: dict[str, Any], field: str) -> dict[str, str]:
    raw = payload.get(field, {})
    if not isinstance(raw, dict) or any(
        not isinstance(text, str) or not text.strip()
        for pair in raw.items() for text in pair
    ):
        raise ContractRejected("validation_error", f"{field} 只能包含非空字符串键值对")
    return dict(raw)


def _boolean(payload: dict[str, Any], field: str) -> bool:
    value = payload.get(field, False)
    if not isinstance(value, bool):
        raise ContractRejected("validation_error", f"{field} 必须是布尔值")
    return value


def _positive_age(raw: Any) -> int:
    if type(raw) is not int or raw <= 0:
        raise ContractRejected("validation_error", "滞后读必须给出正整数 maxAgeSeconds")
    return raw


def _freshness(raw: Any) -> Freshness:
    if not isinstance(raw, dict) or raw.get("kind") not in ("live", "maxAge"):
        raise ContractRejected("validation_error", "freshness.kind 必须是 live 或 maxAge")
    if raw["kind"] == "live":
        if raw.get("maxAgeSeconds") is not None:
            raise ContractRejected("validation_error", "实时读不得声明 maxAgeSeconds")
        return Freshness("live")
    return Freshness("maxAge", _positive_age(raw.get("maxAgeSeconds")))


def merge_data_binding(
    payload: dict[str, Any], type_default: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Only source, mode and freshness can be inherited from this property's owner."""
    if payload.get("inheritFrom") is None:
        return dict(payload)
    if payload["inheritFrom"] != "objectType" or payload.get("targetKind") != "property":
        raise ContractRejected("validation_error", "仅属性可显式继承所属对象类型")
    if not type_default or type_default.get("targetKind") != "objectType":
        raise ContractRejected("validation_error", "声明继承时必须提供类型默认绑定")
    if _uuid(type_default.get("targetId"), "targetId") != _uuid(payload.get("ownerTypeId"), "ownerTypeId"):
        raise ContractRejected("validation_error", "默认绑定不属于该属性的对象类型")
    inherited = {key: type_default.get(key) for key in ("system", "mode", "freshness")}
    return {**inherited, **payload}


def validate_data_binding(payload: dict[str, Any], type_default: dict[str, Any] | None = None) -> DataBinding:
    merged = merge_data_binding(payload, type_default)
    target_kind = merged.get("targetKind")
    if target_kind not in ("property", "objectType"):
        raise ContractRejected("validation_error", "targetKind 必须是 property 或 objectType")
    owner_type_id = merged.get("ownerTypeId")
    if target_kind == "property":
        if owner_type_id is None:
            raise ContractRejected("validation_error", "属性绑定必须带 ownerTypeId，不能用裸 name 匹配")
        if merged.get("localName") and not merged.get("targetId"):
            raise ContractRejected("validation_error", "属性绑定必须指向稳定 targetId")
        owner = _uuid(owner_type_id, "ownerTypeId")
    else:
        owner = _uuid(owner_type_id, "ownerTypeId") if owner_type_id else None
    path = _require_text(merged, "path")
    if not _LOGICAL_PATH.fullmatch(path):
        raise ContractRejected("validation_error", "path 只能是已登记字段或接口路径")
    mode = merged.get("mode")
    if mode not in ("virtual", "projection", "hybrid"):
        raise ContractRejected("validation_error", "mode 必须是 virtual、projection 或 hybrid")
    freshness = _freshness(merged.get("freshness"))
    transform = merged.get("transform")
    if transform is not None and (not isinstance(transform, str) or transform not in REGISTERED_TRANSFORMS):
        raise ContractRejected("validation_error", "transform 必须是已登记转换")
    deferred = _boolean(merged, "deferred")
    deferred_reason = merged.get("deferredReason")
    if deferred and (not isinstance(deferred_reason, str) or not deferred_reason.strip()):
        raise ContractRejected("validation_error", "延后必须写明 deferredReason")
    if _boolean(merged, "requiredForPublish") and deferred:
        raise ContractRejected("validation_error", "发布必需依赖不能标延后绕过")
    projection_spec_id = merged.get("projectionSpecId")
    if mode == "projection" and freshness.kind != "maxAge":
        raise ContractRejected("validation_error", "投影字段必须显式声明允许滞后上限")
    if mode in {"projection", "hybrid"} and freshness.kind == "maxAge" and not projection_spec_id:
        raise ContractRejected("validation_error", "投影读必须引用 projectionSpecId")
    if mode == "virtual" and freshness.kind != "live":
        raise ContractRejected("validation_error", "virtual 字段必须实时读取")
    return DataBinding(
        target_kind=target_kind,
        target_id=_uuid(merged.get("targetId"), "targetId"),
        system=_require_text(merged, "system"),
        path=path,
        mode=mode,
        freshness=freshness,
        owner_type_id=owner,
        transform=transform,
        deferred=deferred,
        deferred_reason=deferred_reason.strip() if isinstance(deferred_reason, str) else None,
        projection_spec_id=_uuid(projection_spec_id, "projectionSpecId") if projection_spec_id else None,
        inherit_from=merged.get("inheritFrom"),
    )


def validate_object_resolver(payload: dict[str, Any], functions: dict[str, dict[str, Any]]) -> ObjectResolver:
    exact = payload.get("exactFunctionId")
    listed = payload.get("listFunctionId")
    if not exact and not listed:
        raise ContractRejected("validation_error", "解析器至少绑定 exactFunctionId 或 listFunctionId")
    for field, function_id in (("exactFunctionId", exact), ("listFunctionId", listed)):
        if not function_id:
            continue
        registered = functions.get(str(function_id))
        if registered is None:
            raise ContractRejected("validation_error", f"{field} 必须指向已登记 Function")
        if registered.get("sideEffect") is not False:
            raise ContractRejected("validation_error", "解析器只能绑定只读 Function")
    key_map = _string_map(payload, "keyMap")
    result_map = _string_map(payload, "resultMap")
    if exact and not key_map:
        raise ContractRejected("validation_error", "精确读必须声明主键到入参的 keyMap")
    if not result_map:
        raise ContractRejected("validation_error", "解析器必须声明结果到对象字段的 resultMap")
    return ObjectResolver(
        object_type_id=_uuid(payload.get("objectTypeId"), "objectTypeId"),
        exact_function_id=_uuid(exact, "exactFunctionId") if exact else None,
        list_function_id=_uuid(listed, "listFunctionId") if listed else None,
        key_map=key_map,
        filter_map=_string_map(payload, "filterMap"),
        page_map=_string_map(payload, "pageMap"),
        result_map=result_map,
    )


def _business_key(raw: dict[str, Any], field: str) -> str:
    value = _require_text(raw, field)
    if value.split(".")[-1].casefold() in {key.casefold() for key in NAME_JOIN_KEYS}:
        raise ContractRejected("validation_error", "关系绑定不得按姓名或标签联接", {"field": field})
    return value


def validate_relation_binding(payload: dict[str, Any]) -> RelationBinding:
    resolver = payload.get("resolver")
    if not isinstance(resolver, dict) or not isinstance(resolver.get("kind"), str):
        raise ContractRejected("validation_error", "必须声明关系解析策略")
    kind = resolver["kind"]
    if kind not in _STRATEGY_FIELDS or set(resolver) - {"kind"} != _STRATEGY_FIELDS[kind]:
        raise ContractRejected("validation_error", "关系绑定策略缺字段或混用了多种策略")
    if payload.get("direction") not in ("forward", "reverse"):
        raise ContractRejected("validation_error", "direction 必须是 forward 或 reverse")
    param_map = _string_map(resolver, "paramMap") if kind == "function" else None
    if kind == "function" and not param_map:
        raise ContractRejected("validation_error", "function 绑定必须有非空参数映射")
    if param_map:
        for source_path in param_map:
            _business_key({"paramMap": source_path}, "paramMap")
    is_projection = kind == "projection"
    return RelationBinding(
        link_type_id=_uuid(payload.get("linkTypeId"), "linkTypeId"),
        direction=payload["direction"],
        source_type_id=_uuid(payload.get("sourceTypeId"), "sourceTypeId"),
        target_type_id=_uuid(payload.get("targetTypeId"), "targetTypeId"),
        source_key_id=_uuid(payload.get("sourceKeyId"), "sourceKeyId"),
        target_key_id=_uuid(payload.get("targetKeyId"), "targetKeyId"),
        resolver_kind=kind,
        source_property=_business_key(payload, "sourceProperty"),
        target_primary_key=_business_key(payload, "targetPrimaryKey"),
        function_id=_uuid(resolver["functionId"], "functionId") if kind == "function" else None,
        param_map=param_map,
        result_key=_business_key(resolver, "resultKey") if kind == "function" else None,
        projection_spec_id=(
            _uuid(resolver["projectionSpecId"], "projectionSpecId") if is_projection else None
        ),
        projection_source_key=_business_key(resolver, "projectionSourceKey") if is_projection else None,
        projection_target_key=_business_key(resolver, "projectionTargetKey") if is_projection else None,
        max_age_seconds=_positive_age(resolver["maxAgeSeconds"]) if is_projection else None,
    )


def _uuid_tuple(values: Any, field: str) -> tuple[UUID, ...]:
    if values is None:
        return ()
    if not isinstance(values, list):
        raise ContractRejected("validation_error", f"{field} 必须是数组")
    return tuple(_uuid(item, field) for item in values)


def _path_hops(path: Any, links: tuple[UUID, ...]) -> tuple[ScenarioPathHop, ...]:
    if not isinstance(path, list) or not 1 <= len(path) <= MAX_SCENARIO_HOPS:
        raise ContractRejected("validation_error", "每条路径须包含 1 至 3 跳")
    hops: list[ScenarioPathHop] = []
    for hop in path:
        if not isinstance(hop, dict) or hop.get("direction") not in ("forward", "reverse"):
            raise ContractRejected("validation_error", "路径跳必须声明 linkTypeId 和 direction")
        link_id = _uuid(hop.get("linkTypeId"), "linkTypeId")
        if link_id not in links:
            raise ContractRejected("validation_error", "路径只能使用场景显式列入的关系", {
                "linkTypeId": str(link_id),
            })
        hops.append(ScenarioPathHop(link_id, hop["direction"]))
    return tuple(hops)


def _check_path_endpoints(
    path: tuple[ScenarioPathHop, ...], types: tuple[UUID, ...],
    endpoints: Mapping[UUID, tuple[UUID, UUID]],
) -> None:
    previous = None
    for hop in path:
        pair = endpoints.get(hop.link_type_id)
        if pair is None:
            raise ContractRejected("validation_error", "当前快照未登记路径关系")
        source, target = pair if hop.direction == "forward" else pair[::-1]
        if source not in types or target not in types:
            raise ContractRejected("validation_error", "路径两端对象必须显式列入场景")
        if previous is not None and previous != source:
            raise ContractRejected("validation_error", "按声明方向解析后路径端点不连续")
        previous = target


def _text_list(values: Any, field: str) -> tuple[str, ...]:
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.strip() for value in values
    ):
        raise ContractRejected("validation_error", f"{field} 必须为非空字符串组成的数组")
    return tuple(values)


def validate_scenario(
    payload: dict[str, Any], *, link_endpoints: Mapping[UUID, tuple[UUID, UUID]] | None = None,
) -> Scenario:
    """Parse draft DTOs; provide the selected snapshot to validate the graph as well."""
    include_links = _uuid_tuple(payload.get("includeLinkIds"), "includeLinkIds")
    include_types = _uuid_tuple(payload.get("includeTypeIds"), "includeTypeIds")
    raw_paths = payload.get("relationPaths", [])
    if not isinstance(raw_paths, list):
        raise ContractRejected("validation_error", "relationPaths 必须是有序路径数组")
    paths = tuple(_path_hops(path, include_links) for path in raw_paths)
    if link_endpoints is not None:
        for path in paths:
            _check_path_endpoints(path, include_types, link_endpoints)
    roles = _text_list(payload.get("roles", []), "roles")
    evidence = payload.get("evidenceRequirements", {})
    if not isinstance(evidence, dict):
        raise ContractRejected("validation_error", "evidenceRequirements 必须是对象")
    _boolean(evidence, "requireTraceId")
    fields = _text_list(evidence.get("fields", []), "evidenceRequirements.fields")
    return Scenario(
        scenario_key=_require_text(payload, "scenarioKey"),
        package_key=_require_text(payload, "packageKey"),
        title=_require_text(payload, "title"),
        summary=_require_text(payload, "summary"),
        roles=roles,
        include_type_ids=include_types,
        include_property_ids=_uuid_tuple(payload.get("includePropertyIds"), "includePropertyIds"),
        include_link_ids=include_links,
        include_function_ids=_uuid_tuple(payload.get("includeFunctionIds"), "includeFunctionIds"),
        include_action_ids=_uuid_tuple(payload.get("includeActionIds"), "includeActionIds"),
        include_rule_ids=_uuid_tuple(payload.get("includeRuleIds"), "includeRuleIds"),
        include_knowledge_ref_ids=_uuid_tuple(payload.get("includeKnowledgeRefIds"), "includeKnowledgeRefIds"),
        relation_paths=paths,
        evidence_requirements={**evidence, "fields": list(fields)} if "fields" in evidence else dict(evidence),
    )


def authorize_scenario_capability(
    scenario: Scenario,
    *,
    capability_id: UUID,
    capability_kind: Literal["function", "action"],
    capability_roles: tuple[str, ...],
    caller_roles: tuple[str, ...],
) -> None:
    allowed_ids = scenario.include_function_ids if capability_kind == "function" else scenario.include_action_ids
    if capability_id not in allowed_ids:
        raise ContractRejected("not_authorized", "场景未列入该能力")
    if scenario.roles and not set(scenario.roles).intersection(caller_roles):
        raise ContractRejected("not_authorized", "调用者未满足场景角色门槛")
    if not capability_roles:
        raise ContractRejected("validation_error", "能力角色为空，不能发布或调用")
    if not set(capability_roles).intersection(caller_roles):
        raise ContractRejected("not_authorized", "调用者缺少能力所需角色")


def resolve_relation_hop(
    binding: RelationBinding,
    source_values: dict[str, Any],
    *,
    collected_at: datetime | None = None,
    now: datetime | None = None,
    authorized: bool = True,
) -> dict[str, Any]:
    if not authorized:
        raise ContractRejected("not_authorized", "当前主体无权读取该跳目标")
    source_value = source_values.get(binding.source_property)
    if not (isinstance(source_value, str) and source_value.strip()) and type(source_value) is not int:
        raise ContractRejected("missing_key", "缺关联键，停止本跳且不猜姓名", {
            "sourceProperty": binding.source_property,
            "availableKeys": sorted(source_values),
        })
    if binding.resolver_kind == "projection":
        if collected_at is None or now is None or binding.max_age_seconds is None:
            raise ContractRejected("stale_evidence", "投影跳缺少采集时间或时效声明")
        if collected_at.utcoffset() is None or now.utcoffset() is None:
            raise ContractRejected("stale_evidence", "投影采集与核验时间必须包含时区")
        age = (now.astimezone(UTC) - collected_at.astimezone(UTC)).total_seconds()
        if not 0 <= age <= binding.max_age_seconds:
            raise ContractRejected("stale_evidence", "投影批次已过期或采集时间在未来", {
                "maxAgeSeconds": binding.max_age_seconds,
            })
    return {
        "status": "resolved",
        "sourceKey": source_value,
        "targetPrimaryKey": binding.target_primary_key,
        "resolverKind": binding.resolver_kind,
    }


def assert_verification_current(
    *,
    readiness: str,
    environment: str,
    required_environment: str,
    verified_revision_id: UUID,
    current_revision_id: UUID,
    verified_dependency_ids: tuple[UUID, ...],
    current_dependency_ids: tuple[UUID, ...],
) -> None:
    if readiness not in READINESS:
        raise ContractRejected("validation_error", "readiness 必须是 defined、bound 或 verified")
    if environment not in ENVIRONMENTS or required_environment not in ENVIRONMENTS:
        raise ContractRejected("validation_error", "environment 必须是 sample 或 live")
    if readiness != "verified":
        return
    if environment != required_environment:
        raise ContractRejected("stale_evidence", "验证证据与目标环境不一致，须在目标环境重新核验")
    if verified_revision_id != current_revision_id or verified_dependency_ids != current_dependency_ids:
        raise ContractRejected("stale_evidence", "绑定或依赖已变化，旧验证不得继承")


def publish_blockers(
    *,
    binding: DataBinding | None = None,
    scenario: Scenario | None = None,
    capability_roles: tuple[str, ...] | None = None,
    relation_readiness: str | None = None,
    required_relation: bool = False,
    required_field: bool = True,
) -> list[str]:
    """Only the trusted publish dependency set can mark a field as optional."""
    blockers: list[str] = []
    if required_field is not False and binding and binding.deferred and binding.target_kind == "property":
        blockers.append("deferred_required_field")
    if capability_roles is not None and not capability_roles:
        blockers.append("empty_capability_roles")
    if required_relation and relation_readiness not in ("bound", "verified"):
        blockers.append("required_relation_unbound")
    if scenario and not scenario.include_type_ids:
        blockers.append("scenario_missing_members")
    return blockers
