# SHINRAI Client-Site Appliance Architecture
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Design of record for client distribution. Created 2026-06-23.

## Decision

SHINRAI ships as a client-site product with a local AI appliance and thin user
clients. The user computer runs the SHINRAI UI shell only. The client-site
server owns model memory, product state, RAG, approvals, audit, sync, and local
integrations.

This keeps the product on-prem while preserving an OpenAI-style developer
contract internally:

```text
user laptop / desktop / tablet
  browser, PWA, or desktop shell
          |
          | user session / SSO / device trust
          v
SHINRAI product server
  core-fe, core-be, GBrain, ingest, ASR gateway, approvals, audit
          |
          | service identity, mTLS or private service key
          v
local AI appliance
  model gateway -> llama.cpp / vLLM / TensorRT-LLM / ROCm backend
          |
          v
VRAM or unified CPU-GPU memory
```

The browser must never hold the raw model-serving key. It talks to Core. Core is
the only policy, tenancy, moat, and audit boundary.

## Goals

- Run SHINRAI inside a Japanese enterprise client site with no tenant data sent
  to cloud LLM, cloud ASR, cloud OCR, or cloud embedding services.
- Let many user computers share one local model appliance, exactly like cloud
  teams share an OpenAI endpoint, but the endpoint is owned by the client.
- Keep Corporate and Education product separation in Core and GBrain, not in
  browser conventions.
- Support NVIDIA discrete VRAM, NVIDIA/AMD unified-memory appliances, and an
  optional Apple Silicon edge profile without changing product code.
- Make serving engines swappable behind one AI Gateway contract.
- Fail closed when the appliance is unhealthy, out of capacity, mislicensed, or
  configured with an unsafe context/concurrency profile.

## Non-Goals

- Do not make every user computer download or serve the model.
- Do not expose the model server directly to browsers.
- Do not use unified memory as an excuse for unbounded context or concurrency.
- Do not bypass the HMAC approval moat for local-only deployments.
- Do not couple SHINRAI UI code to a specific inference backend.

## Current Repo Fit

The current WS stack now has the split we need:

- `deploy/product/docker-compose.yml` is the CPU/product plane for Core FE,
  Core BE, GBrain, ingest, ASR, approvals, audit, and sync/connectors.
- The AI appliance exposes one OpenAI-compatible gateway on `:8090/v1`.
- `core-be` calls the AI appliance by gateway endpoint and model alias:
  - `SHINRAI_GENIUS_URL`
  - `SHINRAI_GENIUS_MODEL`
  - `SHINRAI_FASTLANE_URL`
  - `SHINRAI_FASTLANE_MODEL`
  - `SHINRAI_AGENT_RUNTIME_URL_*`
- Hermes runtime homes are generated with both base URL and model alias, so a
  fast/basic runtime and a genius runtime can share the same gateway without
  hard-coding raw VRAM ports.
- `gbrain` calls embedding and rerank services by endpoint:
  - `SHINRAI_EMBED_URL`
  - `SHINRAI_RERANK_URL`
- `core-fe` already talks through `CORE_API_PROXY_TARGET`, not directly to
  model services.

The remaining distribution work is therefore appliance packaging, gateway
capacity/security hardening, and replacing GBrain's direct embed/rerank DNS with
gateway routes when those are stable. It is not a product rewrite.

### Current WS Implementation Snapshot

```text
AI / VRAM plane
  :8090/v1 AI gateway
      models: shinrai-genius, sarkaar-genius, sarkaar-basic, sarkaar-auto
      backs onto raw inference servers and MCP/RAG tools
  llm-embed / llm-rerank on llm-stack-net

CPU / product plane
  core-fe :3137
  core-be :3001
      SHINRAI_GENIUS_URL=http://host.docker.internal:8090/v1
      SHINRAI_GENIUS_MODEL=shinrai-genius
      SHINRAI_FASTLANE_URL=http://host.docker.internal:8090/v1
      SHINRAI_FASTLANE_MODEL=sarkaar-basic
  hermes runtimes :8801-:8804
      base_url=http://127.0.0.1:8090/v1
      default model=shinrai-genius or sarkaar-basic
  gbrain :8210
      namespace-gated knowledge store; embed/rerank remain model-plane calls
  ingest :8209, asr :8211, cloudflared ingress
```

## Client-Site Topology

### Reference Deployment

```text
client LAN / VPN / private DNS

  user devices
  - browser / PWA / desktop shell
  - no model keys
  - no model weights
  - no source-of-truth data store
        |
        | HTTPS to https://shinrai.local
        v
  reverse proxy / SSO front door
        |
        +--> core-fe :3137
        |
        +--> core-be :3001
              |
              +--> shinrai.db / product DB volume
              +--> GBrain :8210
              +--> ingest :8209
              +--> ASR sidecar
              +--> local connectors: IMAP, SMTP, CalDAV, Google OAuth if approved
              |
              +--> AI Gateway :8090 or :8443
                    |
                    +--> model-name routed chat endpoint
                    +--> embeddings endpoint
                    +--> rerank endpoint
                    +--> MCP/RAG tool gateway
                    +--> model metrics/capacity endpoint
```

### Network Rules

- User devices may reach `core-fe` and `core-be` through the client ingress.
- User devices must not reach raw model ports.
- Core and hermes runtimes may reach the AI Gateway.
- GBrain may reach the AI Gateway; during the transition it may also reach
  internal embed/rerank services on the model plane.
- The AI Gateway may reach serving containers.
- Serving containers bind to loopback or an internal network only.
- All private reads use `Cache-Control: no-store`.

## Hardware Profiles

### Profile A: NVIDIA Discrete VRAM

Use for predictable latency and known client-site performance.

Typical targets:

- RTX 6000 Ada / Blackwell workstation cards.
- L40S-class server.
- Multi-GPU server when a site needs high concurrency.

Serving defaults:

- Prefer model residency in VRAM.
- Use conservative KV quantization first.
- Use hard slot admission based on context length and KV cache budget.
- Keep embed/rerank resident if memory allows.
- Keep ASR on CPU unless GPU headroom is proven.

### Profile B: NVIDIA Unified-Memory Appliance

Use for DGX Spark / GB10-class hardware where CPU and GPU share a coherent
memory pool.

Relevant verified hardware facts from NVIDIA documentation:

- DGX Spark uses NVIDIA Grace Blackwell architecture with integrated GPU and
  CPU.
- It has 128 GB unified system memory.
- It is marketed for local models up to 200B parameters, with larger dual-system
  configurations.

SHINRAI policy:

- Unified memory is a capacity pool, not infinite VRAM.
- Startup must reserve OS, product, database, browser-render, and file-ingest
  headroom before model admission.
- Context and concurrency must be calculated before boot.
- If the predicted model + KV + sidecars exceed budget, refuse boot instead of
  swapping into unusable latency.

### Profile C: AMD Unified-Memory Appliance

Use for AMD Ryzen AI Max / future AMD APU workstation appliances where GPU can
consume a large unified LPDDR pool.

Relevant verified hardware facts from AMD documentation:

- Ryzen AI Max+ 395 supports up to 128 GB LPDDR5x system memory.
- AMD developer material describes up to 112 GB allocatable by the GPU for the
  128 GB unified-memory configuration.

SHINRAI policy:

- Treat AMD unified memory as a separate profile, not as "NVIDIA but slower".
- Prefer ROCm/vLLM where model support is mature.
- Keep llama.cpp/ROCm as the fallback profile.
- Require an eval gate for Japanese, citation faithfulness, and latency before
  offering it as a client default.

### Profile D: Apple Silicon Optional

Apple Silicon is not the reference enterprise appliance, but the architecture
should not exclude it.

Policy:

- Same AI Gateway contract.
- Separate Metal backend profile.
- Use for small offices, demos, or client preference only after measured gates.

## AI Gateway Contract

Core and hermes runtimes talk to one local gateway rather than backend-specific
ports. GBrain should move to gateway-first for embeddings and rerank once the
gateway routes are production-stable. The gateway normalizes serving engines and
exposes product-safe capacity signals.

Required routes:

```text
GET  /health
GET  /v1/models
POST /v1/chat/completions
POST /v1/embeddings
POST /v1/rerank
GET  /shinrai/capacity
GET  /shinrai/metrics
POST /shinrai/admin/drain
```

`/shinrai/capacity` should return at least:

```json
{
  "profile": "nvidia-discrete|nvidia-unified|amd-unified|apple-metal|cpu-dev",
  "backend": "llama.cpp|vllm|tensorrt-llm|rocm|metal",
  "models": {
    "genius": { "loaded": true, "context": 262144, "slots": 2 },
    "fastlane": { "loaded": true, "context": 65536, "slots": 4 },
    "embed": { "loaded": true },
    "rerank": { "loaded": true }
  },
  "memory": {
    "total_bytes": 0,
    "available_bytes": 0,
    "reserved_headroom_bytes": 0,
    "predicted_kv_bytes": 0
  },
  "admission": {
    "queue_depth": 0,
    "active_requests": 0,
    "max_requests": 0,
    "accepting": true,
    "degraded": false,
    "reason": ""
  }
}
```

Core should convert gateway failures to honest product states:

- `503 ai_appliance_unavailable`
- `429 ai_appliance_at_capacity`
- `503 ai_profile_unsafe`
- `503 ai_model_missing`

Do not silently fall back to cloud.

## Fugu-Style On-Prem Orchestration

### Verified Sakana Fugu / Fugu Ultra Pattern

Sakana Fugu, launched publicly in June 2026, is not presented as one monolithic
model. It is a single OpenAI-compatible model API that dynamically coordinates a
pool of specialized models/agents. The public product page and console describe:

- one API endpoint for a coordinated model pool,
- Fugu as the latency/quality balanced model,
- Fugu Ultra as the higher-quality route for hard, multi-step problems,
- task-aware model selection and switching hidden behind the API,
- opt-out of specific providers/models for Fugu compliance use cases,
- a fixed deeper agent pool for Fugu Ultra,
- orchestration token accounting distinct from visible input/output tokens,
- no exposure of the exact per-query model routing.

The research lineage Sakana cites is TRINITY and Conductor:

- TRINITY uses a lightweight coordinator over multiple turns and assigns agents
  roles such as Thinker, Worker, and Verifier.
- Conductor learns natural-language coordination strategies with reinforcement
  learning rather than relying only on hand-authored workflows.

### SHINRAI Translation

SHINRAI must not call Sakana Fugu for tenant work because client data must stay
on-prem. The useful pattern is the backend shape, not the cloud service:

```text
Core BE / GBrain
      |
      v
SHINRAI AI Gateway
      |
      +--> orchestrator policy
      |      - task classifier
      |      - planner / thinker role
      |      - worker role
      |      - verifier role
      |      - synthesizer role
      |      - budget + capacity gate
      |
      +--> open model pool
             - primary genius model
             - fast utility model
             - code/reasoning specialist, if licensed and evaluated
             - vision/document specialist, if licensed and evaluated
             - embed/rerank models
```

The product still sees one local model contract. Internally, the appliance can
compose open-source models when that is better than a single call.

### Backend Doctrine

- Keep Core BE as the only product authority. The model pool never executes
  product writes.
- Keep the HMAC moat unchanged. Multi-agent confidence can draft; it cannot
  approve or land.
- Keep tenant/product separation outside model prompts. The gateway receives
  already-authorized, scoped work from Core.
- Expose orchestration as one API-compatible backend so FE and product features
  do not know which model(s) were used.
- Prefer deterministic routing first, learned routing only after SHINRAI evals
  prove value.
- Make the orchestrator budget-aware: maximum turns, maximum tokens, maximum
  parallel workers, and capacity rejection must be explicit.
- Return orchestration telemetry to Core for admin/audit, but do not expose raw
  model names to ordinary users.

### Open-Source Model Pool Policy

Every pool member must pass before promotion:

- license check for client commercial on-prem use,
- no runtime cloud dependency,
- JA/EN enterprise quality eval,
- citation faithfulness eval,
- moat/non-mutation safety eval,
- memory/RAG contamination eval,
- latency and capacity eval on each hardware profile,
- rollback path to the current single-genius baseline.

Candidate roles:

| Role | Purpose | Default stance |
| --- | --- | --- |
| Primary genius | correctness-critical synthesis, legal/business JA, final answer | current Gemma 4 26B-A4B QAT until a better open model passes |
| Fast worker | low-risk triage, summaries, query rewriting, draft scaffolding | allowed when fail-soft and source-grounded |
| Thinker/planner | decompose hard tasks, choose tools, propose plan | deterministic prompt role first |
| Verifier | check answer against sources, citations, moat consequence, schema | run for high-stakes tasks |
| Vision/document worker | inspect images/scans/figures | only with bbox/source provenance preserved |
| Code/research worker | offline kaizen/dev tooling or client-approved research | not product default without eval |

### Fugu Ultra Equivalent for SHINRAI

SHINRAI's "Ultra" mode should be a policy lane, not a separate cloud model:

```text
default lane:
  one fast or genius call, bounded latency

ultra lane:
  planner -> worker(s) -> verifier -> final synthesizer
  source-grounded
  budgeted
  auditable
  approval-moat aware
```

Use the ultra lane only when the task deserves inference-time compute:

- legal/contract obligation extraction,
- high-value email/calendar drafting,
- meeting minutes from noisy transcripts,
- grading consistency disputes,
- patent/literature/web research,
- multi-file company knowledge synthesis,
- security-sensitive admin diagnosis.

Do not use it for ordinary navigation, simple search, or deterministic product
actions.

## Serving Backend Matrix

### llama.cpp

Use as the baseline because SHINRAI already uses it, it is simple to package,
and it exposes OpenAI-compatible serving. Keep it for:

- edge/offline deployments,
- current Gemma GGUF stack,
- low-operations clients,
- profile bring-up and smoke tests.

### vLLM

Evaluate as the high-concurrency NVIDIA/AMD serving backend.

Adopt when it wins on SHINRAI workloads:

- continuous batching / paged KV,
- FP8 KV cache for longer context or higher concurrency,
- prefix caching for repeated system prompts/tool schemas,
- admission telemetry,
- ROCm support for AMD unified-memory profiles.

### TensorRT-LLM / NVIDIA Enterprise Stack

Use for fixed NVIDIA enterprise appliances when the client values maximum
throughput and accepts backend specialization.

Adopt only after:

- model conversion is stable,
- tool/SSE behavior is compatible through the gateway,
- Japanese and citation evals match the baseline,
- deployment automation is reproducible.

### TurboQuant Track

TurboQuant-style KV compression is an eval track, not the default.

Policy:

- First production target remains FP8 or conservative KV quantization.
- Evaluate TurboQuant 4-bit-nc only when memory is the bottleneck.
- Reject aggressive 3-bit modes for correctness-critical SHINRAI surfaces until
  SHINRAI evals prove otherwise.
- Do not import GPL implementation code into product. Use acceptable upstream
  engine support or keep experiments isolated.

## Capacity Gate

Every appliance profile must run a capacity gate before starting product traffic.

Inputs:

- hardware profile,
- serving backend,
- model file and quantization,
- context length,
- concurrent slots,
- KV type,
- fast-lane model,
- embed/rerank residency,
- ASR device,
- product service memory reserve,
- OS reserve.

Required result:

```text
SAFE:
  boot serving stack
  register capacity with Core

UNSAFE:
  refuse boot
  print exact reason and the safe alternatives
```

Examples of safe alternatives:

- reduce `-np`,
- reduce context,
- move ASR to CPU,
- disable fast lane,
- use FP8/KV quant where supported,
- switch to the unified-memory profile,
- add a second appliance.

## Product Runtime Policy

### Core BE

Core remains the policy wall:

- validates auth,
- enforces product separation,
- owns HMAC approval tokens,
- owns data writes,
- owns audit,
- owns sync/connectors,
- owns source-grounding injection,
- owns model-routing policy.

Core may request model work, but model servers never execute product writes.

### GBrain

GBrain remains local and namespace-gated:

- document search,
- memory recall,
- embeddings,
- rerank,
- citation source lookup.

Embedding and rerank calls currently go directly through internal model-plane
DNS in the WS compose so namespace-gated search remains stable while the AI
gateway evolves. The long-term client-site contract is gateway-first.

### Frontend / User Client

The user client is replaceable:

- browser,
- PWA,
- Electron,
- Tauri,
- MDM-installed desktop shell.

It stores:

- UI preferences,
- short-lived session material,
- optional offline drafts.

It must not store:

- model API keys,
- model weights,
- source-of-truth tenant data,
- approval execution secrets,
- cross-product memory.

### On-Prem UI/UX Contract

The interface must make the local appliance feel like trusted office
infrastructure, not like a hidden cloud dependency. Every agentic page should
share the same operational language and state model.

Global shell:

- Show appliance state in the top bar: `Ready`, `Busy`, `Degraded`, `Offline`,
  or `Maintenance`.
- Keep the indicator compact for daily users; expand it into diagnostics only
  for admins.
- Never expose backend names, ports, model keys, or raw capacity internals to
  non-admin users.
- When the appliance is busy, allow normal browsing, search, drafting, file
  review, approvals review, and calendar/email inspection.
- Disable only the actions that require model inference, and explain the exact
  reason in plain EN/JA copy.

Agentic pages:

- Assistant: queue or block generation with a visible capacity reason; preserve
  drafts locally in Core, not in browser-only state.
- Email: reading, search, remote-image privacy, approval drafts, and manual
  review remain available; AI triage/reply generation shows appliance state.
- Calendar: calendar data remains visible; scheduling/prep generation depends
  on appliance capacity.
- Meetings: audio upload/playback and transcript review remain available; ASR
  can run CPU-side while genius minutes wait for the appliance.
- Files: upload, ingest status, extracted text, and citations remain visible;
  summarization/obligation extraction uses the appliance gate.
- Brain: deterministic search remains available where possible; generative
  synthesis clearly marks unavailable/degraded states.
- Approvals: reject, inspect, and audit are always available; approve execution
  never depends on the model server.
- Settings/Admin: expose profile, backend, loaded models, queue depth, active
  requests, capacity limits, last health check, and remediation guidance.

Design language:

- Treat appliance degradation as an operational state, not as an error page.
- Keep trust surfaces consistent: source citations, approval consequence copy,
  and local-only data guarantees stay visible where decisions are made.
- Use one action vocabulary across pages: `Ask`, `Draft`, `Summarize`,
  `Prepare`, `Seal`, `Approve`, `Reject`, `Retry when ready`.
- Bilingual copy must be first-class; no English-only diagnostics on Japanese
  enterprise screens.

## Client-Site Packages

### Package 1: AI Appliance

Directory target:

```text
deploy/appliance/
  README.md
  profiles/
    nvidia-discrete.yml
    nvidia-unified.yml
    amd-unified.yml
    apple-metal.yml
    cpu-dev.yml
  scripts/
    capacity-check.sh
    smoke-ai.sh
    print-runtime-report.sh
```

### Package 2: Product Server

Directory target:

```text
deploy/client-site/
  product.compose.yml
  product.env.example
  reverse-proxy/
  sso/
  backup/
  smoke-product.sh
```

### Package 3: User Client

Directory target:

```text
deploy/user-client/
  pwa.md
  desktop-shell.md
  mdm-install.md
  trust-device.md
```

## Rollout Plan

1. Add AI Gateway abstraction and capacity route.
2. Move Core BE and hermes runtime model endpoint selection behind the local AI
   gateway URL plus model aliases.
3. Keep existing direct envs as compatibility shims for older WS/model images.
4. Move GBrain embed/rerank behind gateway routes after stable smoke coverage.
5. Add appliance profiles and capacity-check script.
6. Add product compose for client-site private DNS.
7. Add frontend settings/admin surface for appliance health.
8. Add eval harness for serving backends:
   - JA enterprise reasoning,
   - long document RAG,
   - bbox citation faithfulness,
   - meeting minutes,
   - grading consistency,
   - email triage,
   - web research synthesis.
8. Promote profiles only after they pass.

## Verification Contract

Frontend-only design verification can run while GPU is busy:

- route render check for login, assistant, email, calendar, meetings, files,
  brain, approvals, settings,
- console error sweep,
- responsive layout sweep,
- settings/admin wording check,
- no direct model endpoint exposure in client bundle,
- CORS origin and private read headers.

Full appliance verification requires an idle model server:

- `/health`,
- `/v1/models`,
- one short JA chat completion,
- one embedding call,
- one rerank call,
- one RAG query,
- one HMAC approval draft and reject/approve lifecycle,
- one capacity rejection drill.

## Sources

- Sakana Fugu product page:
  `https://sakana.ai/fugu/`
- Sakana Fugu launch post:
  `https://sakana.ai/fugu-release/`
- Sakana Fugu model documentation:
  `https://console.sakana.ai/models`
- Sakana Fugu pricing / orchestration usage fields:
  `https://console.sakana.ai/pricing`
- TRINITY paper:
  `https://arxiv.org/abs/2512.04695`
- Conductor paper:
  `https://arxiv.org/abs/2512.04388`
- NVIDIA DGX Spark hardware documentation:
  `https://docs.nvidia.com/dgx/dgx-spark/hardware.html`
- NVIDIA DGX Spark product page:
  `https://www.nvidia.com/en-us/products/workstations/dgx-spark/`
- AMD Ryzen AI Max+ 395 product page:
  `https://www.amd.com/en/products/processors/laptop/ryzen/ai-300-series/amd-ryzen-ai-max-plus-395.html`
- AMD Ryzen AI Max+ 395 developer article:
  `https://www.amd.com/en/developer/resources/technical-articles/2025/amd-ryzen-ai-max-395--a-leap-forward-in-generative-ai-performanc.html`
- vLLM quantized KV cache documentation:
  `https://docs.vllm.ai/en/latest/features/quantization/quantized_kvcache/`
- vLLM FP8 KV cache analysis:
  `https://vllm.ai/blog/2026-04-22-fp8-kvcache`
- NVIDIA TensorRT-LLM overview:
  `https://nvidia.github.io/TensorRT-LLM/overview.html`
- NVIDIA TensorRT-LLM attention and in-flight batching documentation:
  `https://nvidia.github.io/TensorRT-LLM/advanced/gpt-attention.html`
- llama.cpp server documentation:
  `https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md`
