---
title: Factory Pipeline (End to End)
tags:
  - factory
  - pipeline
  - sketchir
  - cad
---

# Factory Pipeline (End to End)

The master data flow: **uploaded drawing → SketchIR → three CAD artifacts**, driven
asynchronously by the Factory API (`:8420`).

!!! abstract "Canonical 18-step map"
    [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md)
    is the live walkthrough (scan table, per-step prose, flowchart), sourced from
    `factory_pipeline.py` / `pipeline_a.py` / `api/main.py` on **2026-09-14**.
    This page is the MkDocs companion. Subsystem deep-dives:
    [Vision](../architecture/vision.md) and [CAD](../architecture/cad.md).

!!! note "Newer pipeline documentation (added to the docs site 2026-10-03)"
    - [`factory/CAD-DRAWING-PIPELINE-FLOWCHARTS.md`](../factory/CAD-DRAWING-PIPELINE-FLOWCHARTS.md) —
      a more detailed walkthrough of this **same built pipeline** (services/models, code map, full
      flowcharts, data model), complementary to the 18-step map above, not a replacement.
    - [`factory/LINEAR-8-PIPELINE-2026-09-16.md`](../factory/LINEAR-8-PIPELINE-2026-09-16.md) +
      [`factory/DRAWING-PIPELINE-SPEC-2026-09-16.md`](../factory/DRAWING-PIPELINE-SPEC-2026-09-16.md) —
      a **proposed redesign** (eight linear stages, no conditionals), written 2026-09-16. Its own
      text says the pipeline code did not exist yet at that point ("neither is pipeline code") and
      gives a build order "if approved" — treat as a design document, not a description of what
      `:8420` runs today. A `projects/shinrai/factory/drawing_pipeline/` package exists in the
      working tree with modules that plausibly map to it (`ocr/`, `geometry/`, `ir/`, `bind/`,
      `cad/`, `semantic/`, `eval/`, `evidence/`, `runtime/`), under active development — its build
      status relative to this spec has not been independently verified against this spec doc.
    - [`factory/EVIDENCE-GAPS-AUDIT-2026-09-24.md`](../factory/EVIDENCE-GAPS-AUDIT-2026-09-24.md) —
      a corpus-sweep audit of the **current** (18-step) pipeline's provenance/evidence bugs
      (mislabeled `read` sources, silent thickness/repair defects), graded high/medium per finding.

## The flow

```mermaid
graph TD
    UP[Upload PNG/JPG/WEBP/PDF] --> J["POST /jobs → 202 (async BackgroundTask)"]
    J --> SPLIT[PDF split to per-page PNGs<br/>200 DPI]
    SPLIT --> P[run_factory_fugu_pipeline]
    subgraph P_[vision/factory_pipeline.py]
        OCR[ingest OCR :8209 → ocr_text] --> CAT[page catalog<br/>one part / many / lone-page split]
        CAT -->|several parts| JOIN[padded crops · child CAD-J<br/>described holes · join · verify last]
        CAT -->|one part| LANE[optional doc lane<br/>PixelRAG / Unlimited-OCR / qwen9b]
        LANE --> GATES[completeness · order-form gates]
        GATES --> PLAN[conductor plan + ① crop]
        PLAN --> PA[Pipeline A<br/>ink + constraint IR]
        PA --> VLM[Qwen3.5-9B :8009<br/>JSON-schema extract · every drawing]
        VLM --> MERGE[expand · cap · merge<br/>OCR numbers win · per-profile t=]
        JOIN --> VER
        MERGE --> VER[verify_sketch_ir + CAD-J<br/>perimeter before hole-count]
        VER --> QA[qa_reverify<br/>26B look-only]
    end
    QA --> IR[(SketchIR — canonical)]
    IR --> E1[emit_openscad → .scad]
    IR --> E2[emit_cadquery → build.py]
    IR --> E3[emit_dxf → profile.dxf]
    E1 --> REN[render :8421<br/>preview.png + model.stl]
    E2 --> COM[compile :8422<br/>model.step AP242 + metrics]
    IR -.-> MESH[optional mesh sidecar<br/>preview_mesh.glb]
    REN --> DONE[JobRecord: ready<br/>readiness draft/review_required/quote_ready]
    COM --> DONE
    VER -->|fail-closed| CLAR[needs_clarify<br/>bilingual operator questions · optional draft STL]
```

## Stage by stage

Numbering here matches the [18-step live map](../factory/FACTORY-END-TO-END-PIPELINE.md).

| # | Stage | Code | Data out |
|---|---|---|---|
| 1–3 | Upload + Core tenant bind + job mint | FE → Core → `api/main.py` `POST /jobs` | 202, `JobRecord` (`extracting`/`draft`), Qwen9B prewarm |
| 4 | Page split | ingest `/render` (`FACTORY_SKETCH_RENDER_DPI=200`) | `{stem}-pageN.png` |
| 5 | OCR | ingest `:8209` (PaddleOCR-jpn) via `vision/factory_ocr.py` | `ocr_text` + regions; crop gets `[sheet notes]` |
| 6 | Page catalog | `page_catalog.py` + `factory_pipeline.py` | one part, or padded crops + child CAD-J + described holes + joined verify |
| 7 | Conductor / ① crop | `factory_conductor.py`, `part_crops.py` | E4B plan, selected-part PNG |
| 8 | Doc lane (if OCR sparse) | `pixelrag_doc.py` | markdown `ocr_text` (not CAD) |
| 9–11 | **Pipeline A** | `pipeline_a.py`: parser → ink holes → constraint graph → SketchIR | candidate IR; Qwen still always looks |
| 12 | Merge, CV, verify | `merge.py` + verify + parity | merged IR + A candidate; Qwen still always looks |
| 13 | Vision model | `extract_sketch_qwen9b.py` on **every** drawing (EUD only if `FACTORY_EUD=1`) | loose vision IR → normalized SketchIR |
| 14 | Assemble | `feature_cap` · `hole_normalize` · `merge` · per-profile `t=` | bounded IR |
| 15 | Verify + CAD-J + 26B QA | `verify.py`, `cad_j_repair.py` (perimeter **before** hole-count), `qa_review.py` | `VerifyReport`; repaired IR |
| 16 | Resolve + emit | `resolve.py` → three emitters; `compile_verify` first | `.scad`, `build.py`, `profile.dxf` |
| 17 | Render + compile | `:8421` PNG+STL; `:8422` STEP+DXF+metrics | binary artifacts |
| 18 | Finalize | `_finalize_readiness` + Three.js `model.stl` | `ready` + `draft`/`review_required`/`quote_ready` |

## The operator loop

When the pipeline can't be trusted it stops and asks — and the operator can always
correct and re-run without re-uploading:

```mermaid
sequenceDiagram
    participant O as Operator (frontend cockpit)
    participant API as Factory API :8420
    O->>API: GET /jobs/{id} → needs_clarify + ClarifyItem[] (en+ja)
    O->>API: PATCH /jobs/{id}/ir (corrected SketchIR, nonce)
    API->>API: re-verify → re-emit → re-render (background)
    O->>API: poll → ready
    O->>API: POST /jobs/{id}/instruct ("make the hole φ12")
    API-->>O: classified IR patch → 409 confirm / 422 reject / applied
```

Multi-part sheets: `GET /jobs/{id}/parts` → `POST select-part` or `POST split`
(fan-out one child job per labeled part).

## Example

```bash
# create a job
curl -s -X POST http://localhost:8420/jobs \
  -H "X-Shinrai-Tenant: tenant-factory-0001" \
  -H "X-Shinrai-Product: factory" \
  -F "file=@plate_with_hole.png"
# → 202 {"job_id": "…", "status": "extracting"}

# poll
curl -s http://localhost:8420/jobs/<id> -H "X-Shinrai-Tenant: tenant-factory-0001"
# → {"status":"ready","readiness":"quote_ready","artifacts":{"scad":…,"stl":…,"step":…,"dxf":…}}

# fetch STEP
curl -sO http://localhost:8420/jobs/<id>/step -H "X-Shinrai-Tenant: tenant-factory-0001"
```

## Failure & degrade behavior

- **Fail-closed:** wrong-CAD risk always terminates in `needs_clarify` (422), never a
  silent wrong solid. Unknown clarify codes are HARD.
- **Fail-soft:** the mesh sidecar never blocks a job; doc-markdown lanes fall back
  PixelRAG → Unlimited-OCR → deterministic chunks.
- **Timeout:** `FACTORY_PIPELINE_TIMEOUT` (1800 s) bounds the whole pipeline; the frontend
  polls with a 30-minute deadline.
- **Restart:** jobs are process-local; `_fail_orphaned_jobs()` marks in-flight jobs
  failed on API restart (idempotent re-submit from the FE).

## Related

- [Factory CAD — 18-step live pipeline](../factory/FACTORY-END-TO-END-PIPELINE.md)
- [Factory architecture](../architecture/factory.md) — subsystem map + state machines
- [Vision pipeline](vision.md) — extraction detail + the SketchIR/EUD schemas
- [CAD pipeline](cad.md) — the three-emitter fan-out
- [Factory API reference](../api/factory.md) · [Evaluation](../evaluation/benchmarks.md)
