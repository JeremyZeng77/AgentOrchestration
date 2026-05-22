from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from src.api.auth import (
    APIKeyStore,
    MONITOR_SCOPE,
    resolve_request_token,
    revalidate_task_monitor_principal,
)


def _store_with_valid_key():
    store = APIKeyStore()
    store.add(
        token="live-token",
        principal_id="user-1",
        workspace_id="workspace-1",
        role="operator",
        scopes={MONITOR_SCOPE},
    )
    return store


def _assert_denied(callable_obj, status_code):
    with pytest.raises(HTTPException) as exc_info:
        callable_obj()
    assert exc_info.value.status_code == status_code


def test_task_monitor_revalidates_revoked_key_each_poll():
    store = _store_with_valid_key()

    first = revalidate_task_monitor_principal(
        store,
        token="live-token",
        workspace_id="workspace-1",
    )
    store.revoke("live-token")

    assert first.principal_id == "user-1"
    _assert_denied(
        lambda: revalidate_task_monitor_principal(
            store,
            token="live-token",
            workspace_id="workspace-1",
        ),
        401,
    )


def test_task_monitor_denies_stale_or_invalid_principals():
    now = datetime(2026, 5, 22, tzinfo=timezone.utc)
    store = APIKeyStore()
    store.add(
        token="expired",
        principal_id="user-expired",
        workspace_id="workspace-1",
        role="operator",
        scopes={MONITOR_SCOPE},
        expires_at=now - timedelta(seconds=1),
    )
    store.add(
        token="disabled",
        principal_id="user-disabled",
        workspace_id="workspace-1",
        role="operator",
        scopes={MONITOR_SCOPE},
    )
    store.disable("disabled")
    store.add(
        token="unscoped",
        principal_id="user-unscoped",
        workspace_id="workspace-1",
        role="operator",
        scopes={"tasks:read"},
    )
    store.add(
        token="viewer",
        principal_id="user-viewer",
        workspace_id="workspace-1",
        role="viewer",
        scopes={MONITOR_SCOPE},
    )

    cases = [
        ("expired", 401),
        ("disabled", 403),
        ("unscoped", 403),
        ("viewer", 403),
        ("missing", 401),
    ]
    for token, status_code in cases:
        _assert_denied(
            lambda token=token: revalidate_task_monitor_principal(
                store,
                token=token,
                workspace_id="workspace-1",
                now=now,
            ),
            status_code,
        )


def test_task_monitor_accepts_authorized_workspace_role():
    store = _store_with_valid_key()

    principal = revalidate_task_monitor_principal(
        store,
        token="live-token",
        workspace_id="workspace-1",
    )

    assert principal.workspace_id == "workspace-1"
    assert principal.role == "operator"
    assert MONITOR_SCOPE in principal.scopes


def test_browser_and_token_clients_resolve_credentials():
    assert resolve_request_token("Bearer live-token", None) == "live-token"
    assert resolve_request_token(None, "browser-session") == "browser-session"

    _assert_denied(lambda: resolve_request_token("Basic abc", None), 401)
    _assert_denied(lambda: resolve_request_token(None, None), 401)
