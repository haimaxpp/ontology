"""P1-07 joint validation, immutable publish and atomic activation."""

import json
from collections.abc import Iterator
from threading import Lock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.rows import TupleRow

from app.main import app
from app.release.store import MemoryStore, MinioStore

from .minio_test_support import DockerMinio
from .pg_test_support import Database
from .publishable import confirm_op, make_publishable, members, working
from .test_draft_model import CORE_DRAFT, DRAFT, INCIDENT, MIGRATIONS


@pytest.fixture
def release_db(seeded_database: Database) -> Database:
    for migration in MIGRATIONS:
        seeded_database.psql(migration.read_text(encoding="utf-8"))
    return seeded_database


def _client(database: Database, store) -> Iterator[TestClient]:
    from app.api.deps import get_artifact_store
    from app.api.governance import get_governance_connection, get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    opening = Lock()

    def connect() -> Connection[TupleRow]:
        with opening:
            return database.connect()

    with pytest.MonkeyPatch.context() as overrides:
        overrides.setitem(
            app.dependency_overrides,
            get_governance_principal,
            lambda: GovernancePrincipal(
                "engineer-a", frozenset({"ont_engineer"}), frozenset({"core", "itsm", "oa"}),
            ),
        )
        overrides.setitem(app.dependency_overrides, get_governance_connection, lambda: connect)
        overrides.setitem(app.dependency_overrides, get_artifact_store, lambda: store)
        with TestClient(app) as http:
            yield http


@pytest.fixture
def minio_store(minio_cluster: DockerMinio) -> MinioStore:
    bucket = f"rel{uuid4().hex[:16]}"
    return MinioStore(minio_cluster.endpoint(), minio_cluster.user, minio_cluster.password, bucket)


@pytest.fixture
def client(release_db: Database, minio_store: MinioStore) -> Iterator[TestClient]:
    yield from _client(release_db, minio_store)


@pytest.fixture
def memory_client(release_db: Database) -> Iterator[tuple[TestClient, MemoryStore]]:
    store = MemoryStore()
    generated = _client(release_db, store)
    http = next(generated)
    try:
        yield http, store
    finally:
        generated.close()


def _validate(client: TestClient, tag: str = "0.1.0"):
    return client.post("/api/v1/release-sets/validate", json={"releaseTag": tag, "members": members(client)})


def _publish(client: TestClient, validation_id: str, tag: str = "0.1.0"):
    return client.post("/api/v1/release-sets/publish", json={
        "releaseTag": tag, "members": members(client), "validationId": validation_id,
    })


def test_migration_006_creates_release_tables(release_db: Database) -> None:
    release_db.psql(MIGRATIONS[-1].read_text(encoding="utf-8"))
    with release_db.connect() as conn:
        assert conn.execute(
            "SELECT version FROM ontocore_schema_migration ORDER BY version"
        ).fetchall() == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,), (10,), (11,), (12,), (13,), (14,)]
        for table in (
            "validation_run", "validation_member", "validation_item", "publish_job",
            "release", "release_set", "release_set_member", "runtime_pointer",
        ):
            assert conn.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] == table


def test_seed_joint_validate_blocks_incomplete_model_without_core_b(client: TestClient) -> None:
    response = _validate(client)
    assert response.status_code == 200, response.json()
    payload = response.json()
    assert payload["blockPublish"] is True
    items = {item["key"]: item for item in payload["items"]}
    assert items["core_b"]["status"] == "na"
    assert "Customer" not in items["core_b"]["message"]
    published = _publish(client, payload["validationId"])
    assert published.status_code == 409
    assert published.json()["code"] == "publish_blocked"
    current = client.get("/api/v1/runtime/current-release")
    assert current.json()["releaseSetId"] is None


def test_publish_does_not_activate_and_fork_keeps_ids(client: TestClient, minio_store: MinioStore) -> None:
    make_publishable(client)
    before_core = working(client, "core")
    employee_id = next(item["elementId"] for item in before_core["objectTypes"] if item["localName"] == "Employee")
    validated = _validate(client)
    assert validated.status_code == 200, validated.json()
    assert validated.json()["blockPublish"] is False, validated.json()
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 200, published.json()
    release_set_id = published.json()["releaseSetId"]
    current = client.get("/api/v1/runtime/current-release")
    assert current.json()["releaseSetId"] is None
    listed = client.get("/api/v1/release-sets")
    assert listed.json()["items"][0]["releaseSetId"] == release_set_id
    after_core = working(client, "core")
    assert after_core["draftId"] != str(CORE_DRAFT)
    assert after_core["draftId"] != before_core["draftId"]
    assert any(item["elementId"] == employee_id for item in after_core["objectTypes"])
    core_id = next(row["releaseId"] for row in published.json()["members"] if row["packageKey"] == "core")
    prefix = f"releases/core/0.1.0/{core_id}/"
    set_manifest = json.loads(minio_store.get(f"release-sets/{release_set_id}/manifest.json"))
    core = next(row for row in set_manifest["members"] if row["packageKey"] == "core")
    assert core["manifestUri"] == f"s3://ontocore-releases/{prefix}manifest.json"
    manifest = json.loads(minio_store.get(prefix + "manifest.json"))
    assert manifest["releaseId"] == core_id
    owl = minio_store.get(prefix + "model.owl")
    assert b"Employee" in owl
    missing_expected = client.put("/api/v1/runtime/current-release", json={"releaseSetId": release_set_id})
    assert missing_expected.status_code == 400
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": release_set_id, "expectedReleaseSetId": None,
    })
    assert activated.status_code == 200, activated.json()
    assert activated.json()["pointerVersion"] == 1
    again = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": release_set_id, "expectedReleaseSetId": release_set_id,
    })
    assert again.status_code == 200
    assert again.json()["pointerVersion"] == 1
    stale = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": release_set_id, "expectedReleaseSetId": None,
    })
    assert stale.status_code == 409
    assert stale.json()["code"] == "release_changed"


def test_spaces_report_only_activated_scenario_summaries(memory_client: tuple[TestClient, MemoryStore]) -> None:
    client, _ = memory_client
    make_publishable(client)
    incident = next(item for item in working(client, "itsm")["objectTypes"] if item["localName"] == "Incident")
    scenario = {
        "kind": "create_scenario", "scenarioKey": "review-ticket", "title": "工单查询",
        "summary": "核对已发布运维模型", "roles": ["itsm_ops"], "includeTypeIds": [incident["elementId"]],
    }
    confirm_op(client, "itsm", scenario)
    validated = _validate(client)
    assert validated.json()["blockPublish"] is False, validated.json()
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 200, published.json()
    set_id = published.json()["releaseSetId"]
    pending = client.get("/api/v1/spaces").json()
    assert pending["releaseTag"] is None
    assert all(not item["activeScenarios"] for item in pending["items"])
    activated = client.put("/api/v1/runtime/current-release", json={"releaseSetId": set_id, "expectedReleaseSetId": None})
    assert activated.status_code == 200, activated.json()
    confirm_op(client, "itsm", {**scenario, "scenarioKey": "draft-only"})

    live = client.get("/api/v1/spaces").json()

    assert live["releaseTag"] == "0.1.0"
    itsm = next(item for item in live["items"] if item["packageKey"] == "itsm")
    assert itsm["releaseTag"] == "0.1.0"
    assert itsm["activeScenarios"] == [{
        "scenarioKey": "review-ticket", "title": "工单查询", "summary": "核对已发布运维模型",
    }]


def test_master_data_publish_does_not_require_legacy_customer(client: TestClient) -> None:
    make_publishable(client)
    core = working(client, "core")
    names = {item["localName"] for item in core["objectTypes"]}
    assert names == {"Employee", "Organization"}
    assert "Customer" not in names
    validated = _validate(client)
    assert validated.status_code == 200, validated.json()
    assert validated.json()["blockPublish"] is False, validated.json()
    items = {item["key"]: item for item in validated.json()["items"]}
    assert items["core_a"]["status"] == "pass"
    assert items["core_b"]["status"] == "na"


def test_later_write_invalidates_joint_validation(client: TestClient) -> None:
    make_publishable(client)
    validated = _validate(client)
    assert validated.json()["blockPublish"] is False, validated.json()
    core = working(client, "core")
    preview = client.post(
        f"/api/v1/packages/core/drafts/{core['draftId']}/changes/preview",
        json={"source": "manual", "operations": [{
            "kind": "create_property",
            "ownerTypeId": next(item["elementId"] for item in core["objectTypes"] if item["localName"] == "Employee"),
            "localName": "title",
            "label": "职务",
            "dataType": "string",
        }]},
    )
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(core["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    published = client.post("/api/v1/release-sets/publish", json={
        "releaseTag": "0.1.0",
        "members": [
            {"packageKey": "core", "draftId": core["draftId"], "etag": core["etag"]},
            {"packageKey": "itsm", "draftId": str(DRAFT), "etag": working(client, "itsm")["etag"]},
        ],
        "validationId": validated.json()["validationId"],
    })
    assert published.status_code == 409
    assert published.json()["code"] in {"draft_conflict", "publish_blocked"}


def test_second_member_upload_failure_does_not_register_half_set(
    memory_client: tuple[TestClient, MemoryStore], release_db: Database,
) -> None:
    client, store = memory_client
    make_publishable(client)
    validated = _validate(client)
    assert validated.json()["blockPublish"] is False, validated.json()
    store.fail_prefixes = ("releases/itsm/",)
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 409
    with release_db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM release").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM release_set").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM runtime_pointer").fetchone() == (0,)
        statuses = {
            row[0] for row in conn.execute(
                "SELECT status FROM draft WHERE id IN (%s, %s)", (CORE_DRAFT, DRAFT),
            )
        }
        assert "released" not in statuses
        assert "publishing" not in statuses

    failed_objects = dict(store.objects)
    assert any(key.startswith("releases/core/") and key.endswith("manifest.json") for key in failed_objects)
    store.fail_prefixes = ()
    retried = _publish(client, validated.json()["validationId"])
    assert retried.status_code == 200, retried.json()
    set_id = retried.json()["releaseSetId"]
    assert client.get("/api/v1/runtime/current-release").json()["releaseSetId"] is None
    activated = client.put("/api/v1/runtime/current-release", json={"releaseSetId": set_id, "expectedReleaseSetId": None})
    assert activated.status_code == 200, activated.json()
    assert all(store.get(key) == payload for key, payload in failed_objects.items())


def test_activate_rollback_keeps_old_artifacts(
    client: TestClient, minio_store: MinioStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.release import service

    make_publishable(client)
    first = _validate(client, "0.1.0")
    assert first.json()["blockPublish"] is False, first.json()
    # Create the first release with the pre-upgrade layout, then activate it using the new reader.
    with monkeypatch.context() as legacy:
        legacy.setattr(service, "_member_prefix", lambda package, version, _: f"releases/{package}/{version}/")
        published = _publish(client, first.json()["validationId"], "0.1.0")
    assert published.status_code == 200, published.json()
    first_set = published.json()["releaseSetId"]
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": first_set, "expectedReleaseSetId": None,
    })
    assert activated.status_code == 200, activated.json()
    old_owl = minio_store.get("releases/core/0.1.0/model.owl")
    confirm_op(client, "itsm", {
        "kind": "create_interface", "localName": "Ticketed", "label": "可开单", "requiredProps": ["ticketNo"],
    })
    second = _validate(client, "0.1.1")
    assert second.json()["blockPublish"] is False, second.json()
    republished = _publish(client, second.json()["validationId"], "0.1.1")
    assert republished.status_code == 200, republished.json()
    second_set = republished.json()["releaseSetId"]
    switched = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": second_set, "expectedReleaseSetId": first_set,
    })
    assert switched.status_code == 200, switched.json()
    assert switched.json()["pointerVersion"] == 2
    rolled = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": first_set, "expectedReleaseSetId": second_set,
    })
    assert rolled.status_code == 200, rolled.json()
    assert client.get("/api/v1/runtime/current-release").json()["releaseSetId"] == first_set
    assert minio_store.get("releases/core/0.1.0/model.owl") == old_owl


def test_explicit_history_uses_the_selected_set_for_all_members(memory_client) -> None:
    client, _ = memory_client
    make_publishable(client)
    a = _publish(client, _validate(client).json()["validationId"]).json()["releaseSetId"]
    activated = client.put("/api/v1/runtime/current-release", json={"releaseSetId": a, "expectedReleaseSetId": None})
    assert activated.status_code == 200, activated.json()
    confirm_op(client, "core", {
        "kind": "create_object_type", "localName": "LabTeam", "label": "样例小组", "primaryKey": "teamCode",
    })
    team_id = next(row for row in working(client, "core")["objectTypes"] if row["localName"] == "LabTeam")["elementId"]
    incident = next(row for row in working(client, "itsm")["objectTypes"] if row["localName"] == "Incident")
    confirm_op(client, "itsm", {
        "kind": "create_link_type", "localName": "assignedTeam", "label": "负责小组",
        "sourceTypeId": incident["elementId"], "targetTypeId": team_id, "cardinality": "N:1",
    })
    confirm_op(client, "itsm", {
        "kind": "create_interface", "localName": "Ticketed", "label": "可开单", "requiredProps": ["ticketNo"],
    })
    link_id = next(row["elementId"] for row in working(client, "itsm")["linkTypes"] if row["localName"] == "assignedTo")
    resolver_url = f"/api/v1/object-types/{incident['elementId']}/resolver"
    binding_url = f"/api/v1/link-types/{link_id}/binding"
    resolver = client.get(resolver_url).json()["resolver"]
    binding = client.get(binding_url).json()["binding"]
    assert resolver["keyMap"]
    assert binding["sourceKeyId"]
    b = _publish(client, _validate(client, "0.1.1").json()["validationId"], "0.1.1")
    assert b.status_code == 200, b.json()
    b_id = b.json()["releaseSetId"]
    historical = {"mode": "release", "releaseSetId": b_id}
    assert client.get(resolver_url, params=historical).json()["resolver"] == resolver
    assert client.get(binding_url, params=historical).json()["binding"] == binding
    interfaces_url = "/api/v1/packages/itsm/interfaces"
    interfaces = client.get(interfaces_url, params=historical).json()
    assert interfaces["releaseSetId"] == b_id
    assert "Ticketed" in {item["localName"] for item in interfaces["items"]}
    interfaces_a = client.get(interfaces_url, params={**historical, "releaseSetId": a}).json()
    assert "Ticketed" not in {item["localName"] for item in interfaces_a["items"]}
    core = client.get("/api/v1/packages/core/working-copy", params=historical)
    assert core.status_code == 200, core.json()
    assert core.json()["releaseSetId"] == b_id
    team = next(row for row in core.json()["objectTypes"] if row["localName"] == "LabTeam")
    core_a = client.get("/api/v1/packages/core/working-copy", params={**historical, "releaseSetId": a})
    assert "LabTeam" not in {row["localName"] for row in core_a.json()["objectTypes"]}
    canvas = client.get("/api/v1/packages/itsm/canvas", params=historical)
    assert canvas.status_code == 200, canvas.json()
    assert any(node["localName"] == "LabTeam" for node in canvas.json()["nodes"])
    assert client.get(f"/api/v1/object-types/{team['elementId']}/resolver", params=historical).status_code == 200
    assert client.get(f"/api/v1/object-types/{team['elementId']}/resolver", params={**historical, "releaseSetId": a}).status_code == 404
    assert client.get("/api/v1/packages/itsm/working-copy", params={**historical, "releaseSetId": str(uuid4())}).status_code == 404
    export_url = "/api/v1/packages/itsm/export"
    export_b = client.get(export_url, params={**historical, "scope": "visible"})
    assert export_b.status_code == 200, export_b.json()
    assert export_b.json()["releaseSetId"] == b_id
    exports = {item["packageKey"]: item for item in export_b.json()["packages"]}
    assert set(exports) == {"core", "itsm"}
    assert any(item["localName"] == "LabTeam" for item in exports["core"]["objectTypes"])
    assert any(item["localName"] == "Ticketed" for item in exports["itsm"]["interfaces"])
    assert any(item["localName"] == "assignedTeam" and item["targetRef"] == "core:LabTeam" for item in exports["itsm"]["linkTypes"])
    export_a = client.get(export_url, params={**historical, "releaseSetId": a}).json()
    assert not any(item["localName"] == "assignedTeam" for item in export_a["linkTypes"])
    assert client.get(export_url, params={**historical, "releaseSetId": str(uuid4())}).status_code == 404
    assert client.get("/api/v1/runtime/current-release").json()["releaseSetId"] == a


def test_release_review_separates_online_and_derived_baselines(memory_client) -> None:
    client, _ = memory_client
    make_publishable(client)
    a = _publish(client, _validate(client).json()["validationId"]).json()["releaseSetId"]
    assert client.put("/api/v1/runtime/current-release", json={"releaseSetId": a, "expectedReleaseSetId": None}).status_code == 200
    confirm_op(client, "itsm", {
        "kind": "create_interface", "localName": "Ticketed", "label": "可开单", "requiredProps": ["ticketNo"],
    })
    b = _publish(client, _validate(client, "0.1.1").json()["validationId"], "0.1.1").json()["releaseSetId"]

    review = client.post("/api/v1/release-sets/diff", json={"members": members(client)})
    assert review.status_code == 200, review.json()
    assert all(not item["items"] for item in review.json()["members"])
    assert review.json()["activeReleaseSetId"] == a
    itsm = next(item for item in review.json()["members"] if item["packageKey"] == "itsm")
    assert [(item["operation"], item["label"]) for item in itsm["activeItems"]] == [("added", "Ticketed")]
    historic = client.get(f"/api/v1/release-sets/{b}/diff").json()
    assert [item["label"] for member in historic["members"] for item in member["items"]] == ["Ticketed"]
    listed = {item["releaseSetId"]: item["previouslyActive"] for item in client.get("/api/v1/release-sets").json()["items"]}
    assert listed == {a: True, b: False}
    unchanged = _validate(client, "0.1.2")
    assert unchanged.status_code == 200, unchanged.json()
    rejected = _publish(client, unchanged.json()["validationId"], "0.1.2")
    assert rejected.status_code == 409, rejected.json()
    assert rejected.json()["code"] == "publish_blocked"
    assert client.put("/api/v1/runtime/current-release", json={"releaseSetId": b, "expectedReleaseSetId": a}).status_code == 200
    listed = {item["releaseSetId"]: item["previouslyActive"] for item in client.get("/api/v1/release-sets").json()["items"]}
    assert listed == {a: True, b: True}


def test_release_review_exposes_field_values_and_deleted_baseline(memory_client) -> None:
    client, _ = memory_client
    make_publishable(client)
    created = confirm_op(client, "itsm", {
        "kind": "create_object_type", "localName": "ReviewGone", "label": "审阅临时", "primaryKey": "goneNo",
    })
    gone_id = next(item["elementId"] for item in created["revisions"] if item["kind"] == "object_type")
    published = _publish(client, _validate(client).json()["validationId"]).json()["releaseSetId"]
    assert client.put(
        "/api/v1/runtime/current-release",
        json={"releaseSetId": published, "expectedReleaseSetId": None},
    ).status_code == 200
    incident = next(item for item in working(client, "itsm")["objectTypes"] if item["elementId"] == str(INCIDENT))
    confirm_op(client, "itsm", {
        "kind": "update_object_type", "elementId": str(INCIDENT),
        "baseRevisionId": incident["revisionId"], "synonyms": ["故障", "事件"],
    })
    gone = next(item for item in working(client, "itsm")["objectTypes"] if item["elementId"] == gone_id)
    confirm_op(client, "itsm", {
        "kind": "delete_object_type", "elementId": gone_id, "baseRevisionId": gone["revisionId"],
    })
    review = client.post("/api/v1/release-sets/diff", json={"members": members(client)})
    assert review.status_code == 200, review.json()
    itsm = next(item for item in review.json()["members"] if item["packageKey"] == "itsm")
    assert itsm["baseReleaseSetId"] == published
    changed = next(item for item in itsm["items"] if item["elementId"] == str(INCIDENT))
    synonyms = next(field for field in changed["fields"] if field["path"] == "synonyms")
    assert synonyms["before"] in (None, "", [])
    assert synonyms["after"] == "故障、事件"
    removed = next(item for item in itsm["items"] if item["elementId"] == gone_id)
    assert removed["operation"] == "removed"
    assert removed["label"] == "ReviewGone"


def test_single_package_publish_is_rejected(client: TestClient) -> None:
    response = client.post(f"/api/v1/packages/core/drafts/{CORE_DRAFT}/publish")
    assert response.status_code == 409
    assert response.json()["code"] == "publish_blocked"


def test_release_mode_reads_published_snapshot_not_later_draft(client: TestClient) -> None:
    make_publishable(client)
    validated = _validate(client)
    published = _publish(client, validated.json()["validationId"])
    assert published.status_code == 200, published.json()
    historical = client.get("/api/v1/packages/itsm/working-copy?mode=release")
    assert historical.status_code == 200, historical.json()
    assert historical.json()["mode"] == "release"
    published_names = {item["localName"] for item in historical.json()["objectTypes"]}
    itsm = working(client, "itsm")
    preview = client.post(
        f"/api/v1/packages/itsm/drafts/{itsm['draftId']}/changes/preview",
        json={"source": "manual", "operations": [{
            "kind": "create_property",
            "ownerTypeId": next(item["elementId"] for item in itsm["objectTypes"] if item["localName"] == "Incident"),
            "localName": "laterNote",
            "label": "发布后备注",
            "dataType": "string",
        }]},
    )
    assert preview.status_code == 200, preview.json()
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(itsm["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    draft_now = working(client, "itsm")
    draft_props = {
        prop.get("localName") or prop.get("name")
        for item in draft_now["objectTypes"] if item["localName"] == "Incident"
        for prop in item.get("properties") or []
    }
    assert "laterNote" in draft_props
    historical_again = client.get("/api/v1/packages/itsm/working-copy?mode=release")
    release_props = {
        prop.get("localName") or prop.get("name")
        for item in historical_again.json()["objectTypes"] if item["localName"] == "Incident"
        for prop in item.get("properties") or []
    }
    assert "laterNote" not in release_props
    assert published_names <= {item["localName"] for item in historical_again.json()["objectTypes"]}
    incident_id = next(item["elementId"] for item in historical_again.json()["objectTypes"] if item["localName"] == "Incident")
    resolver = client.get(f"/api/v1/object-types/{incident_id}/resolver?mode=release")
    assert resolver.status_code == 200, resolver.json()
    assert resolver.json()["mode"] == "release"
    canvas = client.get("/api/v1/packages/itsm/canvas?mode=release")
    assert canvas.status_code == 200, canvas.json()
    assert canvas.json()["mode"] == "release"
    names = {item["localName"] for item in canvas.json()["nodes"]}
    assert "Incident" in names
    assert "Employee" in names
    functions = client.get("/api/v1/packages/itsm/functions?mode=release")
    assert functions.status_code == 200, functions.json()
    assert functions.json()["mode"] == "release"
    bindings = client.get(f"/api/v1/object-types/{incident_id}/bindings?mode=release")
    assert bindings.status_code == 200, bindings.json()
    assert bindings.json()["mode"] == "release"


def test_restore_preview_confirm_and_undo_keep_pointer(client: TestClient) -> None:
    make_publishable(client)
    validated = _validate(client)
    published = _publish(client, validated.json()["validationId"])
    release_set_id = published.json()["releaseSetId"]
    activated = client.put("/api/v1/runtime/current-release", json={
        "releaseSetId": release_set_id, "expectedReleaseSetId": None,
    })
    assert activated.status_code == 200, activated.json()
    initial = client.post(f"/api/v1/release-sets/{release_set_id}/restore-preview", json={"members": members(client)})
    assert initial.status_code == 200, initial.json()
    assert initial.json()["changeSetId"] is None
    assert initial.json()["diff"] == []
    itsm = working(client, "itsm")
    preview = client.post(
        f"/api/v1/packages/itsm/drafts/{itsm['draftId']}/changes/preview",
        json={"source": "manual", "operations": [{
            "kind": "create_property",
            "ownerTypeId": next(item["elementId"] for item in itsm["objectTypes"] if item["localName"] == "Incident"),
            "localName": "restoreGap",
            "label": "恢复前备注",
            "dataType": "string",
        }]},
    )
    confirmed = client.post(
        f"/api/v1/changes/{preview.json()['changeSetId']}/confirm",
        headers={"If-Match": str(itsm["etag"])},
    )
    assert confirmed.status_code == 200, confirmed.json()
    members_now = members(client)
    restored = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-preview",
        json={"members": members_now},
    )
    assert restored.status_code == 200, restored.json()
    assert restored.json()["changeSetId"]
    gap = next(row for row in working(client, "itsm")["properties"] if row["localName"] == "restoreGap")
    assert [(entry["packageKey"], entry["elementId"], entry["change"]) for entry in restored.json()["diff"]] == [
        ("itsm", gap["elementId"], "remove"),
    ]
    unaffected = next(row for row in itsm["objectTypes"] if row["localName"] == "Incident")
    confirm_restore = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-confirm",
        json={"changeSetId": restored.json()["changeSetId"], "members": members(client)},
    )
    assert confirm_restore.status_code == 200, confirm_restore.json()
    after = working(client, "itsm")
    still_present = next(row for row in after["objectTypes"] if row["elementId"] == unaffected["elementId"])
    assert still_present["revisionId"] == unaffected["revisionId"]
    names = {
        prop.get("localName") or prop.get("name")
        for item in after["objectTypes"] if item["localName"] == "Incident"
        for prop in item.get("properties") or []
    }
    assert "restoreGap" not in names
    assert client.get("/api/v1/runtime/current-release").json()["releaseSetId"] == release_set_id
    undone = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-undo",
        json={"changeSetId": restored.json()["changeSetId"], "members": members(client)},
    )
    assert undone.status_code == 200, undone.json()
    again = working(client, "itsm")
    names_again = {
        prop.get("localName") or prop.get("name")
        for item in again["objectTypes"] if item["localName"] == "Incident"
        for prop in item.get("properties") or []
    }
    assert "restoreGap" in names_again
    empty = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-preview",
        json={"members": members(client)},
    )
    # After undo the draft again differs; a second restore is allowed.
    assert empty.status_code == 200
    repeated = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-confirm",
        json={"changeSetId": empty.json()["changeSetId"], "members": members(client)},
    )
    assert repeated.status_code == 200, repeated.json()
    from .publishable import confirm_op

    incident = next(row for row in working(client, "itsm")["objectTypes"] if row["localName"] == "Incident")
    confirm_op(client, "itsm", {
        "kind": "create_property", "ownerTypeId": incident["elementId"], "localName": "laterEdit",
        "label": "恢复后另一次编辑", "dataType": "string",
    })
    changed = members(client)
    stale = client.post(
        f"/api/v1/release-sets/{release_set_id}/restore-undo",
        json={"changeSetId": empty.json()["changeSetId"], "members": changed},
    )
    assert stale.status_code == 409, stale.json()
    assert members(client) == changed


@pytest.mark.parametrize("reference", ["relationship", "function"])
def test_restore_rechecks_isolated_reference_added_after_preview(
    client: TestClient, release_db: Database, reference: str,
) -> None:
    make_publishable(client)
    validation = _validate(client).json()
    published = _publish(client, validation["validationId"])
    assert published.status_code == 200, published.json()
    root = f"/api/v1/release-sets/{published.json()['releaseSetId']}"
    confirm_op(client, "core", {
        "kind": "create_object_type", "localName": "LabTeam", "label": "样例小组",
        "primaryKey": "teamCode",
    })
    team = next(item for item in working(client, "core")["objectTypes"] if item["localName"] == "LabTeam")
    package_id, oa_draft = uuid4(), uuid4()
    with release_db.connect() as conn:
        conn.execute("""
            INSERT INTO package (id, space, package_key, namespace, label, maintainer_key)
            VALUES (%s, 'domain', 'oa', 'https://omp.local/ontology/oa#', '样例隔离域', 'sample-team')
        """, (package_id,))
        conn.execute("INSERT INTO draft (id, package_id, status, etag) VALUES (%s, %s, 'editing', 1)", (oa_draft, package_id))
        conn.execute("""
            INSERT INTO draft_import (draft_id, imported_package_id, imported_draft_id)
            SELECT %s, package_id, id FROM draft WHERE id = %s
        """, (oa_draft, working(client, "core")["draftId"]))
    confirm_op(client, "oa", {
        "kind": "create_object_type", "localName": "Notice", "label": "通知", "primaryKey": "noticeNo",
    })
    notice = next(item for item in working(client, "oa")["objectTypes"] if item["localName"] == "Notice")
    before = members(client)
    preview = client.post(f"{root}/restore-preview", json={"members": before})
    assert preview.status_code == 200, preview.json()
    assert preview.json()["changeSetId"]

    if reference == "relationship":
        confirm_op(client, "oa", {
            "kind": "create_link_type", "localName": "sentBy", "label": "发送小组",
            "sourceTypeId": notice["elementId"], "targetTypeId": team["elementId"], "cardinality": "N:1",
        })
    else:
        confirm_op(client, "oa", {
            "kind": "create_function", "localName": "readTeam", "adapter": "oa.readTeam",
            "sideEffect": False, "bindTypeIds": [team["elementId"]],
        })
    blocked = client.post(f"{root}/restore-preview", json={"members": before})
    assert blocked.status_code == 200, blocked.json()
    assert blocked.json()["impact"]["blocked"] is True
    assert blocked.json()["changeSetId"] is None
    assert blocked.json()["conflicts"][0]["elementId"] == team["elementId"]
    confirmation = client.post(f"{root}/restore-confirm", json={
        "members": before, "changeSetId": preview.json()["changeSetId"],
    })
    assert confirmation.status_code == 409, confirmation.json()
    assert confirmation.json()["code"] == "impact_blocked"
    assert members(client) == before
    assert client.get("/api/v1/runtime/current-release").json()["releaseSetId"] is None
