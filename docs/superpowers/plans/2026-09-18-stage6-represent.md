# Stage 6 REPRESENT Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stage 5 id-references become an open Engineering IR: `SemanticFeature[]` + `SemanticDimension[]` + `Relationship[]`. Coordinates come from the Stage 4 package. Unknown `feature_type` survives. `(46)` and struck text are not driving.

**Architecture:** Named `ir.FUNCTIONS` + dict dispatch. `ir.represent` indexes the package, splits Stage 5 rows, resolves ids, copies evidence coordinates, merges spatial relationships. `pipeline.represent` lazy-imports that call. `parse_document` / `parse_feature` stay as the 0c status map. No parallel closed schema. `kernel/factory_kernel/ir.py` is not in this checkout — use the surveyed field names as dicts.

**Tech Stack:** existing Stage 4 package · Stage 5 `features[]` · `provenance.resolve` · pytest.

## Global Constraints

- Spec of record: `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md` §1.2 · §4.6 · §17 · §18 · §20 · §9.1 Tests 5, 6, 7, 14, 15.
- Working doc: `docs/factory/DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md`.
- Named functions + dict dispatch. Typo is `KeyError`. Absence is an empty collection.
- No `if` / `elif` policy ladders.
- Do not recreate a closed `feature_type` union. Unknown types are data.
- Coordinates on the IR come from evidence ids, never from a Stage 5 look.
- `ir/parts.py` is Stage 4. Do not move it. Do not re-extract on represent.
- `pipeline.py` stays under 200 lines, no `crop`, no `If`/`IfExp`.
- `drawing_pipeline/__init__.py` and `ocr/` must not import `semantic/openai_compat.py`.
- Do not commit unless asked. Do not rebuild td-api. Do not kill `:8009`. Dual 69 stays stopped. Do not download SAM/M-LSD/ESRGAN. Do not start Stage 7 GCS or `cad/cam.py`.
- TDD. Windows pytest needs permissions `all`. Skip per-task git commits.

---

## File map

| Path | Responsibility |
|---|---|
| `drawing_pipeline/ir/__init__.py` | `FUNCTIONS` / `call`; keep parse re-exports |
| `drawing_pipeline/ir/engineering_ir.py` | `parse_feature` / `parse_document` (0c) + `ir.features` |
| `drawing_pipeline/ir/dimensions.py` | Stage 5 dimension rows → `SemanticDimension[]` |
| `drawing_pipeline/ir/relationships.py` | spatial + proposals → `Relationship[]` |
| `drawing_pipeline/ir/represent.py` | join the three collections |
| `drawing_pipeline/pipeline.py` | `represent` calls `ir.represent` |
| `tests/test_ir_functions_are_named.py` · `tests/test_ir_represent.py` · `tests/test_ir_dimensions.py` · `tests/test_ir_relationships.py` · `tests/test_pipeline.py` | gates |
| `tests/test_unknown_literal_does_not_null_ir.py` · `tests/test_ir_parts.py` | must stay green, untouched unless a name clash |

## Task 1: Named table

**Files:**
- Modify: `drawing_pipeline/ir/__init__.py`
- Test: `tests/test_ir_functions_are_named.py`

**Interfaces:**
- Consumes: existing `parse_document` / `parse_feature`.
- Produces: `FUNCTIONS` keys `ir.represent`, `ir.features`, `ir.dimensions`, `ir.relationships`, `ir.parse_document`, `ir.parse_feature`. `call("ir.crop")` → `KeyError`.

- [ ] **Step 1: Write the failing tests** for `tuple(FUNCTIONS)` and `call("ir.crop")` → `KeyError`.
- [ ] **Step 2: Run** `uv run pytest tests/test_ir_functions_are_named.py -q` — expected fail (missing keys).
- [ ] **Step 3: Minimal `FUNCTIONS` + `call`. Stub represent/features/dimensions/relationships as `lambda *a, **k: ()` or empty dict until later tasks.**
- [ ] **Step 4: Re-run — pass.** Do not commit unless asked.

## Task 2: SemanticFeature from evidence ids (Tests 6, 7, 5)

**Files:**
- Modify: `drawing_pipeline/ir/engineering_ir.py` or create `drawing_pipeline/ir/features.py`
- Test: `tests/test_ir_represent.py`

**Interfaces:**
- Consumes: Stage 5 feature dicts + Stage 4 page holes/ocr with ids.
- Produces: `ir.features(package, features)` → tuple of dicts. Unknown `feature_type` kept, `status: "proposed"`. `center` from `holes[].center_px` of resolved ids. No `diameter_mm` unless Stage 4 already bound it.

- [ ] **Step 1: Failing tests** — (6) `weld_stud_boss` citing `h1` survives; (7) injected Stage 5 `bbox` does not appear, centre equals the package hole; (5) hole without `diameter_mm` stays without one, `status=="proposed"`. Mutant notes: dropping unknown types; copying a look bbox.
- [ ] **Step 2: Run — red.**
- [ ] **Step 3: Resolve refs via `provenance`. Copy coords from the indexed package. `REALIZED_FEATURE_TYPES` is a lookup, never a filter.**
- [ ] **Step 4: Green.** Mutants red.

## Task 3: SemanticDimension split (Tests 14, 15)

**Files:**
- Create: `drawing_pipeline/ir/dimensions.py`
- Test: `tests/test_ir_dimensions.py`

**Interfaces:**
- Consumes: Stage 5 rows with `feature_type` in `{dimension, correction}` plus `role` / `driving`.
- Produces: those rows **leave** `ir.features` and appear in `ir.dimensions`. `(46)` → `driving=False`. Struck → `driving=False`. Handwritten correction is a separate dimension row. OCR `bbox` from the package.

- [ ] **Step 1: Failing tests** matching Tests 14 and 15. Driving set used by a tiny helper `ir.driving(ir)` excludes reference/struck.
- [ ] **Step 2: Red.**
- [ ] **Step 3: Named split table. Do not invent ISO 2768.**
- [ ] **Step 4: Green.**

## Task 4: Relationship[] from spatial + proposals

**Files:**
- Create: `drawing_pipeline/ir/relationships.py`
- Test: `tests/test_ir_relationships.py`

**Interfaces:**
- Consumes: `package.pages[].spatial` and Stage 5 rows whose `feature_type` is a relationship name (`concentric`, `same_radius`, `rectangular_arrangement`, …).
- Produces: `Relationship` dicts. `members` are **ids** (unwrap `{id, angle_deg}`). Unknown `type` kept. A `hole_pattern` feature is **not** rewritten into a relationship.

- [ ] **Step 1: Failing test** — four-member `rectangular_arrangement` becomes one relationship with those ids; concentric dict members unwrap; unknown type `foo_relation` survives.
- [ ] **Step 2: Red.**
- [ ] **Step 3: Named merge. Spatial always contributes; proposals add, they do not delete spatial.**
- [ ] **Step 4: Green.**

## Task 5: `ir.represent` + `pipeline.represent`

**Files:**
- Create: `drawing_pipeline/ir/represent.py`
- Modify: `drawing_pipeline/pipeline.py` (`represent`)
- Modify: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `job["package"]`, `job["features"]`.
- Produces: `job["ir"] == {features, dimensions, relationships}`. Later stages still empty (`cad=()`, `cam_records=()`). Edited `features` rebuild IR with no interpret call.

- [ ] **Step 1: Extend the nine-stage pipeline test** — after interpret, `ir["features"]` is SemanticFeature-shaped (has `kind` / resolved coords), `ir["dimensions"]` and `ir["relationships"]` exist as collections. A hole_pattern from cpu interpret still has no bbox copied from a look.
- [ ] **Step 2: Red** (represent still `{features: parse_document}`).
- [ ] **Step 3: Lazy `ir.represent`. Keep pipeline <200 lines, no crop, no If/IfExp.**
- [ ] **Step 4:** `uv run pytest tests/test_ir_*.py tests/test_unknown_literal_does_not_null_ir.py tests/test_pipeline.py tests/test_ir_parts.py -q` then `uv run pytest tests/ -q`. Zero failures. Prior Stage 5 tests stay green.

## Not this plan

Stage 7 `cad/solve.py` · Stage 8 verify · 10d `cad/cam.py` · Dual 69 · sidecar `FACTORY_PIPELINE_MODE` · downloading weights · relocating `ir/parts.py` · vendoring `kernel/factory_kernel/ir.py`.
