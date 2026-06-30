# AI Appliance

Owns the local model-serving plane: AI gateway, model profiles, serving engines,
MCP/tool gateway integration, and capacity policy.

## Current Entry Points

- `llm-stack` -> `deploy/llm-stack`
- `appliance-packaging` -> `deploy/appliance`

## Responsibilities

- Keep product traffic behind one local OpenAI-compatible gateway.
- Expose model aliases instead of raw serving ports to product services.
- Maintain capacity gates for discrete VRAM and unified-memory appliances.
- Keep tenant data on-prem; never add cloud LLM, cloud ASR, cloud OCR, or cloud
  embedding dependencies.

## Required Proof

- Gateway `GET /health`.
- Gateway `GET /v1/models`.
- One short JA/EN chat smoke when model capacity is available.
- Capacity rejection drill before client-site rollout.
