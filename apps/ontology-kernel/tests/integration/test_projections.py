"""P1-09 isolated sample projection, similar search and fail-closed reread."""

from collections.abc import Iterator
from threading import Lock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.adapters.sample import history as sample_history
from app.main import app
from app.projections.embedder import FixtureEmbedder
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
from .publishable import confirm_op, working
from .test_authorized_reads import _activate, _login, _prepare_runtime, _user
from .test_draft_model import MIGRATIONS


@pytest.fixture
def runtime_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def minio_store(minio_cluster: DockerMinio) -> MinioStore:
    return MinioStore(
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"prj{uuid4().hex[:16]}",
    )


@pytest.fixture
def client(runtime_db: Database, minio_store: MinioStore) -> Iterator[TestClient]:
    from app.api.deps import get_artifact_store, get_embedder, get_governance_connection, get_identity_connection
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    sample_history.reset_sample_history()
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
        overrides.setitem(app.dependency_overrides, get_embedder, lambda: FixtureEmbedder())
        with TestClient(app) as http:
            yield http
    sample_history.reset_sample_history()


def _register_search(client: TestClient) -> None:
    _prepare_runtime(client)
    confirm_op(client, "itsm", {
        "kind": "create_function",
        "localName": "find_similar_resolutions",
        "label": "find_similar_resolutions",
        "sideEffect": False,
        "roles": ["itsm_user", "itsm_ops"],
        "adapter": "itsm.find_similar",
        "bindTypeIds": [],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    functions = client.get("/api/v1/packages/itsm/functions").json()["items"]
    core_functions = client.get("/api/v1/packages/core/functions").json()["items"]
    # Recreate is not allowed; include the new function by creating a second scenario.
    itsm = working(client, "itsm")
    core = working(client, "core")
    incident_id = next(item["elementId"] for item in itsm["objectTypes"] if item["localName"] == "Incident")
    employee = next(item["elementId"] for item in core["objectTypes"] if item["localName"] == "Employee")
    organization = next(item["elementId"] for item in core["objectTypes"] if item["localName"] == "Organization")
    confirm_op(client, "itsm", {
        "kind": "create_scenario",
        "scenarioKey": "itsm-similar",
        "title": "相似检索",
        "summary": "关闭摘要与知识检索",
        "roles": ["itsm_user", "itsm_ops"],
        "includeTypeIds": [incident_id, employee, organization],
        "includePropertyIds": [],
        "includeLinkIds": [],
        "includeFunctionIds": [item["elementId"] for item in functions + core_functions],
        "includeActionIds": [],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source", "collectedAt"]},
    })


def test_migration_009_creates_projection_tables(runtime_db: Database) -> None:
    runtime_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with runtime_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        assert conn.execute("SELECT to_regclass('public.vector_doc')").fetchone()[0] == "vector_doc"


def test_sample_search_filters_reread_and_roles(client: TestClient, runtime_db: Database) -> None:
    _register_search(client)
    _activate(client)
    _user(runtime_db, "engineer", ["ont_engineer"], None)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    _user(runtime_db, "employee", [], "10009")
    engineer = _login(client, "engineer")
    ops = _login(client, "ops")
    reporter = _login(client, "reporter")
    employee = _login(client, "employee")

    exact = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "INC-20001"}},
    )
    assert exact.status_code == 200, exact.json()
    assert exact.json()["data"]["route"] == "exact"
    assert exact.json()["data"]["candidates"] == []

    missing = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开"}},
    )
    assert missing.status_code == 503
    assert missing.json()["code"] == "dependency_unavailable"

    denied_sync = client.post("/api/v1/admin/sync/itsm.closed_incident", headers=ops)
    assert denied_sync.status_code == 403

    closed = client.post("/api/v1/admin/sync/itsm.closed_incident", headers=engineer)
    assert closed.status_code == 200, closed.json()
    knowledge = client.post("/api/v1/admin/sync/itsm.knowledge", headers=engineer)
    assert knowledge.status_code == 200, knowledge.json()
    assert closed.json()["count"] == 3

    found = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开", "topK": 5}},
    )
    assert found.status_code == 200, found.json()
    tickets = {item.get("ticketNo") for item in found.json()["data"]["candidates"]}
    knowledge_ids = {item.get("knowledgeId") for item in found.json()["data"]["candidates"]}
    assert "INC-20001" in tickets
    assert "INC-20002" not in tickets
    assert "INC-20003" not in tickets
    assert "GZ00000086" not in tickets
    assert "KB-19" not in knowledge_ids
    vpn = next(item for item in found.json()["data"]["candidates"] if item.get("ticketNo") == "INC-20001")
    assert vpn["resolution"] == "重启 VPN 客户端后重连成功"
    assert vpn["sameAs"] is False
    redacted = next(item for item in found.json()["data"]["candidates"] if item.get("ticketNo") == "INC-20005")
    assert "13800001111" not in (redacted.get("resolution") or "")

    user_hits = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=reporter,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开"}},
    )
    assert user_hits.status_code == 200, user_hits.json()
    for item in user_hits.json()["data"]["candidates"]:
        assert "resolution" not in item
        if item.get("ticketNo"):
            assert item["ticketNo"] in {"INC-20001", "INC-20004"}

    blocked = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=employee,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开"}},
    )
    assert blocked.status_code == 403

    evidence = client.post(
        "/api/v1/runtime/functions/get_evidence/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"knowledgeId": "KB-18"}},
    )
    assert evidence.status_code == 200, evidence.json()
    withdrawn = client.post(
        "/api/v1/runtime/functions/get_evidence/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"knowledgeId": "KB-19"}},
    )
    assert withdrawn.status_code == 404

    sample_history.FAIL_CLOSE_NOTES.add("INC-20001")
    reread = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开"}},
    )
    assert reread.status_code == 200, reread.json()
    assert "INC-20001" not in {item.get("ticketNo") for item in reread.json()["data"]["candidates"]}
    sample_history.FAIL_CLOSE_NOTES.clear()

    for item in sample_history.SAMPLE_HISTORY["closed"]:
        if item["ticketNo"] == "INC-20004":
            item["rawStatus"] = 2
            item["status"] = "open"
            item["closeNotes"] = ""
    synced = client.post("/api/v1/admin/sync/itsm.closed_incident", headers=engineer)
    assert synced.status_code == 200, synced.json()
    reopened = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "邮箱无法登录"}},
    )
    assert "INC-20004" not in {item.get("ticketNo") for item in reopened.json()["data"]["candidates"]}

    sample_history.FAIL_PAGE = True
    failed = client.post("/api/v1/admin/sync/itsm.closed_incident", headers=engineer)
    assert failed.status_code == 503
    sample_history.FAIL_PAGE = False
    still = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-similar", "params": {"text": "VPN 断开"}},
    )
    assert still.status_code == 200, still.json()
    assert "INC-20001" in {item.get("ticketNo") for item in still.json()["data"]["candidates"]}

    live = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert live.status_code == 200
    assert live.json()["data"]["found"] is True
