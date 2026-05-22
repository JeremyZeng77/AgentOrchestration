from fastapi.testclient import TestClient

from src.api import routes
from src.api.server import create_app


class FailingRegistry:
    def list(self, **kwargs):
        raise AssertionError("protected lookup should not run")

    def register(self, *args, **kwargs):
        raise AssertionError("protected mutation should not run")


def auth_headers():
    return {"Authorization": "Bearer test-token"}


def test_authorized_request_uses_validated_filters():
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents?status=pending", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json() == {"agents": []}


def test_unauthorized_returns_stable_error_without_lookup(monkeypatch):
    monkeypatch.setattr(routes, "registry", FailingRegistry())
    client = TestClient(create_app())

    response = client.get("/api/v2/agents?status=pending")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_malformed_status_returns_stable_error_without_lookup(
    monkeypatch,
):
    monkeypatch.setattr(routes, "registry", FailingRegistry())
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents?status=started", headers=auth_headers()
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "VALIDATION_FAILED"
    assert "status must be one of" in response.json()["detail"]["message"]


def test_malformed_create_returns_stable_error_without_mutation(
    monkeypatch,
):
    monkeypatch.setattr(routes, "registry", FailingRegistry())
    client = TestClient(create_app())

    response = client.post(
        "/api/v2/agents?name=&agent_type=core", headers=auth_headers()
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "VALIDATION_FAILED"
    assert response.json()["detail"]["message"] == "name is required"
