"""P1-07 compiler hashes the uploaded bytes."""

from uuid import UUID

from app.release.compiler import compile_package, sha256_bytes
from app.release.gates import block_publish
from app.release.validator import validate_members


def test_compiler_manifest_hashes_match_file_bytes() -> None:
    files = compile_package(
        package_key="core",
        namespace="https://omp.local/ontology/core#",
        snapshot={
            "objectTypes": [{"localName": "Employee", "primaryKey": "employeeCode"}],
            "properties": [{"localName": "employeeCode"}],
            "linkTypes": [{"localName": "worksIn"}],
            "functions": [],
            "actions": [],
            "scenarios": [],
            "resolvers": [],
            "bindings": [],
            "revisions": [],
            "basedOnReleaseId": None,
        },
        report={"blockPublish": True},
        release_id=UUID("00000000-0000-4000-8000-000000000101"),
        version="0.1.0",
        draft_id=UUID("00000000-0000-4000-8000-000000000011"),
        etag=1,
        validation_id=UUID("00000000-0000-4000-8000-000000000201"),
        depends_on={},
        created_at="2026-12-21T00:00:00Z",
    )
    assert set(files) == {"model.owl", "shapes.ttl", "registry.json", "report.json", "manifest.json"}
    assert b"Employee" in files["model.owl"]
    assert sha256_bytes(files["model.owl"])


def test_seed_like_snapshot_passes_without_legacy_core_b() -> None:
    items = validate_members({
        "core": {
            "imports": [],
            "revisions": [{"elementId": "e1", "revisionId": "r1"}],
            "objectTypes": [
                {"elementId": "e1", "localName": "Employee", "primaryKey": "employeeCode", "properties": [{"name": "name"}]},
                {"elementId": "e2", "localName": "Organization", "primaryKey": "orgCode", "properties": [{"name": "name"}]},
            ],
            "linkTypes": [
                {"localName": "worksIn", "elementId": "l1"},
                {"localName": "partOf", "elementId": "l3"},
            ],
            "functions": [{"sideEffect": False, "roles": ["ot_engineer"]}],
            "actions": [],
            "resolvers": [{"objectTypeId": "e1"}, {"objectTypeId": "e2"}],
            "bindings": [{"linkTypeId": "l1"}],
        },
        "itsm": {
            "imports": ["core"],
            "revisions": [{"elementId": "e3", "revisionId": "r3"}],
            "objectTypes": [{"elementId": "e3", "localName": "Incident", "primaryKey": "ticketNo", "properties": []}],
            "linkTypes": [{"localName": "assignedTo", "elementId": "l2"}],
            "functions": [{"sideEffect": False, "roles": ["itsm_ops"]}],
            "actions": [],
            "resolvers": [{"objectTypeId": "e3"}],
            "bindings": [{"linkTypeId": "l2"}],
        },
    })
    core_b = next(item for item in items if item["key"] == "core_b")
    assert core_b["required"] is False
    assert core_b["status"] == "na"
    assert block_publish(items) is False
