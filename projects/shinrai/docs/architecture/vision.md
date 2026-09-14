---
title: Vision — Extraction Subsystem
tags:
  - factory
  - vision
  - vlm
  - architecture
---

# Vision — Extraction Subsystem

`factory/vision/` is the AI stage that turns drawing pixels into a topology proposal. It never owns the authoritative numbers and it never crosses the trust boundary — it hands a **strict `SketchIR`** to the deterministic kernel and stops. Vision offers two front-ends: a **deterministic Pipeline A** that can skip the VLM entirely, and a VLM path with two variants (Qwen3.5-9B one-shot extraction, or understand-first via the EUD — off by default).

Entry point: `run_factory_fugu_pipeline(...)` in `factory/vision/factory_pipeline.py`.
Live 18-step map: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md).

## Purpose & responsibilities

- Detect part topology (shapes and their relationships) — **not** the final numbers.
- Prefer the cheapest confident path: deterministic parse → VLM only if needed.
- Emit a lenient understanding (EUD) or a loose IR, then converge to a strict, schema-valid `SketchIR` at the trust boundary.
- Surface uncertainty as bilingual `clarify` items instead of guessing.

!!! info "Trust boundary"
    OCR owns numbers. Ink owns position. Qwen3.5-9B (`:8009`) proposes topology. The kernel owns coordinates and is the final authority. The EUD is AI-stage only and **never** reaches deterministic code — it is converted to `SketchIR` first.

## Architecture — the decision flow

```mermaid
graph TD
  IMG[Drawing image + OCR context] --> MODE{FACTORY_PIPELINE_MODE}
  MODE -->|pipeline_a default| PA["Pipeline A (deterministic)<br/>engineering_parser → constraint_graph → ir_from_constraints"]
  PA --> PACHK{verify.ok AND qa.ok<br/>AND conf ≥ 0.72?}
  PACHK -->|yes| SKIP["skipped_vlm = True<br/>VLM never called"]
  PACHK -->|no| EUDGATE
  MODE -->|fugu_legacy / vlm_first| EUDGATE
  EUDGATE{FACTORY_EUD = 1?}
  EUDGATE -->|yes| EUD["extract_sketch_ir_via_eud<br/>image → EUD → SketchIR"]
  EUDGATE -->|no| ONESHOT["extract_sketch_qwen9b<br/>Qwen3.5-9B JSON-schema"]
  SKIP --> MERGE
  EUD --> MERGE
  ONESHOT --> MERGE
  MERGE["merge.py — OCR numbers win"] --> VERIFY["verify.py — part-family gate"]
  VERIFY -->|ok| IR[strict SketchIR]
  VERIFY -->|fail-closed| CLR["clarify (SOFT/HARD)"]
```

## Internal flow

1. **Dispatch** (`dispatch.py`) — classify photo vs drawing.
2. **Pipeline A** (`pipeline_a.py`, deterministic, NO VLM) — `engineering_parser.parse_drawing_pages` → `constraint_graph` → `ir_from_constraints` → `verify` → `cad_j_repair`. If `verify.ok` **and** `qa.ok` **and** `confidence >= FACTORY_PIPELINE_A_MIN_CONF` (0.72), it sets `skipped_vlm=True` and the VLM is never called. Controlled by `FACTORY_PIPELINE_MODE` (default `pipeline_a`; `fugu_legacy`/`vlm_first` disable the skip).
3. **VLM path** (only if Pipeline A is not confident):
    - `FACTORY_EUD=1` → `extract_sketch_ir_via_eud`: understand → EUD → `SketchIR`.
    - else → `extract_sketch_qwen9b.py`: Qwen3.5-9B JSON-schema image → `SketchIR`.
4. **Merge** (`merge.py`) — OCR-detected numbers overwrite vision's readings.
5. **Verify** (`verify.py`) — part-family topology gate; fail-closed to `clarify`.
6. **QA re-verify** (`qa_review.py` / `task_reverify.py`) — 26B look-only task-plan re-check when `FACTORY_QA_REQUIRED=1`.

!!! note "engineering_parser is NOT the IR"
    `engineering_parser/` is the **front half** of Pipeline A only. It produces parsed dims/lines/`PartFamily` (`part_family.py` → `PLATE`, `DISK`, `SHAFT`, `SHEET_METAL_BEND`, `L_PROFILE`…) that feed `constraint_graph` → `ir_from_constraints`. The `SketchIR` is built downstream, not by the parser.

## The VLM path — two variants

| Variant | Trigger | Behaviour |
| --- | --- | --- |
| One-shot | `FACTORY_EUD=0` (default) | `extract_sketch_qwen9b.py` prompts Qwen3.5-9B (`:8009`) under a JSON-schema grammar; `_normalize_vision_ir` coerces loose JSON into `SketchIR`. |
| Understand-first | `FACTORY_EUD=1` | `extract_eud.py` produces a rich EUD; `eud_to_sketchir.py` converts it to strict `SketchIR` at the boundary. `extract_eud_multipass.py` handles multi-page. Off by default. |

!!! tip "llama.cpp workarounds"
    `extract_sketch.py` disables model "thinking" and disables the KV cache prompt to dodge a Gemma iSWA crash (`FACTORY_VISION_THINKING=0`, `FACTORY_VISION_CACHE_PROMPT=0`).

## Data structures — EUD vs SketchIR

The subsystem uses **two** IRs. The rich, lenient EUD lives only in the AI stage; the strict `SketchIR` is the canonical boundary artifact.

| | EUD (`vision/eud.py`) | SketchIR (`kernel/factory_kernel/ir.py`) |
| --- | --- | --- |
| Role | AI-stage understanding | Canonical, deterministic IR |
| Strictness | Lenient — `parse_eud` never raises | Strict — `parse_sketch_ir` fails closed |
| Numbers | Model's reading, tagged `printed`/`handwritten` | Authoritative after OCR merge |
| Crosses boundary? | **No** (converted first) | **Yes** |

`EngineeringUnderstandingDocument` captures `document_type`, `part_family`, `material`, `views[]`, a `geometry` topology proposal (`GeometryUnderstanding` with `EntityProposal[]`), `dimensions[]` (`DimensionReading`, `source: printed|handwritten|unknown`), `handwritten_notes[]` (`HandwrittenInstruction` parsed to a structured `operation`), `annotations[]`, `revision_notes[]`, `title_block`, per-feature `feature_confidence[]`, a global `confidence`, and `ambiguities[]` that become `clarify` items at the boundary. Its `model_validator(mode="before")` `_tolerate_nulls` drops explicit `null`s so one empty section never collapses a good understanding. Full field-by-field breakdown: [../pipelines/vision.md](../pipelines/vision.md).

## Merge & verify

- **`merge.py`** — `merge_sketch_ir(vision_data, ingest_payload)`: OCR numbers overwrite vision. Helpers `harvest_sheet_thickness`, `sanitize_plate_extrude`, `parse_ocr_dimensions`, `best_sheet_thickness`.
- **`verify.py`** — `verify_sketch_ir(ir, ocr_text, vision_degraded, operator_confirmed)` → `VerifyReport(ok, part_family, issues, score)`. Runs `infer_part_family`, detects degraded flat plate/disk/shaft, feature-count underfit, and bend geometry; `build_shaft_ir_from_ocr` reconstructs a shaft `revolve` from OCR.
- **`clarify_policy.py`** — classifies each code SOFT (advisory: `hole_position`, `tap`, `zaguri`/counterbore, `chamfer`, `fillet`, `material`, `thickness`, `tolerance`, `*_note`) vs HARD (blocking: `complex_drawing`, `multi_part_drawing`, `bend_geometry`, `topology_mismatch`, `degraded_*`, `vision_degraded`, `feature_count_underfit`, `ocr_underfit`, `holes_off_plate`, `no_entities`, `hole_pattern_*`, `source_pages_unread`). **Unknown codes default to HARD** (`is_hard`).

## Configuration

| Env var | Default | Role |
| --- | --- | --- |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | Selects deterministic-first vs VLM-first |
| `FACTORY_PIPELINE_A_MIN_CONF` | `0.72` | Confidence to skip the VLM |
| `FACTORY_EUD` | `0` | Understand-first EUD path |
| `FACTORY_QA_REQUIRED` | `1` | Require 26B QA re-verify |
| `FACTORY_CAD_J_REPAIR` | `1` | OCR-grounded IR repair |
| `FACTORY_VISION_THINKING` | `0` | Disable model thinking |
| `FACTORY_VISION_CACHE_PROMPT` | `0` | Disable KV cache prompt |

**Model policy** (`factory_model_policy.py`): `gemma26b` = production genius on :8003 (`FACTORY_GENIUS_URL`, default model `gemma-4-26b`); `gemma12b` = dev stand-in on :8005. Alt backends: `extract_sketch_ernie.py`, `extract_sketch_genie.py`, `extract_sketch_qwen9b.py`.

## Key files

| Path | Role |
| --- | --- |
| `vision/factory_pipeline.py` | `run_factory_fugu_pipeline` master orchestrator |
| `vision/pipeline_a.py` | Deterministic Pipeline A (VLM-skip) |
| `vision/engineering_parser/` | Deterministic drawing parser (front half of Pipeline A) |
| `vision/extract_sketch.py` | One-shot VLM image→SketchIR |
| `vision/eud.py` · `extract_eud.py` · `eud_to_sketchir.py` | Understand-first EUD path |
| `vision/factory_ocr.py` | OCR/ingest lane (PaddleOCR, hybrid doc-markdown) |
| `vision/factory_model_policy.py` | Model registry & backend resolution |
| `vision/skills/*.md` | Prompt skills (`engineering_understanding.md`, `cad_extraction.md`, `cad_reverify.md`) |

## Extension points

- Add a VLM backend: register in `factory_model_policy.py`, add `extract_sketch_<name>.py`, wire `resolve_vision_url`.
- Add a clarify code: extend `_SOFT_STEMS` or `_HARD_CODES` in `clarify_policy.py`.
- Add an EUD field: extend `eud.py` and its mapping in `eud_to_sketchir.py`.

## Failure modes & debugging

- **Degraded vision** → `vision_degraded` (HARD) → `needs_clarify`, never a wrong solid.
- **Malformed VLM JSON** → `_normalize_vision_ir` (one-shot) or `parse_eud` salvage (EUD) degrades to low-confidence rather than crashing.
- **OCR miss** → `feature_count_underfit`/`ocr_underfit` block quote-grade output.

## Future improvements / known gaps

- Image-only extraction is weak on holes (`hole_count` 0%, `primary_op` ~10%) — OCR is the number authority.
- EUD accuracy measured 65.8% overall on the 14-drawing corpus image-only (gemma3:12b stand-in); EUD tier eval **with OCR** not yet measured.
- `sources_used.backend` mislabels `gemma3:12b` as `gemma26b`.

## Related

- [factory.md](factory.md) — module overview
- [cad.md](cad.md) — the emit stage that consumes `SketchIR`
- [../pipelines/vision.md](../pipelines/vision.md) — extraction data flow + full schemas
- [../pipelines/factory.md](../pipelines/factory.md) · [../glossary.md](../glossary.md)
