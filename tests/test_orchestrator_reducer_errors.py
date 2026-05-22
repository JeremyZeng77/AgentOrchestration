from src.agent import AgentStatus
from src.orchestrator.engine import OrchestrationEngine


def test_reducer_rejects_stale_revision_without_mutating_status():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker-1", "worker.processor")

    assert engine._commit_agent_status(
        agent_id,
        AgentStatus.PENDING,
        AgentStatus.RUNNING,
        task_id="task-1",
        attempt=0,
        expected_revision=0,
    )

    assert not engine._commit_agent_status(
        agent_id,
        AgentStatus.PENDING,
        AgentStatus.PAUSED,
        task_id="task-1",
        attempt=1,
        expected_revision=0,
    )

    agent = engine.registry.get(agent_id)
    assert agent["status"] == AgentStatus.RUNNING.value
    assert engine._state_revisions[agent_id] == 1
    assert engine.get_reducer_errors()[-1] == {
        "reason": "stale_revision",
        "agent_id": agent_id,
        "task_id": "task-1",
        "current_status": AgentStatus.RUNNING.value,
        "attempted_status": AgentStatus.PAUSED.value,
        "expected_status": AgentStatus.PENDING.value,
        "revision": 1,
        "expected_revision": 0,
        "attempt": 1,
    }


def test_reducer_error_store_is_separate_from_agent_metrics():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker-1", "worker.processor")

    assert not engine._commit_agent_status(
        agent_id,
        AgentStatus.RUNNING,
        AgentStatus.PAUSED,
        task_id="task-secret-should-not-include-payload",
        attempt=0,
    )

    agent = engine.registry.get(agent_id)
    assert agent["status"] == AgentStatus.PENDING.value
    assert agent["metrics"] == {"tasks_completed": 0, "errors": 0, "uptime": 0}

    errors = engine.get_reducer_errors()
    assert len(errors) == 1
    assert errors[0]["reason"] == "invalid_lifecycle_transition"
    assert errors[0]["current_status"] == AgentStatus.PENDING.value
    assert set(errors[0]) == {
        "reason",
        "agent_id",
        "task_id",
        "current_status",
        "attempted_status",
        "expected_status",
        "revision",
        "expected_revision",
        "attempt",
    }


def test_missing_agent_transition_records_diagnostic_without_commit():
    engine = OrchestrationEngine()

    assert not engine._commit_agent_status(
        "missing-agent",
        AgentStatus.PENDING,
        AgentStatus.RUNNING,
        task_id="task-1",
    )

    assert engine.registry.count() == 0
    assert engine.get_reducer_errors()[-1]["reason"] == "agent_missing"
    assert engine.get_reducer_errors()[-1]["current_status"] is None
