import importlib.util
from pathlib import Path


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "src" / "agent" / "registry.py"
REGISTRY_SPEC = importlib.util.spec_from_file_location("tenant_registry", REGISTRY_PATH)
registry_module = importlib.util.module_from_spec(REGISTRY_SPEC)
assert REGISTRY_SPEC is not None and REGISTRY_SPEC.loader is not None
REGISTRY_SPEC.loader.exec_module(registry_module)

AgentRegistry = registry_module.AgentRegistry
AgentStatus = registry_module.AgentStatus


class TestAgentRegistryTenantScope:
    def setup_method(self):
        self.registry = AgentRegistry()

    def test_list_hides_tenant_scoped_entries_without_tenant_context(self):
        self.registry.register("global-worker", "worker.processor")
        self.registry.register("tenant-a-worker", "worker.processor", {"tenant_id": "tenant-a"})
        self.registry.register("tenant-b-worker", "worker.processor", {"tenant_id": "tenant-b"})

        public_workers = self.registry.list(group="worker")
        tenant_a_workers = self.registry.list(group="worker", tenant_id="tenant-a")

        assert [agent["name"] for agent in public_workers] == ["global-worker"]
        assert [agent["name"] for agent in tenant_a_workers] == ["global-worker", "tenant-a-worker"]

    def test_resolve_requires_tenant_when_only_scoped_agents_exist(self):
        self.registry.register("tenant-a-worker", "worker.processor", {"tenant_id": "tenant-a"})
        self.registry.register("tenant-b-worker", "worker.processor", {"tenant_id": "tenant-b"})

        unresolved = self.registry.resolve("worker.processor")
        resolved = self.registry.resolve("worker.processor", tenant_id="tenant-b")

        assert unresolved == []
        assert [agent["name"] for agent in resolved] == ["tenant-b-worker"]
        assert self.registry.get_audit_log()[-1]["decision"] == "resolved"

    def test_register_invalidates_cached_tenant_resolution(self):
        self.registry.register("tenant-a-worker-1", "worker.processor", {"tenant_id": "tenant-a"})

        first = self.registry.resolve("worker.processor", tenant_id="tenant-a")
        self.registry.register("tenant-a-worker-2", "worker.processor", {"tenant_id": "tenant-a"})
        second = self.registry.resolve("worker.processor", tenant_id="tenant-a")

        assert [agent["name"] for agent in first] == ["tenant-a-worker-1"]
        assert [agent["name"] for agent in second] == ["tenant-a-worker-1", "tenant-a-worker-2"]
        assert any(entry["decision"] == "cache_invalidated" for entry in self.registry.get_audit_log())
