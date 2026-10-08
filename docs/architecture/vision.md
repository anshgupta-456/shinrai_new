---
title: Vision Subsystem
tags:
  - factory
  - vision
  - sketchir
  - eud
---

# Vision Subsystem

The Factory **extraction** subsystem (`projects/shinrai/factory/vision/`): everything
between "pixels of a drawing" and "a strict, validated **SketchIR**". A deterministic
parser (Pipeline A) goes first and produces a candidate; **every drawing then reaches
Qwen3.5-9B**.

Live 18-step map: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md).
Trust: **OCR owns numbers, ink owns position, Qwen3.5-9B (`:8009`) proposes topology,
kernel decides.** Gemma 4 26B (`:8003`) is look-only QA.

> 🔴 **2026-10-03 — the QA step is currently NOT an independent model.** `:8003` (Gemma 4 26B)
> is not served anywhere right now (the model plane runs on `saveenas@192.168.30.206`, whose two
> GPUs — 8 GB + 12 GB — cannot hold a 26B model). Both the extraction call and the "QA" alias
> currently resolve to the **same** Qwen3.5-9B instance (tunnelled to local `:8910`). The
> two-model independence this trust model relies on — a different model re-checking the first
> one's read — does not hold until a 26B-class host is back in the serving plane. Verified live
> this session: Factory's "Run sample" pipeline still completes and produces a correct result,
> but the QA pass is not the independent check this page describes.

## Decision flow

```mermaid
graph TD
    IMG[page images + ocr_text] --> CAT[page catalog<br/>one part or many / lone-page split]
    CAT --> DIS[dispatch.py<br/>photo vs drawing]
    DIS --> PA[Pipeline A — deterministic, NO VLM<br/>pipeline_a.py]
    PA --> EP[engineering_parser + ink holes<br/>dims · lines · part family · drawn Ø]
    EP --> CG[constraint_graph → ir_from_constraints]
    CG --> MODE{FACTORY_EUD?}
    MODE -->|"=1"| EUDP[extract_sketch_ir_via_eud<br/>understand → EUD → SketchIR]
    MODE -->|default| OS[extract_sketch_qwen9b.py<br/>Qwen3.5-9B JSON-schema · every drawing]
    EUDP --> MERGE[merge_sketch_ir — OCR numbers win]
    OS --> MERGE
    MERGE --> VER[verify_sketch_ir — part-family gate]
    VER -->|ok| OUT[SketchIR]
    VER -->|fail| CLAR[needs_clarify]
```

## Pipeline A (deterministic first)

`vision/pipeline_a.py` — controlled by `FACTORY_PIPELINE_MODE` (default `pipeline_a`).

1. `engineering_parser/` parses the drawing **without any model**:
   `dimensions.py` (parse dims from OCR), `lines.py` (line/view-frame detection),
   `part_family.py` (`PartFamily` enum: `PLATE`, `DISK`, `SHAFT`, `SHEET_METAL_BEND`,
   `L_PROFILE`, …), `bends.py` (bend spec inference), `title_block.py`, `preprocess.py`.
   Output: `DrawingParseResult` — parsed dims/lines/family, **not** SketchIR itself.
2. `constraint_graph.py` → `ir_from_constraints.py` build a candidate SketchIR.
   Stage evidence scores stay on the engineering trace (graph coverage, workspace
   coverage, OCR-bound share). There is no skip-score and no job-level
   `pipeline_a_confidence`.
3. Every drawing then reaches Qwen3.5-9B (`extract_sketch_qwen9b.py`).
4. `cad_j_repair.py` can apply OCR-grounded repairs (perimeter holes before a hole-count
   row; bend→L is page-local so a join cannot collapse three parts into one L).

## The VLM paths

**One-shot** (`extract_sketch_qwen9b.py`, default worker): image → SketchIR JSON under a
JSON-schema grammar to Qwen3.5-9B on `:8009` / factory-vlm. `_normalize_vision_ir`
coerces the VLM's loose JSON into strict SketchIR. Bounded arrays stop a 152-hole list.

**Understand-first / EUD** (`FACTORY_EUD=1`): `extract_eud.py` asks the model to produce
an **EngineeringUnderstandingDocument** first, then `eud_to_sketchir.py` converts it to
strict SketchIR at a trust boundary. `extract_eud_multipass.py` adds a multi-pass variant.
EUD is **off by default**.

### Model policy

`vision/factory_model_policy.py` — the registry:

| Alias | Endpoint | Role |
|---|---|---|
| `qwen9b` | `FACTORY_QWEN9B_VL_URL` (`:8009`), model `qwen35-9b-vision` | **default extract worker** |
| `gemma26b` | `FACTORY_GENIUS_URL` (`:8003`), model `gemma-4-26b` | look-only QA + designer brief (must already be warm) |
| `gemma12b` | `:8005` | escape-hatch stand-in, not product extract |
| alternates | `extract_sketch_{ernie,genie}.py` | eval backends |

Prompt skills live in `vision/skills/*.md` (`engineering_understanding.md`,
`cad_extraction.md`, `cad_reverify.md`, `doc_genius_markdown.md`).

## SketchIR — the canonical IR

Defined in `kernel/factory_kernel/ir.py` (Pydantic v2); JSON Schema
`factory/docs/sketchir-v1.schema.json`. See
[ADR-0002](../adr/0002-sketchir-intermediate-representation.md).

| Field | Type | Notes |
|---|---|---|
| `units` | `mm` \| `in` | default `mm` |
| `view` | `front` \| `top` \| `side` \| `unknown` | default `front` |
| `entities` | `rect` · `circle` · `polygon` · `line` · `arc` | 2D primitives, discriminated union on `kind`; unique ids |
| `dimensions` | `linear` · `diameter` · `radius` | `value` + `target` (e.g. `"e1.w"`) |
| `features` | `hole` (center, diameter) · `rect_cutout` | diameter must be > 0 |
| `ops` | `extrude` · `revolve` · `sheet_bend` · `loft` · `sheet_tray` | the modeling operations; `profile` must reference an existing entity |
| `annotations` | note/correction/qty/material/finish | non-geometry text, optional bbox, can supersede a dim (red-pen) |
| `parts` + `selected_part_id` | `PartCandidate[]` | multi-part sheet catalog |
| `views` | `SourceView[]` | per-page/view provenance for cross-view fusion |
| `clarify` | `ClarifyItem[]` | `code`, `message_en`, `message_ja` |
| `metadata` | dict | `verify_report`, `ocr_text`, plan, `doc_markdown`, `cad_workspace`, … |

**Validation invariants** (`model_validator` + `parse_sketch_ir`, the fail-closed gate):
unique entity ids; every `op.profile` (and `loft.top_profile`) references an existing
entity; hole diameter > 0; `selected_part_id` exists; `view.entity_ids` exist.
Non-positive holes/cutouts/dims are scrubbed into clarify codes; `no_entities` /
`extrude_height` raise. Returns `ValidationResult(ok, ir, errors, clarify)`.

## EUD — the second, richer IR

`vision/eud.py::EngineeringUnderstandingDocument` is an **AI-stage-only** understanding
document — deliberately lenient (`parse_eud` never raises; degrades to low confidence):

- `document_type`, `part_family`, `material`, `title_block`, `revision_notes`
- `views[]`, geometry **topology proposals**
- `dimensions` tagged `source: printed | handwritten`
- `handwritten_notes` parsed to structured ops; `annotations`
- per-feature `feature_confidence[]`, `ambiguities[]`

The conversion to strict SketchIR (`eud_to_sketchir.py`) is the **trust boundary**: the
lenient AI representation must survive the deterministic validator before it can drive CAD.

## Merge & verify (the trust invariant, enforced)

- `kernel/merge.py::merge_sketch_ir(vision_data, ingest_payload)` — **OCR numbers
  overwrite vision numbers**; `harvest_sheet_thickness`, `sanitize_plate_extrude`
  (fixes "Height:340 → solid cube"), `parse_ocr_dimensions`, `best_sheet_thickness`.
- `kernel/verify.py::verify_sketch_ir(ir, ocr_text, vision_degraded, operator_confirmed)`
  → `VerifyReport(ok, part_family, issues, score)`. Part-family topology gate
  (`infer_part_family`); detects degraded flat plate/disk/shaft, feature-count underfit,
  bend geometry. `build_shaft_ir_from_ocr` can reconstruct a shaft revolve purely from OCR.
- `clarify_policy.py` maps issues to SOFT/HARD codes — see
  [Factory architecture](factory.md#the-clarify-policy-fail-closed-taxonomy).

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `fugu_legacy`/`vlm_first` disable Pipeline A |
| `FACTORY_EUD` | `0` | understand-first path |
| `FACTORY_VISION_BACKEND` / `FACTORY_WORKER_DEFAULT` | `qwen9b` (compose) / `gemma` (code default) | worker VLM |
| `FACTORY_VISION_THINKING` | `0` | disable model thinking (speed + llama.cpp stability) |
| `FACTORY_VISION_MAX_TOKENS` | `4096` | VLM output cap |
| `FACTORY_QA_REVERIFY` / `FACTORY_TASK_REVERIFY` | `1` | 26B reverify passes |
| `FACTORY_DIRECT_OCR_LANGUAGE` | `auto` | Two-engine OCR. The japan engine TRANSLITERATES Latin at high confidence, and a drawing is mostly digits/Ø/R/t — `auto` re-reads a non-Japanese page once with the en engine. `japan` pins the old behaviour |
| `FACTORY_LOCATE_UNDECLARED` | `1` | One small VLM question for features the answer referenced and never declared. Locates only; the first pass's Ø wins. `0` disables |
| `FACTORY_LOCATE_UNDECLARED_MAX` | `12` | Past this many dropped features it is a different reading, not a patch-up — nothing is asked |
| `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` | `0.2` | A doc-lane page that looped at t=0 is re-read ONCE off greedy. `0` restores discard-and-continue |
| `FACTORY_FAMILY_FROM_VISION` | **`off`** | `off` / `fill` / `on` — whether a look may supply or overrule the OCR-text shape family. Recorded either way in `source_pages.family_disagreement` |
| `FACTORY_PARTS_DRAWN_VETO` | **`0`** | Model's part count may withhold an ink split. Off until measured; downward-only (never invents a part); the disagreement is recorded regardless |
| `FACTORY_PAGE_TRIAGE` | `1` | one look per page — Qwen answers `{kind, parts_drawn, has_dimensions}` so a page whose OCR text cannot classify it is still classified. **Upgrade-only** (can promote a page to `drawing`, never demote one); fail-soft to `None`. `0` disables |

**Removed 2026-09-14:** `FACTORY_PIPELINE_A_MIN_CONF`. Qwen always looks. Stage evidence scores on the engineering trace are not a skip-score.

## Known gaps

- EUD facet accuracy measured **65.8 %** image-only on the 14-drawing corpus with the
  gemma3:12b stand-in (`eval/eud_accuracy.py`) — hole_count and primary_op are the weak
  facets without OCR.
- Real-crop rotated OCR (TrOCR set) ~14 % recall — tracked gap, gate
  `FACTORY_TROCR_MIN_PASS`.

!!! warning "TODO – requires architectural clarification"
    `sources_used.backend` mislabels gemma3:12b runs as `gemma26b` in some eval outputs
    (noted in `docs/EUD-PIPELINE.md`) — verify backend attribution before comparing
    model results.

## Related

- [Vision pipeline data flow](../pipelines/vision.md) · [Factory pipeline](../pipelines/factory.md)
- [CAD subsystem](cad.md) — what consumes the SketchIR
- [Evaluation metrics](../evaluation/metrics.md) · [ADR-0002](../adr/0002-sketchir-intermediate-representation.md)
