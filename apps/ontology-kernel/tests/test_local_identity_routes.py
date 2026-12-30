from fastapi.testclient import TestClient

from app.main import app


def test_login_without_identity_store_is_unavailable() -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/auth/login", json={"username": "engineer", "password": "secret"})
    assert response.status_code == 503
    assert response.json()["code"] == "dependency_unavailable"


def test_me_and_governance_reject_client_claimed_identity() -> None:
    with TestClient(app) as client:
        me = client.get("/api/v1/auth/me", headers={"X-Role": "ont_engineer", "X-User-Id": "engineer"})
        preview = client.post(
            "/api/v1/packages/itsm/drafts/00000000-0000-4000-8000-000000000012/changes/preview",
            headers={"Authorization": "Bearer forged", "X-Role": "ont_engineer"},
            json={"source": "manual", "operations": [{
                "kind": "update_link_cardinality",
                "elementId": "00000000-0000-4000-8000-000000000028",
                "baseRevisionId": "00000000-0000-4000-8000-000000000038",
                "cardinality": "N:M",
            }]},
        )
    assert me.status_code == 401
    assert me.json()["code"] == "unauthenticated"
    assert preview.status_code == 503
    assert preview.json()["code"] == "dependency_unavailable"
