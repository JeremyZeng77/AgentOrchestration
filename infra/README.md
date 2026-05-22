# Docker Compose Runtime

`docker-compose.yml` runs the API with helper sidecars for Redis and metrics.
Sidecars are marked with the `ao.sidecar: "true"` label and must run with a
read-only root filesystem.

## Writable Paths

The only writable paths for sidecars are explicit tmpfs mounts:

- `redis`: `/data` and `/tmp`
- `metrics`: `/prometheus` and `/tmp`

Keeping sidecar roots read-only makes runtime changes auditable and prevents
accidental writes outside the documented scratch paths.

## Validation

Run the validator before changing compose services:

```bash
python scripts/validate_sidecar_compose.py infra/docker-compose.yml
```

The validator rejects any service labeled `ao.sidecar: "true"` unless it has
`read_only: true` and at least one explicit `tmpfs` writable path.

