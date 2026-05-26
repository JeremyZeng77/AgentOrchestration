from src.sdk.client import OrchestratorClient


class TestOrchestratorClientRegisterAgent:
    def test_register_agent_maps_none_config_to_empty_object(self):
        client = OrchestratorClient()
        calls = []

        def fake_request(method, path, data=None):
            calls.append((method, path, data))
            return {"ok": True}

        client._request = fake_request

        result = client.register_agent("demo-agent", "worker", None)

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

    def test_register_agent_rejects_non_mapping_config(self):
        client = OrchestratorClient()
        called = False

        def fake_request(method, path, data=None):
            nonlocal called
            called = True
            return {"ok": True}

        client._request = fake_request

        for invalid_config in ("not-a-mapping", ["list"], 42):
            try:
                client.register_agent("demo-agent", "worker", invalid_config)
            except TypeError as exc:
                assert "config" in str(exc)
            else:
                raise AssertionError("register_agent should reject non-mapping config")

        assert called is False
