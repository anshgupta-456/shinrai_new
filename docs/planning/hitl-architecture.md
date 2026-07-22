---
title: HITL product architecture — AI-assisted drawing digitization
tags:
  - factory
  - architecture
  - planning
---

# HITL product architecture — AI-assisted drawing digitization

**Date:** 2026-07-22 · **Status:** adopted (founder pivot directive) · replaces the
fully-autonomous drawing→CAD goal. Evaluation contract:
[HITL benchmark spec](../evaluation/hitl-benchmark.md).

## 1. The pivot in one paragraph

SHINRAI Factory no longer attempts to generate CAD directly from an engineering
drawing. The system extracts a structured engineering representation, an
**interactive assistant presents it for human review**, the customer/operator edits,
adds, deletes or confirms every element, and **CAD/STEP/DXF is generated only from
the validated representation**. Autonomy becomes a *degree* (fraction of the
extraction the human accepts untouched), not a binary outcome.

## 2. Workflow and component mapping

```
Engineering Drawing
      ↓
OCR + Document Understanding      factory_ocr / doc lanes (qwen9b · pixelrag · UOCR)
      ↓                           + deterministic document_context parser
Vision Language Model             extract_sketch / extract_eud (single prompt arch.)
      ↓
Engineering Feature Extraction    engineering_parser + constraint graph + merge.py
      ↓                           (OCR owns labeled numbers · VLM owns topology)
Interactive Engineering Assistant clarify items + extraction confidence → review UI
      ↓
Human Review & Correction         operator edit/add/delete/confirm (PATCH finalize)
      ↓
Validated Engineering Repr.       SketchIR marked operator-validated (provenance kept)
      ↓
CAD / STEP / DXF Generation       emit_openscad / emit_cadquery — consumes ONLY
                                  the validated IR
```

Extraction targets (all surfaced for review, none silently dropped): geometry
(outline, slots, circles, lines, rects) · holes (Ø + position) · dimensions ·
material · thickness · manufacturing notes / handwriting · tolerances · drawing
metadata (part name, number, quantity, customer, doc kind).

## 3. What changes vs the autonomous architecture

| Layer | Before (autonomous) | Now (HITL) |
|---|---|---|
| `verify.py` gates | Block → `needs_clarify` dead-ends the job | Same checks, but output becomes the **review agenda**: each violation pre-populates an editable field, ranked by confidence |
| Clarify codes | Failure taxonomy | **The operator work queue.** Each code must map to a concrete UI affordance (a question with an input), not a status |
| `quote_ready` | The product goal | Renamed **validated**: only a human confirm produces it. `operator_confirmed` stops being a soft-gate hack and becomes the primary transition |
| Underfit/best-estimate CAD | Emitted with warnings | **Never emitted pre-validation.** Preview renders stay; manufacturing artifacts wait for the validated IR |
| VLM output | Competes with Pipeline A; discarded unless confident (K-021) | Every lane's extraction is a **proposal with provenance** (`source: ocr|vlm|cv|operator`) shown in review; nothing silently discarded |
| Ready-rate release gate | 80/60/40 tier floors | HITL gates: zero-edit rate, edits/drawing, auto-accept rate, false-validated = 0 (spec §2) |

## 4. What does NOT change

- **TRUST law.** The VLM never owns bbox coordinates; citations resolve to
  deterministic extractor rectangles. Review UI highlights come from the same source.
- **Deterministic CAD.** Validated SketchIR → CadQuery/OpenSCAD/STEP remains fully
  deterministic; no model in the emit path.
- **Fail-closed + honesty.** A low-confidence extraction renders as empty editable
  fields, never as fabricated values. Position-fabrication sites (K-024) must not
  pre-fill the review form as if measured — fabricated values presented for
  confirmation are worse than blanks, because operators anchor on defaults.
- **Moat.** Human approval before anything leaves the system was already the
  approve-then-send doctrine; the pivot extends it upstream into extraction.

## 5. Architectural consequences (build items)

1. **Provenance on every IR element** (`source`, `confidence`) — the merge already
   knows the origin; it must survive into the persisted IR so the UI can rank the
   review agenda and the benchmark can attribute errors per source.
2. **One prompt architecture.** The `extract_sketch` one-shot path and the EUD path
   collapse to one context-hooked prompt (TD-D) so extraction improvements land in
   the assistant everywhere at once.
3. **Clarify→question compiler.** Every clarify code renders as an answerable
   question with a typed input; a code with no UI mapping is a bug.
4. **Edit telemetry.** The review UI logs add/delete/correct per element class —
   this replaces the modeled edit-cost constants with measured ones and becomes the
   product's own benchmark (spec §3).
5. **K-021 resolution follows for free:** Pipeline A results below the VLM-skip
   threshold stop being discarded — they are additional proposals in review.

## 6. Evaluation contract

Model and pipeline changes are judged by the [HITL benchmark](../evaluation/hitl-benchmark.md):
extraction P/R/F1 + edit effort on golden corpora, completeness/effort proxies on
the customer corpus, false-validated = 0. The 2026-07-22 controlled VLM comparison
(X-006) is the first run under this contract.
