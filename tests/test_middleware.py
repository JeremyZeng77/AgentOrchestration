from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient


MIDDLEWARE_PATH = Path(__file__).resolve().parents[1] / "src" / "api" / "middleware.py"
SPEC = spec_from_file_location("middleware_under_test", MIDDLEWARE_PATH)
middleware_module = module_from_spec(SPEC)
SPEC.loader.exec_module(middleware_module)

AuthMiddleware = middleware_module.AuthMiddleware


async def protected_endpoint(request):
    return JSONResponse({"ok": True})


def _client():
    app = Starlette(
        routes=[
            Route(
                "/api/v2/runs",
                protected_endpoint,
                methods=["GET", "OPTIONS"],
            ),
            Route(
                "/api/v2/auth/token",
                protected_endpoint,
                methods=["GET"],
            ),
        ]
    )
    app.add_middleware(AuthMiddleware)
    return TestClient(app)


def test_cors_preflight_passes_without_bearer_token():
    response = _client().options(
        "/api/v2/runs",
        headers={
            "Origin": "https://dashboard.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_plain_options_request_still_requires_authentication():
    response = _client().options("/api/v2/runs")

    assert response.status_code == 401
    assert response.text == "Unauthorized"


def test_real_cors_request_still_requires_authentication():
    response = _client().get(
        "/api/v2/runs",
        headers={"Origin": "https://dashboard.example"},
    )

    assert response.status_code == 401
    assert response.text == "Unauthorized"


def test_real_request_with_bearer_token_is_allowed():
    response = _client().get(
        "/api/v2/runs",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_token_route_remains_public():
    response = _client().get("/api/v2/auth/token")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
