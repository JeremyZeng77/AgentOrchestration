from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "src" / "orchestrator" / "workflow.py"
SPEC = spec_from_file_location("workflow_under_test", WORKFLOW_PATH)
workflow_module = module_from_spec(SPEC)
SPEC.loader.exec_module(workflow_module)

StepStatus = workflow_module.StepStatus
WorkflowManager = workflow_module.WorkflowManager
WorkflowStep = workflow_module.WorkflowStep


class TestWorkflowManager:
    def setup_method(self):
        self.manager = WorkflowManager()

    def test_execute_workflow_runs_steps_in_order(self):
        calls = []
        workflow = self.manager.create_workflow("happy path")
        workflow.add_step(WorkflowStep("first", lambda: calls.append("first")))
        workflow.add_step(WorkflowStep("second", lambda: calls.append("second")))

        assert self.manager.execute_workflow(workflow.id)
        assert calls == ["first", "second"]
        assert workflow.status == StepStatus.COMPLETED
        assert [step.status for step in workflow.steps] == [
            StepStatus.COMPLETED,
            StepStatus.COMPLETED,
        ]

    def test_failure_skips_downstream_and_compensates_completed_steps(self):
        calls = []
        workflow = self.manager.create_workflow("rollback")
        workflow.add_step(
            WorkflowStep(
                "reserve",
                lambda: "reservation-id",
                compensation=lambda result: calls.append(f"undo:{result}"),
            )
        )
        workflow.add_step(WorkflowStep("charge", lambda: (_ for _ in ()).throw(ValueError("boom"))))
        workflow.add_step(WorkflowStep("notify", lambda: calls.append("notify")))

        assert not self.manager.execute_workflow(workflow.id)
        assert calls == ["undo:reservation-id"]
        assert workflow.status == StepStatus.FAILED
        assert workflow.steps[0].status == StepStatus.COMPENSATED
        assert workflow.steps[1].status == StepStatus.FAILED
        assert workflow.steps[2].status == StepStatus.SKIPPED

    def test_compensation_failure_blocks_downstream_and_is_reported(self):
        calls = []
        workflow = self.manager.create_workflow("partial rollback")

        def fail_compensation(result):
            calls.append(f"undo:{result}")
            raise RuntimeError("rollback store unavailable")

        workflow.add_step(
            WorkflowStep("reserve", lambda: "reservation-id", compensation=fail_compensation)
        )
        workflow.add_step(WorkflowStep("charge", lambda: (_ for _ in ()).throw(ValueError("boom"))))
        workflow.add_step(WorkflowStep("notify", lambda: calls.append("notify")))

        assert not self.manager.execute_workflow(workflow.id)
        assert calls == ["undo:reservation-id"]
        assert workflow.status == StepStatus.FAILED
        assert "compensation failed: rollback store unavailable" == workflow.error
        assert workflow.steps[0].status == StepStatus.COMPENSATION_FAILED
        assert workflow.steps[1].status == StepStatus.FAILED
        assert workflow.steps[2].status == StepStatus.SKIPPED
