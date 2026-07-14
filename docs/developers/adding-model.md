---
title: Adding a Model
tags:
  - developers
  - models
  - gpu
---

# Adding a Model

How to introduce or swap a model on the appliance — without violating the on-prem and
zero-egress invariants. The current inventory is on [Deployment → GPU](../deployment/gpu.md).

## Ground rules

- **Weights arrive by staging, never by runtime download.** Stage to
  `/mnt/d/models/<name>` (active serving) or `/mnt/e/ai/models-archive` (cold), mount
  read-only into the serving container.
- **Clients never see the model.** New endpoints join the VRAM plane behind the
  gateway/loopback; only Core-side env vars point at them.
- **Eval-gate the swap.** A model change ships with the relevant benchmark run
  (see below), not a vibe check.

## Recipe 1 — swap the Factory vision model

1. Serve the model OpenAI-compatibly (llama.cpp with `mmproj` for vision) on a free
   port (the 12B precedent: `:8005`, started by `ops/ws-factory-vision-12b.sh`).
2. Point the Factory at it via `~/.shinrai/product.env`:
   `SHINRAI_FACTORY_VISION_URL=…`, `SHINRAI_FACTORY_VISION_MODEL=…` (compose maps these
   into `FACTORY_GENIUS_URL`/`FACTORY_VISION_MODEL`).
3. If it is a genuinely new backend family (different API quirks), add it to
   `factory/vision/factory_model_policy.py` and create
   `factory/vision/extract_sketch_<backend>.py` (follow the ernie/genie/qwen9b examples),
   then wire `resolve_worker_backend`.
4. **Gate:** run `factory/eval/factory_bench.py` for the new model and compare the
   per-feature P/R/F1 + pipeline-outcome table against the incumbent; run
   `run_sketch_eval.py` (the 14-fixture gate) before making it a default.

## Recipe 2 — change the GBrain embedding model

1. Serve it at `SHINRAI_EMBED_URL`; set `SHINRAI_EMBED_MODEL`.
2. Understand the cost: the embedding profile is **engraved per namespace** — GBrain
   rejects mixed profiles, so every namespace must be **reindexed**. This is
   deliberate (citation integrity).
3. Candidates already named in `embedding_registry.py` (status `eval`) are the natural
   shortlist.

## Recipe 3 — swap the genius / fast lane

1. Serve behind the gateway with a **product-owned alias** (`shinrai-genius`,
   `shinrai-fast`) — never borrow another product's alias.
2. Update `SHINRAI_GENIUS_URL/_MODEL` or `SHINRAI_FASTLANE_URL/_MODEL` (BE) and the
   runtime home template (`__GENIUS_BASE_URL__`/`__MODEL_NAME__` in
   `agents/runtime/home-template/config.yaml`, re-run `mk-home.sh`).
3. Watch the known trap: the shared `:8090` gateway hangs on OpenAI `tool_calls`
   (verified 2026-07-01) — agentic lanes point directly at the llama-server port.

## Recipe 4 — ASR model

Stage under `/mnt/d/models/asr/<model-dir>` (`ops/ws-asr-models-stage.sh`), then update
the `JA_MODEL`/`GENERAL_MODEL` constants + `_get_model` routing in
`asr/shinrai_asr/server.py`. Offline flags (`HF_HUB_OFFLINE=1`) stay on.

## VRAM sanity check

Before enabling anything new, re-read the budget table in
[Deployment → GPU](../deployment/gpu.md): the 26B genius owns a 48 GB card; TRELLIS.2
mesh and the genius are mutually exclusive; everything else is small or CPU.

## Related

- [Deployment → GPU](../deployment/gpu.md) · [Deployment → Configuration](../deployment/configuration.md)
- [Evaluation → Benchmarks](../evaluation/benchmarks.md) — the gates a model must pass
- [Architecture → Vision](../architecture/vision.md) — the model policy seam
