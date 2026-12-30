"""P1-21: published route selection and read-only SQL guards."""

import pytest

from app.adapters.middle_platform.read_plan import compile_incident_plan
from app.model.draft_changes import GovernanceProblem
from app.runtime.read_routing import resolve_query_route


def test_object_override_beats_domain_default_and_unpublished_stays_api() -> None:
    registry = {
        "queryRoutes": [
            {"scope": "domain", "objectTypeId": None, "channel": "sql"},
            {"scope": "object", "objectTypeId": "incident", "channel": "api"},
        ]
    }
    assert resolve_query_route(registry, "incident") == "api"
    assert resolve_query_route(registry, "employee") == "sql"
    assert resolve_query_route({"queryRoutes": []}, "incident") == "api"
    assert resolve_query_route({}, "incident") == "api"


def test_draft_routes_are_ignored_by_runtime_resolver() -> None:
    registry = {"queryRoutes": [{"scope": "object", "objectTypeId": "incident", "channel": "sql", "draft": True}]}
    assert resolve_query_route(registry, "incident") == "api"


def test_sql_adapter_rejects_client_sql_and_unbounded_scan() -> None:
    from app.adapters.middle_platform.read_only import ReadOnlySqlAdapter

    adapter = ReadOnlySqlAdapter(ready=True)
    try:
        adapter.execute({"sql": "SELECT * FROM ws_order_instance", "ticketNo": "GZ00000086"})
        raise AssertionError("client SQL must be rejected")
    except GovernanceProblem as exc:
        assert exc.code == "validation_error"
    try:
        adapter.execute({"objectType": "Incident", "ticketNo": ""})
        raise AssertionError("empty exact key must be rejected")
    except GovernanceProblem as exc:
        assert exc.code == "validation_error"


def test_sql_failure_does_not_fall_back_and_unready_is_closed() -> None:
    from app.adapters.middle_platform.read_only import ReadOnlySqlAdapter

    broken = ReadOnlySqlAdapter(ready=False)
    try:
        broken.execute({"objectType": "Incident", "ticketNo": "GZ00000086", "typeCode": "GZ"})
        raise AssertionError("unready SQL must fail closed")
    except GovernanceProblem as exc:
        assert exc.code == "adapter_not_ready"
    ready = ReadOnlySqlAdapter(ready=True)
    identity = {"roles": ["itsm_ops"], "employeeCode": "10002"}
    plan = _plan({"category": ("itsm.ws_incident", "category")})
    found = ready.execute({
        "objectType": "Incident", "ticketNo": "GZ00000086", "typeCode": "GZ", "identity": identity,
    }, plan=plan)
    assert found["found"] is True
    assert found["ticketNo"] == "GZ00000086"
    assert "summary" not in found
    assert found["params"] == {"ticket": "GZ00000086", "type": "GZ", "limit": 2}
    missing = ready.execute({
        "objectType": "Incident", "ticketNo": "GZ00000000", "typeCode": "GZ", "identity": identity,
    }, plan=plan)
    assert missing["found"] is False
    statement = found["statement"]
    assert '"i"."category" AS "category"' in statement
    assert "type = %(type)s" in statement
    assert "number = %(ticket)s" in statement
    assert "LEFT JOIN ws_incident i ON i.number = o.number" in statement
    assert "GZ00000086" not in statement


def _sql_snapshot(extra: dict[str, tuple[str, str]]) -> dict:
    fields = {"ticketNo": ("itsm.ws_order_instance", "number"), **extra}
    item = {
        "elementId": "incident", "primaryKeyPropertyId": "ticketNo", "primaryKey": "ticketNo",
        "localName": "Incident", "packageKey": "itsm",
    }
    return {
        "packageKey": "itsm",
        "imports": ["core"],
        "queryRoutes": [{"scope": "object", "objectTypeId": "incident", "channel": "sql"}],
        "objectTypes": [item],
        "properties": [{"elementId": field, "ownerTypeId": "incident", "localName": field} for field in fields],
        "dataBindings": [
            {"ownerTypeId": "incident", "targetId": field, "targetKind": "property", "tableId": table,
             "columnName": column, "columnId": f"{table}:{column}", "snapshotId": "frozen"}
            for field, (table, column) in fields.items()
        ],
    }


def _plan(extra: dict[str, tuple[str, str]]):
    from app.adapters.middle_platform.read_plan import IncidentReadPlan

    snapshot = _sql_snapshot(extra)
    plan = compile_incident_plan(snapshot, snapshot["objectTypes"][0])
    assert isinstance(plan, IncidentReadPlan)
    return plan


def test_sql_plan_requires_frozen_ownership_and_uses_renamed_filter_column() -> None:
    with pytest.raises(GovernanceProblem) as denied:
        _plan({}).statement(mode="exact", mine=True)
    assert denied.value.code == "not_authorized"
    plan = _plan({
        "reporterCode": ("itsm.ws_order_instance", "reporter_by"),
        "assigneeCode": ("itsm.ws_order_instance", "assignment_user_id"),
    })
    statement = plan.statement(mode="list", mine=True, by_assignee=True, after=True)
    assert '"o"."reporter_by" = %(reporter)s' in statement
    assert '"o"."assignment_user_id" = %(assignee)s' in statement
    assert "o.number > %(after)s" in statement
    assert "ORDER BY o.number LIMIT %(limit)s" in statement
    assert "ws_incident" not in statement


def test_sql_readiness_requires_the_published_business_key_column() -> None:
    from app.persistence.query_routes import sql_bindings_ready

    item = {"elementId": "incident", "primaryKeyPropertyId": "ticket-key"}
    row = {
        "ownerTypeId": "incident", "targetId": "ticket-key", "targetKind": "property",
        "tableId": "itsm.ws_order_instance", "columnName": "number",
        "columnId": "itsm.ws_order_instance:number", "snapshotId": "released-snapshot",
    }
    snapshot = {"objectTypes": [item], "dataBindings": [row]}

    assert sql_bindings_ready(snapshot, "incident")
    assert not sql_bindings_ready({**snapshot, "dataBindings": [{**row, "snapshotId": None}]}, "incident")
    assert not sql_bindings_ready({**snapshot, "dataBindings": [{**row, "targetId": "different-field"}]}, "incident")


@pytest.mark.parametrize(("table", "expected"), [("itsm.ws_incident", "pass"), ("itsm.sc_catalog", "fail")])
def test_release_validates_the_same_incident_sql_plan_as_runtime(table: str, expected: str) -> None:
    from app.release.validator import validate_members

    snapshot = _sql_snapshot({"summary": (table, "short_description")})
    report = validate_members({"core": {}, "itsm": snapshot})
    item = next(check for check in report if check["key"] == "sql_bindings")
    assert item["status"] == expected
    if expected == "fail":
        assert item["required"] is True
        assert "Incident" in item["message"]
