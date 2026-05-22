import asyncio
import time

from src.agent.executor import AgentExecutor


def test_execute_returns_id_before_handler_finishes():
    asyncio.run(_assert_execute_returns_id_before_handler_finishes())


async def _assert_execute_returns_id_before_handler_finishes():
    executor = AgentExecutor(max_concurrent=1)
    started = asyncio.Event()
    release = asyncio.Event()

    async def handler(agent_id, task):
        started.set()
        await release.wait()
        return "done"

    execution_id = await asyncio.wait_for(
        executor.execute("agent-1", {"id": "task-1"}, handler),
        timeout=0.1,
    )

    assert execution_id in executor._active_tasks
    assert executor.get_result(execution_id) is None

    await asyncio.wait_for(started.wait(), timeout=0.1)
    task_obj = executor._active_tasks[execution_id]
    release.set()

    await asyncio.wait_for(task_obj, timeout=0.1)
    result = executor.get_result(execution_id)
    assert result["execution_id"] == execution_id
    assert result["agent_id"] == "agent-1"
    assert result["task_id"] == "task-1"
    assert result["result"] == "done"


def test_background_execution_still_respects_max_concurrent():
    asyncio.run(_assert_background_execution_respects_max_concurrent())


async def _assert_background_execution_respects_max_concurrent():
    executor = AgentExecutor(max_concurrent=1)
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    second_started_at = None

    async def first_handler(agent_id, task):
        first_started.set()
        await release_first.wait()
        return "first"

    async def second_handler(agent_id, task):
        nonlocal second_started_at
        second_started_at = time.monotonic()
        return "second"

    first_id = await executor.execute(
        "agent-1", {"id": "first"}, first_handler
    )
    await asyncio.wait_for(first_started.wait(), timeout=0.1)

    queued_at = time.monotonic()
    second_id = await executor.execute(
        "agent-1", {"id": "second"}, second_handler
    )
    await asyncio.sleep(0.02)

    assert second_started_at is None
    assert first_id in executor._active_tasks
    assert second_id in executor._active_tasks

    first_task = executor._active_tasks[first_id]
    second_task = executor._active_tasks[second_id]
    release_first.set()
    await asyncio.wait_for(first_task, timeout=0.1)
    await asyncio.wait_for(second_task, timeout=0.1)

    assert second_started_at is not None
    assert second_started_at >= queued_at
    assert executor.get_result(first_id)["result"] == "first"
    assert executor.get_result(second_id)["result"] == "second"


def test_cancel_active_execution_records_cancelled_result():
    asyncio.run(_assert_cancel_active_execution_records_cancelled_result())


async def _assert_cancel_active_execution_records_cancelled_result():
    executor = AgentExecutor(max_concurrent=1)
    started = asyncio.Event()

    async def handler(agent_id, task):
        started.set()
        await asyncio.sleep(10)

    execution_id = await executor.execute("agent-1", {"id": "task-1"}, handler)
    await asyncio.wait_for(started.wait(), timeout=0.1)

    assert executor.cancel(execution_id)
    task_obj = executor._active_tasks[execution_id]
    await asyncio.gather(task_obj, return_exceptions=True)

    assert executor.get_result(execution_id) == {"error": "cancelled"}
    assert execution_id not in executor._active_tasks
