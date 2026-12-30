from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.model.binding_contracts import (
    ContractRejected,
    assert_verification_current,
    authorize_scenario_capability,
    publish_blockers,
    resolve_relation_hop,
    validate_data_binding,
    validate_object_resolver,
    validate_relation_binding,
    validate_scenario,
)

INCIDENT = UUID("11111111-1111-4111-8111-111111111111")
TICKET_NO = UUID("11111111-1111-4111-8111-111111111112")
EMPLOYEE = UUID("22222222-2222-4222-8222-222222222221")
EMPLOYEE_CODE = UUID("22222222-2222-4222-8222-222222222222")
ORG = UUID("22222222-2222-4222-8222-222222222223")
ORG_CODE = UUID("22222222-2222-4222-8222-222222222224")
ASSIGNED_TO = UUID("33333333-3333-4333-8333-333333333331")
WORKS_IN = UUID("33333333-3333-4333-8333-333333333332")
ASSIGNEE_CODE = UUID("33333333-3333-4333-8333-333333333333")
GET_INCIDENT = UUID("44444444-4444-4444-8444-444444444441")
QUERY_INCIDENTS = UUID("44444444-4444-4444-8444-444444444442")
URGE_INCIDENT = UUID("55555555-5555-4555-8555-555555555551")
PROJECTION = UUID("66666666-6666-4666-8666-666666666661")

TYPE_DEFAULT = {
    "targetKind": "objectType",
    "targetId": str(INCIDENT),
    "system": "itsm",
    "path": "itsm.incident",
    "mode": "virtual",
    "freshness": {"kind": "live"},
}


def ticket_binding(**overrides):
    payload = {
        "targetKind": "property",
        "targetId": str(TICKET_NO),
        "ownerTypeId": str(INCIDENT),
        "system": "itsm",
        "path": "itsm.incident.ticketNo",
        "inheritFrom": "objectType",
        "transform": "as_string",
    }
    payload.update(overrides)
    return payload


def assigned_to_binding(**resolver):
    body = {
        "linkTypeId": str(ASSIGNED_TO),
        "direction": "forward",
        "sourceTypeId": str(INCIDENT),
        "targetTypeId": str(EMPLOYEE),
        "sourceKeyId": str(ASSIGNEE_CODE),
        "targetKeyId": str(EMPLOYEE_CODE),
        "sourceProperty": "assigneeCode",
        "targetPrimaryKey": "employeeCode",
        "resolver": {"kind": "key", **resolver},
    }
    return body


def ops_scenario(**overrides):
    payload = {
        "scenarioKey": "itsm-ops-inquire",
        "packageKey": "itsm",
        "title": "运维查单",
        "summary": "只读查单并沿处理人查看组织",
        "roles": ["itsm_user", "itsm_ops"],
        "includeTypeIds": [str(INCIDENT), str(EMPLOYEE), str(ORG)],
        "includePropertyIds": [str(TICKET_NO), str(EMPLOYEE_CODE), str(ORG_CODE)],
        "includeLinkIds": [str(ASSIGNED_TO), str(WORKS_IN)],
        "includeFunctionIds": [str(GET_INCIDENT), str(QUERY_INCIDENTS)],
        "includeActionIds": [],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [[
            {"linkTypeId": str(ASSIGNED_TO), "direction": "forward"},
            {"linkTypeId": str(WORKS_IN), "direction": "forward"},
        ]],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source", "collectedAt"]},
    }
    payload.update(overrides)
    return payload


def test_property_binding_inherits_type_default_and_keeps_field_override():
    inherited = validate_data_binding(ticket_binding(), TYPE_DEFAULT)
    assert inherited.mode == "virtual"
    assert inherited.freshness.kind == "live"
    assert inherited.owner_type_id == INCIDENT

    overridden = validate_data_binding(
        ticket_binding(mode="projection", freshness={"kind": "maxAge", "maxAgeSeconds": 600},
                       projectionSpecId=str(PROJECTION), path="itsm.closed.ticketNo"),
        TYPE_DEFAULT,
    )
    assert overridden.mode == "projection"
    assert overridden.path == "itsm.closed.ticketNo"
    assert overridden.freshness.max_age_seconds == 600


def test_deferred_binding_requires_reason_and_cannot_bypass_publish():
    with pytest.raises(ContractRejected) as missing_reason:
        validate_data_binding(ticket_binding(deferred=True), TYPE_DEFAULT)
    assert missing_reason.value.code == "validation_error"

    deferred = validate_data_binding(
        ticket_binding(deferred=True, deferredReason="现场尚未承诺关闭摘要"),
        TYPE_DEFAULT,
    )
    assert deferred.deferred is True
    with pytest.raises(ContractRejected):
        validate_data_binding(ticket_binding(deferred=True, deferredReason="x", requiredForPublish=True), TYPE_DEFAULT)


def test_object_resolver_requires_registered_readonly_functions():
    functions = {
        str(GET_INCIDENT): {"sideEffect": False},
        str(QUERY_INCIDENTS): {"sideEffect": False},
    }
    resolver = validate_object_resolver({
        "objectTypeId": str(INCIDENT),
        "exactFunctionId": str(GET_INCIDENT),
        "listFunctionId": str(QUERY_INCIDENTS),
        "keyMap": {"ticketNo": "ticketNo"},
        "filterMap": {"status": "status"},
        "pageMap": {"page": "page"},
        "resultMap": {"ticketNo": "ticketNo", "title": "title"},
    }, functions)
    assert resolver.exact_function_id == GET_INCIDENT

    with pytest.raises(ContractRejected):
        validate_object_resolver({
            "objectTypeId": str(INCIDENT),
            "exactFunctionId": str(GET_INCIDENT),
            "keyMap": {"ticketNo": "ticketNo"},
            "resultMap": {"ticketNo": "ticketNo"},
        }, {str(GET_INCIDENT): {"sideEffect": True}})


def test_relation_binding_accepts_key_function_and_projection():
    key_binding = validate_relation_binding(assigned_to_binding())
    assert key_binding.resolver_kind == "key"

    function_binding = validate_relation_binding(assigned_to_binding(
        kind="function", functionId=str(GET_INCIDENT), paramMap={"ticketNo": "ticketNo"}, resultKey="assigneeCode",
    ))
    assert function_binding.function_id == GET_INCIDENT

    projection_binding = validate_relation_binding(assigned_to_binding(
        kind="projection", projectionSpecId=str(PROJECTION),
        projectionSourceKey="assigneeCode", projectionTargetKey="employeeCode", maxAgeSeconds=300,
    ))
    assert projection_binding.max_age_seconds == 300


def test_scenario_keeps_explicit_members_and_ordered_paths():
    scenario = validate_scenario(ops_scenario())
    assert scenario.relation_paths[0][0].link_type_id == ASSIGNED_TO
    assert scenario.relation_paths[0][1].link_type_id == WORKS_IN
    assert scenario.evidence_requirements["requireTraceId"] is True


def test_missing_permission_rejects_scenario_or_capability_roles():
    scenario = validate_scenario(ops_scenario())
    with pytest.raises(ContractRejected) as denied:
        authorize_scenario_capability(
            scenario,
            capability_id=GET_INCIDENT,
            capability_kind="function",
            capability_roles=("itsm_user", "itsm_ops"),
            caller_roles=("authenticated_employee",),
        )
    assert denied.value.code == "not_authorized"

    follow_up = validate_scenario(ops_scenario(
        scenarioKey="itsm-follow-up",
        title="原单催办",
        summary="仅授权主体催办原单",
        roles=["itsm_ops"],
        includeFunctionIds=[],
        includeActionIds=[str(URGE_INCIDENT)],
        relationPaths=[],
        includeLinkIds=[],
    ))
    with pytest.raises(ContractRejected) as action_denied:
        authorize_scenario_capability(
            follow_up,
            capability_id=URGE_INCIDENT,
            capability_kind="action",
            capability_roles=("itsm_ops",),
            caller_roles=("itsm_user",),
        )
    assert action_denied.value.code == "not_authorized"


def test_missing_key_stops_the_hop_and_does_not_use_name():
    binding = validate_relation_binding(assigned_to_binding())
    with pytest.raises(ContractRejected) as missing:
        resolve_relation_hop(binding, {"assigneeName": "张三"})
    assert missing.value.code == "missing_key"
    assert "assigneeName" in missing.value.details["availableKeys"]

    with pytest.raises(ContractRejected) as named:
        validate_relation_binding({
            **assigned_to_binding(),
            "sourceProperty": "assigneeName",
            "targetPrimaryKey": "name",
        })
    assert named.value.code == "validation_error"


def test_stale_projection_and_outdated_verification_are_rejected():
    binding = validate_relation_binding(assigned_to_binding(
        kind="projection", projectionSpecId=str(PROJECTION),
        projectionSourceKey="assigneeCode", projectionTargetKey="employeeCode", maxAgeSeconds=60,
    ))
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(ContractRejected) as stale:
        resolve_relation_hop(
            binding,
            {"assigneeCode": "E001"},
            collected_at=now - timedelta(minutes=5),
            now=now,
        )
    assert stale.value.code == "stale_evidence"

    with pytest.raises(ContractRejected) as outdated:
        assert_verification_current(
            readiness="verified",
            environment="sample",
            required_environment="sample",
            verified_revision_id=ASSIGNED_TO,
            current_revision_id=WORKS_IN,
            verified_dependency_ids=(EMPLOYEE,),
            current_dependency_ids=(EMPLOYEE,),
        )
    assert outdated.value.code == "stale_evidence"


def test_publish_blockers_cover_empty_roles_and_unbound_required_relations():
    binding = validate_data_binding(
        ticket_binding(deferred=True, deferredReason="未承诺"),
        TYPE_DEFAULT,
    )
    scenario = validate_scenario(ops_scenario(includeTypeIds=[]))
    blockers = publish_blockers(
        binding=binding,
        scenario=scenario,
        capability_roles=(),
        relation_readiness="defined",
        required_relation=True,
    )
    assert set(blockers) == {
        "deferred_required_field",
        "empty_capability_roles",
        "required_relation_unbound",
        "scenario_missing_members",
    }


def test_unauthorized_hop_does_not_look_like_an_empty_relation():
    binding = validate_relation_binding(assigned_to_binding())
    with pytest.raises(ContractRejected) as denied:
        resolve_relation_hop(binding, {"assigneeCode": "E001"}, authorized=False)
    assert denied.value.code == "not_authorized"
