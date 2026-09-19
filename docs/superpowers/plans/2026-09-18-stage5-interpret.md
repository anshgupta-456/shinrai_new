# Stage 5 INTERPRET Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qwen + skills interpret a Stage 4 evidence package as `features[]` of id references. The schema has no coordinate field. Unresolvable refs drop. Tests 2, 4, 6, 7 (and 14, 15) are unit-gated on injected looks. `:8009` is not required for green.

**Architecture:** Named `semantic.FUNCTIONS` + dict dispatch. `semantic.interpret` loads the skill bundle, asks once per page, drops unresolvable `geometry_refs` / `linked_ocr`, stamps `page_id`. `pipeline.interpret` lazy-imports that call. The vision look is a **plugin table** (`PLUGINS["qwen"]` default). Live HTTP is `openai_compat`; tests inject `ask`.

**Tech Stack:** existing Stage 4 package · `provenance.drop_unresolvable` · OpenAI-compatible vision POST (live only) · pytest.

## Global Constraints

- Spec of record: `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md` §4.5 · §6 · §7.3 · §9.1 Tests 2, 4, 6, 7, 14, 15.
- Working doc: `docs/factory/DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`.
- Named functions + dict dispatch. Typo is `KeyError`. Absence is an empty collection.
- No `if` / `elif` policy ladders.
- Schema has **no** coordinate-shaped names (`bbox`, `center`, `points`, `x`, `y`, `cx`, `cy`, `width_px`, `height_px`, `radius_px`). Qwen does not write `diameter_mm`.
- `drawing_pipeline/__init__.py` and `ocr/` must not import `semantic/openai_compat.py`.
- Do not commit unless asked. Do not rebuild td-api. Do not kill `:8009`. Dual 69 stays stopped. Do not download SAM/M-LSD/ESRGAN. Do not start Stage 6 relationships or `cad/cam.py`.
- TDD. Windows pytest needs permissions `all`. Skip per-task git commits.

---

## File map

| Path | Responsibility |
|---|---|
| `drawing_pipeline/semantic/__init__.py` | `FUNCTIONS` / `call` |
| `drawing_pipeline/semantic/schema.py` | response schema; Test 7 mutant |
| `drawing_pipeline/semantic/interpret.py` | package + ask → features[] |
| `drawing_pipeline/semantic/plugins.py` | named plugin table; `qwen` is the default row |
| `drawing_pipeline/semantic/openai_compat.py` | shared OpenAI-compatible POST; empty URL → `()` |
| `drawing_pipeline/semantic/skills/` | `load` / `bundle` named table + `*.md` |
| `drawing_pipeline/pipeline.py` | `interpret` calls `semantic.interpret` |
| `tests/test_semantic_*.py` · `tests/test_pipeline.py` | gates |

## Task 1: Named table + coordinate-free schema

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/__init__.py`
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/schema.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_functions_are_named.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_schema.py`

**Interfaces:**
- Consumes: nothing from Qwen.
- Produces: `FUNCTIONS` keys `semantic.interpret`, `semantic.ask`, `semantic.schema`, `skills.load`, `skills.bundle`. `schema()` returns a JSON schema whose properties contain none of the forbidden names.

- [x] **Step 1: Write the failing tests** for `tuple(FUNCTIONS)` and `call("semantic.crop")` → `KeyError`; schema keys ∩ `{bbox, center, points, x, y}` is empty; adding `bbox` to a mutant copy of the schema fails the same assertion.
- [x] **Step 2: Run** `uv run pytest tests/test_semantic_functions_are_named.py tests/test_semantic_schema.py -q` — expected collection/import fail or KeyError missing.
- [x] **Step 3: Minimal `FUNCTIONS` + `schema()`.**
- [x] **Step 4: Re-run — pass.** Do not commit unless asked.

## Task 2: interpret on an injected ask

**Files:**
- Create: `drawing_pipeline/semantic/interpret.py`
- Test: `tests/test_semantic_interpret.py`

**Interfaces:**
- Consumes: Stage 4 package shape (`pages[].ocr`, `pages[].holes`, ids).
- Produces: `semantic.interpret(package, images=(), ask=...)` → `tuple[dict]`. Each feature has `geometry_refs`, `linked_ocr`, `page_id`. Neither ref set empty → drop that feature.

- [x] **Step 1: Failing test** — injected ask returns one `hole_pattern` citing four hole ids + `ocr_001`; interpret keeps it; a feature citing `ghost_id` is dropped; a feature with no refs is dropped.
- [x] **Step 2: Run — red.**
- [x] **Step 3: `interpret` maps ask output through `provenance.drop_unresolvable`.** Undeployed/missing ask → `()`.
- [x] **Step 4: Green.**

## Task 3: Tests 2, 4, 6, 7, 14, 15 against injected answers

**Files:**
- Create: `drawing_pipeline/semantic/skills.py`
- Create: `drawing_pipeline/semantic/skills/*.md` (names in the working-doc table; `gd_t` / `surface_finish` must not exist)
- Test: `tests/test_semantic_skills.py`

**Interfaces:**
- Consumes: Task 2 interpret.
- Produces: `skills.bundle()` is the frozen tuple of skill names. `skills.load(name)` returns markdown text. Unknown name → `KeyError`.

- [x] **Step 1: Failing tests** matching the working-doc table (Test 2 one pattern / four refs; Test 4 `面取り` in `original_text`; Test 6 unknown `feature_type` kept; Test 7 interpret result has no coordinate keys even if the injected ask tried to send `bbox`; Test 14 struck not driving; Test 15 `(46)` reference).
- [x] **Step 2: Red.**
- [x] **Step 3: Skill files + bundle table. Interpret ignores coordinate keys on the raw ask (dict pop via a drop-map, not an if-ladder).**
- [x] **Step 4: Green.** Mutants: schema grows `bbox`; interpret keeps a ghost id — both red.

## Task 4: Wire `pipeline.interpret`

**Files:**
- Modify: `drawing_pipeline/pipeline.py` (`interpret` lambda)
- Modify: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `job["package"]`, `job.get("ask")`.
- Produces: `job["features"]` from `semantic.interpret`. Later stages still empty.

- [x] **Step 1: Extend `test_nine_stages_always_run_on_injected_ocr`** — without `ask`, `features` stays `()`. New test: same circle+φ12 page with injected ask citing the bound hole → `features` non-empty, still no `bbox`.
- [x] **Step 2: Red** (features still always `()`).
- [x] **Step 3: Lazy `semantic.interpret` inside `pipeline.interpret`. Keep <200 lines, no `crop`, no `If`/`IfExp`.**
- [x] **Step 4: `uv run pytest tests/test_pipeline.py tests/test_semantic_*.py -q` then `uv run pytest tests/ -q`. Expected: prior 251 plus the new tests, zero failures.**

## Task 5: Live ask (fail-soft, not a gate)

**Files:**
- Create: `drawing_pipeline/semantic/openai_compat.py` (shared transport; `qwen.py` is not the look)
- Create: `drawing_pipeline/semantic/plugins.py`

**Interfaces:**
- Consumes: page PNG + compact evidence (ids + text, no extra coordinates to fill).
- Produces: `semantic.ask(page, package_page, skills, url=...)`. Empty `url` → `()`. HTTP error → `()`, recorded. `temperature=0`, fixed seed, `semantic.schema` as `response_format`. Plugin row selects model; `plugins.register` swaps it.

- [x] Unit-test with a fake POST. Do **not** call live `:8009` in pytest. Do **not** take the model plane down.

## Not this plan

Stage 6 `ir/relationships.py` · Test 19 / `cad/cam.py` · Dual 69 · sidecar `FACTORY_PIPELINE_MODE` · downloading weights · loading `cad_extraction.md`.
