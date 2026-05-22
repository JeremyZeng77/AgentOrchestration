from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from src.api.auth import (
    APIKeyStore,
    KEY_CREATE_SCOPE,
    create_api_key,
    revalidate_api_key_settings_principal,
    resolve_request_token,
)


def _assert_denied(callable_obj, status_code):
    with pytest.raises(HTTPException) as exc_info:
        callable_obj()
    assert exc_info.value.status_code == status_code


def _store_with_admin(now):
    store = APIKeyStore()
    store.add(
        token="creator-token",
        principal_id="admin-1",
        workspace_id="workspace-1",
        role="admin",
        scopes={KEY_CREATE_SCOPE},
        mfa_verified_at=now,
    )
    return store


def test_privileged_key_creation_requires_fresh_mfa():
    now = datetime(2026, 5, 22, tzinfo=timezone.utc)
    store = APIKeyStore()
    store.add(
        token="stale-mfa",
        principal_id="admin-1",
        workspace_id="workspace-1",
        role="admin",
        scopes={KEY_CREATE_SCOPE},
        mfa_verified_at=now - timedelta(minutes=6),
    )

    _assert_denied(
        lambda: create_api_key(
            store,
            creator_token="stale-mfa",
            workspace_id="workspace-1",
            requested_scopes={"api_keys:admin"},
            now=now,
        ),
        403,
    )


def test_fresh_mfa_allows_privileged_key_creation():
    now = datetime(2026, 5, 22, tzinfo=timezone.utc)
    store = _store_with_admin(now)

    key = create_api_key(
        store,
        creator_token="creator-token",
        workspace_id="workspace-1",
        requested_scopes={"api_keys:admin"},
        now=now,
    )

    assert key.token.startswith("ao_")
    assert key.workspace_id == "workspace-1"
    assert key.scopes == {"api_keys:admin"}


def test_api_key_settings_denies_stale_or_invalid_principals():
    now = datetime(2026, 5, 22, tzinfo=timezone.utc)
    store = APIKeyStore()
    store.add(
        token="expired",
        principal_id="user-expired",
        workspace_id="workspace-1",
        role="admin",
        scopes={KEY_CREATE_SCOPE},
        expires_at=now - timedelta(seconds=1),
    )
    store.add(
        token="unscoped",
        principal_id="user-unscoped",
        workspace_id="workspace-1",
        role="admin",
        scopes={"tasks:read"},
    )
    store.add(
        token="operator",
        principal_id="operator-1",
        workspace_id="workspace-1",
        role="operator",
        scopes={KEY_CREATE_SCOPE},
    )

    for token, status_code in [
        ("expired", 401),
        ("unscoped", 403),
        ("operator", 403),
        ("missing", 401),
    ]:
        _assert_denied(
            lambda token=token: revalidate_api_key_settings_principal(
                store,
                token=token,
                workspace_id="workspace-1",
                now=now,
            ),
            status_code,
        )


def test_browser_and_token_clients_use_same_auth_boundary():
    token = resolve_request_token("Bearer creator-token", None)

    assert token == "creator-token"
    assert resolve_request_token(None, "browser-session") == "browser-session"

    _assert_denied(lambda: resolve_request_token("Basic abc", None), 401)
    _assert_denied(lambda: resolve_request_token(None, None), 401)
