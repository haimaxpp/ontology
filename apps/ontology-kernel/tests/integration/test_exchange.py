"""P1-12 isolated domain registration, export/import and AI candidates."""

from collections.abc import Iterator
from threading import Lock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.identity import hash_password
from app.main import app

from .pg_test_support import Database
from .test_draft_model import CORE_DRAFT, MIGRATIONS


class FixtureGenerator:
    def generate(self, text: str, goal: str | None) -> list[dict]:
        return [{
            "kind": "object_type",
            "qualifiedName": "oa:LeaveRequest",
            "payload": {"localName": "LeaveRequest", "label": "请假单", "primaryKey": "requestNo"},
            "sourceSpan": {"start": 0, "end": min(len(text), 12), "quote": text[:12]},
        }]


@pytest.fixture
def exchange_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    with seeded_database.connect() as conn:
        user_id = uuid4()
        conn.execute(
            """
            INSERT INTO local_user (id, username, password_hash, display_name, roles, employee_code)
            VALUES (%s, 'engineer', %s, 'engineer', %s, NULL)
            """,
            (user_id, hash_password("exchange-pass"), ["ont_engineer"]),
        )
        conn.execute(
            "INSERT INTO local_user_package (user_id, package_key) VALUES (%s, 'core'), (%s, 'itsm')",
            (user_id, user_id),
        )
    return seeded_database


@pytest.fixture
def client(exchange_db: Database) -> Iterator[TestClient]:
    from app.api.deps import get_governance_connection, get_identity_connection
    from app.api.exchange import get_candidate_generator

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return exchange_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_identity_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_candidate_generator, lambda: FixtureGenerator())
        with TestClient(app) as http:
            yield http


def _login(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": "engineer", "password": "exchange-pass"})
    assert response.status_code == 200, response.json()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_migration_008_creates_candidate_tables(exchange_db: Database) -> None:
    exchange_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with exchange_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        assert conn.execute("SELECT to_regclass('public.ai_candidate_batch')").fetchone()[0] == "ai_candidate_batch"


def test_local_material_builds_isolated_domain_with_core_reference(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.exchange import get_candidate_generator

    monkeypatch.delitem(app.dependency_overrides, get_candidate_generator)
    headers = _login(client)
    created = client.post("/api/v1/packages", headers=headers, json={
        "packageKey": "oa", "label": "OA 请假域", "maintainerKey": "oa-team", "coreDraftId": str(CORE_DRAFT),
    })
    assert created.status_code == 201, created.json()
    url = "/api/v1/packages/oa/working-copy"
    draft = client.get(url, headers=headers).json()
    edit = {**headers, "If-Match": str(draft["etag"])}
    path = "/api/v1/ai/modeling/candidates"
    material = (
        "关系：LeaveRequest | applicant | 申请人 | core:Employee | N:1\n"
        "对象：请假单 | LeaveRequest | leaveNo | 请假单号\n"
        "属性：LeaveRequest | applicantEmployeeCode | 申请人编码 | string\n"
        "同义词：LeaveRequest | 请假申请\n"
    )
    batch = client.post(path, headers=edit, json={
        "packageKey": "oa", "draftId": draft["draftId"], "taskKind": "create",
        "sources": [{"kind": "text", "text": material}],
    })
    assert batch.status_code == 200, batch.json()
    payload = batch.json()
    items = {item["kind"]: item for item in payload["candidates"]}
    assert set(items) == {"object_type", "property", "link_type", "alias"}
    assert not any("bindingPlan" in item["payload"] for item in items.values())
    link = items["link_type"]
    assert link["sourceSpan"]["quote"] == material.splitlines()[0]
    assert link["dependsOnCandidateIds"] == [items["object_type"]["candidateId"]]
    selection = {"batchId": payload["batchId"]}
    blocked = client.post(f"{path}/accept", headers=edit, json={
        **selection, "candidateIds": [link["candidateId"]],
    })
    assert blocked.status_code == 409, blocked.json()
    preview = client.post(f"{path}/accept", headers=edit, json={
        **selection, "candidateIds": [item["candidateId"] for item in items.values()],
    })
    assert preview.status_code == 200, preview.json()
    assert client.get(url, headers=headers).json()["etag"] == draft["etag"]
    confirm = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=edit)
    assert confirm.status_code == 200, confirm.json()
    after = client.get(url, headers=headers).json()
    assert [(item["localName"], item["synonyms"]) for item in after["objectTypes"]] == [
        ("LeaveRequest", ["请假申请"]),
    ]
    exported = client.get("/api/v1/packages/oa/export", headers=headers).json()
    assert exported["linkTypes"][0]["targetRef"] == "core:Employee"


def test_register_export_import_and_ai_preview(client: TestClient) -> None:
    headers = _login(client)
    created = client.post("/api/v1/packages", headers=headers, json={
        "packageKey": "oa",
        "label": "OA 样例",
        "maintainerKey": "oa-team",
        "coreDraftId": str(CORE_DRAFT),
        "scope": "离线复用",
    })
    assert created.status_code == 201, created.json()
    duplicate = client.post("/api/v1/packages", headers=headers, json={
        "packageKey": "oa", "label": "OA 样例", "maintainerKey": "oa-team", "coreDraftId": str(CORE_DRAFT),
    })
    assert duplicate.status_code == 409
    spaces = client.get("/api/v1/spaces", headers=headers).json()["items"]
    assert any(item["packageKey"] == "oa" and item["releaseId"] is None for item in spaces)
    exported = client.get("/api/v1/packages/itsm/export?format=model", headers=headers)
    assert exported.status_code == 200, exported.json()
    assert exported.json()["schemaVersion"] == 1
    owl = client.get("/api/v1/packages/itsm/export?format=owl", headers=headers)
    assert owl.status_code == 200
    assert "owl:Class" in owl.text
    imported = client.post("/api/v1/packages/oa/import", headers=headers, json={
        "schemaVersion": 1,
        "packageKey": "oa",
        "objectTypes": [{"localName": "Notice", "label": "通知", "primaryKey": "noticeNo"}],
    })
    assert imported.status_code == 200, imported.json()
    working = client.get("/api/v1/packages/oa/working-copy", headers=headers).json()
    assert working["etag"] == 1
    confirmed = client.post(
        f"/api/v1/changes/{imported.json()['changeSetId']}/confirm",
        headers={**headers, "If-Match": "1"},
    )
    assert confirmed.status_code == 200, confirmed.json()
    after = client.get("/api/v1/packages/oa/working-copy", headers=headers).json()
    assert any(item["localName"] == "Notice" for item in after["objectTypes"])
    missing_gateway = client.post(
        "/api/v1/ai/modeling/candidates",
        headers={**headers, "If-Match": str(after["etag"])},
        json={
            "packageKey": "oa",
            "draftId": after["draftId"],
            "source": {"kind": "text", "text": "请假单包含申请编号"},
        },
    )
    # Fixture generator is injected for this suite; production default stays fail-closed.
    assert missing_gateway.status_code == 200, missing_gateway.json()
    batch = missing_gateway.json()
    assert batch["status"] == "ready"
    assert batch["candidates"][0]["sourceSpan"]["quote"]
    accepted = client.post(
        "/api/v1/ai/modeling/candidates/accept",
        headers={**headers, "If-Match": str(after["etag"])},
        json={"batchId": batch["batchId"], "candidateIds": [batch["candidates"][0]["candidateId"]]},
    )
    assert accepted.status_code == 200, accepted.json()
    still = client.get("/api/v1/packages/oa/working-copy", headers=headers).json()
    assert still["etag"] == after["etag"]
    assert not any(item["localName"] == "LeaveRequest" for item in still["objectTypes"])
    assert UUID(after["draftId"])


def _structure_document() -> dict:
    return {
        "schemaVersion": 1,
        "packageKey": "itsm",
        "objectTypes": [
            {"localName": "Bulletin", "primaryKey": "bulletinNo"},
            {"localName": "Topic", "primaryKey": "topicCode"},
        ],
        "properties": [
            {"ownerLocalName": "Bulletin", "localName": "caption", "dataType": "string", "required": True},
        ],
        "linkTypes": [
            {"localName": "classifiedBy", "sourceRef": "itsm:Bulletin", "targetRef": "itsm:Topic", "cardinality": "N:1"},
        ],
    }


def test_structure_import_previews_and_confirms_one_batch(client: TestClient) -> None:
    headers = _login(client)
    working_url = "/api/v1/packages/itsm/working-copy"
    before = client.get(working_url, headers=headers).json()
    etag = before["etag"]
    change_headers = {**headers, "If-Match": str(etag)}
    preview = client.post("/api/v1/packages/itsm/import", headers=change_headers, json=_structure_document())
    assert preview.status_code == 200, preview.json()
    result = preview.json()
    assert [item["field"] for item in result["diff"]] == [
        "create_object_type", "create_object_type", "create_property", "create_link_type",
    ]
    assert client.get(working_url, headers=headers).json()["etag"] == etag
    confirmed = client.post(f"/api/v1/changes/{result['changeSetId']}/confirm", headers=change_headers)
    assert confirmed.status_code == 200, confirmed.json()
    assert confirmed.json()["etag"] == etag + 1
    exported = client.get("/api/v1/packages/itsm/export?format=model", headers=headers).json()
    assert {"Bulletin", "Topic"} <= {item["localName"] for item in exported["objectTypes"]}
    assert any(item["localName"] == "caption" and item["required"] for item in exported["properties"])
    assert any(item["localName"] == "classifiedBy" for item in exported["linkTypes"])


def test_undo_structure_import_removes_internal_dependencies_in_one_batch(client: TestClient) -> None:
    headers = _login(client)
    preview = client.post("/api/v1/packages/itsm/import", headers=headers, json=_structure_document())
    assert preview.status_code == 200, preview.json()
    url = f"/api/v1/changes/{preview.json()['changeSetId']}"
    confirmed = client.post(f"{url}/confirm", headers={**headers, "If-Match": str(preview.json()["etag"])})
    assert confirmed.status_code == 200, confirmed.json()
    undone = client.post(f"{url}/undo", headers={**headers, "If-Match": str(confirmed.json()["etag"])})
    assert undone.status_code == 200, undone.json()
    exported = client.get("/api/v1/packages/itsm/export", headers=headers).json()
    assert not any(item["localName"] in {"Bulletin", "Topic"} for item in exported["objectTypes"])
    assert not any(item["localName"] == "classifiedBy" for item in exported["linkTypes"])


@pytest.mark.parametrize("reference", ["relationship", "function"])
def test_undo_structure_import_preserves_live_importer_references(client: TestClient, reference: str) -> None:
    headers = _login(client)
    core = client.post("/api/v1/packages/core/import", headers=headers, json={
        "schemaVersion": 1, "packageKey": "core",
        "objectTypes": [{"localName": "Topic", "primaryKey": "topicCode"}],
    })
    assert core.status_code == 200, core.json()
    core_url = f"/api/v1/changes/{core.json()['changeSetId']}"
    core_saved = client.post(f"{core_url}/confirm", headers={**headers, "If-Match": str(core.json()["etag"])})
    assert core_saved.status_code == 200, core_saved.json()
    model: dict = {"schemaVersion": 1, "packageKey": "itsm"}
    if reference == "relationship":
        model["linkTypes"] = [{
            "localName": "classifiedBy", "sourceRef": "itsm:Incident", "targetRef": "core:Topic", "cardinality": "N:1",
        }]
    else:
        model["functions"] = [{
            "localName": "readTopic", "bindTypeRefs": ["core:Topic"], "adapter": "itsm.readTopic", "sideEffect": False,
        }]
    itsm = client.post("/api/v1/packages/itsm/import", headers=headers, json=model)
    assert itsm.status_code == 200, itsm.json()
    itsm_saved = client.post(
        f"/api/v1/changes/{itsm.json()['changeSetId']}/confirm", headers={**headers, "If-Match": str(itsm.json()["etag"])},
    )
    assert itsm_saved.status_code == 200, itsm_saved.json()

    etag = core_saved.json()["etag"]
    undone = client.post(f"{core_url}/undo", headers={**headers, "If-Match": str(etag)})

    assert undone.status_code == 409, undone.json()
    assert undone.json()["code"] == "impact_blocked"
    working = client.get("/api/v1/packages/core/working-copy", headers=headers).json()
    assert working["etag"] == etag
    assert any(item["localName"] == "Topic" for item in working["objectTypes"])


@pytest.mark.parametrize("conflict", ["duplicate", "invalid_relation"])
def test_structure_import_rejects_entire_document_before_confirmation(client: TestClient, conflict: str) -> None:
    headers = _login(client)
    working_url = "/api/v1/packages/itsm/working-copy"
    before = client.get(working_url, headers=headers).json()
    document = _structure_document()
    if conflict == "duplicate":
        document["objectTypes"].append({"localName": "Incident", "primaryKey": "ticketNo"})
    else:
        document["linkTypes"][0]["targetRef"] = "itsm:UnknownTopic"
    preview = client.post("/api/v1/packages/itsm/import", headers=headers, json=document)
    assert preview.status_code == (400 if conflict == "duplicate" else 409), preview.json()
    after = client.get(working_url, headers=headers).json()
    assert after["etag"] == before["etag"]
    assert after["objectTypes"] == before["objectTypes"]


def test_structure_import_recreates_interfaces_shapes_and_execution_definitions(client: TestClient) -> None:
    headers = _login(client)
    document = _structure_document()
    document["objectTypes"][0]["interfaces"] = ["itsm:HasCaption"]
    document["interfaces"] = [{"localName": "HasCaption", "requiredProps": ["caption"]}]
    document["constraints"] = [{
        "localName": "CaptionShape", "targetKind": "property", "targetRef": "itsm:Bulletin.caption",
        "constraintKind": "shacl_shape", "payload": {"turtle": ":CaptionShape a sh:PropertyShape ."},
    }]
    document["businessRules"] = [{"localName": "bulletinCheck", "evaluator": "itsm.bulletin_exists"}]
    document["functions"] = [{
        "localName": "readBulletin", "bindTypeRefs": ["itsm:Bulletin"], "timeoutMs": 1200,
        "sideEffect": False, "adapter": "itsm.readBulletin",
    }]
    document["actions"] = [{
        "localName": "reviewBulletin", "bindTypeRefs": ["itsm:Bulletin"], "risk": "L2",
        "ruleRefs": ["itsm:bulletinCheck"], "roles": ["itsm_ops"], "adapter": "itsm.reviewBulletin",
    }]
    preview = client.post("/api/v1/packages/itsm/import", headers=headers, json=document)
    assert preview.status_code == 200, preview.json()
    result = preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{result['changeSetId']}/confirm",
        headers={**headers, "If-Match": str(result["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    exported = client.get("/api/v1/packages/itsm/export", headers=headers).json()
    for section in ("objectTypes", "constraints", "businessRules", "interfaces", "functions", "actions"):
        given = document[section][0]
        actual = next(item for item in exported[section] if item["localName"] == given["localName"])
        assert {key: actual.get(key) for key in given} == given
    # A package document exported by this endpoint is valid input. The same
    # draft must report a name collision, not misinterpret it as a new domain.
    repeated = client.post("/api/v1/packages/itsm/import", headers=headers, json=exported)
    assert repeated.status_code == 400, repeated.json()
    assert "同名" in repeated.json()["message"]


def _confirm_definition(client: TestClient, headers: dict[str, str], operation: dict) -> dict:
    draft = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    preview = client.post(
        f"/api/v1/packages/itsm/drafts/{draft['draftId']}/changes/preview", headers=headers,
        json={"source": "manual", "operations": [operation]},
    )
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={**headers, "If-Match": str(draft["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def test_structure_export_includes_execution_definitions_without_binding(client: TestClient) -> None:
    headers = _login(client)
    work = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    incident = next(item["elementId"] for item in work["objectTypes"] if item["localName"] == "Incident")
    param_schema = {"type": "object", "required": ["ticketNo"], "properties": {"ticketNo": {"type": "string"}}}
    guard = _confirm_definition(client, headers, {
        "kind": "create_business_rule", "localName": "ticketCheck",
        "evaluator": "itsm.ticket_exists", "inputMap": {"ticketNo": "ticketNo"},
    })["revisions"][0]["elementId"]
    _confirm_definition(client, headers, {
        "kind": "create_function", "localName": "readTicket", "sideEffect": False,
        "bindTypeIds": [incident], "paramSchema": param_schema, "timeoutMs": 900,
    })
    _confirm_definition(client, headers, {
        "kind": "create_action", "localName": "reviewTicket", "risk": "L1", "roles": ["itsm_ops"],
        "bindTypeIds": [incident], "ruleIds": [guard], "paramSchema": param_schema,
    })
    turtle = ":TicketShape a sh:NodeShape ; sh:targetClass :Incident ."
    _confirm_definition(client, headers, {
        "kind": "create_constraint", "localName": "TicketShape", "targetId": incident,
        "targetKind": "object_type", "constraintKind": "shacl_shape", "payload": {"turtle": turtle},
    })
    exported = client.get("/api/v1/packages/itsm/export", headers=headers).json()
    function = next(item for item in exported["functions"] if item["localName"] == "readTicket")
    action = next(item for item in exported["actions"] if item["localName"] == "reviewTicket")
    assert function["paramSchema"] == action["paramSchema"] == param_schema
    assert function["timeoutMs"] == 900 and function["sideEffect"] is False
    assert action["bindTypeRefs"] == ["itsm:Incident"]
    assert action["ruleRefs"] == ["itsm:ticketCheck"] and action["risk"] == "L1"
    assert any(item["localName"] == "ticketCheck" and item["inputMap"] == {"ticketNo": "ticketNo"} for item in exported["businessRules"])
    assert any(item["localName"] == "TicketShape" and item["payload"]["turtle"] == turtle for item in exported["constraints"])
    assert not {"bindings", "dataBindings", "queryRoutes", "resolvers", "layout", "maintainerKey"} & exported.keys()


def test_catalog_table_and_text_candidates_stay_separate(client: TestClient) -> None:
    headers = _login(client)
    mixed = client.post(
        "/api/v1/ai/modeling/candidates",
        headers={**headers, "If-Match": "1"},
        json={
            "packageKey": "itsm",
            "draftId": client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()["draftId"],
            "source": {"kind": "text", "text": "请假单"},
            "sources": [{"kind": "text", "text": "请假单"}],
        },
    )
    assert mixed.status_code == 400
    collected = client.post("/api/v1/metadata/collect", headers=headers, json={"packageKey": "itsm", "profile": "baseline"})
    assert collected.status_code == 200, collected.json()
    tables = client.get("/api/v1/metadata/tables", headers=headers, params={"packageKey": "itsm"}).json()
    order = next(item for item in tables["items"] if item["name"] == "ws_order_instance")
    catalog = next(item for item in tables["items"] if item["name"] == "sc_catalog")
    working = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    generated = client.post(
        "/api/v1/ai/modeling/candidates",
        headers={**headers, "If-Match": str(working["etag"])},
        json={
            "packageKey": "itsm",
            "draftId": working["draftId"],
            "taskKind": "update",
            "sources": [{
                "kind": "catalog_table",
                "tableId": order["tableId"],
                "snapshotId": tables["snapshotId"],
            }],
        },
    )
    assert generated.status_code == 200, generated.json()
    names = {item["payload"].get("localName") for item in generated.json()["candidates"]}
    assert {"Incident", "assigneeEmployeeCode", "reporterEmployeeCode"} <= names
    assert not {"assigneeCode", "reporterCode"} & names
    created = client.post(
        "/api/v1/ai/modeling/candidates",
        headers={**headers, "If-Match": str(working["etag"])},
        json={
            "packageKey": "itsm",
            "draftId": working["draftId"],
            "sources": [{
                "kind": "catalog_table",
                "tableId": catalog["tableId"],
                "snapshotId": tables["snapshotId"],
            }],
        },
    )
    assert created.status_code == 200, created.json()
    assert any(item["payload"].get("localName") == "ServiceCatalog" for item in created.json()["candidates"])
    accepted = client.post(
        "/api/v1/ai/modeling/candidates/accept",
        headers={**headers, "If-Match": str(working["etag"])},
        json={
            "batchId": created.json()["batchId"],
            "candidateIds": [item["candidateId"] for item in created.json()["candidates"]],
        },
    )
    assert accepted.status_code == 200, accepted.json()
    still = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    assert still["etag"] == working["etag"]
    confirmed = client.post(
        f"/api/v1/changes/{accepted.json()['changeSetId']}/confirm",
        headers={**headers, "If-Match": str(working["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    after = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    object_type = next(item for item in after["objectTypes"] if item["localName"] == "ServiceCatalog")
    bound = client.get(f"/api/v1/object-types/{object_type['elementId']}/bindings", headers=headers)
    assert bound.status_code == 200, bound.json()
    assert {item["columnName"] for item in bound.json()["items"]} == {"sys_id", "name"}
    detail = client.get(f"/api/v1/ai/modeling/candidates/{created.json()['batchId']}", headers=headers).json()
    assert detail["status"] == "completed"
    assert {item["status"] for item in detail["candidates"]} == {"accepted"}
    listed = client.get("/api/v1/ai/modeling/candidates", headers=headers, params={"packageKey": "itsm"}).json()
    assert {item["batchId"]: item["pendingCount"] for item in listed["items"]} == {
        created.json()["batchId"]: 0, generated.json()["batchId"]: 0,
    }
    assert client.get("/api/v1/workbench/summary", headers=headers).json()["pendingCandidates"] == 0
    incomplete = client.post("/api/v1/metadata/collect", headers=headers, json={"packageKey": "itsm", "profile": "incomplete"})
    assert incomplete.status_code == 200
    blocked = client.post(
        "/api/v1/ai/modeling/candidates",
        headers={**headers, "If-Match": str(after["etag"])},
        json={
            "packageKey": "itsm",
            "draftId": after["draftId"],
            "sources": [{
                "kind": "catalog_table",
                "tableId": order["tableId"],
                "snapshotId": tables["snapshotId"],
            }],
        },
    )
    assert blocked.status_code == 409
    stale_accept = client.post(
        "/api/v1/ai/modeling/candidates/accept",
        headers={**headers, "If-Match": str(after["etag"])},
        json={
            "batchId": created.json()["batchId"],
            "candidateIds": [item["candidateId"] for item in created.json()["candidates"]],
        },
    )
    assert stale_accept.status_code == 409
    listed = client.get("/api/v1/ai/modeling/candidates", headers=headers, params={"packageKey": "itsm"})
    assert listed.status_code == 200, listed.json()
    assert any(item["batchId"] == created.json()["batchId"] for item in listed.json()["items"])
    detail = client.get(f"/api/v1/ai/modeling/candidates/{created.json()['batchId']}", headers=headers)
    assert detail.status_code == 200, detail.json()
    assert detail.json()["batchId"] == created.json()["batchId"]


def test_mixed_materials_bind_existing_incident_fields_without_changing_route(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.exchange import get_candidate_generator

    class WorkLogGenerator:
        def generate(self, text: str, goal: str | None) -> list[dict]:
            return [{"kind": "object_type", "qualifiedName": "itsm:WorkLog",
                     "payload": {"localName": "WorkLog", "label": "值班记录", "primaryKey": "logNo"},
                     "sourceSpan": {"start": 0, "end": 4, "quote": text[:4]}}]

    monkeypatch.setitem(app.dependency_overrides, get_candidate_generator, WorkLogGenerator)
    headers = _login(client)
    work_url = "/api/v1/packages/itsm/working-copy"
    draft_before = client.get(work_url, headers=headers).json()
    incident_id = next(item["elementId"] for item in draft_before["objectTypes"] if item["localName"] == "Incident")
    field_ids = {
        column: _confirm_definition(client, headers, {
            "kind": "create_property", "ownerTypeId": incident_id, "localName": name, "dataType": "string",
        })["revisions"][0]["elementId"]
        for column, name in (("short_description", "title"), ("assignment_to", "assigneeCode"),
                             ("reporter_by", "reporterEmployeeCode"))
    }
    snapshot = client.post("/api/v1/metadata/collect", headers=headers, json={
        "packageKey": "itsm", "profile": "baseline",
    })
    assert snapshot.status_code == 200, snapshot.json()
    draft = client.get(work_url, headers=headers).json()
    signed = {**headers, "If-Match": str(draft["etag"])}
    elicited = client.post("/api/v1/ai/modeling/candidates", headers=signed, json={
        "packageKey": "itsm", "draftId": draft["draftId"], "taskKind": "update", "sources": [
            {"kind": "catalog_table", "tableId": "itsm.ws_order_instance", "snapshotId": snapshot.json()["snapshotId"]},
            {"kind": "text", "text": "值班记录包含记录编号"},
        ],
    })
    assert elicited.status_code == 200, elicited.json()
    candidates = elicited.json()["candidates"]
    catalog_properties = {
        item["sourceSpan"]["quote"]: item["payload"]["elementId"] for item in candidates
        if item["kind"] == "property" and item["sourceSpan"].get("tableId")
    }
    assert {key: catalog_properties[key] for key in field_ids} == field_ids
    assert "type" not in catalog_properties
    (text_candidate,) = [item for item in candidates if item["payload"].get("localName") == "WorkLog"]
    assert text_candidate["sourceSpan"] == {
        "sourceId": "s1", "sourceKind": "text", "start": 0, "end": 4, "quote": "值班记录",
    }
    assert "bindingPlan" not in text_candidate["payload"]

    preview = client.post("/api/v1/ai/modeling/candidates/accept", headers=signed, json={
        "batchId": elicited.json()["batchId"], "candidateIds": [item["candidateId"] for item in candidates],
    })
    assert preview.status_code == 200, preview.json()
    assert client.get(work_url, headers=headers).json()["etag"] == draft["etag"]
    confirmed = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=signed)
    assert confirmed.status_code == 200, confirmed.json()
    bindings = client.get(f"/api/v1/object-types/{incident_id}/bindings", headers=headers)
    assert bindings.status_code == 200, bindings.json()
    assert {item["columnName"]: item["targetId"] for item in bindings.json()["items"] if item.get("columnName") in field_ids} == field_ids
    inventory = client.get("/api/v1/data-mappings", params={"packageKey": "itsm"}, headers=headers)
    assert inventory.status_code == 200, inventory.json()
    incident = next(row for row in inventory.json()["items"] if row["typeId"] == incident_id)
    assert incident["draftChannel"] == "api" and incident["liveChannel"] == "unpublished"


def _catalog_batch(client: TestClient, headers: dict[str, str]) -> tuple[dict, dict]:
    metadata = "/api/v1/metadata"
    collected = client.post(f"{metadata}/collect", headers=headers, json={"packageKey": "itsm", "profile": "baseline"})
    assert collected.status_code == 200, collected.json()
    tables = client.get(f"{metadata}/tables", headers=headers, params={"packageKey": "itsm"}).json()
    catalog = next(item for item in tables["items"] if item["name"] == "sc_catalog")
    draft = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    response = client.post("/api/v1/ai/modeling/candidates", headers={**headers, "If-Match": str(draft["etag"])}, json={
        "packageKey": "itsm", "draftId": draft["draftId"],
        "sources": [{"kind": "catalog_table", "tableId": catalog["tableId"], "snapshotId": tables["snapshotId"]}],
    })
    assert response.status_code == 200, response.json()
    return response.json(), draft


def test_rejecting_candidate_disables_dependents_without_writing_draft(client: TestClient) -> None:
    headers = _login(client)
    batch, draft = _catalog_batch(client, headers)
    batch_url = f"/api/v1/ai/modeling/candidates/{batch['batchId']}"
    parent = next(item["candidateId"] for item in batch["candidates"] if item["kind"] == "object_type")
    rejection = client.patch(f"{batch_url}/items/{parent}", headers={**headers, "If-Match": str(draft["etag"])}, json={
        "status": "rejected",
    })
    assert rejection.status_code == 200, rejection.json()
    view = client.get(batch_url, headers=headers).json()
    dependents = [item for item in view["candidates"] if parent in item["dependsOnCandidateIds"]]
    assert dependents and all(item["acceptability"] == "blocked_dependency" for item in dependents)
    assert view["pendingCount"] == 0
    assert client.get("/api/v1/workbench/summary", headers=headers).json()["pendingCandidates"] == 0
    assert client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()["etag"] == draft["etag"]


def test_partial_candidate_acceptance_keeps_dependents_reviewable(client: TestClient) -> None:
    headers = _login(client)
    batch, draft = _catalog_batch(client, headers)
    endpoint = "/api/v1/ai/modeling/candidates"
    owner = next(item["candidateId"] for item in batch["candidates"] if item["kind"] == "object_type")
    match = {**headers, "If-Match": str(draft["etag"])}
    preview = client.post(f"{endpoint}/accept", headers=match, json={"batchId": batch["batchId"], "candidateIds": [owner]})
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=match)
    assert confirmed.status_code == 200, confirmed.json()
    view = client.get(f"{endpoint}/{batch['batchId']}", headers=headers).json()
    remaining = [item["candidateId"] for item in view["candidates"] if item["status"] == "pending"]
    assert view["status"] == "pending_review" and view["pendingCount"] == len(remaining) > 0
    match = {**headers, "If-Match": str(confirmed.json()["etag"])}
    preview = client.post(f"{endpoint}/accept", headers=match, json={"batchId": batch["batchId"], "candidateIds": remaining})
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=match)
    assert confirmed.status_code == 200, confirmed.json()
    view = client.get(f"{endpoint}/{batch['batchId']}", headers=headers).json()
    assert view["status"] == "completed" and view["pendingCount"] == 0
    current = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    catalog = next(item for item in current["objectTypes"] if item["localName"] == "ServiceCatalog")
    body = client.get(f"/api/v1/object-types/{catalog['elementId']}/bindings", headers=headers).json()
    (key,) = (prop for prop in body["properties"] if prop["localName"] == "catalogId")
    assert key["label"] == "catalogId"
    assert any(item["targetId"] == key["elementId"] and item["columnName"] == "sys_id" for item in body["items"])


def test_catalog_change_between_candidate_preview_and_confirmation_is_rejected(client: TestClient) -> None:
    headers = _login(client)
    metadata = "/api/v1/metadata"
    ai = "/api/v1/ai/modeling/candidates"
    draft_url = "/api/v1/packages/itsm/working-copy"
    assert client.post(f"{metadata}/collect", headers=headers, json={
        "packageKey": "itsm", "profile": "baseline",
    }).status_code == 200
    tables = client.get(f"{metadata}/tables", headers=headers, params={"packageKey": "itsm"}).json()
    catalog = next(item for item in tables["items"] if item["name"] == "sc_catalog")
    draft = client.get(draft_url, headers=headers).json()
    match = {**headers, "If-Match": str(draft["etag"])}
    generated = client.post(ai, headers=match, json={
        "packageKey": "itsm", "draftId": draft["draftId"], "sources": [{
            "kind": "catalog_table", "tableId": catalog["tableId"], "snapshotId": tables["snapshotId"],
        }],
    })
    assert generated.status_code == 200, generated.json()
    batch = generated.json()
    preview = client.post(f"{ai}/accept", headers=match, json={
        "batchId": batch["batchId"], "candidateIds": [item["candidateId"] for item in batch["candidates"]],
    })
    assert preview.status_code == 200, preview.json()
    assert client.post(f"{metadata}/collect", headers=headers, json={
        "packageKey": "itsm", "profile": "incomplete",
    }).status_code == 200
    result = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=match)
    assert result.status_code == 409, result.json()
    assert result.json()["code"] == "catalog_stale"
    assert client.get(draft_url, headers=headers).json()["etag"] == draft["etag"]
    detail = client.get(f"{ai}/{batch['batchId']}", headers=headers).json()
    assert detail["status"] == "stale"
    assert {item["status"] for item in detail["candidates"]} == {"pending"}


def test_candidate_preview_tracks_the_imported_draft_revision(client: TestClient) -> None:
    headers = _login(client)
    ai = "/api/v1/ai/modeling/candidates"
    itsm = client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()
    match = {**headers, "If-Match": str(itsm["etag"])}
    generation = client.post(ai, headers=match, json={
        "packageKey": "itsm", "draftId": itsm["draftId"],
        "source": {"kind": "text", "text": "离线建模材料"},
    })
    assert generation.status_code == 200, generation.json()
    batch = generation.json()
    selection = {"batchId": batch["batchId"], "candidateIds": [batch["candidates"][0]["candidateId"]]}
    preview = client.post(f"{ai}/accept", headers=match, json=selection)
    assert preview.status_code == 200, preview.json()

    core = client.get("/api/v1/packages/core/working-copy", headers=headers).json()
    core_preview = client.post(f"/api/v1/packages/core/drafts/{core['draftId']}/changes/preview", headers=headers, json={
        "source": "manual", "operations": [{
            "kind": "create_object_type", "localName": "StudyGroup", "label": "学习组", "primaryKey": "groupCode",
        }],
    })
    assert core_preview.status_code == 200, core_preview.json()
    core_applied = client.post(f"/api/v1/changes/{core_preview.json()['changeSetId']}/confirm", headers={
        **headers, "If-Match": str(core["etag"]),
    })
    assert core_applied.status_code == 200, core_applied.json()

    assert client.get("/api/v1/packages/itsm/working-copy", headers=headers).json()["etag"] == itsm["etag"]
    result = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers=match)
    assert result.status_code == 409, result.json()
    assert result.json()["code"] == "draft_conflict"
    assert client.post(f"{ai}/accept", headers=match, json=selection).status_code == 409
    detail = client.get(f"{ai}/{batch['batchId']}", headers=headers).json()
    assert detail["status"] == "stale"
    assert detail["pendingCount"] == 0
