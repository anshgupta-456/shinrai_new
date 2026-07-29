---
title: Engineering-Drawing Understanding
date: 2026-07-24
tags:
  - factory
  - vision
  - cad
  - sketchir
  - hitl
---

# Engineering-Drawing Understanding

> **Status:** Implemented (kernel + vision suites green: 132 + 91 tests). Live on the
> default vision path; the rich review UI is behind `NEXT_PUBLIC_SHINRAI_FACTORY_HITL=1`.
> **Date:** 2026-07-24 ·
> Extends [ADR-0002](../adr/0002-sketchir-intermediate-representation.md) via
> [ADR-0006](../adr/0006-engineering-feature-ir.md).

Factory historically behaved as a **dimension extractor**: it read numeric dimensions
reasonably well but did not understand engineering *features*. Chamfers, fillets, slots,
obrounds, counterbores, countersinks, threaded holes, bolt circles, hole patterns,
keyways, pockets, bosses, grooves, tapers, relationships (symmetry/concentricity), and
manufacturing metadata (finish, GD&T, heat treatment, thread specs) never entered the
Engineering IR, so CAD generation silently lost them.

This document is the audit of *where* that information was discarded and the record of the
change that moves Factory from **dimension extraction** to **engineering-drawing
understanding** — recognising engineering entities *before* assigning dimensions, and
carrying every detected feature through review to CAD.

---

## The drawing lifecycle and its loss points

```mermaid
flowchart TD
    IMG[Drawing image] --> OCR[OCR / Unlimited-OCR]
    OCR --> VIS[Vision model + extraction prompt]
    VIS --> IR[Engineering IR — SketchIR]
    IR --> VAL[Validation — verify.py]
    VAL --> CAD[CAD generation — resolve → emit]

    L1["❌ Prompt: 'model counterbore as a plain hole';<br/>'we don't emit fillets'"]:::loss --- VIS
    L2["❌ normalize: every feature flattened to hole;<br/>fillets/chamfer/angle dropped"]:::loss --- VIS
    L3["❌ IR: Feature = hole | rect_cutout only;<br/>Dimension = linear | dia | radius;<br/>no relationships[]"]:::loss --- IR
    L4["❌ verify: all features counted as holes;<br/>no feature gate"]:::loss --- VAL
    L5["❌ resolve: closed switch silently<br/>drops non-hole/cutout features"]:::loss --- CAD

    classDef loss fill:#fde,stroke:#c36,color:#600;
```

Every extraction path — deterministic **Pipeline A**, the understand-first **EUD**, and the
default one-shot VLM — converges on `parse_sketch_ir → verify_sketch_ir → resolve →
emit`. The SketchIR contract was therefore the universal chokepoint: because
`Feature`/`Dimension` were *closed discriminated unions*, a detected `counterbore` did not
merely get ignored — it made `parse_sketch_ir` reject the whole IR.

!!! quote "The tell in the codebase"
    `clarify_policy.py` already listed `chamfer`, `counterbore`, `countersink`, `fillet`,
    `tap` as **soft advisory stems** — proof these features existed in the system *only as
    notes*, never modelled.

---

## Part 1 — Where semantic information was discarded

| Stage | File · function | What was lost |
|---|---|---|
| Vision prompt | `vision/skills/cad_extraction.md` | Schema offered `features:[{kind:"hole"}]` only; the model was *told* to collapse counterbore/countersink/tap → a plain through-hole and route chamfer/fillet to advisory notes. |
| Vision adapter | `vision/extract_sketch.py` · `_normalize_vision_ir` | Line 370 relabelled **every** feature to `kind="hole"`; incomplete corner-radius arcs (fillets) were dropped ("we don't emit fillets yet"); non-`linear/diameter/radius` dims dropped. |
| EUD boundary | `vision/eud_to_sketchir.py` | Dropped "unknown kinds"; dropped `thickness/angle/chamfer` dimensions; demoted chamfer/fillet/bend to plain-text notes; never carried `relationships`. |
| OCR merge | `kernel/factory_kernel/merge.py` | `OcrDimension.kind ∈ {diameter, radius, linear, thickness}`; a `45°` angle was dropped or reclassified as generic `linear`. |
| **IR contract** | `kernel/factory_kernel/ir.py` | `Feature = {hole, rect_cutout}`, `Dimension = {linear, diameter, radius}`, no `relationships[]`. Discriminated-union validation **rejected** any other kind. |
| HITL envelope | `kernel/factory_kernel/engineering_ir.py` | Tracked only `entities/features/dimensions/ops`; `location` (bbox) hardcoded `None`; no linked-dimension / linked-OCR fields. |
| Validation | `kernel/factory_kernel/verify.py` | Counted **all** features as holes; the only kind-check was `rect_cutout`; the readiness gate confirmed CAD *source* was produced, not that features were represented. |
| Pattern detection | `kernel/factory_kernel/hole_pattern.py` | Detected grids/counts (no bolt-circle / PCD), then **expanded patterns into flat individual holes**; parametric semantics survived only as unused metadata. |
| CAD generation | `kernel/factory_kernel/resolve.py` · `emit_*.py` | Closed switch: `HoleFeature→holes`, `RectCutoutFeature→cutouts`, **no else** (silent drop). Emitters built only `.hole()` + rect `.cutBlind()` + five ops. |
| Operator spec | `kernel/factory_kernel/spec_text.py` | Rendered holes + dimensions only; no material/finish/tolerance/feature semantics. |
| Manufacturing tab | `FactoryReviewPanels.tsx` | Read `job.tolerance` (a dimension report), not features — hence empty; no feature data source existed. |

**Single root cause:** the SketchIR discriminated unions were *closed and reject-on-unknown*,
and the vision prompt was written to match them. Everything else was a faithful consequence.

---

## Part 2 — The architecture: open unions + new collections

The philosophy to preserve (from `AGENTS.md`): *OCR owns numbers · kernel owns coordinates ·
vision owns topology · SketchIR is the boundary · verify.py is the final authority · TRUST =
no fabricated geometry.* The change adds **recognition + preservation** without weakening any
gate.

=== "Open the unions (carry, never reject)"

    ```python title="kernel/factory_kernel/ir.py"
    Feature = Annotated[
        Union[HoleFeature, RectCutoutFeature, SemanticFeature],  # (1)
        Field(discriminator="kind"),
    ]

    class SemanticFeature(BaseModel):
        kind: Literal["feature"] = "feature"
        id: str
        feature_type: str            # chamfer|counterbore|slot|thread|bolt_circle|...
        center: Vec2 | None = None
        params: dict[str, Any] = Field(default_factory=dict)
        bbox: list[float] | None = None
        confidence: float | None = None
        source: str | None = None    # ocr|vlm|cv|merge|operator
        status: str = "proposed"     # proposed|verified|modified|rejected|added
        linked_dimensions: list[str] = Field(default_factory=list)
        linked_ocr: list[str] = Field(default_factory=list)
    ```

    1.  `_scrub_invalid_geometry` coerces any feature whose `kind` is not `hole`/`rect_cutout`
        into a `SemanticFeature` **before** validation — so `parse_sketch_ir` never rejects a
        detected feature; it carries it as `proposed`.

=== "New collections"

    ```python title="kernel/factory_kernel/ir.py"
    class SketchIR(BaseModel):
        ...
        relationships: list[Relationship] = Field(default_factory=list)   # NEW
        manufacturing: Manufacturing = Field(default_factory=Manufacturing)  # NEW

    # Dimension union gains a SemanticDimension carrier for
    # angular / thickness / depth / pitch / center_distance / bolt_circle_diameter / chamfer.
    ```

=== "Realize what's tractable, carry the rest"

    ```python title="kernel/factory_kernel/ir.py"
    # Emitters build these as deterministic cuts at a known position:
    REALIZED_FEATURE_TYPES = ("counterbore", "countersink", "slot", "obround", "pocket")

    # Absence of one of these from the solid is a real geometry gap (blocks quote-ready):
    STRUCTURAL_FEATURE_TYPES = (*REALIZED_FEATURE_TYPES, "keyway")
    ```

The four minimal moves:

1. **Unions flip from closed/reject to open/carry.** `SemanticFeature`/`SemanticDimension`
   fallback members + a first-class `relationships[]` and a typed `manufacturing` block.
   Existing `hole/rect_cutout/linear/diameter/radius` items parse unchanged — **strict
   backward compatibility**.
2. **The EngineeringIR v2 envelope becomes the rich semantic layer.** It already carried
   per-element `status/confidence/source/history`; it now also tracks `relationships`, and
   populates `location` (bbox), `linked_dimensions`, `linked_ocr`. This is where "recognise
   engineering entities before assigning dimensions" lives.
3. **CAD stays deterministic and honest.** Emitters realise only the tractable subset
   (`counterbore/countersink/slot/obround/pocket`); every other feature is *carried* for
   review, never silently dropped, and `verify.py` blocks quote-readiness on unrealised
   structural features.
4. **The extraction prompts detect-then-classify.** They now enumerate the full feature /
   dimension / relationship / manufacturing vocabulary — each with an approximate bbox and a
   confidence — before binding dimensions. The "collapse counterbore to hole" rule is gone.

---

## Part 3 — Files changed

| Layer | Files |
|---|---|
| Prompts | `vision/skills/cad_extraction.md`, `vision/skills/engineering_understanding.md`, embedded fallback in `vision/extract_sketch.py` |
| Extraction | `vision/extract_sketch.py` (`_normalize_vision_ir`), `vision/eud.py`, `vision/eud_to_sketchir.py` |
| IR core | `kernel/factory_kernel/ir.py`, `kernel/factory_kernel/engineering_ir.py` |
| Deterministic path | `kernel/factory_kernel/merge.py`, `kernel/factory_kernel/hole_pattern.py` |
| CAD | `kernel/factory_kernel/resolve.py`, `kernel/factory_kernel/emit_cadquery.py`, `kernel/factory_kernel/emit_openscad.py` |
| Validation & spec | `kernel/factory_kernel/verify.py`, `kernel/factory_kernel/spec_text.py` |
| Frontend | `frontend/src/lib/coreClient.ts`, `frontend/src/components/factory/FactoryReviewPanels.tsx`, `frontend/src/app/(shell)/[product]/sketch/page.tsx` |
| Tests | `kernel/tests/test_semantic_features.py`, `vision/tests/test_semantic_normalize.py` |

The Factory API (`api/main.py`, `api/validation.py`) needed **no change** — the new
collections flow through `job.ir` (the raw `model_dump`), the enriched `spec_text`, and the
`GET /jobs/{id}/engineering-ir` envelope endpoint.

---

## Part 4 — Validation impact

The deterministic-validation philosophy is preserved and made **more honest**.

!!! success "The gate got stricter, not looser"
    Before: a plate with a `C5` chamfer + `M8` thread reported `quote_ready` — because those
    features were dropped before `verify.py` ever saw them. After: they are *carried* (status
    `proposed`), so `verify.py` counts them and reacts:

    - **Structural** feature not realisable (e.g. counterbore with missing params) →
      `unrealized_feature` **error** → `review_required`.
    - **Cosmetic** edge feature (chamfer/fillet/thread) → `unrealized_feature` **warn** →
      surfaced, does not block.

`parse_sketch_ir` moves from reject→carry, so previously-fatal IRs now parse — but carried
features are explicitly `proposed`/unrealised, `validated_projection` withholds any
non-`verified` element from CAD, and the new gate ensures an unrealised structural feature
cannot false-pass. Net: no feature is silently dropped, and the previously-invisible failures
become explicit review items.

---

## Part 5 — Benchmark impact

The harness (`benchmark/shinrai_bench`) has metrics `geometry_prf`, `geometry_honesty`,
`eud_facets`, `pipeline_outcome`.

- **Metrics must extend in lockstep** or existing scores regress: if the IR emits chamfers
  the ground truth + matcher don't know, they count as false positives and precision drops.
  The `_v1` geometry scorer and the ground-truth schema must gain the feature vocabulary.
- **`eud_facets` gains measurable facets** — chamfer/thread/counterbore/pattern recall is
  currently unmeasurable (0 by absence); new facets make it a tracked number for the first
  time.
- **`geometry_honesty` is preserved** — carried-but-unrealised features are honest
  (`proposed`), not fabricated solids.
- **The "false-ready" definition must be updated** so a part with unrealised features counts
  as correctly *not* ready — otherwise additive detection reads as a regression.
- A **feature-annotated corpus** is needed to measure recall (extend
  `eval/build_ai_test_manifest.py`).

!!! warning "Not yet implemented"
    The benchmark metric-vocabulary extension is the one audit item deferred: it needs the
    `_v1` scorer extended **and** a labeled feature corpus to be meaningful, and could not be
    validated in the current environment (`shinrai_bench` requires PyYAML, absent here). See
    [Follow-ups](#follow-ups).

---

## HITL: never silently discard a feature

Every detected feature carries `type · confidence · source · status · bbox ·
linked_dimensions · linked_ocr`. Preservation is total:

- low confidence → `status=proposed` (kept, not removed);
- unknown kind → carried as a `SemanticFeature`;
- an invalid corner-radius arc → carried as a `fillet` feature;
- a hole with no readable diameter → a review clarify, never a fabricated diameter.

Only operator-`verified` elements reach CAD, via the unchanged `validated_projection`.

---

## Frontend: the review tabs, populated

The 5-tab review panel (`FactoryReviewPanels.tsx`) now draws from the enriched envelope:

| Tab | Source (after) |
|---|---|
| Geometry | entities + features, **+ a Relationships sub-section** |
| Dimensions | dimensions + ops (incl. semantic dims: angular/thickness/pitch) |
| Document/OCR | `document` block — now shows **revision, part number, and OCR text** (both previously bugged) |
| **Manufacturing** | **detected features from the envelope** (counterbore/chamfer/thread/slot/…) with status + confidence + params + linked dims + full HITL verify/edit/reject; a manufacturing-metadata summary; the dimension-tolerance rows demoted to a secondary section |
| Warnings | verify issues incl. the new `unrealized_feature` gate |

A `◱ bbox` chip surfaces on any element that carries a `location`.

---

## Testing & results

<div class="annotate" markdown>

- **223 tests pass** — 132 kernel + 91 vision — including **20 new tests**
  (`test_semantic_features.py`, `test_semantic_normalize.py`) covering carry / realize / gate
  / envelope / EUD. (1)
- **Zero regressions** — every pre-existing test still passes.
- Verified behaviour: realized counterbore → `cboreHole` in STEP + recess in preview →
  `ok`; counterbore missing params → `unrealized_feature` **error**; chamfer →
  `unrealized_feature` **warn**; `6-ø9 on P.C.D 80` → 6 holes placed on the pitch circle.

</div>

1.  On Windows, run the kernel/vision suites with `PYTHONUTF8=1`. Nine `emit_golden`
    "failures" without it are only the local cp1252 read of the em-dash in golden `.scad`
    files; they pass natively on the Linux WS.

```bash
export PYTHONUTF8=1
export PYTHONPATH="$PWD/kernel:$PWD/vision"
python -m pytest kernel/tests vision/tests -q   # 223 passed
```

---

## Deployment notes

- The **live vision path emits features by default** — no flag change needed. The
  understand-first EUD path (`FACTORY_EUD`) stays gated but is now feature-aware.
- The rich review UI still gates on `NEXT_PUBLIC_SHINRAI_FACTORY_HITL=1`.
- Run `tsc` / the FE build on deploy — the frontend edits were type-reasoned but not
  build-verified here.

---

## Follow-ups

Scoped, non-blocking, explicitly *not yet done*:

- [ ] `ir_from_constraints.py`: emit a `bolt_circle` **semantic feature** (retaining
      PCD/count) on the deterministic Pipeline A path — bolt circles are now *placed*
      correctly, but Pipeline A does not yet carry the pattern as a feature (the vision path
      does).
- [ ] `constraint_graph.py` relationship edges — low value; relationships already flow from
      the vision/EUD stages.
- [ ] Benchmark `geometry_prf` / `eud_facets` vocabulary + the false-ready definition —
      needs the `_v1` scorer extended and a feature-annotated ground-truth corpus; validate
      in an environment with PyYAML installed.
- [ ] Frontend `tsc` build-verify on deploy.

## Related

- [ADR-0002: SketchIR as the canonical Factory IR](../adr/0002-sketchir-intermediate-representation.md)
- [ADR-0006: Engineering-feature IR — open unions + semantic collections](../adr/0006-engineering-feature-ir.md)
- [Vision subsystem](../architecture/vision.md) · [CAD subsystem](../architecture/cad.md)
- [Factory pipeline](factory.md) · [HITL v2 design](../planning/hitl-v2-design.md)
