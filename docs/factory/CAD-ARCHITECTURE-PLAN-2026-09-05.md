# FACTORY CAD — Architecture and Plan: from a drawing to an accurate solid

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **PROPOSED, source-grounded** · Supersedes the sequencing of
`CAD-IMPROVEMENT-PLAN-2026-08-28.md` (its sections §3–§9 remain the component specs).
Evidence: `STL-RESCORE-2026-09-04.md` (the five customer pairs, all addenda),
`CAD-IMPROVEMENT-PLAN-STATUS-2026-09-02.md`.

---

## 0. BLUF

The kernel is not the problem. Every golden emits STEP/DXF/SCAD, the deterministic geometry
is dimensionally right, and the representation (SketchIR v2) can now hold plates, shafts,
brackets, paths, cut features and hole patterns. What still turns a correct drawing into a
wrong or missing solid is **how the drawing is read and how the readings are bound to
geometry**: the whole sheet at one resolution, numbers ranked by magnitude instead of
position, a model that can enumerate without limit, and a closure check that could not go
hard because its mask was a blurred contour.

This document lays out one architecture — **evidence-first, kernel-owned** — in which every
number carries a source and a position on the page, geometry is assembled from ranked
evidence rather than from a single lane's guess, the model proposes topology under a
grammar, the ink measures, and a silhouette check closes the loop before anything is
called ready. Most of the spine already exists; this week wired the missing seams. The
plan is six phases, each with a measured exit gate, and the first phase is not code: it is
the box run that turns eight unmeasured switches into numbers.

**Honest state:** 0/5 on the customer STL pairs at the last box run (2026-09-04). Since then
seven changes landed source-verified and unmeasured. The next re-score decides the defaults.

---

## 1. Where we are — measured, then built

### 1.1 The corpus verdict (2026-09-04, three passes, five pairs)

| Pair | Read | Truth | What stood in front |
|---|---|---|---|
| complex_1 | 495 × 660 × 6 (exact) | 495 × 660 × 6 | 152-hole runaway enumeration |
| complex_2 | nothing | 600 × 480 × 15 | multi-part sheet, VLM returned no entities |
| easy_1 | 72 × 54 | 186 × 80 × 8 | wrong outline, 153 phantom features |
| normal_1 | 1150 × 765 × 32 | 1150 × 600 × 191 | height and thickness wrong; not a thin plate |
| normal_2 | 110 × 110 | 220 × 762 × 19 | box-side OCR engine, then extraction |

Classification: 1 pipeline defect (now fixed), 1 partial, 3 genuine reading failures.
Thickness was right wherever it was read at all. The resolver fix holds; the §6
silhouette check separates the correct plate (IoU 0.78, capped by its raster mask) from the
wrong ones (0.24 / 0.59 / 0.62).

### 1.2 What landed since, source-verified (2026-09-05)

| Change | Where | Default | What the record will say |
|---|---|---|---|
| Deterministic feature cap (duplicates · off-outline · overrun vs callouts) | `kernel/feature_cap.py` → `cap_vision_result` | on | `metadata.feature_cap` |
| JSON-schema grammar on the VLM (bounded arrays, GBNF via llama.cpp) | `vision/sketchir_grammar.py` | on | `grammar`, `schema_violations` per attempt |
| Merge orientation by the drawn entity (no 660 × 495 transposition) | `merge._orient_extent_pair` | on | — |
| Per-view crops at native resolution to the extractor | `vision/view_crops.py` | **off** | `crops` per attempt |
| Extent bound by position (dimension bands) instead of magnitude | `kernel/dimension_binding.py` | on | `metadata.extent_binding` |
| Callout re-read at full resolution through the OCR service | `vision/callout_reread.py` | **off** | trace note |
| v2 taught to the model (paths, add/cut tree, patterns as one feature) + pattern expansion | prompt · normaliser · `hole_pattern.expand_pattern_features` | on | `metadata.pattern_expansion` |
| Exact ink from vector PDFs (outline, positioned text, §6 sidecar) | `vision/vector_pdf.py` | on | `metadata.vector_pdf` |

Also closed on the way: the `2x3-φ6` grid read as a 2 × 3 plate; the substring region match
binding `60` to `660`; the hole-centre verify defect; the OCR engine eviction (patched,
not yet deployed on the box).

### 1.3 What no gate has measured

Everything in 1.2 on real drawings. Whether the serving build enforces the grammar. Whether
crops help or double-count. Whether real OCR regions carry bboxes on the direct path. The
re-projection threshold (`MIN_VIEW_IOU` is a starting point, from n = 4). Handwriting, at
all. There are 25 golden stubs and 0 verified; 5 STL pairs; the 50-crop OCR set is not in
the repo. **The plan's first phase exists because of this paragraph.**

---

## 2. Why drawings fail — the root-cause model

```
wrong or missing solid
├── READING       the sheet at one resolution · vertical callouts · handwriting unmodelled
│                 · a model that cannot stop enumerating
├── BINDING       a number is not tied to the edge it dimensions → magnitude decides
│                 (991 x 911 on a 495 x 660 part) · no scale (mm per pixel) recovered
├── REPRESENTING  (was) v1 only: no paths, no cut tree, no patterns   → v2 now taught
├── CLOSING       the silhouette check was null, then advisory: its mask was a contour
└── KNOWING       no labelled truth: every threshold is a guess until the box says otherwise
```

Each row maps to one part of the architecture below and one phase of the plan.

---

## 3. Target architecture — evidence-first, kernel-owned

### 3.1 The one rule

**A number is evidence only with a source and a position.** OCR reads it, the ink locates
it, the model proposes what it belongs to, and the kernel decides by rank — never by which
lane spoke last, never by magnitude. Geometry that no evidence supports is a clarify, not
a default. The solid is checked against the drawing's own ink before it is called ready.

### 3.2 The spine

```
INTAKE ──► PAGE UNDERSTANDING ──► EVIDENCE (three lanes, in parallel) ──► EVIDENCE GRAPH
                │                        │                                      │
   render pages · classify         TEXT   OCR / vector text · bbox · confidence · re-read
   vector vs raster                INK    vector segments | raster lines · outline · holes ·
   segment views · part catalog           dimension lines · arrows · scale (mm/px)
                                   MODEL  VLM per view crop, under grammar → v2 proposals
                                                                                 │
ASSEMBLE (kernel) ◄──────────────────────────────────────────────────────────────┘
   base profile · feature tree · patterns expanded · feature cap
        │
RESOLVE  rank: operator 6 › printed callout 5 = model-bound 5 › positioned 4 = ink-measured 4
              › constraint-solved 3 › unstamped label 2 › largest-linear guess 1
        │
VERIFY   numeric parity · feature count vs callouts · aspect · RE-PROJECTION vs the ink mask
        │                                     (exact from vector, polygon from raster lines)
EMIT     CadQuery → STEP AP242 · DXF · OpenSCAD preview · dimensioned drawing out
        │
READY?   server-derived: hard clarify → operator, soft → best-estimate solid
        │
TRACE    every attempt's raw bytes · every binding · every drop · every threshold used
```

Nothing in the spine is new as a stage; what the target changes is **what flows between
them**: positioned numbers instead of bare numbers, a polygon instead of a contour, a
bounded proposal instead of an open list, and a rank on every edge.

### 3.3 Components and their status

| Layer | Component | Owns | Status |
|---|---|---|---|
| Page | `dispatch` · `view_segment` · `part_catalog` | kind of input, view regions, ① parts | built; views unwired for fusion |
| Text | ingest OCR · `direct_ocr` orientations · `callout_reread` | numbers with bbox + confidence | built; re-read off |
| Ink | `vector_pdf` | exact segments, text runs, outline polygon | built (this week) |
| Ink | `geometry_cv` (contour, Hough) | raster outline, circles | built; weak (13-corner outlines) |
| Ink | **line lane** (segments · loops · dimension lines · arrows · scale) | the raster outline as a polygon, numbers bound to edges, mm/px | **not built — Phase 2** |
| Model | Qwen3.5-9B one-shot under grammar · `view_crops` · EUD 4-pass | topology proposals, v2 IR | built; crops/EUD off |
| Model | Qwen3-VL-30B-A3B | stronger reading | declared, not staged |
| Graph | `dimension_binding` · `constraint_graph` | extent by band, patterns, thickness | built; band tolerances unmeasured |
| Kernel | `ir.py` v2 · `feature_cap` · `hole_pattern` · `merge` · `resolve` | assembly, ranks | built |
| Verify | `verify` · `reproject` · `reprojection_masks` | parity, silhouette | built; gate advisory |
| Emit | `emit_cadquery` (AP242) · `emit_dxf` · `emit_drawing` | manufacturing truth | built |
| Loop | `best_of_n` · targeted re-ask | test-time compute against the renderer | built / not built |
| Data | `stl_ground_truth` · `run_stl_gate` · `hitl_metrics` · `synth_drawings` | the instruments | built; corpus thin |
| Trace | `extraction_record` · engineering trace | every attempt, every decision | built |

### 3.4 The model plane

One model reads; it never owns a number. Today that is Qwen3.5-9B on the Spark alias
`factory-vlm`, one-shot, whole sheet, grammar-bounded. The target: the same model (then the
30B-A3B after an A/B on the STL gate) reading **per view crop** with the page as context,
under the grammar, emitting v2 — paths, an add/cut tree, patterns as one feature — with
best-of-N selected by the re-projection score when confidence is low. The genius (26B)
stays the JA-depth QA reverifier. Fine-tuning comes last and only on the synthetic
flywheel with the fidelity fix (pattern callouts, JIS style), gated on real goldens.

### 3.5 The data plane

Three instruments, in order of cost: **STL pairs** (a customer's own machined part — the
decisive negative, zero labelling), **verified goldens** (`hitl_metrics`, the facet
accuracy — 5–10 min each), **synthetic pairs** (unlimited, honest by construction, wider
than the renderer's natural output). Handwriting gets its first labelled set from the 26
standard-tier faxes. Every threshold in this document is calibrated from one of the three,
never chosen.

### 3.6 Invariants (unchanged)

Deterministic extractors own coordinates; the model never draws them. OCR owns printed
numbers; model readings are proposals. Missing or conflicting → clarify, never a default.
The kernel's STEP is the only manufacturing truth. 100 % on-prem. Readiness is
server-derived; `operator_confirmed` never softens a shape gate.

---

## 4. The plan — six phases, each with a gate

### Phase 0 — turn switches into numbers (days; the box, not code)

1. Deploy the OCR engine eviction on the box; re-run `normaldrawing_2`.
2. Start the factory API with `FACTORY_ALLOW_SWITCH_OVERRIDES=1` and run **one command**:
   `python eval/phase0_ab.py --pairs <folder> --jobs-dir <FACTORY_DATA_DIR>`. It runs the
   STL gate under the four configs (crops 0/1 × EUD 0/1) without restarting the API — each
   config travels on the upload header and is stored on the job — and writes
   `phase0_report.md`. Same seeds; passes are comparable.
3. The report reads the records, not the score: `grammar` + `schema_violations` (enforced /
   refused / ignored), `crops` (did the model double-count → `already_enumerated`,
   `feature_cap`), `extent_binding` (did regions carry bboxes; did bands bind),
   `vector_pdf` (which inputs are vector), `reprojection.min_iou` on every readable page,
   and whether the PASS/FAIL IoUs separate — it refuses to suggest a threshold when they
   do not.
4. Verify 10 of the 25 golden stubs. Ask the customer for 15–20 more drawing + STL pairs
   across tiers.

**Exit:** a per-switch verdict, an IoU distribution with n ≥ 10, and a corpus of ≥ 20 pairs.

### Phase 1 — calibrate and harden what exists (1–2 weeks)

* `MIN_VIEW_IOU` from the distribution → `FACTORY_REPROJECTION_GATE=hard`.
* Crops and EUD: default on if the A/B is positive, else off with the reason recorded.
* Band tolerances (30 % / 35 %) and the cap's overrun rule tuned on the pairs.
* The open resolver case: a tiny OCR guess overwriting a good vision entity when no labeled
  dim exists (`normal_1`-shaped) — fix with the corpus in hand, not by intuition.
* Multi-page: first- vs third-angle stays undecided by design; the solver needs a shared
  axis, which position gives.

**Exit:** hard silhouette gate live; ≥ 3/5 of the original pairs PASS the STL gate; zero
false-ready on all pairs.

### Phase 2 — the ink lane on raster (2–3 weeks; the hard-drawing unlock)

The vector lane proves the value of exact geometry; most customer sheets are scans. Build
the raster equivalent, deterministic and OpenCV-only:

1. **Segments:** LSD/FLD line detection → merge collinear axis-aligned runs → snap to the
   page's dominant axes (rotated scans deskewed first).
2. **Loops:** chain segments into closed loops → the outline as a POLYGON (replaces the
   13-corner contour in `reprojection_masks` and `dimension_binding`).
3. **Dimension lines:** a thin line between two extension lines with arrowheads (or
   ticks) at both ends → a *measured span* in pixels with a direction.
4. **Binding:** each OCR text region to the dimension line it sits on (nearest, parallel,
   centred) → the number now names a span. One binding gives **mm/px**; every other span
   becomes a cross-check, and a wrong outline size fails visibly instead of resolving.
5. **Holes:** circles inside the outline at the recovered scale, matched to `n-φD`.

**Exit (goldens):** outline polygon IoU ≥ 0.9 against the hand-verified outline; extent
binding precision ≥ 95 %; recovered scale within 2 % where a span is bound; the 991-class
error impossible by construction (a magnitude never wins over a bound span).

### Phase 3 — multi-view, sections, multi-part (2–3 weeks)

* Wire `view_fusion`: the view sharing an axis with the primary supplies depth; a feature
  dimensioned in two views must agree or is a `view_conflict` clarify.
* Section views (hatch detection exists) supply blind depths, counterbores, wall thickness.
* **Multi-part sheets:** crop per part from ① marker positions and view clusters; one
  extraction per crop; the catalog becomes real regions, not text spans (closes `complex_2`).
* Thick parts (`normal_1`-shaped): a side-view depth beats a title-block gauge for the
  extrude; `merge` stops assuming sheet metal when the side view says block.

**Exit:** standard-tier goldens ≥ 60 % ready; `complex_2`-class sheets produce a per-part
IR; no view is mis-named (position roles only, as designed).

### Phase 4 — model and data, in parallel from Phase 1 (2–4 weeks elapsed)

* Stage Qwen3-VL-30B-A3B on the box with **measured** KV terms; A/B on the STL gate with
  crops on. Adopt only on a measured lift.
* Fix the synthetic flywheel's fidelity gap (pattern callouts, JIS dimensioning style);
  QLoRA the VLM on drawing → v2 IR with crops in the nightly window; gate on real goldens
  (≥ +15 facet points on the real val set).
* OCR recogniser fine-tune on rotated crops (synthetic + the 50 real).
* Handwriting: label the 26 faxes; measure the EUD handwriting pass for the first time;
  pen overlays in the synthetic set.

**Exit:** the numbers above; handwriting has a baseline; the 30B decision is written down.

### Phase 5 — closure and output (1 week)

* Best-of-N (built) selected by the re-projection score once the mask is a polygon.
* Targeted re-ask: a divergent view region → one small VLM question, not a re-extract.
* Drawing output to PDF with the JA/EN title block; the round-trip self-test (our drawing
  re-ingests to the same feature tree).

**Exit:** best-of-N never lowers verified accuracy; round-trip IR matches on all goldens.

### Phase 6 — release gates (continuous)

Tier gates stay as declared: easy ≥ 80 % / standard ≥ 60 % / complex ≥ 40 % ready, **zero
false-ready** throughout, and the STL gate as the final arbiter: a green row is "not yet
distinguished", the silhouette is what makes it a PASS.

---

## 5. Acceptance gates — one table

| Phase | Gate | Instrument |
|---|---|---|
| 0 | four A/B runs read; IoU distribution n ≥ 10; ≥ 20 pairs | `run_stl_gate`, extraction records |
| 1 | hard silhouette gate; ≥ 3/5 original pairs PASS; zero false-ready | STL gate |
| 2 | outline IoU ≥ 0.9; binding precision ≥ 95 %; scale ± 2 % | goldens + `hitl_metrics` |
| 3 | standard ≥ 60 %; per-part IR on multi-part sheets | tier eval + STL gate |
| 4 | +15 facet points real val; handwriting baseline; 30B verdict | `eud_accuracy`, STL gate |
| 5 | best-of-N monotone; round-trip on all goldens | `cad_eval`, re-ingest |
| 6 | tier gates; zero false-ready | tier eval + STL gate |

---

## 6. Risks and the decisions that are yours

* **Defaults flip only on measurement.** Crops, EUD, re-read, the hard gate, the 30B: each
  waits for its Phase-0 number. Flipping early trades an unknown for a guess.
* **Not-to-scale sketches.** Hand faxes are not to scale; the ink lane's mm/px and the
  silhouette check must degrade to advisory on them. `dispatch` needs a "sketch" verdict —
  from the absence of a title block and straightness statistics, measured in Phase 2.
* **Projection convention.** First vs third angle is not guessed; a sheet that does not say
  and does not share an axis stays a clarify. That is a product stance, not a bug.
* **Multi-part is a product decision** as much as a pipeline one: one job per part, or one
  job with a part selector (the catalog exists). Phase 3 assumes the selector.
* **Time on the box.** Phases 0, 1 and 4 are box-bound. Nothing here can be measured from
  the laptop, and the plan says so where it applies.

---

## 7. What is needed from outside the code

1. Fifteen to twenty drawing + STL pairs from the customer, across tiers.
2. Two hours of an engineer to verify ten golden stubs.
3. Box access for the Phase-0 runs and the OCR patch deploy.

---

## Appendix A — the switches (all in `deploy/product/docker-compose.yml`)

| Flag | Default | Meaning |
|---|---|---|
| `FACTORY_VLM_JSON_SCHEMA` | `json_schema` | grammar on the VLM; `json_object` legacy; `off` |
| `FACTORY_FEATURE_CAP_MAX` | 20 | ceiling when the sheet carries no hole callout |
| `FACTORY_VIEW_CROPS` / `_MAX` | 0 / 4 | per-view crops to the extractor |
| `FACTORY_EXTENT_BINDING` | 1 | plate extent by dimension band |
| `FACTORY_CALLOUT_REREAD` | 0 | full-resolution re-read of unresolved callouts |
| `FACTORY_VECTOR_PDF` | 1 | exact ink from vector PDFs |
| `FACTORY_REPROJECTION_GATE` | `advisory` | `hard` once `MIN_VIEW_IOU` is calibrated |
| `FACTORY_EDGE_SCORER` | 0 | the ink arbitrates resolver ties |
| `FACTORY_EUD` / `_MULTIPASS` | 0 / 0 | understand-first lane, four-pass variant |

## Appendix B — file map of this week's additions

```
kernel/factory_kernel/feature_cap.py          the cap
kernel/factory_kernel/dimension_binding.py    extent by band
kernel/factory_kernel/hole_pattern.py         + expand_pattern_features
kernel/factory_kernel/merge.py                + _orient_extent_pair
kernel/factory_kernel/ir_from_constraints.py  per-axis sources, W×H grid guard
vision/sketchir_grammar.py                    the grammar and its conformance check
vision/view_crops.py                          per-view crops and labels
vision/callout_reread.py                      the re-read reader
vision/vector_pdf.py                          exact ink, regions, §6 sidecar
vision/skills/cad_extraction.md               v2 section + L-bracket example
```
