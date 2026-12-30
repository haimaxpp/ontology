"""P1-13 workbench summary, audit lookup and fail-closed engineering gates."""

from collections.abc import Iterator
from threading import Lock
from time import perf_counter
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection, sql
from psycopg.rows import TupleRow

from app.main import app
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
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
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"eng{uuid4().hex[:16]}",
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


def test_migration_010_creates_verification_run(runtime_db: Database) -> None:
    runtime_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with runtime_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        assert conn.execute("SELECT to_regclass('public.verification_run')").fetchone()[0] == "verification_run"


def test_workbench_audit_and_trace_lookup(client: TestClient, runtime_db: Database) -> None:
    anonymous = client.get("/api/v1/workbench/summary")
    assert anonymous.status_code == 401
    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "engineer", ["ont_engineer"], None)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    engineer = _login(client, "engineer")
    ops = _login(client, "ops")
    reporter = _login(client, "reporter")

    summary = client.get("/api/v1/workbench/summary", headers=engineer)
    assert summary.status_code == 200, summary.json()
    assert summary.json()["releaseSetId"] == release_set_id
    assert summary.json()["todos"]
    assert summary.json()["releaseHref"] == "/studio/releases"
    assert "driftCount" in summary.json()
    assert summary.json()["checkStatus"] == "unchecked"
    assert summary.json()["releaseTag"] == "0.1.0"
    assert summary.json()["draftCount"] == 2
    assert summary.json()["draftDiffCount"] == 0
    objects = summary.json()["objectCount"]
    from .test_authorized_reads import _validate

    checks = _validate(client, "0.0.0")
    assert checks.status_code == 200 and not checks.json()["blockPublish"], checks.json()
    checked = client.get("/api/v1/workbench/summary", headers=engineer).json()
    assert checked["checkStatus"] == "sample_pass"
    assert checked["objectCount"] == objects > 0
    catalog = client.get("/api/v1/mcp/catalog", headers=ops)
    assert catalog.status_code == 200, catalog.json()
    assert any(item["scenarioKey"] == "itsm-ops-inquire" for item in catalog.json()["scenarios"])

    found = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert found.status_code == 200, found.json()
    trace_id = found.json()["meta"]["traceId"]

    denied = client.get("/api/v1/audit/governance", headers=ops)
    assert denied.status_code == 403
    governance = client.get("/api/v1/audit/governance", headers=engineer)
    assert governance.status_code == 200, governance.json()
    assert governance.json()["items"]
    scoped = client.get("/api/v1/audit/governance", headers=engineer, params={"releaseSetId": release_set_id})
    assert scoped.status_code == 200, scoped.json()
    assert {item["eventType"] for item in scoped.json()["items"]} >= {"release.publish", "release.activate"}
    assert {item["releaseSetId"] for item in scoped.json()["items"]} == {release_set_id}
    unrelated = client.get("/api/v1/audit/governance", headers=engineer, params={"releaseSetId": str(uuid4())})
    assert unrelated.status_code == 200, unrelated.json()
    assert unrelated.json()["items"] == []
    first_page = client.get("/api/v1/audit/governance", headers=engineer, params={"limit": 1})
    assert first_page.status_code == 200, first_page.json()
    assert len(first_page.json()["items"]) == 1
    assert first_page.json()["nextCursor"] == first_page.json()["items"][0]["id"]
    second_page = client.get(
        "/api/v1/audit/governance",
        headers=engineer,
        params={"limit": 50, "cursor": first_page.json()["nextCursor"]},
    )
    assert second_page.status_code == 200, second_page.json()
    assert second_page.json()["items"]
    assert first_page.json()["items"][0]["id"] not in {item["id"] for item in second_page.json()["items"]}
    last_page = client.get("/api/v1/audit/governance", headers=engineer, params={"limit": 50})
    assert last_page.status_code == 200, last_page.json()
    assert last_page.json()["nextCursor"] is None
    evidence = client.get(f"/api/v1/audit/evidence?traceId={trace_id}", headers=engineer)
    assert evidence.status_code == 200, evidence.json()
    assert evidence.json()["items"]
    assert evidence.json()["items"][0]["traceId"] == trace_id
    keyword = client.get(f"/api/v1/audit/evidence?q={trace_id}", headers=engineer)
    assert keyword.status_code == 200, keyword.json()
    assert keyword.json()["items"]
    assert all(trace_id in str(item.values()) for item in keyword.json()["items"])
    missed = client.get("/api/v1/audit/evidence?q=no-such-trace", headers=engineer)
    assert missed.status_code == 200
    assert missed.json()["items"] == []
    assert "contact" not in str(evidence.json()).lower()
    stolen = client.get(f"/api/v1/audit/evidence?traceId={trace_id}", headers=reporter)
    assert stolen.status_code == 200
    assert stolen.json()["items"] == []

    started = perf_counter()
    timed = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert timed.status_code == 200
    assert perf_counter() - started < 3

    runtime_db.psql("DROP TABLE verification_run;")
    missing = client.get("/api/v1/audit/evidence", headers=engineer)
    assert missing.status_code == 503
    still = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert still.status_code == 503
    assert still.json()["code"] == "dependency_unavailable"


def test_isolated_backup_restore_keeps_audit_rows(runtime_db: Database) -> None:
    runtime_db.psql("""
        INSERT INTO governance_audit (actor_id, trace_id, event_type, outcome, detail)
        VALUES ('engineer-a', 'trace-backup', 'preview', 'ok', '{}');
    """)
    dumped = runtime_db.cluster.compose(
        "exec", "-T", "postgres", "pg_dump", "-U", "ontocore_test", "-d", runtime_db.name, "--no-owner",
    )
    assert dumped.returncode == 0, dumped.stderr
    restore_name = f"ontocore_restore_{uuid4().hex}"
    with runtime_db.cluster.connect("ontocore_test", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(restore_name)))
    restored = runtime_db.cluster.compose(
        "exec", "-T", "postgres", "psql", "-X", "--set", "ON_ERROR_STOP=1",
        "-U", "ontocore_test", "-d", restore_name, "--file", "-",
        input_text=dumped.stdout,
    )
    assert restored.returncode == 0, restored.stderr
    with runtime_db.cluster.connect(restore_name) as conn:
        assert conn.execute(
            "SELECT count(*) FROM governance_audit WHERE trace_id = 'trace-backup'"
        ).fetchone() == (1,)
