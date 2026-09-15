---
title: CV injection — architecture review & design
tags:
  - factory
  - architecture
  - planning
---

# CV injection — architecture review & design

> **Superseded 2026-09-14.** Qwen runs on every drawing. `_finalize_pipeline_a` and the
> skip threshold / skip-score this design assumes no longer exist. Live map:
> [`FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md).

**Date:** 2026-07-20 · **Status:** historical design (skip gate gone) · **Basis:** code trace of
`projects/shinrai/factory/`, the [X-004 experiment](experiment-log.md), and the
[68-drawing runs](benchmark-history.md).

Companion docs: [technical assessment](factory-assessment.md) ·
[backlog](factory-backlog.md) · [known issues](known-issues.md) ·
[lessons learned](lessons-learned.md).

---

## 1. Diagnosis: confirmed, but incomplete — and the difference changes the fix

The stated diagnosis is **correct**: `_finalize_pipeline_a` returns `None` whenever
`pa.skipped_vlm` is false (`factory_pipeline.py:378-379`), and `skipped_vlm` is set
only when `report.ok and qa.ok and combined_conf >= MIN_CONF` (`pipeline_a.py:315-323`).
Capping CV confidence at 0.45 to keep it from bypassing verification therefore
guarantees its IR is discarded. Verified.

But acting on that diagnosis alone would produce **the wrong fix**. The obvious
response — "make Pipeline A's result survive" — is wrong for two reasons:

1. It would require either raising CV confidence above `MIN_CONF` (destroying the
   safety property that keeps a proposal lane from bypassing verification) or adding a
   second survival path (two ways for a Pipeline A result to become final, which is a
   correctness hazard around the moat).
2. **It is unnecessary**, because a CV transport channel that already survives into the
   VLM lane exists today.

### The channel that already works

```mermaid
flowchart TB
    S["_stamp_cv_circles()<br/>factory_pipeline.py:520"] -->|payload.metadata| B{lane branch<br/>line 596}
    B -->|Pipeline A| PA["pipeline_a → merge_sketch_ir<br/>pipeline_a.py:245"]
    B -->|VLM| VL["vision → merge_sketch_ir<br/>factory_pipeline.py:656/706"]
    PA --> M["merge.py:581-584<br/>copies cv_circle_count + cv_circles<br/>onto the final IR"]
    VL --> M
    M --> V["verify.py:350<br/>expected = max(ocr, cv)<br/>→ feature_count_underfit"]
    V --> OUT[final SketchIR]
    style S fill:#2d6a4f,color:#fff
    style M fill:#2d6a4f,color:#fff
    style V fill:#b7791f,color:#fff
```

`_stamp_cv_circles` runs at **line 520, before the lane branch at line 596**, so it
reaches both lanes. `merge_sketch_ir` is called on the VLM's IR
(`factory_pipeline.py:656, 706, 773`) and copies `cv_circle_count` / `cv_circles` onto
the merged result (`merge.py:581-584`). `verify.py:350` then reads it.

**So CV already influences the final IR today — as a critic, never as a contributor.**
It can raise `feature_count_underfit` when the model under-enumerates holes
(`verify.py:350-353`: `expected_features = max(ocr_expected, cv_expected)`), but no code
path ever turns a detected circle into a feature.

> **The architectural gap, stated precisely:** CV has **veto power** but no
> **constructive power**. The system can say "you missed three holes" and refuse to
> proceed; it cannot say "here are the three holes you missed."

That reframing matters, because the fix belongs in `merge_sketch_ir` — a function both
lanes already call — **not** in rescuing Pipeline A.

---

## 2. Every place CV information is discarded

| # | Location | What is lost | Severity |
|---|----------|--------------|----------|
| **D1** | `_source_pages_stub` (`factory_pipeline.py:121-138`), returned at `:522` | Multi-page documents with unread pages return a fresh IR carrying only `source_pages` — **no `merge_sketch_ir` call**, so every `cv_*` key is dropped. This return is *before* both lanes. Hits the `source_pages_unread` cluster (23 of 68) | **S1** |
| **D2** | `_finalize_pipeline_a` (`factory_pipeline.py:378-379`) | The entire Pipeline A IR when `skipped_vlm` is false — including the CV-derived outline and part-relative holes from the new `geometry_cv` lane (**K-021**) | **S1** |
| **D3** | `merge_sketch_ir` (`merge.py:581-584`) | Nothing is *lost* here, but nothing is *built*: `cv_circles` is copied as inert metadata and never becomes a feature. **This is the missing constructive step** — the "(injection step)" that has been a parenthetical comment since `factory_pipeline.py:95` | **S1** |
| **D4** | `_stamp_cv_circles` call site (`factory_pipeline.py:519`) | `cv_image = vision_images[0]` — CV only ever looks at **page 1**. On a multi-page set where the drawing is on page 3 (common: order form first, drawing later), CV sees an order form and reports nothing | **S1** |
| **D5** | `_stamp_cv_circles` payload write (`:113-117`) | Only `cx/cy/radius` in **raw pixels** (verified: `circles.py` returns `found[0]` HoughCircles output unscaled). No page dimensions, no outline bbox, no DPI — **so nothing downstream can convert a CV position into millimetres even if it wanted to.** A hard blocker for injection | **S1** |
| **D6** | `parse_drawing_page[s]` → IR | `DrawingParseResult.metadata` (carrying `cv_outline_found`, `cv_hole_count`, aspect) is folded in at `engineering_parser/__init__.py:66` but **only `parse.metadata["pages"]` is ever consumed** (`pipeline_a.py:246-258`). The pixel-measured outline is dropped at the `PipelineAResult` boundary in every VLM-bound case | S2 |
| **D7** | `extract_sketch_ir` (`extract_sketch.py:532-577`) | The VLM request is `SYSTEM_PROMPT + USER_PROMPT + images` — **no payload, no OCR, no CV**. The model is never told what the deterministic detector already found, so it cannot be steered toward missed features, and no post-processing re-reads `cv_circles` | S2 |
| **D8** | `_apply_ocr_to_ir` ordering (`merge.py:558` vs `:583`) | The existing OCR→hole injection template runs **before** `cv_circles` is copied onto the IR, so the template cannot see CV data even if reused as-is. Reuse requires reordering | S2 |

Two facts make this table actionable:

- **D5 makes the others academic.** Without a scale anchor, injection is arithmetically
  impossible. It must be fixed first.
- **`cv_circles` has exactly zero readers anywhere in the tree** (only `cv_circle_count`
  is read, by `verify.py:224-235`). Full hole topology is already computed, merged onto
  the final IR, and persisted — and never consulted. **This is the single most
  load-bearing dangling hook in the pipeline**, and the reason this work is an
  integration task rather than a detection task.

!!! note "The documented reason injection was never built — and why it should be revisited"
    `docs/CV-DETECTION-PIPELINE.md:139-152` records injection as *"investigated, and NOT
    built (measured blocker)"*, gated on CV's **57 % exact-count** precision (7 over, 10
    under on 40 drawings) and the absence of a labelled corpus. That reasoning was sound
    for a lane that would *replace* model output. It does not hold for a lane that
    *proposes* into a merge whose result is adjudicated by deterministic verify: there,
    **recall is the operative bar and exactness is verification's job** — over-count is
    caught by `feature_count_underfit` and the honesty scorer, and under-count is no
    worse than today's zero. The corpus objection remains valid and is why **F-014
    (golden labelling) runs in parallel**, not after.

---

## 3. Does the intended architecture already exist?

**Partially — and the existing half is the harder half.**

| Layer | Status | Evidence |
|---|---|---|
| Detection | ✅ Exists, validated | `circles.py` HoughCircles, 92 % recall on ParaCAD; new `geometry_cv.py` adds outline + part-relative holes, 25 tests |
| **Transport** (CV → final IR, both lanes) | ✅ **Exists and works** | `_stamp_cv_circles` → payload → `merge.py:581-584` → IR metadata |
| **Critic** (CV challenges the model) | ✅ **Exists and works** | `verify.py:350` `max(ocr_expected, cv_expected)` → `feature_count_underfit` |
| **Scale anchor** (px → mm) | ❌ Missing | No page size, DPI or outline bbox is stored (**D5**) |
| **Constructive injection** (CV → features) | ❌ Missing | No writer of `features` from `cv_circles` anywhere in the tree |
| **Provenance** (per-feature source) | ❌ Missing | No `source`/`origin` field on IR entities or features |
| **Conflict resolution** (OCR vs CV vs VLM) | ⚠️ Partial | Precedence exists for *numbers* (`resolve_authoritative_thickness`, `sanitize_plate_extrude`); nothing for *geometry* |

So: **do not design from scratch.** Extend the channel that already carries CV to the
final IR, add the two missing primitives (scale anchor, provenance), and implement the
constructive step inside `merge_sketch_ir`.

---

## 4. The design

### 4.1 Principle — establish the frame, then populate it

The insight that makes this safe and simple:

> **CV never needs to know millimetres. It needs someone else to establish a coordinate
> frame, and then it places features inside that frame.**

Whichever lane wins produces a plate with mm extents — OCR via `ir_from_constraints`, or
the VLM via `extract_sketch`. That plate **is** the frame. CV supplies positions as
fractions of the part's bounding box; injection maps those fractions into the frame's
millimetres. No CV-authored number ever enters the IR.

This preserves the TRUST law exactly as written in `circles.py:9-10` — *"CV owns COUNT
and POSITION (topology, vision's domain) — never the diameter VALUE, which stays OCR's
authority."*

### 4.1a There is already an injection precedent — follow it

`merge.py:472-500` **already injects a feature**: when vision found no hole but OCR
carries a plausible φ, it creates a hole centred on the first rect. So "a non-VLM source
contributes a feature through the merge layer" is an established, shipped pattern in
this codebase — CV injection is the same move with a different source, not a new
architectural concept. Model CVI-5 on that code path.

Two more assets to reuse rather than reinvent:

- **`_value_in_ocr` (`merge.py:364`)** is the existing corroboration primitive (±3 %
  token match against OCR). Use it as the corroboration test instead of inventing one.
- **`metadata` is free-form** (`ir.py:221`) and survives `model_validate`, so a
  provenance map keyed by entity id adds provenance with **zero schema change**.
  `cv_circles` is already carried to the IR (`merge.py:583`) and read by nothing —
  free real estate.

!!! danger "Two traps that will silently break the implementation"
    **1. Do NOT tag uncorroborated CV geometry into `metadata["fabricated_dimensions"]`.**
    That key is wired to a **hard** `synthetic_dimension` blocker (`verify.py:309-318`)
    *and* to a 0.18 honesty penalty (`geometry_honesty.py:68`). Tagging injected
    geometry there would hard-block every drawing CV touches. Uncorroborated needs its
    **own** metadata key and its **own** honesty reason.

    **2. New clarify codes fail CLOSED.** `clarify_policy.is_hard` returns True for any
    code that matches no soft stem (`clarify_policy.py:87`). A new
    `hole_count_conflict` would therefore become a **hard blocker** by default. Either
    add it to `_SOFT_STEMS` deliberately, or name it to contain an existing soft stem
    (e.g. `hole_position_conflict`). This must be a conscious decision, not an accident.

!!! warning "`normalize_holes_in_plate` can destroy injected positions"
    `hole_normalize.py:61` re-spaces **all** holes evenly on the plate midline as soon
    as *any* hole falls outside the rect. Injected CV holes carry measured positions;
    one bad detection could trigger wholesale redistribution and silently replace every
    accurate position with an evenly-spaced guess — turning CV's core contribution into
    exactly the fabricated layout it was meant to prevent. CVI-5 must either run
    injection **after** normalisation, or mark CV-sourced holes exempt from
    redistribution and let `holes_off_plate` clarify instead.

### 4.2 Where injection happens

**Inside `merge_sketch_ir`, as a new final stage**, after the existing thickness and
sanitisation rules and before the IR is returned. Rationale:

- Both lanes call it (`pipeline_a.py:245`; `factory_pipeline.py:656, 706, 773`), so one
  implementation covers every path — including the VLM path where the failure occurs.
- It already receives the payload carrying `cv_*` metadata, so no new plumbing.
- It already owns cross-source precedence for numbers, so geometry precedence belongs
  in the same place rather than a second, competing authority.
- It runs **before** `verify`, so every injected feature is adjudicated by the
  deterministic gate. Injection can never bypass verification because it happens
  upstream of it.

D1 additionally requires `_source_pages_stub` to route through `merge_sketch_ir` (or to
stamp the CV metadata itself), so multi-page documents stop discarding CV entirely.

### 4.3 What is injected

Extend the payload stamp from bare circles to a **CV geometry record**:

```jsonc
"cv_geometry": {
  "page": 3,                          // D4: which page CV actually looked at
  "image_size_px": [2480, 3508],      // D5: the scale anchor
  "outline": {
    "px_bbox": [310, 240, 1890, 1420],
    "normalised_points": [[0.0,0.0], [1.0,0.0], ...],
    "is_rectangular": true,
    "aspect": 1.34                    // measured shape — CV's legitimate authority
  },
  "holes": [
    {"u": 0.25, "v": 0.5, "radius_frac": 0.031, "confidence": 0.86}
  ],
  "detector": {"version": "hough-v2", "accumulator": 150, "verified": true}
}
```

`u`/`v` are positions **inside the outline bbox**, so they are scale-free and survive
any later re-dimensioning of the plate.

### 4.4 How confidence is represented

Three levels, deliberately distinct:

1. **Detector confidence** (per feature) — from Hough accumulator support and ring
   verification. Governs *whether* a feature is proposed at all.
2. **Corroboration state** (per feature) — `corroborated` when an independent lane
   agrees (OCR hole count matches, or the VLM already modelled a hole within tolerance
   of the same position); `uncorroborated` otherwise.
3. **Lane confidence** (per IR) — unchanged; CV-originated IR stays capped below
   `MIN_CONF` so it can never bypass the VLM. **This property is not relaxed by this
   design** — injection makes CV contribute *through* the merge, not *instead of* the
   model.

Provenance is carried in IR metadata rather than on the entity schema — verified safe:
`SketchIR.metadata` is free-form `dict[str, Any]` (`ir.py:221`) and survives validation,
so this needs **no schema change and no validator risk**:

```jsonc
"metadata": {
  "geometry_provenance": {
    "h1": {"source": "vlm",      "corroborated": true},
    "h2": {"source": "cv",       "corroborated": false, "detector_confidence": 0.71},
    "plate": {"source": "ocr"}
  },
  "cv_injected_feature_count": 2,
  "geometry_uncorroborated": ["h2"]     // NOT `fabricated_dimensions` — see trap 1
}
```

`geometry_uncorroborated` is a **new** key with a **new**, non-blocking honesty reason.
It must not reuse `fabricated_dimensions`, which is a hard blocker.

### 4.5 Conflict resolution — the precedence law

| Quantity | Authority | Rationale |
|---|---|---|
| **Any dimension value** (width, height, thickness, Ø) | **OCR first, VLM second, CV never** | CV cannot read; existing `resolve_authoritative_thickness` / `harvest_sheet_thickness` precedence stands unchanged |
| **Part outline shape** (polygon, corner count) | **CV first**, VLM second | CV measures pixels; the VLM guesses shape and is known to emit degenerate outlines |
| **Feature count** | **max(OCR callout, CV count)**, already implemented at `verify.py:350` | Under-enumeration is the measured failure mode; over-count is caught by verification |
| **Feature position** | **CV first**, VLM second | CV localises deterministically; VLM bbox accuracy measured ≈1.5 %, which is why the TRUST law forbids VLM coordinates |
| **Feature identity/type** (hole vs counterbore vs slot) | **OCR first**, VLM second, CV never | Type is semantic, not geometric |
| **Scale / frame** | **OCR first, VLM second** | CV supplies only the aspect ratio |

**Disagreement rule.** When CV and the VLM both claim a feature within
`merge_dist` of each other → one feature, VLM's type + OCR's diameter + **CV's
position**, marked `corroborated`. When CV claims a feature the VLM does not →
inject as `uncorroborated`. When the VLM claims one CV does not see → **keep the
VLM's** (CV recall is 92 %, not 100 %; deleting model output on a detector miss
would be a regression) and mark it `cv_unconfirmed`.

**Never silently resolve a contradiction in counts.** If CV and OCR disagree on the
count by more than the existing ±1 taxonomy slack, that is a `hole_count_conflict`
clarify — an operator question, not an averaged guess.

### 4.6 How deterministic verification remains the authority

Four structural guarantees, none of which are policy:

1. **Injection happens upstream of `verify`.** There is no code path from injection to
   a final IR that does not pass through `verify_sketch_ir`.
2. **CV cannot raise lane confidence.** `CV_FALLBACK_CONF` stays below `MIN_CONF`, so a
   CV-shaped IR can never satisfy the VLM-skip gate.
3. **Uncorroborated geometry cannot be quote-ready.** `geometry_honesty` gains a reason
   — an IR whose load-bearing geometry is wholly `uncorroborated` is not
   `quote_ready` regardless of verify score. This is the direct guard on the
   false-ready invariant.
4. **False-ready = 0 is a release gate, not a metric.** Any injection change that moves
   it off zero fails, whatever it does to entity recall.

---

## 5. Implementation plan

Ordered so that each task is independently verifiable and the risky one lands last.

### CVI-1 · Stamp a scale anchor and the detected outline
- **Objective.** Extend `_stamp_cv_circles` → `_stamp_cv_geometry`: record page index,
  image pixel size, outline bbox + normalised polygon, and per-hole part-relative
  `u`/`v` with detector confidence.
- **Files.** `vision/factory_pipeline.py` (`_stamp_cv_circles`),
  `vision/engineering_parser/geometry_cv.py` (already produces this).
- **Dependencies.** None. **Complexity.** Low (~0.5 d).
- **Risks.** Payload size growth; keep the polygon simplified. Must remain fail-open —
  no OpenCV → stamp nothing, exactly as today.
- **Expected benchmark effect.** None directly. **This is the prerequisite that makes
  every later task arithmetically possible** (D5).

### CVI-2 · Detect on the drawing page, not page 1
- **Objective.** Run CV on the page most likely to be the drawing (highest outline
  area / line density across rendered pages), and record which page won.
- **Files.** `vision/factory_pipeline.py:519`, `vision/engineering_parser/__init__.py`
  (multi-page fuser already picks the largest outline).
- **Dependencies.** CVI-1. **Complexity.** Low (~0.5 d).
- **Risks.** Cost — CV on every page of a 21-page set. Cap at `FACTORY_MAX_SKETCH_PAGES`.
- **Expected effect.** Unblocks CV on the **27 multi-page documents (40 % of corpus)**
  where it currently inspects an order form.

### CVI-3 · Preserve CV through the multi-page stub (D1)
- **Objective.** `_source_pages_stub` must carry `cv_*` metadata (route through
  `merge_sketch_ir`, or stamp explicitly).
- **Files.** `vision/factory_pipeline.py:121-138, 522`.
- **Dependencies.** CVI-1. **Complexity.** Low (~0.5 d).
- **Risks.** Low. The stub stays a clarify; only its metadata gets richer.
- **Expected effect.** The `source_pages_unread` cluster (23 samples) begins reporting
  what CV saw, turning an opaque stub into an informative one.

### CVI-4 · Provenance model
- **Objective.** `metadata.geometry_provenance` per entity/feature id; helper API in the
  kernel; `geometry_honesty` reason for wholly-uncorroborated geometry.
- **Files.** `kernel/factory_kernel/merge.py`, `kernel/factory_kernel/verify.py`,
  `eval/run_ai_test_eval.py` + `benchmark/metrics/geometry_honesty.py` (**fix the
  duplication first — F-002**).
- **Dependencies.** CVI-1. **Complexity.** Medium (~2 d).
- **Risks.** Two copies of the honesty scorer will diverge under this change — that is
  precisely why F-002 is a prerequisite, not a nicety.
- **Expected effect.** No metric movement; it is the **guard** that lets CVI-5 ship
  without endangering false-ready.

### CVI-5 · The constructive injection step
- **Objective.** In `merge_sketch_ir`, after existing rules: if the IR has a plate with
  mm extents and the payload has `cv_geometry`, map CV holes into the plate frame,
  match against existing features by position, inject unmatched ones with provenance,
  and adopt CV's outline polygon when the model's is degenerate.
- **Files.** `kernel/factory_kernel/merge.py` (new module `cv_inject.py` imported by it),
  `kernel/tests/`.
- **Dependencies.** CVI-1, CVI-4. **Complexity.** **High (~1 w).**
- **Pattern to follow.** `merge.py:472-500` (OCR φ → injected hole) is the shipped
  precedent; mirror its structure and its conservatism. Note it currently centres the
  hole on the rect **because it has no position source** — CV is exactly that missing
  source, which is why the two compose rather than compete.
- **Ordering constraint (D8).** That template lives inside `_apply_ocr_to_ir`
  (`merge.py:558`), which runs **before** `cv_circles` is copied onto the IR
  (`merge.py:583-584`). CVI-5 must either run as a stage *after* the copy, or move the
  copy earlier. Reusing the template in place, unchanged, cannot work.
- **Risks.** **The highest-risk change in this plan.** Injecting geometry can fabricate
  a plausible wrong part. Mitigations: diameter must come from OCR or the feature is
  not injected (only clarified); position matching tolerance derived from plate size,
  not absolute; every injected feature `uncorroborated` until an independent lane
  agrees; hard gate on false-ready = 0.
  **Specific hazard:** sequence against `normalize_holes_in_plate`
  (`hole_normalize.py:61`), which re-spaces *all* holes on the midline when any one is
  outside the rect — it can silently overwrite every injected position with an
  evenly-spaced guess. Inject after normalisation, or exempt CV-sourced holes.
- **Expected effect.** The first task that can move `no_entities` and entity recall.
  Target: `no_entities` −15 points or better, hole-count recall +20 points, **false-ready
  unchanged at 0**.

### CVI-6 · Conflict clarifies
- **Objective.** A conflict code when CV and OCR disagree beyond slack; surface
  `cv_unconfirmed` model features to the operator.
- **Files.** `kernel/factory_kernel/verify.py`, `clarify_policy.py`, FE clarify strings.
- **Dependencies.** CVI-5. **Complexity.** Low-medium (~1 d).
- **Risks.** Clarify-rate inflation — must be measured, since a clarify the operator
  cannot act on is worse than none.
  **Must-do:** register the new code in `_SOFT_STEMS` (`clarify_policy.py:22-41`) or name
  it to contain an existing stem. `is_hard` **fails closed** (`:87`), so an unregistered
  `hole_count_conflict` becomes a hard release blocker on every drawing where CV and OCR
  differ by one — which is most of them.
- **Expected effect.** Clarification quality up; no direct ready-rate movement.

**Deliberately not in this plan:** raising `CV_FALLBACK_CONF`, adding a second survival
path for Pipeline A, or letting CV author any dimension. Each would trade the
false-ready invariant for benchmark movement.

---

## 6. Experiments

Ablations share one corpus, one SHA, pinned sampling. **Every arm reports false-ready;
any arm that moves it off zero is a failure regardless of other metrics.**

### Metric set

| Metric | Definition | Why |
|---|---|---|
| **Entity recall** | IRs with ≥1 entity / total | The headline gap (33/68 have none) |
| **`no_entities` rate** | Share raising the code | Direct measure of the dead-end cluster |
| **Hole-count recall / precision** | vs golden, per drawing | CV's core claim is topology |
| **Hole placement accuracy** | p50/p95 centre error in mm | Distinguishes "found holes" from "found holes in the right place" — the failure binary metrics hide |
| **Dimension accuracy** | width/height/thickness rel. error | Guards against CV corrupting OCR's authority |
| **Quote-ready rate** | per tier vs 80/60/40 floors | Release gate |
| **Clarification rate + actionability** | share clarified, and share whose clarify names a specific answerable question | A clarify is only progress if it is answerable |
| **False-ready** | ready with honesty reasons | **Hard gate, must stay 0** |
| **Latency** | p50/p95 per drawing | CV per page has a cost; CVI-2 multiplies it |

### E-5 · Source ablation (the core experiment)

| Arm | OCR | CV | VLM | Purpose |
|---|---|---|---|---|
| A | ✅ | ❌ | ❌ | Deterministic floor — what text alone can do |
| B | ✅ | ✅ | ❌ | **Isolates CV's constructive contribution** |
| C | ✅ | ❌ | ✅ | Today's production baseline |
| D | ✅ | ✅ | ✅ | The proposed architecture |

- **Hypothesis.** D > C on entity recall and hole recall; B > A materially; D ≥ C on
  dimension accuracy (CV must not corrupt numbers).
- **Prediction (on record).** D − C on entity recall will be **large on multi-page
  documents and small on single-page**, because single-page already has working OCR.
  If D ≈ C overall, the binding constraint is the doc lane, not geometry — and E-1
  (pixelrag) becomes the priority instead.
- **Failure criterion.** D shows any false-ready, or dimension accuracy regresses vs C.

### E-6 · Injection ablations
Sub-arms on D: outline-only · holes-only · both; matched-only vs unmatched-injected;
adopt-CV-outline on/off. Isolates which injected element pays.

### E-7 · Confidence-threshold sweep
Detector accumulator {40, 80, 120, 150} × injection confidence floor {0.5, 0.7, 0.9},
scored on hole recall/precision **and false-ready**. Note the measured hazard: the
production default 150 finds nothing on thin-line renders (**K-020**), so this must be
swept on **real labelled drawings only** — synthetic fixtures will give the wrong answer.

### E-9 · Does telling the VLM what CV found change its output? *(cheap, run before any model comparison)*
- **Problem.** A-5: `extract_sketch_ir` is blind to OCR and CV. Every model comparison
  to date measures models working blind.
- **Hypothesis.** Supplying "a deterministic detector located N circular features near
  these relative positions — account for each" raises the model's own feature recall,
  possibly enough to reduce how much injection has to do.
- **Implementation.** One prompt variant, CV context appended; A/B on the same corpus,
  same model, pinned sampling. No architectural change.
- **Metrics.** Model-native hole recall (before injection), `no_entities`,
  hallucinated-feature rate, latency.
- **Success.** Model-native hole recall +10 points with no rise in hallucinated features.
- **Failure.** Hallucination rate rises — the model is inventing to satisfy the hint,
  which is worse than under-enumerating. Abandon prompt-steering and rely on injection.
- **Why before model evaluation.** If steering works, the right comparison is
  *steered* models, not blind ones — and the ranking could differ.

### E-8 · Feature-level confidence
Does per-feature detector confidence predict correctness against golden? If yes, gate
injection on it; if not, per-feature confidence is decoration and a single global
threshold is simpler and more honest.

---

## 7. What must happen before evaluating more vision models

**Recommendation: do not benchmark additional VLMs (Gemma 4 Vision, Pixtral, Molmo,
InternVL, Llama Vision) until CVI-1…5 and F-014 land.** Four reasons, each concrete:

1. **There is no correctness metric on real drawings.** `ai-test-data` has no golden
   geometry (K-003), so a model comparison today ranks models by *quote-ready rate* —
   which is gameable by loosening clarify policy and is not the objective. Any ranking
   produced now would have to be redone.
2. **The architecture currently discards deterministic geometry.** Comparing models
   while the pipeline throws away the non-model signal measures the wrong system. After
   injection, a model's job changes from *sole geometry source* to *proposer among
   several* — which is a different task, and could easily reorder the ranking.
3. **The measurement cannot resolve the differences being claimed.** Hole features moved
   138 → 131 → 167 across three runs with no related code change. Run-to-run variance
   swamps any plausible inter-model delta until F-025 (pinned sampling, bootstrap CIs)
   lands. A model comparison run now would report noise.
4. **The binding constraint may not be the model at all.** 92 % of multi-page documents
   yield no text under `qwen9b`; the production `pixelrag` lane is untested (E-1). If
   the doc lane is the bottleneck, every model scores equally badly and the comparison
   teaches nothing.

**Additional architectural weaknesses found during this review**, added to the roadmap:

- **A-1 (S1): the pipeline has no partial-result contract.** Every lane is
  all-or-nothing — a lane either produces the final IR or is discarded entirely. There
  is no notion of "contribute what you know." This is the general form of K-021 and will
  recur with every future lane (mesh, MOCR, a second VLM). *Recommendation: after CVI-5
  proves the pattern on CV, generalise it to a **contribution protocol** where each lane
  emits typed, provenance-tagged partial facts that merge arbitrates.*
- **A-2 (S2): early returns bypass the merge layer.** `_source_pages_stub`,
  `order_form_clarify_stub` and the photo-dispatch stub each construct IRs directly via
  `parse_sketch_ir`, skipping `merge_sketch_ir` and losing all payload-derived context.
  Any metadata added to the payload is silently absent on those paths.
- **A-3 (S2): no per-entity provenance in the IR.** Nothing records where any geometry
  came from, which makes both conflict resolution and honesty scoring coarse.
- **A-4 (S3): `no_entities` is appended on top of the real reason**, masking root cause
  in every metric that counts it (K-015).
- **A-5 (S2): the VLM is blind to deterministic findings.** `extract_sketch_ir` receives
  only prompts and images (`extract_sketch.py:532-577`) — never the payload, the OCR
  text, or the CV detections. The model therefore cannot be steered toward features the
  detector already located, and cannot be asked to adjudicate a specific disagreement.
  *This is worth fixing before evaluating new vision models:* a model comparison run
  today measures how well each model works **blind**, which is not how any of them would
  be deployed after CVI-5. Feeding CV/OCR context into the prompt is a cheap experiment
  (E-9) that could change the model ranking entirely.

---

## 8. Roadmap

### ✅ Completed
- Deterministic verification + geometry honesty; **false-ready 0 across all runs**
- CV circle detection (92 % ParaCAD recall) · CV transport to final IR · CV as critic
- `geometry_cv` outline + part-relative hole detection, 25 tests
- K-019 labelled JA dimension parsing (measured: `family=unknown` 42 → 33)
- Eval preflight (infra failure can no longer score as model failure)
- Harness doc-context fix (F-001)

### 🔄 In progress
- Documentation of the X-004 root cause (this document)

### ⛔ Blocked
- **CV lane end-to-end value** — blocked on CVI-1…5 (**K-021**)
- **Multi-page geometry** — blocked on CVI-2 (D4) and E-1 (doc lane)
- **Any model comparison** — blocked on F-014 golden data + F-025 statistics
- **Fine-tuning** — blocked on golden data

### ▶ Next engineering tasks (in order)
1. **CVI-1** scale anchor + outline stamp *(prerequisite for everything)*
2. **F-002** single-source `geometry_honesty` *(prerequisite for CVI-4)*
3. **CVI-2** detect on the drawing page · **CVI-3** preserve CV through the stub
4. **CVI-4** provenance + uncorroborated honesty reason
5. **CVI-5** constructive injection *(the payoff, and the risk)*
6. **E-5** source ablation → decides whether geometry or the doc lane is the constraint
7. **F-014** golden labelling *(runs in parallel; gates all correctness claims)*

### 🔬 Future research
Contribution protocol (A-1) · multi-view reconciliation · active learning from operator
clarify answers · genuine-handwriting corpus · fine-tuning · retrieval over past quotes.

---

## 9. Why this ordering

The temptation is to start with CVI-5, because it is the task that moves the number.
That would be a mistake: without CVI-1 the mapping is arithmetically impossible, and
without CVI-4 the first false-ready regression would be invisible until a release gate
caught it — or worse, until a shop floor did.

The measured lesson from X-004 is that a component can be correct, tested, and
completely inert. The ordering above front-loads the plumbing that makes CVI-5
*observable and safe*, and defers the model work until there is a metric worth
comparing on.
