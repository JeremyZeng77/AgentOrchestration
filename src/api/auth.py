"""Authentication and API key authorization helpers."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional, Set

from fastapi import Header, HTTPException


KEY_CREATE_SCOPE = "api_keys:create"
PRIVILEGED_SCOPES = {
    "api_keys:create",
    "api_keys:admin",
    "workspace:admin",
    "tasks:write",
}
KEY_ADMIN_ROLES = {"owner", "admin"}
MFA_CHALLENGE_TTL = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class APIKeyRecord:
    token: str
    principal_id: str
    workspace_id: str
    role: str
    scopes: Set[str] = field(default_factory=set)
    revoked: bool = False
    disabled: bool = False
    expires_at: Optional[datetime] = None
    mfa_verified_at: Optional[datetime] = None

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at <= now

    def has_fresh_mfa(self, now: datetime) -> bool:
        if self.mfa_verified_at is None:
            return False
        return now - self.mfa_verified_at <= MFA_CHALLENGE_TTL


@dataclass(frozen=True)
class AuthPrincipal:
    token: str
    principal_id: str
    workspace_id: str
    role: str
    scopes: Set[str]


class APIKeyStore:
    """In-memory API key registry used by API settings routes."""

    def __init__(self) -> None:
        self._keys: Dict[str, APIKeyRecord] = {}

    def add(
        self,
        token: str,
        principal_id: str,
        workspace_id: str,
        role: str,
        scopes: Iterable[str],
        expires_at: Optional[datetime] = None,
        mfa_verified_at: Optional[datetime] = None,
    ) -> APIKeyRecord:
        if not token or not token.strip():
            raise ValueError("token must not be empty")

        record = APIKeyRecord(
            token=token,
            principal_id=principal_id,
            workspace_id=workspace_id,
            role=role,
            scopes=set(scopes),
            expires_at=expires_at,
            mfa_verified_at=mfa_verified_at,
        )
        self._keys[token] = record
        return record

    def get(self, token: str) -> Optional[APIKeyRecord]:
        return self._keys.get(token)

    def revoke(self, token: str) -> None:
        record = self._keys.get(token)
        if record is not None:
            record.revoked = True

    def disable(self, token: str) -> None:
        record = self._keys.get(token)
        if record is not None:
            record.disabled = True


api_key_store = APIKeyStore()


def resolve_request_token(
    authorization: Optional[str],
    session_token: Optional[str],
) -> str:
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(
                status_code=401,
                detail="Malformed credentials",
            )
        token = parts[1].strip()
        if token:
            return token

    if session_token and session_token.strip():
        return session_token.strip()

    raise HTTPException(status_code=401, detail="Authentication required")


def revalidate_api_key_settings_principal(
    store: APIKeyStore,
    token: str,
    workspace_id: str,
    now: Optional[datetime] = None,
) -> AuthPrincipal:
    record = store.get(token)
    current_time = now or _now()

    if record is None:
        raise HTTPException(status_code=401, detail="Unknown API key")
    if record.revoked:
        raise HTTPException(status_code=401, detail="API key has been revoked")
    if record.disabled:
        raise HTTPException(status_code=403, detail="Principal is disabled")
    if record.is_expired(current_time):
        raise HTTPException(status_code=401, detail="API key has expired")
    if record.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Workspace access denied")
    if KEY_CREATE_SCOPE not in record.scopes:
        raise HTTPException(status_code=403, detail="Missing key create scope")
    if record.role not in KEY_ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    return AuthPrincipal(
        token=record.token,
        principal_id=record.principal_id,
        workspace_id=record.workspace_id,
        role=record.role,
        scopes=set(record.scopes),
    )


def requires_mfa_for_key(scopes: Iterable[str]) -> bool:
    return bool(set(scopes) & PRIVILEGED_SCOPES)


def create_api_key(
    store: APIKeyStore,
    creator_token: str,
    workspace_id: str,
    requested_scopes: Iterable[str],
    now: Optional[datetime] = None,
) -> APIKeyRecord:
    current_time = now or _now()
    creator = store.get(creator_token)
    principal = revalidate_api_key_settings_principal(
        store,
        creator_token,
        workspace_id,
        current_time,
    )
    scopes = set(requested_scopes)

    mfa_required = requires_mfa_for_key(scopes)
    if mfa_required and not creator.has_fresh_mfa(current_time):
        raise HTTPException(
            status_code=403,
            detail="Fresh MFA challenge required",
        )

    token = f"ao_{secrets.token_urlsafe(24)}"
    return store.add(
        token=token,
        principal_id=principal.principal_id,
        workspace_id=workspace_id,
        role=principal.role,
        scopes=scopes,
    )


def require_api_key_settings_principal(
    authorization: Optional[str] = Header(default=None),
    x_session_token: Optional[str] = Header(default=None),
    x_workspace_id: str = Header(default="default"),
) -> AuthPrincipal:
    token = resolve_request_token(authorization, x_session_token)
    return revalidate_api_key_settings_principal(
        api_key_store,
        token,
        x_workspace_id,
    )
