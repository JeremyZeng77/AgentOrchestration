import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient


MIDDLEWARE_PATH = Path(__file__).resolve().parents[1] / "src" / "api" / "middleware.py"
MIDDLEWARE_SPEC = importlib.util.spec_from_file_location("proxy_middleware", MIDDLEWARE_PATH)
middleware_module = importlib.util.module_from_spec(MIDDLEWARE_SPEC)
assert MIDDLEWARE_SPEC is not None and MIDDLEWARE_SPEC.loader is not None
MIDDLEWARE_SPEC.loader.exec_module(middleware_module)

ProxyHeadersMiddleware = middleware_module.ProxyHeadersMiddleware
get_current_proxy_context = middleware_module.get_current_proxy_context


def build_app() -> FastAPI:
    app = FastAPI()
    app.state.calls = 0
    app.add_middleware(ProxyHeadersMiddleware)

    @app.get("/ok")
    async def ok():
        app.state.calls += 1
        return {"proxy_context": get_current_proxy_context()}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    @app.exception_handler(RuntimeError)
    async def handle_runtime_error(request, exc):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    return app


def test_proxy_headers_accepts_consistent_forwarded_values():
    app = build_app()
    client = TestClient(app)

    response = client.get(
        "/ok",
        headers={
            "Forwarded": "for=10.0.0.1;host=api.example.com;proto=https",
            "X-Forwarded-Host": "api.example.com",
            "X-Forwarded-Proto": "https",
        },
    )

    assert response.status_code == 200
    assert response.headers["x-proxy-validation"] == "passed"
    assert response.json()["proxy_context"] == {"host": "api.example.com", "proto": "https"}
    assert get_current_proxy_context() is None


def test_proxy_headers_rejects_conflicting_values_before_handler_runs():
    app = build_app()
    client = TestClient(app)

    response = client.get(
        "/ok",
        headers={
            "Forwarded": "for=10.0.0.1;host=api.example.com;proto=https",
            "X-Forwarded-Host": "internal.example.net",
        },
    )

    assert response.status_code == 400
    assert response.headers["x-proxy-validation"] == "rejected"
    assert response.text == "Conflicting forwarded headers"
    assert app.state.calls == 0
    assert get_current_proxy_context() is None


def test_proxy_headers_clear_request_local_state_after_exception():
    app = build_app()
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get(
        "/boom",
        headers={
            "Forwarded": "for=10.0.0.1;host=api.example.com;proto=https",
            "X-Forwarded-Host": "api.example.com",
            "X-Forwarded-Proto": "https",
        },
    )

    assert response.status_code == 500
    assert response.headers["x-proxy-validation"] == "passed"
    assert get_current_proxy_context() is None

    follow_up = client.get("/ok")
    assert follow_up.status_code == 200
    assert follow_up.json()["proxy_context"] is None
