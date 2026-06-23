# SHINRAI AI Appliance Profiles
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This directory is the implementation target for client-site AI appliance
packaging. The design of record is
`docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`.

## Contract

The appliance serves local model APIs for the SHINRAI product server. User
devices do not call this layer directly.

```text
core-be / gbrain -> AI Gateway -> serving backend -> VRAM or unified memory
```

Required gateway routes:

- `GET /health`
- `GET /v1/models`
- `POST /v1/chat/completions`
- `POST /v1/embeddings`
- `POST /v1/rerank`
- `GET /shinrai/capacity`
- `GET /shinrai/metrics`

## Target Profiles

```text
profiles/nvidia-discrete.yml
profiles/nvidia-unified.yml
profiles/amd-unified.yml
profiles/apple-metal.yml
profiles/cpu-dev.yml
```

The first production target is NVIDIA discrete VRAM. The next target is
NVIDIA/AMD unified-memory appliance hardware. Apple Silicon remains optional.

## Capacity Gate

Every profile must refuse unsafe boot before product traffic starts.

The capacity check must account for:

- model weights,
- context length,
- concurrent slots,
- KV cache dtype,
- fast-lane residency,
- embed/rerank residency,
- ASR device,
- product and OS memory reserve,
- backend-specific fragmentation/allocator headroom.

Unsafe configurations should fail with a concrete remediation such as reducing
context, reducing slots, disabling fast lane, moving ASR to CPU, or changing the
serving backend.

## Serving Backend Policy

- `llama.cpp`: baseline and edge/simple profile.
- `vLLM`: eval target for high-concurrency NVIDIA/AMD deployments.
- `TensorRT-LLM`: fixed NVIDIA enterprise profile after model conversion and
  SHINRAI eval gates.
- TurboQuant-style KV compression: eval-only until SHINRAI quality gates pass
  and licensing is clean.

## Fugu-Style Orchestration Target

Sakana Fugu / Fugu Ultra validates the product shape SHINRAI should use on-prem:
one model-like API in front of a coordinated pool. SHINRAI must implement that
with local open models only.

The appliance gateway should eventually expose:

```text
POST /v1/chat/completions       # OpenAI-compatible surface
GET  /shinrai/orchestration     # available lanes, roles, budgets, eval status
GET  /shinrai/capacity          # current safe admission state
```

Initial lanes:

- `default`: one bounded model call or existing fast-lane utility call.
- `ultra`: planner -> worker(s) -> verifier -> synthesizer, with strict token,
  turn, time, and capacity budgets.

Promotion rules:

- no cloud model dependency,
- no tenant data egress,
- no model-pool member without commercial on-prem license clearance,
- no route promoted without JA/EN, citation, moat, memory, and latency evals,
- no FE/product coupling to individual model names.

## User Client Policy

The user client is browser/PWA/desktop shell only. It never receives model API
keys or model weights. Core remains the approval, tenancy, memory, and audit
boundary.
