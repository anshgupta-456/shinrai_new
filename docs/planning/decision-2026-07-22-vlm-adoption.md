---
title: Decision — VLM adoption & HITL pivot summary (2026-07-22)
tags:
  - factory
  - planning
  - decision
---

# Decision record — 2026-07-22 · VLM adoption & HITL pivot

**Date:** 2026-07-22 · **Type:** benchmark-backed adoption decision ·
**Experiment:** X-006 ([full report](../evaluation/vlm-comparison-2026-07-22.md)) ·
**Contract:** [HITL benchmark spec](../evaluation/hitl-benchmark.md)

## Decision

**Adopt Qwen3.5-9B as the extraction VLM. The remaining limitations are
pipeline-dominated, not model-dominated.** Gemma-3-12B is not adopted for
extraction; it becomes a candidate for the document lane only, pending a hybrid A/B.

## The headline finding — an inversion

On the unlabeled customer corpus (68 drawings) Gemma-3-12B looks better everywhere:

| Layer P (customer 68) | Qwen3.5-9B | Gemma-3-12B |
|---|---|---|
| Geometry yield | 60.6 % | **76.9 %** |
| Empty-OCR rate | 36.4 % | **12.3 %** |
| Multi-entity extractions | 9.1 % | **35.4 %** |
| Tokens (prompt) | 615 k | **181 k** (~3.4× cheaper) |

But the golden-labeled corpora (116 images) show Qwen is decisively more accurate
where HITL lives:

| Layer G (golden 116) | Qwen3.5-9B | Gemma-3-12B |
|---|---|---|
| Macro-F1 range across corpora | **0.92–0.99** | 0.35–0.55 |
| Dims F1 (large-72) | **0.92** | 0.70 |
| Hole position MAE | **6 mm** | 12–36 mm |
| Edits per drawing | **1.3** | 5.1 |
| Fabrication flags (`synthetic_dimension`, customer corpus) | **1** | 9 |

Gemma buys its extra yield partly with invented numbers — the one property a
review UI cannot tolerate (false-validated must stay 0).

## Two mechanical discoveries (ship regardless of model — K-027)

1. **Hole slot convention.** Gemma emits holes as `circle` *entities*, not `hole`
   *features*; rescuing circles-inside-plate lifts its hole recall 0.10 → 0.94.
2. **`extrude.height: 0`.** Fail-closes 17/116 IRs; coerce to missing + clarify.

Both are VLM-agnostic normalizer fixes (~20 lines). Even corrected, Gemma stays
behind on value accuracy — but its page-reading strength makes a
**Gemma-doc-lane + Qwen-extraction hybrid** the highest-value follow-up A/B.

## Failure attribution (Qwen arm)

| Subsystem | Share of blocker instances | Note |
|---|--:|---|
| Extraction/merge logic | ~38 % | fabricated hole positions (K-024), off-plate inflation (K-010) |
| Dimension reconciliation | ~23 % | never a sole blocker — pair-blocked with holes (22 drawings, L-013) |
| Document lane | ~16 % | sole-blocker ceiling 36 % — halved from 52 % after doc-lane correction |
| VLM capability proper | ~14 % | binds mainly on degraded scans |

Pipeline-dominated — the pre-registered hypothesis is confirmed.

## Execution status (same day, evening)

1. ~~The two normalizer fixes (K-027)~~ **DONE** — Qwen unchanged, Gemma holes F1
   0.17→0.95; adoption unaffected.
2. **Label ≥25 customer drawings (R-2)** — kit ready
   (`eval/corpus/customer-golden/`, 25 pre-filled stubs); **with the annotators**.
3. The dim+hole pair fix as **one** deliverable (L-013) — **next engineering
   frontier**; K-010 slice done (phantom off-plate counting fixed, 5/16 of Qwen's
   flags were phantoms). The full fix (positional sources + merge arbitration) is
   gated on R-2 labels for verification.
4. ~~The Gemma-doc + Qwen-extract hybrid A/B~~ **DONE (X-007)** — composition
   works: empty-OCR 36.4 → 15.2 %, geometry yield 60.6 → 69.7 %, fabrication at
   Qwen levels (3 flags vs Gemma-solo's 9), ~35 % cheaper than Qwen-solo. Operator
   edit-floor unchanged (noise) — coverage and cost improved, correctness didn't.
   **Hybrid = recommended dev/eval lane**; client adoption (two co-resident VLMs in
   48 GB) decided after the pair fix + R-2 measurement.
5. K-026 (cv2 CJK paths on Windows) — open.

## Deliverables of this iteration

- [Controlled VLM comparison report](../evaluation/vlm-comparison-2026-07-22.md)
- [HITL benchmark specification](../evaluation/hitl-benchmark.md) — quote-ready
  deprecated as primary KPI; edit-effort metrics canonical
- [HITL product architecture](hitl-architecture.md)
- `eval/hitl_metrics.py` + `eval/run_vision_golden.py` (closes K-008)
- Living docs updated: [experiment log](experiment-log.md) (X-006),
  [benchmark history](benchmark-history.md), [model comparison](model-comparison.md),
  [lessons learned](lessons-learned.md) (L-014, L-015),
  [known issues](known-issues.md) (K-026, K-027)

GPU spend: ~4.4 of 90 weekly GPU-h; H200 idle and server stopped at close.
