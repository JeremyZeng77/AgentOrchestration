import pytest

from src.sdk.agent import BaseAgent


class DummyAgent(BaseAgent):
    async def setup(self) -> None:
        return None

    async def handle_task(self, task):
        return task

    async def cleanup(self) -> None:
        return None


def test_set_metadata_rejects_empty_keys():
    agent = DummyAgent(agent_id="agent-1", name="dummy")

    with pytest.raises(ValueError, match="non-empty string"):
        agent.set_metadata("", "value")

    with pytest.raises(ValueError, match="non-empty string"):
        agent.set_metadata("   ", "value")


def test_set_metadata_rejects_non_string_keys():
    agent = DummyAgent(agent_id="agent-1", name="dummy")

    with pytest.raises(TypeError, match="must be a string"):
        agent.set_metadata(None, "value")  # type: ignore[arg-type]


def test_set_metadata_accepts_non_empty_keys():
    agent = DummyAgent(agent_id="agent-1", name="dummy")

    agent.set_metadata("trace_id", "abc123")

    assert agent.get_metadata("trace_id") == "abc123"
