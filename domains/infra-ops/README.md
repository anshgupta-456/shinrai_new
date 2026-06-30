# Infra And Ops

Owns Docker compose, deploy scripts, tunnels, backups, restore drills, and
workstation/client-site operating scripts.

## Current Entry Points

- `deploy` -> `deploy`
- `ops` -> `ops`

## Responsibilities

- Preserve the CPU/product plane and AI appliance plane boundary.
- Keep deploy scripts idempotent and rollback-friendly.
- Never trample the live WS checkout when it has unrelated uncommitted work.
- Keep backups and restore drills as release gates for destructive work.

## Required Proof

- `docker compose config` for changed compose files.
- Product smoke after deploy.
- Explicit rollback path for infra changes.
