---
title: GPU & Models
tags:
  - deployment
  - gpu
  - models
  - vram
---

# GPU & Models

Every model runs on the site's own GPU. The target reference box for a client site is a
**~48 GB-class GPU** (the genius alone is ~42 GB in the 26B serving profile per
`docs/ARCHITECTURE-PRODUCT-SPLIT.md`) — but **that is not what this project is currently running
on.** See the 2026-10-03 note below before trusting the model inventory table.

!!! warning "2026-10-03 — current dev GPU box is NOT 48 GB-class; genius is currently Qwen3.5-9B"
    The 48 GB reference workstation (`shristyverse-win`) and the H200 (account expired 2026-09,
    still unreachable) are both out of the loop right now. The live model plane for day-to-day dev
    is **`saveenas@192.168.30.206`** — 20 cores / 188 GB RAM / **RTX 2060 SUPER 8 GB + RTX 3060
    12 GB**, nowhere near enough VRAM for the 26B-A4B genius profile below. Until a 48 GB-class host
    is back in the loop, the "genius" role (agent turns, QA reverify, Factory vision) resolves to
    **Qwen3.5-9B + mmproj** on the 3060, reached at local `:8910` through a tunnel started by
    `ops/shinrai-laptop-plane-up.sh` (see `ops/SHINRAI-ONE-COMMAND.md`).
    bge-m3 / bge-reranker-v2-m3 run on the 2060 SUPER; PaddleOCR runs CPU-side on the same box. The
    table below documents the **target production profile** on a real 48 GB card, not the current
    interim dev setup — do not assume `:8003`/`:8090` or the 26B are actually reachable today.

## Model inventory

| Model | Endpoint | VRAM | Role |
|---|---|---|---|
| **Gemma 4 26B-A4B QAT + mmproj** (`shinrai-genius`) | `:8003` (gateway alias via `:8090`) | ~28–42 GB (profile-dependent) | genius: agent turns, QA reverify, factory vision (prod) |
| Gemma 4 E4B + mmproj (`shinrai-fast`) | `:8004` | small | fast lane: triage, summaries, suggestions, conductor |
| Gemma 4 **12B + mmproj** (`factory-vision`) | `:8005` | ~10 GB | Factory sketch vision (dev/WS default) |
| **bge-m3** (`llm-embed`) | `:8220` | small | GBrain embeddings (dim 1024) |
| **bge-reranker-v2-m3** (`llm-rerank`) | `:8221` | small | GBrain rerank |
| **Unlimited-OCR 3B** (baidu) | `:9010`/host `:9011` | GPU, bf16 | long-doc VLM OCR → markdown |
| Qwen3.5-9B vision (`qwen35-9b-vision`) | `:8009` / `llm-qwen9b:8080` | mid | PixelRAG per-page doc fusion; factory worker default |
| Whisper family (kotoba-v2 JA, large-v3-turbo) | asr `:8211` | **CPU** (int8 default) | voice→text |
| TRELLIS.2-4B (mesh) | opt-in | **~22 GB free** | neural GLB preview — **mutually exclusive with genius** |

CPU-only by design: render (OpenSCAD), compile (CadQuery), kernel, GBrain, ingest
parser, PaddleOCR server, ASR (leaves the GPU to the LLM stack).

## VRAM budgeting rules

- The genius owns the card. Everything else fits around it or runs CPU.
- The TRELLIS.2 mesh sidecar **cannot coexist** with the 26B genius on a 48 GB card —
  it is opt-in (`SHINRAI_FACTORY_MESH_URL`) and fail-soft for exactly this reason.
- The 26B-as-factory-vision upgrade is eval-gated and needs a GPU swap on the reference
  WS (`MANUFACTURING-PLAN.md` §3) — the 12B on `:8005` is the current balance point.

## Zero-egress model discipline

- Weights live on disk (`/mnt/d/models/...`) and are **mounted read-only** into
  containers — no multi-GB image layers, no runtime downloads.
- Offline switches are set where frameworks might phone home:
  `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` (ASR, Unlimited-OCR).
- PaddleOCR language allowlist (`SHINRAI_OCR_LANGS=japan,en`) exists specifically to
  block a runtime model download for an unexpected language (that would be egress).

## Operational scripts

```bash
bash ops/ws-factory-vision-12b.sh   # start :8005 factory-vision (setsid, survives SSH)
bash ops/ws-product-deploy.sh       # ensures vision server up before product smoke
bash ops/ws-asr-models-stage.sh     # stage ASR models to /mnt/d/models/asr
```

Model URL/alias overrides live in `~/.shinrai/product.env`
(`SHINRAI_FACTORY_VISION_URL`, `SHINRAI_FACTORY_VISION_MODEL`, …).

!!! warning "The gateway caveat (verified 2026-07-01)"
    The shared `:8090` AI gateway hangs on OpenAI `tool_calls`, so the BE reaches the
    llama-server genius **directly** via `host.docker.internal:8003` for agentic runs.
    Model-name routing (`SHINRAI_GENIUS_MODEL=shinrai-genius`) keeps products from
    borrowing each other's aliases.

## Related

- [Architecture → Deployment](../architecture/deployment.md) — the two planes
- [Docker](docker.md) · [Configuration](configuration.md)
- [Developers → Adding a Model](../developers/adding-model.md)
