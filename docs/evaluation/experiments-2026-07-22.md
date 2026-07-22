---
title: Experiment session record — 2026-07-22
tags:
  - factory
  - evaluation
  - benchmark
  - experiments
---

# Experiment session record — 2026-07-22

One dated page for every experiment run on 2026-07-22 under the new
[HITL benchmark contract](hitl-benchmark.md). Ongoing entries live in the
[experiment log](../planning/experiment-log.md); adoption consequences in the
[decision record](../planning/decision-2026-07-22-vlm-adoption.md).

**Infrastructure (all runs):** 4× H200 node via `gpurun` broker, llama-server
native, SSH tunnels to the Windows dev box; pipeline + harness local
(`run_ai_test_eval.py`, hybrid gate, local render, `pipeline_a`). Total GPU
spend: **≈ 5.5 of 90 weekly GPU-h**. Models: Qwen3.5-9B Q4_K_M + mmproj-F16 ·
Gemma-3-12B-it Q4_K_M + mmproj-F16 (downloaded this session to `~/models/gemma3-12b/`).

---

## X-006 · Controlled VLM comparison (Qwen3.5-9B vs Gemma-3-12B)

**Design.** Model = the ONLY variable: both served by the same llama-server build
and flags, both driven through the same `qwen9b` lane (payload byte-identical
except the `model` string; code audit found no model-specific parsing). Predictions
pre-registered before the Gemma arm ran. Full analysis:
[vlm-comparison-2026-07-22](vlm-comparison-2026-07-22.md).

**Layer P — customer corpus (68 scanned drawings, no golden):**

| Metric | Qwen | Gemma |
|---|--:|--:|
| Geometry yield | 60.6 % | **76.9 %** |
| Empty-OCR rate | 36.4 % | **12.3 %** |
| Doc-field fill | 23.2 % | **29.2 %** |
| `dimension_mismatch` | **33** | 48 |
| `synthetic_dimension` (fabrication) | **1** | 9 |
| Latency mean | 29.0 s | **25.6 s** |
| Tokens prompt / completion | 615 k / 214 k | **181 k / 134 k** |
| Quote-ready / false-validated | 0 / 0 | 0 / 0 |

**Layer G — golden corpora (116 labeled images, macro-F1):**

| Corpus | n | Qwen | Gemma | Gemma after K-027 fixes |
|---|--:|--:|--:|--:|
| handwritten-sketch | 14 | **0.94** | 0.54 | 0.83 |
| eng-corpus | 12 | **0.99** | 0.55 | 0.78 |
| eval-corpus-large | 72 | **0.97** | 0.48 | 0.84 |
| eval-corpus-degraded | 18 | **0.92** | 0.35 | 0.75 |

Key layer-G detail (large-72): holes F1 0.98 vs 0.17 (0.95 after rescue) · dims F1
0.92 vs 0.70 · hole-position MAE 6.2 mm vs 12.2 mm · edits/drawing 1.33 vs 5.10 ·
zero-edit 58.3 % vs 2.8 %.

**Verdict.** The unlabeled corpus and the golden corpora **invert**: Gemma reads
more and extracts worse. Qwen adopted for extraction. Remaining limits are
pipeline-dominated (~60 % extraction-logic/doc-lane/implementation vs ~14 % model
capability). Pre-registered predictions: 3 confirmed, 1 half-refuted (Gemma read
scans *better*).

---

## K-027 · Normalizer fixes + retroactive validation

Two mechanical X-006 findings became same-day fixes (both VLM-agnostic):

1. **Circle→hole promotion** — positioned circle entities inside the plate become
   `hole` features (guards: disks untouched, op-profile circles kept, corner
   fillers and duplicates excluded). `vision/extract_sketch.py`.
2. **`extrude.height ≤ 0`** — dropped at the normalizer and scrubbed to a
   `material_thickness` clarify at the schema boundary instead of fail-closing the
   whole IR. `kernel/factory_kernel/ir.py`.

**Validation without GPU** — saved X-006 predictions re-normalized and re-scored:

| large-72 | Qwen | Qwen fixed | Gemma | Gemma fixed |
|---|--:|--:|--:|--:|
| Holes F1 | 0.976 | **0.976** | 0.174 | **0.952** |
| Macro-F1 | 0.967 | **0.967** | 0.475 | **0.839** |
| Edits/drawing | 1.33 | **1.33** | 5.10 | **3.68** |

Qwen byte-identical everywhere (+0 promotions fired — the fix cannot regress the
adopted model); Gemma +112 holes recovered. **Adoption unchanged** — fixed Gemma
still trails on every corpus with 2–4× position error. Tests: 5 vision + 1 kernel
added; suites 89 / 127 green (one pre-existing env failure: cadquery absent from
the eval venv).

---

## X-007 · Hybrid doc-lane A/B (Gemma reads pages, Qwen extracts)

**Design.** Identical to the X-006 Qwen arm except `FACTORY_QWEN9B_DOC_URL/MODEL`
→ Gemma on :8010 (second gpurun job). Predictions pre-registered.

| Customer 68 | Qwen solo | Gemma solo | **Hybrid** |
|---|--:|--:|--:|
| Geometry yield | 60.6 % | 76.9 % | **69.7 %** |
| Empty-OCR | 36.4 % | 12.3 % | **15.2 %** |
| `synthetic_dimension` | 1 | 9 | **3** |
| `dimension_mismatch` | 33 | 48 | 40 |
| Pair-blocked (dim+hole) | 22 | 42 | 28 |
| Edit-floor mean | 5.48 | 5.55 | 5.44 *(noise)* |
| Tokens prompt / completion | 615 k / 214 k | 181 k / 134 k | **386 k / 130 k** |
| Latency mean | 29.0 s | 25.6 s | 27.3 s |

**Verdict.** Predictions 1–2 confirmed (yield between the solos; empty-OCR is a
doc-lane property), 3 a near-miss (3 flags vs the pre-registered ≤2), 4 half-right:
`dimension_mismatch` rose as predicted but **edit-floor did not improve beyond
noise** — coverage and cost (~35 % cheaper than Qwen-solo) improved, correctness
did not. Exactly what the pipeline-dominated attribution predicts. **Hybrid =
recommended dev/eval lane**; client topology (two co-resident VLMs in 48 GB)
decided after the pair fix + R-2 labels.

---

## K-010 · Off-plate counting fix (pair-fix slice)

`holes_off_plate_count` counted **every** hole as misplaced when no rect profile
existed. Fixed: disk parts check containment against the primary circle;
profile-less IRs count 0 (missing geometry already raises `no_entities`).
Measured retroactively: **5 of Qwen's 16** `holes_off_plate` flags were phantoms
(Gemma: 0). Four tests added; kernel suite 127 green. All three arms above ran
pre-K-010, so their off-plate numbers remain mutually comparable.

---

## R-2 · Customer-corpus labeling kit (shipped, with annotators)

`eval/corpus/customer-golden/` — 25 tier-stratified drawings (easy 11 / standard 9 /
complex 5), stubs pre-filled from the X-006 Qwen extraction, pages copied beside
them, protocol in the README. The scorer counts only `status="verified"` files, so
partial progress is usable immediately. **This is the gate for the deep dim+hole
pair fix** — and the stub→verified diff doubles as the first measured per-drawing
edit distance.

---

## Blocker census across the three arms

| | Qwen solo | Gemma solo | Hybrid |
|---|--:|--:|--:|
| Doc-lane sole-blocker ceiling | 36.4 % | 12.3 % | 15.2 % |
| Single-owner drawings | 32 | 15 | 24 |
| Multi-owner (conjunctive) | 34 | 50 | 42 |
| No-geometry drawings | 26 | 15 | 20 |

The census confirms the strategic arc: fixing the doc lane (hybrid) collapses its
ceiling, and the frontier moves to the conjunctive **dimension + hole-position
pair** — which no single-subsystem effort can move (L-013).

## Session lessons recorded

- **L-014** — corpus-level yield is not accuracy; golden arbitration is mandatory.
- **L-015** — a schema slot convention is part of the measured system; score the
  contract AND the rescue-adjusted number before blaming the model.
