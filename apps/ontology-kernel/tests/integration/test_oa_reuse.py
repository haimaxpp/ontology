"""P1-15 OA offline sample stays off the online Core+ITSM release set."""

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
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"oa{uuid4().hex[:16]}",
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


def test_oa_offline_walk_does_not_change_online_members(client: TestClient, runtime_db: Database) -> None:
    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "engineer", ["ont_engineer"], None)
    headers = _login(client, "engineer")
    current = client.get("/api/v1/runtime/current-release", headers=headers)
    # current-release uses governance principal override, still returns active set
    assert current.status_code == 200, current.json()
    walked = client.post(
        "/api/v1/offline/oa/functions/traverse_graph/invoke",
        headers=headers,
        json={
            "packageKey": "oa",
            "params": {"startId": "OA-001", "relations": ["applicant", "worksIn"]},
        },
    )
    assert walked.status_code == 200, walked.json()
    assert walked.json()["data"]["hops"][1]["targetKey"] == "ORG-01"
    evidence = client.post(
        "/api/v1/offline/oa/functions/get_evidence/invoke",
        headers=headers,
        json={"packageKey": "oa", "params": {"traceId": walked.json()["meta"]["traceId"]}},
    )
    assert evidence.status_code == 200, evidence.json()
    online = client.post(
        "/api/v1/runtime/functions/query_object/invoke",
        headers=headers,
        json={"packageKey": "oa", "scenarioKey": "itsm-ops-inquire", "params": {"type": "LeaveRequest", "id": "OA-001"}},
    )
    assert online.status_code in {403, 404}
    after = client.get("/api/v1/runtime/current-release")
    assert after.json()["releaseSetId"] == release_set_id
    with runtime_db.connect() as conn:
        keys = {
            row[0] for row in conn.execute("""
                SELECT p.package_key
                FROM release_set_member m
                JOIN package p ON p.id = m.package_id
                WHERE m.release_set_id = %s
            """, (release_set_id,))
        }
    assert keys == {"core", "itsm"}
