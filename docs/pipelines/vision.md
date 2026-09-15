---
title: Vision Pipeline (Data Flow)
tags:
  - factory
  - vision
  - pipeline
  - eud
---

# Vision Pipeline (Data Flow)

The extraction data flow inside a Factory job: **page images + OCR text → a strict,
validated SketchIR** (or a `needs_clarify` refusal). Architecture and schema detail live
in [Architecture → Vision](../architecture/vision.md). Live 18-step map:
[`FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md).

## Flow

```mermaid
graph LR
    A[page PNGs] --> B[ocr_text<br/>ingest :8209]
    A --> CAT[page catalog]
    B --> CAT
    CAT --> C[Pipeline A<br/>ink + constraints]
    C --> D[Qwen3.5-9B :8009<br/>JSON-schema · every drawing]
    D --> E[loose JSON → _normalize_vision_ir]
    E --> G[SketchIR candidate]
    G --> H[merge_sketch_ir<br/>OCR numbers win]
    H --> I[verify_sketch_ir + CAD-J]
    I -->|ok| J[(validated SketchIR)]
    I -->|issues| K[clarify_policy<br/>HARD → needs_clarify · SOFT → advisory]
```

## What each stage passes forward

| Stage | Input | Output |
|---|---|---|
| OCR | page images | `ocr_text` (+ hybrid doc markdown) |
| Pipeline A | images + `ocr_text` | `DrawingParseResult` → constraint graph → candidate SketchIR (trace evidence only; no skip-score) |
| One-shot VLM | image + system prompt (`extract_sketch.py::SYSTEM_PROMPT`) | loose JSON, coerced by `_normalize_vision_ir` |
| EUD path | image | `EngineeringUnderstandingDocument` (lenient) → strict SketchIR at the trust boundary |
| Merge | vision SketchIR + ingest payload | SketchIR with **OCR-trusted numbers** (φ hole injection when vision misses it) |
| Verify | merged IR + `ocr_text` | `VerifyReport(ok, part_family, issues, score)` |
| Clarify policy | issues | HARD → `needs_clarify` (job stops) · SOFT → advisory notes |

## The two IRs, side by side

| | **EUD** (AI stage) | **SketchIR** (canonical) |
|---|---|---|
| File | `vision/eud.py` | `kernel/factory_kernel/ir.py` |
| Nature | rich, lenient — `parse_eud` never raises | strict, deterministic — `parse_sketch_ir` fails closed |
| Content | document_type, part_family, material, views, topology proposals, dims tagged printed/handwritten, handwritten notes → ops, feature_confidence, ambiguities | units, view, entities, dimensions, features, ops, annotations, parts, views, clarify, metadata |
| Consumer | `eud_to_sketchir.py` (the trust boundary) | resolve → the three CAD emitters |
| Gate | `FACTORY_EUD=1` (default OFF) | always |

For the full SketchIR field/invariant table see
[Architecture → Vision → SketchIR](../architecture/vision.md#sketchir-the-canonical-ir).

## Degrade behavior

- VLM unreachable / times out (`FACTORY_VISION_TIMEOUT`, 300 s) → job continues with
  the deterministic result if Pipeline A produced one, else `vision_degraded` (HARD).
- OCR weak (`ocr_underfit`) → HARD clarify rather than trusting vision numbers.
- Multi-part sheet detected → `multi_part_drawing` (HARD) → operator selects/splits.

## Related

- [Architecture → Vision](../architecture/vision.md) — schemas, model policy, Pipeline A detail
- [Factory pipeline](factory.md) — where this sits in the job lifecycle
- [CAD pipeline](cad.md) — what consumes the validated IR
- [Evaluation → Metrics](../evaluation/metrics.md) — how extraction quality is scored
