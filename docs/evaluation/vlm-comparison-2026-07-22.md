---
title: Controlled VLM comparison — Qwen3.5-9B vs Gemma-3-12B (X-006)
tags:
  - factory
  - evaluation
  - benchmark
  - hitl
---

# Controlled VLM comparison — Qwen3.5-9B vs Gemma-3-12B

**Date:** 2026-07-22 · **Experiment:** X-006 · **Contract:**
[HITL benchmark spec](hitl-benchmark.md) · predictions pre-registered in the
[experiment log](../planning/experiment-log.md) before the Gemma arm ran.

## Setup — the model is the only variable

| Fixed | Value |
|---|---|
| Serving | same llama-server build, native under `gpurun` on one H200, `-ngl 999 -c 32768 -np 2 --jinja --metrics`, port 8009 via SSH tunnel |
| Lane | `FACTORY_VISION_BACKEND=qwen9b` for **both** arms — payload byte-identical except the `model` string (code audit found no model-specific parsing in `vision/`) |
| Doc lane | `qwen9b` (VLM page→markdown), same prompts, same env |
| Pipeline | `pipeline_a`, hybrid gate, local render, same git SHA, same harness (K-002 fixes in) |
| Corpora | customer 68 (layer P) + handwritten 14 / eng 12 / large 72 / degraded 18 golden (layer G) |
| Quant | both Q4_K_M + F16 mmproj (Qwen 5.7+0.9 GB · Gemma 7.3+0.85 GB) |

Preflights passed for both arms (GPU engaged, JSON parsed, throughput sane on the
second request). Both arms: 68/68 customer samples scored, 116/116 golden images.

## Layer P — customer corpus (68 real drawings, no golden labels)

| Metric | Qwen3.5-9B | Gemma-3-12B |
|---|---|---|
| Geometry yield (≥1 entity) | 60.6 % | **76.9 %** |
| Multi-entity extractions | 9.1 % | **35.4 %** |
| Empty-OCR rate | 36.4 % | **12.3 %** |
| Doc-field fill (material/thickness/name) | 23.2 % | **29.2 %** |
| OCR chars median | 374 | **536** |
| Clarifies per drawing | **2.79** | 3.20 |
| `dimension_mismatch` | **33** | 48 |
| `hole_position` | **27** | 43 |
| `synthetic_dimension` (fabrication flags) | **1** | 9 |
| dim+hole pair-blocked drawings | **22** | 42 |
| Quote-ready / false-validated | 0 / 0 | 0 / 0 |
| Latency mean / median / p90 (s) | 29.0 / 19.5 / 57.5 | **25.6 / 17.4** / 62.7 |
| Tokens (prompt / completion) | 615 k / 214 k | **181 k / 134 k** |

Gemma reads far more of the corpus (its SigLIP encoder also costs ~3.4× fewer
image tokens, hence lower latency despite 12B > 9B) and attempts far more geometry —
**but flags 9× more fabricated dimensions and shifts the failure mass into
wrong-value territory.** Yield is not accuracy; layer G arbitrates.

## Layer G — golden corpora (116 labeled images, pure vision lane)

Macro-F1 (entity kinds · holes · dims pooled):

| Corpus | n | Qwen | Gemma |
|---|--:|--:|--:|
| handwritten-sketch | 14 | **0.94** | 0.54 |
| eng-corpus | 12 | **0.99** | 0.55 |
| eval-corpus-large | 72 | **0.97** | 0.48 |
| eval-corpus-degraded | 18 | **0.92** | 0.35 |

Feature-class detail (eval-corpus-large, the statistical workhorse):

| | Qwen | Gemma |
|---|---|---|
| Holes P / R / F1 (features) | **0.98 / 0.98 / 0.98** | 1.00 / 0.10 / 0.17 |
| Hole recall **with circle-entity rescue** | 0.98 | **0.94** |
| Hole position MAE | **6.2 mm** | 12.2 mm (36 mm on eng) |
| Dims P / R / F1 | **0.93 / 0.92 / 0.92** | 0.80 / 0.62 / 0.70 |
| Entity-kinds F1 | **0.99** | 0.55 |
| IR yield | **100 %** | 80.6 % |
| Edits per drawing (mean) | **1.33** | 5.10 |
| Zero-edit rate | **58.3 %** | 2.8 % |
| Auto-accept | **86.4 %** | 69.7 % |
| Modeled time saved vs manual | **76.8 %** | 50.3 % |

Two mechanical findings explain most of Gemma's gap — both actionable:

1. **Hole slot convention.** Gemma emits holes as `circle` *entities*; the SketchIR
   contract wants them as `hole` *features*, and `_normalize_vision_ir` does not
   rescue that shape. Counting circles-inside-plate as hole claims lifts Gemma's
   hole recall from 0.10 → **0.94** (large), 0.25 → 1.00 (eng), 0 → 1.00
   (handwritten), 0 → 0.52 (degraded). The information is present; the encoding is
   non-conformant. A ~20-line normalizer extension recovers it.
2. **`extrude.height: 0`.** All 17 of Gemma's no-IR golden failures are one pydantic
   rejection: it emits a zero extrude height on 2D-looking sketches and the schema
   fail-closes the whole IR. Coercing 0 → missing-with-clarify would restore those
   IRs without weakening the no-fabrication stance.

Even after both corrections, Gemma remains behind on **value accuracy**: dims F1
0.70 vs 0.92, hole position error 2–6× worse, entity typing weaker, and it
collapses hardest on degraded scans (macro 0.35) — the direction the customer
corpus actually points.

## Failure attribution (Phase 4)

Share of blocker instances on the customer corpus (Qwen arm, causes after symptom
collapse, n = 152 instances / 66 drawings), cross-checked against layer G:

| Subsystem | Share of blocker instances | Sole-blocker ceiling | Evidence |
|---|--:|--:|---|
| Engineering extraction logic (merge/normalize/verify) | ~38 % | 7.6 % | hole_position + holes_off_plate + feature_underfit dominated by fabricated positions (K-024) and off-plate inflation (K-010); layer G shows the model itself places holes at 6 mm MAE on clean input |
| Dimension accuracy (OCR↔VLM reconciliation) | ~23 % | **0 %** (never sole) | `dimension_mismatch` 33/66; golden dims F1 0.92 says clean-image reading is fine → the residual is scan quality + merge arbitration |
| Document lane (OCR/text recovery) | ~16 % | **36.4 %** | empty-OCR 24/66; still the largest *single-fix* unblock, but half of what it was (52 %) before the doc-lane config was corrected |
| VLM capability proper | ~14 % | 3.0 % | complex_drawing / vision_degraded / multi-part; layer G confirms high accuracy on clean input — capability binds mainly on degraded scans |
| Formed geometry + doc fields | ~8 % | 1.5 % | bend_geometry 6, material/quantity 6 |
| Pipeline implementation defects | cross-cutting | — | K-026 cv2-CJK (CV lane blind on Windows), K-021 discard, Gemma-only: slot convention + height-0 (≈15 % of its golden failures) |
| Benchmark limitation | structural | — | customer corpus has **no golden** (K-003) — all layer-P "accuracy" is proxy; R-2 labeling remains the top data investment |

**Model-vs-pipeline verdict:** for the adopted model the remaining limitations are
**pipeline-dominated** (~60 % extraction-logic + doc-lane + implementation vs ~14 %
model capability). The pre-registered hypothesis is CONFIRMED, with one refinement:
prediction 2 (Qwen ≥ Gemma on OCR-assisted extraction) was **half wrong** — Gemma
reads scanned pages *better* (empty-OCR 12 % vs 36 %) while extracting structure
*worse*.

## Phase 5 — answers

1. **Does Gemma outperform Qwen for engineering drawing understanding?** No overall.
   Gemma wins document *reading* (empty-OCR, fields, tokens/latency); Qwen wins
   structured *extraction* by a wide margin on every golden corpus (macro-F1 +0.39
   to +0.57), on value accuracy, position accuracy, schema conformance, and
   fabrication discipline (1 vs 9 flags).
2. **Model or pipeline?** Pipeline-dominated (table above). The VLM is not the
   binding constraint for Qwen; dimension+hole *pair* accuracy in the merge layer
   and the document lane are.
3. **Which model should SHINRAI adopt?** **Qwen3.5-9B as the extraction VLM.**
   Fabrication discipline and value accuracy are the properties a HITL review UI
   depends on (false-validated must stay 0). Gemma's page-reading strength makes it
   a candidate for the *doc lane only* — that hybrid (Gemma doc-markdown + Qwen
   extraction) is the highest-value follow-up experiment, not an adoption today.
4. **What next?** (a) Ship the two Gemma-agnostic normalizer fixes anyway — circle→
   hole-feature rescue and height-0 coercion make the pipeline robust to any
   schema-loose VLM; (b) label ≥25 customer drawings (R-2) so layer P gains real
   accuracy; (c) attack the dim+hole pair as ONE deliverable (L-013) — it now
   blocks 22–42 drawings; (d) fix K-026 (cv2 CJK paths) and K-010; (e) run the
   Gemma-doc + Qwen-extract hybrid A/B.

## Artifacts

Work dirs `D:/datasets/factory/vlmcmp-{qwen,gemma}` (main) and
`vlmgold-{qwen,gemma}/{handwritten,eng,large,degraded}` (golden predictions);
scores `hitl-{qwen,gemma}-*.json`; scorer `eval/hitl_metrics.py`; runner
`eval/run_vision_golden.py`. GPU spend: ~4.4 GPU-h total. VRAM not directly
measurable under the broker (NVML restricted); weights+KV fit a single H200 with
2×32k slots for both models.
