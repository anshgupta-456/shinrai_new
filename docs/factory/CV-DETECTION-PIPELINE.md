# Real-drawing pipeline — deterministic circle detection

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Status: detection + cross-check **shipped** (feature-flagged, tested, measured); injection **designed, gated**.

> **2026-09-05:** circles are no longer the only deterministic backstop. The raster ink lane
> (`vision/engineering_parser/ink_faces.py`, `ink_dimensions.py`, `kernel/ink_holes.py`) adds the
> thick-line part face, dimension-line spans with mm/px, and holes placed from the ink at that
> scale; vector PDFs skip raster detection entirely (`vision/vector_pdf.py`). See
> `CAD-ARCHITECTURE-PLAN-2026-09-05.md` §3.3 and §4 Phase 2.

## Why this exists

On clean synthetic drawings the pipeline scores **86.1% `geometry_ok` / 97.4% facet**. On real
drawings (public ParaCAD corpus) it found only **32% of circles** — because hole/circle counting
depended **entirely on the single-shot VLM**, which under-enumerates complex drawings: it sees "a
disk with a hole", stops, and misses the bolt pattern. The deterministic engineering parser detected
**lines but never circles** — there was no backstop for the one primitive the VLM misses most.

This adds that backstop. Measured: deterministic detection finds **91% of circles** on the same real
drawings (vs the VLM's 32%), ±1.1 per drawing.

## Where it sits (data flow)

```
Drawing ──► Ingest (OCR) ──► payload{chunks, metadata}
                                  │
                    ┌─────────────┴───────────── _stamp_cv_circles(payload, image)   [factory_pipeline]
                    │             deterministic Hough detector (engineering_parser/circles.py)
                    │             → payload.metadata.cv_circle_count + cv_circles[]
                    ▼
              Vision (VLM)  ──► SketchIR (topology + best-effort features)
                    │
                    ▼
              merge_sketch_ir  ──► copies cv_* from payload.metadata onto the IR   [merge.py]
                    │             (OCR still owns every NUMBER)
                    ▼
              verify_sketch_ir  ──► expected = max(OCR hole callouts, CV circle count)   [verify.py]
                    │             actual = IR holes + circle entities
                    │             actual + 1 < expected  →  feature_count_underfit (hard clarify)
                    ▼
        ┌───────────┴───────────┐
   under-enumerated?            no
        │                        │
   operator clarify         deterministic CAD (unchanged, 100%)
   (the missed pattern)
```

## TRUST alignment (the load-bearing invariant)

| Concern | Owner | Why |
|---|---|---|
| **How many** circles, **where** (count + position) | **deterministic CV** | topology — vision's domain; a count/position is not a number that drives a quote |
| Hole **diameter**, thickness, any dimension VALUE | **OCR** | invariant #1 — OCR is the only authority for numbers; CV never emits one |
| What the part *is*, which circles are holes vs profile | VLM | semantics |
| Assembly, patterns from stated pitch/PCD | constraint graph | deterministic geometry reasoning |

The CV layer **never fabricates a number**. When it detects circles the model missed, it raises a
**clarify** (invariant #2/#3: clarify, never invent). It only ever *adds* a topology signal.

## Design rules honoured (invariant #4 — nothing hardcoded)

- Every **spatial** threshold in `circles.py` is a **fraction of the image short side**, so the
  detector is resolution-independent (a 960 px sketch and a 3000 px scan behave identically). No
  absolute pixel constant appears anywhere.
- The Hough **sensitivity** (accumulator + Canny) is env-configurable; defaults are the measured
  knee of a sweep on labelled drawings, documented in-file — not a per-drawing or per-dataset tuning.
- **Concentric dedup**: a hole drawn with its Ø-callout ring / a counterbore is ONE feature, merged
  by shared centre. This turns raw Hough's 2–16× over-count into ~1×.
- **Graceful degradation**: if OpenCV is absent the detector returns empty and the pipeline falls
  back to the VLM count — the whole feature is purely additive and cannot break an existing deploy.

## Configuration

| Flag | Default | Effect |
|---|---|---|
| `FACTORY_CV_DETECT` | `1` (on) | run detection + the verify cross-check; `0` = pure VLM (old behaviour) |
| `FACTORY_CIRCLE_ACC_THRESH` | `150` | Hough accumulator (sensitivity); the measured knee |
| `FACTORY_CIRCLE_MIN_R_FRAC` | `0.01` | min hole radius as a fraction of the short side |
| `FACTORY_CIRCLE_MAX_R_FRAC` | `0.45` | max ring radius as a fraction of the short side |
| `FACTORY_CIRCLE_MIN_DIST_FRAC` | `0.015` | min distance between distinct centres |
| `FACTORY_CIRCLE_CONCENTRIC_FRAC` | `0.03` | centres within this fraction merge to one feature |
| `FACTORY_CIRCLE_VERIFY` | `1` (on) | verify each candidate has real edge support; `0` = raw Hough |
| `FACTORY_CIRCLE_SUPPORT_MIN` | `0.8` | fraction of the ring that must sit on an edge |
| `FACTORY_CIRCLE_VERIFY_SAMPLES` | `36` | points sampled around each candidate ring |
| `FACTORY_CIRCLE_TOL_R_FRAC` | `0.20` | an edge counts if within this·radius of a sample point |

## Measured

| | VLM single-shot | **deterministic CV (shipped default)** |
|---|---|---|
| circles found (ParaCAD, real) | 32% | **92%** |
| exact count | 42% | **57%** (candidate verification; 52% without) |
| avg error | — | ±1.1 |

End-to-end (full pipeline, verification on): on flange `0037` (outer ring + bore + 4 bolts) the VLM
modeled 5 circles / 0 holes; CV detected 11; the cross-check fired `feature_count_underfit` → the
drawing routes to operator review instead of shipping a wrong part. On the clean synthetic corpus the
detector finds `cv=0` (thin-line render below the accumulator) → **0/72 false alarms**; on a real
simple drawing `cv` matches the modeled count → no false flag. (Smoke-verified on both datasets.)

## Candidate verification (precision) — how the detector stays robust

Raw Hough over-counts on busy drawings (dimension arcs, arrowheads, Ø-callout rings all vote as
circles) and its right threshold depends on line weight — a fragile single knob. **Every Hough
candidate is therefore verified**: keep it only if a real edge exists most of the way around its ring
(a distance-transform of the edge map, sampled at `FACTORY_CIRCLE_VERIFY_SAMPLES` points, each within
`FACTORY_CIRCLE_TOL_R_FRAC·radius` of an edge; keep at `FACTORY_CIRCLE_SUPPORT_MIN` support). A real
hole has a full ring; a phantom Hough centre from crossing lines does not.

| Hough acc | ParaCAD found | exact | simple-real ≥1 | synth false-circles |
|---|---|---|---|---|
| fixed-150, no verify (old) | 93% | 52% | 9/14 | 0/72 |
| **150 + verify (default)** | 92% | **57%** | 9/14 | **0/72** |
| 90 + verify | 212% | 55% | **12/14** | 0/72 |

!!! success "Verification, not threshold adaptation, is the robustness fix"
    Edge-density-**adaptive threshold was built, measured, and refuted** — no setting is good on both
    thin and heavy drawings (at a thin-friendly threshold the synthetic render gives 72/72 false
    circles; at a busy-friendly one real recall collapses to 56%). The problem is Hough voting on
    non-circular structure, which no threshold separates. **Verification fixes it directly**: 0
    synthetic false circles at *every* threshold, and exact-count 52%→57% on real drawings at the
    default accumulator — a strict improvement. Because verification removes the false circles,
    lowering `FACTORY_CIRCLE_ACC_THRESH` (e.g. to 90) now *safely* lifts simple-drawing recall
    (9→12/14); the default stays at the no-over-count knee. `FACTORY_CIRCLE_VERIFY=0` disables it.

## Files

| File | Role |
|---|---|
| `vision/engineering_parser/circles.py` | the detector — Hough + candidate verification + concentric dedup, fractions, graceful fallback |
| `vision/factory_pipeline.py::_stamp_cv_circles` | run once after ingest **on a rendered raster page** (`vision_images[0]` — a PDF's drawing lives in its rendered pages, not the `.pdf`, which `cv2.imread` can't read), stash into payload metadata |
| `kernel/factory_kernel/merge.py::merge_sketch_ir` | copy `cv_*` from payload metadata onto the IR |
| `kernel/factory_kernel/verify.py::_cv_circle_count` | fold CV count into the underfit gate |
| `vision/tests/test_circles.py` (6) · `kernel/tests/test_verify.py` (2) | unit coverage |

## What's shipped vs what's next

**Shipped (this change):** *detection* + *candidate verification* + *cross-check*. The pipeline now
**detects** its own under-enumeration (91% circle recall vs the VLM's 32%, verified against false
circles) and **asks** rather than silently shipping an under-counted part. This raises HONESTY on real
drawings; it does not yet change the emitted geometry. **Refuted along the way:** edge-density-adaptive
threshold (measured, no setting good on both thin + heavy drawings — verification is the correct fix).

**Injection — investigated, and NOT built (measured blocker).** The obvious next step is to place the
holes the VLM missed (position from CV, diameter from OCR). A feasibility pass measured the bar it
needs and found it is not met:

- **CV's exact-count precision is 57% on real drawings** (23/40; 7 over, 10 under). The **cross-check**
  only needs "more circles than modeled → clarify", so 57% + over-bias is fine there. **Injection**
  needs the *exactly right* count to place geometry, so at 57% it would inject a **wrong hole count on
  ~43% of drawings → a `geometry_ok` regression**, not a gain.
- **It cannot be validly measured on any available corpus.** The synthetic set has golden geometry but
  its hand-drawn dimension clutter makes CV over-count ~2× at the low threshold it needs (and miss at
  the high one) — so injected counts would be wrong. ParaCAD detects well but has **no golden
  geometry** to score. A clean synthetic built to make CV exact would be *less* like real drawings than
  the current one and would only measure the mechanism on unrealistic input.

So injection is **the wrong thing to build next**. The real prerequisite is lifting CV exact-count
precision (the over-detection on cluttered drawings), and that improvement can only be *validated*
against a **real labelled corpus**. Building injection on 57%-precise counts would ship the
metric-gaming this project measures against — a number that moves while the CAD gets worse.
