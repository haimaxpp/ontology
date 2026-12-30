"""P1-11 isolated confirmed writes: preview, token, idempotency and audit."""

from collections.abc import Iterator
from threading import Lock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.adapters.sample import writer as sample_writer
from app.main import app
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
from .publishable import LEGACY_INCIDENT_FIELDS, confirm_op, working
from .test_authorized_reads import _activate, _login, _prepare_runtime, _user
from .test_draft_model import MIGRATIONS
from .test_release_sets import _publish, _validate


@pytest.fixture
def runtime_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def minio_store(minio_cluster: DockerMinio) -> MinioStore:
    return MinioStore(
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"act{uuid4().hex[:16]}",
    )


@pytest.fixture
def client(
    runtime_db: Database, minio_store: MinioStore, isolated_sample_writes: None,
) -> Iterator[TestClient]:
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


def _prepare_actions(client: TestClient, *, incident_fields: tuple[str, str] = LEGACY_INCIDENT_FIELDS) -> None:
    _prepare_runtime(client, incident_fields=incident_fields)
    confirm_op(client, "itsm", {
        "kind": "create_action",
        "localName": "urge_incident",
        "label": "催办",
        "risk": "L1",
        "roles": ["itsm_user", "itsm_ops"],
        "adapter": "itsm.urge_incident",
        "bindTypeIds": [],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    actions = {item["localName"]: item["elementId"] for item in client.get("/api/v1/packages/itsm/actions").json()["items"]}
    incident = working(client, "itsm")
    incident_id = next(item["elementId"] for item in incident["objectTypes"] if item["localName"] == "Incident")
    confirm_op(client, "itsm", {
        "kind": "create_scenario",
        "scenarioKey": "itsm-self-service",
        "title": "本人报障",
        "summary": "员工为本人建单",
        "roles": ["authenticated_employee"],
        "includeTypeIds": [incident_id],
        "includePropertyIds": [],
        "includeLinkIds": [],
        "includeFunctionIds": [],
        "includeActionIds": [actions["create_incident"]],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source"]},
    })
    confirm_op(client, "itsm", {
        "kind": "create_scenario",
        "scenarioKey": "itsm-follow-up",
        "title": "原单催办",
        "summary": "对原单催办",
        "roles": ["itsm_user", "itsm_ops"],
        "includeTypeIds": [incident_id],
        "includePropertyIds": [],
        "includeLinkIds": [],
        "includeFunctionIds": [],
        "includeActionIds": [actions["urge_incident"]],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source"]},
    })


def _preview(client: TestClient, headers: dict[str, str], name: str, scenario: str, params: dict, client_key: str):
    return client.post(
        f"/api/v1/runtime/actions/{name}/preview",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": scenario, "clientKey": client_key, "params": params},
    )


def _submit(client: TestClient, headers: dict[str, str], name: str, scenario: str, params: dict, client_key: str, token: str):
    return client.post(
        f"/api/v1/runtime/actions/{name}/submit",
        headers=headers,
        json={
            "packageKey": "itsm", "scenarioKey": scenario, "clientKey": client_key,
            "params": params, "confirmToken": token,
        },
    )


def test_migration_007_creates_action_tables(runtime_db: Database) -> None:
    runtime_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with runtime_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        for table in ("action_audit", "confirm_token", "action_idempotency", "urge_lease"):
            assert conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] == table


def test_confirmed_sample_writes(client: TestClient, runtime_db: Database) -> None:
    sample_writer.reset_sample_writes()
    sample_writer.FAIL_MODE = None
    _prepare_actions(client)
    first_set = _activate(client)
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    _user(runtime_db, "other", ["itsm_user"], "10008")
    reporter = _login(client, "reporter")
    other = _login(client, "other")
    pending_key = str(uuid4())
    pending = _preview(client, reporter, "create_incident", "itsm-self-service", {"title": "VPN"}, pending_key)
    assert pending.status_code == 200, pending.json()
    assert pending.json()["data"]["outcome"] == "pending"
    assert pending.json()["meta"]["adapter_called"] is False
    assert sample_writer.WRITES == []
    create_key = str(uuid4())
    params = {"title": "VPN 断开", "description": "连上即断", "contact": "13800000000"}
    preview = _preview(client, reporter, "create_incident", "itsm-self-service", params, create_key)
    assert preview.status_code == 200, preview.json()
    assert preview.json()["data"]["outcome"] == "preview_ok"
    assert preview.json()["meta"]["adapter_called"] is False
    assert sample_writer.WRITES == []
    token = preview.json()["data"]["confirmToken"]
    preview_meta = preview.json()["meta"]
    assert preview_meta["auditTraceId"] == preview_meta["traceId"]
    assert "auditTraceId" not in pending.json()["meta"]
    stolen = _submit(client, other, "create_incident", "itsm-self-service", params, create_key, token)
    assert stolen.json()["data"]["reason"] == "token_invalid"
    assert "auditTraceId" not in stolen.json()["meta"]
    assert sample_writer.WRITES == []
    created = _submit(client, reporter, "create_incident", "itsm-self-service", params, create_key, token)
    assert created.status_code == 200, created.json()
    assert created.json()["data"]["outcome"] == "executed"
    assert created.json()["data"]["reporterCode"] == "10001"
    created_meta = created.json()["meta"]
    assert created_meta["auditTraceId"] == created_meta["traceId"]
    assert len(sample_writer.WRITES) == 1
    replay = _submit(client, reporter, "create_incident", "itsm-self-service", params, create_key, token)
    assert replay.json()["data"]["outcome"] == "executed"
    replay_meta = replay.json()["meta"]
    assert replay_meta["replay"] is True
    assert replay_meta["traceId"] != created_meta["traceId"]
    assert replay_meta["auditTraceId"] == created_meta["auditTraceId"]
    _user(runtime_db, "auditor", ["reviewer"], "10002")
    auditor = _login(client, "auditor")
    audit_url = f'/api/v1/audit/actions?traceId={replay_meta["auditTraceId"]}'
    audited = client.get(audit_url, headers=auditor)
    assert audited.status_code == 200, audited.json()
    reporter_id = client.get("/api/v1/auth/me", headers=reporter).json()["userId"]
    assert [(row["userId"], row["phase"]) for row in audited.json()["items"]] == [
        (reporter_id, "submit"), (reporter_id, "result"),
    ]
    assert client.get(audit_url, headers=other).status_code == 403
    assert len(sample_writer.WRITES) == 1
    urge_key = str(uuid4())
    urge_preview = _preview(
        client, reporter, "urge_incident", "itsm-follow-up", {"ticketNo": "GZ00000086"}, urge_key,
    )
    assert urge_preview.json()["data"]["outcome"] == "preview_ok", urge_preview.json()
    urged = _submit(
        client, reporter, "urge_incident", "itsm-follow-up", {"ticketNo": "GZ00000086"},
        urge_key, urge_preview.json()["data"]["confirmToken"],
    )
    assert urged.json()["data"]["outcome"] == "executed", urged.json()
    throttle_key = str(uuid4())
    throttle_preview = _preview(
        client, reporter, "urge_incident", "itsm-follow-up", {"ticketNo": "GZ00000086"}, throttle_key,
    )
    throttled = _submit(
        client, reporter, "urge_incident", "itsm-follow-up", {"ticketNo": "GZ00000086"},
        throttle_key, throttle_preview.json()["data"]["confirmToken"],
    )
    assert throttled.json()["data"]["reason"] == "urge_throttled"
    assert throttled.json()["meta"]["auditTraceId"] == throttled.json()["meta"]["traceId"]
    timeout_key = str(uuid4())
    timeout_params = {"title": "超时单", "description": "未知", "contact": "13800000001"}
    timeout_preview = _preview(client, reporter, "create_incident", "itsm-self-service", timeout_params, timeout_key)
    sample_writer.FAIL_MODE = "timeout"
    unknown = _submit(
        client, reporter, "create_incident", "itsm-self-service", timeout_params,
        timeout_key, timeout_preview.json()["data"]["confirmToken"],
    )
    assert unknown.json()["data"]["outcome"] == "unknown"
    writes_after_timeout = len(sample_writer.WRITES)
    replay_unknown = _submit(
        client, reporter, "create_incident", "itsm-self-service", timeout_params,
        timeout_key, timeout_preview.json()["data"]["confirmToken"],
    )
    assert replay_unknown.json()["data"]["outcome"] == "unknown"
    assert replay_unknown.json()["meta"]["auditTraceId"] == unknown.json()["meta"]["traceId"]
    assert len(sample_writer.WRITES) == writes_after_timeout
    sample_writer.FAIL_MODE = None
    stale_key = str(uuid4())
    stale_params = {"title": "换版", "description": "旧令牌", "contact": "13800000002"}
    stale_preview = _preview(client, reporter, "create_incident", "itsm-self-service", stale_params, stale_key)
    confirm_op(client, "itsm", {
        "kind": "create_interface", "localName": "Ticketed", "label": "可开单", "requiredProps": ["ticketNo"],
    })
    validated = _validate(client, "0.1.1")
    published = _publish(client, validated.json()["validationId"], "0.1.1")
    switched = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": published.json()["releaseSetId"], "expectedReleaseSetId": first_set,
    })
    assert switched.status_code == 200, switched.json()
    stale = _submit(
        client, reporter, "create_incident", "itsm-self-service", stale_params,
        stale_key, stale_preview.json()["data"]["confirmToken"],
    )
    assert stale.json()["data"]["reason"] == "release_changed"
    assert "auditTraceId" not in stale.json()["meta"]
    replay_after_switch = _submit(client, reporter, "create_incident", "itsm-self-service", params, create_key, token)
    assert replay_after_switch.json()["meta"]["originalReleaseSetId"] == first_set
    assert replay_after_switch.json()["meta"]["auditTraceId"] == created_meta["auditTraceId"]
    assert len(sample_writer.WRITES) == writes_after_timeout
    assert all(item.get("summary") != "换版" for item in sample_writer.WRITES)


@pytest.mark.parametrize('state_after_preview', ['closed', 'missing'])
def test_urge_requires_current_status(
    client: TestClient, runtime_db: Database, monkeypatch: pytest.MonkeyPatch, state_after_preview: str,
) -> None:
    _prepare_actions(client)
    _activate(client)
    _user(runtime_db, "operator", ["itsm_ops", "reviewer"], "10002")
    operator = _login(client, "operator")
    sample_writer.reset_sample_writes()
    monkeypatch.setattr(sample_writer, "FAIL_MODE", None)
    name, scenario = "urge_incident", "itsm-follow-up"
    records = sample_writer.SAMPLE_CATALOG.records["Incident"]
    active_key = "GZ00000086"
    active = records[active_key]
    params = {"ticketNo": active_key}

    closed = _preview(client, operator, name, scenario, {"ticketNo": "GZ00000021"}, str(uuid4())).json()
    assert closed["data"]["outcome"] == "rejected"
    assert closed["data"]["reason"] == "incident_closed"
    assert "confirmToken" not in closed["data"]
    monkeypatch.setitem(records, active_key, {**active, "status": "未登记状态", "rawStatus": 99})
    unknown = _preview(client, operator, name, scenario, params, str(uuid4())).json()
    assert unknown["data"]["reason"] == "incident_status_unknown"
    assert "confirmToken" not in unknown["data"]

    monkeypatch.setitem(records, active_key, active)
    key = str(uuid4())
    preview = _preview(client, operator, name, scenario, params, key).json()
    assert preview["data"]["outcome"] == "preview_ok"
    assert sample_writer.WRITES == []
    if state_after_preview == "missing":
        monkeypatch.delitem(records, active_key)
    else:
        monkeypatch.setitem(records, active_key, {**active, "status": "关闭", "rawStatus": 5})
    token = preview["data"]["confirmToken"]
    stopped = _submit(client, operator, name, scenario, params, key, token).json()
    assert stopped["data"]["outcome"] == "rejected"
    assert stopped["data"]["reason"] == "stale_precondition"
    assert stopped["meta"]["adapter_called"] is False
    trace = stopped["meta"]["auditTraceId"]
    audited = client.get(f"/api/v1/audit/actions?traceId={trace}", headers=operator)
    assert [(row["phase"], row["reasonCode"]) for row in audited.json()["items"]] == [
        ("submit", "stale_precondition"),
    ]
    assert sample_writer.WRITES == []

    monkeypatch.setitem(records, active_key, active)
    replay = _submit(client, operator, name, scenario, params, key, token).json()
    assert replay["data"]["reason"] == "stale_precondition"
    assert replay["meta"]["auditTraceId"] == trace
    assert sample_writer.WRITES == []
    next_key = str(uuid4())
    fresh = _preview(client, operator, name, scenario, params, next_key).json()["data"]
    submitted = _submit(client, operator, name, scenario, params, next_key, fresh["confirmToken"]).json()
    assert submitted["data"]["outcome"] == "executed"
    assert submitted["data"]["urgeCount"] == 1
    assert len(sample_writer.WRITES) == 1
