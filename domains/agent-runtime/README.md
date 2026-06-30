# Agent Runtime

Owns Hermes runtime homes, SHINRAI toolsets, read tools, memory behavior, and
agent orchestration policy.

## Current Entry Points

- `runtime` -> `projects/shinrai/agents/runtime`
- `tools` -> `projects/shinrai/agents/shinrai`
- `read-tools` -> `projects/shinrai/agents/shinrai_read`
- `hermes-vendor` -> `projects/shinrai/agents/hermes`

## Responsibilities

- Keep one runtime home per tenant/product boundary.
- Keep write tools mint-only; landing remains Core BE approval execution.
- Keep model gateway URL and model alias configurable per runtime.
- Treat vendored Hermes as a vendor boundary; extend through SHINRAI overlay.

## Required Proof

- Runtime home generation check after config changes.
- Runtime `/health` and authenticated run smoke when deployed.
- Tool allow-list review for any new toolset.
