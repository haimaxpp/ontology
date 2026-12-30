from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app

from .pg_test_support import KERNEL_ROOT, Database

CORE_DRAFT = UUID("00000000-0000-4000-8000-000000000011")
DRAFT = UUID("00000000-0000-4000-8000-000000000012")
EMPTY_ITSM = UUID("00000000-0000-4000-8000-000000000013")
EMPLOYEE = UUID("00000000-0000-4000-8000-000000000021")
ORGANIZATION = UUID("00000000-0000-4000-8000-000000000022")
INCIDENT = UUID("00000000-0000-4000-8000-000000000023")
TICKET_NO = UUID("00000000-0000-4000-8000-000000000026")
WORKS_IN = UUID("00000000-0000-4000-8000-000000000027")
ASSIGNED_TO = UUID("00000000-0000-4000-8000-000000000028")
MIGRATIONS = (
    KERNEL_ROOT / "migrations" / "002_draft_changes.sql",
    KERNEL_ROOT / "migrations" / "003_local_identity.sql",
    KERNEL_ROOT / "migrations" / "004_interfaces_constraints.sql",
    KERNEL_ROOT / "migrations" / "005_bindings_capabilities.sql",
    KERNEL_ROOT / "migrations" / "006_release_sets.sql",
    KERNEL_ROOT / "migrations" / "007_confirmed_actions.sql",
    KERNEL_ROOT / "migrations" / "008_ai_candidates.sql",
    KERNEL_ROOT / "migrations" / "009_projections.sql",
    KERNEL_ROOT / "migrations" / "010_verification_audit.sql",
    KERNEL_ROOT / "migrations" / "011_schema_catalog.sql",
    KERNEL_ROOT / "migrations" / "012_query_routes.sql",
    KERNEL_ROOT / "migrations" / "013_restore_preview.sql",
    KERNEL_ROOT / "migrations" / "014_ai_task_signature.sql",
)


@pytest.fixture
def model_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def client(model_db: Database) -> Iterator[TestClient]:
    from app.api.governance import get_governance_connection, get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return model_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(
            app.dependency_overrides,
            get_governance_principal,
            lambda: GovernancePrincipal(
                "engineer-a", frozenset({"ont_engineer"}), frozenset({"core", "itsm"}),
            ),
        )
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        with TestClient(app) as http:
            yield http


def _preview(client: TestClient, package: str, draft: UUID, operation: dict) -> object:
    return client.post(
        f"/api/v1/packages/{package}/drafts/{draft}/changes/preview",
        json={"source": "manual", "operations": [operation]},
    )


def _apply(client: TestClient, change_id: str, action: str, etag: int) -> object:
    return client.post(f"/api/v1/changes/{change_id}/{action}", headers={"If-Match": str(etag)})


def _confirm(client: TestClient, package: str, draft: UUID, operation: dict, etag: int = 1) -> dict:
    preview = _preview(client, package, draft, operation)
    assert preview.status_code == 200, preview.json()
    confirmed = _apply(client, preview.json()["changeSetId"], "confirm", etag)
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def test_spaces_and_working_copy_read_live_drafts(client: TestClient) -> None:
    spaces = client.get("/api/v1/spaces")
    assert spaces.status_code == 200, spaces.json()
    items = {item["packageKey"]: item for item in spaces.json()["items"]}
    assert spaces.json()["releaseSetId"] is None
    assert items["core"]["draftId"] == str(CORE_DRAFT)
    assert items["itsm"]["draftId"] == str(DRAFT)
    assert items["itsm"]["draftId"] != str(EMPTY_ITSM)
    assert items["core"]["releaseId"] is None
    assert items["itsm"]["releaseTag"] is None
    assert items["itsm"]["activeScenarios"] == []
    assert items["core"]["counts"] == {
        "objectTypes": 2, "linkTypes": 2, "functions": 0, "actions": 0,
    }
    assert items["itsm"]["counts"]["objectTypes"] == 1
    assert items["itsm"]["imports"] == ["core"]

    working = client.get("/api/v1/packages/itsm/working-copy")
    assert working.status_code == 200, working.json()
    payload = working.json()
    assert payload["mode"] == "draft"
    assert payload["draftId"] == str(DRAFT)
    assert payload["etag"] == 1
    assert {item["localName"] for item in payload["objectTypes"]} == {"Incident"}
    assert {item["localName"] for item in payload["linkTypes"]} == {"assignedTo"}
    incident = payload["objectTypes"][0]
    assert incident["elementId"] == str(INCIDENT)
    assert incident["primaryKey"] == "ticketNo"


def test_canvas_keeps_imported_endpoints_and_hides_fake_instance_counts(client: TestClient) -> None:
    canvas = client.get("/api/v1/packages/itsm/canvas")
    assert canvas.status_code == 200, canvas.json()
    payload = canvas.json()
    nodes = {node["localName"]: node for node in payload["nodes"]}
    assert set(nodes) == {"Incident", "Employee"}
    assert nodes["Incident"]["packageKey"] == "itsm"
    assert nodes["Employee"]["packageKey"] == "core"
    assert nodes["Employee"]["id"] == str(EMPLOYEE)
    assert nodes["Incident"]["instanceCount"] is None
    assert "mappingRatio" not in nodes["Incident"]
    assert payload["edges"] == [{
        "id": str(ASSIGNED_TO),
        "localName": "assignedTo",
        "label": "assignedTo",
        "sourceTypeId": str(INCIDENT),
        "targetTypeId": str(EMPLOYEE),
        "cardinality": "N:1",
        "directed": True,
    }]

    core = client.get("/api/v1/packages/core/canvas").json()
    assert {node["localName"] for node in core["nodes"]} == {"Employee", "Organization"}
    assert any(edge["id"] == str(WORKS_IN) and edge["localName"] == "worksIn" for edge in core["edges"])
    assert any(edge["localName"] == "partOf" for edge in core["edges"])


def test_layout_patch_updates_positions_without_changing_model(client: TestClient, model_db: Database) -> None:
    patched = client.patch(
        "/api/v1/packages/itsm/canvas/layout",
        headers={"If-Match": '"1"'},
        json={"nodes": [{"id": str(INCIDENT), "position": {"x": 140, "y": 90}}]},
    )
    assert patched.status_code == 200, patched.json()
    canvas = client.get("/api/v1/packages/itsm/canvas").json()
    incident = next(node for node in canvas["nodes"] if node["id"] == str(INCIDENT))
    assert incident["position"] == {"x": 140, "y": 90}
    with model_db.connect() as conn:
        before = conn.execute("SELECT count(*) FROM element_revision").fetchone()
        assert conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM element_revision").fetchone() == before


def test_release_mode_is_unavailable_before_publish(client: TestClient) -> None:
    response = client.get("/api/v1/packages/itsm/working-copy?mode=release")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    canvas = client.get("/api/v1/packages/itsm/canvas?mode=release")
    assert canvas.status_code == 404
    functions = client.get("/api/v1/packages/itsm/functions?mode=release")
    assert functions.status_code == 404


def test_create_object_property_link_and_undo_restores_draft(client: TestClient, model_db: Database) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_object_type",
        "localName": "ChangeRequest",
        "label": "变更单",
        "primaryKey": "changeNo",
        "colorToken": "domain.blue",
    })
    object_id = next(item["elementId"] for item in created["revisions"] if item.get("kind") == "object_type")
    working = client.get("/api/v1/packages/itsm/working-copy").json()
    assert working["etag"] == 2
    assert any(item["localName"] == "ChangeRequest" for item in working["objectTypes"])

    property_change = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property",
        "ownerTypeId": object_id,
        "localName": "title",
        "label": "标题",
        "dataType": "string",
        "required": True,
    }, etag=2)
    assert property_change["etag"] == 3

    link = _confirm(client, "itsm", DRAFT, {
        "kind": "create_link_type",
        "localName": "requestedBy",
        "label": "申请人",
        "sourceTypeId": object_id,
        "targetTypeId": str(EMPLOYEE),
        "cardinality": "N:1",
    }, etag=3)
    canvas = client.get("/api/v1/packages/itsm/canvas").json()
    assert any(edge["localName"] == "requestedBy" for edge in canvas["edges"])

    undone = _apply(client, link["changeSetId"], "undo", 4)
    assert undone.status_code == 200, undone.json()
    canvas = client.get("/api/v1/packages/itsm/canvas").json()
    assert all(edge["localName"] != "requestedBy" for edge in canvas["edges"])


def test_model_preview_rejects_non_working_draft(client: TestClient, model_db: Database) -> None:
    preview = _preview(client, "itsm", EMPTY_ITSM, {
        "kind": "create_object_type",
        "localName": "Problem",
        "label": "问题单",
        "primaryKey": "problemNo",
    })
    assert preview.status_code == 409
    assert preview.json()["code"] == "draft_conflict"
    with model_db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM change_set").fetchone() == (0,)


def test_create_object_persists_resolved_interfaces(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_object_type",
        "localName": "ChangeRequest",
        "label": "变更单",
        "primaryKey": "changeNo",
        "interfaces": ["Identifiable"],
    })
    working = client.get("/api/v1/packages/itsm/working-copy").json()
    created_type = next(item for item in working["objectTypes"] if item["localName"] == "ChangeRequest")
    interfaces = client.get("/api/v1/packages/core/interfaces").json()["items"]
    identifiable = next(item["elementId"] for item in interfaces if item["localName"] == "Identifiable")
    assert created_type["interfaces"] == [identifiable]
    assert created["etag"] == 2


def test_domain_cannot_create_parallel_employee(client: TestClient, model_db: Database) -> None:
    preview = _preview(client, "itsm", DRAFT, {
        "kind": "create_object_type",
        "localName": "Employee",
        "label": "员工",
        "primaryKey": "employeeCode",
    })
    assert preview.status_code == 400
    assert preview.json()["code"] == "validation_error"
    with model_db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM change_set").fetchone() == (0,)


def test_link_target_outside_imports_is_rejected(client: TestClient) -> None:
    preview = _preview(client, "core", CORE_DRAFT, {
        "kind": "create_link_type",
        "localName": "owns",
        "label": "拥有",
        "sourceTypeId": str(EMPLOYEE),
        "targetTypeId": str(INCIDENT),
        "cardinality": "1:N",
    })
    assert preview.status_code == 409
    assert preview.json()["code"] == "impact_blocked"


def test_interfaces_constraints_and_neighborhood(client: TestClient, model_db: Database) -> None:
    listed = client.get("/api/v1/packages/core/interfaces")
    assert listed.status_code == 200, listed.json()
    names = {item["localName"] for item in listed.json()["items"]}
    assert {"Identifiable", "HasLifecycle", "HasOwner"} <= names

    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_interface",
        "localName": "Ticketed",
        "label": "可开单",
        "requiredProps": ["ticketNo"],
    })
    interfaces = client.get("/api/v1/packages/itsm/interfaces").json()["items"]
    assert any(item["localName"] == "Ticketed" for item in interfaces)

    constraint = _confirm(client, "itsm", DRAFT, {
        "kind": "create_constraint",
        "localName": "ticketNoNote",
        "label": "单号说明",
        "targetKind": "property",
        "targetId": str(TICKET_NO),
        "constraintKind": "note",
        "payload": {"text": "完整单号禁止相似检索"},
    }, etag=2)
    working = client.get("/api/v1/packages/itsm/working-copy").json()
    assert any(item["localName"] == "ticketNoNote" for item in working["constraints"])

    neighborhood = client.get(f"/api/v1/object-types/{INCIDENT}/neighborhood?hops=1")
    assert neighborhood.status_code == 200, neighborhood.json()
    assert {node["localName"] for node in neighborhood.json()["nodes"]} == {"Incident", "Employee"}
    assert neighborhood.json()["edges"][0]["id"] == str(ASSIGNED_TO)

    undone = _apply(client, created["changeSetId"], "undo", 3)
    assert undone.status_code == 200, undone.json()
    interfaces = client.get("/api/v1/packages/itsm/interfaces").json()["items"]
    assert all(item["localName"] != "Ticketed" for item in interfaces)
    assert constraint["etag"] == 3


def test_convenience_object_type_post_returns_preview_without_writing(
    client: TestClient, model_db: Database,
) -> None:
    preview = client.post("/api/v1/packages/itsm/object-types", json={
        "localName": "Problem",
        "label": "问题单",
        "primaryKey": "problemNo",
    })
    assert preview.status_code == 200, preview.json()
    assert preview.json()["changeSetId"]
    with model_db.connect() as conn:
        assert conn.execute(
            "SELECT count(*) FROM element WHERE local_name = 'Problem'"
        ).fetchone() == (0,)
        assert conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone() == (1,)


def test_object_type_patch_rejects_local_name_change(client: TestClient) -> None:
    working = client.get("/api/v1/packages/itsm/working-copy").json()
    incident = working["objectTypes"][0]
    preview = client.patch(f"/api/v1/object-types/{INCIDENT}", json={
        "baseRevisionId": incident["revisionId"],
        "localName": "Ticket",
        "label": "故障单",
    })
    assert preview.status_code == 400
    assert preview.json()["code"] == "validation_error"


def test_only_one_concurrent_model_confirmation_applies(client: TestClient, model_db: Database) -> None:
    preview = _preview(client, "itsm", DRAFT, {
        "kind": "create_object_type",
        "localName": "Problem",
        "label": "问题单",
        "primaryKey": "problemNo",
    })
    assert preview.status_code == 200, preview.json()
    change_id = preview.json()["changeSetId"]
    rendezvous = Barrier(2, timeout=20)

    def confirm() -> int:
        rendezvous.wait()
        return _apply(client, change_id, "confirm", 1).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(confirm) for _ in range(2)]
        assert sorted(result.result(timeout=30) for result in results) == [200, 409]
    with model_db.connect() as conn:
        assert conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone() == (2,)
        assert conn.execute(
            "SELECT count(*) FROM element WHERE local_name = 'Problem'"
        ).fetchone() == (1,)


def test_failed_model_audit_rolls_back_confirmation(client: TestClient, model_db: Database) -> None:
    preview = _preview(client, "itsm", DRAFT, {
        "kind": "create_object_type",
        "localName": "Problem",
        "label": "问题单",
        "primaryKey": "problemNo",
    })
    assert preview.status_code == 200, preview.json()
    model_db.psql("ALTER TABLE governance_audit ADD CHECK (outcome <> 'success');")
    with TestClient(app, raise_server_exceptions=False) as http:
        failed = http.post(
            f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
            headers={"If-Match": "1"},
        )
    assert failed.status_code == 503
    assert failed.json()["code"] == "dependency_unavailable"
    with model_db.connect() as conn:
        assert conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone() == (1,)
        assert conn.execute(
            "SELECT count(*) FROM element WHERE local_name IN ('Problem', 'problemNo')"
        ).fetchone() == (0,)
        assert conn.execute("SELECT status FROM change_set").fetchone() == ("preview",)


def test_function_list_exposes_bind_targets(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_function",
        "localName": "readIncidentDraft",
        "label": "读故障单草稿",
        "sideEffect": False,
        "adapter": "itsm.readIncidentDraft",
        "bindTypeIds": [str(INCIDENT)],
        "timeoutMs": 1200,
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    function_id = created["revisions"][0]["elementId"]
    listed = client.get("/api/v1/packages/itsm/functions")
    assert listed.status_code == 200, listed.json()
    item = next(row for row in listed.json()["items"] if row["elementId"] == function_id)
    assert item["adapter"] == "itsm.readIncidentDraft"
    assert item["bindTypeIds"] == [str(INCIDENT)]
    assert item["timeoutMs"] == 1200
    assert item["sideEffect"] is False
    rule = _confirm(client, "itsm", DRAFT, {
        "kind": "create_business_rule",
        "localName": "incidentTicketReady",
        "label": "单号就绪",
        "evaluator": "itsm.ticket_exists",
        "reasonCode": "missing_ticket",
    }, etag=2)
    rules = client.get("/api/v1/packages/itsm/business-rules")
    assert rules.status_code == 200, rules.json()
    found = next(row for row in rules.json()["items"] if row["elementId"] == rule["revisions"][0]["elementId"])
    assert found["evaluator"] == "itsm.ticket_exists"
    assert found["reasonCode"] == "missing_ticket"


def test_migration_004_replay_and_payload_guard(model_db: Database) -> None:
    model_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with model_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        assert conn.execute("SELECT to_regclass('public.interface_def')").fetchone()[0] == "interface_def"
        assert conn.execute("SELECT to_regclass('public.constraint_def')").fetchone()[0] == "constraint_def"
