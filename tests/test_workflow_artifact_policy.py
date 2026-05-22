import pytest

from src.orchestrator.workflow import (
    StepStatus,
    Workflow,
    WorkflowStep,
    WorkflowValidationError,
)


def noop():
    return "ok"


def test_rejects_invalid_artifact_retention_before_registration():
    workflow = Workflow("cleanup")
    step = WorkflowStep(
        "archive",
        noop,
        artifact_policy={
            "retention_days": 0,
            "cleanup_schedule": "daily",
        },
    )

    with pytest.raises(WorkflowValidationError) as exc:
        workflow.add_step(step)

    assert "retention_days" in str(exc.value)
    assert workflow.steps == []
    assert workflow.status == StepStatus.PENDING
    assert workflow.audit_records[-1] == {
        "decision": "reject_step",
        "reason": "invalid_artifact_retention_policy",
        "workflow_id": workflow.id,
        "workflow_status": "pending",
        "step_name": "archive",
        "message": "artifact retention_days must be a positive integer",
    }


def test_accepts_valid_artifact_retention_policy():
    workflow = Workflow("cleanup")
    step = WorkflowStep(
        "archive",
        noop,
        artifact_policy={
            "retention_days": 30,
            "cleanup_schedule": "daily",
        },
    )

    workflow.add_step(step)

    assert workflow.steps == [step]
    assert workflow.audit_records == []


def test_rejects_invalid_cleanup_schedule_while_running():
    workflow = Workflow("cleanup")
    workflow.status = StepStatus.RUNNING
    step = WorkflowStep(
        "archive",
        noop,
        artifact_policy={
            "retention_days": 7,
            "cleanup_schedule": "soon",
        },
    )

    with pytest.raises(WorkflowValidationError):
        workflow.add_step(step)

    assert workflow.status == StepStatus.RUNNING
    assert workflow.steps == []
    assert workflow.audit_records[-1]["workflow_status"] == "running"
    assert workflow.audit_records[-1]["step_name"] == "archive"
