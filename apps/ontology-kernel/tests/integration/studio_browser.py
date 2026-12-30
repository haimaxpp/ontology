"""Opt-in local Studio run: pytest -q tests/integration/studio_browser.py -s."""

import os
import secrets
import shutil
import socket
import subprocess
from threading import Lock, Thread

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.api.deps import get_artifact_store, get_governance_connection, get_identity_connection
from app.api.governance import get_governance_principal
from app.main import app
from app.model.draft_changes import GovernancePrincipal
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import KERNEL_ROOT, Database
from .publishable import CURRENT_INCIDENT_FIELDS, LEGACY_INCIDENT_FIELDS
from .test_authorized_reads import _activate
from .test_confirmed_actions import _prepare_actions
from .test_draft_model import MIGRATIONS
from .test_local_identity import _insert_user

PORTAL = KERNEL_ROOT.parent / "portal-web" / "apps" / "web-antd"


def _run_browser(password: str, spec: str, kernel_port: int) -> None:
    node = shutil.which("node")
    if not node:
        pytest.fail("Node.js is required for Studio browser tests")
    command = [node, "node_modules/@playwright/test/cli.js", "test", spec]
    if name := os.environ.get("ONTOCORE_E2E_GREP"):
        command.extend(["--grep", name])
    env = {key: value for key, value in os.environ.items() if not key.startswith("ONTOCORE_")}
    result = subprocess.run(
        command,
        cwd=PORTAL,
        env={
            **env,
            "ONTOCORE_E2E_ISOLATED": "1",
            "ONTOCORE_E2E_KERNEL_PORT": str(kernel_port),
            "ONTOCORE_E2E_USERNAME": "studio-test",
            "ONTOCORE_E2E_PASSWORD": password,
        },
        timeout=480,
        check=False,
    )
    if result.returncode:
        pytest.fail(f"Studio browser suite exited with status {result.returncode}", pytrace=False)


@pytest.mark.usefixtures("isolated_sample_writes")
@pytest.mark.parametrize(
    "spec",
    ["studio-p104.spec.ts", "studio-f1.spec.ts", "studio-c.spec.ts"],
    ids=["studio", "f1", "c"],
)
def test_studio_browser(
    seeded_database: Database, minio_cluster: DockerMinio, monkeypatch: pytest.MonkeyPatch, spec: str,
) -> None:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    password = secrets.token_urlsafe(24)
    _insert_user(
        seeded_database, "studio-test", password, roles=["ont_engineer", "itsm_ops"],
        packages=["core", "itsm"], employee_code="10002", display_name="隔离测试",
    )
    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return seeded_database.connect()

    store = MinioStore(
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"e2e{secrets.token_hex(8)}",
    )
    monkeypatch.setitem(app.dependency_overrides, get_identity_connection, lambda: connect)
    monkeypatch.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
    monkeypatch.setitem(app.dependency_overrides, get_artifact_store, lambda: store)
    monkeypatch.setitem(
        app.dependency_overrides, get_governance_principal,
        lambda: GovernancePrincipal("engineer-a", frozenset({"ont_engineer"}), frozenset({"core", "itsm"})),
    )
    with TestClient(app) as http:
        fields = LEGACY_INCIDENT_FIELDS if spec == "studio-p104.spec.ts" else CURRENT_INCIDENT_FIELDS
        _prepare_actions(http, incident_fields=fields)
        _activate(http)
    app.dependency_overrides.pop(get_governance_principal, None)
    with socket.socket() as listener:
        # Keep the assigned loopback socket open until Uvicorn takes ownership.
        listener.bind(("127.0.0.1", 0))
        kernel_port = listener.getsockname()[1]
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            health = httpx.get(f"http://127.0.0.1:{kernel_port}/health", timeout=10, trust_env=False)
            health.raise_for_status()
            _run_browser(password, spec, kernel_port)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                pytest.fail("Isolated kernel did not shut down cleanly")
