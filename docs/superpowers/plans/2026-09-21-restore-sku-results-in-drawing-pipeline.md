# Restore SKU-Level Results in drawing_pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> 📘 **Read the design first:**
> [`docs/factory/DRAWING-PIPELINE-V2-2026-09-21.md`](../../factory/DRAWING-PIPELINE-V2-2026-09-21.md)
> is the full document — architecture, flow diagrams, every measurement, and the eleven-stage target
> pipeline. **This file is its executable form**: the same work as checkboxed tasks. Where the two differ
> on stage numbering, the design document is authoritative; where they differ on task order, note that the
> design document adds **P2 (mask the text · outline prior)** between 0b and the span producer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

**Goal:** Bring `drawing_pipeline` back to the SKU reader's measured result level — a solid, with read
dimensions, on every drawing — without restoring model-owned coordinates.

**Architecture:** The SKU pipeline was **propose → verify → repair**. The current pipeline is **only pass
what was already proven**. Every defect below is a consequence of that one inversion. The repair is to let
the reader's answer travel unconditionally, rank it against the ink instead of deleting it, and let Stage 8
judge it afterwards — which is the SKU shape, rebuilt on the current nine stages.

**Tech Stack:** Python 3.12 · PaddleOCR (ja + en) · Unlimited-OCR · OpenAI-compatible Qwen3.5-9B vision ·
current `drawing_pipeline` evidence/IR/CAD tables · CadQuery + build123d · pytest.

---

## 0. Measured baseline — why this plan exists

Branch `feat/spark-role-bind-sku-packs` is at `a602e3b0`, which is the **merge-base**; `feat/linear8-pipeline`
is 7 commits ahead of it. There is no third tree to diff. `97c28535` deleted **585 files / 111 928 lines**
(kernel 225 · vision 177 · eval 82 · benchmark 57 · api 16) and `drawing_pipeline` (221 files) + `linear8`
(21 files) were written from scratch in their place.

| | SKU (`a602e3b0`) | current (`0f364d7a`) |
|---|---|---|
| sheet-read accuracy | **6 / 10** (`THE-READER-IS-AT-6-OF-10-2026-09-10.md`) | — |
| corpus verify scores | 1.0 · 1.0 · 0.9 · 0.9 · 0.9 · 0.65 · 0.55 · 0.55 | — |
| solids on real drawings | yes | **0 of 13 job runs** |
| unit gates | kernel 1543 · vision 947 · 0 failures | **602 passed · 1 failed · 1 skipped** |

Every finished job in `projects/shinrai/factory/drawing_pipeline/jobs/` — including the freshest NAM run
(`aedb50a0cd41413880fc7996057c3a91`, written 2026-09-19 15:50, after `0626c333` at 15:37) — reports:

```
topology         ok:null  skipped: no_solid
step_roundtrip   ok:null  skipped: no_solid
redimension      ok:null  skipped: no_driving_dimensions
mass             ok:null  skipped: no_mass
unfold_roundtrip ok:null  skipped: no_unfold
status: proposed     errors: []
```

IR contents across those jobs: `slot: 417 · cutout: 76 · outline: 4 · hole: 0 · sized features: 0`.

**The NAM sheet was read correctly and built nothing.** `306`, `50`, `16`, `143`, `3-M12` are all in
`ir.dimensions` with correct `value_mm`, all bound to `outline_1`. Every one carries `role: null`.

---

## 0.5 Verified live, 2026-09-21 — feasibility and three new blockers

Everything below was measured on this machine today, not inferred. Plane state at the time: Paddle `:8829`
and Unlimited-OCR `:9011` up on `192.168.30.206`; **Qwen `:8009` went down mid-session** and the vision
checks were therefore run against the team server `ai-ws` (`shinrai` → `gemma-4-12B-it-fp8`, vLLM 0.28,
strict `json_schema`, vision, ctx 8192).

### Feasible — the plan's central bet holds

**F1 — a VLM reads these sheets, and the SKU checklist measurably improves it.** One shot on the real
rendered `596-260702-3147-BIN` page 1 (a hand-drawn part on a fax order form). Ground truth from the sheet:
obround plate **9 wide × 30 tall**, **R4.5**, holes **φ4穴 / φ5穴 / φ4穴**, **真鍮 t2mm × 8枚**.

| field | naive prompt | + SKU checklist | truth |
|---|---|---|---|
| `part_family` | bent_sheet ❌ | **flat_plate** ✅ | flat_plate |
| `overall_height_mm` | 30 ✅ | 30 ✅ | 30 |
| `thickness_mm` | 2 ✅ | 2 ✅ | t2mm |
| φ5 hole | ✅ | ✅ | φ5穴 |
| φ4 holes | `4-φ4` count 4 ❌ | **count 2** ✅ | 2 |
| `corner_radius_mm` | — | **4.5** ✅ | R4.5 |
| `quantity` | — | **8** ✅ | 8枚 |
| `overall_width_mm` | 30 ❌ | 30 ❌ @1100px · **9** ✅ @1500px | 9 |

**7 / 7 correct at 1500 px, in 5.4 s and 1 939 prompt tokens, on a 12B general-purpose model that is not
even the production reader.** The current pipeline produces none of these fields for this page. The three
checklist rules that earned their place are: family from what is DRAWN; `φD穴` is ONE hole and 穴 is never a
count; width is the HORIZONTAL span and its sub-dimension chain must sum.

**F2 — ≥1500 px on the long edge is a measured floor.** At 1100 px the overall width came back 30 (the
other axis); at 1500 px and 1900 px it is 9. Do not downscale a page below this to save tokens — a full
page costs only ~1 900 tokens, so there is nothing to save. `openai_compat` currently sends the
full-resolution PNG, which is correct; `0626c333`'s "compact page" was about the JSON payload, not pixels.

**F3 — every lift source is intact in git:** `sketchir_grammar.py` 483 · `cad_extraction.md` 263 ·
`feature_cap.py` 514 · `cad_j_repair.py` 1 011 · `perimeter_holes.py` 257 · `extract_sketch_qwen9b.py` 387.

**F4 — `ai-ws` is a usable vision lane independent of the box.** Useful when `:8009` is down, and its
8192-token ceiling is ample. Beware its **60-second identical-body response cache** — vary the prompt before
trusting any A/B (a repeat here returned in 1.4 s with `usage: 0`).

### Blockers found today, which outrank every task in §1

**B1 — THE PIPELINE CRASHES ON A REAL DRAWING, AND HAS BEEN ALL ALONG.**
A live run of `596-BIN` through `python -m drawing_pipeline` spent **12 minutes** in Stage 2 READ and then
died with an unhandled `IndexError` in Stage 7. It wrote **no `ir.json`, no `verify_report`, nothing** —
only the rastered page.

```
cad/standards.py:243  in _band      return hits[0]
IndexError: tuple index out of range
```

`_band(nominal, table)` computes `hits = tuple(val for hi, val in table if nominal <= hi)` and returns
`hits[0]`. `ISO_2768_M` correctly stops at **4000 mm**, so **any bare number above 4000 in any OCR row
empties `hits` and raises.** `_SIZE = r"[φΦ∅]?\s*(?P<dia>\d+(?:\.\d+)?)"` matches *any* number, and
`_general` is the catch-all every unmatched row falls into. Reproduced directly:

```
CRASH '6904'        -> IndexError          OK '2026' -> nominal_mm 2026.0, tolerance 2.0
CRASH '0369043998'  -> IndexError          OK '30'   -> nominal_mm 30.0,   tolerance 0.2
```

**596-BIN's fax header prints `0369043998`.** A phone number kills the job. Two more consequences:
`'2026'` (the date) does not crash — it silently becomes a 2026 mm toleranced feature; and **`isolate()`
wraps only `read`**, so Stages 6–9 have no isolation at all and one bad row destroys the document. §7A.4
says *"one failure is one empty collection, recorded, never swallowed"* — it is applied in one place.
This is very likely why `jobs/7197db5c2a…` and `jobs/9b63d674c5…` hold pages and no IR.

**B2 — THE RESULT CACHE IS UNREACHABLE, SO EVERY EXPERIMENT PAYS FULL PRICE.**
`runtime/cache.py::ResultCache` and `runtime/envelope.py::run_job` are complete and unit-tested
(`test_killed_run_resumes_identically`, `test_same_input_same_output`). **Neither `pipeline.py` nor
`job.py` imports them** — the only `runtime` module on the job path is `isolate`. **Tenth recorded instance
of registered-but-unreachable.** `ladder_corpus.py` has its own per-page resume (`_skip` when the file
exists), so the corpus tool is resumable and the product path is not.

**B3 — THE CORPUS IS A MULTI-DAY RUN, NOT AN AFTERNOON.** From `region_refiner.py`: *"wall time per page is
Unlimited-OCR's serialised work: 24 rungs × ~27 s = ~650 s, which is what a real page measures (625 s)… or
the acceptance of ~28 h for 160 pages."* And from `ladder_corpus.py`: *"THE '~28 HOURS' … WAS EXTRAPOLATED
FROM TWO PAGES, AND BOTH WERE EASY ONES. A census of all 160 gives 31 017 ink clusters: median 78 a page,
p90 277, max 13 090. Cost tracks clusters, so the real figure is **several days**."* Neither engine
parallelises (speed-up 1.0× at 2, 4 and 8), and the plane is single-slot. **Any task that says "run the
corpus" is not executable until B2 is closed.**

### What this changes

Tasks 1–9 are unchanged in content and now better justified — but **0a and 0b come first**, and Task 9
shrinks from a corpus sweep to a cached measurement set. Without 0a nothing finishes; without 0b nothing
can be iterated.

---

## 1. The six causes, each with its evidence

**C1 — the model is schema-forbidden from reporting a number it reads.**
`semantic/schema.py` lists `diameter_mm` in `FORBIDDEN` and `FEATURE_PROPERTIES` has **no value field at
all**. That schema is enforced by constrained decoding (`response_format: json_schema`,
`openai_compat.py:59`) and stripped a second time by `DROP` in `interpret.py:52`. Qwen reading `φ12` can
emit `{feature_type:"hole", linked_ocr:["ocr_041"]}` and nothing else. The SKU model returned
`{"kind":"rect","id":"plate","width":272,"height":200}` with `ops:[{extrude,height:9}]`, and the kernel
built it.

**C2 — nothing assigns width/height/thickness, so no solid is reachable.**
`ir/represent.py::_link_dims` copies a dimension into `params` only when `role ∈ {width,height,thickness}`.
All roles are null → every outline reaches `cad/features.py::_box()` with `params: {}` → `_box` returns
`None` → no solid → all five Stage 8 checks skip. Both role-assigning lanes dead-end:

* `semantic/cpu.py::_sku_cad_extraction` reads `outline["width_mm"]`, which needs `px_per_mm`, which
  `geometry/scale.py` derives from a printed 尺度 or a bound dimension span — **circular**.
* `evidence/wire.py::_sized` fires only when the outline carries a bbox, and picks the two largest plain
  numbers. Probed directly on the NAM OCR rows:

  ```
  _sized(outline_with_bbox, ocr) → width_mm 306.0, height_mm 143.0, thickness_mm 3.2
  _sized(outline_no_bbox,   ocr) → thickness_mm 3.2 only          ← what NAM hit
  ```

  306 × **143** on a 306 × 50 plate. Even when it fires it is wrong, because it cannot see which number
  labels which edge. A model looking at the page can.

**C3 — the model is handed ids with no geometry.**
`openai_compat._compact` sends `geometry: {slots:[{id},{id},…]}` — bare ids, no size, no position. On the
NAM page that is 417 slot ids and 76 cutout ids. Citing `geometry_refs` over that is guessing, and
`drop_unresolvable` then deletes every wrong guess.

**C4 — the CV lane floods the IR and nothing caps it.**
`geometry/slots.py::_from_ell` calls every ink contour with aspect ≥ 2.2 and area < 45 % of the page a
slot — every dimension line, leader, extension line and kanji stroke. `semantic/cpu.py::_apertures` then
cites all of them unconditionally. The SKU pipeline's `kernel/feature_cap.py` (duplicates · off-outline ·
overrun against `n-φ` callouts) has no counterpart here.

**C5 — there is no repair ladder.** `grep repair` over the whole tree finds one polygon fix in
`geometry/outline.py`. The SKU pipeline had `kernel/factory_kernel/cad_j_repair.py::_REPAIR_OPERATORS` —
`arc_to_chord`, `outline_exceeds_extent`, `self_crossing_outline`, `bend_l_profile`, `dimension_match`,
`perimeter_holes`, `hole_count` — looped by `repair_ir_from_verify` until verify passed or no operator
made progress. `perimeter_holes` placed holes from a stated chain (`74 | 80 | 80 | 74`) on a page where
`detect_circles` returned `raw_count: 0`.

**C6 — Stage 8 reports clean when nothing was built.** `cad/validate.py`: *"Five checks always run. A miss
is skipped, never a gate."* Zero geometry therefore returns `errors: []`, `status: proposed`. This is
**L-018** wearing new clothes, and it is why the regression did not trip an alarm.

**Also:** `tests/test_goldens.py::test_golden_cad_ink_job_is_stable` **fails in the full suite and passes
alone** — order-dependent. `geometry/holes.py::_ransac` calls skimage `ransac` on the unseeded global RNG,
so the pipeline is not reproducible despite `tests/test_same_input_same_output.py`.

---

## 2. Trust-boundary amendment (founder-confirmed 2026-09-21)

`DRAWING-PIPELINE-SPEC-2026-09-16.md` §2 states the law as:

> A model may propose a candidate and may direct attention. **It may never be the source of a number.**

and backs it with a real measurement: a VLM's own bbox scored **IoU ≈ 0** against known positions on this
stack. That measurement is about **positions the model estimates from pixels**. It was then applied to
**numbers printed on the drawing**, and those are a different thing: a `306` sitting on a dimension line is
*text*, and transcribing it is reading, not estimating.

§2 line 1 already says `PaddleOCR + Unlimited-OCR → recognised TEXT`. The amendment is that **Qwen-VL joins
that lane as a third text recogniser for dimension values**, under the same consensus as the other two —
which is independently justified, because PaddleOCR-**japan** does not read Latin, it transliterates it at
high confidence (`"0.608"` → `"ō.608"`; ks452 `5φ穴` → `Ｓゃ穴`), and an engineering drawing is the worst
possible page for that engine.

**The amended law, in one line:** *the model may report a value it read; it may never report a position.*
The drawing is the source of the number, not the model. `bbox`, `center`, `points`, `x`, `y`, `cx`, `cy`,
`width_px`, `height_px`, `radius_px` stay forbidden in the response schema and stay owned by the ink lane.
IoU ≈ 0 remains the reason.

---

## Global Constraints

- **No condition may skip the reader.** Stage 5b runs on every drawing page, always: no confidence gate, no
  `should_run` predicate, no fallback-only path. The SKU pipeline's own last correction (2026-09-14, *"VLM
  always looks"*) removed exactly such a gate; do not reintroduce one.
- **A proposal is ranked, never deleted.** `drop_unresolvable` is replaced by `mark_unresolved` in the
  Stage 5 → Stage 6 path. Nothing a reader produced disappears without a recorded reason.
- The amended trust boundary of §2 above is binding: values yes, positions no. Every coordinate-shaped field
  stays in `FORBIDDEN`, and a mutation test proves it.
- Where the ink measured the same feature, **the ink's coordinate wins**. The model's value fills only what
  the ink did not measure.
- Evidence hierarchy, restored from the SKU pipeline:
  `operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 › constraint_graph 3 › guess 1`.
- **Always emit.** A job never finishes with no solid and no error. Founder rule: FACTORY produces a model
  and flags its defects for the human; it does not refuse.
- Every repair operator is reached from **one** funnel between `verify` and `deliver`. The SKU tree recorded
  *nine* separate instances of an operator that was registered and unreachable — do not inherit that.
- `パターン作図` / CAM-dialog pages remain non-part pages and contribute no geometry. Page role affects part
  assignment and CAD aggregation only; it never skips a stage.
- TDD: every production behaviour begins with a failing regression, and every guard is mutation-proved.
- Measure with the plane **serial**. The model plane is single-slot; a second concurrent job takes it down
  with zero tunnel drops and every number from that window is void.
- Compare **geometry and OCR yield**, never bare verify scores (**L-018**): reading less scores higher.

---

### Task 0a: A job finishes — no number may crash the document

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/standards.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/pipeline.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/evidence/builder.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_cad_standards.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_pipeline.py`

**Interfaces:**
- Consumes: the IR dimension rows, including whatever the fax header contributed.
- Produces: a finished job on every input, with out-of-range and business-text rows recorded and skipped.

- [ ] Write a failing test asserting `standards(ir_with('0369043998'))` returns a row or nothing, never raises.
- [ ] Write a failing test asserting a whole job on a page carrying a phone number reaches `deliver`.
- [ ] Make `_band` total: out of table range is **no tolerance row**, recorded — not `hits[0]`.
- [ ] Refuse business text before `standards`: TEL/FAX/〒/mobile/dates/page counters/drawing numbers are not
      dimensions. This is the SKU checklist's rule 2/3 and it has no home in this tree.
- [ ] Cap a plausible nominal and record anything above it rather than modelling it (`2026` becoming a
      2026 mm toleranced feature is the same fault not raising).
- [ ] Wrap `assemble`, `interpret`, `represent`, `build`, `verify`, `deliver` in `isolate()` at document
      level, so §7A.4 holds on every stage and not only on `read`.
- [ ] Prove two mutants red: `_band` restored to `hits[0]`, and the isolation removed from `build`.
- [ ] Re-run `596-BIN` end to end and confirm an `ir.json` and a `verify_report.json` exist.

### Task 0b: The read is paid for once

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/pipeline.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/job.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_read_is_cached.py`

**Interfaces:**
- Consumes: the page content hash plus the treatment/engine/model/table versions `cache_key` already takes.
- Produces: settled OCR rows served from `ResultCache` on a repeat run, with the engines never called.

- [ ] Write a failing test proving a second `read` of the same page issues **zero** engine calls.
- [ ] Write a failing test proving a changed page, treatment set or engine set misses the cache.
- [ ] Call the existing `ResultCache` from `pipeline.read`; do not write a second cache.
- [ ] Accept a `ladder_corpus` per-page JSON as a cache source — its `results[]` rows already carry `id`,
      `final_bbox`, `text`, `consensus`, `agreement` and `treatments_run`, which is exactly `_ocr_row`'s
      shape, so a swept page needs no adapter beyond the read.
- [ ] Add `FACTORY_READ_CACHE_DIR`; absent means today's behaviour, so nothing is forced on the sidecar.
- [ ] Extend `test_every_registered_operator_is_reached.py` to cover `runtime.envelope` / `ResultCache`, so
      the tenth unreachable operator is also the last.
- [ ] Measure: the same drawing twice, and record both wall times in the combined report.

### Task 1: The response schema carries a read value

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/schema.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/interpret.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_schema.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_interpret.py`

**Interfaces:**
- Consumes: the page image, the consensus OCR rows, the Stage 4 evidence ids.
- Produces: features that may carry `value_mm`, `diameter_mm`, `pitch_mm`, `pcd_mm`, `count`, `thickness_mm`,
  each with `value_source: "read"` and the `linked_ocr` id it was read from where one exists.

- [ ] Write a failing test proving a feature carrying `diameter_mm: 12` survives `interpret` intact.
- [ ] Write a failing test proving `bbox` / `center` / `points` / `x` / `y` are still stripped, and a mutant
      that removes one from `FORBIDDEN` turns it red.
- [ ] Add the value fields to `FEATURE_PROPERTIES`; keep `additionalProperties: False`.
- [ ] Remove the value keys from `FORBIDDEN` / `DROP`; leave every coordinate-shaped key in place.
- [ ] Stamp `value_source` so a read value is distinguishable from a measured one downstream.
- [ ] Run the semantic suite and both mutants.

### Task 2: Stage 5b — the SKU proposal lane, on every page

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/propose.py`
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/sketchir_schema.py`
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/skills/sku_sketchir.md`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/__init__.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/pipeline.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_propose.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_pipeline.py`

**Source material (still in git, both battle-tested — lift the shape, not the module):**
`a602e3b0:projects/shinrai/factory/vision/skills/cad_extraction.md` (the reading checklist, SketchIR v1/v2,
the JA symbol table, the SOFT/HARD clarify split) and
`a602e3b0:projects/shinrai/factory/vision/sketchir_grammar.py` (the bounded-array `json_schema` for
constrained decoding, with `grammar` / `schema_violations` recorded on every attempt).

**Interfaces:**
- Consumes: the page image, the OCR rows, the outline/hole/slot evidence with **sizes and centres included**
  (see Task 3), the scale.
- Produces: a SketchIR-shaped proposal — `entities` / `features` / `dimensions` / `ops` — with every value
  tagged `source: "vlm"` and **no** coordinate fields on it.

- [ ] Write a failing test proving `propose` is called for every drawing page, with no gate in front of it.
- [ ] Write a failing test proving a page whose evidence pools are empty still produces a proposal.
- [ ] Port the reading checklist into `sku_sketchir.md`, dropping every instruction to emit `center`,
      `corner`, `points` or a bbox; keep OUTPUT DISCIPLINE rule 5 (every `target` names a declared id).
- [ ] Port the bounded-array constrained-decoding schema; record `grammar` and `schema_violations` per
      attempt so "enforced / refused / ignored" is a fact in the trace.
- [ ] Wire `propose` into `pipeline.interpret` as an additive second ask; the reference-only look stays.
- [ ] Prove with a mutant that deleting the call turns a pipeline test red.
- [ ] Run the semantic and pipeline suites.

### Task 3: The model can tell the evidence ids apart

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/openai_compat.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_openai_compat.py`

**Interfaces:**
- Consumes: the Stage 4 page package.
- Produces: a payload where every cited pool entry carries at least `id`, size and normalised centre, and
  where the pools are capped to what Task 5 kept.

- [ ] Write a failing test proving a slot id in the payload carries its size, not just its id.
- [ ] Write a failing test proving the payload stays under the model's context budget on a 417-entry page.
- [ ] Replace `_ids`'s bare-id projection with an id + size + normalised-centre projection.
- [ ] Keep `PAIRWISE` (`near` / `inside`) out of the payload — 76 686 `near` rows once reached the IR.
- [ ] Run the transport suite.

### Task 4: A proposal is ranked, not dropped

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/evidence/provenance.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/interpret.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ir/features.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ir/dimensions.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_evidence_provenance.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_ir_represent.py`

**Interfaces:**
- Consumes: reader features and the provenance index.
- Produces: the same features with `resolved: true|false`, `evidence_rank`, and the unresolved ids recorded
  under `unresolved_refs` — none removed.

- [ ] Write a failing test proving a feature whose `geometry_refs` resolve to nothing still reaches the IR.
- [ ] Write a failing test proving that when the ink measured the same hole, the **ink's** centre is used and
      the model's value is not allowed to move it.
- [ ] Add `mark_unresolved` beside `drop_unresolvable`; switch the three Stage 5/6 call sites to it.
- [ ] Add the evidence-rank table and use it to break every reader disagreement.
- [ ] Leave `evidence/builder.py:97` (link features) on `drop_unresolvable` — a link between two ids that do
      not exist is not a reading.
- [ ] Run the evidence and IR suites plus a mutant that reverts one call site.

### Task 5: Cap the CV pools before they reach the IR

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/cap.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/page.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/cpu.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_geometry_cap.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_cpu.py`

**Source material:** `a602e3b0:projects/shinrai/factory/kernel/factory_kernel/feature_cap.py`.

**Interfaces:**
- Consumes: the raw geometry pools and the page's `n-φ` / `n-` count callouts.
- Produces: the same pools with duplicates merged, off-outline entries dropped, and counts capped against
  the callouts — plus a `capped` ledger recording what was removed and why.

- [ ] Write a failing test on a real page proving 417 slots reduce to the handful the sheet draws.
- [ ] Write a failing test proving a capped pool never removes an entry a callout accounts for.
- [ ] Port dedup, off-outline and count-overrun capping; record every removal.
- [ ] Stop `cpu._apertures` citing every aperture id unconditionally; cite the kept pool.
- [ ] Run the geometry and semantic suites.

### Task 6: Roles come from the reader, and unlock the scale

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/evidence/wire.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/scale.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ir/represent.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_evidence_wire.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_geometry_scale.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_ir_represent.py`

**Interfaces:**
- Consumes: the reader's role assignment (Task 1/2) and, where absent, the dimension-line direction.
- Produces: `width_mm` / `height_mm` / `thickness_mm` on the outline, `role` on the dimension rows, and
  `px_per_mm = outline_span_px / width_mm` fed back into the package.

- [ ] Write a failing test on the real NAM OCR rows asserting `306 → width`, `50 → height`, `16 → thickness`
      — and asserting that today's two-largest heuristic (306 × 143) is **not** what comes out.
- [ ] Prefer the reader's role; fall back to dimension-line direction, never to "largest number".
- [ ] Break the circularity: derive `px_per_mm` from the resolved outline width and feed it back so the rest
      of the package gains millimetres.
- [ ] Widen the gauge pattern so a trailing gauge (`SS16t`, `16t`) is read as thickness.
- [ ] Run the evidence, geometry and IR suites.

### Task 7: The repair ladder, reachable from one funnel

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/repair.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/__init__.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/validate.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/pipeline.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_cad_repair.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_every_registered_operator_is_reached.py`

**Source material:** `a602e3b0:projects/shinrai/factory/kernel/factory_kernel/cad_j_repair.py` —
`_REPAIR_OPERATORS` and `repair_ir_from_verify`, including the ordering comments (`outline_exceeds_extent`
before the rebuild-from-extent; `perimeter_holes` before `hole_count`).

**Interfaces:**
- Consumes: the built IR and the Stage 8 report.
- Produces: a repaired IR and a `repairs` ledger naming every operator that fired and what it changed.

- [ ] Write a failing test proving repair runs between `verify` and `deliver` on every route, including a
      joined multi-part document.
- [ ] Extend `test_every_registered_operator_is_reached.py` to cover the new registry.
- [ ] Port the operators and the bounded loop; gate each on its own issue codes as the original did.
- [ ] Enforce **a repair may not cost a body** — a repair that reduces the part count is refused even when
      the score improves.
- [ ] Judge a repair by what it changed, not by an averaged score.
- [ ] Prove three mutants red: repair-not-called, body-count-guard-removed, operator-order-swapped.
- [ ] Run the CAD suite.

### Task 8: Always emit, never report clean on nothing, and be reproducible

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/validate.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/cad/features.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/holes.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_cad_validate.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_same_input_same_output.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_goldens.py`

**Interfaces:**
- Consumes: the built CAD and the IR.
- Produces: a best-estimate solid with its defects named, or an explicit `no_solid` **error**.

- [ ] Write a failing test proving a job with no solid reports `no_solid` as an error, not as `skipped`.
- [ ] Write a failing test proving a best-estimate solid is emitted from the reader's width/height/thickness
      when the ink supplied none, carrying a `best_estimate` flag and the list of what is unproven.
- [ ] Write a failing test proving two runs of the full suite produce byte-identical goldens.
- [ ] Seed the skimage RANSAC call in `geometry/holes.py::_ransac`; do not rely on the global RNG.
- [ ] Run the full suite twice and diff, then confirm `test_golden_cad_ink_job_is_stable` is green in-suite.

### Task 9: Measure against the SKU baseline and write it down

**Files:**
- Modify: `docs/factory/DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`
- Modify: `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md` (§2 amendment, §4.5 / §7.3)
- Modify: `docs/factory/DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`
- Modify: `STATUS.md`, `AGENTS.md` §0

**Interfaces:**
- Consumes: the eleven-drawing customer corpus and the thirteen STL pairs.
- Produces: a per-drawing table of geometry, OCR yield and verify outcome against the SKU numbers.

- [ ] Do **not** attempt all 69. Pick a **10-drawing measurement set** spanning easy/standard/complex, pay
      its read cost once under Task 0b, and iterate Stages 4–9 against the cache. A full 160-page sweep is
      a multi-day background job (B3) and is not an iteration loop.
- [ ] Run **serially** against the live plane; abort and re-run anything that spans a tunnel drop.
- [ ] Record OCR character count, doc-lane length and lane beside every score (**L-018**); compare geometry.
- [ ] Score against the sheet as well as the STL — five of thirteen customer STLs are the formed part while
      the drawing orders the flat blank.
- [ ] Record the §2 amendment as law, with the values-yes / positions-no line and the IoU ≈ 0 reason intact.
- [ ] Record what is still missing and what was measured, not what was hoped.

---

## Order and expected effect

| | tasks | expected | why here |
|---|---|---|---|
| **0** | **0a → 0b** | a job finishes at all, and a re-run costs seconds | without 0a nothing completes; without 0b nothing can be iterated (B1 · B2 · B3) |
| **A** | 1 → 2 → 3 → 4 | the reader's numbers reach the IR | de-risked by F1 — the read is already 7/7 on 596-BIN |
| **B** | 6 | solids appear on the easy tier | the one that turns `no_solid` off |
| **C** | 5 → 7 → 8 | noise capped, wrong geometry repaired, nothing ships silently empty | |
| **D** | 9 | the number that says whether any of this worked | on 10 drawings, not 69 |

**0a is the single highest-value hour in this plan** — it is a total function and an `isolate()` call, and
until it lands a drawing with a phone number on it cannot produce output at all. **0b is the second** —
it converts a ~650 s/page loop into a replay, which is what makes A–C measurable this week rather than
next month. Task 6 remains the shortest path to a solid and depends only on Task 1.

## Out of scope

- Restoring `kernel/`, `vision/`, `eval/` or `benchmark/` as trees. Named modules are lifted by shape into
  the nine stages; the deleted packages stay deleted.
- Multi-part splitting, part crops and the joined-document lane. They are a real gap against SKU
  (`detect_parts_on_page`, `part_crops.py`, `combine_page_irs`) and they get their own plan once a
  single-part drawing builds.
- Model-owned coordinates, in any form, under any flag.
