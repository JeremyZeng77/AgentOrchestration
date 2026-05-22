from datetime import datetime, timedelta, timezone

from src.common.artifacts import (
    ArtifactMetadataStore,
    LifecycleTransitionScheduler,
    StorageTransition,
)


def test_lifecycle_sync_records_storage_class_transition():
    store = ArtifactMetadataStore()
    store.add_artifact("artifact-a", storage_class="standard")
    transitioned_at = datetime(2026, 5, 22, tzinfo=timezone.utc)

    result = store.sync_lifecycle_transitions(
        [
            StorageTransition(
                artifact_id="artifact-a",
                storage_class="glacier",
                transitioned_at=transitioned_at,
            ),
            StorageTransition(
                artifact_id="missing",
                storage_class="deep_archive",
                transitioned_at=transitioned_at,
            ),
        ]
    )

    metadata = store.get("artifact-a")
    assert result.updated == 1
    assert result.missing == 1
    assert metadata is not None
    assert metadata.storage_class == "GLACIER"
    assert metadata.previous_storage_class == "STANDARD"
    assert metadata.last_storage_transition_at == transitioned_at
    assert metadata.transition_history[0].storage_class == "GLACIER"


def test_report_warns_for_slow_storage_classes():
    store = ArtifactMetadataStore()
    store.add_artifact("hot", storage_class="STANDARD")
    store.add_artifact("cold", storage_class="DEEP_ARCHIVE")

    rows = {row.artifact_id: row for row in store.report()}

    assert rows["hot"].retrieval_warning is None
    assert "hours" in rows["cold"].retrieval_warning
    assert rows["cold"].storage_class == "DEEP_ARCHIVE"


def test_lifecycle_scheduler_runs_only_when_due():
    store = ArtifactMetadataStore()
    store.add_artifact("artifact-a")
    now = datetime(2026, 5, 22, tzinfo=timezone.utc)
    calls = []

    def clock():
        return now + timedelta(minutes=10 * len(calls))

    def source():
        calls.append("called")
        return [
            StorageTransition(
                artifact_id="artifact-a",
                storage_class="INFREQUENT_ACCESS",
            )
        ]

    scheduler = LifecycleTransitionScheduler(
        store=store,
        transition_source=source,
        interval=timedelta(hours=1),
        clock=clock,
    )

    first = scheduler.run_if_due()
    second = scheduler.run_if_due()

    assert first is not None
    assert first.updated == 1
    assert second is None
    assert calls == ["called"]
    assert store.report()[0].storage_class == "INFREQUENT_ACCESS"
