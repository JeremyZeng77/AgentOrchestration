from pathlib import Path

import yaml

from scripts.validate_sidecar_compose import validate_sidecars


def test_repo_sidecars_are_read_only_with_tmpfs():
    compose_path = Path("infra/docker-compose.yml")
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))

    assert validate_sidecars(compose) == []


def test_validator_rejects_sidecar_without_read_only():
    compose = {
        "services": {
            "metrics": {
                "image": "prom/prometheus:v2.53.1",
                "labels": {"ao.sidecar": "true"},
                "tmpfs": ["/prometheus"],
            }
        }
    }

    assert validate_sidecars(compose) == [
        "metrics: sidecar must set read_only: true"
    ]


def test_validator_rejects_sidecar_without_tmpfs():
    compose = {
        "services": {
            "redis": {
                "image": "redis:7.2-alpine",
                "labels": {"ao.sidecar": "true"},
                "read_only": True,
            }
        }
    }

    assert validate_sidecars(compose) == [
        "redis: sidecar must define tmpfs writable paths"
    ]
