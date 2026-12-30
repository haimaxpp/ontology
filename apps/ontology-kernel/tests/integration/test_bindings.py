from collections.abc import Iterator
from threading import Lock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app

from .pg_test_support import KERNEL_ROOT, Database
from .test_draft_model import MIGRATIONS as MODEL_MIGRATIONS

CORE_DRAFT = UUID("00000000-0000-4000-8000-000000000011")
DRAFT = UUID("00000000-0000-4000-8000-000000000012")
EMPLOYEE = UUID("00000000-0000-4000-8000-000000000021")
ORGANIZATION = UUID("00000000-0000-4000-8000-000000000022")
INCIDENT = UUID("00000000-0000-4000-8000-000000000023")
EMPLOYEE_CODE = UUID("00000000-0000-4000-8000-000000000024")
ORG_CODE = UUID("00000000-0000-4000-8000-000000000025")
TICKET_NO = UUID("00000000-0000-4000-8000-000000000026")
WORKS_IN = UUID("00000000-0000-4000-8000-000000000027")
ASSIGNED_TO = UUID("00000000-0000-4000-8000-000000000028")
INCIDENT_REVISION = UUID("00000000-0000-4000-8000-000000000033")
ASSIGNED_REVISION = UUID("00000000-0000-4000-8000-000000000038")
MIGRATIONS = MODEL_MIGRATIONS


@pytest.fixture
def binding_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def client(binding_db: Database) -> Iterator[TestClient]:
    from app.api.governance import get_governance_connection, get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return binding_db.connect()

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


def _confirm(client: TestClient, package: str, draft: UUID, operation: dict, etag: int) -> dict:
    preview = _preview(client, package, draft, operation)
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(etag)},
    )
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def _register_functions(client: TestClient) -> dict[str, str]:
    created = {}
    specs = (
        ("core", CORE_DRAFT, "get_employee", ["ot_engineer"], EMPLOYEE),
        ("itsm", DRAFT, "get_incident", ["itsm_user", "itsm_ops"], INCIDENT),
    )
    etags = {"core": 1, "itsm": 1}
    for package, draft, name, roles, bind in specs:
        confirmed = _confirm(client, package, draft, {
            "kind": "create_function",
            "localName": name,
            "label": name,
            "sideEffect": False,
            "roles": roles,
            "adapter": f"{package}.{name}",
            "bindTypeIds": [str(bind)],
            "paramSchema": {"type": "object"},
            "resultSchema": {"type": "object"},
        }, etags[package])
        created[name] = confirmed["revisions"][0]["elementId"]
        etags[package] = confirmed["etag"]
    return created


def test_migration_005_creates_binding_tables(binding_db: Database) -> None:
    binding_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with binding_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        for table in (
            "object_resolver", "relation_binding", "data_binding",
            "function_def", "action_def", "business_rule", "scenario", "projection_spec",
        ):
            assert conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] == table


def test_resolver_and_binding_preview_does_not_write(client: TestClient, binding_db: Database) -> None:
    functions = _register_functions(client)
    with binding_db.connect() as conn:
        etag = conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone()[0]
    preview = client.put(
        f"/api/v1/object-types/{INCIDENT}/resolver",
        json={
            "objectTypeId": str(INCIDENT),
            "exactFunctionId": functions["get_incident"],
            "keyMap": {"ticketNo": "ticketNo"},
            "resultMap": {"ticketNo": "ticketNo"},
        },
    )
    assert preview.status_code == 200, preview.json()
    assert preview.json()["changeSetId"]
    with binding_db.connect() as conn:
        assert conn.execute("SELECT etag FROM draft WHERE id = %s", (DRAFT,)).fetchone() == (etag,)
        assert conn.execute("SELECT count(*) FROM object_resolver").fetchone() == (0,)
    missing = client.get(f"/api/v1/object-types/{INCIDENT}/resolver")
    assert missing.status_code == 200
    assert missing.json()["resolver"] is None
    assert missing.json()["readiness"] == "defined"


def test_confirm_resolver_binding_scenario_and_undo(client: TestClient) -> None:
    functions = _register_functions(client)
    etag = 2
    resolver = client.put(
        f"/api/v1/object-types/{INCIDENT}/resolver",
        json={
            "objectTypeId": str(INCIDENT),
            "exactFunctionId": functions["get_incident"],
            "keyMap": {"ticketNo": "ticketNo"},
            "resultMap": {"ticketNo": "ticketNo", "assigneeCode": "assigneeCode"},
        },
    )
    assert resolver.status_code == 200, resolver.json()
    confirmed = client.post(
        f"/api/v1/changes/{resolver.json()['changeSetId']}/confirm",
        headers={"If-Match": str(etag)},
    )
    assert confirmed.status_code == 200, confirmed.json()
    etag = confirmed.json()["etag"]
    stored = client.get(f"/api/v1/object-types/{INCIDENT}/resolver")
    assert stored.json()["resolver"]["exactFunctionId"] == functions["get_incident"]
    assert stored.json()["readiness"] == "bound"

    assignee = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property",
        "ownerTypeId": str(INCIDENT),
        "localName": "assigneeCode",
        "label": "处理人编码",
        "dataType": "string",
        "required": False,
    }, etag)
    etag = assignee["etag"]
    assignee_id = assignee["revisions"][0]["elementId"]

    employee_resolver = client.put(
        f"/api/v1/object-types/{EMPLOYEE}/resolver",
        json={
            "objectTypeId": str(EMPLOYEE),
            "exactFunctionId": functions["get_employee"],
            "keyMap": {"employeeCode": "employeeCode"},
            "resultMap": {"employeeCode": "employeeCode", "orgCode": "orgCode"},
        },
    )
    assert employee_resolver.status_code == 200, employee_resolver.json()
    core_etag = client.get("/api/v1/packages/core/working-copy").json()["etag"]
    employee_confirmed = client.post(
        f"/api/v1/changes/{employee_resolver.json()['changeSetId']}/confirm",
        headers={"If-Match": str(core_etag)},
    )
    assert employee_confirmed.status_code == 200, employee_confirmed.json()

    binding = client.put(
        f"/api/v1/link-types/{ASSIGNED_TO}/binding",
        json={
            "linkTypeId": str(ASSIGNED_TO),
            "direction": "forward",
            "sourceTypeId": str(INCIDENT),
            "targetTypeId": str(EMPLOYEE),
            "sourceKeyId": assignee_id,
            "targetKeyId": str(EMPLOYEE_CODE),
            "sourceProperty": "assigneeCode",
            "targetPrimaryKey": "employeeCode",
            "resolver": {"kind": "key"},
        },
    )
    assert binding.status_code == 200, binding.json()
    bound = client.post(
        f"/api/v1/changes/{binding.json()['changeSetId']}/confirm",
        headers={"If-Match": str(etag)},
    )
    assert bound.status_code == 200, bound.json()
    etag = bound.json()["etag"]
    stored_binding = client.get(f"/api/v1/link-types/{ASSIGNED_TO}/binding")
    assert stored_binding.json()["binding"]["resolver"]["kind"] == "key"
    assert stored_binding.json()["readiness"] == "bound"

    scenario = client.post("/api/v1/packages/itsm/scenarios", json={
        "scenarioKey": "itsm-ops-inquire",
        "title": "运维查单",
        "summary": "只读查单并沿处理人查看组织",
        "roles": ["itsm_user", "itsm_ops"],
        "includeTypeIds": [str(INCIDENT), str(EMPLOYEE), str(ORGANIZATION)],
        "includePropertyIds": [str(TICKET_NO), assignee_id, str(EMPLOYEE_CODE), str(ORG_CODE)],
        "includeLinkIds": [str(ASSIGNED_TO), str(WORKS_IN)],
        "includeFunctionIds": [functions["get_incident"]],
        "includeActionIds": [],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [[
            {"linkTypeId": str(ASSIGNED_TO), "direction": "forward"},
            {"linkTypeId": str(WORKS_IN), "direction": "forward"},
        ]],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source", "collectedAt"]},
    })
    assert scenario.status_code == 200, scenario.json()
    listed = client.get("/api/v1/packages/itsm/scenarios")
    assert listed.json()["items"] == []
    scenario_confirmed = client.post(
        f"/api/v1/changes/{scenario.json()['changeSetId']}/confirm",
        headers={"If-Match": str(etag)},
    )
    assert scenario_confirmed.status_code == 200, scenario_confirmed.json()
    listed = client.get("/api/v1/packages/itsm/scenarios")
    assert listed.json()["items"][0]["scenarioKey"] == "itsm-ops-inquire"

    stale_undo = client.post(
        f"/api/v1/changes/{bound.json()['changeSetId']}/undo",
        headers={"If-Match": str(etag)},
    )
    assert stale_undo.status_code == 409
    scenario_undone = client.post(
        f"/api/v1/changes/{scenario_confirmed.json()['changeSetId']}/undo",
        headers={"If-Match": str(scenario_confirmed.json()["etag"])},
    )
    assert scenario_undone.status_code == 200, scenario_undone.json()
    listed = client.get("/api/v1/packages/itsm/scenarios")
    assert listed.json()["items"] == []


def test_name_join_and_side_effect_function_are_rejected(client: TestClient) -> None:
    functions = _register_functions(client)
    bad_function = _preview(client, "itsm", DRAFT, {
        "kind": "create_function",
        "localName": "write_incident",
        "label": "写单",
        "sideEffect": True,
        "roles": ["itsm_ops"],
        "adapter": "itsm.write_incident",
        "bindTypeIds": [str(INCIDENT)],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    assert bad_function.status_code == 400
    named = client.put(
        f"/api/v1/link-types/{ASSIGNED_TO}/binding",
        json={
            "linkTypeId": str(ASSIGNED_TO),
            "direction": "forward",
            "sourceTypeId": str(INCIDENT),
            "targetTypeId": str(EMPLOYEE),
            "sourceKeyId": str(TICKET_NO),
            "targetKeyId": str(EMPLOYEE_CODE),
            "sourceProperty": "assigneeName",
            "targetPrimaryKey": "employeeCode",
            "resolver": {"kind": "key"},
        },
    )
    assert named.status_code == 400
    assert named.json()["code"] == "validation_error"
    missing_fn = client.put(
        f"/api/v1/object-types/{INCIDENT}/resolver",
        json={
            "objectTypeId": str(INCIDENT),
            "exactFunctionId": "00000000-0000-4000-8000-000000000099",
            "keyMap": {"ticketNo": "ticketNo"},
            "resultMap": {"ticketNo": "ticketNo"},
        },
    )
    assert missing_fn.status_code == 400


def test_release_mode_hides_unpublished_bindings(client: TestClient) -> None:
    resolver = client.get(f"/api/v1/object-types/{INCIDENT}/resolver", params={"mode": "release"})
    assert resolver.status_code == 404
    samples = client.get(f"/api/v1/object-types/{INCIDENT}/samples", params={"draftId": str(DRAFT)})
    assert samples.status_code == 200
    assert samples.json()["environment"] == "sample"
    assert samples.json()["items"]
    named = next(item for item in samples.json()["items"] if item["key"] == "GZ00000086")
    assert "assigneeName" not in named["fields"]
    assert named["fields"]["assigneeCode"] == "10002"
    hops = {item["key"]: item for item in samples.json()["hops"]}
    assert hops["GZ00000086"]["status"] == "ready"
    assert hops["GZ00000087"]["status"] == "stopped"


def _collect(client: TestClient, profile: str) -> dict:
    response = client.post("/api/v1/metadata/collect", json={"packageKey": "itsm", "profile": profile})
    assert response.status_code == 200, response.json()
    return response.json()


def _column(table: dict, name: str) -> dict:
    return next(item for item in table["columns"] if item["name"] == name)


def _bind_property(client: TestClient, property_id: str, owner: UUID, column: dict, snapshot_id: str, etag: int) -> dict:
    preview = client.put(
        f"/api/v1/properties/{property_id}/binding",
        json={
            "targetKind": "property",
            "targetId": property_id,
            "ownerTypeId": str(owner),
            "system": "itsm-middle",
            "path": column["name"],
            "mode": "virtual",
            "freshness": {"kind": "live"},
            "tableId": column["tableId"],
            "snapshotId": snapshot_id,
            "columnId": column["columnId"],
        },
    )
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(etag)},
    )
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def test_catalog_reads_definitions_not_rows_and_keeps_last_complete(client: TestClient, binding_db: Database) -> None:
    complete = _collect(client, "baseline")
    assert complete["collectionStatus"] == "complete"
    listed = client.get("/api/v1/metadata/tables", params={"packageKey": "itsm"})
    assert listed.status_code == 200, listed.json()
    payload = listed.json()
    assert payload["snapshotId"] == complete["snapshotId"]
    assert payload["collectionStatus"] == "complete"
    names = {item["name"] for item in payload["items"]}
    assert "ws_order_instance" in names
    table = client.get(
        f"/api/v1/metadata/tables/{payload['items'][0]['tableId']}",
        params={"snapshotId": payload["snapshotId"]},
    )
    assert table.status_code == 200, table.json()
    body = table.json()
    assert "rows" not in body and "samples" not in body
    assert body["columns"]
    assert all("columnId" in item and "name" in item and "dataType" in item for item in body["columns"])
    incomplete = _collect(client, "incomplete")
    assert incomplete["collectionStatus"] == "incomplete"
    assert incomplete["snapshotId"] == complete["snapshotId"]
    again = client.get("/api/v1/metadata/tables", params={"packageKey": "itsm"}).json()
    assert again["snapshotId"] == complete["snapshotId"]
    drifts = client.get("/api/v1/data-mappings/drifts", params={"packageKey": "itsm"}).json()
    assert all(item["kind"] != "column_missing" for item in drifts["items"])
    with binding_db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM catalog_snapshot WHERE collection_status = 'complete'").fetchone()[0] >= 1


def test_catalog_drift_repair_undo_and_stale_snapshot(client: TestClient) -> None:
    baseline = _collect(client, "baseline")
    table = client.get(
        "/api/v1/metadata/tables/itsm.ws_order_instance",
        params={"snapshotId": baseline["snapshotId"]},
    ).json()
    etag = client.get("/api/v1/packages/itsm/working-copy").json()["etag"]
    assignee = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property",
        "ownerTypeId": str(INCIDENT),
        "localName": "assigneeEmployeeCode",
        "label": "处理人编码",
        "dataType": "string",
        "required": False,
    }, etag)
    etag = assignee["etag"]
    assignee_id = assignee["revisions"][0]["elementId"]
    title = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property",
        "ownerTypeId": str(INCIDENT),
        "localName": "title",
        "label": "标题",
        "dataType": "string",
        "required": False,
    }, etag)
    etag = title["etag"]
    title_id = title["revisions"][0]["elementId"]
    bound = _bind_property(
        client, assignee_id, INCIDENT, {**_column(table, "assignment_to"), "tableId": table["tableId"]},
        baseline["snapshotId"], etag,
    )
    etag = bound["etag"]
    titled = _bind_property(
        client, title_id, INCIDENT, {**_column(table, "short_description"), "tableId": table["tableId"]},
        baseline["snapshotId"], etag,
    )
    etag = titled["etag"]

    drifted = _collect(client, "drift")
    findings = client.get("/api/v1/data-mappings/drifts", params={"packageKey": "itsm"}).json()["items"]
    kinds = {(item["kind"], item.get("columnName"), item.get("propertyId")) for item in findings}
    assert ("column_missing", "assignment_to", assignee_id) in kinds
    rename = next(item for item in findings if item["kind"] == "rename_candidate")
    assert rename["candidateColumn"] == "assignment_user_id"
    assert rename["autoReplace"] is False
    expand = next(item for item in findings if item["kind"] == "length_expanded")
    assert expand["columnName"] == "short_description"
    assert expand["blockPublish"] is False
    added = next(item for item in findings if item["kind"] == "column_added" and item["columnName"] == "watch_list")
    assert added["blockPublish"] is False
    missing = next(item for item in findings if item["kind"] == "column_missing")
    assert missing["blockPublish"] is True
    assert missing["blockSqlRead"] is False  # a draft reference alone cannot block a running query
    assert missing["liveChannel"] == "unpublished"
    assert missing["blockApiRead"] is False

    stale = client.put(
        f"/api/v1/properties/{assignee_id}/binding",
        json={
            "targetKind": "property",
            "targetId": assignee_id,
            "ownerTypeId": str(INCIDENT),
            "system": "itsm-middle",
            "path": "assignment_user_id",
            "mode": "virtual",
            "freshness": {"kind": "live"},
            "tableId": "itsm.ws_order_instance",
            "snapshotId": baseline["snapshotId"],
            "columnId": "itsm.ws_order_instance:assignment_user_id",
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "catalog_stale"

    drifted_table = client.get(
        "/api/v1/metadata/tables/itsm.ws_order_instance",
        params={"snapshotId": drifted["snapshotId"]},
    ).json()
    repaired = _bind_property(
        client, assignee_id, INCIDENT,
        {**_column(drifted_table, "assignment_user_id"), "tableId": drifted_table["tableId"]},
        drifted["snapshotId"], etag,
    )
    after = client.get("/api/v1/data-mappings/drifts", params={"packageKey": "itsm"}).json()["items"]
    assert not any(item["kind"] == "column_missing" and item.get("propertyId") == assignee_id for item in after)
    undone = client.post(
        f"/api/v1/changes/{repaired['changeSetId']}/undo",
        headers={"If-Match": str(repaired["etag"])},
    )
    assert undone.status_code == 200, undone.json()
    restored = client.get("/api/v1/data-mappings/drifts", params={"packageKey": "itsm"}).json()["items"]
    assert any(item["kind"] == "column_missing" and item.get("propertyId") == assignee_id for item in restored)
    force = client.post("/api/v1/data-mappings/drifts/ack", json={"packageKey": "itsm"})
    assert force.status_code in {404, 405}

    conflict = client.put(
        f"/api/v1/properties/{title_id}/binding",
        json={
            "targetKind": "property",
            "targetId": title_id,
            "ownerTypeId": str(INCIDENT),
            "system": "itsm-middle",
            "path": "short_description",
            "mode": "virtual",
            "freshness": {"kind": "live"},
            "tableId": "itsm.ws_order_instance",
            "snapshotId": drifted["snapshotId"],
            "columnId": _column(drifted_table, "short_description")["columnId"],
        },
    )
    assert conflict.status_code == 200
    stale_etag = client.post(
        f"/api/v1/changes/{conflict.json()['changeSetId']}/confirm",
        headers={"If-Match": "1"},
    )
    assert stale_etag.status_code == 409
    assert stale_etag.json()["code"] == "draft_conflict"
