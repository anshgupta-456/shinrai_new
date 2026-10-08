---
title: Factory Architecture
tags:
  - factory
  - cad
  - sketchir
  - manufacturing
---

# Factory Architecture

FACTORY is SHINRAI's third product SKU (`/factory/*`). It converts dimensioned
engineering / hand drawings (PNG/JPG/WEBP/PDF) into **validated CAD artifacts for
manufacturing quoting** — 100 % on-prem, with a trust model of
**"`needs_clarify` over wrong CAD."**

!!! abstract "Live map (2026-09-14)"
    The 18 steps as they run today live in
    [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md).
    File map: [`FACTORY-CAD-WORKING-TREE.md`](../factory/FACTORY-CAD-WORKING-TREE.md).
    **OCR owns numbers. Ink owns position. Models propose topology. The kernel decides.**
    Extract worker = Qwen3.5-9B (`:8009`) on **every** drawing. Gemma 4 26B (`:8003`) is look-only QA.
    There is no skip-score (`FACTORY_PIPELINE_A_MIN_CONF` / `pipeline_a_confidence` do not exist).

!!! warning "2026-10-03 — QA is currently the same model as extraction, not an independent check"
    `:8003` (Gemma 4 26B) is not served anywhere right now — the model plane is
    `saveenas@192.168.30.206` (RTX 2060 SUPER 8 GB + RTX 3060 12 GB), which cannot hold a 26B
    model. Verified live via the Factory container's own wiring check:
    `FACTORY_QWEN9B_VL_URL`, `FACTORY_QA_URL`, `FACTORY_DESIGNER_URL`, and `FACTORY_CONDUCTOR_URL`
    all resolve to the **same** `http://host.docker.internal:8910` tunnel (Qwen3.5-9B). The
    pipeline still runs end-to-end (confirmed live: "Run sample" → Job accepted → reading →
    OpenSCAD → 3D model → Ready), but the look-only QA pass is not currently an independent
    second model. Restore a 26B-class host to the serving plane to restore the real trust split.

!!! abstract "Input → Output"
    **In:** an uploaded sketch or drawing (handwritten or printed, optionally multi-page PDF).
    **Out:** SketchIR JSON + OpenSCAD `.scad` + STL + preview PNG + CadQuery script +
    **STEP** (AP242 B-Rep) + **DXF** (2D laser/CAM) + bilingual JA/EN spec text +
    tolerance report + a `quote_ready` readiness flag.

## The trust invariant

> **OCR owns printed numbers. Ink owns where things sit. Models may propose topology. The kernel is deterministic and fails closed.**

When OCR, ink, and a model cannot be reconciled, the pipeline emits `needs_clarify` with
bilingual operator questions instead of a wrong solid (`merge.py`, `verify.py`,
`clarify_policy.py`). This is the Factory expression of the platform-wide TRUST thesis.

## Architecture

```mermaid
graph TB
    FE[Frontend /factory/sketch cockpit :3137] --> BE[Core BE :3001]
    BE --> API[Factory API :8420<br/>api/main.py]
    API --> VIS[vision/ — extraction<br/>factory_pipeline.py]
    VIS --> ING[ingest OCR :8209<br/>PaddleOCR]
    VIS --> VLM[VLM extract<br/>Qwen3.5-9B :8009]
    VIS --> QA[QA look-only<br/>Gemma 4 26B :8003]
    VIS --> KER[kernel/factory_kernel<br/>SketchIR · resolve · verify · 3 emitters]
    KER --> REN[render sidecar :8421<br/>OpenSCAD + xvfb → STL/PNG]
    KER --> COM[compile sidecar :8422<br/>CadQuery/OCCT → STEP/DXF]
    API -.->|optional| MESH[mesh sidecar<br/>TRELLIS.2 → GLB]
    classDef kernel fill:#4051b5,color:#fff;
    class KER kernel;
```

| Subsystem | Path | Role |
|---|---|---|
| **api** | `projects/shinrai/factory/api/main.py` | FastAPI job API (:8420) — JobRecord lifecycle, artifact orchestration, tenant wall, readiness |
| **kernel** | `factory/kernel/factory_kernel/` | The deterministic core (no LLM): SketchIR, resolve, verify, clarify policy, 3 CAD emitters |
| **vision** | `factory/vision/` | Extraction: Pipeline A (deterministic candidate + ink holes), page catalog / part crops, Qwen9B on every drawing, EUD optional |
| **render** | `factory/render/` | OpenSCAD sidecar (:8421) → preview PNG + STL. GPL-isolated |
| **compile** | `factory/compile/` | CadQuery/OCCT sidecar (:8422) → STEP (AP242) + DXF + metrics |
| **mesh** | `factory/mesh/` | Optional TRELLIS.2 neural GLB preview (GPU-gated, fail-soft) |
| **adapters** | `factory/adapters/` | `compile_verify` (sandboxed syntax check), `mesh_preview` |
| **eval** | `factory/eval/` | Benchmarks, corpora, metrics — see [Evaluation](../evaluation/benchmarks.md) |

## Job state machines

Two separate axes: **status** (where the job is) and **readiness** (how trustworthy the
result is).

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> extracting
    extracting --> needs_clarify : verify fail-closed
    extracting --> emitting
    emitting --> rendering
    rendering --> ready
    extracting --> failed
    emitting --> failed
    needs_clarify --> emitting : operator PATCH /jobs/{id}/ir
    ready --> [*]
```

**Readiness** (`_finalize_readiness` in `api/main.py`): `draft` → `review_required` →
`quote_ready`. `quote_ready` requires **all** of: `status=ready`, zero critical verify
codes, no review notes, and **all four artifacts present** (scad + stl + step + dxf).

## The clarify policy (fail-closed taxonomy)

`kernel/factory_kernel/clarify_policy.py` splits clarify codes into:

- **HARD** (block READY/quote): `complex_drawing`, `multi_part_drawing`, `bend_geometry`,
  `topology_mismatch`, `degraded_*`, `vision_degraded`, `feature_count_underfit`,
  `ocr_underfit`, `holes_off_plate`, `no_entities`, `hole_pattern_*`, `source_pages_unread`.
- **SOFT** (advisory): `hole_position`, `tap`, `counterbore/zaguri`, `chamfer`, `fillet`,
  `material`, `thickness`, `tolerance`, `note`.
- **Unknown code ⇒ HARD** (fail-closed by default).

## Tenant isolation

Every job is bound to the `X-Shinrai-Tenant` header at creation; a mismatched tenant gets
**404** (not 403 — no existence oracle). Job ids are `uuid4` hex, regex-guarded against
path traversal. Jobs persist under `FACTORY_DATA_DIR` (default `/tmp/factory-jobs/<id>/`
→ `job.json` + artifacts). BackgroundTasks are process-local; on restart
`_fail_orphaned_jobs()` marks in-flight jobs failed.

## Configuration (key env vars)

| Env var | Default | Purpose |
|---|---|---|
| `FACTORY_RENDER_URL` / `FACTORY_COMPILE_URL` | `:8421` / `:8422` | sidecar endpoints |
| `FACTORY_INGEST_URL` | `http://ingest:8209` | OCR sidecar |
| `FACTORY_GENIUS_URL` / `FACTORY_VISION_MODEL` | `:8003` / `gemma-4-26b` | **QA + designer brief only** (must already be warm) |
| `FACTORY_QWEN9B_VL_URL` / `FACTORY_WORKER_DEFAULT` | `:8009` / `qwen9b` | **VLM extract worker** (JSON-schema bounded arrays) |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | deterministic-first mode (A is a candidate; VLM always looks) |
| `FACTORY_EUD` | `0` | enable understand-first EUD path |
| `FACTORY_DATA_DIR` | `/tmp/factory-jobs` | job persistence |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` s | end-to-end budget |
| `FACTORY_MAX_UPLOAD` | 10 MB | upload cap |
| `FACTORY_MESH_URL` | unset | opt-in TRELLIS.2 mesh |

Full matrix: [Services → Factory](../services/factory.md) and
[Deployment → Configuration](../deployment/configuration.md).

## Key files

| Path | Role |
|---|---|
| `api/main.py` | FastAPI app, job lifecycle, readiness, tenant wall |
| `vision/factory_pipeline.py` | `run_factory_fugu_pipeline` — the master orchestrator |
| `vision/pipeline_a.py` | deterministic extraction candidate (VLM always looks after) |
| `kernel/factory_kernel/ir.py` | **SketchIR** — the canonical IR |
| `kernel/factory_kernel/resolve.py` | SketchIR → ResolvedModel (numeric geometry) |
| `kernel/factory_kernel/verify.py` | part-family topology gate |
| `kernel/factory_kernel/emit_{openscad,cadquery,dxf}.py` | the three CAD emitters |
| `kernel/factory_kernel/merge.py` | OCR-trusted number merge |
| `kernel/factory_kernel/perimeter_holes.py` | Described rectangular perimeter (count is the guard) |
| `kernel/factory_kernel/cad_j_repair.py` | OCR-grounded repair (perimeter before hole-count; child pages get the same loop) |
| `vision/eud.py` + `vision/eud_to_sketchir.py` | EUD rich IR + trust-boundary conversion (off by default) |

## Extension points

- **New geometry:** add an `Op`/`Feature`/`Entity` union member in `ir.py` **and** emitter
  branches in all three `emit_*.py`.
- **New clarify code:** add to `clarify_policy.py` SOFT or HARD set (unknown = HARD).
- **New VLM backend:** `factory_model_policy.py` + an `extract_sketch_<backend>.py`.
- **New eval case:** drop a golden IR JSON + PNG into `eval/corpus`.

## Failure modes & known gaps

- Uncertain geometry → `needs_clarify` (HTTP 422) with bilingual codes — never a wrong solid.
- Measured gaps (from `docs/EUD-PIPELINE.md` + eval): hole under-counting on multi-hole
  plates; real-world rotated OCR crops ~14 % recall (TrOCR gate `FACTORY_TROCR_MIN_PASS`);
  EUD image-only facet accuracy 65.8 % on the 14-drawing corpus with the 12B stand-in.
- Classic bugs already fixed in code (regression-guard them): plate-extrude cube
  (`sanitize_plate_extrude`), paper-thin L-profile extrude, EUD null-field collapse.

!!! warning "TODO – requires architectural clarification: port 8422 double-assignment"
    `factory/deploy/docker-compose.yml` assigns :8422 to a frontend dev service while the
    compile sidecar defaults to `FACTORY_COMPILE_URL` :8422. Production uses different
    hosts, but a single-box local run could collide. Verify the intended local wiring.

## Related

- [Factory CAD — 18-step live pipeline](../factory/FACTORY-END-TO-END-PIPELINE.md)
- [Factory pipeline (MkDocs companion)](../pipelines/factory.md)
- [Vision subsystem](vision.md) · [CAD subsystem](cad.md)
- [Factory API reference](../api/factory.md) · [Factory service ops](../services/factory.md)
- [Evaluation](../evaluation/benchmarks.md) · [ADR-0002 SketchIR](../adr/0002-sketchir-intermediate-representation.md) · [ADR-0003 OpenSCAD](../adr/0003-openscad-cad-emit.md)
