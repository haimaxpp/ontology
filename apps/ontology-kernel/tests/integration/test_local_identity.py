from collections.abc import Iterator
from threading import Lock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app

from .pg_test_support import KERNEL_ROOT, Database

DRAFT = UUID("00000000-0000-4000-8000-000000000012")
LINK = UUID("00000000-0000-4000-8000-000000000028")
ORIGINAL = UUID("00000000-0000-4000-8000-000000000038")
PREVIEW = f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview"
MIGRATIONS = (
    KERNEL_ROOT / "migrations" / "002_draft_changes.sql",
    KERNEL_ROOT / "migrations" / "003_local_identity.sql",
)


@pytest.fixture
def identity_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def client(identity_db: Database) -> Iterator[TestClient]:
    from app.api.governance import get_governance_connection
    from app.api.identity import get_identity_connection

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return identity_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_identity_connection, lambda: connect)
        with TestClient(app) as http:
            yield http


def _insert_user(
    database: Database, username: str, password: str, *,
    roles: list[str], packages: list[str], employee_code: str | None, display_name: str,
) -> UUID:
    from app.identity import hash_password

    user_id = uuid4()
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO local_user (id, username, password_hash, display_name, roles, employee_code)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (user_id, username, hash_password(password), display_name, roles, employee_code),
        )
        for package_key in packages:
            conn.execute(
                "INSERT INTO local_user_package (user_id, package_key) VALUES (%s, %s)",
                (user_id, package_key),
            )
    return user_id


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


def test_login_me_and_logout_use_server_roles(client: TestClient, identity_db: Database) -> None:
    user_id = _insert_user(
        identity_db, "engineer", "engineer-pass",
        roles=["ont_engineer"], packages=["itsm"], employee_code=None, display_name="建模工程师",
    )
    denied = _login(client, "engineer", "wrong-pass")
    assert denied.status_code == 401
    assert denied.json()["code"] == "unauthenticated"

    logged_in = _login(client, "engineer", "engineer-pass")
    assert logged_in.status_code == 200, logged_in.json()
    payload = logged_in.json()
    assert payload["userId"] == str(user_id)
    assert payload["roles"] == ["ont_engineer"]
    assert payload["employeeCode"] is None
    assert payload["expiresIn"] > 0
    token = payload["token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["userId"] == str(user_id)
    assert me.json()["displayName"] == "建模工程师"
    assert "authenticated_employee" not in me.json()["roles"]

    preview = client.post(PREVIEW, headers={"Authorization": f"Bearer {token}"}, json={
        "source": "manual", "operations": [{
            "kind": "update_link_cardinality", "elementId": str(LINK),
            "baseRevisionId": str(ORIGINAL), "cardinality": "N:M",
        }],
    })
    assert preview.status_code == 200, preview.json()

    assert client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_employee_code_injects_base_role_without_granting_itsm_scope(
    client: TestClient, identity_db: Database,
) -> None:
    _insert_user(
        identity_db, "zhangsan", "zhangsan-pass",
        roles=["agent_user"], packages=[], employee_code="10001", display_name="张三",
    )
    payload = _login(client, "zhangsan", "zhangsan-pass").json()
    assert "authenticated_employee" in payload["roles"]
    assert "itsm_user" not in payload["roles"]
    preview = client.post(
        PREVIEW, headers={"Authorization": f"Bearer {payload['token']}"},
        json={"source": "manual", "operations": [{
            "kind": "update_link_cardinality", "elementId": str(LINK),
            "baseRevisionId": str(ORIGINAL), "cardinality": "N:M",
        }]},
    )
    assert preview.status_code == 403
    assert preview.json()["code"] == "not_authorized"


def test_role_or_package_revocation_applies_on_next_request(
    client: TestClient, identity_db: Database,
) -> None:
    user_id = _insert_user(
        identity_db, "engineer", "engineer-pass",
        roles=["ont_engineer"], packages=["itsm"], employee_code=None, display_name="建模工程师",
    )
    token = _login(client, "engineer", "engineer-pass").json()["token"]
    with identity_db.connect() as conn:
        conn.execute("UPDATE local_user SET roles = %s WHERE id = %s", (["reviewer"], user_id))
        conn.execute("DELETE FROM local_user_package WHERE user_id = %s", (user_id,))
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["roles"] == ["reviewer"]
    preview = client.post(
        PREVIEW, headers={"Authorization": f"Bearer {token}"},
        json={"source": "manual", "operations": [{
            "kind": "update_link_cardinality", "elementId": str(LINK),
            "baseRevisionId": str(ORIGINAL), "cardinality": "N:M",
        }]},
    )
    assert preview.status_code == 403


def test_admin_maintains_roles_employee_code_and_package_grants(
    client: TestClient, identity_db: Database,
) -> None:
    _insert_user(
        identity_db, "engineer", "engineer-pass",
        roles=["ont_engineer"], packages=["itsm"], employee_code=None, display_name="建模工程师",
    )
    _insert_user(
        identity_db, "reviewer", "reviewer-pass",
        roles=["reviewer"], packages=[], employee_code=None, display_name="审核人",
    )
    engineer = _login(client, "engineer", "engineer-pass").json()["token"]
    reviewer = _login(client, "reviewer", "reviewer-pass").json()["token"]
    denied = client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {reviewer}"},
        json={
            "username": "lisi", "password": "lisi-pass", "displayName": "李四",
            "roles": ["authenticated_employee"], "employeeCode": "10002", "packages": ["itsm"],
        },
    )
    assert denied.status_code == 403
    created = client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {engineer}"},
        json={
            "username": "lisi", "password": "lisi-pass", "displayName": "李四",
            "roles": ["agent_user"], "employeeCode": "10002", "packages": [],
        },
    )
    assert created.status_code == 200, created.json()
    assert created.json()["employeeCode"] == "10002"
    assert "authenticated_employee" in _login(client, "lisi", "lisi-pass").json()["roles"]
    updated = client.patch(
        f"/api/v1/admin/users/{created.json()['userId']}",
        headers={"Authorization": f"Bearer {engineer}"},
        json={"roles": ["ont_engineer"], "employeeCode": "10002", "packages": ["core"]},
    )
    assert updated.status_code == 200, updated.json()
    assert updated.json()["roles"] == ["authenticated_employee", "ont_engineer"]
    replay = identity_db.psql(MIGRATIONS[1].read_text(encoding="utf-8"))
    assert replay.returncode == 0
    with identity_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,)]


def test_reviewer_cannot_switch_runtime_and_engineer_can() -> None:
    from app.identity import IdentityPrincipal

    reviewer = IdentityPrincipal(
        "reviewer-a", "审核人", None, frozenset({"reviewer"}), frozenset(),
    )
    engineer = IdentityPrincipal(
        "engineer-a", "建模工程师", None, frozenset({"ont_engineer"}), frozenset({"itsm"}),
    )
    reviewer.require_reviewer()
    with pytest.raises(Exception) as denied:
        reviewer.require_runtime_switch()
    assert getattr(denied.value, "code") == "not_authorized"
    engineer.require_reviewer()
    engineer.require_runtime_switch()
    engineer.require_package("itsm")
