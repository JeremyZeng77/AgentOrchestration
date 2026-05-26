from src.sdk.client import OrchestratorClient


class TestOrchestratorClientRegisterAgentNames:
    def test_register_agent_rejects_blank_name_before_post(self):
        client = OrchestratorClient()
        called = False

        def fake_request(method, path, data=None):
            nonlocal called
            called = True
            return {"ok": True}

        client._request = fake_request

        for invalid_name in ("", "   ", "\n\t"):
            try:
                client.register_agent(invalid_name, "worker", {})
            except ValueError as exc:
                assert "name" in str(exc)
            else:
                raise AssertionError("register_agent should reject blank names")

        assert called is False

    def test_register_agent_trims_name_before_payload(self):
        client = OrchestratorClient()
        calls = []

        def fake_request(method, path, data=None):
            calls.append((method, path, data))
            return {"ok": True}

        client._request = fake_request

        result = client.register_agent("  demo-agent  ", "worker", {})

        assert result == {"ok": True}
        assert calls == [
            (
                "POST",
                "/agents",
                {
                    "name": "demo-agent",
                    "agent_type": "worker",
                    "config": {},
                },
            )
        ]
