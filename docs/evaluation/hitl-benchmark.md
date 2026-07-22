---
title: HITL benchmark specification
tags:
  - factory
  - evaluation
  - benchmark
  - hitl
---

# HITL benchmark specification

**Status:** canonical from 2026-07-22 · supersedes the autonomous-pipeline reading of
the tier gates · owner: factory eval.

SHINRAI Factory is pivoting from a fully autonomous drawing→CAD pipeline to an
**AI-assisted engineering-drawing digitization platform**: the system extracts an
engineering representation (geometry, holes, dimensions, material, notes, metadata),
a **human reviews and corrects it** in the assistant, and CAD/STEP/DXF is generated
only from the validated representation.

That changes the unit of merit. An autonomous pipeline is scored by *how often it is
completely right* (quote-ready rate). An assisted product is scored by **how much
operator work it removes** — a drawing that arrives 90 % extracted and needs two
corrections is a success, not a failure.

## 1. What the benchmark measures

Three layers, cheapest first. All three run per model/config under comparison.

### Layer G — golden extraction quality (labels exist)

Corpora with golden SketchIR (see §4). Predictions produced by
`eval/run_vision_golden.py` (the SAME `extract_sketch_ir` lane the product uses),
scored by `eval/hitl_metrics.py` golden mode:

| Metric | Definition |
|---|---|
| Per-class **precision / recall / F1** | entity kinds (multiset), holes (center-gated greedy pairing), dims (deduped number bag, 2 % rel-tol), pooled over the corpus + macro-F1 |
| **Hole position MAE** (mm) | mean center error over paired holes — the metric K-008 said we never had |
| **Extrude / material accuracy** | scalar and normalized-substring match |
| **Edit counts** | per drawing: **adds** (FN — operator must create), **deletes** (FP — operator must remove), **corrections** (paired but wrong value/position) |
| **Auto-accept rate** | exactly-correct items / extracted items — the fraction of the extraction the operator confirms without touching |
| **Zero-edit rate** | drawings needing no correction at all — the autonomous-success survivor metric |
| **Modeled time saved** | `1 − T_hitl / T_manual` with explicit per-action costs (§3) |

### Layer P — production-corpus completeness (no labels yet)

The 68-drawing customer corpus (AIテストデータ) through the full pipeline
(`eval/run_ai_test_eval.py`), scored by `hitl_metrics.py` workdir mode:

| Metric | Definition |
|---|---|
| **Geometry yield** | % drawings with ≥1 entity; % with >1 (a real parse, not just one outline) |
| **Empty-OCR rate** | % drawings whose pipeline OCR text is empty — the document-lane health number (was 41 % overall / 92 % multi-page) |
| **Field fill rate** | material / thickness / part_name populated from the document |
| **Edit-floor proxy** | clarify count + missing core fields + missing geometry — a *lower bound* on operator edits, honest about being a proxy until R-2 labels land |
| **Clarify histogram** | now read as the *operator work queue*, not a failure list |
| **Latency** | per-drawing wall clock; plus server-side token usage (llama-server `/metrics` deltas) and GPU memory |

### Layer T — trust (unchanged, non-negotiable)

* **False-validated = 0** (was false-ready): extraction presented as confident that is
  wrong. In a HITL product this becomes *more* important, because operator attention
  is budgeted by confidence — a wrong-but-confident field steals the review.
* `geometry_honesty` and fabrication flags (`synthetic_dimension`) stay release-blocking.

## 2. Legacy metric disposition

| Legacy metric | Verdict | Why |
|---|---|---|
| Quote-ready rate vs tier floors (80/60/40) | **Deprecated as primary KPI** | Measures autonomous success; the product no longer attempts it. Keep reporting the number as "zero-edit rate" context only |
| False-ready = 0 | **Keep (renamed false-validated)** | Trust gate; more binding under HITL (§1-T) |
| `needs_clarify` as failure | **Reinterpreted** | A clarify is now the expected HITL outcome; scored by *how many* and *how answerable*, not as a miss |
| Verify score | **Deprecated as quality proxy** | Measures internal consistency; documented backwards correlation with tier difficulty (empty-but-coherent IRs score high) |
| Per-feature F1 (`geometry_prf`) | **Keep, extended** | Position term added via hole pairing (closes K-008); becomes the core of Layer G |
| EUD facet accuracy (`eud_facets`) | **Keep** | Unchanged; secondary to P/R/F1 |
| `geometry_ok` coarse gate | **Keep** for regression only | Superseded for ranking by edit counts |
| Tier floors as release gate | **Re-derive** | New gates: zero-edit ≥ X %, edits/drawing ≤ Y, false-validated = 0 — thresholds set after the first labeled customer-corpus run (R-2) |

## 3. The edit-cost model (explicit assumptions)

Time constants (seconds per operator action) used by `hitl_metrics.py`; every report
embeds them. They are **estimates pending operator telemetry** — tune with
`--cost-*` flags; they shift absolute time-saved numbers but cannot reorder models,
since ranking uses edit counts and F1 directly.

| Action | s | Action | s |
|---|--:|---|--:|
| add hole | 30 | fix hole (Ø/position) | 10 |
| delete phantom hole | 5 | add dimension | 10 |
| fix dimension | 5 | delete phantom dim | 3 |
| draw outline from scratch | 45 | fix outline | 15 |
| add thickness/extrude | 8 | fix field (material…) | 5 |
| review base (populated form) | 30 | manual base (blank form) | 60 |

`T_manual` = manual_base + all golden items × add-cost — i.e., digitizing the drawing
by hand. `T_hitl` = review_base + Σ(edit costs). Reported per drawing and pooled.

## 4. Corpora

| Corpus | n | Golden | Layer | Notes |
|---|--:|---|---|---|
| `eval/corpus/handwritten-sketch` | 14 | ✅ SketchIR | G | in-repo; printed-text renders (K-012 caveat) |
| `eng-corpus` | 12 | ✅ + `eng` block | G | adds material/tolerance/handwritten-note golden |
| `eval-corpus-large` | 72 | ✅ incl. hole centers | G | synthetic; the statistical workhorse (n≥25 rule) |
| `eval-corpus-degraded` | 18 | ✅ | G | same golden, degraded images — scan-robustness delta |
| AIテストデータ customer corpus | 68 | ❌ (K-003 / R-2) | P | the deployment distribution; labels remain the top data investment. **Labeling kit ready:** `eval/corpus/customer-golden/` — 25 tier-stratified stubs pre-filled from the X-006 Qwen extraction; scorer counts only `status=verified` files |

## 5. Controlled model comparison protocol

The lesson of X-004/X-005 (single-run deltas under ~10 % are noise; integration ≠
unit success) applied to model comparison:

1. **One lane, two models.** Both models served by the same llama-server build with
   the same flags; the pipeline runs the same backend code path
   (`FACTORY_VISION_BACKEND=qwen9b` lane — payload byte-identical except the `model`
   string; audit 2026-07-22 confirmed no model-specific parsing anywhere in
   `vision/`). Only the served GGUF changes between arms.
2. **Preflight before every arm** (L-009): endpoint alive, alias served, one vision
   request parsed, throughput on the *second* request ≥ sanity floor (L-006).
3. **Identical corpus, identical scripts, identical env** — the run fingerprint
   (`meta.json` / `effective_env`) is written into every result file.
4. **Paired comparison.** Same drawings both arms; report per-class deltas with the
   n in view; treat sub-10 % deltas on n≤68 as noise unless paired analysis agrees.
5. Token/VRAM: scrape llama-server `/metrics` before/after each arm; record
   `gpurun --status` during runs.

## 6. Invariants carried forward

* The VLM **never** owns bbox coordinates (TRUST law) — unchanged by the pivot; the
  validated representation cites deterministic extractor coordinates.
* Fail-closed: a dead endpoint aborts a run, it is never scored (L-009).
* Pre-register expected outcomes in the experiment log before running (L-012 corollary).
* Every run row carries git SHA + lane + topology, or it is not comparable
  (benchmark-history rules).
