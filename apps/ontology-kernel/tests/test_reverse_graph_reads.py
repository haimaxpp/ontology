"""Only released, scoped lookups may discover reverse graph neighbors."""

from dataclasses import replace
from uuid import uuid4

import pytest

from app.adapters.middle_platform.read_plan import MAIN, BoundColumn, IncidentReadPlan
from app.adapters.sample.catalog import SAMPLE_CATALOG
from app.identity import IdentityPrincipal
from app.model.draft_changes import GovernanceProblem
from app.runtime.authorized import AuthorizedRuntime
from app.runtime.context import RequestContext
from app.runtime.graph_paths import MAX_LINK_TARGETS, DirectedLink, Visit, build_graph


def _reverse_fixture(link: str, *, roles: frozenset[str], employee_code: str = "10001") -> tuple:
    works = link == "worksIn"
    owner = "core" if works else "itsm"
    source, target = ("Employee", "Organization") if works else ("Incident", "Employee")
    foreign_key = "orgCode" if works else "reporterCode"
    primary = "employeeCode" if works else "ticketNo"
    target_key = "orgCode" if works else "employeeCode"
    exact = "get_employee" if works else "get_incident"
    listing = "list_employees_by_org" if works else "query_incidents"
    types = {
        source: {"elementId": source, "localName": source, "packageKey": owner,
                 "primaryKey": primary, "primaryKeyPropertyId": "primary"},
        target: {"elementId": target, "localName": target, "packageKey": "core",
                 "primaryKey": target_key, "primaryKeyPropertyId": "target-key"},
    }
    functions = {
        name: {"elementId": name, "localName": name, "packageKey": owner, "sideEffect": False,
               "roles": ["itsm_user", "itsm_ops"], "adapter": f"{owner}.{name}", "bindTypeIds": [source]}
        for name in (exact, listing)
    }
    scenario = {
        "includeTypeIds": [source, target], "includeLinkIds": [link], "includeFunctionIds": [exact, listing],
        "relationPaths": [[{"linkTypeId": link, "direction": "reverse"}]],
    }
    registry = {
        "types": types, "scenarios": {"scenario": scenario},
        "links": {link: {"localName": link, "sourceTypeId": source, "targetTypeId": target}},
        "properties": {
            "source-key": {"ownerTypeId": source, "localName": foreign_key},
            "target-key": {"ownerTypeId": target, "localName": target_key},
        },
        "bindings": {link: {
            "kind": "key", "direction": "forward", "sourceTypeId": source, "targetTypeId": target,
            "sourceProperty": foreign_key, "sourceKeyId": "source-key",
            "targetPrimaryKey": target_key, "targetKeyId": "target-key",
        }},
        "resolvers": {source: {
            "exactFunctionId": exact, "listFunctionId": listing, "filterMap": {foreign_key: foreign_key},
        }},
        "functions": {f"{owner}.{name}": row for name, row in functions.items()},
        "functionsById": functions,
    }
    principal = IdentityPrincipal("test", "Test", employee_code, roles, frozenset())
    ctx = RequestContext(principal, uuid4(), 1, "scenario", owner, "trace")
    root_key = "ORG-02" if works else "10001"
    return AuthorizedRuntime(None, principal), registry, scenario, ctx, Visit(
        types[target], root_key, {target_key: root_key}, "api",
    )


def _walk(fixture: tuple) -> dict:
    runtime, registry, scenario, ctx, root = fixture
    return build_graph(
        registry, scenario, root, 1,
        lambda origin, hop: runtime._graph_neighbors(registry, scenario, ctx, origin, hop),
    )


@pytest.mark.parametrize("link", ["worksIn", "reportedBy"])
@pytest.mark.parametrize(("missing", "code"), [
    ("binding", "missing_key"), ("filter", "missing_key"), ("grant", "not_authorized"),
])
def test_reverse_neighbors_require_released_binding_filter_and_grant(link: str, missing: str, code: str) -> None:
    fixture = _reverse_fixture(link, roles=frozenset({"itsm_ops"}))
    _, registry, scenario, _, root = fixture
    if missing == "binding":
        registry["bindings"] = {}
    elif missing == "filter":
        next(iter(registry["resolvers"].values()))["filterMap"] = {}
    else:
        scenario["includeFunctionIds"] = scenario["includeFunctionIds"][:1]

    graph = _walk(fixture)

    assert [row["id"] for row in graph["nodes"]] == [root.key]
    assert [stop["code"] for stop in graph["stops"]] == [code]


@pytest.mark.parametrize(("link", "expected"), [("worksIn", ["10002"]), ("reportedBy", ["GZ00000086", "GZ00000087"])])
def test_reverse_neighbors_use_scoped_business_api(link: str, expected: list[str]) -> None:
    graph = _walk(_reverse_fixture(link, roles=frozenset({"itsm_ops"})))

    assert [row["id"] for row in graph["nodes"][1:]] == expected
    assert graph["stops"] == []


@pytest.mark.parametrize(("works", "kind", "key", "foreign"), [
    (True, "Employee", "employeeCode", "orgCode"), (False, "Incident", "ticketNo", "reporterCode"),
])
@pytest.mark.parametrize("changed_during_read", [False, True])
def test_reverse_fanout_reports_truncation(
    monkeypatch: pytest.MonkeyPatch, works: bool, kind: str, key: str, foreign: str, changed_during_read: bool,
) -> None:
    fixture = _reverse_fixture("worksIn" if works else "reportedBy", roles=frozenset({"itsm_ops"}))
    runtime, _, _, _, root = fixture
    keys = [f"9000{index}" if works else f"GZ{index:08d}" for index in range(MAX_LINK_TARGETS + 2)]
    records = {row_id: {key: row_id, foreign: root.key} for row_id in keys}
    monkeypatch.setitem(SAMPLE_CATALOG.records, kind, records)
    if changed_during_read:
        graph_read = runtime._graph_read

        def read(registry: dict, scenario: dict, ctx: RequestContext, item: dict, target: str) -> Visit:
            if target == keys[0]:
                raise GovernanceProblem("not_found", "synthetic row was deleted after listing")
            return graph_read(registry, scenario, ctx, item, target)

        monkeypatch.setattr(runtime, "_graph_read", read)

    graph = _walk(fixture)

    assert len(graph["nodes"]) == 1 + MAX_LINK_TARGETS
    assert graph["truncated"] is True


def test_reverse_reporter_requires_registered_business_adapter() -> None:
    fixture = _reverse_fixture("reportedBy", roles=frozenset({"itsm_ops"}))
    _, registry, *_ = fixture
    registry["functionsById"]["query_incidents"]["adapter"] = "itsm.unavailable_adapter"

    graph = _walk(fixture)

    assert not graph["edges"]
    assert [stop["code"] for stop in graph["stops"]] == ["adapter_not_ready"]


@pytest.mark.parametrize("employee_code", ["10001", "10002"])
def test_reverse_reporter_sql_intersects_principal_scope(monkeypatch, employee_code: str) -> None:
    fixture = _reverse_fixture("reportedBy", roles=frozenset({"itsm_user"}), employee_code=employee_code)
    runtime, registry, *_ = fixture
    registry["queryRoutes"] = [{"scope": "object", "packageKey": "itsm", "objectTypeId": "Incident", "channel": "sql"}]
    plan = IncidentReadPlan((BoundColumn(MAIN, "number", "ticketNo"), BoundColumn(MAIN, "reporter_by", "reporterCode")))
    statement = plan.statement(mode="list", mine=True, by_reporter=True)
    assert '"o"."reporter_by" = %(reporter)s' in statement
    assert '"o"."reporter_by" = %(related_reporter)s' in statement
    monkeypatch.setattr(runtime, "_sql_plan", lambda *_: plan)

    graph = _walk(fixture)

    assert graph["stops"] == []
    assert [node["id"] for node in graph["nodes"][1:]] == (["GZ00000086", "GZ00000087"] if employee_code == "10001" else [])
    assert all(node["channel"] == "sql" and node["asOf"] for node in graph["nodes"][1:])


def test_reverse_reporter_preserves_sql_plan_failure(monkeypatch) -> None:
    fixture = _reverse_fixture("reportedBy", roles=frozenset({"itsm_ops"}))
    runtime, registry, *_ = fixture
    registry["queryRoutes"] = [{"scope": "object", "packageKey": "itsm", "objectTypeId": "Incident", "channel": "sql"}]

    def stale(*_: object) -> None:
        raise GovernanceProblem("catalog_stale", "synthetic drift")

    monkeypatch.setattr(runtime, "_sql_plan", stale)

    graph = _walk(fixture)

    assert not graph["edges"]
    assert [stop["code"] for stop in graph["stops"]] == ["catalog_stale"]


def test_traverse_preserves_sql_root_as_of(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, registry, scenario, ctx, employee = _reverse_fixture("reportedBy", roles=frozenset({"itsm_ops"}))
    hop = DirectedLink("reportedBy", "reportedBy", "forward", "Incident", "Employee")
    instant = "2026-12-27T12:00:00+00:00"
    ticket = Visit(registry["types"]["Incident"], "GZ00000086", {"reporterCode": employee.key}, "sql", instant)
    monkeypatch.setattr(runtime, "_select_path", lambda *_: (hop,))
    monkeypatch.setattr(runtime, "_graph_read", lambda *args: ticket if args[-2] == ticket.type else employee)
    monkeypatch.setattr(runtime, "_record_verification", lambda *_: None)
    registry["resolvers"]["Employee"] = {"exactFunctionId": "get_employee"}
    exact = {"elementId": "get_employee", "localName": "get_employee", "packageKey": "core", "sideEffect": False,
             "roles": ["itsm_ops"]}
    registry["functions"]["core.get_employee"] = exact
    registry["functionsById"]["get_employee"] = exact
    scenario["includeFunctionIds"].append("get_employee")

    result = runtime._traverse(registry, scenario, ctx, {"startId": ticket.key})["data"]

    assert result["status"] == "resolved"
    assert result["channel"] == "sql"
    assert result["asOf"] == instant
    assert result["hops"][0]["channel"] == "api"


@pytest.mark.parametrize("channel", ["api", "sql"])
def test_published_reporter_employee_code_keeps_both_graph_directions_and_scope(
    monkeypatch: pytest.MonkeyPatch, channel: str,
) -> None:
    field = "reporterEmployeeCode"
    fixture = _reverse_fixture("reportedBy", roles=frozenset({"itsm_user"}))
    runtime, registry, scenario, ctx, employee = fixture
    registry["properties"]["source-key"]["localName"] = field
    registry["bindings"]["reportedBy"]["sourceProperty"] = field
    registry["resolvers"]["Incident"].update({
        "filterMap": {field: "reporterCode"},
        "resultMap": {"ticketNo": "ticketNo", "reporterCode": field},
    })
    exact = {"elementId": "get_employee", "localName": "get_employee", "packageKey": "core", "sideEffect": False,
             "roles": ["itsm_user"]}
    registry["functions"]["core.get_employee"] = exact
    registry["functionsById"]["get_employee"] = exact
    registry["resolvers"]["Employee"] = {"exactFunctionId": "get_employee"}
    scenario["includeFunctionIds"].append("get_employee")
    if channel == "sql":
        registry["queryRoutes"] = [{"scope": "object", "packageKey": "itsm", "objectTypeId": "Incident", "channel": "sql"}]
        plan = IncidentReadPlan((BoundColumn(MAIN, "number", "ticketNo"), BoundColumn(MAIN, "reporter_by", field)))
        monkeypatch.setattr(runtime, "_sql_plan", lambda *_: plan)

    graph = _walk(fixture)
    assert graph["stops"] == []
    assert {node["id"] for node in graph["nodes"]} == {"10001", "GZ00000086", "GZ00000087"}
    incident = registry["types"]["Incident"]
    ticket = runtime._graph_read(registry, scenario, ctx, incident, "GZ00000086")
    hop = DirectedLink("reportedBy", "reportedBy", "forward", "Incident", "Employee")
    assert runtime._graph_neighbors(registry, scenario, ctx, ticket, hop).visits[0].key == employee.key
    with pytest.raises(GovernanceProblem) as problem:
        runtime._graph_read(registry, scenario, ctx, incident, "GZ00000021")
    assert problem.value.code == "not_authorized"
    _assert_owner_evidence_without_reporter(monkeypatch, runtime, registry, scenario, ctx)


def _assert_owner_evidence_without_reporter(
    monkeypatch: pytest.MonkeyPatch, runtime: AuthorizedRuntime, registry: dict, scenario: dict, ctx: RequestContext,
) -> None:
    from app.runtime import authorized

    monkeypatch.setattr(authorized, "EVIDENCE", {})
    monkeypatch.setattr(runtime, "_record_verification", lambda *_: None)
    exact = runtime._exact(registry, ctx, "Incident", "GZ00000086")["data"]
    assert exact["record"] == {"ticketNo": "GZ00000086"}
    params = {"evidenceId": exact["evidenceId"]}
    assert runtime._evidence(registry, scenario, ctx, params)["data"]["record"] == exact["record"]
    different_employee = replace(ctx.principal, employee_code="10002")
    requester = AuthorizedRuntime(None, different_employee)
    with pytest.raises(GovernanceProblem) as denied:
        requester._evidence(registry, scenario, replace(ctx, principal=different_employee), params)
    assert denied.value.code == "not_authorized"


@pytest.mark.parametrize("outcome", ["not_found", "adapter_error"])
def test_terminal_read_is_audited_without_input_key(monkeypatch: pytest.MonkeyPatch, outcome: str) -> None:
    runtime, registry, _, ctx, _ = _reverse_fixture("reportedBy", roles=frozenset({"itsm_ops"}))
    audited = []

    def load(*_: object, **__: object) -> dict:
        if outcome == "adapter_error":
            raise GovernanceProblem("adapter_error", "synthetic source rejected request")
        return {"channel": "api", "record": None}

    monkeypatch.setattr(runtime, "_load_record", load)
    monkeypatch.setattr(runtime, "_record_verification", lambda *args: audited.append(args))
    if outcome == "adapter_error":
        with pytest.raises(GovernanceProblem) as problem:
            runtime._exact(registry, ctx, "Incident", "GZ00000000")
        assert problem.value.code == outcome
        assert problem.value.trace_id == ctx.trace_id
    else:
        result = runtime._exact(registry, ctx, "Incident", "GZ00000000")
        assert result["data"]["found"] is False
        assert result["meta"]["traceId"] == ctx.trace_id
    assert len(audited) == 1
    assert audited[0][0] == ctx
    assert audited[0][-1] == {"type": "Incident", "channel": "api", "code": outcome}


def test_sql_preview_does_not_describe_fields_outside_the_scenario(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, registry, scenario, ctx, _ = _reverse_fixture("reportedBy", roles=frozenset({"itsm_ops"}))
    registry["releaseSetId"] = str(ctx.release_set_id)
    registry["queryRoutes"] = [{"scope": "object", "packageKey": "itsm", "objectTypeId": "Incident", "channel": "sql"}]
    registry["resolvers"]["Incident"]["resultMap"] = {"ticketNo": "ticketNo", "reporterCode": "reporterCode"}
    plan = IncidentReadPlan((BoundColumn(MAIN, "number", "ticketNo"), BoundColumn(MAIN, "reporter_by", "reporterCode")))
    monkeypatch.setattr(runtime, "authorize_scope", lambda _: registry)
    monkeypatch.setattr(runtime, "_sql_plan", lambda *_: plan)
    body = {"scenarioKey": "scenario", "typeId": "Incident", "mode": "exact"}

    restricted = runtime.request_preview(body)
    scenario["includePropertyIds"] = ["source-key"]
    visible = runtime.request_preview(body)

    assert restricted["channel"] == "sql"
    assert restricted["statementTemplate"] is None
    assert '"o"."reporter_by"' in visible["statementTemplate"]
