import subprocess
import importlib.util
from pathlib import Path


RUNTIME_PATH = Path(__file__).resolve().parents[1] / "src" / "agent" / "runtime.py"
RUNTIME_SPEC = importlib.util.spec_from_file_location("agent_runtime", RUNTIME_PATH)
runtime_module = importlib.util.module_from_spec(RUNTIME_SPEC)
assert RUNTIME_SPEC is not None and RUNTIME_SPEC.loader is not None
RUNTIME_SPEC.loader.exec_module(runtime_module)

AgentRuntime = runtime_module.AgentRuntime
RuntimeState = runtime_module.RuntimeState


class DummyProcess:
    pid = 1234

    def poll(self):
        return None


def test_start_rejects_reserved_env_overrides(monkeypatch):
    runtime = AgentRuntime()
    popen_called = False

    def fake_popen(*args, **kwargs):
        nonlocal popen_called
        popen_called = True
        return DummyProcess()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started = runtime.start(
        "agent-123",
        ["python", "-c", "print('ok')"],
        env={"AO_AGENT_ID": "spoofed"},
    )

    assert started is False
    assert popen_called is False
    assert runtime.get_state("agent-123") == RuntimeState.CRASHED


def test_start_sets_runtime_owned_agent_id(monkeypatch):
    runtime = AgentRuntime()
    captured = {}

    def fake_popen(command, env=None, stdout=None, stderr=None):
        captured["command"] = command
        captured["env"] = env
        return DummyProcess()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started = runtime.start(
        "agent-456",
        ["python", "-c", "print('ok')"],
        env={"CUSTOM_FLAG": "enabled"},
    )

    assert started is True
    assert captured["command"] == ["python", "-c", "print('ok')"]
    assert captured["env"]["AO_AGENT_ID"] == "agent-456"
    assert captured["env"]["CUSTOM_FLAG"] == "enabled"
