"""P1-06 isolated sample walks and rehearsal doubles. No live ITSM."""

from datetime import UTC, datetime, timedelta

import pytest

from app.model.binding_contracts import ContractRejected


def test_two_hop_sample_walk_records_source_time_and_evidence() -> None:
    from app.adapters.sample.catalog import SAMPLE_CATALOG
    from app.model.sample_walk import walk_declared_path

    result = walk_declared_path(
        SAMPLE_CATALOG,
        start_type="Incident",
        start_key="GZ00000086",
        path=(("assignedTo", "forward"), ("worksIn", "forward")),
        environment="sample",
        caller_roles=("itsm_ops",),
    )
    assert result["environment"] == "sample"
    assert result["status"] == "resolved"
    assert [hop["link"] for hop in result["hops"]] == ["assignedTo", "worksIn"]
    assert result["hops"][0]["sourceKey"] == "10002"
    assert result["hops"][1]["targetKey"] == "ORG-02"
    for hop in result["hops"]:
        assert hop["source"]
        assert hop["collectedAt"]
        assert hop["evidenceId"]
        assert hop["traceId"] == result["traceId"]
        assert hop["environment"] == "sample"
    assert result["readiness"] == "verified"
    assert result["environment"] != "live"


def test_missing_assignee_code_stops_without_guessing_name() -> None:
    from app.adapters.sample.catalog import SAMPLE_CATALOG
    from app.model.sample_walk import walk_declared_path

    result = walk_declared_path(
        SAMPLE_CATALOG,
        start_type="Incident",
        start_key="GZ00000087",
        path=(("assignedTo", "forward"), ("worksIn", "forward")),
        environment="sample",
        caller_roles=("itsm_ops",),
    )
    assert result["status"] == "unresolved"
    assert result["code"] == "missing_key"
    assert result["hops"] == []
    assert "assigneeName" in result["availableKeys"]
    assert "orgCode" not in str(result)


def test_defined_relation_cannot_be_traversed() -> None:
    from app.adapters.sample.catalog import SAMPLE_CATALOG
    from app.model.sample_walk import walk_declared_path

    catalog = SAMPLE_CATALOG.without_binding("assignedTo")
    result = walk_declared_path(
        catalog,
        start_type="Incident",
        start_key="GZ00000086",
        path=(("assignedTo", "forward"),),
        environment="sample",
        caller_roles=("itsm_ops",),
    )
    assert result["status"] == "unresolved"
    assert result["readiness"] == "defined"
    assert result["code"] == "validation_error"


def test_sample_verified_is_not_live() -> None:
    from app.model.binding_contracts import assert_verification_current
    from uuid import UUID

    revision = UUID("00000000-0000-4000-8000-000000000038")
    with pytest.raises(ContractRejected) as caught:
        assert_verification_current(
            readiness="verified",
            environment="sample",
            required_environment="live",
            verified_revision_id=revision,
            current_revision_id=revision,
            verified_dependency_ids=(),
            current_dependency_ids=(),
        )
    assert caught.value.code == "stale_evidence"


def test_self_create_incident_preview_does_not_write() -> None:
    from app.adapters.sample.rehearsal import SampleRehearsal

    runtime = SampleRehearsal()
    preview = runtime.preview_create(
        actor_id="user-a",
        roles=("authenticated_employee",),
        employee_code="10001",
        params={"title": "VPN 断开", "description": "连上后立刻断开", "contact": "10001"},
    )
    assert preview["outcome"] == "preview_ok"
    assert preview["adapterCalled"] is False
    assert runtime.writes == []
    assert preview["confirmToken"]
    submitted = runtime.submit_create(
        actor_id="user-a",
        confirm_token=preview["confirmToken"],
        params={"title": "VPN 断开", "description": "连上后立刻断开", "contact": "10001"},
    )
    assert submitted["outcome"] == "executed"
    assert submitted["reporter"] == "10001"
    assert submitted["environment"] == "sample"
    assert len(runtime.writes) == 1


def test_self_create_incident_rejects_guest_and_impersonation() -> None:
    from app.adapters.sample.rehearsal import SampleRehearsal

    runtime = SampleRehearsal()
    guest = runtime.preview_create(
        actor_id="",
        roles=(),
        employee_code=None,
        params={"title": "VPN 断开", "description": "连上后立刻断开", "contact": "10001"},
    )
    assert guest["outcome"] == "rejected"
    assert guest["reason"] == "not_authorized"
    impersonation = runtime.preview_create(
        actor_id="user-a",
        roles=("authenticated_employee",),
        employee_code="10001",
        params={
            "title": "VPN 断开",
            "description": "连上后立刻断开",
            "contact": "10001",
            "reporter": "10002",
        },
    )
    assert impersonation["outcome"] == "rejected"
    assert impersonation["reason"] == "not_authorized"
    assert runtime.writes == []


def test_projection_batch_rejects_stale_sample() -> None:
    from app.adapters.sample.catalog import SAMPLE_CATALOG

    batch = SAMPLE_CATALOG.projection_batch("incident-close-summary")
    assert batch["environment"] == "sample"
    assert batch["compatible"] is True
    stale_at = datetime.now(UTC) - timedelta(seconds=batch["maxAgeSeconds"] + 5)
    with pytest.raises(ContractRejected) as caught:
        SAMPLE_CATALOG.require_fresh_projection(batch, collected_at=stale_at, now=datetime.now(UTC))
    assert caught.value.code == "stale_evidence"
