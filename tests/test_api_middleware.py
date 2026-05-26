import logging
import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

_MODULE_PATH = Path(__file__).resolve().parents[1] / "src" / "api" / "middleware.py"
_SPEC = importlib.util.spec_from_file_location("agent_orchestration_middleware", _MODULE_PATH)
_MIDDLEWARE = importlib.util.module_from_spec(_SPEC)
assert _SPEC is not None and _SPEC.loader is not None
_SPEC.loader.exec_module(_MIDDLEWARE)

LoggingMiddleware = _MIDDLEWARE.LoggingMiddleware
MethodGuardMiddleware = _MIDDLEWARE.MethodGuardMiddleware


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(MethodGuardMiddleware)
    app.add_middleware(LoggingMiddleware)

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    return app


def test_trace_requests_are_rejected_before_handler(caplog):
    client = TestClient(build_app(), raise_server_exceptions=False)

    with caplog.at_level(logging.INFO):
        response = client.request("TRACE", "/ok")

    assert response.status_code == 405
    assert response.text == "Method Not Allowed"
    assert response.headers["allow"] == "GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD"
    assert "TRACE /ok 405" in caplog.text


def test_non_blocked_requests_still_succeed():
    client = TestClient(build_app())

    response = client.get("/ok")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_exception_path_is_logged_without_leaking_guard_state(caplog):
    client = TestClient(build_app(), raise_server_exceptions=False)

    with caplog.at_level(logging.INFO):
        failure = client.get("/boom")
        blocked = client.request("TRACE", "/ok")

    assert failure.status_code == 500
    assert blocked.status_code == 405
    assert "GET /boom 500" in caplog.text
    assert "TRACE /ok 405" in caplog.text
