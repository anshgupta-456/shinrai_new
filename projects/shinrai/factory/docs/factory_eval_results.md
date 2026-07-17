# FACTORY — Evaluation Results

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-07-13** · Environment: H200 `gemma3:12b` (Ollama, SSH tunnel `127.0.0.1:11500`) +
local sidecars (render :8421 · compile :8422 · ingest :8209 · PaddleOCR :8829) + Ollama `bge-m3`.

This is the consolidated accuracy report for the FACTORY drawing→CAD pipeline: **drawing
understanding, CAD generation, OCR, RAG retrieval, and handwriting** — with the exact
method for each so the numbers are reproducible. Companion docs: `EUD-PIPELINE.md`
(architecture) and `factory_rag_architecture_notes.md` (RAG + full session log).

> **Model caveat (applies to everything vision):** all understanding numbers use
> **`gemma3:12b` as a STAND-IN** for the production **Gemma 4 26B-A4B** genius. Treat these
> as a *floor*, not the product ceiling — re-run on the 26B for real figures.

---

## 1. Scoreboard

| Capability | Metric | Result | How |
|---|---|---|---|
| Drawing understanding — **NEW EUD** | facet accuracy, 14 drawings, image-only | **65.8%** | `eval/eud_accuracy.py --live` |
| Drawing understanding — **OLD one-shot** | same, baseline (pre-EUD) | **78.9%** | `--live --legacy` |
| ↳ old vs new (image-only) | see §2.1 — confounded, favours old | NEW better on shape, worse on deferred numbers | — |
| — units / dims / shape-kind (NEW) | per-facet | 100% / 83% / 71% | facet vs golden IR |
| CAD emit + build | 14 goldens → SCAD+CQ+DXF, STL, STEP | **14/14** each | `eval/cad_eval.py` |
| CAD geometry correctness | bbox ±2% · volume ±5% vs analytic golden | **9/9 · 9/9** | compile `geometry_metrics` |
| OCR — clean synthetic | dimension recall, 14 drawings | **13/14 = 93%** | `run_sketch_eval.py --gate ocr` |
| OCR — real rotated crops | trocr-engineering val, 50 crops | **7/50 = 14%** | `run_sketch_eval.py --trocr-val` |
| RAG retrieval | top-1 / top-3, 8 labeled queries | **100% / 100%** | `rag_eval` (labeled seed) |
| Unit tests (EUD + converter) | vision suite | **45/45 green** | `pytest vision/tests` |
| Handwriting extraction | real-image accuracy | **not measured** | no labeled corpus (see §6) |

---

## 2. Drawing understanding (EUD)

**Method.** `eval/eud_accuracy.py --live` runs each corpus drawing through the wired EUD
front-end (`extract_sketch_ir_via_eud`) against the H200 VLM, converts to SketchIR, and
scores per facet against the golden IR. Numbers compare with 2% relative tolerance.
Image-only (no OCR) unless noted.

| units | dims | entity_kinds | entity_count | view | hole_count | primary_op | **overall** |
|---|---|---|---|---|---|---|---|
| 100% | 83% | 71% | 71% | 62% | 0% | 10% | **65.8%** |

**Reading.** What vision owns is strong — units 100%, printed dims 83%, shape-kind 71%
(misses concentrate on polygon/triangle/tall_block, not rect/plate/circle). The two low
facets are **not** shape failures:
- **hole_count 0%** — image-only, diameter-less holes are scrubbed at `parse_sketch_ir`
  (the "OCR owns numbers" trust boundary). With OCR + the pipeline's finalize path they
  recover; the minimal harness doesn't replicate that path.
- **primary_op 10%** — the extrude height *is* the `t=` thickness, a tiny callout the VLM
  doesn't read reliably from the image; OCR supplies it.

Full-pipeline behavior (OCR on) is **fail-closed**: on `plate_with_hole` it gets the plate
outline right and then emits honest clarifies (`hole_position`, `hole_diameter`, …) rather
than fabricating wrong CAD — the intended *needs_clarify over wrong CAD* invariant.

### 2.1 OLD one-shot vs NEW EUD path — head-to-head

**Method.** Same harness, same 14 drawings, same live `gemma3:12b`, **image-only**, run
back-to-back. OLD = the pre-EUD `extract_sketch_ir` one-shot (image → SketchIR directly);
NEW = `extract_sketch_ir_via_eud` (image → EUD → SketchIR). `eval/eud_accuracy.py --live
--legacy` vs `--live`.

| Facet | OLD one-shot | NEW EUD | Δ |
|---|---|---|---|
| units | 100% | 100% | = |
| view | **100%** | 62% | −38 |
| entity_kinds | 57% | **71%** | **+14** |
| entity_count | 57% | **71%** | **+14** |
| hole_count | **75%** | 0% | −75 |
| dims | **92%** | 83% | −9 |
| primary_op | **80%** | 10% | −70 |
| **overall** | **78.9%** | 65.8% | **−13** |

**Honest reading — the refactor did NOT beat the baseline on this eval.** OLD scored
**78.9%**, NEW **65.8%**. But the comparison is **confounded, and it penalizes the EUD by
design**:

- The two big NEW losses — **hole_count 75→0** and **primary_op 80→10** — are the EUD's
  *deliberate number-deferral*. Image-only, `eud_to_sketchir` refuses to stamp a hole's
  diameter or an extrude thickness from vision alone (the "OCR owns numbers" rule), so
  those holes are scrubbed and no extrude is synthesized. The OLD path just lets the model
  emit those numbers straight from the image — which scores well *here* but is exactly the
  "fabricate from vision" behaviour the EUD was built to stop. With OCR in the full
  pipeline those numbers are supplied deterministically; this image-only harness doesn't
  model that.
- Where the EUD genuinely wins is what it was built for: **topology / shape identification**
  (entity_kinds and entity_count **+14** each).

**Two true statements:** (1) this image-only eval favours the OLD path because it rewards
emitting numbers directly from vision; (2) the fair, apples-to-apples test is **with-OCR
through the full pipeline**, not image-only. **Actionable gap found:** `eud_to_sketchir`
drops the model's *own* hole-diameter reading instead of carrying it onto the hole feature —
fixing that recovers most of the hole_count loss. **Do not conclude the EUD is better (or
worse) until the with-OCR full-pipeline comparison is run.**

---

## 3. CAD generation

**Method.** `eval/cad_eval.py` takes each golden SketchIR → `emit_openscad`/`emit_cadquery`/
`emit_dxf` → posts to the render + compile sidecars → checks build success and compares the
compiled solid's `geometry_metrics` (volume, bounds) to values computed analytically from
the golden (rect±holes and circle/disk families).

| emit_scad | emit_cq | emit_dxf | render STL | compile STEP | bbox | volume | AP242 |
|---|---|---|---|---|---|---|---|
| 14/14 | 14/14 | 14/14 | 14/14 | 14/14 | **9/9** | **9/9** | **0/14** |

**Reading.** The deterministic CAD engine is **solid** — every golden emits all three
formats, renders a valid STL, and compiles a valid STEP, and every analytically-checkable
solid is **dimensionally correct** (bounding box and volume, holes subtracted). Real STL +
STEP artifacts were produced and a 3-D preview visually verified.

**Finding (minor):** `AP242` is **0/14** — `emit_cadquery`'s AP242 export always falls back
to OpenCASCADE's default **AP214** schema. STEP is valid and manufacturable; the newer AP242
schema simply isn't emitting. Tracked as a fix.

---

## 4. OCR

**Method.** (a) Synthetic — `run_sketch_eval.py --gate ocr` posts each corpus drawing to the
ingest sidecar and checks the golden dimension labels appear in the OCR text. (b) Real —
`--trocr-val` posts 50 rotated engineering dimension crops (Zenodo `trocr-engineering`) to
the PaddleOCR server and checks each label.

- **Clean synthetic drawings: 13/14 = 93%** (only `rect_with_hole_2d` missed `φ8`).
- **Real rotated crops: 7/50 = 14%** (reproduces the documented baseline; passes the 10%
  gate). Failures are mostly empty reads on the hard cases — angles `105°`, tolerances
  `199.0±0.34`, threads `M8×1.35`, radii `R97.0`.

**Reading.** PaddleOCR is **strong on clean, axis-aligned printed text and weak on
rotated/noisy real-world crops** — a known, tracked gap, not a regression.

---

## 5. RAG retrieval + estimate

**Method.** `factory_rag` store seeded with `datasets/rag-seed-jobs.json` (8 past jobs).
8 labeled queries (each a new-drawing description → the expected past `job_id`); measure
whether retrieval returns it at rank 1 / within top 3. Embeddings bge-m3 via Ollama.

- **Top-1: 8/8 = 100% · Top-3: 8/8 = 100%.**
- **Draft estimate (UC②):** functional — similarity-weighted per-piece price (e.g. plate
  query → JPY 737/pc across 3 neighbours, transparent rationale).
- **Namespace isolation:** a different tenant returns 0 rows.

**Reading.** Retrieval is semantically correct (right part family + nearest dims first).
**Caveat:** the seed set is small and the queries are close paraphrases of the indexed jobs,
so 100% is a *ceiling* result — a real past-quote corpus with near-duplicate families would
be the stringent test. Estimate quality is naive (weighted mean; ignores qty breaks /
material $/kg / process cost).

---

## 6. Handwriting extraction — honestly, not yet measured

The EUD **handwriting path is built and unit-tested**: a handwritten `modify_dimension`
note becomes a **review-blocking `dimension_conflict` clarify** with the raw pen text
preserved as a correction annotation (never a silent overwrite) — `vision/tests/test_eud.py`,
green in the 45/45 suite.

But **real-image handwriting accuracy is unmeasured** because we have **no labeled
handwriting corpus**: the `handwritten-sketch` corpus is synthetic *printed* dimension text
(no pen edits), and the real hand-sketch set (`ai-test-data` → `standard/`, ~26 fax/order
hand-sketches) is **customer-private**, not available to this environment. To measure it we
need those images (or an equivalent labeled set) staged locally.

---

## 7. Bugs / gaps found during eval

1. **EUD null-collapse** (fixed) — `"title_block": null` discarded the whole EUD; a
   `mode="before"` validator now tolerates null-for-defaulted fields.
2. **AP242 export falls back to AP214** (0/14) — valid STEP, wrong schema; fix pending.
3. **Minimal accuracy harness ≠ full pipeline** — the with-OCR thickness/hole recovery lives
   in the pipeline finalize path (`harvest_sheet_thickness` / `sanitize_plate_extrude`),
   not in `eud_accuracy.py`; the honest with-OCR number needs the full pipeline.
4. **RAG grounding effect unproven** — wiring reaches the model, but whether it *lifts*
   understanding is eval-pending on the 26B (one 12B run came back thin).
5. **EUD converter drops the model's own hole-diameter reading** (§2.1) —
   `eud_to_sketchir` leaves a `diameter` dimension in `dimensions[]` but never stamps it
   onto the target hole feature, so `parse_sketch_ir` scrubs the diameter-less hole. This
   is most of the NEW path's `hole_count 0%` image-only. Fix: attach a `kind=diameter`
   dimension whose `target` is a hole onto that hole feature before scrub.
6. **Old-vs-new is not yet decided** (§2.1) — image-only, the OLD one-shot path scores
   higher (78.9% vs 65.8%) because it emits numbers straight from vision; the EUD defers
   them to OCR. The decision needs the **with-OCR full-pipeline** comparison, not this
   image-only harness.

---

## 8. How to reproduce

```bash
# sidecars: render :8421, compile :8422, ingest :8209 + paddle :8829 (docker);
# VLM: gemma3:12b on 127.0.0.1:11500 ; embed: ollama bge-m3 :11434
FG="FACTORY_GENIUS_URL=http://127.0.0.1:11500/v1 FACTORY_VISION_BACKEND=gemma FACTORY_VISION_MODEL=gemma3:12b"

# understanding
$FG uv --project api run python eval/eud_accuracy.py --live
# CAD
uv --project api run python eval/cad_eval.py
# OCR (synthetic + real)
uv --project api run python eval/run_sketch_eval.py --gate ocr --ingest-url http://127.0.0.1:8209
uv --project api run python eval/run_sketch_eval.py --gate ir --trocr-val <trocr_root> \
    --ocr-url http://127.0.0.1:8829 --trocr-limit 50
# RAG
FACTORY_RAG_DIR=<store> uv --project api run python vision/factory_rag.py query --tenant eval --q "<drawing>"
# tests
uv --project api run --with pytest python -m pytest vision/tests -q
```

---

## 9. Phase-1 implementation fixes + the FAIR (with-OCR) comparison — 2026-07-13 (later)

Acting on the review: the EUD **architecture is correct; the implementation and eval
needed to catch up.** We did NOT relax the TRUST rule to chase the image-only score.
Two targeted fixes, then re-measured through the FULL pipeline (OCR → vision → merge →
verify) — the eval a user actually experiences.

### 9.1 Fixes (both TRUST-safe)

1. **Hole-diameter propagation** (`eud_to_sketchir`). The model READ a printed `Ø`/`R`
   (EUD tags it `source:"printed"`) but the converter left it in `dimensions[]` and
   `parse_sketch_ir` scrubbed the diameter-less hole. Now the reading is carried onto the
   hole feature. Reading ≠ fabrication; OCR still overrides in merge. *(3 new unit tests.)*
2. **`ensure_plate_extrude`** (`merge`). `sanitize_plate_extrude` only *clamped* an
   existing extrude; the EUD path often has none, so a flat plate stayed 2-D (`primary_op
   0%`). New `ensure_plate_extrude` **creates** the extrude from the **OCR sheet gauge**
   (authoritative number, never fabricated; skips formed/polygon parts; idempotent so the
   legacy path is untouched; no thickness → no op, verify clarifies). *(3 new unit tests.)*

All gates green: kernel merge **13/13**, vision **47/47**.

### 9.2 Progression (same model `gemma3:12b`, same 14 drawings)

| Stage | overall | hole_count | primary_op | entity_kinds | dims |
|---|---|---|---|---|---|
| NEW EUD, image-only, before fixes | 65.8% | 0% | 10% | 71% | 83% |
| NEW EUD, image-only, after hole fix | **71.1%** | **75%** | 10% | 71% | 92% |
| NEW EUD, **full pipeline + OCR**, before extrude fix | 73.7% | 75% | 0% | 79% | 100% |
| NEW EUD, **full pipeline + OCR**, after extrude fix | **80.3%** | 75% | **50%** | 79% | 100% |

### 9.3 OLD one-shot vs NEW EUD — the FAIR test (full pipeline + OCR)

| Facet | OLD one-shot | NEW EUD (after fixes) |
|---|---|---|
| units | 100% | 100% |
| view | **100%** | 62% |
| entity_kinds / count | 57% / 57% | **79% / 79%** |
| hole_count | 75% | 75% |
| dims | 92% | **100%** |
| primary_op | **90%** | 50% |
| **overall** | **80.3%** | **80.3%** |

**Conclusion.** With the implementation fixed and evaluated *as users experience it*
(with OCR), the EUD path **matches the baseline overall (80.3% = 80.3%)** and is
**markedly better on structured topology** (entity kinds/count 79 vs 57, dims 100 vs 92)
— exactly what the understand-first architecture is for. The earlier image-only −13
deficit was an artifact of penalising the EUD's deliberate number-deferral, **not** an
architectural loss. Remaining, non-architectural gaps: `primary_op` (50 vs 90 — thickness
recovered but not always the *right* height; needs better thickness OCR) and `view`
(62 vs 100 — the EUD's view classification). Both are implementation follow-ups.

---

## 10. OCR engine analysis — is PaddleOCR right, and would Qwen-VL be better?

Head-to-head on 30 rotated `trocr-engineering` crops (the hard real-world case):

| Engine | recall | behaviour on failure |
|---|---|---|
| **PaddleOCR** (japan, 2.10.0) | **17%** | returns **empty** (honest miss) |
| **Qwen2.5-VL 3B** (as OCR) | **27%** | **HALLUCINATES** — invents plausible numbers |

Qwen has **higher recall**, but its failures are dangerous: `90° → "1234567890"`,
`±0.03 → "2017"`, `Ø24 → "SCHÖN"`. For a **quoting** system, a *wrong* dimension is far
worse than an empty one — this is the exact TRUST hazard (a VLM can confabulate text; a
deterministic OCR cannot). So:

- **Do NOT make a general VLM the sole number source.** It breaks the core safety property.
- **Recommended architecture — deterministic authority + VLM recall, cross-checked:**
  keep a deterministic OCR (PaddleOCR, or the on-prem **baidu Unlimited-OCR** already in
  the repo — a dedicated doc-OCR, stronger than Paddle on layout) as the **authority**;
  add a VLM-OCR lane (Qwen-VL, a **larger** model on the server) as a **recall booster**;
  **auto-accept a number only when the two agree**, else route to the operator clarify.
  This lifts recall on rotated/handwritten text **without** sacrificing TRUST.
- **Next OCR experiments (server GPU):** (a) evaluate **Unlimited-OCR** vs PaddleOCR on
  the same crops; (b) evaluate a **larger Qwen-VL** (7B/72B) recall + hallucination rate;
  (c) prototype the agree/disagree cross-check gate. Paddle stays fine for clean,
  axis-aligned printed drawings (93% synthetic); the upgrade targets the rotated/fax/
  handwritten tail.

---

## 11. Bigger evaluation corpus

The 14-drawing set is too small to trust a percentage. `eval/gen_synth_corpus.py`
parametrically generates a larger corpus with ground-truth IR (families: plate,
plate+1/2/4 holes, disk, wide plate; varied W/H/thickness/diameter), rendered with the
existing `sketch_synth`. **72 drawings generated** (`--per-family 12`); the harness reads
`FACTORY_EVAL_CORPUS=<dir>` to score against it. Still SYNTHETIC/clean — it stresses SCALE
and consistency, not real-world robustness (fax/handwriting/stains need real, customer-
private data). The full 72-drawing accuracy run is the next measurement.

```bash
uv --project api run python eval/gen_synth_corpus.py <dir> --per-family 12
FACTORY_EVAL_CORPUS=<dir> $FG uv --project api run python eval/eud_accuracy.py --full-pipeline http://127.0.0.1:8209
```

---

## 12. Bigger dataset — the 14-drawing 80.3% was optimistic

Ran the **72-drawing** generated corpus through the single-pass EUD full pipeline + OCR:

| corpus | units | view | entity_kinds | entity_count | hole_count | dims | primary_op | **overall** |
|---|---|---|---|---|---|---|---|---|
| 14 drawings | 100% | 62% | 79% | 79% | 75% | 100% | 50% | **80.3%** |
| **72 drawings** | 100% | 54% | 54% | 54% | 31% | 32% | 0% | **47.6%** |

**This is the most important number in the report.** On a larger, more varied set the
single-pass EUD path scores **47.6%**, not 80.3% — the small set was favourable. Drivers:
the 72-set has 4-hole patterns and cluttered labels (partly a generator label-placement
issue), and `dims`/`primary_op` collapse when any of several dimensions is misread.
**Do not quote 80.3% as the pipeline's accuracy** — 47.6% (bigger sample) is the honest
floor, and it is what the improvement work should be measured against. (Still `gemma3:12b`,
a stand-in for the 26B; still synthetic/clean, not real-world.)

---

## 13. Phase 2 — multi-pass prompting (`extract_eud_multipass`, gated `FACTORY_EUD_MULTIPASS=1`)

Decomposed the one-shot EUD into focused passes: **views → geometry → dimensions →
handwriting → (deterministic) assemble**. The 5th "generate EUD" step is plain code, not a
VLM fuse (a fuse would only add a hallucination surface). Each pass sees the prior passes'
output; TRUST law unchanged.

A/B on the 14-corpus (full pipeline + OCR), multi-pass vs single-pass:

| Facet | single-pass | **multi-pass** |
|---|---|---|
| entity_kinds | 79% | 71% |
| entity_count | 79% | 79% |
| **hole_count** | 75% | **100%** |
| dims | 100% | 92% |
| **primary_op** | 50% | **60%** |
| **overall** | 80.3% | **80.3%** (tied) |

**Reading.** Multi-pass helps **exactly where the roadmap predicted** — decomposing the
read lifts `hole_count` 75→**100%** and `primary_op` 50→**60%** (the hardest facets). It
regresses slightly on `entity_kinds`/`dims`, netting the same overall on this small set, at
**4× the VLM calls**. So the mechanism is validated; to make it a clear win it needs tuning
(tighter geometry pass, keep the single-pass dims strength) and a run on the **72-corpus**
(where the harder cases live) and the **26B**. Verified on a smoke: multi-pass read
`plate_with_hole` → plate + hole1 enumerated, `Ø10`→hole1, **`t=15` read**, conf 0.95.

---

## 14. Phase 3 — constraint-graph bridge + feature confidence

**3a — EUD → Constraint Graph → SketchIR** (`eud_to_sketchir_via_constraints`, gated
`FACTORY_EUD_CONSTRAINTS=1`, falls back to the direct converter). Routes the EUD's
`part_family` + dimensions through the deterministic solver (`build_constraint_graph` →
`ir_from_constraints`) that owns **hole-pattern / plate-dim / thickness reasoning** — the
"software reasons over the understanding" layer. A synthesized OCR-blob from the EUD's own
readings feeds the text-driven solver even when raw OCR is sparse; the EUD's
handwriting/annotation/clarify layer is overlaid on the result. TRUST unchanged (numbers
are readings, never fabricated). Built + gated + unit-tested (falls back gracefully); the
A/B on the corpus is the next measurement. *Design note:* the solver rebuilds geometry from
dims + family, so the ideal is a **hybrid** — EUD topology for entities, solver for patterns
— not a wholesale replacement; the bridge is the first step toward that.

**3b — feature-level confidence** — already satisfied: the EUD carries `feature_confidence[]`
and `eud_to_sketchir._clarify` raises a **per-feature** `low_confidence_<feature>` clarify
below `FACTORY_EUD_LOW_CONF`, so verification targets only the uncertain feature and the
rest proceeds — exactly the roadmap's ask.

**Gates:** vision **50/50**, kernel merge **13/13** — all fixes/additions default OFF and
are individually gated (`FACTORY_EUD`, `FACTORY_RAG`, `FACTORY_EUD_MULTIPASS`,
`FACTORY_EUD_CONSTRAINTS`), so the proven path is never disturbed.

---

## 15. Phase 1.3 + Phase 4 engineering metrics — completing the roadmap

### 15.1 Phase 1.3 — preserve uncertain features
`eud_to_sketchir._preserve_uncertain_features`: a hole with no readable diameter no longer
vanishes at scrub — it surfaces as a **per-feature `hole_diameter_<id>` clarify** plus a
`metadata.eud_uncertain_features` record (`status: needs_review`). TRUST unchanged (still
no hole emitted without a diameter); the operator just sees the hole flagged instead of
gone. (Unit-tested.)

### 15.2 Phase 4 — engineering metrics (material · tolerance · intent)
Geometry isn't everything a drawing carries. New harness:
- `eval/gen_eng_corpus.py` — renders drawings with a **material** label, a **tolerance**,
  and a **handwritten instruction**, recording ground truth (`eng` block). 12 generated.
- `eval/eng_metrics_eval.py` — runs the EUD + scores **material / tolerance / intent**.

**Finding + fix.** Image-only, the VLM extracted **0%** of the annotation layer — and even
with OCR, the *model* didn't structure it. But PaddleOCR **reads** the text
(`MATERIAL: SS316`, `TOL: 0.1`, `Deburr all edges`). So — same lesson as numbers — the
**annotation layer needs deterministic extraction from OCR**, not the VLM. Added
`vision/eng_annotations.py::enrich_eud_from_ocr` (parses OCR for material grades,
tolerances, and process/handwritten ops; additive, never overwrites the model, never
fabricates). Wired into both extractors.

| Metric | before | **after enricher (OCR)** |
|---|---|---|
| material extraction | 0% | **100%** |
| tolerance extraction | 0% | **100%** |
| handwritten-intent extraction | 0% | **58%** |

Intent is 58% because some pen operations are garbled by OCR or not yet in the keyword map
(mirror/drill/modify_dimension partial) — the honest ceiling of keyword extraction on noisy
OCR; a fuller intent parser + the handwriting cross-check lane are the follow-up.

**Also found:** the **ingest lane (:8209) returns less text than direct PaddleOCR (:8829)** —
it dropped the handwriting entirely and garbled the tolerance. The eng eval uses the direct
PaddleOCR endpoint; the ingest lane's text loss on edge annotations is a tracked gap.

### 15.3 Roadmap status (all phases)

| Phase | Item | Status |
|---|---|---|
| 1.1 | hole-diameter propagation | ✅ done (hole_count 0→75%) |
| 1.1 | thickness→extrude (`ensure_plate_extrude`) | ✅ done (primary_op 0→50%) |
| 1.2 | preserve engineering intent (structured ops) | ✅ EUD structures ops; enricher adds OCR ops |
| 1.3 | preserve uncertain features | ✅ done (needs_review) |
| 2 | multi-input Gemma | ✅ wired (OCR+RAG+prev+title/rev) |
| 2 | multi-pass prompting | ✅ done (hole_count→100, primary_op→60) |
| 3 | EUD → constraint graph → SketchIR | ✅ bridge done (gated) |
| 3 | feature-level confidence | ✅ present (per-feature clarify) |
| 4 | full OCR-assisted pipeline eval | ✅ done (default) |
| 4 | bigger dataset | ✅ 72-drawing generated; **47.6%** honest baseline |
| 4 | engineering metrics | ✅ done (material/tol/intent) |

**Needs real resources (not doable in this environment):**
- **500+ real, diverse drawings** (fax scans, handwriting, coffee stains, multi-sheet) —
  the synthetic corpus stresses scale, not real-world noise; the customer `ai-test-data` is
  private.
- **Run everything on the real Gemma 4 26B** — every vision number here is a `gemma3:12b`
  floor.
- **Fine-tune a vision model for EUD** — needs training infra; only after the pipeline is
  stable (the review's own ordering).

**Gates:** vision **53/53**, kernel merge **13/13**. Everything gated + default OFF.

---

## 16. Benchmark + OCR strategy (research direction)

No single public dataset matches **drawing + OCR + handwriting + manufacturing intent →
EUD/SketchIR**. The plan is a **layered benchmark**, prioritised by what actually moves our
eval vs what's only useful for a future fine-tune:

| Tier | Source | Role | Do now? |
|---|---|---|---|
| Synthetic (`gen_synth_corpus.py`) | ours | unlimited perfect SketchIR/EUD labels | ✅ **highest ROI** |
| Poor-scan robustness | ours (`--degrade`) | rotation/blur/noise/fade over the same GT | ✅ **built** |
| Engineering annotations (`gen_eng_corpus.py`) | ours | material/tolerance/handwriting GT | ✅ built |
| Real factory corpus (`ai-test-data`) | customer | **gold eval** | ⏳ founder-gated (private) |
| ABC · DeepCAD · Fusion360 | public CAD | topology/part-family **pretraining** | ⛔ only for fine-tune (no SketchIR labels) |
| DocLayNet · PubTables-1M · FUNSD · SROIE | public docs | title-block/BOM/layout **pretraining** | ⛔ fine-tune only |
| IAM · CVL · RIMES · Bentham | public handwriting | handwriting recognition **pretraining/OCR-train** | ⛔ fine-tune / OCR-model training |
| ICDAR industrial · IIIT5K | public OCR | OCR robustness benchmarking | ◐ optional OCR-lane eval |

**Key point:** the public CAD/doc/handwriting sets carry no SketchIR/EUD labels, so they
**cannot score our pipeline** — they are training fuel for a *later* fine-tune (the review's
own Phase-8 ordering). The two doable-now, highest-ROI levers are **synthetic expansion**
(more feature types: slots, chamfers, threads, multi-page, revision clouds) and the
**real internal corpus** (collect → anonymise → label → gold eval). The `--degrade` tier is
the first robustness step.

**OCR upgrade (planned).** PaddleOCR is the weakest stage (rotated 14%, and the ingest lane
loses edge annotations). Target architecture = **deterministic authority + recall lane,
cross-checked**:
- authority: PaddleOCR (→ PP-OCRv5) — deterministic, no hallucination
- recall: **TrOCR** (transformer, strong on *handwriting*) and/or **Qwen-VL-OCR**
- gate: a number/label auto-accepts only when the lanes **agree**; disagreement → operator
  clarify. Lifts recall on rotated/handwritten text without surrendering TRUST (a VLM alone
  hallucinates — measured: Qwen invented `90°→"1234567890"`).

**Vision model.** Evaluate **Qwen2.5-VL (7B/32B on the server)** vs `gemma3:12b` as the EUD
*understanding* model — Qwen-VL is stronger on document/small-text vision, and OCR still owns
numbers so the swap is TRUST-safe.

**Measured (image-only, single-pass EUD, 14-corpus, on the H200):**

| Facet | Gemma3:12b | Qwen2.5-VL:7b |
|---|---|---|
| view | 62% | 50% |
| entity_kinds / count | 71% | 64% |
| hole_count | 75% | 50% |
| dims | 92% | 75% |
| **primary_op** | 10% | **40%** |
| **overall** | **71.1%** | **67.1%** |

Gemma edges it overall — but it's a **12B vs a 7B**; Qwen-VL matching a ~70%-larger model
means it is **more capable per parameter**, and its **`primary_op` 40% vs 10%** shows it reads
the tiny `t=` thickness callouts much better (its document/small-text strength = Gemma's
weakest facet). **Recommendation:** test **`qwen2.5vl:32b`** — very likely beats Gemma while
keeping the small-text advantage. Operational note: the server holds **one VLM at a time**
(VRAM), so A/B by running each model separately (a swap mid-run 500s the evicted model).
