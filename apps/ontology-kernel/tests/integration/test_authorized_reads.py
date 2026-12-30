"""P1-08 authorized sample reads over the active release set."""

from collections.abc import Iterator
from threading import Lock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.identity import hash_password
from app.main import app
from app.release.store import MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
from .publishable import (
    CURRENT_INCIDENT_FIELDS,
    LEGACY_INCIDENT_FIELDS,
    _property_id,
    _type_id,
    confirm_op,
    confirm_preview,
    make_publishable,
    working,
)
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
        minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, f"run{uuid4().hex[:16]}",
    )


@pytest.fixture
def client(runtime_db: Database, minio_store: MinioStore) -> Iterator[TestClient]:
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


def _user(database: Database, username: str, roles: list[str], employee_code: str | None) -> None:
    with database.connect() as conn:
        conn.execute(
            """
            INSERT INTO local_user (id, username, password_hash, display_name, roles, employee_code)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (uuid4(), username, hash_password("runtime-pass"), username, roles, employee_code),
        )


def _login(client: TestClient, username: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": "runtime-pass"})
    assert response.status_code == 200, response.json()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _register_reverse_reads(client: TestClient, incident_id: str, reporter: str) -> str:
    employee_id = _type_id(client, "core", "Employee")
    listing = confirm_op(client, "core", {
        "kind": "create_function", "localName": "list_employees_by_org", "label": "按组织查员工",
        "sideEffect": False, "roles": ["itsm_ops"], "adapter": "core.list_employees_by_org",
        "bindTypeIds": [employee_id], "paramSchema": {"type": "object"}, "resultSchema": {"type": "object"},
    })
    functions = client.get("/api/v1/packages/core/functions").json()["items"]
    exact = next(row["elementId"] for row in functions if row["localName"] == "get_employee")
    confirm_preview(client, "core", client.put(
        f"/api/v1/object-types/{employee_id}/resolver",
        json={
            "objectTypeId": employee_id, "exactFunctionId": exact,
            "listFunctionId": listing["revisions"][0]["elementId"], "keyMap": {"employeeCode": "employeeCode"},
            "filterMap": {"orgCode": "orgCode"}, "resultMap": {"employeeCode": "employeeCode", "orgCode": "orgCode"},
        },
    ))
    link = confirm_op(client, "itsm", {
        "kind": "create_link_type", "localName": "reportedBy", "label": "报告人",
        "sourceTypeId": incident_id, "targetTypeId": employee_id, "cardinality": "N:1",
    })["revisions"][0]["elementId"]
    confirm_preview(client, "itsm", client.put(
        f"/api/v1/link-types/{link}/binding",
        json={
            "linkTypeId": link, "direction": "forward", "sourceTypeId": incident_id, "targetTypeId": employee_id,
            "sourceKeyId": _property_id(client, "itsm", "Incident", reporter),
            "targetKeyId": _property_id(client, "core", "Employee", "employeeCode"),
            "sourceProperty": reporter, "targetPrimaryKey": "employeeCode", "resolver": {"kind": "key"},
        },
    ))
    return link


def _prepare_runtime(
    client: TestClient, *, reverse: bool = False, incident_fields: tuple[str, str] = LEGACY_INCIDENT_FIELDS,
) -> None:
    make_publishable(client, incident_fields=incident_fields)
    assignee, reporter = incident_fields
    incident_id = _type_id(client, "itsm", "Incident")
    list_function = confirm_op(client, "itsm", {
        "kind": "create_function",
        "localName": "query_incidents",
        "label": "query_incidents",
        "sideEffect": False,
        "roles": ["itsm_user", "itsm_ops"],
        "adapter": "itsm.query_incidents",
        "bindTypeIds": [incident_id],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    functions = client.get("/api/v1/packages/itsm/functions").json()["items"]
    exact_id = next(item["elementId"] for item in functions if item["localName"] == "get_incident")
    confirm_preview(client, "itsm", client.put(
        f"/api/v1/object-types/{incident_id}/resolver",
        json={
            "objectTypeId": incident_id, "exactFunctionId": exact_id,
            "listFunctionId": list_function["revisions"][0]["elementId"],
            "keyMap": {"ticketNo": "ticketNo"},
            "resultMap": {
                "ticketNo": "ticketNo", "assigneeCode": assignee, "reporterCode": reporter,
            },
            "filterMap": {assignee: "assigneeCode", **({reporter: "reporterCode"} if reverse else {})},
        },
    ))
    reported = _register_reverse_reads(client, incident_id, reporter) if reverse else None
    created_ci = confirm_op(client, "itsm", {
        "kind": "create_object_type",
        "localName": "ConfigurationItem",
        "label": "配置项",
        "primaryKey": "ciId",
    })
    ci_id = next(item["elementId"] for item in created_ci["revisions"] if item.get("kind") == "object_type")
    ci_function = confirm_op(client, "itsm", {
        "kind": "create_function",
        "localName": "get_configuration_item",
        "label": "get_configuration_item",
        "sideEffect": False,
        "roles": ["itsm_ops"],
        "adapter": "itsm.get_configuration_item",
        "bindTypeIds": [ci_id],
        "paramSchema": {"type": "object"},
        "resultSchema": {"type": "object"},
    })
    confirm_preview(client, "itsm", client.put(
        f"/api/v1/object-types/{ci_id}/resolver",
        json={
            "objectTypeId": ci_id, "exactFunctionId": ci_function["revisions"][0]["elementId"],
            "keyMap": {"ciId": "ciId"}, "resultMap": {"ciId": "ciId"},
        },
    ))
    ci_property = confirm_op(client, "itsm", {
        "kind": "create_property", "ownerTypeId": incident_id, "localName": "ciId",
        "label": "配置项编码", "dataType": "string", "required": False,
    })
    affects_link = confirm_op(client, "itsm", {
        "kind": "create_link_type",
        "localName": "affectsCi",
        "label": "影响配置项",
        "sourceTypeId": incident_id,
        "targetTypeId": ci_id,
        "cardinality": "N:1",
    })
    affects = affects_link["revisions"][0]["elementId"]
    confirm_preview(client, "itsm", client.put(
        f"/api/v1/link-types/{affects}/binding",
        json={
            "linkTypeId": affects, "direction": "forward", "sourceTypeId": incident_id, "targetTypeId": ci_id,
            "sourceKeyId": ci_property["revisions"][0]["elementId"],
            "targetKeyId": _property_id(client, "itsm", "ConfigurationItem", "ciId"),
            "sourceProperty": "ciId", "targetPrimaryKey": "ciId", "resolver": {"kind": "key"},
        },
    ))
    core = working(client, "core")
    itsm = working(client, "itsm")
    functions = client.get("/api/v1/packages/itsm/functions").json()["items"]
    core_functions = client.get("/api/v1/packages/core/functions").json()["items"]
    function_ids = [item["elementId"] for item in functions + core_functions]
    assigned = next(item["elementId"] for item in itsm["linkTypes"] if item["localName"] == "assignedTo")
    works_in = next(item["elementId"] for item in core["linkTypes"] if item["localName"] == "worksIn")
    affects = next(item["elementId"] for item in working(client, "itsm")["linkTypes"] if item["localName"] == "affectsCi")
    employee = next(item["elementId"] for item in core["objectTypes"] if item["localName"] == "Employee")
    organization = next(item["elementId"] for item in core["objectTypes"] if item["localName"] == "Organization")
    confirm_op(client, "itsm", {
        "kind": "create_scenario",
        "scenarioKey": "itsm-ops-inquire",
        "title": "运维查单",
        "summary": "只读查单并沿处理人查看组织",
        "roles": ["itsm_user", "itsm_ops"],
        "includeTypeIds": [incident_id, employee, organization, ci_id],
        "includePropertyIds": [
            item["elementId"]
            for draft in (working(client, "core"), working(client, "itsm"))
            for item in draft.get("properties") or []
            if item.get("ownerTypeId") in {incident_id, employee, organization, ci_id}
        ],
        "includeLinkIds": [assigned, works_in, affects, *([reported] if reported else [])],
        "includeFunctionIds": function_ids,
        "includeActionIds": [],
        "includeRuleIds": [],
        "includeKnowledgeRefIds": [],
        "relationPaths": [
            [
                {"linkTypeId": assigned, "direction": "forward"},
                {"linkTypeId": works_in, "direction": "forward"},
            ],
            [{"linkTypeId": affects, "direction": "forward"}],
            [{"linkTypeId": works_in, "direction": "forward"}],
            [{"linkTypeId": assigned, "direction": "reverse"}],
            *([[
                {"linkTypeId": works_in, "direction": "reverse"},
                {"linkTypeId": reported, "direction": "reverse"},
            ]] if reported else []),
        ],
        "evidenceRequirements": {"requireTraceId": True, "fields": ["source", "collectedAt"]},
    })


def _activate(client: TestClient) -> str:
    validated = _validate(client)
    assert validated.status_code == 200, validated.json()
    assert validated.json()["blockPublish"] is False, validated.json()
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 200, published.json()
    release_set_id = published.json()["releaseSetId"]
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": release_set_id, "expectedReleaseSetId": None,
    })
    assert activated.status_code == 200, activated.json()
    return release_set_id


def test_reads_require_active_set_and_reject_forged_roles(client: TestClient, runtime_db: Database) -> None:
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    headers = _login(client, "ops")
    missing = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert missing.status_code == 409
    assert missing.json()["code"] == "release_changed"
    _prepare_runtime(client)
    validated = _validate(client)
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 200, published.json()
    unpublished = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert unpublished.status_code == 409
    _activate_existing = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": published.json()["releaseSetId"], "expectedReleaseSetId": None,
    })
    assert _activate_existing.status_code == 200, _activate_existing.json()
    forged = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "params": {"ticketNo": "GZ00000086"}, "role": "itsm_ops",
        },
    )
    assert forged.status_code == 400
    found = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert found.status_code == 200, found.json()
    assert found.json()["data"]["found"] is True
    assert found.json()["meta"]["releaseSetId"] == published.json()["releaseSetId"]
    assert found.json()["meta"]["environment"] == "sample"
    assert found.json()["data"]["channel"] == "api"
    assert found.json()["meta"]["traceId"]
    forged_sql = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "params": {"ticketNo": "GZ00000086", "sql": "SELECT 1"},
        },
    )
    assert forged_sql.status_code == 400
    missed = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000000"}},
    )
    assert missed.status_code == 200
    assert missed.json()["data"]["found"] is False
    assert "candidates" not in missed.json()["data"]
    exact = client.post(
        "/api/v1/runtime/functions/semantic_search/invoke",
        headers=headers,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"text": "GZ00000086"}},
    )
    assert exact.status_code == 200
    assert exact.json()["data"]["route"] == "exact"


def test_scope_path_evidence_and_denied_subjects(client: TestClient, runtime_db: Database) -> None:
    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    _user(runtime_db, "employee", [], "10009")
    ops = _login(client, "ops")
    reporter = _login(client, "reporter")
    employee = _login(client, "employee")
    walked = client.post(
        "/api/v1/runtime/functions/traverse_graph/invoke",
        headers=ops,
        json={
            "packageKey": "itsm",
            "scenarioKey": "itsm-ops-inquire",
            "params": {
                "startType": "Incident",
                "startId": "GZ00000086",
                "relations": ["assignedTo", "worksIn"],
            },
        },
    )
    assert walked.status_code == 200, walked.json()
    assert walked.json()["data"]["status"] == "resolved"
    assert [hop["link"] for hop in walked.json()["data"]["hops"]] == ["assignedTo", "worksIn"]
    ci = client.post(
        "/api/v1/runtime/functions/traverse_graph/invoke",
        headers=ops,
        json={
            "packageKey": "itsm",
            "scenarioKey": "itsm-ops-inquire",
            "params": {"startType": "Incident", "startId": "GZ00000086", "relations": ["affectsCi"]},
        },
    )
    assert ci.status_code == 200, ci.json()
    assert ci.json()["data"]["hops"][0]["targetKey"] == "CI-01"
    missing_key = client.post(
        "/api/v1/runtime/functions/traverse_graph/invoke",
        headers=ops,
        json={
            "packageKey": "itsm",
            "scenarioKey": "itsm-ops-inquire",
            "params": {"startType": "Incident", "startId": "GZ00000087", "relations": ["assignedTo", "worksIn"]},
        },
    )
    assert missing_key.json()["data"]["code"] == "missing_key"
    evidence = client.post(
        "/api/v1/runtime/functions/get_evidence/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert evidence.status_code == 200, evidence.json()
    assert evidence.json()["data"]["evidenceId"]
    mine = client.post(
        "/api/v1/runtime/functions/query_incidents/invoke",
        headers=reporter,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"scope": "mine"}},
    )
    assert mine.status_code == 200, mine.json()
    assert {item["ticketNo"] for item in mine.json()["data"]["items"]} == {"GZ00000086", "GZ00000087"}
    group = client.post(
        "/api/v1/runtime/functions/query_incidents/invoke",
        headers=reporter,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"scope": "group"}},
    )
    assert group.status_code == 403
    denied = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=employee,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert denied.status_code == 403
    stale = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={
            "packageKey": "itsm",
            "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": str(UUID(int=1)),
            "params": {"ticketNo": "GZ00000086"},
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "release_changed"
    assert release_set_id


def _collect_catalog(client: TestClient, profile: str) -> str:
    response = client.post("/api/v1/metadata/collect", json={"packageKey": "itsm", "profile": profile})
    assert response.status_code == 200, response.json()
    return response.json()["snapshotId"]


def _bind_incident_column(client: TestClient, snapshot_id: str, property_id: str, column_name: str) -> None:
    from .test_draft_model import INCIDENT

    table_id = "itsm.ws_order_instance"
    table = client.get(f"/api/v1/metadata/tables/{table_id}", params={"snapshotId": snapshot_id})
    assert table.status_code == 200, table.json()
    column = next(item for item in table.json()["columns"] if item["name"] == column_name)
    preview = client.put(
        f"/api/v1/properties/{property_id}/binding",
        json={
            "targetKind": "property", "targetId": property_id, "ownerTypeId": str(INCIDENT),
            "system": "itsm-middle", "path": column_name, "mode": "virtual",
            "freshness": {"kind": "live"}, "tableId": table_id,
            "snapshotId": snapshot_id, "columnId": column["columnId"],
        },
    )
    assert preview.status_code == 200, preview.json()
    draft = working(client, "itsm")
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(draft["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()


def _switch_incident_sql(client: TestClient) -> str:
    from .test_draft_model import INCIDENT, TICKET_NO

    snapshot_id = _collect_catalog(client, "baseline")
    _bind_incident_column(client, snapshot_id, str(TICKET_NO), "number")
    confirm_op(client, "itsm", {
        "kind": "put_query_route", "scope": "object", "objectTypeId": str(INCIDENT), "channel": "sql",
    })
    return snapshot_id


def test_sql_route_publish_activate_and_no_fallback(client: TestClient, runtime_db: Database) -> None:
    from app.adapters.middle_platform.read_only import SAMPLE_SQL

    _prepare_runtime(client)
    first = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    _user(runtime_db, "nobody", ["itsm_user"], None)
    ops = _login(client, "ops")
    reporter = _login(client, "reporter")
    nobody = _login(client, "nobody")
    api_read = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert api_read.json()["data"]["channel"] == "api"
    from .publishable import _property_id, confirm_op, working
    from .test_draft_model import INCIDENT

    confirm_op(client, "itsm", {
        "kind": "put_query_route", "scope": "object", "objectTypeId": str(INCIDENT), "channel": "sql",
    })
    blocked = _validate(client)
    assert blocked.status_code == 200, blocked.json()
    assert blocked.json()["blockPublish"] is True
    confirm_op(client, "itsm", {
        "kind": "put_query_route", "scope": "object", "objectTypeId": str(INCIDENT), "channel": "api",
    })
    snapshot_id = _switch_incident_sql(client)
    reporter_property = _property_id(client, "itsm", "Incident", "reporterCode")
    _bind_incident_column(client, snapshot_id, reporter_property, "reporter_by")
    still_api = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert still_api.json()["data"]["channel"] == "api"
    validated = _validate(client, "0.1.1")
    assert validated.status_code == 200, validated.json()
    assert validated.json()["blockPublish"] is False, validated.json()
    published = _publish(client, validated.json()["validationId"], "0.1.1")
    assert published.status_code == 200, published.json()
    unpublished = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert unpublished.json()["data"]["channel"] == "api"
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": published.json()["releaseSetId"], "expectedReleaseSetId": first,
    })
    assert activated.status_code == 200, activated.json()
    sql_read = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert sql_read.status_code == 200, sql_read.json()
    assert sql_read.json()["data"]["found"] is True
    assert sql_read.json()["data"]["channel"] == "sql"
    assert sql_read.json()["data"]["asOf"]
    assert sql_read.json()["meta"]["releaseSetId"] == published.json()["releaseSetId"]
    missed = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=ops,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000000"}},
    )
    assert missed.status_code == 200
    assert missed.json()["data"]["found"] is False
    assert missed.json()["data"]["channel"] == "sql"
    own = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=reporter,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert own.status_code == 200, own.json()
    denied_identity = client.post(
        "/api/v1/runtime/functions/get_incident/invoke",
        headers=nobody,
        json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
    )
    assert denied_identity.status_code == 403
    SAMPLE_SQL.ready = False
    try:
        failed = client.post(
            "/api/v1/runtime/functions/get_incident/invoke",
            headers=ops,
            json={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "params": {"ticketNo": "GZ00000086"}},
        )
        assert failed.status_code == 503
        assert failed.json()["code"] == "adapter_not_ready"
        assert failed.json().get("data", {}).get("found") is not True
    finally:
        SAMPLE_SQL.ready = True


@pytest.mark.parametrize("channel", ["api", "sql"])
@pytest.mark.parametrize("incident_fields", [LEGACY_INCIDENT_FIELDS, CURRENT_INCIDENT_FIELDS], ids=["legacy", "current"])
def test_reverse_graph_uses_released_scoped_resolvers(
    client: TestClient, runtime_db: Database, channel: str, incident_fields: tuple[str, str],
) -> None:
    _prepare_runtime(client, reverse=True, incident_fields=incident_fields)
    assignee, reporter = incident_fields
    if channel == "sql":
        snapshot = _switch_incident_sql(client)
        _bind_incident_column(client, snapshot, _property_id(client, "itsm", "Incident", reporter), "reporter_by")
        _bind_incident_column(client, snapshot, _property_id(client, "itsm", "Incident", assignee), "assignment_to")
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    ids = {name: _type_id(client, "itsm" if name == "Incident" else "core", name)
           for name in ("Incident", "Employee", "Organization")}
    graph = client.post(
        "/api/v1/runtime/instance-graph", headers=_login(client, "ops"),
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "releaseSetId": release_set_id,
            "start": {"typeId": ids["Organization"], "id": "ORG-01"}, "hops": 2,
        },
    )

    assert graph.status_code == 200, graph.json()
    result = graph.json()
    assert [(row["typeId"], row["id"]) for row in result["nodes"]] == [
        (ids["Organization"], "ORG-01"), (ids["Employee"], "10001"),
        (ids["Incident"], "GZ00000086"), (ids["Incident"], "GZ00000087"),
    ]
    assert [(edge["from"], edge["to"]) for edge in result["edges"]] == [
        ("ORG-01", "10001"), ("10001", "GZ00000086"), ("10001", "GZ00000087"),
    ]
    assert [row["channel"] for row in result["nodes"]] == ["api", "api", channel, channel]
    assert all(bool(row["asOf"]) == (channel == "sql") for row in result["nodes"][2:])
    assert result["stops"] == []

    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    headers = _login(client, "reporter")
    scope = {"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "releaseSetId": release_set_id}
    exact = client.post("/api/v1/runtime/functions/get_incident/invoke", headers=headers, json={
        **scope, "params": {"ticketNo": "GZ00000086"},
    })
    assert exact.status_code == 200, exact.json()
    record = exact.json()["data"]["record"]
    assert record == {"ticketNo": "GZ00000086", assignee: "10002", reporter: "10001"}
    evidence = client.post("/api/v1/runtime/functions/get_evidence/invoke", headers=headers, json={
        **scope, "params": {"evidenceId": exact.json()["data"]["evidenceId"]},
    })
    assert evidence.status_code == 200, evidence.json()
    assert evidence.json()["data"]["record"] == record
    denied = client.post("/api/v1/runtime/functions/get_incident/invoke", headers=headers, json={
        **scope, "params": {"ticketNo": "GZ00000021"},
    })
    assert denied.status_code == 403, denied.json()
    assert "data" not in denied.json()


def test_catalog_drift_after_validation_prevents_publication(client: TestClient) -> None:
    _prepare_runtime(client)
    snapshot_id = _switch_incident_sql(client)
    assignee = _property_id(client, "itsm", "Incident", "assigneeCode")
    _bind_incident_column(client, snapshot_id, assignee, "assignment_to")
    validated = _validate(client)
    assert validated.status_code == 200, validated.json()
    assert validated.json()["blockPublish"] is False

    _collect_catalog(client, "drift")
    blocked = _publish(client, validated.json()["validationId"], "0.1.0")
    assert blocked.status_code == 409, blocked.json()
    assert blocked.json()["code"] == "publish_blocked"


@pytest.mark.parametrize("profile", ["drift", "incomplete"])
def test_active_sql_catalog_checks_latest_observation_before_reading(
    client: TestClient, runtime_db: Database, profile: str,
) -> None:
    from .publishable import _property_id

    _prepare_runtime(client)
    snapshot_id = _switch_incident_sql(client)
    assignee_id = _property_id(client, "itsm", "Incident", "assigneeCode")
    _bind_incident_column(client, snapshot_id, assignee_id, "assignment_to")
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    headers = _login(client, "ops")
    body = {
        "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
        "releaseSetId": release_set_id, "params": {"ticketNo": "GZ00000086"},
    }
    endpoint = "/api/v1/runtime/functions/get_incident/invoke"

    assert _collect_catalog(client, "baseline") != snapshot_id
    healthy = client.post(endpoint, headers=headers, json=body)
    assert healthy.status_code == 200, healthy.json()
    assert healthy.json()["data"]["channel"] == "sql"

    _collect_catalog(client, profile)
    _collect_catalog(client, profile)
    rejected = client.post(endpoint, headers=headers, json=body)
    assert rejected.status_code == 409, rejected.json()
    assert rejected.json()["code"] == "catalog_stale"
    assert "data" not in rejected.json()
    listed = client.post(
        "/api/v1/runtime/functions/query_incidents/invoke",
        headers=headers, json={**body, "params": {"scope": "ops"}},
    )
    assert listed.status_code == 409, listed.json()
    assert listed.json()["code"] == "catalog_stale"
    employee = client.post(
        "/api/v1/runtime/functions/get_employee/invoke",
        headers=headers, json={**body, "packageKey": "core", "params": {"id": "10002"}},
    )
    assert employee.status_code == 200, employee.json()
    assert employee.json()["data"]["channel"] == "api"


def test_employee_graph_keeps_organization_when_ticket_route_stops(
    client: TestClient, runtime_db: Database,
) -> None:
    _prepare_runtime(client)
    snapshot_id = _switch_incident_sql(client)
    assignee = _property_id(client, "itsm", "Incident", "assigneeCode")
    _bind_incident_column(client, snapshot_id, assignee, "assignment_to")
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    headers = _login(client, "ops")
    employee_id = _type_id(client, "core", "Employee")
    incident_id = _type_id(client, "itsm", "Incident")
    body = {
        "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "releaseSetId": release_set_id,
        "start": {"typeId": employee_id, "id": "10002"}, "hops": 1,
    }
    endpoint = "/api/v1/runtime/instance-graph"
    healthy = client.post(endpoint, headers=headers, json=body)
    assert healthy.status_code == 200, healthy.json()
    destinations = {(node["id"], node["channel"]) for node in healthy.json()["nodes"]}
    assert {("ORG-02", "api"), ("GZ00000086", "sql")} <= destinations

    _collect_catalog(client, "drift")
    newest = _collect_catalog(client, "drift")
    _bind_incident_column(client, newest, assignee, "assignment_user_id")
    drifts = client.get("/api/v1/data-mappings/drifts", params={"packageKey": "itsm"})
    assert drifts.status_code == 200, drifts.json()
    old_column = next(
        (finding for finding in drifts.json()["items"]
         if finding["kind"] == "column_missing" and finding.get("propertyId") == assignee),
        None,
    )
    assert old_column is not None, drifts.json()
    assert old_column["blockSqlRead"] is True
    assert old_column["blockPublish"] is False
    inventory = client.get("/api/v1/data-mappings", params={"packageKey": "itsm"}).json()
    ticket = next(row for row in inventory["items"] if row["typeId"] == incident_id)
    assert ticket["draftChannel"] == ticket["liveChannel"] == "sql"
    assert ticket["pendingPublish"] is True

    partial = client.post(endpoint, headers=headers, json=body)
    assert partial.status_code == 200, partial.json()
    result = partial.json()
    assert {node["id"] for node in result["nodes"]} == {"10002", "ORG-02"}
    assert all(node["typeId"] != incident_id for node in result["nodes"])
    assert {(edge["from"], edge["to"]) for edge in result["edges"]} == {("10002", "ORG-02")}
    assert len(result["stops"]) == 1
    assert result["stops"][0]["code"] == "catalog_stale"
    assert set(result["stops"][0]) == {"fromId", "linkTypeId", "code", "message"}
    assert "GZ00000086" not in partial.text
    audit = client.get("/api/v1/audit/evidence", headers=headers, params={"traceId": result["traceId"]})
    assert audit.status_code == 200, audit.json()
    (entry,) = audit.json()["items"]
    assert (entry["traceId"], entry["outcome"], entry["stopCodes"]) == (
        result["traceId"], "partial", ["catalog_stale"],
    )
    assert "GZ00000086" not in audit.text


def test_instance_list_can_page_past_first_hundred_rows(
    client: TestClient, runtime_db: Database, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.adapters.sample.catalog import SAMPLE_CATALOG

    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _user(runtime_db, "other-ops", ["itsm_ops"], "10003")
    headers = _login(client, "ops")
    other_headers = _login(client, "other-ops")
    ids = [f"GZ{number:08d}" for number in range(100, 203)]
    monkeypatch.setitem(SAMPLE_CATALOG.records, "Incident", {key: {"ticketNo": key} for key in ids})
    body = {
        "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire", "releaseSetId": release_set_id,
        "typeId": _type_id(client, "itsm", "Incident"), "limit": 100,
    }
    endpoint = "/api/v1/runtime/instance-lists"
    first = client.post(endpoint, headers=headers, json=body)
    assert first.status_code == 200, first.json()
    assert [row["id"] for row in first.json()["items"]] == ids[:100]
    cursor = first.json()["nextCursor"]
    assert cursor
    second = client.post(endpoint, headers=headers, json={**body, "cursor": cursor})
    assert second.status_code == 200, second.json()
    assert [row["id"] for row in second.json()["items"]] == ids[100:]
    assert second.json()["nextCursor"] is None
    rejected = client.post(endpoint, headers=other_headers, json={**body, "cursor": cursor})
    assert rejected.status_code == 400


def test_query_browse_lists_graph_and_limits(client: TestClient, runtime_db: Database) -> None:
    _prepare_runtime(client)
    release_set_id = _activate(client)
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    ops = _login(client, "ops")
    catalog = client.get(
        "/api/v1/runtime/object-types",
        headers=ops,
        params={"packageKey": "itsm", "scenarioKey": "itsm-ops-inquire"},
    )
    assert catalog.status_code == 200, catalog.json()
    names = {item["localName"] for item in catalog.json()["items"]}
    assert "Incident" in names
    incident = next(item for item in catalog.json()["items"] if item["localName"] == "Incident")
    assert incident["channel"] in {"api", "sql"}
    listed = client.post(
        "/api/v1/runtime/instance-lists",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id, "typeId": incident["typeId"], "limit": 2,
        },
    )
    assert listed.status_code == 200, listed.json()
    assert listed.json()["items"]
    assert listed.json()["items"][0]["id"] <= listed.json()["items"][-1]["id"]
    listed_fields = listed.json()["items"][0].get("fields") or {}
    assert listed_fields.get("ticketNo") == listed.json()["items"][0]["id"]
    too_many = client.post(
        "/api/v1/runtime/instance-lists",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id, "typeId": incident["typeId"], "limit": 101,
        },
    )
    assert too_many.status_code == 400
    empty_limit = client.post(
        "/api/v1/runtime/instance-lists",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id, "typeId": incident["typeId"], "limit": 0,
        },
    )
    assert empty_limit.status_code == 400
    graph = client.post(
        "/api/v1/runtime/instance-graph",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id,
            "start": {"typeId": incident["typeId"], "id": "GZ00000086"},
            "hops": 2,
        },
    )
    assert graph.status_code == 200, graph.json()
    ids = {node["id"] for node in graph.json()["nodes"]}
    assert {"GZ00000086", "10002", "ORG-02"} <= ids
    assert len(graph.json()["nodes"]) <= 12
    missing = client.post(
        "/api/v1/runtime/instance-graph",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id,
            "start": {"typeId": incident["typeId"], "id": "GZ00000087"},
            "hops": 2,
        },
    )
    assert missing.status_code == 200, missing.json()
    assert missing.json()["stops"]
    incomplete = client.post(
        "/api/v1/runtime/query-object",
        headers=ops,
        json={
            "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
            "type": "Incident", "id": "000086",
        },
    )
    assert incomplete.status_code == 400


def test_runtime_request_preview_checks_scenario_and_reader_scope(client: TestClient, runtime_db: Database) -> None:
    _prepare_runtime(client)
    snapshot = _switch_incident_sql(client)
    _bind_incident_column(client, snapshot, _property_id(client, "itsm", "Incident", "reporterCode"), "reporter_by")
    release_set_id = _activate(client)
    _user(runtime_db, "reporter", ["itsm_user"], "10001")
    headers = _login(client, "reporter")
    body = {
        "scenarioKey": "itsm-ops-inquire", "releaseSetId": release_set_id,
        "typeId": _type_id(client, "itsm", "Incident"), "mode": "list",
    }
    endpoint = "/api/v1/runtime/request-preview"

    preview = client.post(endpoint, headers=headers, json=body)

    assert preview.status_code == 200, preview.json()
    payload = preview.json()
    assert payload["channel"] == "sql" and payload["releaseSetId"] == release_set_id
    assert '"o"."reporter_by" = %(reporter)s' in payload["statementTemplate"]
    assert "10001" not in payload["statementTemplate"]
    assert "data" not in payload
    assert client.post(endpoint, headers=headers, json={**body, "scenarioKey": "unknown"}).status_code == 403
    assert client.post(endpoint, headers=headers, json={**body, "channel": "api"}).status_code == 400


@pytest.mark.parametrize("channel", ["api", "sql"])
def test_sample_fault_is_scoped_to_one_query_and_does_not_switch_channel(
    client: TestClient, runtime_db: Database, channel: str,
) -> None:
    _user(runtime_db, "ops", ["itsm_ops"], "10002")
    _prepare_runtime(client)
    if channel == "sql":
        _switch_incident_sql(client)
    release_set_id = _activate(client)
    headers = _login(client, "ops")
    body = {
        "packageKey": "itsm", "scenarioKey": "itsm-ops-inquire",
        "releaseSetId": release_set_id, "type": "Incident", "id": "GZ00000086",
    }
    query = "/api/v1/runtime/query-object"
    fault = "X-OntoCore-Sample-Fault"

    failed = client.post(query, headers={**headers, fault: channel}, json=body)
    assert failed.status_code == 502, failed.json()
    assert failed.json()["code"] == "adapter_error"
    failed_trace = UUID(failed.json()["details"]["traceId"])
    missed = client.post(query, headers=headers, json={**body, "id": "GZ00000000"})
    assert missed.status_code == 200 and missed.json()["data"]["found"] is False
    missed_trace = UUID(missed.json()["meta"]["traceId"])
    with runtime_db.connect() as conn:
        entries = dict(conn.execute(
            "SELECT outcome, detail FROM verification_run WHERE trace_id IN (%s, %s)",
            (str(failed_trace), str(missed_trace)),
        ).fetchall())
    assert entries == {
        "failed": {"type": "Incident", "channel": channel, "code": "adapter_error"},
        "empty": {"type": "Incident", "channel": channel, "code": "not_found"},
    }
    for trace, outcome, reason in ((failed_trace, "failed", "adapter_error"), (missed_trace, "empty", "not_found")):
        audit = client.get("/api/v1/audit/evidence", headers=headers, params={"traceId": str(trace)})
        assert audit.status_code == 200, audit.json()
        (entry,) = audit.json()["items"]
        assert (entry["traceId"], entry["outcome"], entry["reasonCode"]) == (str(trace), outcome, reason)
        assert entry["channel"] == channel
        assert entry["objectId"] is None
        assert "detail" not in entry
    healthy = client.post(query, headers=headers, json=body)
    assert healthy.status_code == 200, healthy.json()
    assert healthy.json()["data"]["channel"] == channel
    assert healthy.json()["data"]["found"] is True
    unrelated = client.post(query, headers={**headers, fault: "sql" if channel == "api" else "api"}, json=body)
    assert unrelated.status_code == 200, unrelated.json()
    assert unrelated.json()["data"]["channel"] == channel
    assert client.post(query, headers={**headers, fault: "other"}, json=body).status_code == 400
    assert client.put("/api/v1/runtime/sample-adapters", headers=headers, json={"apiFail": True}).status_code == 404

    listed = client.post(
        "/api/v1/runtime/instance-lists", headers={**headers, fault: channel},
        json={key: body[key] for key in ("packageKey", "scenarioKey", "releaseSetId")} | {
            "typeId": _type_id(client, "itsm", "Incident"),
        },
    )
    assert listed.status_code == 502 and listed.json()["code"] == "adapter_error"
    types = client.get(
        "/api/v1/runtime/object-types",
        headers=headers,
        params={"scenarioKey": "itsm-ops-inquire"},
    ).json()
    employee = next(item for item in types["items"] if item["localName"] == "Employee")
    graph = client.post(
        "/api/v1/runtime/instance-graph",
        headers=headers,
        json={
            "packageKey": "core", "scenarioKey": "itsm-ops-inquire",
            "releaseSetId": release_set_id,
            "start": {"typeId": employee["typeId"], "id": "10002"},
            "hops": 1,
        },
    )
    assert graph.status_code == 200, graph.json()
    assert "ORG-02" in {node["id"] for node in graph.json()["nodes"]}
