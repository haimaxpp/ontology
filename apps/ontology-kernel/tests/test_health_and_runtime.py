from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_mcp_catalog_requires_trusted_identity():
    anonymous = client.get("/api/v1/mcp/catalog")
    assert anonymous.status_code == 401
    pack = client.post("/api/v1/context-packs", json={"scenarioKey": "itsm-ops-inquire", "role": "itsm_user"})
    assert pack.status_code == 401
    handshake = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert handshake.status_code == 401


def test_runtime_reads_require_trusted_identity():
    anonymous = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "INC-10086"}},
    )
    assert anonymous.status_code == 401
    forged = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        json={"ticketNo": "INC-10086", "role": "itsm_user"},
    )
    assert forged.status_code == 401


def test_audit_and_workbench_require_trusted_identity():
    assert client.get("/api/v1/workbench/summary").status_code == 401
    assert client.get("/api/v1/audit/actions").status_code == 401
    assert client.get("/api/v1/audit/governance").status_code == 401
    assert client.get("/api/v1/audit/evidence").status_code == 401


def test_projection_sync_requires_trusted_identity():
    anonymous = client.post("/api/v1/admin/sync/itsm.closed_incident")
    assert anonymous.status_code == 401
    status = client.get("/api/v1/admin/sync/itsm.closed_incident/status")
    assert status.status_code == 401


def test_action_submit_is_write_closed_in_e2():
    denied = client.post(
        "/api/v1/runtime/actions/create_incident/preview",
        json={"role": "guest", "contact": "13800000000"},
    )
    assert denied.status_code == 401
    submitted = client.post(
        "/api/v1/runtime/actions/urge_incident/submit",
        json={"role": "itsm_user", "ticketNo": "INC-10086", "confirmToken": "tok_x"},
    )
    assert submitted.status_code == 401
