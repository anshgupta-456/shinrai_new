---
title: FACTORY engineering backlog & 3-month roadmap
tags:
  - factory
  - planning
  - backlog
---

# FACTORY engineering backlog & 3-month roadmap

Derived from the [technical assessment](factory-assessment.md). Owners are
placeholders. Status values: `TODO` · `IN PROGRESS` · `BLOCKED` · `DONE` · `CANCELLED`.

Effort is in engineer-days (`d`) or engineer-weeks (`w`) for one engineer.

---

## P0 · Critical — measurement integrity

Nothing else can be evaluated until these land. Total ≈ 1.5 weeks.

| ID | Status | Owner | Description | Deps | Effort | Expected outcome |
|----|--------|-------|-------------|------|-------:|------------------|
| **F-001** | TODO | _eval_ | Fix eval harness doc-context wiring: parse post-pipeline payload, read `content or text`, remove the `meta.update` clobber (`run_ai_test_eval.py:168,294,342`) | — | 0.5d | Document-level metrics become meaningful |
| **F-002** | TODO | _eval_ | Single-source `geometry_honesty`; v1 and v2 import one pure-dict module | — | 0.5d | Release-critical scorer cannot drift |
| **F-003** | TODO | _eval_ | `require_total: 68`; dedupe on `(tier, id)`; document the guide-PDF off-by-one | — | 0.5d | Release gate becomes runnable |
| **F-004** | TODO | _eval_ | Benchmark history: committed baseline `metrics.json`, `bench-v2 compare A B`, retain summaries in git | F-001..3 | 2d | "Did this help?" becomes answerable |
| **F-005** | TODO | _infra_ | **Production-lane baseline**: 68 drawings on `pixelrag` + ingest + compile/render sidecars | F-001..3 | 1d | Multi-page question resolved; trustworthy baseline frozen |

## P1 · High — the missing geometry lane

| ID | Status | Owner | Description | Deps | Effort | Expected outcome |
|----|--------|-------|-------------|------|-------:|------------------|
| **F-010** | TODO | _vision_ | Import + call `circles.py` from `parse_drawing_page`; emit hole features with `source=cv` provenance behind a confidence gate | F-005 | 1w | Holes derivable without OCR |
| **F-011** | TODO | _vision_ | Real contour/line extraction → plate outline entities (replace the 24-row sampler for geometry purposes) | F-010 | 1.5w | Outlines derivable without OCR; `no_entities` falls |
| **F-012** | TODO | _kernel_ | Provenance + corroboration model: entity-level `source`, honesty treats CV-only geometry as requiring corroboration | F-010 | 3d | False-ready held at 0 while adding a proposal lane |
| **F-013** | TODO | _eval_ | Extend `golden-geometry.schema.json`: hole patterns/PCD, bend angles, formed families | — | 2d | Formed parts become scoreable |
| **F-014** | TODO | _domain_ | Label ≥25 real drawings with golden SketchIR (prefer ParaCAD for shareable) + labelling tool | F-013 | 2–3w | `geometry_ok` measurable on real drawings |
| **F-015** | BLOCKED | _vision_ | Multi-page/multi-view per-page extraction + view-role reconciliation | **F-005** | 2w | 37 % of corpus addressable — *cancel if F-005 shows pixelrag parity* |

## P2 · Medium — make Cluster B measurable, then fix it

| ID | Status | Owner | Description | Deps | Effort | Expected outcome |
|----|--------|-------|-------------|------|-------:|------------------|
| **F-020** | TODO | _eval_ | Per-element metrics: profile IoU, per-hole mm error distribution, diameter error, feature P/R | F-014 | 1w | Incremental Cluster-B progress becomes visible |
| **F-021** | TODO | _kernel_ | `document_context`: markdown normalisation, `SUS2B`/bare-`SUS`, JA counters, separator-tolerant labels | F-001 | 2d | Spurious clarifies removed |
| **F-022** | TODO | _kernel_ | Real fax-memo fixtures in `test_document_context.py` (currently 6 synthetic clean-text tests) | F-021 | 1d | Regression protection on the real input shape |
| **F-023** | TODO | _kernel_ | Hole placement: `hole_position`, `holes_off_plate`; fix `hole_normalize.py:102-104` all-off-plate fallback | F-010, F-020 | 1–2w | p95 hole error < 2 mm |
| **F-024** | TODO | _infra_ | CI: fast golden-corpus lane per PR; full gate nightly on WS | F-004 | 3d | Regressions caught at PR time |
| **F-025** | TODO | _eval_ | Statistical treatment: bootstrap CIs, pinned VLM sampling, repeated-run variance, sample-size guidance | F-004 | 1w | Gate distinguishes signal from noise |
| **F-026** | TODO | _eval_ | Report upgrade: per-sample drill-down, rendered overlay evidence, links into `outputs/` | F-020 | 1w | Failure analysis without JSON spelunking |

## P3 · Nice to have

| ID | Status | Owner | Description | Deps | Effort | Expected outcome |
|----|--------|-------|-------------|------|-------:|------------------|
| **F-030** | TODO | _vision_ | VLM comparison harness run (Gemma 4 Vision, InternVL3, Pixtral, Molmo, Llama Vision) | F-014, F-020 | 1w | Evidence-based model choice |
| **F-031** | TODO | _eval_ | Genuine-handwriting corpus (pen strokes, not printed renders) | F-013 | 2w | Optimising against the real input distribution |
| **F-032** | TODO | _eval_ | Robustness curve runs (blur/rotate/lowres/noise/occlusion — generator exists, unrun) | F-014 | 3d | Degradation profile quantified |
| **F-033** | TODO | _vision_ | Structured reasoning / multi-pass extraction experiments | F-020 | 1w | Possible Cluster-B lift |
| **F-034** | TODO | _kernel_ | AP242 fallback-to-AP214 investigation (0/14 currently) | — | 3d | Standards-compliant STEP |
| **F-035** | TODO | _ml_ | CAD-J QLoRA fine-tune feasibility | F-014, F-030 | 3w | Only after golden data exists |

---

## 3-month execution roadmap

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %b %d
    section P0 measurement
    Harness fixes F-001..3        :a1, 2026-07-21, 3d
    Baseline + history F-004/5    :a2, after a1, 4d
    section P1 geometry lane
    CV circles wired F-010        :b1, after a2, 7d
    Contours/outlines F-011       :b2, after b1, 10d
    Provenance model F-012        :b3, after b1, 3d
    Golden labelling F-013/14     :b4, after a2, 21d
    section P2 measure then fix
    Per-element metrics F-020     :c1, after b4, 7d
    Hole placement F-023          :c2, after c1, 10d
    CI gate F-024                 :c3, after a2, 3d
    section P3
    Model comparison F-030        :d1, after c1, 7d
```

### Week 1–2 · Make the benchmark tell the truth

- **Build:** F-001, F-002, F-003 (harness defects, single-source honesty, corpus size).
- **Benchmark:** F-005 — the production-lane 68-drawing run with ingest + compile/render.
- **Validate:** document-level fill rates become non-zero; gate reaches 68/68 coverage.
- **Decide:** **Is multi-page a real product gap or a `qwen9b`-lane artefact?** This
  single answer either activates or cancels F-015 (2 weeks of work).
- **Also start:** F-013 (schema extension) in parallel — it has no dependencies and
  gates the labelling effort.

### Week 3–4 · Start the geometry lane and the labelling effort in parallel

- **Build:** F-010 (wire `circles.py` into IR) and F-012 (provenance/corroboration)
  together — they must ship as a pair so the false-ready guard lands with the
  proposal lane, not after it. F-024 (CI) in the background.
- **Benchmark:** F-004 baseline frozen; every subsequent run diffs against it.
- **Validate:** `no_entities` delta on the production baseline; **false-ready must
  remain exactly 0** — this is a hard gate on F-010, not a metric to trade off.
- **Decide:** does CV-proposed geometry hold the honesty line? If false-ready moves off
  zero, stop and fix the corroboration model before proceeding to F-011.

### Month 2 · Outlines, golden data, and real correctness measurement

- **Build:** F-011 (contour → outline entities); F-021/F-022 (`document_context`
  coverage + real fixtures).
- **Benchmark:** F-014 labelling completes (≥25 drawings); F-020 per-element metrics
  land against it.
- **Validate:** for the first time, `geometry_ok` on **real** drawings. Expect this
  number to be sobering — plan for it to be the new baseline, not a pass.
- **Decide:** with real correctness visible, which of Cluster B's codes actually
  dominates error *magnitude* (as opposed to frequency)? Frequency has been misleading
  once already.

### Month 3 · Close Cluster B, then evaluate models on evidence

- **Build:** F-023 (hole placement), F-025 (statistics), F-026 (reporting).
- **Benchmark:** F-030 model comparison — now meaningful, because there is a
  correctness metric and a frozen baseline to compare against.
- **Validate:** p95 hole-position error; robustness curve (F-032).
- **Decide:** (a) is the 9B still the right doc/vision model, or does a candidate beat
  it on `geometry_ok`? (b) Are tier floors (80/60/40 %) realistic for this corpus, or
  should they be re-derived from measured capability? **My expectation: the floors
  will need re-deriving.** They predate any correctness measurement on real drawings.

---

## Sequencing rules

1. **Never freeze a baseline before the harness is fixed.** F-004 depends on F-001..3
   for exactly this reason.
2. **F-010 and F-012 ship together.** A proposal lane without a corroboration model is
   how a 0-false-ready system becomes a false-ready one.
3. **F-015 is gated on evidence, not opinion.** Cancel it if F-005 shows parity.
4. **No model swaps before F-020.** Without per-element metrics a model comparison
   measures ready-rate, which is gameable and not the objective.
