from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from .pg_test_support import Database
from .test_draft_model import DRAFT, INCIDENT, TICKET_NO, _confirm, _preview, client, model_db

__all__ = ["client", "model_db"]


def _working(client: TestClient) -> dict:
    payload = client.get("/api/v1/packages/itsm/working-copy")
    assert payload.status_code == 200, payload.json()
    return payload.json()


def test_update_property_keeps_id_and_rejects_primary_key_type_change(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_property", "ownerTypeId": str(INCIDENT), "localName": "severity",
        "label": "严重级别", "dataType": "string", "required": False,
    })
    property_id = created["revisions"][0]["elementId"]
    working = _working(client)
    prop = next(item for item in working["properties"] if item["elementId"] == property_id)
    updated = _confirm(client, "itsm", DRAFT, {
        "kind": "update_property", "elementId": property_id, "baseRevisionId": prop["revisionId"],
        "label": "紧急程度", "dataType": "enum", "required": True, "enumValues": ["low", "high"],
    }, etag=2)
    assert updated["revisions"][0]["elementId"] == property_id
    working = _working(client)
    changed = next(item for item in working["properties"] if item["elementId"] == property_id)
    assert changed["label"] == "紧急程度"
    assert changed["dataType"] == "enum"
    assert changed["required"] is True
    ticket = next(item for item in working["properties"] if item["elementId"] == str(TICKET_NO))
    blocked = _preview(client, "itsm", DRAFT, {
        "kind": "update_property", "elementId": str(TICKET_NO), "baseRevisionId": ticket["revisionId"],
        "dataType": "integer",
    })
    assert blocked.status_code == 400, blocked.json()
    renamed = _preview(client, "itsm", DRAFT, {
        "kind": "update_property", "elementId": property_id, "baseRevisionId": changed["revisionId"],
        "localName": "priority",
    })
    assert renamed.status_code == 400, renamed.json()


def test_update_object_type_preserves_definition_until_explicit_edit(client: TestClient) -> None:
    working = _working(client)
    incident = next(item for item in working["objectTypes"] if item["elementId"] == str(INCIDENT))
    labeled = _confirm(client, "itsm", DRAFT, {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": incident["revisionId"], "label": "故障单",
    })
    assert labeled["etag"] == 2
    after_label = next(
        item for item in _working(client)["objectTypes"] if item["elementId"] == str(INCIDENT)
    )
    assert after_label["label"] == "故障单"
    assert after_label["definition"] == incident.get("definition")
    defined = _confirm(client, "itsm", DRAFT, {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": after_label["revisionId"], "definition": "已登记故障事件",
    }, etag=2)
    assert defined["etag"] == 3
    after_def = next(
        item for item in _working(client)["objectTypes"] if item["elementId"] == str(INCIDENT)
    )
    assert after_def["label"] == "故障单"
    assert after_def["definition"] == "已登记故障事件"
    assert after_def["localName"] == "Incident"


def test_update_object_type_preserves_and_edits_synonyms(client: TestClient) -> None:
    working = _working(client)
    incident = next(item for item in working["objectTypes"] if item["elementId"] == str(INCIDENT))
    seeded = _confirm(client, "itsm", DRAFT, {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": incident["revisionId"], "synonyms": ["故障", "事件"],
    })
    labeled = _confirm(client, "itsm", DRAFT, {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": next(
            item["revisionId"] for item in _working(client)["objectTypes"] if item["elementId"] == str(INCIDENT)
        ),
        "label": "故障单",
    }, etag=seeded["etag"])
    after_label = next(
        item for item in _working(client)["objectTypes"] if item["elementId"] == str(INCIDENT)
    )
    assert after_label["synonyms"] == ["故障", "事件"]
    edited = _confirm(client, "itsm", DRAFT, {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": after_label["revisionId"], "synonyms": ["报障", "工单"],
    }, etag=labeled["etag"])
    after_edit = next(
        item for item in _working(client)["objectTypes"] if item["elementId"] == str(INCIDENT)
    )
    assert edited["etag"] == 4
    assert after_edit["synonyms"] == ["报障", "工单"]
    assert after_edit["label"] == "故障单"


def test_update_business_rule_changes_evaluator_without_renaming(client: TestClient) -> None:
    created = _confirm(client, "itsm", DRAFT, {
        "kind": "create_business_rule", "localName": "incidentTicketReady",
        "label": "单号就绪", "evaluator": "itsm.ticket_exists", "reasonCode": "missing_ticket",
    })
    rule_id = created["revisions"][0]["elementId"]
    listed = client.get("/api/v1/packages/itsm/business-rules")
    current = next(item for item in listed.json()["items"] if item["elementId"] == rule_id)
    updated = _confirm(client, "itsm", DRAFT, {
        "kind": "update_business_rule", "elementId": rule_id,
        "baseRevisionId": current["revisionId"], "label": "单号必须存在",
        "evaluator": "itsm.ticket_exists", "reasonCode": "ticket_required",
    }, etag=2)
    assert updated["revisions"][0]["elementId"] == rule_id
    found = next(
        item for item in client.get("/api/v1/packages/itsm/business-rules").json()["items"]
        if item["elementId"] == rule_id
    )
    assert found["localName"] == "incidentTicketReady"
    assert found["label"] == "单号必须存在"
    assert found["reasonCode"] == "ticket_required"
    rejected = _preview(client, "itsm", DRAFT, {
        "kind": "update_business_rule", "elementId": rule_id,
        "baseRevisionId": found["revisionId"], "evaluator": "print(1)",
    })
    assert rejected.status_code == 400, rejected.json()


@pytest.mark.parametrize("kind", ["update_property", "update_business_rule"])
def test_unknown_update_target_fails_closed(client: TestClient, kind: str) -> None:
    preview = _preview(client, "itsm", DRAFT, {
        "kind": kind, "elementId": str(UUID(int=99)),
        "baseRevisionId": str(UUID(int=98)), "label": "不存在",
    })
    assert preview.status_code in {400, 404}, preview.json()
