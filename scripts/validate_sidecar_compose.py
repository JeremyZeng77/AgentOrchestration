"""Validate Docker Compose sidecar hardening."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml


SIDECAR_LABEL = "ao.sidecar"


def _labels_as_dict(labels: Any) -> dict[str, str]:
    if labels is None:
        return {}
    if isinstance(labels, dict):
        return {str(key): str(value) for key, value in labels.items()}
    if isinstance(labels, list):
        parsed: dict[str, str] = {}
        for item in labels:
            key, separator, value = str(item).partition("=")
            parsed[key] = value if separator else "true"
        return parsed
    raise ValueError("service labels must be a mapping or list")


def validate_sidecars(compose_data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    services = compose_data.get("services", {})
    if not isinstance(services, dict):
        return ["compose file must define a services mapping"]

    for service_name, service in services.items():
        if not isinstance(service, dict):
            errors.append(
                f"{service_name}: service definition must be a mapping"
            )
            continue

        labels = _labels_as_dict(service.get("labels"))
        if labels.get(SIDECAR_LABEL) != "true":
            continue

        if service.get("read_only") is not True:
            errors.append(f"{service_name}: sidecar must set read_only: true")

        tmpfs = service.get("tmpfs")
        if not isinstance(tmpfs, list) or not tmpfs:
            errors.append(
                f"{service_name}: sidecar must define tmpfs writable paths"
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    compose_path = Path(args[0] if args else "infra/docker-compose.yml")
    with compose_path.open(encoding="utf-8") as handle:
        compose_data = yaml.safe_load(handle) or {}

    errors = validate_sidecars(compose_data)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    print(
        f"{compose_path}: sidecar hardening validation passed"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
