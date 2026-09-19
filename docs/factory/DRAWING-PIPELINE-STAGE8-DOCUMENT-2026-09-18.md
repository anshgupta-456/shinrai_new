# DRAWING PIPELINE — Stage 8 VERIFY

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-19** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.7–4.9 · §11.5 · §11.6 · §10 rows 14 · 15 · flowchart `ST8`
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)

This is the Stage 8 **working document**. LINEAR-8's "Stage 8 Finish" mixed repair, scoring, and emit into one loop. That is **not** this stage. Here Stage 8 is **VERIFY**: prove the CAD matches the drawing and can be made. Every result is a **number on the record**. Nothing here is a gate.

Stages 1–7 already run on `pipeline.run`. Stage 6 owns the open IR and the driving mark. Stage 7 owns the constrained sketch, the feature tree, the flat blank, and the resolved ISO/JIS bands. 10d `cad.cam` already emits shop-dialog records from stages **1–6 only**. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. `kernel/factory_kernel/verify.py` is **not in this checkout** — do not vendor-fork it.

`pipeline.verify` writes `job["verify_report"]` from `cad.validate`. `cad.dfm` is a named function on the same table and is folded into Stage 9's deliver blob so quoting sees findings without a second funnel.

**Emission already happened.** Spec §11.5: CAD always runs; readiness (`draft` / `review_required` / `quote_ready`) is a **derived label**; human approval remains the manufacturing authorisation. Gating Stage 9 behind this report would reintroduce the conditional the rest of the pipeline removed, and it would contradict the founder rule that Factory **always produces a model and flags defects**.

The word `verified` is **not written here**. Status stays `proposed`. An insufficiently supported feature is demoted to `proposed` and reported. Evidence is never deleted.

---

## Why this stage exists

A solid that exists is not a solid that matches the drawing. Topology, STEP round-trip, re-dimension, mass, and unfold round-trip are five different questions. Scoring them into one number is how a blind pass used to beat a correct read (L-018). Each check is a named row. `ok: True` / `False` / `None` (skipped).

§11.5's re-dimensioning is the strongest check in the pipeline: measure the built solid for **every stated dimension** and compare against the ledger, within the tolerance Stage 7 resolved. That is strictly stronger than silhouette IoU, because it is per-dimension and it **names which one failed**. It is also what proves the CAM records: a record set that survives being built into a solid and re-measured is a record set worth sending to a laser.

DFM is the quoting question, not the CAD question. A Ø2 hole through 3.2 mm stock is a named finding even when the solid is topologically fine. A clean 8 mm hole on an 80×80 plate is silent — the table does not invent complaints.

A failure in Stage 7 (no OCCT, empty solids) **degrades this stage to skipped rows**, not to a suite failure and not to a refused job. Same fail-soft as undeployed SAM.

---

## What this stage receives

| Input | Source | Why it is here |
|---|---|---|
| Stage 7 `job["cad"]` | `cad.build` | `solids` (maybe empty), `sheetmetal` unfold / blank size, `standards.resolved` bands, `tree` |
| Stage 6 IR | `job["ir"]` | driving dimensions for re-dimension; feature params + centres for DFM |
| Stage 4 package | `job["package"]` | material / thickness / blank notes already harvested into sheetmetal |

This stage does **not** receive: a page PNG, a Qwen POST, a part crop, a score threshold, a CAM dialog schema.

`(46)` / struck never enter re-dimension: Stage 6 already marked them `driving: False`. This stage honours that set. Mutant: count them as stated dimensions → the driving-only filter goes red.

---

## What this stage does / does not

**Does:** run five named checks every job · skip a check that has no solid / no mass / no unfold (`ok: None`, `skipped`) · name DFM findings from a versioned rule table · stay silent on a clean part · keep `status: "proposed"` · never delete a feature.

**Does not:** OCR · fit a circle · bind `φ12` · ask Qwen · crop · solve GCS · emit CAM / STEP / DXF · write `verified` · fail the suite because OCCT is missing · gate Stage 9 behind a score · run repair operators · invent a millimetre.

---

## Data contract

`pipeline.verify` writes `job["verify_report"]`. Absence of a collection is `()`. Shape:

```
{ status: "proposed",
  errors: tuple of check names where ok is False,
  checks: ({name, ok, skipped?, ...}, ...) }
```

Check names, **always**, in this order:

```
topology · step_roundtrip · redimension · mass · unfold_roundtrip
```

`ok` is `True` / `False` / `None`. `None` means skipped (no solid, no mass, no unfold). `errors` lists only `ok is False`. Unknown extra keys on a row survive.

`cad.dfm` returns:

```
{ findings: ({code, feature_id?, ...}, ...),
  status: "proposed",
  version: "2026-09-18" }
```

Absence of a finding is `()`. Unknown `feature_type` contributes nothing. A finding names the rule, the feature id when one exists, and the numbers — never a score.

---

## Five checks (§11.5 / build-order 14)

Named table `CHECKS`, not a filter. Every job walks all five. A missing library is a skip, not a branch.

| Name | Spec | This checkout (OCCT installed) | When a shape is present |
|---|---|---|---|
| `topology` | OCCT `BRepCheck_Analyzer`: closed, manifold, no self-intersection | empty solids → `ok: None`, `skipped: "no_solid"`; flag-only row (`solid: True`, no shape) → `ok: True` (constructed); a kept `shape` → BRepCheck (`is_valid`, `n_faces`, `n_edges`) | CadQuery `Shape.cast` + `BRepCheck_Analyzer` |
| `step_roundtrip` | export, re-import, compare volume · bbox · face/edge count — catches **emitter** bugs | no shape → same skip/flag as topology; a kept `shape` → CadQuery STEP export/import (`imported_volume_mm3`, `volume_delta_mm3`, faces/edges) | write STEP, read it back, compare |
| `redimension` | measure the solid for **every driving stated dimension**, within Stage 7's resolved band | driving dims (`driving is not False`); two-point hypot, one-ref **diameter** from IR params, one-ref outline **width/height**. When a `shape` exists, outline extents come from the B-rep bbox, not IR params. Band is `cad.standards.resolved` (ISO 286 H7/g6, 精級/中級/粗級); else ISO 2768 中級. Names the failing id | bbox of the OCCT solid for outline extents; diameters stay IR until holes are cut into the check |
| `mass` | volume × density vs stated weight; flat-blank area vs stated blank size | blank area `width_mm × length_mm` when both exist; a solid `volume` wins over the blank; `ok: False` if `weight_g` disagrees or package `blank_width_mm`/`blank_length_mm` disagree (>0.5 mm); else `skipped: "no_mass"` | solid volume × density when a solid exists |
| `unfold_roundtrip` | refold the flat with the same K-factor; unfold and refold agree | arithmetic: `formed_length_mm ≈ flat_length_mm + Σ BD` within **0.1 mm** (Stage 7 already proved the formula). `skipped: "no_unfold"` when either length is missing | same arithmetic plus a geometric refold when both solids exist |

The §6 silhouette re-projection (`MIN_VIEW_IOU`) stays the **shape-level companion**. It is MEASURE / eval, not a sixth check in this table.

---

## DFM (§11.6 / build-order 15)

Standard sheet-metal rules, as a **versioned table** (`VERSION = "2026-09-18"`), not scattered policy. `RULES` is ordered. Each function returns a tuple of findings. Empty is silent.

| Rule | Bound | Code | This checkout |
|---|---|---|---|
| minimum hole diameter | ≥ **T** (laser) | `hole_smaller_than_material` | gated: Ø2 vs T=3.2 names `h1` |
| hole to edge | ≥ **2 T** | `hole_to_edge` | implemented; silent on the clean 80×80 plate |
| hole or slot to bend | ≥ **2.5 T + R** | `hole_to_bend` | stated `position_mm` only; hole/thread centre **or** slot `offset_x_mm` / centre. Missing position invents nothing |
| minimum flange length | ≥ **4 T + R** | `minimum_flange_length` | reads `cad.sheetmetal.flanges_mm` (harvest writes the key, so `cad.build` can fire it) |
| minimum inside bend radius | ≥ **T** (mild steel) | `minimum_inside_bend_radius` | implemented |
| minimum slot width | ≥ **T** | `minimum_slot_width` | implemented |
| bend relief | notch ≥ T at an interrupted bend | `bend_relief` | slot/cutout crossing a stated bend, no `bend_relief`/`relief`/`notch` of width ≥ T |

Punch ≥ 1.2 T is the same `hole_smaller_than_material` row with a different bound later — not a second code, not a branch today. The laser bound (T) is what the corpus uses.

The repo's old `verify.py` already had `hole_smaller_than_material` and `holes_off_plate`. This table is the complete set. `holes_off_plate` is a Stage 3/4 geometry fact (centre outside the outline), not a DFM millimetre bound; it is not duplicated here.

---

## Named functions

```
cad.validate     ← job → verify_report (five checks)
cad.dfm          ← ir + cad.sheetmetal → findings
pipeline.verify  ← the funnel slot; calls cad.validate
```

```python
from drawing_pipeline.cad import call

report = call("cad.validate", job)
findings = call("cad.dfm", job)
```

`pipeline.verify`:

```python
def verify(job):
    from drawing_pipeline.cad import call as cad_call
    return {**job, "verify_report": cad_call("cad.validate", job)}
```

Lazy import. Keep `pipeline.py` under 200 lines, no `crop`, no `If`/`IfExp`. `drawing_pipeline/__init__.py` stays free of the CAD table (0c). `cad.crop` is still `KeyError`.

DFM is **not** a pipeline stage of its own. Stage 9 `cad.deliver` calls it so `job["dfm"]` rides with the CAM records. `pipeline.verify` does not have to.

---

## Tests this stage owns

| # | Input | Must produce |
|---|---|---|
| **14** (build-order) | empty solids | five named checks present, in order; topology and STEP `ok is None`; `status == "proposed"` and `status != "verified"` |
| **14** unfold | Stage 7 L-profile `50 + 80`, T=3.2, R=3.2 | `unfold_roundtrip.ok is True`, `abs(delta_mm) < 0.1` |
| **15** (build-order) | Ø2 hole, T=3.2 | `hole_smaller_than_material` names `h1` |
| **15** clean | Ø8 hole centred on 80×80, T=3.2 | `findings == ()` |
| **14** redimension | holes 100 mm apart, stated 143 | `ok is False`, `failed` names `d1`; ISO 2768 中級 ±0.3 on 100 mm lets 100.15 through; `(46)` is not counted |
| **14** redimension (dia / outline) | hole Ø10 vs stated φ12; outline 80×50 vs stated 100 | both name `d1` |
| **14** redimension (bands) | φ12H7 measured 12.15; span 12.15 vs `12 精級` | both fail Stage 7 resolved (H7 +0.018/0; 精級 ±0.1). 中級 ±0.2 would have passed |
| **14** mass | blank 100×446×9 SPHC | volume 401400 mm³, mass = volume × 0.00785 g/mm³; stated `weight_g=1` is `ok is False`; package blank 90×446 disagrees |
| **15** hole-to-bend | hole at x=10, bend `position_mm=11`, T=R=3.2 | `hole_to_bend` names `h1`; need `2.5T+R`. A bend without position contributes nothing |
| **15** slot-to-bend | slot `offset_x_mm=10`, same bend | `hole_to_bend` names `s1` |
| **15** relief | slot crossing a stated bend, no relief | `bend_relief`. Same slot with `bend_relief` width ≥ T is silent |
| **15** flange | outline `flanges_mm=(10, 80)` through `cad.build` | harvest writes `flanges_mm`; `minimum_flange_length` names 10 (`4T+R` = 16) |

---

## What Stage 8 does not do

| Later / elsewhere | Why it is not this stage |
|---|---|
| 10d `cad.cam` / Test 19 | already built; short path from stages 1–6 |
| Stage 7 GCS / K-factor / tap drill | already built; this stage **consumes** those numbers |
| Stage 9 `cad.deliver` · STEP / DXF / BOM files | always emit; this stage only records |
| Flowchart `V7` "ALL REPAIR OPERATORS" | superseded Factory Mechanical Review. This pipeline **demotes and reports**. It does not rewrite the IR |
| `kernel/factory_kernel/verify.py` | not in this checkout; not vendored. Spec said reuse; the named `cad.validate` table is the drawing_pipeline stand-in |
| Installing OCCT / CadQuery | done 2026-09-19 in the `dev` extra; this stage consumes `shape` |
| §6 silhouette `MIN_VIEW_IOU` | MEASURE / eval companion |
| Dual 69 / goldens / sidecar `FACTORY_PIPELINE_MODE` | measurement / deploy |
| Downloading SAM / M-LSD / ESRGAN | Stage 3 decode stays `()` |
| Killing `:8009` | not required |
| ISO 1101 / ISO 1302 | §9.0.3 R7 cut |
| Cropping a part | a part is still ids |
| Readiness as a gate | derived label, elsewhere |

---

## Wiring already in place

| Piece | State |
|---|---|
| `pipeline.STAGES` includes `"verify"` | ✅ runs every job |
| `pipeline.verify` | ✅ `cad.validate` → `job["verify_report"]` with `checks` |
| Five named checks, fixed order | ✅ `topology` · `step_roundtrip` · `redimension` · `mass` · `unfold_roundtrip` |
| Missing solid → skip, not fail | ✅ `ok is None` |
| Unfold arithmetic < 0.1 mm | ✅ |
| Re-dimension diameters + outline extents | ✅ closest feature param when only one geometry_ref |
| Stage 7 resolved bands | ✅ ISO 286 / 精級 when present; else ISO 2768 中級 |
| Mass vs stated blank size | ✅ `blank_width_mm` / `blank_length_mm` |
| DFM versioned table | ✅ `VERSION 2026-09-18` |
| Ø2 vs T named; clean plate silent | ✅ |
| `status` stays `proposed` | ✅ never `verified` |
| `cad.dfm` on `FUNCTIONS` | ✅ also folded into `cad.deliver` |
| CadQuery / build123d / OCCT | ✅ `cadquery 2.8.0` · `build123d 0.11.1` · OCP 7.9 in the `dev` extra. Emitters keep `shape` on the solid row |
| Real BRepCheck / STEP round-trip / measure-the-B-rep redimension | ✅ BRepCheck on a kept shape; STEP volume/bbox/face/edge; outline extents from B-rep bbox; mass prefers solid volume. Flag-only / empty still skip. IR diameters unchanged |
| hole-to-bend · slot-to-bend · bend relief · harvested flanges | ✅ stated `position_mm` only; missing position invents nothing. `flanges_mm` is on the sheetmetal record |
| kernel `verify.py` | ❌ not in this checkout |

---

## In-stage leftover (not a skip-score)

OCCT leftover **closed 2026-09-19** after install. CadQuery + build123d are in the `dev` extra. Solids keep `shape`. Topology runs `BRepCheck_Analyzer`. STEP export/import compares volume / bbox / face / edge. Outline re-dimension reads the B-rep bbox. Mass prefers solid volume × density. Flag-only rows (tests that monkeypatch `solid: True` without a shape) still mean constructed, not skipped. Empty solids still skip.

Punch ≥ 1.2 T is still not a second DFM code. Dual 69 is still measurement. `:8009` is not killed.

---

## Gates

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_cad_validate.py tests/test_cad_dfm.py tests/test_pipeline.py tests/test_cad_build.py -q
uv run pytest tests/ -q
```

Must stay green: five named checks present; missing solid → topology/STEP `ok is None`; a 10×20×3.2 box is BRepCheck-valid (6 faces / 12 edges), STEP volume 640 mm³, mass from that volume not the blank, outline bbox not IR params; unfold delta < 0.1 mm; Ø2 vs T=3.2 is `hole_smaller_than_material`; clean plate `findings == ()`; `status != "verified"`; `(46)` still not driving; φ12H7 / 精級 bands used when resolved; slot-to-bend names `s1`; harvested flanges fire `minimum_flange_length`; `pipeline.crop` KeyError; `pipeline.py` <200 lines and branch-lint clean; 0c still free of `openai_compat` imports.

Current gates (2026-09-19 OCCT): full suite **541 passed**, 1 skipped.

---

## Build order (this stage only)

Follow spec §10 rows **14 → 15**. Independently measurable on synthetic geometry. No OCR, no model plane, no corpus.

1. Named `cad.validate` + `call`. Five checks always present. Empty solids skip topology/STEP. Status is `proposed`.
2. `unfold_roundtrip` agrees within 0.1 mm on the Stage 7 L.
3. Named `cad.dfm`. Ø2 vs T is named. Clean plate is silent. Version stamped.
4. Wire `pipeline.verify`. Keep pipeline <200 lines.
5. OCCT BRepCheck / STEP / B-rep redimension — **done 2026-09-19** (CadQuery 2.8.0 + build123d 0.11.1 in the `dev` extra).

A Qwen look is still not a coordinate. Dual 69 stays stopped. Do not kill `:8009`.
