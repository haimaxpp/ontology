"""P1-10 MCP handshake, discovery and authorized read-only calls."""

from collections.abc import Iterator
from threading import Lock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
from .publishable import _property_id
from .test_authorized_reads import (
    _activate, _bind_incident_column, _login, _prepare_runtime, _switch_incident_sql, _user,
)
from .test_draft_model import INCIDENT, MIGRATIONS
from .test_release_sets import _publish, _validate


@pytest.fixture
def runtime_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def minio_store(minio_cluster: DockerMinio) -> MinioStore:
    return MinioStore(
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"mcp{uuid4().hex[:16]}",
    )


@pytest.fixture
def client(runtime_db: Database, minio_store: MinioStore) -> Iterator[TestClient]:
    from app.api.deps import get_artifact_store, get_governance_connection, get_identity_connection
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return runtime_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(
            app.dependency_overrides, get_governance_principal,
            lambda: GovernancePrincipal("engineer-a", frozenset({"ont_engineer"}), frozenset({"core", "itsm"})),
        )
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_identity_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_artifact_store, lambda: minio_store)
        with TestClient(app) as http:
            yield http


def _rpc(client: TestClient, headers: dict[str, str], method: str, params: dict | None = None, rpc_id: int = 1):
    body = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", headers=headers, json=body)


def test_mcp_handshake_catalog_and_readonly_calls(client: TestClient, runtime_db: Database) -> None:
    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "employee", [], "10009")
    ops = _login(client, "ops")
    employee = _login(client, "employee")
    started = _rpc(client, ops, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}})
    assert started.status_code == 200, started.json()
    assert started.json()["result"]["serverInfo"]["name"] == "ontocore-kernel"
    listed = _rpc(client, ops, "tools/list", rpc_id=2)
    names = [item["name"] for item in listed.json()["result"]["tools"]]
    assert names == ["query_object", "traverse_graph", "semantic_search", "execute_action", "get_evidence"]
    catalog = client.get("/api/v1/mcp/catalog", headers=ops, params={"scenarioKey": "itsm-ops-inquire"})
    assert catalog.status_code == 200, catalog.json()
    assert catalog.json()["releaseSetId"] == release_set_id
    assert {item["name"] for item in catalog.json()["functions"]} >= {"get_incident", "query_incidents"}
    pack = client.post("/api/v1/context-packs", headers=ops, json={"scenarioKey": "itsm-ops-inquire"})
    assert pack.status_code == 200, pack.json()
    assert pack.json()["releaseSetId"] == release_set_id
    assert "Incident" in {item["localName"] for item in pack.json()["types"]}
    forged_pack = client.post(
        "/api/v1/context-packs", headers=ops, json={"scenarioKey": "itsm-ops-inquire", "role": "itsm_ops"},
    )
    assert forged_pack.status_code == 400
    denied_catalog = client.get("/api/v1/mcp/catalog", headers=employee, params={"scenarioKey": "itsm-ops-inquire"})
    assert denied_catalog.status_code == 403
    called = _rpc(client, ops, "tools/call", {
        "name": "query_object",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "type": "Incident", "id": "GZ00000086",
        },
    }, rpc_id=3)
    assert called.status_code == 200, called.json()
    payload = called.json()["result"]["structuredContent"]
    assert payload["data"]["found"] is True
    assert payload["data"]["record"]["ticketNo"] == "GZ00000086"
    assert payload["data"]["record"]["assigneeCode"] == "10002"
    assert payload["meta"]["releaseSetId"] == release_set_id
    rest = client.post(
        "/api/v1/runtime/functions/query_object/invoke",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "params": {"type": "Incident", "id": "GZ00000086"},
        },
    )
    assert rest.json()["data"]["id"] == payload["data"]["id"]
    assert rest.json()["data"]["record"] == payload["data"]["record"]
    mismatched = client.post(
        "/api/v1/runtime/functions/query_object/invoke",
        headers=ops,
        json={
            "packageKey": "core", "scenarioKey": "itsm-ops-inquire",
            "params": {"type": "Incident", "id": "GZ00000086"},
        },
    )
    assert mismatched.status_code in {403, 404}
    incident_type = next(item for item in pack.json()["types"] if item["localName"] == "Incident")
    assert {"ticketNo", "assigneeCode", "reporterCode"} <= set(incident_type["properties"])
    missed = _rpc(client, ops, "tools/call", {
        "name": "query_object",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "type": "Incident", "id": "GZ00000000",
        },
    }, rpc_id=4)
    missed_data = missed.json()["result"]["structuredContent"]["data"]
    assert missed_data["found"] is False
    assert "candidates" not in missed_data
    exact = _rpc(client, ops, "tools/call", {
        "name": "semantic_search",
        "arguments": {"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "text": "GZ00000086"},
    }, rpc_id=5)
    assert exact.json()["result"]["structuredContent"]["data"]["route"] == "exact"
    evidence = client.get(
        f"/api/v1/runtime/evidence/{payload['meta']['traceId']}",
        headers=ops,
        params={"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm"},
    )
    assert evidence.status_code == 200, evidence.json()
    assert evidence.json()["data"]["evidenceId"] == payload["data"]["evidenceId"]
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    reporter = _login(client, "reporter")
    stolen = client.get(
        f"/api/v1/runtime/evidence/{payload['meta']['traceId']}",
        headers=reporter,
        params={"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm"},
    )
    assert stolen.status_code == 403
    written = _rpc(client, ops, "tools/call", {
        "name": "execute_action",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
            "action": "create_incident", "mode": "preview",
            "clientKey": str(uuid4()),
            "params": {"title": "x", "description": "y", "contact": "13800000000"},
        },
    }, rpc_id=6)
    written_payload = written.json()["result"]["structuredContent"]
    assert written_payload["data"]["outcome"] == "rejected"
    assert written_payload["data"]["reason"] == "not_authorized"
    assert written_payload["meta"]["adapter_called"] is False
    preview = client.post(
        "/api/v1/runtime/actions/create_incident/preview",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "clientKey": str(uuid4()),
            "params": {"title": "x", "description": "y", "contact": "13800000000"},
        },
    )
    assert preview.status_code == 200
    assert preview.json()["data"]["reason"] == "not_authorized"
    forged = _rpc(client, ops, "tools/call", {
        "name": "query_object",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
            "type": "Incident", "id": "GZ00000086", "role": "itsm_ops",
        },
    }, rpc_id=7)
    assert forged.json()["result"]["isError"] is True
    assert forged.json()["result"]["structuredContent"]["code"] == "validation_error"
    assert payload["data"]["channel"] == "api"
    channel = _rpc(client, ops, "tools/call", {
        "name": "query_object",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
            "type": "Incident", "id": "GZ00000086", "channel": "sql",
        },
    }, rpc_id=8)
    assert channel.json()["result"]["isError"] is True
    assert channel.json()["result"]["structuredContent"]["code"] == "validation_error"


def test_mcp_and_rest_share_sql_failure_without_fallback(client: TestClient, runtime_db: Database) -> None:
    from app.adapters.middle_platform.read_only import SAMPLE_SQL

    _prepare_runtime(client)
    first = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    ops = _login(client, "ops")
    snapshot_id = _switch_incident_sql(client)
    reporter_property = _property_id(client, "itsm", "Incident", "reporterCode")
    _bind_incident_column(client, snapshot_id, reporter_property, "reporter_by")
    validated = _validate(client, "0.1.1")
    assert validated.status_code == 200, validated.json()
    published = _publish(client, validated.json()["validationId"], "0.1.1")
    assert published.status_code == 200, published.json()
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": published.json()["releaseSetId"], "expectedReleaseSetId": first,
    })
    assert activated.status_code == 200, activated.json()
    sql_read = _rpc(client, ops, "tools/call", {
        "name": "query_object",
        "arguments": {
            "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
            "type": "Incident", "id": "GZ00000086",
        },
    }, rpc_id=9)
    payload = sql_read.json()["result"]["structuredContent"]
    assert payload["data"]["found"] is True
    assert payload["data"]["channel"] == "sql"
    assert payload["data"]["asOf"]
    assert payload["meta"]["traceId"]
    SAMPLE_SQL.fail = True
    try:
        rest = client.post(
            "/api/v1/runtime/query-object",
            headers=ops,
            json={
                "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
                "releaseSetId": published.json()["releaseSetId"], "type": "Incident", "id": "GZ00000086",
            },
        )
        mcp = _rpc(client, ops, "tools/call", {
            "name": "query_object",
            "arguments": {
                "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
                "type": "Incident", "id": "GZ00000086",
            },
        }, rpc_id=10)
        assert rest.status_code == 502, rest.json()
        assert rest.json()["code"] == "adapter_error"
        assert rest.json()["details"]["traceId"]
        assert mcp.json()["result"]["isError"] is True
        assert mcp.json()["result"]["structuredContent"]["code"] == "adapter_error"
        assert mcp.json()["result"]["structuredContent"]["details"]["traceId"]
    finally:
        SAMPLE_SQL.fail = False
