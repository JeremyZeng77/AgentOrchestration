import pytest

from src.orchestrator.workflow import (
    StepStatus,
    Workflow,
    WorkflowStep,
    WorkflowValidationError,
)


def noop():
    return "ok"


def test_rejects_sensitive_inputs_without_explicit_declaration():
    workflow = Workflow("deploy")
    step = WorkflowStep(
        "publish",
        noop,
        input_schema={
            "image_tag": {"type": "string"},
            "api_token": {"type": "string"},
        },
    )

    with pytest.raises(WorkflowValidationError) as exc:
        workflow.add_step(step)

    assert "api_token" in str(exc.value)
    assert workflow.steps == []
    assert workflow.status == StepStatus.PENDING
    assert workflow.audit_records[-1] == {
        "decision": "reject_step",
        "reason": "undeclared_sensitive_inputs",
        "workflow_id": workflow.id,
        "workflow_status": "pending",
        "step_name": "publish",
        "fields": ["api_token"],
    }


def test_accepts_sensitive_inputs_with_explicit_declaration():
    workflow = Workflow("deploy")
    step = WorkflowStep(
        "publish",
        noop,
        input_schema={
            "api_token": {"type": "string"},
            "region": {"type": "string"},
        },
        sensitive_inputs={"api_token"},
    )

    workflow.add_step(step)

    assert workflow.steps == [step]
    assert workflow.audit_records == []


def test_rejects_schema_marked_sensitive_fields_while_running():
    workflow = Workflow("deploy")
    workflow.status = StepStatus.RUNNING
    step = WorkflowStep(
        "rotate",
        noop,
        input_schema={"credential": {"type": "string", "sensitive": True}},
        sensitive_inputs=[],
    )

    with pytest.raises(WorkflowValidationError):
        workflow.add_step(step)

    assert workflow.status == StepStatus.RUNNING
    assert workflow.steps == []
    assert workflow.audit_records[-1]["workflow_status"] == "running"
    assert workflow.audit_records[-1]["fields"] == ["credential"]
