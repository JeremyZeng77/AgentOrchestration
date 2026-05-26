import asyncio
import importlib.util
from pathlib import Path


EXECUTOR_PATH = Path(__file__).resolve().parents[1] / "src" / "agent" / "executor.py"
EXECUTOR_SPEC = importlib.util.spec_from_file_location("agent_executor_async", EXECUTOR_PATH)
executor_module = importlib.util.module_from_spec(EXECUTOR_SPEC)
assert EXECUTOR_SPEC is not None and EXECUTOR_SPEC.loader is not None
EXECUTOR_SPEC.loader.exec_module(executor_module)

AgentExecutor = executor_module.AgentExecutor


def test_execute_returns_execution_id_before_handler_finishes():
    async def scenario():
        executor = AgentExecutor(max_concurrent=1)
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(agent_id, task):
            started.set()
            await release.wait()
            return {"ok": True, "task_id": task["id"]}

        execution_id = await executor.execute("agent-1", {"id": "task-1"}, handler)

        assert execution_id
        assert execution_id in executor._active_tasks
        assert executor.get_result(execution_id) is None

        await started.wait()
        release.set()
        await asyncio.gather(*executor._active_tasks.values())

        result = executor.get_result(execution_id)
        assert result["execution_id"] == execution_id
        assert result["task_id"] == "task-1"
        assert result["result"] == {"ok": True, "task_id": "task-1"}

    asyncio.run(scenario())


def test_execute_stores_handler_errors_after_returning_id():
    async def scenario():
        executor = AgentExecutor(max_concurrent=1)

        async def handler(agent_id, task):
            await asyncio.sleep(0)
            raise RuntimeError("boom")

        execution_id = await executor.execute("agent-2", {"id": "task-2"}, handler)

        await asyncio.gather(*executor._active_tasks.values(), return_exceptions=True)

        assert executor.get_result(execution_id) == {"error": "boom"}

    asyncio.run(scenario())
