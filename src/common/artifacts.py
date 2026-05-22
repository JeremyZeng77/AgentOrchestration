"""Artifact metadata helpers for storage lifecycle reporting."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional


STANDARD_STORAGE_CLASS = "STANDARD"
SLOW_STORAGE_CLASSES = {
    "INFREQUENT_ACCESS": "retrieval may be slower and more expensive",
    "GLACIER": "retrieval can take minutes to hours",
    "DEEP_ARCHIVE": "retrieval can take hours before data is available",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_storage_class(storage_class: str) -> str:
    if not isinstance(storage_class, str):
        raise TypeError("storage_class must be a string")

    normalized = storage_class.strip().upper()
    if not normalized:
        raise ValueError("storage_class must not be empty")

    return normalized


@dataclass(frozen=True)
class StorageTransition:
    """Observed object-storage lifecycle transition."""

    artifact_id: str
    storage_class: str
    transitioned_at: Optional[datetime] = None


@dataclass
class ArtifactMetadata:
    """Mutable metadata tracked for an artifact."""

    artifact_id: str
    storage_class: str = STANDARD_STORAGE_CLASS
    previous_storage_class: Optional[str] = None
    last_storage_transition_at: Optional[datetime] = None
    transition_history: List[StorageTransition] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.storage_class = _normalize_storage_class(self.storage_class)

    @property
    def retrieval_warning(self) -> Optional[str]:
        return SLOW_STORAGE_CLASSES.get(self.storage_class)


@dataclass(frozen=True)
class ArtifactReportRow:
    artifact_id: str
    storage_class: str
    previous_storage_class: Optional[str]
    last_storage_transition_at: Optional[datetime]
    retrieval_warning: Optional[str]


@dataclass(frozen=True)
class LifecycleSyncResult:
    updated: int
    unchanged: int
    missing: int


class ArtifactMetadataStore:
    """In-memory store for artifact lifecycle metadata."""

    def __init__(self) -> None:
        self._artifacts: Dict[str, ArtifactMetadata] = {}

    def add_artifact(
        self,
        artifact_id: str,
        storage_class: str = STANDARD_STORAGE_CLASS,
    ) -> ArtifactMetadata:
        self._validate_artifact_id(artifact_id)
        metadata = ArtifactMetadata(
            artifact_id=artifact_id,
            storage_class=storage_class,
        )
        self._artifacts[artifact_id] = metadata
        return metadata

    def get(self, artifact_id: str) -> Optional[ArtifactMetadata]:
        return self._artifacts.get(artifact_id)

    def record_storage_transition(
        self,
        artifact_id: str,
        storage_class: str,
        transitioned_at: Optional[datetime] = None,
    ) -> bool:
        metadata = self._artifacts.get(artifact_id)
        if metadata is None:
            return False

        normalized = _normalize_storage_class(storage_class)
        if metadata.storage_class == normalized:
            return False

        when = transitioned_at or _utc_now()
        transition = StorageTransition(
            artifact_id=artifact_id,
            storage_class=normalized,
            transitioned_at=when,
        )
        metadata.previous_storage_class = metadata.storage_class
        metadata.storage_class = normalized
        metadata.last_storage_transition_at = when
        metadata.transition_history.append(transition)
        return True

    def sync_lifecycle_transitions(
        self,
        transitions: Iterable[StorageTransition],
    ) -> LifecycleSyncResult:
        updated = 0
        unchanged = 0
        missing = 0

        for transition in transitions:
            metadata = self._artifacts.get(transition.artifact_id)
            if metadata is None:
                missing += 1
                continue

            changed = self.record_storage_transition(
                transition.artifact_id,
                transition.storage_class,
                transition.transitioned_at,
            )
            if changed:
                updated += 1
            else:
                unchanged += 1

        return LifecycleSyncResult(
            updated=updated,
            unchanged=unchanged,
            missing=missing,
        )

    def report(self) -> List[ArtifactReportRow]:
        rows: List[ArtifactReportRow] = []
        for metadata in sorted(
            self._artifacts.values(),
            key=lambda item: item.artifact_id,
        ):
            rows.append(
                ArtifactReportRow(
                    artifact_id=metadata.artifact_id,
                    storage_class=metadata.storage_class,
                    previous_storage_class=metadata.previous_storage_class,
                    last_storage_transition_at=(
                        metadata.last_storage_transition_at
                    ),
                    retrieval_warning=metadata.retrieval_warning,
                )
            )
        return rows

    @staticmethod
    def _validate_artifact_id(artifact_id: str) -> None:
        if not isinstance(artifact_id, str):
            raise TypeError("artifact_id must be a string")
        if not artifact_id.strip():
            raise ValueError("artifact_id must not be empty")


class LifecycleTransitionScheduler:
    """Runs artifact lifecycle sync when the configured interval is due."""

    def __init__(
        self,
        store: ArtifactMetadataStore,
        transition_source: Callable[[], Iterable[StorageTransition]],
        interval: timedelta,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if interval <= timedelta(0):
            raise ValueError("interval must be positive")

        self.store = store
        self.transition_source = transition_source
        self.interval = interval
        self.clock = clock
        self.last_run_at: Optional[datetime] = None

    def due(self) -> bool:
        now = self.clock()
        if self.last_run_at is None:
            return True
        return now - self.last_run_at >= self.interval

    def run_if_due(self) -> Optional[LifecycleSyncResult]:
        if not self.due():
            return None

        result = self.store.sync_lifecycle_transitions(
            self.transition_source()
        )
        self.last_run_at = self.clock()
        return result
