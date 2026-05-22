"""Agent Registry — Manages agent lifecycle and metadata."""

import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class AgentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"
    TERMINATED = "terminated"


class HandlerCompatibilityError(ValueError):
    """Raised when a handler upgrade violates registry compatibility policy."""


class AgentRegistry:
    def __init__(self, storage_backend: str = "memory"):
        self.storage_backend = storage_backend
        self._agents: Dict[str, Dict[str, Any]] = {}
        self._index: Dict[str, List[str]] = {}
        self._resolution_cache: Dict[Tuple[str, Optional[str]], str] = {}
        self._audit_events: List[Dict[str, Any]] = []

    def register(
        self,
        name: str,
        agent_type: str,
        config: Optional[Dict] = None,
    ) -> str:
        config = dict(config or {})
        handler_version = self._normalize_version(
            config.get("handler_version", "1.0.0")
        )
        allow_major_upgrade = bool(
            config.get("allow_major_version_upgrade", False)
        )
        self._validate_registration(
            name,
            agent_type,
            handler_version,
            allow_major_upgrade,
        )

        agent_id = str(uuid.uuid4())
        timestamp = time.time()
        self._agents[agent_id] = {
            "id": agent_id,
            "name": name,
            "type": agent_type,
            "status": AgentStatus.PENDING.value,
            "config": config or {},
            "created_at": timestamp,
            "updated_at": timestamp,
            "version": handler_version,
            "metrics": {"tasks_completed": 0, "errors": 0, "uptime": 0},
        }
        group = agent_type.split(".")[0]
        if group not in self._index:
            self._index[group] = []
        self._index[group].append(agent_id)
        self._invalidate_resolution_cache(agent_type)
        return agent_id

    def get(self, agent_id: str) -> Optional[Dict[str, Any]]:
        return self._agents.get(agent_id)

    def list(
        self,
        status: Optional[AgentStatus] = None,
        group: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        agents = self._agents.values()
        if status:
            agents = [a for a in agents if a["status"] == status.value]
        if group:
            agent_ids = self._index.get(group, [])
            agents = [a for a in agents if a["id"] in agent_ids]
        return list(agents)

    def resolve(
        self,
        agent_type: str,
        handler_version: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        required_version = (
            self._normalize_version(handler_version)
            if handler_version
            else None
        )
        cache_key = (agent_type, required_version)
        cached_agent_id = self._resolution_cache.get(cache_key)
        if cached_agent_id:
            cached_agent = self._agents.get(cached_agent_id)
            if cached_agent and self._is_resolvable(cached_agent):
                return cached_agent
            self._resolution_cache.pop(cache_key, None)

        candidates = [
            agent for agent in self._agents.values()
            if agent["type"] == agent_type and self._is_resolvable(agent)
        ]
        if required_version:
            candidates = [
                agent for agent in candidates
                if self._is_compatible(agent["version"], required_version)
            ]

        if not candidates:
            self._record_audit(
                "handler_resolution_deferred",
                agent_type,
                "no_compatible_handler",
                requested_version=required_version,
            )
            return None

        selected = max(
            candidates,
            key=lambda agent: self._version_tuple(agent["version"]),
        )
        self._resolution_cache[cache_key] = selected["id"]
        return selected

    def update_status(self, agent_id: str, status: AgentStatus) -> bool:
        if agent_id not in self._agents:
            return False
        self._agents[agent_id]["status"] = status.value
        self._agents[agent_id]["updated_at"] = time.time()
        self._invalidate_resolution_cache(self._agents[agent_id]["type"])
        return True

    def delete(self, agent_id: str) -> bool:
        if agent_id not in self._agents:
            return False
        agent = self._agents.pop(agent_id)
        group = agent["type"].split(".")[0]
        if group in self._index and agent_id in self._index[group]:
            self._index[group].remove(agent_id)
        self._invalidate_resolution_cache(agent["type"])
        return True

    def count(self) -> int:
        return len(self._agents)

    def get_audit_events(self) -> List[Dict[str, Any]]:
        return list(self._audit_events)

    def _validate_registration(
        self,
        name: str,
        agent_type: str,
        handler_version: str,
        allow_major_upgrade: bool,
    ) -> None:
        matching_handlers = [
            agent for agent in self._agents.values()
            if agent["name"] == name
            and agent["type"] == agent_type
            and agent["status"] not in {
                AgentStatus.STOPPED.value,
                AgentStatus.TERMINATED.value,
            }
        ]
        if not matching_handlers:
            return

        newest = max(
            matching_handlers,
            key=lambda agent: self._version_tuple(agent["version"]),
        )
        newest_version = newest["version"]
        if handler_version == newest_version:
            self._reject_registration(
                agent_type,
                handler_version,
                "duplicate_handler_version",
            )
        if (
            self._version_tuple(handler_version)
            < self._version_tuple(newest_version)
        ):
            self._reject_registration(
                agent_type,
                handler_version,
                "stale_handler_version",
            )
        if (
            self._version_tuple(handler_version)[0]
            != self._version_tuple(newest_version)[0]
            and not allow_major_upgrade
        ):
            self._reject_registration(
                agent_type,
                handler_version,
                "major_version_upgrade_requires_policy",
            )

    def _reject_registration(
        self,
        agent_type: str,
        handler_version: str,
        reason: str,
    ) -> None:
        self._record_audit(
            "handler_registration_rejected",
            agent_type,
            reason,
            requested_version=handler_version,
        )
        raise HandlerCompatibilityError(reason)

    def _normalize_version(self, version: Any) -> str:
        if not isinstance(version, str) or not version.strip():
            raise HandlerCompatibilityError(
                "handler_version must be a non-empty string"
            )
        parts = version.strip().split(".")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            raise HandlerCompatibilityError(
                "handler_version must use MAJOR.MINOR.PATCH"
            )
        return ".".join(str(int(part)) for part in parts)

    def _version_tuple(self, version: str) -> Tuple[int, int, int]:
        major, minor, patch = version.split(".")
        return int(major), int(minor), int(patch)

    def _is_compatible(
        self,
        candidate_version: str,
        required_version: str,
    ) -> bool:
        candidate = self._version_tuple(candidate_version)
        required = self._version_tuple(required_version)
        return candidate[0] == required[0] and candidate >= required

    def _is_resolvable(self, agent: Dict[str, Any]) -> bool:
        return agent["status"] not in {
            AgentStatus.FAILED.value,
            AgentStatus.STOPPED.value,
            AgentStatus.TERMINATED.value,
        }

    def _invalidate_resolution_cache(self, agent_type: str) -> None:
        for cache_key in list(self._resolution_cache):
            if cache_key[0] == agent_type:
                self._resolution_cache.pop(cache_key, None)

    def _record_audit(
        self,
        event: str,
        agent_type: str,
        reason: str,
        requested_version: Optional[str] = None,
    ) -> None:
        self._audit_events.append(
            {
                "event": event,
                "agent_type": agent_type,
                "reason": reason,
                "requested_version": requested_version,
                "timestamp": time.time(),
            }
        )

# 2019-01-29T11:24:49 update

# 2019-04-09T13:38:38 update

# 2019-04-11T11:24:12 update

# 2019-06-26T17:03:48 update

# 2019-07-03T14:55:48 update

# 2019-07-18T18:18:47 update

# 2019-11-05T11:27:19 update

# 2019-11-20T11:35:05 update

# 2019-11-23T15:28:54 update

# 2020-03-13T09:23:07 update

# 2020-03-30T19:31:18 update

# 2020-04-22T15:03:30 update

# 2020-07-21T10:00:48 update

# 2020-09-10T09:02:08 update

# 2020-09-10T13:39:12 update

# 2020-09-22T16:27:52 update

# 2020-10-15T10:33:14 update

# 2021-05-13T11:15:56 update

# 2021-07-07T14:57:13 update

# 2021-07-13T15:15:19 update

# 2021-07-27T10:18:16 update

# 2022-03-11T15:24:11 update

# 2022-09-22T13:24:20 update

# 2022-11-01T12:20:40 update

# 2023-01-30T12:32:27 update

# 2023-03-10T09:43:50 update

# 2023-05-10T14:28:01 update

# 2023-05-11T20:04:46 update

# 2023-05-30T17:00:59 update

# 2023-07-13T17:54:32 update

# 2023-07-20T19:04:20 update

# 2023-07-31T17:00:02 update

# 2023-09-05T19:42:07 update

# 2024-01-02T10:29:47 update

# 2024-09-17T12:45:29 update

# 2024-09-17T11:51:01 update

# 2024-11-06T18:20:15 update

# 2025-01-12T15:13:14 update

# 2025-01-14T20:24:39 update

# 2025-03-26T20:21:27 update

# 2025-04-10T18:27:06 update

# 2025-06-19T20:34:58 update

# 2025-06-21T20:23:53 update

# 2025-06-24T20:30:30 update

# 2025-07-03T13:28:03 update

# 2025-07-24T17:42:21 update

# 2025-08-19T17:42:23 update

# 2025-08-21T11:06:52 update

# 2025-10-24T09:10:08 update

# 2025-12-18T19:34:38 update

# 2026-02-06T11:22:22 update

# 2026-02-13T15:42:04 update

# 2026-04-10T08:16:30 update

# 2026-04-29T18:16:11 update
