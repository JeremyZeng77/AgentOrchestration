import asyncio
import importlib.util
from pathlib import Path


SCHEDULER_PATH = Path(__file__).resolve().parents[1] / "src" / "orchestrator" / "scheduler.py"
SCHEDULER_SPEC = importlib.util.spec_from_file_location("task_scheduler_runtime", SCHEDULER_PATH)
scheduler_module = importlib.util.module_from_spec(SCHEDULER_SPEC)
assert SCHEDULER_SPEC is not None and SCHEDULER_SPEC.loader is not None
SCHEDULER_SPEC.loader.exec_module(scheduler_module)

TaskScheduler = scheduler_module.TaskScheduler


class TestSchedulerRuntime:
    def setup_method(self):
        self.scheduler = TaskScheduler()

    def test_replayed_schedule_event_is_idempotent(self):
        first_id = self.scheduler.schedule(
            {"type": "run", "run_key": "job-1", "event_seq": 1},
            delay=0,
        )
        second_id = self.scheduler.schedule(
            {"type": "run", "run_key": "job-1", "event_seq": 1},
            delay=0,
        )

        assert second_id == first_id

        task = asyncio.run(self.scheduler.dequeue())
        assert task["run_key"] == "job-1"
        assert asyncio.run(self.scheduler.dequeue()) is None

    def test_stale_schedule_event_cannot_overwrite_newer_state(self):
        current_id = self.scheduler.schedule(
            {
                "type": "run",
                "run_key": "job-2",
                "event_seq": 2,
                "payload": {"version": "new"},
            },
            delay=0,
        )
        stale_id = self.scheduler.schedule(
            {
                "type": "run",
                "run_key": "job-2",
                "event_seq": 1,
                "payload": {"version": "old"},
            },
            delay=0,
        )

        assert stale_id == current_id

        task = asyncio.run(self.scheduler.dequeue())
        assert task["event_seq"] == 2
        assert task["payload"] == {"version": "new"}

    def test_completed_run_blocks_replayed_schedule(self):
        task_id = self.scheduler.schedule(
            {"type": "run", "run_key": "job-3", "event_seq": 7},
            delay=0,
        )

        task = asyncio.run(self.scheduler.dequeue())
        assert self.scheduler.complete(task["id"]) is True

        replay_id = self.scheduler.schedule(
            {"type": "run", "run_key": "job-3", "event_seq": 7},
            delay=0,
        )

        assert replay_id == task_id
        assert asyncio.run(self.scheduler.dequeue()) is None
