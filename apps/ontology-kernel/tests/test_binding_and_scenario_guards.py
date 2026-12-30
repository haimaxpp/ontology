"""P1-05 boundary cases independent of any storage or source adapter."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from app.model.binding_contracts import (
    ContractRejected,
    assert_verification_current,
    publish_blockers,
    resolve_relation_hop,
    validate_data_binding,
    validate_object_resolver,
    validate_relation_binding,
    validate_scenario,
)

OWNER, FIELD, PERSON, ORG, LINK, NEXT_LINK, FUNCTION, SPEC = (
    UUID(int=value) for value in range(1, 9)
)
DEFAULT = {
    "targetKind": "objectType", "targetId": str(OWNER), "system": "itsm",
    "path": "itsm.incident", "mode": "virtual", "freshness": {"kind": "live"},
}
FIELD_BINDING = {
    "targetKind": "property", "targetId": str(FIELD), "ownerTypeId": str(OWNER),
    "path": "itsm.incident.assigneeCode", "inheritFrom": "objectType",
}
RELATION = {
    "linkTypeId": str(LINK), "direction": "forward",
    "sourceTypeId": str(OWNER), "targetTypeId": str(PERSON),
    "sourceKeyId": str(FIELD), "targetKeyId": str(UUID(int=9)),
    "sourceProperty": "assigneeCode", "targetPrimaryKey": "employeeCode",
}
PROJECTION = {
    "kind": "projection", "projectionSpecId": str(SPEC), "maxAgeSeconds": 60,
    "projectionSourceKey": "assigneeCode", "projectionTargetKey": "employeeCode",
}
HOPS = [
    {"linkTypeId": str(LINK), "direction": "forward"},
    {"linkTypeId": str(NEXT_LINK), "direction": "forward"},
]
SCENARIO = {
    "scenarioKey": "ops", "packageKey": "itsm", "title": "查单", "summary": "查看处理人组织",
    "roles": [], "includeTypeIds": [str(OWNER), str(PERSON), str(ORG)],
    "includeLinkIds": [str(LINK), str(NEXT_LINK)], "relationPaths": [HOPS],
    "evidenceRequirements": {"requireTraceId": True, "fields": ["source", "collectedAt"]},
}
ENDPOINTS = {LINK: (OWNER, PERSON), NEXT_LINK: (PERSON, ORG)}
NOW = datetime(2026, 12, 21, tzinfo=UTC)


@pytest.mark.parametrize("field", ["inheritFrom", "targetKind", "targetId", "path"])
def test_type_defaults_cannot_supply_missing_identity_or_implicit_inheritance(field: str) -> None:
    incomplete = {k: v for k, v in FIELD_BINDING.items() if k != field}
    with pytest.raises(ContractRejected) as rejected:
        validate_data_binding(incomplete, DEFAULT)
    assert rejected.value.code == "validation_error"


def test_inheritance_requires_the_exact_owner_and_does_not_copy_unrelated_defaults() -> None:
    with pytest.raises(ContractRejected):
        validate_data_binding(FIELD_BINDING, {**DEFAULT, "targetId": str(PERSON)})
    effective = validate_data_binding(FIELD_BINDING, {**DEFAULT, "transform": "enum_map"})
    assert effective.transform is None
    assert (effective.system, effective.mode, effective.freshness.kind) == ("itsm", "virtual", "live")


@pytest.mark.parametrize("overrides", [
    {"deferred": "false", "deferredReason": "test"},
    {"mode": "projection", "projectionSpecId": str(SPEC)},
    {"mode": "projection", "projectionSpecId": str(SPEC),
     "freshness": {"kind": "maxAge", "maxAgeSeconds": True}},
    {"mode": "projection", "projectionSpecId": "",
     "freshness": {"kind": "maxAge", "maxAgeSeconds": 60}},
    {"path": "https://example.invalid/records"},
    {"path": "SELECT\nticketNo FROM tickets"},
    {"path": "../unregistered"},
    {"mode": []},
])
def test_invalid_field_declarations_have_a_contract_error(overrides: dict[str, Any]) -> None:
    with pytest.raises(ContractRejected) as rejected:
        validate_data_binding({**FIELD_BINDING, **overrides}, DEFAULT)
    assert rejected.value.code == "validation_error"


@pytest.mark.parametrize("resolver", [
    {"kind": "key", "functionId": str(FUNCTION)},
    {"kind": "function", "functionId": str(FUNCTION), "paramMap": {}, "resultKey": "employeeCode"},
    {**PROJECTION, "maxAgeSeconds": True},
    {**PROJECTION, "projectionSourceKey": "employeeName"},
    {**PROJECTION, "projectionTargetKey": " "},
])
def test_relation_strategies_cannot_be_mixed_or_use_names(resolver: dict[str, Any]) -> None:
    with pytest.raises(ContractRejected):
        validate_relation_binding({**RELATION, "resolver": resolver})


@pytest.mark.parametrize("key_map", ["invalid", [["a", "b"]], {"key": []}, {"": "key"}])
def test_object_resolver_map_requires_nonempty_string_pairs(key_map: Any) -> None:
    with pytest.raises(ContractRejected):
        validate_object_resolver({
            "objectTypeId": str(OWNER), "exactFunctionId": str(FUNCTION),
            "keyMap": key_map, "resultMap": {"key": "ticketNo"},
        }, {str(FUNCTION): {"sideEffect": False}})


@pytest.mark.parametrize("change", [
    {"roles": ""}, {"roles": ["   "]}, {"relationPaths": {}},
    {"relationPaths": [HOPS + HOPS]},
    {"evidenceRequirements": {"requireTraceId": "true"}},
    {"evidenceRequirements": {"fields": "source"}},
])
def test_scenario_rejects_invalid_gates_paths_and_evidence(change: dict[str, Any]) -> None:
    with pytest.raises(ContractRejected):
        validate_scenario({**SCENARIO, **change})


def test_path_endpoints_use_direction_and_explicit_member_ids() -> None:
    assert validate_scenario(SCENARIO, link_endpoints=ENDPOINTS).relation_paths
    reverse_hop = {"linkTypeId": str(NEXT_LINK), "direction": "reverse"}
    reverse = {**SCENARIO, "relationPaths": [[HOPS[0], reverse_hop]]}
    assert validate_scenario(reverse, link_endpoints={**ENDPOINTS, NEXT_LINK: (ORG, PERSON)})
    for payload, graph in (
        (SCENARIO, {}),
        (reverse, ENDPOINTS),
        ({**SCENARIO, "includeTypeIds": [str(OWNER), str(ORG)]}, ENDPOINTS),
        ({**SCENARIO, "relationPaths": [list(reversed(HOPS))]}, ENDPOINTS),
    ):
        with pytest.raises(ContractRejected) as rejected:
            validate_scenario(payload, link_endpoints=graph)
        assert rejected.value.code == "validation_error"


@pytest.mark.parametrize("collected", [NOW + timedelta(seconds=1), NOW.replace(tzinfo=None)])
def test_projection_needs_an_absolute_non_future_time(collected: datetime) -> None:
    binding = validate_relation_binding({**RELATION, "resolver": PROJECTION})
    with pytest.raises(ContractRejected) as rejected:
        resolve_relation_hop(binding, {"assigneeCode": "0007"}, collected_at=collected, now=NOW)
    assert rejected.value.code == "stale_evidence"


def test_projection_at_age_limit_preserves_leading_zeroes() -> None:
    binding = validate_relation_binding({**RELATION, "resolver": PROJECTION})
    result = resolve_relation_hop(
        binding, {"assigneeCode": "0007"}, collected_at=NOW - timedelta(seconds=60), now=NOW,
    )
    assert result["sourceKey"] == "0007"


@pytest.mark.parametrize("key", ["  ", [], {}, False])
def test_missing_or_non_scalar_key_stops_the_hop(key: Any) -> None:
    binding = validate_relation_binding({**RELATION, "resolver": {"kind": "key"}})
    with pytest.raises(ContractRejected) as rejected:
        resolve_relation_hop(binding, {"assigneeCode": key})
    assert rejected.value.code == "missing_key"


@pytest.mark.parametrize("state", [None, "unknown", "defined"])
def test_required_relation_must_be_known_and_bound(state: str | None) -> None:
    assert publish_blockers(required_relation=True, relation_readiness=state) == [
        "required_relation_unbound",
    ]


def test_same_revision_sample_evidence_cannot_verify_a_live_requirement() -> None:
    def check(required: str) -> None:
        assert_verification_current(
            readiness="verified", environment="sample", required_environment=required,
            verified_revision_id=LINK, current_revision_id=LINK,
            verified_dependency_ids=(FIELD,), current_dependency_ids=(FIELD,),
        )

    with pytest.raises(ContractRejected) as rejected:
        check("live")
    assert rejected.value.code == "stale_evidence"
    check("sample")


def test_relation_function_cannot_map_a_name_as_the_source_key() -> None:
    resolver = {
        "kind": "function", "functionId": str(FUNCTION), "resultKey": "employeeCode",
        "paramMap": {"incident.assigneeName": "employeeName"},
    }
    with pytest.raises(ContractRejected):
        validate_relation_binding({**RELATION, "resolver": resolver})


def test_only_trusted_dependency_set_can_exempt_an_optional_deferred_field() -> None:
    binding = validate_data_binding({
        **FIELD_BINDING, "deferred": True, "deferredReason": "未承诺", "requiredForPublish": False,
    }, DEFAULT)
    assert publish_blockers(binding=binding, required_field=False) == []
    assert publish_blockers(binding=binding, required_field=True) == ["deferred_required_field"]
    assert publish_blockers(binding=binding) == ["deferred_required_field"]
