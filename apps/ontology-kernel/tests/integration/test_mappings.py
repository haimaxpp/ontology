"""P1-24 mapping inventory, preview and fail-closed drift observation."""

from collections.abc import Iterator
from threading import Lock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app

from .pg_test_support import Database
from .test_bindings import DRAFT, INCIDENT, TICKET_NO, _column
from .test_draft_model import MIGRATIONS


@pytest.fixture
def mapping_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


@pytest.fixture
def client(mapping_db: Database) -> Iterator[TestClient]:
    from app.api.governance import get_governance_connection, get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return mapping_db.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(
            app.dependency_overrides, get_governance_principal,
            lambda: GovernancePrincipal("engineer-a", frozenset({"ont_engineer"}), frozenset({"core", "itsm"})),
        )
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        with TestClient(app) as http:
            yield http


def test_mapping_draft_inventory_respects_model_visibility(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    monkeypatch.setitem(app.dependency_overrides, get_governance_principal, lambda: GovernancePrincipal(
        "core-engineer", frozenset({"ont_engineer"}), frozenset({"core"}),
    ))
    inventory = client.get("/api/v1/data-mappings")
    assert inventory.status_code == 200, inventory.json()
    assert {item["packageKey"] for item in inventory.json()["draftVersions"]} == {"core"}
    assert {item["packageKey"] for item in inventory.json()["items"]} <= {"core"}
    preview = client.post("/api/v1/data-mappings/request-preview", json={"typeId": str(INCIDENT), "scope": "draft"})
    assert preview.status_code == 404, preview.json()
    live = client.post("/api/v1/data-mappings/request-preview", json={"typeId": str(INCIDENT), "scope": "live"})
    assert live.status_code == 401, live.json()


def test_objects_without_resolvers_cannot_preview_an_api_request(client: TestClient) -> None:
    url = f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview"
    preview = client.post(url, json={"source": "manual", "operations": [{
        "kind": "create_object_type", "localName": "DraftAsset", "primaryKey": "assetNo",
    }]})
    assert preview.status_code == 200, preview.json()
    applied = client.post(f"/api/v1/changes/{preview.json()['changeSetId']}/confirm", headers={"If-Match": "1"})
    assert applied.status_code == 200, applied.json()
    type_id = next(item["elementId"] for item in applied.json()["revisions"] if item["kind"] == "object_type")

    def mapped(route: str) -> list[dict]:
        response = client.get("/api/v1/data-mappings", params={"packageKey": "itsm", "route": route})
        assert response.status_code == 200, response.json()
        return [item for item in response.json()["items"] if item["typeId"] == type_id]

    assert not mapped("api")
    unconfigured, = mapped("none")
    assert unconfigured["draftChannel"] == "api"
    assert unconfigured["routeCategory"] == "none"
    request = client.post("/api/v1/data-mappings/request-preview", json={"scope": "draft", "typeId": type_id})
    assert request.status_code == 200, request.json()
    assert request.json()["reason"]
    assert request.json()["statementTemplate"] is None

    function = client.post(url, json={"source": "manual", "operations": [{
        "kind": "create_function", "localName": "list_draft_assets", "bindTypeIds": [type_id], "sideEffect": False,
    }]})
    assert function.status_code == 200, function.json()
    registered = client.post(f"/api/v1/changes/{function.json()['changeSetId']}/confirm", headers={
        "If-Match": str(applied.json()["etag"]),
    })
    assert registered.status_code == 200, registered.json()
    resolver = client.put(f"/api/v1/object-types/{type_id}/resolver", json={
        "listFunctionId": registered.json()["revisions"][0]["elementId"], "resultMap": {"assetNo": "assetNo"},
    })
    assert resolver.status_code == 200, resolver.json()
    configured = client.post(f"/api/v1/changes/{resolver.json()['changeSetId']}/confirm", headers={
        "If-Match": str(registered.json()["etag"]),
    })
    assert configured.status_code == 200, configured.json()
    assert len(mapped("api")) == 1
    assert not mapped("none")
    list_preview = client.post("/api/v1/data-mappings/request-preview", json={"typeId": type_id, "mode": "list"})
    assert list_preview.status_code == 200, list_preview.json()
    assert list_preview.json()["reason"] is None


def test_object_route_override_can_be_removed_undone_and_set_again(client: TestClient) -> None:
    url = f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview"
    put_op = {"kind": "create_query_route", "scope": "object", "objectTypeId": str(INCIDENT), "channel": "api"}
    remove_op = {"kind": "inherit_query_route", "objectTypeId": str(INCIDENT)}

    def preview(operation: dict) -> dict:
        result = client.post(url, json={"source": "manual", "operations": [operation]})
        assert result.status_code == 200, result.json()
        return result.json()

    def apply(change: str, etag: int, action: str = "confirm") -> dict:
        result = client.post(f"/api/v1/changes/{change}/{action}", headers={"If-Match": str(etag)})
        assert result.status_code == 200, result.json()
        return result.json()

    def incident() -> dict:
        result = client.get("/api/v1/data-mappings", params={"packageKey": "itsm"})
        assert result.status_code == 200, result.json()
        return next(item for item in result.json()["items"] if item["typeId"] == str(INCIDENT))

    original = incident()
    staged = preview(put_op)
    put = apply(staged["changeSetId"], original["etag"])
    assert staged["diff"][0]["elementId"] == put["revisions"][0]["elementId"]
    assert incident()["inheritance"] == "object"
    remove = preview(remove_op)["changeSetId"]
    assert incident()["inheritance"] == "object"
    stale = client.post(f"/api/v1/changes/{remove}/confirm", headers={"If-Match": str(original["etag"])})
    assert stale.status_code == 409, stale.json()
    inherited = apply(remove, put["etag"])
    assert incident()["inheritance"] != "object"
    assert incident()["liveChannel"] == original["liveChannel"]
    reverted = apply(remove, inherited["etag"], "undo")
    assert incident()["inheritance"] == "object"
    inherited_again = apply(preview(remove_op)["changeSetId"], reverted["etag"])
    revive = preview(put_op)["changeSetId"]
    restored = apply(revive, inherited_again["etag"])
    assert restored["revisions"][0]["elementId"] == put["revisions"][0]["elementId"]
    assert incident()["inheritance"] == "object"
    apply(revive, restored["etag"], "undo")
    assert incident()["inheritance"] != "object"


def test_undo_inheritance_cannot_restore_an_override_for_a_removed_object(client: TestClient) -> None:
    path = f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview"

    def edit(operation: dict, etag: int) -> tuple[str, dict]:
        preview = client.post(path, json={"source": "manual", "operations": [operation]})
        assert preview.status_code == 200, preview.json()
        change_id = preview.json()["changeSetId"]
        applied = client.post(f"/api/v1/changes/{change_id}/confirm", headers={"If-Match": str(etag)})
        assert applied.status_code == 200, applied.json()
        return change_id, applied.json()

    _, created = edit({"kind": "create_object_type", "localName": "ReviewAsset", "primaryKey": "assetNo"}, 1)
    obj = next(item for item in created["revisions"] if item["kind"] == "object_type")
    _, put = edit({"kind": "create_query_route", "objectTypeId": obj["elementId"], "channel": "api"}, created["etag"])
    removed, inherited = edit({"kind": "inherit_query_route", "objectTypeId": obj["elementId"]}, put["etag"])
    _, deleted = edit({"kind": "delete_object_type", "elementId": obj["elementId"], "baseRevisionId": obj["revisionId"]}, inherited["etag"])
    undo = client.post(f"/api/v1/changes/{removed}/undo", headers={"If-Match": str(deleted["etag"])})
    assert undo.status_code == 409, undo.json()
    assert undo.json()["code"] == "impact_blocked"
    assert client.get("/api/v1/packages/itsm/working-copy").json()["etag"] == deleted["etag"]


def test_mapping_inventory_preview_and_reject_client_sql(client: TestClient) -> None:
    inventory = client.get("/api/v1/data-mappings", params={"packageKey": "itsm"})
    assert inventory.status_code == 200, inventory.json()
    payload = inventory.json()
    incident = next(item for item in payload["items"] if item["typeId"] == str(INCIDENT))
    assert incident["draftChannel"] == "api"
    imported = [item for item in payload["items"] if item.get("imported")]
    assert imported
    none_rows = client.get("/api/v1/data-mappings", params={"packageKey": "itsm", "route": "none"})
    assert none_rows.status_code == 200, none_rows.json()
    assert incident["instanceSource"] in {"configured", "none"}
    bindings = client.get(f"/api/v1/object-types/{INCIDENT}/bindings")
    assert bindings.status_code == 200, bindings.json()
    assert bindings.json()["objectTypeId"] == str(INCIDENT)
    assert incident["liveChannel"] in {"api", "unpublished"}
    if incident["liveChannel"] == "unpublished":
        assert incident["pendingPublish"] is True
    else:
        assert incident["pendingPublish"] is False
    preview = client.post("/api/v1/data-mappings/request-preview", json={
        "typeId": str(INCIDENT), "scope": "draft", "mode": "exact",
        "draftId": str(DRAFT),
    })
    assert preview.status_code == 200, preview.json()
    assert preview.json()["channel"] == "api"
    assert "sql" not in preview.json() or preview.json().get("statementTemplate") in {None, ""}
    rejected = client.post("/api/v1/data-mappings/request-preview", json={
        "typeId": str(INCIDENT), "scope": "draft", "mode": "exact",
        "sql": "select * from ws_order_instance",
    })
    assert rejected.status_code == 400
    connections = client.get("/api/v1/data-mappings/connections")
    assert connections.status_code == 200, connections.json()
    aliases = {item["alias"] for item in connections.json()["items"]}
    assert aliases
    dumped = str(connections.json())
    assert "password" not in dumped.lower()
    assert "jdbc:" not in dumped.lower()
    collected = client.post("/api/v1/metadata/collect", json={"packageKey": "itsm", "profile": "baseline"})
    assert collected.status_code == 200, collected.json()
    listed = client.get("/api/v1/metadata/tables", params={"packageKey": "itsm"}).json()
    summary = next(item for item in listed["items"] if item["name"] == "ws_order_instance")
    table = client.get(
        f"/api/v1/metadata/tables/{summary['tableId']}",
        params={"snapshotId": listed["snapshotId"]},
    ).json()
    bound = client.put(
        f"/api/v1/properties/{TICKET_NO}/binding",
        json={
            "targetKind": "property",
            "targetId": str(TICKET_NO),
            "ownerTypeId": str(INCIDENT),
            "system": "itsm-middle",
            "path": "number",
            "mode": "virtual",
            "freshness": {"kind": "live"},
            "tableId": table["tableId"],
            "snapshotId": listed["snapshotId"],
            "columnId": _column(table, "number")["columnId"],
        },
    )
    assert bound.status_code == 200, bound.json()
    confirmed = client.post(
        f"/api/v1/changes/{bound.json()['changeSetId']}/confirm",
        headers={"If-Match": "1"},
    )
    assert confirmed.status_code == 200, confirmed.json()
    route = client.post(
        f"/api/v1/packages/itsm/drafts/{DRAFT}/changes/preview",
        json={"source": "manual", "operations": [{
            "kind": "create_query_route", "scope": "object",
            "objectTypeId": str(INCIDENT), "channel": "sql",
        }]},
    )
    assert route.status_code == 200, route.json()
    applied = client.post(
        f"/api/v1/changes/{route.json()['changeSetId']}/confirm",
        headers={"If-Match": str(confirmed.json()["etag"])},
    )
    assert applied.status_code == 200, applied.json()
    after = client.get("/api/v1/data-mappings", params={"packageKey": "itsm"}).json()
    updated = next(item for item in after["items"] if item["typeId"] == str(INCIDENT))
    assert updated["draftChannel"] == "sql"
    assert updated["pendingPublish"] is True
    sql_preview = client.post("/api/v1/data-mappings/request-preview", json={
        "typeId": str(INCIDENT), "scope": "draft", "mode": "exact", "draftId": str(DRAFT),
    })
    assert sql_preview.status_code == 200, sql_preview.json()
    assert sql_preview.json()["channel"] == "sql"
    statement = sql_preview.json().get("statementTemplate") or ""
    assert "%(ticket)s" in statement and "%(type)s" in statement
    for unbound in ("short_description", "assignment_to", "status", "reporter_by", "category", "ws_incident"):
        assert unbound not in statement
    list_preview = client.post("/api/v1/data-mappings/request-preview", json={
        "typeId": str(INCIDENT), "scope": "draft", "mode": "list", "draftId": str(DRAFT),
    })
    assert list_preview.status_code == 200, list_preview.json()
    listed = list_preview.json().get("statementTemplate") or ""
    assert "%(ticket)s" not in listed
    assert "ORDER BY" in listed and "LIMIT %(limit)s" in listed
    assert UUID(str(INCIDENT))
