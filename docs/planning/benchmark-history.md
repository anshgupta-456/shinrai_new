---
title: FACTORY benchmark history
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY benchmark history

**Living document.** One row per corpus-level run. Append, never edit — a superseded
number stays with a note saying what superseded it. Every row must carry the git SHA,
the lane, and whether the topology was production-equivalent, or the numbers are not
comparable.

!!! danger "There is no automated history yet"
    This table is maintained by hand because the benchmark suite has **no baseline
    file, no run-diff and no trend store**, and `experiments/` is gitignored (K-007).
    Until **F-004** lands, this page *is* the history. Do not delete rows.

## Comparability rules

1. Runs on different **doc lanes** (`pixelrag` / `qwen9b` / `unlimited-ocr`) are not
   comparable to each other.
2. Runs with and without the **ingest sidecar** are not comparable — the doc-context
   path depends on it.
3. Runs before **2026-07-17** are not comparable to later runs (recorded upstream in
   the suite README).
4. Runs before **F-001** are not comparable on any *document-level* metric — the
   harness clobbered them (K-002). Geometry metrics from those runs remain valid.

## Corpus-level runs

| Date | Corpus | n | Lane | Production topology? | Ready rate | False-ready | Notes |
|------|--------|--:|------|---|---|---|---|
| 2026-07-22 | `ai-test-data` | 68 | `qwen9b` (Qwen3.5-9B) | ❌ same topology as 07-20, **K-002 harness fixes in** | 0 % · geometry yield **60.6 %** · empty-OCR **36.4 %** | **0** ✅ | **X-006 Qwen arm** — [comparison](../evaluation/vlm-comparison-2026-07-22.md). First trustworthy doc-field numbers (fill 23.2 %). HITL contract baseline |
| 2026-07-22 | `ai-test-data` | 68 | `qwen9b` lane, **Gemma-3-12B** served | ❌ same | 0 % · geometry yield **76.9 %** · empty-OCR **12.3 %** | **0** ✅ | **X-006 Gemma arm** — reads more, fabricates more (`synthetic_dimension` 9). Golden layer: macro-F1 0.35–0.55 vs Qwen 0.92–0.99 → **not adopted** for extraction |
| 2026-07-22 | `ai-test-data` | 68 | **hybrid**: Gemma doc-lane + Qwen extraction | ❌ same, K-027 fixes in | 0 % · geometry yield **69.7 %** · empty-OCR **15.2 %** | **0** ✅ | **X-007** — composition works: Gemma's page reading + Qwen's fabrication discipline (`synthetic_dimension` 3), ~35 % cheaper than Qwen-solo. Edit-floor unchanged (5.44 vs 5.48 — noise): correctness frontier is the dim+hole pair |
| 2026-07-20 | `ai-test-data` | 68 | `qwen9b` | ❌ no ingest/compile/render, no 26B QA | **0 %** (easy 0/30 · std 0/26 · cplx 0/12) | **0** ✅ | [Full report](../evaluation/ai-test-run.md). H200 remote GPU, ~20 min. Document-level fields invalid (K-002). Established: empty OCR → zero entities **28/28**; multi-page empty-OCR **92 %** |
| 2026-07-20 | `ai-test-data` | 68 | `qwen9b` + **CV lane** | ❌ same as baseline | **0 %** | **0** ✅ | [X-004](experiment-log.md). `no_entities` **35 → 35**; `family=unknown` 42 → 33 (from **K-019**, not CV); failures 1 → 0. **CV output reached 0 of 68 final IRs** — discarded by `_finalize_pipeline_a` (**K-021**). Hypothesis untested |
| 2026-07-20 | `ai-test-data` | 68 | `qwen9b` | ❌ | — | — | **VOID — infrastructure.** SSH tunnel dropped; all 68 scored `qwen9b_vision_failed` as 41 model failures. Preflight check added so this aborts in future (L-009) |
| 2026-07-20 | `ai-test-data` | 2 | `qwen9b` | ❌ | 0 % | 0 | Smoke. **Superseded** — its failure-mode ranking was wrong at corpus scale (L-007) |
| _prior_ | `synth_sketch` | 72 | — | — | **47.6 %** `geometry_ok` | — | The honest synthetic baseline, correcting an earlier 80.3 % |
| _prior_ | `ai-test-data` (browser) | 30 | legacy | partial | easy 3/10 · std 0/10 · cplx 0/10 | — | Pre-Pipeline-v2. 7 timeouts at 900 s |
| _prior_ | ParaCAD | 100 | CV only | n/a | n/a (no golden) | n/a | CV circle recall **32 % → 92 %**; exact count 57 % |

## Release gate status

Floors from `ops/ws-factory-pixelrag-tier-eval.sh`: easy ≥80 % · standard ≥60 % ·
complex ≥40 %, **plus zero false-ready** (absolute).

| Criterion | Latest | Verdict |
|---|---|---|
| easy ≥ 80 % | 0 % | ❌ |
| standard ≥ 60 % | 0 % | ❌ |
| complex ≥ 40 % | 0 % | ❌ |
| **false-ready = 0** | **0** | ✅ |
| coverage = corpus | 68/68 | ✅ (gate config still says 69 — K-005) |

!!! note "The floors predate any correctness measurement on real drawings"
    They were set before `geometry_ok` was measurable on real input, and should be
    **re-derived from measured capability** once F-014 lands. Expect them to move.

## Next runs

| Run | Purpose | Gated on |
|---|---|---|
| Production-lane baseline | The first trustworthy baseline; resolves the multi-page question | F-001..3 · **E-1** |
| CV-injection A/B | Does a pixel-geometry lane cut `no_entities` without breaking honesty? | **E-2** |
| First real `geometry_ok` | Correctness, not readiness, on real drawings | F-014 · **E-3** |
| Model comparison | Evidence-based VLM choice | **E-4** |
