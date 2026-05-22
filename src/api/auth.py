"""Authentication helpers for API routes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Iterable, Optional, Set

from fastapi import Header, HTTPException


MONITOR_SCOPE = "tasks:monitor"
MONITOR_ROLES = {"owner", "admin", "operator"}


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

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at <= now


@dataclass(frozen=True)
class AuthPrincipal:
    principal_id: str
    workspace_id: str
    role: str
    scopes: Set[str]


class APIKeyStore:
    """Small in-memory key registry with explicit revalidation semantics."""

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


def revalidate_task_monitor_principal(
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
    if MONITOR_SCOPE not in record.scopes:
        raise HTTPException(status_code=403, detail="Missing monitor scope")
    if record.role not in MONITOR_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    return AuthPrincipal(
        principal_id=record.principal_id,
        workspace_id=record.workspace_id,
        role=record.role,
        scopes=set(record.scopes),
    )


def require_task_monitor_principal(
    authorization: Optional[str] = Header(default=None),
    x_session_token: Optional[str] = Header(default=None),
    x_workspace_id: str = Header(default="default"),
) -> AuthPrincipal:
    token = resolve_request_token(authorization, x_session_token)
    return revalidate_task_monitor_principal(
        api_key_store,
        token,
        x_workspace_id,
    )
