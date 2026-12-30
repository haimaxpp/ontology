from uuid import UUID

from fastapi.testclient import TestClient

from .test_draft_model import DRAFT, EMPLOYEE, INCIDENT, TICKET_NO, _apply, _confirm, _preview, client, model_db

__all__ = ["client", "model_db"]

ASSIGNED_TO = UUID("00000000-0000-4000-8000-000000000028")


def _working(client: TestClient) -> dict:
    payload = client.get("/api/v1/packages/itsm/working-copy")
    assert payload.status_code == 200, payload.json()
    return payload.json()


def test_delete_unreferenced_object_cascades_owned_properties_and_undo_restores(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_object_type", "localName": "ReviewTemp", "label": "评审临时", "primaryKey": "tempNo",
    })
    object_id = next(item["elementId"] for item in created["revisions"] if item["kind"] == "object_type")
    working = _working(client)
    obj = next(item for item in working["objectTypes"] if item["elementId"] == object_id)
    preview = _preview(client, "itsm", DRAFT, {
        "kind": "delete_object_type", "elementId": object_id, "baseRevisionId": obj["revisionId"],
    })
    assert preview.status_code == 200, preview.json()
    still = _working(client)
    assert any(item["elementId"] == object_id for item in still["objectTypes"])
    confirmed = _apply(client, preview.json()["changeSetId"], "confirm", still["etag"])
    assert confirmed.status_code == 200, confirmed.json()
    after = _working(client)
    assert all(item["elementId"] != object_id for item in after["objectTypes"])
    assert all(item.get("ownerTypeId") != object_id for item in after.get("properties") or [])
    undone = _apply(client, confirmed.json()["changeSetId"], "undo", after["etag"])
    assert undone.status_code == 200, undone.json()
    restored = _working(client)
    assert any(item["localName"] == "ReviewTemp" for item in restored["objectTypes"])
    assert any(item["localName"] == "tempNo" for item in restored.get("properties") or [])


def test_delete_object_blocked_when_link_or_function_remains(client: TestClient) -> None:
    working = _working(client)
    incident = next(item for item in working["objectTypes"] if item["elementId"] == str(INCIDENT))
    blocked = _preview(client, "itsm", DRAFT, {
        "kind": "delete_object_type", "elementId": str(INCIDENT), "baseRevisionId": incident["revisionId"],
    })
    assert blocked.status_code == 409, blocked.json()
    assert blocked.json()["code"] == "impact_blocked"
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_object_type", "localName": "ReviewBound", "label": "被引用", "primaryKey": "boundNo",
    })
    object_id = next(item["elementId"] for item in created["revisions"] if item["kind"] == "object_type")
    _confirm(client, "itsm", DRAFT, {
        "kind": "create_function", "localName": "readReviewBound", "label": "读被引用",
        "sideEffect": False, "adapter": "itsm.readReviewBound", "bindTypeIds": [object_id],
        "paramSchema": {"type": "object"}, "resultSchema": {"type": "object"},
    }, etag=2)
    obj = next(item for item in _working(client)["objectTypes"] if item["elementId"] == object_id)
    hanging = _preview(client, "itsm", DRAFT, {
        "kind": "delete_object_type", "elementId": object_id, "baseRevisionId": obj["revisionId"],
    })
    assert hanging.status_code == 409, hanging.json()
    assert hanging.json()["code"] == "impact_blocked"


def test_delete_link_and_non_primary_property_then_reject_primary_and_imported(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property", "ownerTypeId": str(INCIDENT), "localName": "reviewNote",
        "label": "评审备注", "dataType": "string", "required": False,
    })
    property_id = created["revisions"][0]["elementId"]
    working = _working(client)
    prop = next(item for item in working["properties"] if item["elementId"] == property_id)
    deleted = _confirm(client, "itsm", DRAFT, {
        "kind": "delete_property", "elementId": property_id, "baseRevisionId": prop["revisionId"],
    }, etag=2)
    assert deleted["etag"] == 3
    after_prop = _working(client)
    assert all(item["elementId"] != property_id for item in after_prop["properties"])
    pk = next(item for item in after_prop["properties"] if item["elementId"] == str(TICKET_NO))
    pk_blocked = _preview(client, "itsm", DRAFT, {
        "kind": "delete_property", "elementId": str(TICKET_NO), "baseRevisionId": pk["revisionId"],
    })
    assert pk_blocked.status_code == 400, pk_blocked.json()
    link = next(item for item in after_prop["linkTypes"] if item["elementId"] == str(ASSIGNED_TO))
    removed = _confirm(client, "itsm", DRAFT, {
        "kind": "delete_link_type", "elementId": str(ASSIGNED_TO), "baseRevisionId": link["revisionId"],
    }, etag=3)
    assert removed["etag"] == 4
    assert all(item["elementId"] != str(ASSIGNED_TO) for item in _working(client)["linkTypes"])
    core = client.get("/api/v1/packages/core/working-copy")
    assert core.status_code == 200, core.json()
    employee = next(item for item in core.json()["objectTypes"] if item["elementId"] == str(EMPLOYEE))
    imported = _preview(client, "itsm", DRAFT, {
        "kind": "delete_object_type", "elementId": str(EMPLOYEE), "baseRevisionId": employee["revisionId"],
    })
    assert imported.status_code in {403, 404, 409}, imported.json()


def test_delete_function_and_stale_revision_fail_closed(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_function", "localName": "readReviewTemp", "label": "读临时",
        "sideEffect": False, "adapter": "itsm.readReviewTemp", "bindTypeIds": [str(INCIDENT)],
        "paramSchema": {"type": "object"}, "resultSchema": {"type": "object"},
    })
    function_id = created["revisions"][0]["elementId"]
    listed = client.get("/api/v1/packages/itsm/functions")
    current = next(item for item in listed.json()["items"] if item["elementId"] == function_id)
    stale = _preview(client, "itsm", DRAFT, {
        "kind": "delete_function", "elementId": function_id, "baseRevisionId": str(UUID(int=7)),
    })
    assert stale.status_code == 409, stale.json()
    deleted = _confirm(client, "itsm", DRAFT, {
        "kind": "delete_function", "elementId": function_id, "baseRevisionId": current["revisionId"],
    }, etag=2)
    assert deleted["etag"] == 3
    remaining = client.get("/api/v1/packages/itsm/functions")
    assert all(item["elementId"] != function_id for item in remaining.json()["items"])


def test_delete_data_binding_unbinds_property_and_undo_restores(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property", "ownerTypeId": str(INCIDENT), "localName": "reviewBind",
        "label": "评审绑定", "dataType": "string", "required": False,
    })
    property_id = created["revisions"][0]["elementId"]
    _confirm(client, "itsm", DRAFT, {
        "kind": "put_data_binding", "targetKind": "property", "targetId": property_id,
        "ownerTypeId": str(INCIDENT), "system": "itsm-middle", "path": "review_bind",
        "mode": "virtual", "freshness": {"kind": "live"},
    }, etag=2)
    listed = client.get(f"/api/v1/object-types/{INCIDENT}/bindings")
    assert listed.status_code == 200, listed.json()
    binding = next(item for item in listed.json()["items"] if item["targetId"] == property_id)
    assert binding.get("revisionId")
    working = _working(client)
    prop = next(item for item in working["properties"] if item["elementId"] == property_id)
    blocked = _preview(client, "itsm", DRAFT, {
        "kind": "delete_property", "elementId": property_id, "baseRevisionId": prop["revisionId"],
    })
    assert blocked.status_code == 409, blocked.json()
    preview = _preview(client, "itsm", DRAFT, {
        "kind": "delete_data_binding", "elementId": binding["elementId"],
        "baseRevisionId": binding["revisionId"],
    })
    assert preview.status_code == 200, preview.json()
    still = client.get(f"/api/v1/object-types/{INCIDENT}/bindings").json()
    assert any(item["targetId"] == property_id for item in still["items"])
    confirmed = _apply(client, preview.json()["changeSetId"], "confirm", 3)
    assert confirmed.status_code == 200, confirmed.json()
    after = client.get(f"/api/v1/object-types/{INCIDENT}/bindings").json()
    assert all(item["targetId"] != property_id for item in after["items"])
    working = _working(client)
    assert any(item["elementId"] == property_id for item in working["properties"])
    undone = _apply(client, confirmed.json()["changeSetId"], "undo", 4)
    assert undone.status_code == 200, undone.json()
    restored = client.get(f"/api/v1/object-types/{INCIDENT}/bindings").json()
    assert any(item["targetId"] == property_id for item in restored["items"])
