from fastapi.testclient import TestClient

from app.main import app


def test_governance_routes_default_to_unauthenticated() -> None:
    draft_id = "00000000-0000-4000-8000-000000000012"
    change_id = "00000000-0000-4000-8000-000000000099"
    with TestClient(app) as client:
        preview = client.post(
            f"/api/v1/packages/itsm/drafts/{draft_id}/changes/preview",
            headers={"X-Role": "ont_engineer", "X-Actor-Id": "client-claimed"},
            json={"source": "manual", "operations": [{
                "kind": "update_link_cardinality",
                "elementId": "00000000-0000-4000-8000-000000000028",
                "baseRevisionId": "00000000-0000-4000-8000-000000000038",
                "cardinality": "N:M",
            }]},
        )
        confirm = client.post(f"/api/v1/changes/{change_id}/confirm", headers={"If-Match": '"1"'})
        undo = client.post(f"/api/v1/changes/{change_id}/undo", headers={"If-Match": '"1"'})

    for response in (preview, confirm, undo):
        assert response.status_code == 401
        assert response.json()["code"] == "unauthenticated"


def test_governance_openapi_documents_etag_and_actual_error_envelope() -> None:
    paths = app.openapi()["paths"]
    for path in (
        "/api/v1/packages/{packageKey}/drafts/{draftId}/changes/preview",
        "/api/v1/changes/{changeSetId}/confirm",
        "/api/v1/changes/{changeSetId}/undo",
    ):
        operation = paths[path]["post"]
        assert "ETag" in operation["responses"]["200"]["headers"]
        assert "422" not in operation["responses"]
        assert operation["responses"]["400"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorPayload",
        }
    confirm = paths["/api/v1/changes/{changeSetId}/confirm"]["post"]
    etag = next(p for p in confirm["parameters"] if p["name"] == "If-Match")
    assert etag["required"] is True


def test_authenticated_governance_without_storage_is_unavailable() -> None:
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    draft_id = "00000000-0000-4000-8000-000000000012"
    app.dependency_overrides[get_governance_principal] = lambda: GovernancePrincipal(
        "engineer-a", frozenset({"ont_engineer"}), frozenset({"itsm"}),
    )
    try:
        with TestClient(app) as client:
            preview = client.post(
                f"/api/v1/packages/itsm/drafts/{draft_id}/changes/preview",
                json={"source": "manual", "operations": [{
                    "kind": "update_link_cardinality",
                    "elementId": "00000000-0000-4000-8000-000000000028",
                    "baseRevisionId": "00000000-0000-4000-8000-000000000038",
                    "cardinality": "N:M",
                }]},
            )
    finally:
        app.dependency_overrides.pop(get_governance_principal, None)
    assert preview.status_code == 503
    assert preview.json()["code"] == "dependency_unavailable"

