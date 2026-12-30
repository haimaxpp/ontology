from fastapi.testclient import TestClient

from app.main import app

DRAFT = "00000000-0000-4000-8000-000000000012"
INCIDENT = "00000000-0000-4000-8000-000000000023"


def test_modeling_reads_default_to_unauthenticated() -> None:
    with TestClient(app) as client:
        claimed = {"X-Role": "ont_engineer", "X-Actor-Id": "client-claimed"}
        responses = (
            client.get("/api/v1/spaces", headers=claimed),
            client.get("/api/v1/packages/itsm/working-copy", headers=claimed),
            client.get("/api/v1/packages/itsm/canvas", headers=claimed),
            client.get("/api/v1/packages/itsm/interfaces", headers=claimed),
            client.get(f"/api/v1/object-types/{INCIDENT}/neighborhood?hops=1", headers=claimed),
            client.patch(
                "/api/v1/packages/itsm/canvas/layout",
                headers={**claimed, "If-Match": '"1"'},
                json={"nodes": [{"id": INCIDENT, "position": {"x": 10, "y": 20}}]},
            ),
            client.post(
                "/api/v1/packages/itsm/object-types",
                headers=claimed,
                json={"localName": "Problem", "label": "问题单", "primaryKey": "problemNo"},
            ),
            client.post(
                "/api/v1/packages/itsm/link-types",
                headers=claimed,
                json={
                    "localName": "reportedBy", "label": "报告人",
                    "sourceTypeId": INCIDENT, "targetTypeId": INCIDENT, "cardinality": "N:1",
                },
            ),
            client.get(f"/api/v1/object-types/{INCIDENT}/resolver", headers=claimed),
            client.put(
                f"/api/v1/object-types/{INCIDENT}/resolver",
                headers=claimed,
                json={"exactFunctionId": INCIDENT, "keyMap": {"ticketNo": "ticketNo"}, "resultMap": {"ticketNo": "ticketNo"}},
            ),
            client.get("/api/v1/packages/itsm/scenarios", headers=claimed),
        )
    for response in responses:
        assert response.status_code == 401
        assert response.json()["code"] == "unauthenticated"


def test_authenticated_modeling_without_storage_is_unavailable() -> None:
    from app.api.governance import get_governance_principal
    from app.model.draft_changes import GovernancePrincipal

    app.dependency_overrides[get_governance_principal] = lambda: GovernancePrincipal(
        "engineer-a", frozenset({"ont_engineer"}), frozenset({"itsm"}),
    )
    try:
        with TestClient(app) as client:
            spaces = client.get("/api/v1/spaces")
            canvas = client.get("/api/v1/packages/itsm/canvas")
    finally:
        app.dependency_overrides.pop(get_governance_principal, None)
    assert spaces.status_code == 503
    assert spaces.json()["code"] == "dependency_unavailable"
    assert canvas.status_code == 503
    assert canvas.json()["code"] == "dependency_unavailable"


def test_modeling_openapi_documents_spaces_and_canvas() -> None:
    paths = app.openapi()["paths"]
    for path in (
        "/api/v1/spaces",
        "/api/v1/packages/{packageKey}/working-copy",
        "/api/v1/packages/{packageKey}/canvas",
        "/api/v1/packages/{packageKey}/canvas/layout",
    ):
        assert path in paths
