# Restore SKU Vision Interpretation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore the old Factory SKU's ability to understand easy drawings while preserving drawing_pipeline's deterministic evidence, IR, CAD, verification, and delivery stages.

**Architecture:** Add a compatibility interpretation skill distilled from the historical `vision/skills/cad_extraction.md`, but make it answer only in current Stage 4 evidence and OCR ids. Add a whole-page OCR intake that seeds the complete 24-treatment ladder; it does not bypass any stage or page. The current Stage 6–9 pipeline remains authoritative; model output cannot write coordinates or bypass verification.

**Tech Stack:** Python 3.12 · PaddleOCR · Unlimited-OCR · OpenAI-compatible Qwen3.5-9B vision · current drawing_pipeline evidence/IR/CAD tables · pytest.

## Global Constraints

- Preserve `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md` TRUST law: model output cannot own manufacturing coordinates.
- Reuse the old SKU skill's engineering vocabulary and reading checklist, not its direct model-to-CAD authority.
- `パターン作図` / CAM-dialog pages remain non-part pages and contribute no geometry.
- Existing reference-only Stage 5 remains the fallback when the SKU compatibility look is unavailable or invalid.
- A model answer survives only through resolvable Stage 4 ids and the current Stage 8 verifier.
- Every page completes READ, MEASURE and INTERPRET. Page role affects part assignment and CAD aggregation only; it never skips a stage.
- TDD: every production behavior begins with a failing regression.
- Update the Stage 5 working document and combined pipeline report with the compatibility contract and measured NAM result.

---

### Task 1: Whole-page read that seeds the complete ladder

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ocr/live.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/pipeline.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_ocr_live_engines.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_pipeline.py`

**Interfaces:**
- Consumes: page pixels plus configured Paddle and Unlimited-OCR URLs.
- Produces: whole-page OCR candidates with source labels and bboxes before region refinement.

- [ ] Write a failing test proving the first read posts one original page to each configured engine.
- [ ] Write a failing test proving clean whole-page reads seed OCR regions before the treatment ladder.
- [ ] Implement the minimum intake without changing the fallback ladder.
- [ ] Run focused OCR and pipeline tests.

### Task 2: Current-pipeline SKU vision skill

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/skills/sku_cad_extraction.md`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/skills/__init__.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/semantic/schema.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_skills.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_semantic_schema.py`

**Interfaces:**
- Consumes: image, OCR ids/text, outline/hole/slot ids, scale, links, spatial evidence.
- Produces: reference-only semantic features, including dimension roles (`width`, `height`, `thickness`) attached to OCR and geometry ids.

- [ ] Write failing tests for the SKU skill vocabulary and coordinate-free role schema.
- [ ] Distill the historical extraction checklist into the current reference-only contract.
- [ ] Extend the schema only with semantic role fields; keep every coordinate-shaped field forbidden.
- [ ] Run semantic tests and coordinate-field mutants.

### Task 3: Dimension-role reconciliation

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ir/dimensions.py`
- Modify: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/ir/represent.py`
- Test: `projects/shinrai/factory/drawing_pipeline/tests/test_ir_represent.py`

**Interfaces:**
- Consumes: Qwen-selected OCR ids and measured outline ids.
- Produces: outline `width_mm`, `height_mm`, and `thickness_mm` parameters derived from the cited OCR rows.

- [ ] Write a failing test where `306`, `50`, and `SS16t` are selected from noisy page OCR.
- [ ] Parse only the selected OCR rows; do not select values by largest-number heuristics.
- [ ] Stamp resolved dimensions onto the measured outline feature.
- [ ] Run IR and CAD build tests.

### Task 4: NAM regression and live service wiring

**Files:**
- Modify: `projects/shinrai/factory/drawing_pipeline/tests/test_pipeline.py`
- Modify: `deploy/product/docker-compose.yml`
- Modify: `deploy/product/docker-compose.factory-cad.yml`
- Modify: `ops/phase0-box/factory.env`

**Interfaces:**
- Consumes: NAM page 1 plus dialog-page fixtures.
- Produces: one plate part, no dialog geometry, non-empty dimensions, and a constructed solid or an explicit verifier issue.

- [ ] Add a fixture-level regression for the easy NAM drawing shape.
- [ ] Point local verification at the live Qwen endpoint without hard-coding it into product code.
- [ ] Run focused tests, then the full drawing_pipeline suite.
- [ ] Re-run NAM and inspect OCR yield, page roles, feature counts, dimensions, solid, and verify report.

### Task 5: Documentation and handoff

**Files:**
- Modify: `docs/factory/DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`
- Modify: `docs/factory/DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`
- Modify: `docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md`

- [ ] Record the compatibility lane as a bounded current-pipeline input, not restoration of the old pipeline.
- [ ] Record fallback behavior and the no-coordinate enforcement.
- [ ] Record measured NAM evidence and remaining limitations.
