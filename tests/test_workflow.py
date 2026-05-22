import importlib.util
from pathlib import Path


WORKFLOW_PATH = (
    Path(__file__).resolve().parents[1]
    / "src/orchestrator/workflow.py"
)
SPEC = importlib.util.spec_from_file_location("workflow_module", WORKFLOW_PATH)
workflow_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(workflow_module)

StepStatus = workflow_module.StepStatus
WorkflowManager = workflow_module.WorkflowManager
WorkflowStep = workflow_module.WorkflowStep


def test_workflow_rejects_condition_lifecycle_side_effects():
    manager = WorkflowManager()
    workflow = manager.create_workflow("guarded")

    def noop():
        return "ok"

    innocent_step = WorkflowStep("innocent", noop)

    def mutating_condition():
        innocent_step.status = StepStatus.COMPLETED
        return True

    guarded_step = WorkflowStep(
        "guarded",
        noop,
        condition=mutating_condition,
    )
    workflow.add_step(guarded_step).add_step(innocent_step)

    assert manager.execute_workflow(workflow.id) is False
    assert workflow.status == StepStatus.FAILED
    assert guarded_step.status == StepStatus.FAILED
    assert innocent_step.status == StepStatus.PENDING
    assert guarded_step.error == (
        "condition attempted workflow lifecycle side effects"
    )
    assert workflow.audit_records[-1]["decision"] == "rejected"
    assert workflow.audit_records[-1]["reason"] == guarded_step.error


def test_workflow_skips_step_when_condition_is_false():
    manager = WorkflowManager()
    workflow = manager.create_workflow("conditional")
    calls = []

    skipped_step = WorkflowStep(
        "skipped",
        lambda: calls.append("skipped"),
        condition=lambda: False,
    )
    running_step = WorkflowStep("running", lambda: calls.append("running"))
    workflow.add_step(skipped_step).add_step(running_step)

    assert manager.execute_workflow(workflow.id) is True
    assert skipped_step.status == StepStatus.SKIPPED
    assert running_step.status == StepStatus.COMPLETED
    assert calls == ["running"]
    assert workflow.audit_records[-1]["decision"] == "skipped"


def test_workflow_rejects_non_boolean_condition_result():
    manager = WorkflowManager()
    workflow = manager.create_workflow("invalid-condition")
    step = WorkflowStep(
        "bad-condition",
        lambda: "should not run",
        condition=lambda: "yes",
    )
    workflow.add_step(step)

    assert manager.execute_workflow(workflow.id) is False
    assert workflow.status == StepStatus.FAILED
    assert step.status == StepStatus.FAILED
    assert step.result is None
    assert step.error == "condition must return bool"
    assert workflow.audit_records[-1]["decision"] == "rejected"
