# DRAWING PIPELINE — Stage 7 BUILD

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-18** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.7 · §11.0–11.4 · §10 rows 12 · 13 · 17 · 18 · §9.1 Tests 5, 6, 15
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)
Plan: [`../superpowers/plans/2026-09-18-stage7-build.md`](../superpowers/plans/2026-09-18-stage7-build.md)

This is the Stage 7 **working document**. LINEAR-8 has no BUILD stage — the old Factory CAD emitted a solid from SketchIR and called that CAD. That is **not** this stage. Here Stage 7 is **BUILD**: the Stage 6 IR becomes a **constrained sketch**, a **feature tree**, a **flat blank**, and **resolved standards**. Coordinates on the IR stay evidence. The solver reports how far it moved them.

Stages 1–6 already run on `pipeline.run`. Stage 6 owns the open Engineering IR and has already marked `(46)` / struck **not driving**. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. `kernel/factory_kernel/` is **not in this checkout** — do not vendor-fork `constraint_graph.py`, `resolve.py`, or `ir.py`.

`pipeline.build` writes `job["cad"]`.

**10d `cad/cam.py` is not this stage.** Spec §11.0a: `cam_records.json` depends on stages **1–6 only** — no solver, no OCCT, no unfold, no STEP writer. That is the **short path** and the shop's primary deliverable (Test 19). This document is the **long path** (§11.1–11.4). A failure here degrades to unvalidated records, not to nothing. Do not start 10d, Stage 8 VERIFY, or Stage 9 DELIVER from this document.

---

## Why this stage exists

Stage 6 is a bag of fixed points plus named constraints. A drawing does not state coordinates. It states *this edge is horizontal, these holes are concentric, this distance is 308*. Without a solver the sketch cannot move when a dimension changes, and `dof_remaining` — the only non-gameable measure of how much of the sheet we understood — does not exist.

The 69 drawings are Japanese sheet-metal fabrication sheets (`t3.2`, `SPHC`, `Z曲げ`, `L曲げ`). The shop cuts a **flat blank** and folds it. A pipeline that emits only the formed solid has not produced the deliverable. K-factor unfold is arithmetic, not research.

A number on a drawing is rarely just a number. `M8` is a tap drill of 6.75 mm. Unstated tolerance is ISO 2768 / JIS B 0405 中級, not silence. Those lookups belong here so Stage 8 can re-dimension against a **specification**, not a guess.

OpenSCAD is not a CAD kernel. It stays the fast preview. The manufacturing path is OCCT.

---

## What this stage receives

| Input | Source | Why it is here |
|---|---|---|
| Stage 6 `ir` | `job["ir"]` | `features` · `dimensions` · `relationships` · `constraints`. Centres and millimetres already copied from Stage 4 ids |
| Stage 4 package | `job["package"]` | parts, scale, material / gauge notes, bend evidence. Ink positions are the solver's **initial guess** |
| Stage 6 driving set | `ir.driving` / `constraints` with `driving is not False` | `(46)` and struck are already absent. This stage must not put them back |

This stage does **not** receive: a page PNG, a Qwen POST, a part crop, raw paddle/uocr, a Stage 5 look bbox, a CAM dialog schema.

---

## What this stage does / does not

**Does:** solve the 2D constraint set from Stage 6 · count `dof_remaining` · report `solve_residual_mm` / `max_point_move_mm` · resolve ISO/JIS callouts into bands and tap drills · compute bend allowance / deduction / flat length from a versioned K-factor table · build a feature tree (CadQuery **and** build123d, always, when the library is present) · keep unknown `feature_type` as data (Test 6) — a type with no realiser is not extruded away.

**Does not:** OCR · fit a circle · bind `φ12` · ask Qwen · crop · delete a feature · invent a millimetre the evidence did not already bind (Test 5) · pass `(46)` / struck to the solver as driving (Test 15) · invent assembly constraints between parts · run BRepCheck / STEP round-trip / re-dimension / DFM (Stage 8) · emit `cam_records.json` / STEP / DXF / BOM files (Stage 9 / 10d) · gate emission behind a score.

---

## Data contract

`pipeline.build` writes `job["cad"]`. Absence of a collection is `()` / `{}`. Shape:

```
{ solve: { points, dof_remaining, solve_residual_mm, max_point_move_mm, status },
  standards: { resolved[] },
  sheetmetal: { bends[], flat_length_mm, k_factor, status },
  tree: { ops[], emitters[] },
  solids: () }          # empty when OCCT is not installed
```

Unknown extra keys survive. A missing CadQuery / build123d / OCCT install is an **empty contribution**, not a skipped stage — the same fail-soft as undeployed SAM.

`verified` is **not** written here. That word belongs to Stage 8.

### Solve (§11.1)

Ink positions are the initial guess. The solver is `scipy.optimize.least_squares` (BSD, already in the drawing_pipeline extra). ~300 lines, deterministic, unit-testable.

Closed residual kinds (named table, not a filter — unknown Stage 6 types survive as data and contribute **no** residual):

```
coincident · horizontal · vertical · parallel · perpendicular · tangent ·
equal · concentric · symmetric · distance · diameter · radius · angle
```

| Field | Rule |
|---|---|
| `points` | id → solved `(x_mm, y_mm)`. Missing scale → pixel space, recorded |
| `dof_remaining` | how under-constrained the sketch is. Ledger column |
| `solve_residual_mm` | RMS of residuals after minimise |
| `max_point_move_mm` | max distance a point moved from the ink guess. A large move is a **recorded disagreement**, not a silent accept |
| `status` | `proposed`. Never `verified` |

`(46)` / struck never enter the residual set. Stage 6 already dropped them from `ir.driving` and from `ir.constraints` of `type: dimension`. Mutant: feed them in → Test 15 goes red.

Escape hatch, not v1: FreeCAD headless (`planegcs`) is LGPL-2.1 — founder/legal, not a build decision. **SolveSpace Python bindings are GPLv3 and are excluded.**

`kernel/factory_kernel/constraint_graph.py` is **not in this checkout**. Do not vendor-fork it. The GCS reads Stage 6 `constraints[]`.

### Standards (§11.4 / build-order 12)

Lookups over published tables. Deterministic. Cheap. Pure data — zero geometry risk.

| Callout | Standard | Resolves to | This corpus |
|---|---|---|---|
| `φ12H7` / `φ20g6` | ISO 286 | `12 +0.018/0` | ⚠ demoted — **one** explicit fit in 151 drawings. Keep the table |
| no band stated | **ISO 2768** / **JIS B 0405** 精級/中級/粗級 | 中級, 6–30 mm → **±0.2** | the common case |
| `M8`, `M8×1.25`, `2-M6 深10` | ISO 261 / 965 | pitch 1.25; **tap drill 6.75**; depth; count | Test 19's `dia=10.3` is M12 tap drill — that resolution lives here, the CAM record is 10d |
| `2-6.6キリ`, `3-8リーマ` | JIS drill / reamer | through-drill 6.6 ×2; reamed 8 ×3 | keep |
| `▽▽▽`, `Ra 3.2` | ISO 1302 | ❌ **cut** — zero surface-finish symbols on geometry (§9.0.3 R7) | do not build |
| GD&T frames | ISO 1101 | ❌ **cut** — zero frames in 151 drawings | do not build |

A thread is a cylindrical hole at **tap-drill diameter** plus annotation. Not a helix.

ISO 2768 is invented **here**, not in Stage 6. Stage 6 copies a band only when OCR already stated one.

The flowchart ST7 box still names GD&T / surface finish. **§11.4 R7 overrides the flowchart.**

### Sheet metal (§11.3 / build-order 13)

```
BA   = (π/180) · A · (R + K·T)
OSSB = (R + T) · tan(A/2)
BD   = 2·OSSB − BA
flat = Σ flange lengths + Σ BA     (equivalently Σ outside dims − Σ BD)
```

`K` comes from a **material × R/T table** (data, versioned, source cited) — not constants buried in a function. Mild steel SPCC/SPHC ≈ 0.41 at R≈T, trending to ≈0.45 as R/T grows.

This also un-breaks the formed-vs-flat STL scoring confusion: the pipeline produces **both** a formed solid and a flat blank, each scored against the right truth. Scoring itself is Stage 8 / eval, not this stage.

Bend evidence already lives on the IR (`曲げ`, bend lines, flange dims). This stage turns it into geometry with a K-factor.

### Feature tree (§11.2 / build-order 18)

Ordered ops, `add` / `cut`. CadQuery **and** build123d, both always, same OCCT kernel. Disagreement is an **IR signal**, not a library bug.

Neither library is in `drawing_pipeline` extras today. Missing import → `emitters: ()`, `solids: ()`. The solve / standards / sheetmetal numbers still exist. That is fail-soft, not a skip-score.

Unknown `feature_type` is not a realiser. It stays on the IR (Test 6). `REALIZED_FEATURE_TYPES` is a lookup.

N parts is a **nest**, not an assembly. No inter-part constraints are invented (§4.4a).

---

## Callable

```python
from drawing_pipeline.cad import call

cad = call("cad.build", ir, package=package)
```

`cad.build` is: index driving constraints → standards lookup → sheetmetal arithmetic → GCS from ink guess → feature-tree emitters (empty if the library is absent). A typo in the name is `KeyError`. `standards` on the CAD record is `{resolved: [...]}`; `cad.standards()` itself still returns the tuple of rows.

`pipeline.build`:

```python
def build(job):
    from drawing_pipeline.cad import call as cad_call
    return {
        **job,
        "cad": cad_call("cad.build", job.get("ir") or {}, package=job.get("package") or {}),
    }
```

Lazy import. Keep `pipeline.py` under 200 lines, no `crop`, no `If`/`IfExp`. `drawing_pipeline/__init__.py` stays free of the CAD table (0c). `ir/parts.py` stays Stage 4.

---

## Tests this stage owns

| # | Input | Must produce |
|---|---|---|
| **15** (solver half) | `(46)` beside driving `143` | the reference is **not** in the residual set. Mutant: treat it as driving → red |
| **5** | circles with no bound diameter | solve does **not** fabricate `diameter_mm`. Pixel geometry stays pixel geometry |
| **6** | `weld_stud_boss` | still on the IR; no realiser; not deleted to make the tree simpler |
| **12** (build-order) | `M8` · unstated band on 12 mm | pitch 1.25, tap drill 6.75; ISO 2768 中級 ±0.2. `φ12H7` table exists and is not the common path |
| **13** (build-order) | synthetic L and Z | unfold↔refold agrees within **0.1 mm**. A known `9t × 100 × 446` blank note reproduces as arithmetic |
| **17** (build-order) | symmetric hole row + symmetry constraints | solves to symmetric; `dof_remaining` **drops** as constraints are added; `max_point_move_mm` reported |
| **18** (build-order) | both emitters available **or** both absent | both build, or both `()` ; disagreement recorded. One library missing is not a stage skip |

Tests 1, 8–11 stay Stage 4. Tests 2, 4 stay Stage 5. Tests 3, 12–13 (page), 16 stay READ/MEASURE. Tests 14's driving mark is Stage 6; this stage only **honours** it. Tests 17–18 real PDFs stay a corpus gate. **Test 19 is 10d** and must not grow a STEP writer to pass.

Each of 15 / 5 / 17 ships with a proven mutant: put `(46)` in the residual set; invent a diameter; drop `dof_remaining` → red.

---

## Named functions

```
cad.build          ← ir + package → job["cad"]
cad.solve          ← driving constraints + ink points → solve record
cad.standards      ← dimensions / callouts → resolved bands, tap drills
cad.sheetmetal     ← bends + T + material → BA / BD / flat_length_mm
cad.features       ← ir + solved points → tree ops + emitter results (empty if no OCCT)
cad.dof            ← constraint set → dof_remaining
pipeline.build     ← the funnel slot; calls cad.build
```

`cad.cam` / `cad.validate` / `cad.dfm` / `cad.deliver` are on the same `FUNCTIONS` table (10d / Stage 8 / Stage 9). They are not this stage's work. `cad.crop` is still `KeyError`.

---

## What Stage 7 does not do

| Later / elsewhere | Why it is not this stage |
|---|---|
| Stage 6 `ir.constraints` / Test 14–15 mark | already done; repeating the mark here invents driving |
| 10d `cad/cam.py` / Test 19 | **short path**; needs 1–6 only. Spec ships it *before* §11.1–11.4. Not this document |
| Stage 8 `cad/validate.py` · BRepCheck · STEP round-trip · re-dimension | proves the solid; consumes `job["cad"]` |
| Stage 8 `cad/dfm.py` | named violations; quoting |
| Stage 9 `cad/deliver.py` · `cam_records.json` · STEP/DXF/BOM files | always emit; readiness derived |
| `geometry/views.py` (build-order 16) | MEASURE leftover; depth transfer is not a solver |
| Dual 69 / goldens / sidecar `FACTORY_PIPELINE_MODE` | measurement / deploy |
| Downloading SAM / M-LSD / ESRGAN | Stage 3 decode stays `()` |
| Killing `:8009` | not required |
| Vendoring `kernel/factory_kernel/*` | not in this checkout |
| FreeCAD / SolveSpace | legal / GPL. Named and deferred / excluded |
| ISO 1101 / ISO 1302 | §9.0.3 R7 cut |
| Inventing assembly constraints | a nest, not an assembly |
| Cropping a part | a part is still ids |

---

## Wiring already in place

| Piece | State |
|---|---|
| `pipeline.STAGES` includes `"build"` | ✅ runs every job |
| `pipeline.build` | ✅ `cad.build` → `job["cad"]` with solve / standards / sheetmetal / tree / solids |
| Stage 6 `ir.constraints` + `ir.driving` | ✅ `(46)` / struck never driving; solver honours that set |
| Stage 6 coords from evidence ids | ✅ Test 5 / 7 |
| `scipy` in drawing_pipeline extras | ✅ GCS runs without OCCT |
| CadQuery / build123d / OCCT in this package | ❌ not installed; emitters `()` , solids `()` — fail-soft, suite green |
| `cad/` package | ✅ `call` · `standards` · `sheetmetal` · `solve` · `features` · `build`. `cad.crop` is `KeyError`. `cad.cam` / `cad.validate` / `cad.dfm` / `cad.deliver` live on the same table (10d / 8 / 9) |
| `kernel/factory_kernel/constraint_graph.py` · `resolve.py` | ❌ not in this checkout; not vendored |
| 10d `cad/cam.py` | ✅ built 2026-09-18 — Test 19; not this document's gate |
| Stage 8–9 | ✅ built 2026-09-18 — see Stage 8 / Stage 9 working docs |

---

## Gates (when build starts)

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_cad_*.py tests/test_pipeline.py tests/test_ir_*.py tests/test_unknown_literal_does_not_null_ir.py -q
uv run pytest tests/ -q
```

Must stay green: Stage 6 Tests 5, 6, 7, 14, 15; `(46)` still not a driving constraint; `pipeline.crop` still `KeyError`; `pipeline.py` still <200 lines and branch-lint clean; 0c still free of `openai_compat` imports; unknown status does not null the IR; missing OCCT does not fail the suite.

Current gates (2026-09-18, polish): full suite **510 passed**, 1 skipped. In-stage polish: `3-8リーマ` stamps Ø8 on the linked hole; `谷曲げ` harvested when stated; `solve.py` has no `IfExp`; `job["cad"]["standards"]` is `{resolved: [...]}`. Dual 69 / goldens / OCCT install are not this stage.

---

## Build order (this stage only)

Follow spec §10 rows **12 → 13 → 17 → 18**. Each is independently measurable on synthetic geometry. No OCR, no model plane, no corpus.

1. Named `cad.FUNCTIONS` + `call`. `cad.crop` is `KeyError`. Stub `cad.build` as `{solve: {}, standards: (), sheetmetal: {}, tree: {}, solids: ()}`.
2. `cad.standards`: ISO 2768 中級 ±0.2; ISO 261/965 `M8` → pitch 1.25, tap drill 6.75; ISO 286 table present and unused on a bare `φ12`. No GD&T / surface-finish modules.
3. `cad.sheetmetal`: K-factor table as data. L and Z unfold↔refold within 0.1 mm. `9t × 100 × 446` reproduces. No OCCT.
4. `cad.solve`: `least_squares` from ink guess. Symmetric hole row. `dof_remaining` drops. Test 15 residual set. Test 5 no fabricated diameter.
5. `cad.features`: CadQuery + build123d always *attempted*. Missing import → `()`. Disagreement recorded when both exist. Unknown types not realised.
6. Wire `pipeline.build` to `cad.build`. Keep pipeline <200 lines.

A Qwen look is still not a coordinate. Dual 69 stays stopped. Do not kill `:8009`.
