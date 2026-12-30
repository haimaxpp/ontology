from fastapi.testclient import TestClient

from app.main import app


def test_database_url_env_does_not_open_connections_by_default(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/ontocore")
    monkeypatch.delenv("ONTOCORE_DATABASE_URL", raising=False)
    with TestClient(app) as client:
        spaces = client.get("/api/v1/spaces", headers={"Authorization": "Bearer forged"})
        login = client.post("/api/v1/auth/login", json={"username": "engineer", "password": "secret"})
    assert spaces.status_code == 503
    assert login.status_code == 503
