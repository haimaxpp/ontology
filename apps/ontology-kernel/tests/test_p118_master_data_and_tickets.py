"""P1-18: ADR-006 master data gates and complete GZ ticket identity."""

from app.adapters.itsm import stub as itsm
from app.adapters.sample.catalog import SAMPLE_CATALOG
from app.projections.filters import is_exact_ticket
from app.release.gates import block_publish
from app.release.validator import validate_members


def _classify(text: str) -> str:
    from app.projections import filters

    classify = getattr(filters, "classify_ticket_query", None)
    if classify is None:
        return "missing"
    return classify(text)


def _master_core(*, extra_types: list[dict] | None = None, extra_links: list[dict] | None = None) -> dict:
    types = [
        {"elementId": "e1", "localName": "Employee", "primaryKey": "employeeCode", "properties": [{"name": "name"}]},
        {"elementId": "e2", "localName": "Organization", "primaryKey": "orgCode", "properties": [{"name": "name"}]},
    ]
    if extra_types:
        types.extend(extra_types)
    links = [
        {"localName": "worksIn", "elementId": "l1"},
        {"localName": "partOf", "elementId": "l3"},
    ]
    if extra_links:
        links.extend(extra_links)
    return {
        "imports": [],
        "revisions": [{"elementId": "e1", "revisionId": "r1"}, {"elementId": "e2", "revisionId": "r2"}],
        "objectTypes": types,
        "linkTypes": links,
        "functions": [{"sideEffect": False, "roles": ["ont_engineer"]}],
        "actions": [],
        "resolvers": [{"objectTypeId": "e1"}, {"objectTypeId": "e2"}],
        "bindings": [{"linkTypeId": "l1"}],
    }


def _itsm() -> dict:
    return {
        "imports": ["core"],
        "revisions": [{"elementId": "e3", "revisionId": "r3"}],
        "objectTypes": [{"elementId": "e3", "localName": "Incident", "primaryKey": "ticketNo", "properties": []}],
        "linkTypes": [{"localName": "assignedTo", "elementId": "l2"}],
        "functions": [{"sideEffect": False, "roles": ["itsm_ops"]}],
        "actions": [],
        "resolvers": [{"objectTypeId": "e3"}],
        "bindings": [{"linkTypeId": "l2"}],
    }


def test_new_core_org_employee_and_partof_worksin_pass_structure_gate() -> None:
    items = validate_members({"core": _master_core(), "itsm": _itsm()})
    by_key = {item["key"]: item for item in items}
    assert by_key["core_a"]["status"] == "pass"
    assert by_key["core_b"]["required"] is False
    assert by_key["core_b"]["status"] in {"pass", "na"}
    assert block_publish(items) is False


def test_legacy_erp_skeleton_does_not_block_or_rewrite_new_publish() -> None:
    core = _master_core(
        extra_types=[{
            "elementId": "e9", "localName": "Customer", "primaryKey": "customerId",
            "properties": [{"name": "name"}],
        }],
        extra_links=[{"localName": "signs", "elementId": "l9"}],
    )
    items = validate_members({"core": core, "itsm": _itsm()})
    by_key = {item["key"]: item for item in items}
    assert by_key["core_b"]["required"] is False
    assert block_publish(items) is False
    names = {item["localName"] for item in core["objectTypes"]}
    assert "Customer" in names
    assert "Employee" in names


def test_complete_gz_ticket_is_exact_and_keeps_leading_zeros() -> None:
    assert _classify("GZ00000086") == "exact"
    assert _classify("  GZ00000086  ") == "exact"
    assert is_exact_ticket("GZ00000086")
    assert "GZ00000086".endswith("000086")
    assert _classify("GZ00000000") == "exact"
    assert _classify("FW00000001") == "exact"
    assert _classify("GY00000001") == "exact"
    assert _classify("BG00000001") == "exact"


def test_partial_ticket_asks_for_complete_number_and_does_not_search() -> None:
    assert _classify("000086") == "incomplete"
    assert not is_exact_ticket("000086")
    assert _classify("GZ000086") == "incomplete"
    similar = itsm.find_similar("000086")
    assert similar["route"] == "exact"
    assert similar["candidates"] == []


def test_historical_inc_ticket_remains_exact_for_compat_only() -> None:
    assert _classify("INC-10086") == "historical"
    assert is_exact_ticket("INC-10086")
    assert "INC-10086" not in SAMPLE_CATALOG.records["Incident"]


def test_new_sample_tickets_and_support_group_are_distinct_from_org() -> None:
    incidents = SAMPLE_CATALOG.records["Incident"]
    hit = incidents["GZ00000086"]
    assert hit["ticketNo"] == "GZ00000086"
    # The upstream sample API retains its existing DTO. The release resolver controls semantic names.
    assert hit["assigneeCode"] == "10002"
    assert hit["reporterCode"] == "10001"
    employee = SAMPLE_CATALOG.records["Employee"]["10002"]
    assert employee["orgCode"] == "ORG-02"
    missing = incidents["GZ00000087"]
    assert missing.get("assigneeName")
    assert not missing.get("assigneeCode")
    closed = incidents["GZ00000021"]
    assert closed["status"] == "关闭"
    assert "GZ00000000" not in incidents
    groups = SAMPLE_CATALOG.records.get("SupportGroup") or {}
    assert groups
    group = next(iter(groups.values()))
    assert group["groupId"] != SAMPLE_CATALOG.records["Organization"]["ORG-02"]["orgCode"]
    assert "ServiceRequest" not in SAMPLE_CATALOG.records
    found = itsm.get_incident("GZ00000086")
    assert found["found"] is True
    assert found["ticketNo"] == "GZ00000086"
    missing_ticket = itsm.get_incident("GZ00000000")
    assert missing_ticket["found"] is False
