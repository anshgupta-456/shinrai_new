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
asynchronously by the Factory API (`:8420`). This page follows one job through every
stage; subsystem deep-dives live in [Vision](../architecture/vision.md) and
[CAD](../architecture/cad.md).

!!! abstract "Canonical current-architecture document"
    The authoritative, end-to-end description of the pipeline **as it actually runs today** — TRUST
    model, guards, config defaults, measured results, and the honest proven/unproven boundary — is
    `projects/shinrai/factory/docs/PIPELINE.md`. Read that for the full picture; this page is the
    MkDocs stage table.

## The flow

```mermaid
graph TD
    UP[Upload PNG/JPG/WEBP/PDF] --> J["POST /jobs → 202 (async BackgroundTask)"]
    J --> SPLIT[PDF split to per-page PNGs<br/>via ingest /render]
    SPLIT --> P[run_factory_fugu_pipeline]
    subgraph P_[vision/factory_pipeline.py]
        OCR[ingest OCR :8209 → ocr_text] --> LANE[hybrid doc-markdown lane<br/>PixelRAG / Unlimited-OCR / qwen9b]
        LANE --> GATES[completeness · order-form · multi-part gates]
        GATES --> PLAN[conductor plan + worker backend resolve]
        PLAN --> PA{Pipeline A<br/>deterministic parse}
        PA -->|"conf ≥ 0.72 & verify.ok & qa.ok"| SKIP[skip VLM entirely]
        PA -->|not confident| VLM{VLM extraction}
        VLM -->|FACTORY_EUD=1| EUD[understand-first:<br/>EUD → eud_to_sketchir]
        VLM -->|default| ONESHOT[extract_sketch one-shot<br/>image → SketchIR JSON]
        SKIP --> MERGE
        EUD --> MERGE[merge_sketch_ir<br/>OCR numbers win]
        ONESHOT --> MERGE
        MERGE --> VER[verify_sketch_ir<br/>part-family topology gate]
        VER --> QA[qa_reverify / task-plan reverify<br/>26B genius]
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
    VER -->|fail-closed| CLAR[needs_clarify 422<br/>bilingual operator questions]
```

## Stage by stage

| # | Stage | Code | Data out |
|---|---|---|---|
| 1 | Upload + job create | `api/main.py` `POST /jobs` | `JobRecord` (pending), source bytes on disk |
| 2 | Page split | ingest `/render` (PDF → per-page PNG, `FACTORY_SKETCH_RENDER_DPI=200`) | page images |
| 3 | OCR | ingest `:8209` (PaddleOCR-jpn) via `vision/factory_ocr.py` | `ocr_text` + doc markdown |
| 4 | Gates & plan | completeness / order-form / multi-part gates; `factory_conductor.py` | extraction plan + worker choice |
| 5 | **Pipeline A** | `vision/pipeline_a.py`: `engineering_parser` → `constraint_graph` → `ir_from_constraints` | candidate SketchIR + confidence; **skips VLM** at conf ≥ `FACTORY_PIPELINE_A_MIN_CONF` (0.72) |
| 5.5 | **CV circle detection** | `engineering_parser/circles.py` via `_stamp_cv_circles` (`FACTORY_CV_DETECT=1`) | deterministic circle count + positions → payload metadata. Topology backstop for VLM under-enumeration (91% vs the VLM's 32% on real drawings) |
| 6 | VLM (fallback) | `extract_sketch.py` one-shot, or EUD path (`FACTORY_EUD=1`) | loose vision IR → normalized SketchIR |
| 7 | Merge | `kernel/merge.py` — **OCR numbers overwrite vision**, sheet-thickness harvest, plate-extrude sanitation, **fabrication guard** (`FACTORY_FABRICATION_GUARD`), CV-count passthrough | merged SketchIR |
| 8 | Verify | `kernel/verify.py` → `VerifyReport(ok, part_family, issues, score)`; `clarify_policy.py` HARD/SOFT | ok → continue; else `needs_clarify` |
| 9 | QA reverify | `qa_review.py` / `task_reverify.py` on the 26B genius | confirmations / corrections |
| 10 | Resolve + emit | `resolve.py` → `ResolvedModel`; `emit_openscad` + `emit_cadquery` + `emit_dxf`; both scripts pass `compile_verify` first | `.scad`, `build.py`, `profile.dxf` |
| 11 | Render + compile | render `:8421` (xvfb OpenSCAD) → PNG+STL; compile `:8422` (CadQuery/OCCT) → STEP+DXF+metrics | binary artifacts |
| 12 | Finalize | `_finalize_readiness` | `ready` + `draft`/`review_required`/`quote_ready` |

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

## Real-drawing topology backstop (CV circle detection)

The single-shot VLM under-enumerates circular features on complex real drawings (measured **32%** of
circles found). A deterministic Hough detector (`engineering_parser/circles.py`) is the backstop —
**91%** on the same drawings, TRUST-safe: it owns **count + position** (topology) only, never a
number. When it detects more circles than the VLM modeled, verify's `feature_count_underfit` clarify
fires and the drawing routes to operator review instead of shipping an under-counted part. Every
threshold is a fraction of image size (resolution-independent, nothing hardcoded); OpenCV-absent
degrades gracefully to the VLM. Detection runs on a **rendered raster page** (`vision_images[0]`) — a
PDF's drawing lives in its per-page PNGs, not the `.pdf` itself (which `cv2.imread` can't read). Full
contract: `projects/shinrai/factory/docs/CV-DETECTION-PIPELINE.md`.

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

- [Factory architecture](../architecture/factory.md) — subsystem map + state machines
- [Vision pipeline](vision.md) — extraction detail + the SketchIR/EUD schemas
- [CAD pipeline](cad.md) — the three-emitter fan-out
- [Factory API reference](../api/factory.md) · [Evaluation](../evaluation/benchmarks.md)
