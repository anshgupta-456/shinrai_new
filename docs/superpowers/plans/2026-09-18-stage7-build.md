# Stage 7 BUILD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Stage 6 IR becomes a constrained sketch, resolved standards, a K-factor flat blank, and (when OCCT is present) a feature tree. `pipeline.build` writes `job["cad"]`. `(46)` never enters the residual set.

**Architecture:** Named `cad.FUNCTIONS` + dict dispatch. `cad.build` runs standards → sheetmetal → solve → features. Missing CadQuery/build123d is an empty contribution. Ink positions are the GCS initial guess. `pipeline.build` lazy-imports that call. No parallel kernel fork.

**Tech Stack:** Stage 6 `ir` (`constraints`, `driving`, evidence coords) · `scipy.optimize.least_squares` (already an extra) · versioned ISO/JIS / K-factor tables as data · CadQuery + build123d fail-soft · pytest.

## Global Constraints

- Spec of record: `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md` §4.7 · §11.1–11.4 · §10 rows 12, 13, 17, 18 · Tests 5, 6, 15.
- Working doc: `docs/factory/DRAWING-PIPELINE-STAGE7-DOCUMENT-2026-09-18.md`.
- Named functions + dict dispatch. Typo is `KeyError`. Absence is an empty collection.
- No `if` / `elif` policy ladders. Never `{True: x[0], False: y}` with both values evaluated.
- Coordinates on the IR stay evidence. The solver reports a delta; it does not invent millimetres.
- `(46)` / struck are not driving. Stage 6 already marked them; this stage honours that set.
- Unknown `feature_type` survives as data. `REALIZED_FEATURE_TYPES` is a lookup, not a filter.
- `pipeline.py` stays under 200 lines, no `crop`, no `If`/`IfExp`.
- `drawing_pipeline/__init__.py` and `ocr/` must not import `semantic/openai_compat.py`.
- Do not vendor-fork `kernel/factory_kernel/*` (not in this checkout).
- Do not start 10d `cad/cam.py`, Stage 8 validate/DFM, or Stage 9 deliver.
- Do not build ISO 1101 / ISO 1302 (§9.0.3 R7 cut).
- FreeCAD deferred (legal). SolveSpace GPLv3 excluded.
- CadQuery / build123d missing → `()`. The suite stays green without OCCT.
- Do not commit unless asked. Do not rebuild td-api. Do not kill `:8009`. Dual 69 stays stopped. Do not download SAM/M-LSD/ESRGAN.
- TDD. Windows pytest needs permissions `all`. Skip per-task git commits.

---

## File map

| Path | Responsibility |
|---|---|
| `drawing_pipeline/cad/__init__.py` | `FUNCTIONS` / `call` |
| `drawing_pipeline/cad/standards.py` | ISO 2768 / JIS B 0405 · ISO 261/965 · ISO 286 table |
| `drawing_pipeline/cad/sheetmetal.py` | K-factor table + BA / BD / unfold |
| `drawing_pipeline/cad/solve.py` | 2D GCS on `least_squares` |
| `drawing_pipeline/cad/features.py` | CadQuery + build123d emitters, fail-soft |
| `drawing_pipeline/cad/build.py` | join the four collections |
| `drawing_pipeline/pipeline.py` | `build` calls `cad.build` |
| `tests/test_cad_functions_are_named.py` · `tests/test_cad_standards.py` · `tests/test_cad_sheetmetal.py` · `tests/test_cad_solve.py` · `tests/test_cad_features.py` · `tests/test_pipeline.py` | gates |

---

## Task 1: Named table

**Files:**
- Create: `drawing_pipeline/cad/__init__.py`
- Test: `tests/test_cad_functions_are_named.py`

**Interfaces:**
- Produces: `FUNCTIONS` keys `cad.build`, `cad.solve`, `cad.standards`, `cad.sheetmetal`, `cad.features`, `cad.dof`. `call("cad.crop")` → `KeyError`. `call("cad.cam")` → `KeyError`.

- [x] **Step 1: Write the failing tests** for `tuple(FUNCTIONS)` and `call("cad.crop")` → `KeyError`.
- [x] **Step 2: Run** `uv run pytest tests/test_cad_functions_are_named.py -q` — expected fail (missing package).
- [x] **Step 3: Minimal `FUNCTIONS` + `call`. Stub solve/standards/sheetmetal/features/build as empty dicts / `()` until later tasks.**
- [x] **Step 4: Re-run — pass.** Do not commit unless asked.

## Task 2: Standards tables (build-order 12)

**Files:**
- Create: `drawing_pipeline/cad/standards.py`
- Test: `tests/test_cad_standards.py`

**Interfaces:**
- Consumes: Stage 6 dimensions / callout strings.
- Produces: `cad.standards(dimensions)` → resolved rows. `M8` → pitch 1.25, tap drill 6.75. Bare 12 mm with no band → ISO 2768 中級 ±0.2. `φ12H7` table can resolve and is not required on a bare `φ12`. No `gd_t` / `surface_finish` modules exist.

- [x] **Step 1: Failing tests** for M8, 中級 ±0.2, ISO 286 present, no GD&T module.
- [x] **Step 2: Red.**
- [x] **Step 3: Named tables as data. Lookup, not a policy ladder.**
- [x] **Step 4: Green.**

## Task 3: Sheet metal arithmetic (build-order 13)

**Files:**
- Create: `drawing_pipeline/cad/sheetmetal.py` + a versioned K-factor table file
- Test: `tests/test_cad_sheetmetal.py`

**Interfaces:**
- Consumes: thickness T, bend angle A, inside R, material.
- Produces: BA, OSSB, BD, `flat_length_mm`, `k_factor`. Synthetic L and Z unfold↔refold within 0.1 mm. `9t × 100 × 446` reproduces. No OCCT.

- [x] **Step 1: Failing tests** for the formulae and the blank note.
- [x] **Step 2: Red.**
- [x] **Step 3: K is table data with a cited source. Formulae only.**
- [x] **Step 4: Green.** Mutant: hard-code K inside the function → red.

## Task 4: 2D GCS (build-order 17)

**Files:**
- Create: `drawing_pipeline/cad/solve.py`
- Test: `tests/test_cad_solve.py`

**Interfaces:**
- Consumes: Stage 6 `constraints` (driving only) + ink points from evidence centres.
- Produces: solved points, `dof_remaining`, `solve_residual_mm`, `max_point_move_mm`. Symmetric hole row becomes symmetric. Adding constraints drops `dof_remaining`. `(46)` / struck absent from residuals. Unbound hole: no fabricated `diameter_mm`.

- [x] **Step 1: Failing tests** matching build-order 17 + Test 15 solver half + Test 5.
- [x] **Step 2: Red.**
- [x] **Step 3: `scipy.optimize.least_squares`. Closed residual table. Unknown constraint types contribute nothing. Ink = initial guess.**
- [x] **Step 4: Green.** Mutants: `(46)` in residuals; `dof_remaining` omitted; diameter invented from pixels.

## Task 5: Feature-tree emitters, fail-soft (build-order 18)

**Files:**
- Create: `drawing_pipeline/cad/features.py`
- Test: `tests/test_cad_features.py`

**Interfaces:**
- Consumes: IR + solved points.
- Produces: ordered `ops` (`add`/`cut`). CadQuery and build123d both attempted. Missing import → `()`. Unknown `feature_type` not realised. Disagreement recorded when both exist.

- [x] **Step 1: Failing test** — missing libraries still return `()`; unknown type not in `ops`.
- [x] **Step 2: Red.**
- [x] **Step 3: Named emitter table. ImportError is the empty contribution.**
- [x] **Step 4: Green.** Do not add CadQuery/build123d to extras in this task unless a founder asks.

## Task 6: `cad.build` + `pipeline.build`

**Files:**
- Create: `drawing_pipeline/cad/build.py`
- Modify: `drawing_pipeline/cad/__init__.py`, `drawing_pipeline/pipeline.py`
- Modify: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `job["ir"]`, `job["package"]`.
- Produces: `job["cad"]` with `solve` / `standards` / `sheetmetal` / `tree` / `solids`. `cam_records` stays `()` (Stage 9 / 10d). `verify_report` unchanged.

- [x] **Step 1: Extend the nine-stage pipeline test** — after represent, `cad` is a dict with those keys, not `()`. `(46)` still not driving. `pipeline.py` <200 lines, no crop, no If/IfExp.
- [x] **Step 2: Red** (`build` still `{cad: ()}`).
- [x] **Step 3: Lazy `cad.build`.**
- [x] **Step 4:** `uv run pytest tests/test_cad_*.py tests/test_pipeline.py tests/test_ir_*.py tests/test_unknown_literal_does_not_null_ir.py -q` then `uv run pytest tests/ -q`. Zero failures. Stage 6 tests stay green.

## Not this plan

10d `cad/cam.py` / Test 19 · Stage 8 `cad/validate.py` / `cad/dfm.py` · Stage 9 `cad/deliver.py` · `geometry/views.py` · Dual 69 · sidecar `FACTORY_PIPELINE_MODE` · downloading weights · vendoring `kernel/factory_kernel` · FreeCAD · SolveSpace · ISO 1101 / ISO 1302 · installing OCCT unless asked.
