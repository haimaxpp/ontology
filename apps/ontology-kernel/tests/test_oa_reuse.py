"""P1-15 offline OA reuse: Core people, missing keys and five-tool names."""

from fastapi.testclient import TestClient

from app.identity import IdentityPrincipal
from app.main import app
from app.runtime.oa_offline import OfflineOaRuntime

client = TestClient(app)


def _principal(*roles: str) -> IdentityPrincipal:
    return IdentityPrincipal("oa-engineer", "OA", "10001", frozenset(roles), frozenset())


def test_oa_001_resolves_applicant_to_core_org() -> None:
    runtime = OfflineOaRuntime(_principal("ont_engineer"))
    found = runtime.invoke("query_object", {
        "packageKey": "oa",
        "params": {"type": "LeaveRequest", "id": "OA-001"},
    })
    assert found["data"]["found"] is True
    assert found["data"]["record"]["applicantCode"] == "10001"
    walked = runtime.invoke("traverse_graph", {
        "packageKey": "oa",
        "params": {"startId": "OA-001", "relations": ["applicant", "worksIn"]},
    })
    assert walked["data"]["status"] == "resolved"
    assert [hop["targetKey"] for hop in walked["data"]["hops"]] == ["10001", "ORG-01"]
    evidence = runtime.invoke("get_evidence", {
        "packageKey": "oa",
        "params": {"traceId": walked["meta"]["traceId"]},
    })
    assert evidence["data"]["environment"] == "sample"
    assert evidence["meta"]["onlineMember"] is False


def test_oa_missing_applicant_code_stops_without_guessing_name() -> None:
    runtime = OfflineOaRuntime(_principal("authenticated_employee"))
    walked = runtime.invoke("traverse_graph", {
        "packageKey": "oa",
        "params": {"startId": "OA-002", "relations": ["applicant", "worksIn"]},
    })
    assert walked["data"]["status"] == "unresolved"
    assert walked["data"]["code"] == "missing_key"
    assert walked["data"]["hops"] == []


def test_offline_oa_http_requires_login_and_does_not_add_tools() -> None:
    anonymous = client.post(
        "/api/v1/offline/oa/functions/query_object/invoke",
        json={"packageKey": "oa", "params": {"type": "LeaveRequest", "id": "OA-001"}},
    )
    assert anonymous.status_code == 401
    from app.config import settings
    assert settings.mcp_tools == (
        "query_object", "traverse_graph", "semantic_search", "execute_action", "get_evidence",
    )
