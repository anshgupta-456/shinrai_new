# FACTORY — EUD Pipeline (Engineering Understanding Document)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Status: prototype, **wired into the pipeline behind `FACTORY_EUD=1` (default OFF)**;
dev-verified against `gemma3:12b` on the H200 · 2026-07-13

> Default extract today is **Pipeline A**, then Qwen3.5-9B JSON-schema (`:8009`), not EUD.
> Canonical 18-step map: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).

Owner surfaces: `vision/eud.py` · `vision/extract_eud.py` · `vision/eud_to_sketchir.py` ·
`vision/skills/engineering_understanding.md` · gate in `vision/factory_pipeline.py` ·
tests in `vision/tests/test_eud.py`

---

## 1. Why we changed the architecture

The original vision stage asked the VLM to do the hardest possible thing in one shot:
**look at a drawing and emit final geometry (SketchIR) directly.** That couples two
very different kinds of reasoning into a single call:

1. *Understanding* — what is this drawing, how many views, what family of part, which
   numbers are printed vs handwritten, what do the notes mean, what is uncertain.
2. *Formalization* — turning that understanding into a strict, schema-valid geometric
   IR with coordinates and ops the kernel can execute.

When one call owns both, an error in either half poisons the whole output, and the
model has no place to record *"I understand this but I'm not sure about that"* — it
either emits geometry or it doesn't. We also had no clean seam to feed the model
everything we already know about the drawing (OCR text, retrieved reference context,
the previous page) — that context is most useful during *understanding*, not during
coordinate emission.

The EUD stage splits these two jobs apart.

---

## 2. Earlier architecture — one-shot image → SketchIR

```
          ┌──────────────────────────────┐
 drawing ─▶  extract_sketch (VLM call)    ├─▶ SketchIR ─▶ merge ─▶ verify ─▶ emit ─▶ CAD/STEP
          │  image → strict SketchIR JSON │
          └──────────────────────────────┘
```

- Single VLM call: image in, SketchIR JSON out (`vision/extract_sketch.py`,
  `SYSTEM_PROMPT`).
- The model is simultaneously reading, interpreting, AND formalizing geometry.
- Context (OCR, GBrain, prior page) is not systematically fused in at this stage.
- Failure mode: any misread (e.g. an OCR height mistaken for thickness → the
  "plate-extrude cube" class of bug) or any schema slip degrades the *entire* result
  to the OCR-only / `needs_clarify` fallback.

This path still exists and remains the default/fallback — the EUD stage is additive,
gated by the caller, and never removes the proven sketch path.

---

## 3. New architecture — understand first, formalize at the boundary

```
 drawing image(s) ─┐
 OCR markdown ─────┤                                   TRUST BOUNDARY
 GBrain context ───┤   ┌──────────────────────┐   ┌───────────────────────┐
 previous page ────┼──▶│ extract_eud (VLM)    │──▶│ eud_to_sketchir       │──▶ SketchIR ─▶ merge ─▶ verify ─▶ emit
 title block ──────┤   │ multi-source → EUD   │   │ EUD → strict IR dict  │        (existing pipeline, UNCHANGED)
 revision notes ───┘   └──────────────────────┘   └───────────────────────┘
                          AI-stage only,               deterministic,
                          rich + lenient               strict + fail-closed
```

### 3.1 The EUD — a rich, AI-stage-only understanding (`eud.py`)

The Engineering Understanding Document captures **intent and topology**, not final
geometry:

- `document_type`, `units`, `part_family`, `material`
- `views[]` — each detected view + its manufacturing role + confidence
- `geometry` — topology proposals (entities, relationships), **not** authoritative numbers
- `dimensions[]` — each reading tagged `source: printed | handwritten` (OCR owns printed
  numbers; a pen edit is intent, never a silent rewrite)
- `handwritten_notes[]` — free pen text parsed into **structured operations**
  (`modify_dimension`, `mirror`, `chamfer`, `drill+sequence`, `ignore_revision`, …)
- `annotations[]`, `revision_notes[]`, `manufacturing_notes[]`, `title_block`
- `feature_confidence[]` — **per-feature** confidence (a bad scan lowers only the
  affected features, not everything) + one global `confidence`
- `ambiguities[]` — anything unreadable/unresolved, carried forward as clarify items

The module is **lenient by design**: `parse_eud` never raises — a malformed payload
degrades to a low-confidence document with an ambiguity note, never a crash.

### 3.2 Multi-source extraction (`extract_eud.py`)

Feeds the on-prem VLM everything known about the drawing — image(s) plus clearly
labelled, trust-scoped context blocks (OCR = authoritative for printed numbers; GBrain
= reference only, must not override the drawing; previous page = fuse into one part).
Each context source is length-capped so a huge OCR dump can't crowd out the images.
Fail-soft: any request/parse failure returns a zero-confidence EUD with an ambiguity,
so the caller routes to clarify instead of crashing.

### 3.3 The trust boundary (`eud_to_sketchir.py`)

The EUD is AI-stage-only and **never crosses into deterministic code as-is**. This
converter turns it into a strict, schema-valid SketchIR dict, preserving the sacred
invariants:

- **OCR owns numbers** — only the model's readings are carried; `merge.py` downstream
  lets explicit OCR labels win. A handwritten measurement change becomes a
  **review-blocking `dimension_conflict` clarify**, never a silent overwrite.
- **Vision owns topology only** — entities/features are built from EUD shape proposals
  and run through the *same* coercion the sketch path already uses
  (`extract_sketch._normalize_vision_ir`).
- **No fabricated geometry** — missing geometry becomes a clarify, not an invented
  number. Thickness → a deterministic `extrude` op only when a real thickness reading
  exists; shafts → `revolve` only with a polygon profile.
- Handwriting, annotations, and revisions cross via the SketchIR `annotations[]` layer;
  detected views via `views[]`; low per-feature confidence and ambiguities become
  clarify items.

From the converter's output onward, **the existing pipeline runs unchanged** — the same
merge → verify → emit, with `verify.py` remaining the final authority on readiness.

---

## 4. What this buys us

| Concern | One-shot sketch path | EUD pipeline |
|---|---|---|
| Reasoning load per call | Understand + formalize together | Understand only (formalize is deterministic) |
| Context fusion (OCR/GBrain/prev page) | Ad-hoc | First-class, trust-scoped inputs |
| Uncertainty | Binary (emit or fallback) | Per-feature confidence + explicit ambiguities |
| Handwriting | Free text, easily lost | Structured operations, raw text always kept |
| Printed vs pen numbers | Not distinguished | `source`-tagged; pen edit = review clarify, not a rewrite |
| Partial failure | Whole result degrades | Degrades per-feature; the rest survives |
| Trust boundary | Model emits geometry | Deterministic converter emits geometry; verify.py owns readiness |

---

## 5. Bug fixed during bring-up — null-for-defaulted-field collapse

**Symptom.** Every drawing came back as a near-empty `eud_partial` salvage stub
(only `document_type`, `units`, `part_family`, `confidence` set; all views/entities/
dimensions gone), even though the VLM's raw output was actually correct.

**Root cause.** The model reasonably emits `"title_block": null` on a sketch with no
title block. But the field was declared non-nullable:

```python
title_block: TitleBlock = Field(default_factory=TitleBlock)
```

A `default_factory` only fills an **absent** key — an explicit `null` fails validation.
So `EngineeringUnderstandingDocument.model_validate(...)` raised, and `parse_eud` fell
into its salvage branch, discarding the entire rich understanding down to five scalars.
The exact error:

```
title_block: Input should be a valid dictionary or instance of TitleBlock [input_value=None]
```

**Fix.** A `@model_validator(mode="before")` on the EUD that tolerates the VLM's null
habit: it drops `null` values for any field that has a default (so the default wins) and
strips `null` elements from list fields. One empty section can no longer nuke a good
understanding — the "lenient by design" promise now actually holds for the common case.

```python
@model_validator(mode="before")
@classmethod
def _tolerate_nulls(cls, data):
    if not isinstance(data, dict):
        return data
    for name, field in cls.model_fields.items():
        if name not in data:
            continue
        val = data[name]
        if val is None and (field.default_factory is not None or field.default is not None):
            del data[name]                       # let the field default win
        elif isinstance(val, list):
            data[name] = [i for i in val if i is not None]
    return data
```

**Before → after** (`ja_plate_t10.png`): from a 5-field salvage stub with an
`eud_partial` ambiguity → a full EUD (front view, rect profile, printed dims 50 mm ×
80 mm, per-feature confidence, empty ambiguities).

---

## 6. Dev verification (2026-07-13)

Serving: `gemma3:12b` on an H200 via Ollama, SSH-tunnelled to the Windows box at
`127.0.0.1:11434` (`FACTORY_VISION_BACKEND=gemma`, `FACTORY_GENIUS_URL=…:11434/v1`).
Run via `dev/run-eud.ps1`. Five corpus drawings, EUD extract + `eud_to_sketchir`:

| Drawing | EUD family | Dims read | → SketchIR | Clarify |
|---|---|---|---|---|
| `ja_plate_t10.png` | plate | 50, 80 | rect | — |
| `plate_with_hole.png` | plate | 120, 80, Ø10, t=5 | rect + hole, **extrude(5)** | `hole_position` |
| `rect_two_holes.png` | plate | 100, 50, Ø6 | rect + hole | `hole_position` |
| `ja_phi_disk.png` | disk | Ø30 | circle | — |
| `wide_plate.png` | plate | 200, 20 | rect | — |

Observations:
- Understanding quality is solid on clean sketches: correct family, correct printed
  dimensions with `source:"printed"`, sensible per-feature confidence.
- The thickness → `extrude` synthesis fires only when a real thickness reading exists
  (`plate_with_hole` got `extrude(height=5)`; the others correctly did not).
- Holes with no positional dimension correctly raise a `hole_position` clarify rather
  than fabricating coordinates.

### 6.1 Full server verification — vision + OCR + CAD end-to-end (2026-07-13)

Serving `gemma3:12b` on the H200 (SSH tunnel `127.0.0.1:11500`), plus the local
sidecars: **render** (OpenSCAD, :8421), **compile** (CadQuery/OCCT, :8422), and the
**ingest + PaddleOCR** OCR lane (:8209 → :8829). Everything below ran against that
server GPU.

**CAD generation (deterministic half) — fully working, real artifacts:**
- SketchIR → **OpenSCAD** → rendered **STL** + 3D preview PNG (plate+hole, geometry
  visually correct).
- SketchIR → **CadQuery** → **STEP** (20 KB, ISO-10303-21 B-Rep, AP214/AP242).
- SketchIR → **DXF** (valid 2D).

**OCR lane — working, with a known real-world limit:** PaddleOCR-japan reads the
printed callouts off the synthetic rasters cleanly, e.g. `plate_with_hole` →
`Ø10 · 80 mm · 120 · t=15`. On the **real `trocr-engineering` corpus** (Zenodo
10.5281/zenodo.17954161, 200 val crops of rotated/noisy engineering dimensions),
recall is **7/50 = 14%** — reproducing the documented baseline (`eval/README.md`;
gate `FACTORY_TROCR_MIN_PASS=10%` passes). Failures are mostly empty reads on the
hard cases (angles `105°`, tolerances `199.0±0.34`, threads `M8×1.35`, radii `R97.0`).
So the deterministic OCR is strong on clean/axis-aligned printed text but weak on
rotated real-world dimension crops — a tracked gap, not a regression. Run:
`eval/run_sketch_eval.py --gate ir --trocr-val <root> --ocr-url http://127.0.0.1:8829 --trocr-limit 50`.

**EUD accuracy, 14-drawing corpus, image-only (no OCR), facet scoring
(`eval/eud_accuracy.py --live`):**

| units | dims | entity_kinds | entity_count | view | hole_count | primary_op | overall |
|---|---|---|---|---|---|---|---|
| 100% | 83% | 71% | 71% | 62% | 0% | 10% | **65.8%** |

- **What vision owns is strong** — units 100%, printed dims 83%, shape kind 71%
  (misses concentrate on polygon/triangle/tall_block, not rect/plate/circle).
- **hole_count 0% / primary_op 10% are the OCR/number story**, not a shape failure:
  image-only, diameter-less holes are scrubbed at `parse_sketch_ir` and the extrude
  height (= a tiny `t=` thickness) is not read from the image alone.

**With the full pipeline (OCR + merge), honest fail-closed behavior.** Running
`run_factory_fugu_pipeline` on `plate_with_hole` (OCR on): the plate outline is correct
(rect 120×80), OCR surfaces `Ø10`/`120`/`80` into the dimension list, but the model
cannot confidently *place* the hole or lock the plate/thickness on this stand-in model,
so it returns `ok=False` with honest clarifies (`hole_position`, `hole_diameter`,
`plate_dimensions`, `dimension_mismatch`) instead of fabricating a wrong solid. This is
the intended invariant — *needs_clarify over wrong CAD* — routing uncertain geometry to
the operator clarify round-trip (the RFQ cockpit HITL step), not a bug.

**Reading of the whole test:** the *plumbing* is proven end-to-end on the server —
understanding, OCR, merge, verify, and CAD emit (STL/STEP/DXF) all work. The remaining
accuracy ceiling (holes, thickness, complex shapes reaching auto-`ready`) is bounded by
(a) `gemma3:12b` standing in for the production **Gemma 4 26B-A4B** genius, and (b) the
finalize-path thickness harvest (`harvest_sheet_thickness` / `sanitize_plate_extrude`)
which the minimal accuracy harness does not replicate. Re-measure on the 26B before
drawing conclusions about the model's true ceiling.

---

## 7. Pipeline wiring (done) + how to run it

The EUD stage is now an **alternate vision front-end** to the same merge → verify →
emit path, gated by `FACTORY_EUD=1` (default OFF — the proven `extract_sketch_ir`
one-shot path stays the default until EUD is measured on the tier corpus):

- `extract_eud.factory_eud_enabled()` — the env gate.
- `extract_eud.extract_sketch_ir_via_eud(...)` — understand → EUD →
  `eud_to_sketchir_dict` → `parse_sketch_ir`, returning the **same `ValidationResult`**
  shape as `extract_sketch_ir`, so `factory_pipeline` consumes it identically.
- `factory_pipeline.py` (~line 585) branches on the gate; when EUD is on, the
  eval-VLM sketch-retry is skipped (EUD is fail-soft on its own).

Verification (2026-07-13):
- `vision/tests/test_eud.py` — **10/10 passing** (null-tolerance + converter boundary).
- `factory_pipeline` imports cleanly with the gate wired; `extract_sketch_ir_via_eud`
  returns a valid `ValidationResult` end-to-end against the live VLM with
  `source_stage=eud` stamped.

### An important trust-boundary nuance (not a bug)

Running `extract_sketch_ir_via_eud` on `plate_with_hole.png` **with no OCR** yields
`ok=False`, `clarify=[hole_position, hole_diameter]`, `features=[]`. That is the
"OCR owns numbers" invariant working: the model read `Ø10`, but the converter does
**not** fabricate that number onto the hole feature — with no OCR to confirm it,
`parse_sketch_ir` scrubs the diameter-less hole and raises a `hole_diameter` clarify.
In the full pipeline, `merge_sketch_ir` feeds OCR text in *after* extraction and fills
the diameter. So the EUD path should always be exercised with OCR context (as the
pipeline does), not image-only.

## 8. Known gaps / next steps

- **Hole-count fidelity.** On `rect_two_holes` the model's `relationships` note said
  *"Two holes symmetric about the plate's width"* but it enumerated only **one** hole
  entity. The model *knows* the count in prose but under-counts the topology. Candidate
  fix: a validation rule that cross-checks `relationships`/notes against enumerated
  features and raises a clarify on mismatch.
- **Full-pipeline (with OCR) tier eval.** The gate is wired but not yet measured on the
  easy/standard/complex corpus with OCR + sidecars. Next real test: run a drawing
  through the whole `factory_pipeline` with `FACTORY_EUD=1` and OCR, comparing readiness
  vs the default sketch path.
- **Cosmetic.** `sources_used.backend` reports `"gemma26b"` even when the served model is
  `gemma3:12b` (the `normalize_model_key("gemma")` mapping) — worth correcting the label.
- **Model note.** Verified against `gemma3:12b` as a stand-in; the production genius is
  the Gemma 4 26B-A4B QAT + mmproj. Re-validate understanding quality on the real genius.
