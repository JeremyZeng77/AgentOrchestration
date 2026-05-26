import asyncio
import importlib.util
from pathlib import Path

import pytest


EXECUTOR_PATH = Path(__file__).resolve().parents[1] / "src" / "agent" / "executor.py"
EXECUTOR_SPEC = importlib.util.spec_from_file_location("agent_executor_init", EXECUTOR_PATH)
executor_module = importlib.util.module_from_spec(EXECUTOR_SPEC)
assert EXECUTOR_SPEC is not None and EXECUTOR_SPEC.loader is not None
EXECUTOR_SPEC.loader.exec_module(executor_module)

AgentExecutor = executor_module.AgentExecutor


def test_agent_executor_requires_positive_integer_max_concurrent():
    with pytest.raises(ValueError, match="max_concurrent must be a positive integer"):
        AgentExecutor(0)

    with pytest.raises(ValueError, match="max_concurrent must be a positive integer"):
        AgentExecutor(-1)

    with pytest.raises(ValueError, match="max_concurrent must be a positive integer"):
        AgentExecutor(True)


def test_agent_executor_accepts_positive_integer_max_concurrent():
    executor = AgentExecutor(3)

    assert executor.max_concurrent == 3
    assert isinstance(executor._semaphore, asyncio.Semaphore)
