"""HTTP helper that turns the synthetic seed into a jointly publishable Core + ITSM pair."""

from __future__ import annotations

from fastapi.testclient import TestClient




def working(client: TestClient, package: str) -> dict:
    response = client.get(f"/api/v1/packages/{package}/working-copy")
    assert response.status_code == 200, response.json()
    return response.json()


def confirm_op(client: TestClient, package: str, operation: dict) -> dict:
    draft = working(client, package)
    preview = client.post(
        f"/api/v1/packages/{package}/drafts/{draft['draftId']}/changes/preview",
        json={"source": "manual", "operations": [operation]},
    )
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(draft["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def confirm_preview(client: TestClient, package: str, preview) -> dict:
    assert preview.status_code == 200, preview.json()
    draft = working(client, package)
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(draft["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    return confirmed.json()


def members(client: TestClient) -> list[dict]:
    items = []
    for package in ("core", "itsm"):
        draft = working(client, package)
        items.append({"packageKey": package, "draftId": draft["draftId"], "etag": draft["etag"]})
    return items


def _type_id(client: TestClient, package: str, local_name: str) -> str:
    draft = working(client, package)
    for item in draft.get("objectTypes") or []:
        if item["localName"] == local_name:
            return item["elementId"]
    canvas = client.get(f"/api/v1/packages/{package}/canvas").json()
    for item in canvas.get("nodes") or []:
        if item.get("localName") == local_name or item.get("label") == local_name:
            return item["id"]
    raise AssertionError(f"missing type {local_name}")


def _property_id(client: TestClient, package: str, owner: str, local_name: str) -> str:
    owner_id = _type_id(client, package, owner)
    draft = working(client, package)
    for item in draft.get("properties") or []:
        if item.get("ownerTypeId") == owner_id and item.get("localName") == local_name:
            return item["elementId"]
    neighborhood = client.get(f"/api/v1/object-types/{owner_id}").json()
    for item in neighborhood.get("properties") or []:
        if item.get("localName") == local_name or item.get("name") == local_name:
            return item.get("elementId") or item.get("id")
    raise AssertionError(f"missing property {owner}.{local_name}")


LEGACY_INCIDENT_FIELDS = ("assigneeCode", "reporterCode")
CURRENT_INCIDENT_FIELDS = ("assigneeEmployeeCode", "reporterEmployeeCode")


def make_publishable(
    client: TestClient, *, incident_fields: tuple[str, str] = LEGACY_INCIDENT_FIELDS,
) -> None:
    assignee, reporter = incident_fields
    for package, owner in (("core", "Employee"), ("core", "Organization"), ("itsm", "Incident")):
        names = {item["name"] for item in next(
            obj["properties"] for obj in working(client, package)["objectTypes"] if obj["localName"] == owner
        )}
        if "name" not in names:
            confirm_op(client, package, {
                "kind": "create_property",
                "ownerTypeId": _type_id(client, package, owner),
                "localName": "name",
                "label": "名称",
                "dataType": "string",
                "required": False,
            })
    if "orgCode" not in {
        item["name"] for item in next(
            obj["properties"] for obj in working(client, "core")["objectTypes"] if obj["localName"] == "Employee"
        )
    }:
        confirm_op(client, "core", {
            "kind": "create_property",
            "ownerTypeId": _type_id(client, "core", "Employee"),
            "localName": "orgCode",
            "label": "组织编码",
            "dataType": "string",
            "required": False,
        })
    incident_names = {
        item["name"] for item in next(
            obj["properties"] for obj in working(client, "itsm")["objectTypes"] if obj["localName"] == "Incident"
        )
    }
    for local_name, label in ((assignee, "处理人编码"), (reporter, "报告人编码")):
        if local_name not in incident_names:
            confirm_op(client, "itsm", {
                "kind": "create_property",
                "ownerTypeId": _type_id(client, "itsm", "Incident"),
                "localName": local_name,
                "label": label,
                "dataType": "string",
                "required": False,
            })
    if "partOf" not in {item["localName"] for item in working(client, "core").get("linkTypes") or []}:
        org_id = _type_id(client, "core", "Organization")
        confirm_op(client, "core", {
            "kind": "create_link_type",
            "localName": "partOf",
            "label": "隶属",
            "sourceTypeId": org_id,
            "targetTypeId": org_id,
            "cardinality": "N:1",
        })
    functions = {}
    for package, name, roles, bind in (
        ("core", "get_employee", ["ot_engineer", "itsm_ops", "itsm_user"], _type_id(client, "core", "Employee")),
        ("core", "get_organization", ["ot_engineer", "itsm_ops", "itsm_user"], _type_id(client, "core", "Organization")),
        ("itsm", "get_incident", ["itsm_user", "itsm_ops"], _type_id(client, "itsm", "Incident")),
    ):
        confirmed = confirm_op(client, package, {
            "kind": "create_function",
            "localName": name,
            "label": name,
            "sideEffect": False,
            "roles": roles,
            "adapter": f"{package}.{name}",
            "bindTypeIds": [bind],
            "paramSchema": {"type": "object"},
            "resultSchema": {"type": "object"},
        })
        functions[name] = confirmed["revisions"][0]["elementId"]
    confirm_op(client, "itsm", {
        "kind": "create_action",
        "localName": "create_incident",
        "label": "本人建单",
        "risk": "L1",
        "roles": ["authenticated_employee"],
        "adapter": "itsm.create_incident",
        "bindTypeIds": [_type_id(client, "itsm", "Incident")],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    result_maps = {
        "Employee": {"employeeCode": "employeeCode", "orgCode": "orgCode", "name": "name"},
        "Organization": {"orgCode": "orgCode", "name": "name"},
        "Incident": {
            "ticketNo": "ticketNo", "assigneeCode": assignee, "reporterCode": reporter,
        },
    }
    for object_name, package, function, key in (
        ("Employee", "core", "get_employee", "employeeCode"),
        ("Organization", "core", "get_organization", "orgCode"),
        ("Incident", "itsm", "get_incident", "ticketNo"),
    ):
        object_id = _type_id(client, package, object_name)
        confirm_preview(client, package, client.put(
            f"/api/v1/object-types/{object_id}/resolver",
            json={
                "objectTypeId": object_id,
                "exactFunctionId": functions[function],
                "keyMap": {key: key},
                "resultMap": result_maps[object_name],
            },
        ))
    confirm_preview(client, "core", client.put(
        f"/api/v1/link-types/{_link_id(client, 'core', 'worksIn')}/binding",
        json={
            "linkTypeId": _link_id(client, "core", "worksIn"),
            "direction": "forward",
            "sourceTypeId": _type_id(client, "core", "Employee"),
            "targetTypeId": _type_id(client, "core", "Organization"),
            "sourceKeyId": _property_id(client, "core", "Employee", "orgCode"),
            "targetKeyId": _property_id(client, "core", "Organization", "orgCode"),
            "sourceProperty": "orgCode",
            "targetPrimaryKey": "orgCode",
            "resolver": {"kind": "key"},
        },
    ))
    confirm_preview(client, "itsm", client.put(
        f"/api/v1/link-types/{_link_id(client, 'itsm', 'assignedTo')}/binding",
        json={
            "linkTypeId": _link_id(client, "itsm", "assignedTo"),
            "direction": "forward",
            "sourceTypeId": _type_id(client, "itsm", "Incident"),
            "targetTypeId": _type_id(client, "core", "Employee"),
            "sourceKeyId": _property_id(client, "itsm", "Incident", assignee),
            "targetKeyId": _property_id(client, "core", "Employee", "employeeCode"),
            "sourceProperty": assignee,
            "targetPrimaryKey": "employeeCode",
            "resolver": {"kind": "key"},
        },
    ))


def _link_id(client: TestClient, package: str, local_name: str) -> str:
    draft = working(client, package)
    for item in draft.get("linkTypes") or []:
        if item["localName"] == local_name:
            return item["elementId"]
    canvas = client.get(f"/api/v1/packages/{package}/canvas").json()
    for item in canvas.get("edges") or []:
        if item.get("localName") == local_name:
            return item["id"]
    raise AssertionError(f"missing link {local_name}")
