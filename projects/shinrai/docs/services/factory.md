---
title: Factory API Service
tags:
  - factory
  - service
  - cad
---

# Factory API Service

The Factory API is the orchestration service for SHINRAI's third product SKU (`factory`). It
accepts an uploaded engineering / hand drawing, drives the extraction pipeline to a canonical
`SketchIR`, emits CAD artifacts (OpenSCAD, CadQuery, DXF), and fans render/compile/mesh work out to
CPU sidecars. It listens on **:8420** and is defined in `projects/shinrai/factory/api/main.py`
(FastAPI title `FACTORY API`, version `0.1.0`).

This page is the *operational* view — how to run it, where it stores state, and how it talks to its
dependencies. For the endpoint contract see [api/factory](../api/factory.md); for the pipeline
internals see [architecture/factory](../architecture/factory.md).

## Purpose & responsibilities

- Own the `JobRecord` lifecycle (`api/main.py`) — status, readiness, artifacts, tenant ownership.
- Run the extraction pipeline (`run_factory_fugu_pipeline`) as a background task per upload.
- Emit `.scad` / `build.py` (CadQuery) / `profile.dxf` from the resolved IR, `compile_verify` both
  CAD scripts, then proxy render (STL/PNG), compile (STEP), and optional mesh (GLB) to the sidecars.
- Enforce the tenant IDOR wall and quote-readiness gate.

## Architecture

```mermaid
graph LR
  client[Core BE / operator] -->|X-Shinrai-Tenant| api[Factory API :8420]
  api -->|POST /render| render[render sidecar :8421<br/>OpenSCAD + xvfb]
  api -->|POST /compile| compile[compile sidecar :8422<br/>CadQuery / OCCT]
  api -->|POST /render PDF split, /ingest OCR| ingest[ingest / PaddleOCR :8209]
  api -->|VLM extract| genius[genius VLM :8003]
  api -.->|optional GLB| mesh[mesh sidecar TRELLIS.2]
  api -->|job.json + artifacts| disk[(FACTORY_DATA_DIR)]
```

## Public API

Full detail (request bodies, status codes, `curl`) is in [api/factory](../api/factory.md). Summary:

| Group | Endpoints |
|---|---|
| Health | `GET /health` |
| Samples | `GET /samples`, `GET /samples/{id}/image`, `POST /samples/{id}/job` |
| Jobs | `POST /jobs`, `POST /jobs/from-ir`, `GET /jobs/{id}`, `PATCH /jobs/{id}/ir`, `POST /jobs/{id}/instruct` |
| Parts | `GET /jobs/{id}/parts`, `POST /jobs/{id}/select-part`, `POST /jobs/{id}/split` |
| Text artifacts | `GET /jobs/{id}/{ir,scad,cadquery}` |
| Binary artifacts | `GET /jobs/{id}/{source,preview,stl,step,dxf,mesh}` |

## Internal flow

1. `POST /jobs` mints a uuid4-hex job id, writes the upload under `FACTORY_DATA_DIR/<id>/`, sets
   status `extracting`, returns **202**, and schedules `_run_upload_pipeline` as a `BackgroundTask`.
2. `_run_upload_pipeline` renders any PDF to per-page PNGs (via `ingest /render`), then calls
   `run_factory_fugu_pipeline` under `asyncio.wait_for(..., FACTORY_PIPELINE_TIMEOUT)`.
3. On success, `_finalize_job_from_ir_inplace` parses/verifies the IR, emits SCAD/CadQuery/DXF,
   `compile_verify`s both scripts, renders STL+PNG (`:8421`), compiles STEP (`:8422`), and — if
   enabled — requests a mesh preview. Status ends `ready`, `needs_clarify`, or `failed`.
4. `_finalize_readiness` promotes `quote_ready` only when status is `ready`, there are no critical
   verify codes, no review notes, and **all** of scad+stl+step+dxf are present on disk.

## Data structures

`JobRecord` (Pydantic, `api/main.py`) is the single persisted object. Two independent axes:

- **`JobStatus`**: `pending → extracting → needs_clarify | emitting → rendering → ready | failed`.
- **`JobReadiness`**: `draft` / `review_required` / `quote_ready` — manufacturing confidence,
  computed separately from lifecycle status.

The `blocking_clarify_codes` computed field surfaces HARD clarify codes (via
`factory_kernel.clarify_policy.is_hard`) from both the record and the embedded IR.

## Running the service

### Local (uvicorn)

```bash
cd projects/shinrai/factory/api
uv run uvicorn main:app --host 0.0.0.0 --port 8420
```

The service imports sibling `vision/` and `adapters/` packages by inserting them on `sys.path` at
startup, so run it from `api/` with its own `uv` project (`api/pyproject.toml`).

### Docker

`api/Dockerfile` builds the image with `uv`. The product compose
(`deploy/product/docker-compose.yml`, referenced in the README/plan) wires `factory:8420` +
`factory-render:8421`.

!!! warning "TODO – requires architectural clarification"
    `deploy/docker-compose.yml` in this tree only defines **render (:8421) + api (:8420) + frontend
    (:8422)** — it omits the compile and mesh sidecars, which are wired only via env
    (`FACTORY_COMPILE_URL`, `FACTORY_MESH_URL`). The full multi-sidecar wiring lives in
    `deploy/product/docker-compose.yml`, which is referenced but not present in this folder. Confirm
    the authoritative compose before deploying.

## Persistence & restart behaviour

Jobs persist under `FACTORY_DATA_DIR` (default `/tmp/factory-jobs`) as
`<id>/job.json` plus artifacts (`ir.json`, `model.scad`, `build.py`, `profile.dxf`, `model.stl`,
`model.step`, `preview.png`, `preview_mesh.glb`). Each write goes through `_save_job`, which stamps
`updated_at`.

!!! warning "BackgroundTasks are process-local"
    Extraction/emit/render run as FastAPI `BackgroundTasks` inside the API worker — there is no
    external queue. On restart, `_fail_orphaned_jobs()` (called from the `startup` event) scans
    `FACTORY_DATA_DIR/*/job.json` and marks any job still in `pending`/`extracting`/`emitting`/
    `rendering` as `failed` with `worker_restarted_before_completion`. In-flight work is **not**
    resumed.

## Tenant wall (IDOR)

Every job is bound to the `X-Shinrai-Tenant` header at creation (default `factory-local`; Core BE
supplies the verified principal). `_load_job(job_id, tenant_id)` rejects a mismatched tenant with
**404** (never revealing existence). Job ids are `uuid4().hex`, guarded by the regex
`^[0-9a-f]{32}$` so a crafted id can never escape `FACTORY_DATA_DIR`.

## Sidecar dependencies

| Dependency | Env var | Default | Role |
|---|---|---|---|
| Render | `FACTORY_RENDER_URL` | `http://127.0.0.1:8421` | OpenSCAD → PNG + STL ([render](render.md)) |
| Compile | `FACTORY_COMPILE_URL` | `http://127.0.0.1:8422` | CadQuery → STEP + DXF + metrics ([compile](compile.md)) |
| Ingest / OCR | `FACTORY_INGEST_URL` | `http://127.0.0.1:8209` | PDF page render + PaddleOCR text |
| Genius VLM | `FACTORY_GENIUS_URL` | `http://127.0.0.1:8003/v1` | vision extraction backend |
| Mesh | `FACTORY_MESH_URL` | *(unset → disabled)* | TRELLIS.2 GLB reference mesh |

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `FACTORY_DATA_DIR` | `/tmp/factory-jobs` | job + artifact persistence root |
| `FACTORY_RENDER_URL` | `http://127.0.0.1:8421` | render sidecar base URL |
| `FACTORY_COMPILE_URL` | `http://127.0.0.1:8422` | compile sidecar base URL |
| `FACTORY_COMPILE_ENABLED` | `1` | set `0`/`false`/`no` to skip STEP compile |
| `FACTORY_INGEST_URL` | `http://127.0.0.1:8209` | ingest / PaddleOCR sidecar |
| `FACTORY_GENIUS_URL` | `http://127.0.0.1:8003/v1` | VLM endpoint (falls back to `SHINRAI_GENIUS_URL`) |
| `FACTORY_VISION_MODEL` | `gemma-4-26b` | production genius model tag |
| `FACTORY_VISION_BACKEND` | `gemma` | extractor backend selector |
| `FACTORY_MESH_URL` | *(unset)* | enables the optional mesh sidecar when set |
| `FACTORY_MAX_UPLOAD` | `10485760` (10 MB) | upload size cap → **413** |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` | per-job pipeline wall-clock (s) |
| `FACTORY_PIXELRAG_MAX_PAGES` | `20` | max PixelRAG pages; also the default page cap |
| `FACTORY_MAX_SKETCH_PAGES` | `= FACTORY_PIXELRAG_MAX_PAGES` | max PDF pages rendered for vision |
| `FACTORY_SKETCH_RENDER_DPI` | `200` | DPI for PDF→PNG page render |
| `FACTORY_EUD` | `0` | enable the understand-first EUD front-end |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `fugu_legacy`/`vlm_first` disable Pipeline A. There is no `FACTORY_PIPELINE_A_MIN_CONF`; Qwen always looks. |
| `FACTORY_PAGE_TRIAGE` | `1` | One Qwen look per page — `{kind, parts_drawn, has_dimensions}` — so a page whose OCR text cannot classify it is still classified. **Upgrade-only**; fail-soft to `None`. |
| `FACTORY_FAMILY_FROM_VISION` | **`off`** | `off` / `fill` / `on` — whether a look may supply or overrule the shape family inferred from OCR text. Recorded either way. |
| `FACTORY_PARTS_DRAWN_VETO` | **`0`** | Whether the model's `parts_drawn` may withhold an ink split. Off until a measured run says otherwise; downward-only, so it can never invent a part. The disagreement is recorded either way. |
| `FACTORY_DIRECT_OCR_LANGUAGE` | `auto` | Two-engine OCR. The japan engine TRANSLITERATES Latin at high confidence and a drawing is mostly digits/Ø/R/t, so a non-Japanese page is re-read once with the en engine. `japan` pins the old behaviour. |
| `FACTORY_LOCATE_UNDECLARED` | `1` | One small VLM question for features the answer referenced and never declared. Locates only — the first pass's Ø wins. |
| `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` | `0.2` | A doc-lane page that looped at t=0 is re-read ONCE off greedy. `0` restores discard-and-continue. |
| `FACTORY_CAD_J_REPAIR` | `1` | OCR-grounded IR repair |
| `FACTORY_QA_REQUIRED` | `1` | require QA reverify |
| `FACTORY_CORS` | `*` | allowed CORS origins (comma-separated) |

Ports: API **8420**, render **8421**, compile **8422**, ingest/OCR **8209**, eng-OCR **8829**,
genius **8003** (legacy shared gateway `:8090` is bypassed — hangs on tool_calls).

## GPU needs

The API service itself, plus the render, compile, and kernel code, are **CPU-only**. GPU is consumed
by the VLM backend it calls (`FACTORY_GENIUS_URL`): production genius is Gemma 4 26B-A4B QAT +
mmproj (~28 GB); dev stand-in is `gemma3:12b` (~10 GB) on an H200 / RTX 6000 Ada 48 GB. The optional
mesh sidecar (TRELLIS.2) needs ~22 GB+ free VRAM and is mutually exclusive with the genius LLM on a
single box.

## Failure modes & debugging

- **Fail-closed**: uncertain geometry becomes `needs_clarify` (**422**) with bilingual clarify
  codes — never a wrong solid. `quote_ready` gates on artifacts + zero critical verify codes.
- **`upload_too_large`** → **413** when body exceeds `FACTORY_MAX_UPLOAD`.
- **`pipeline_timeout`** → status `failed` after `FACTORY_PIPELINE_TIMEOUT`.
- **`scad_compile_failed` / `cadquery_compile_failed`** → `failed`; the emitted script did not pass
  `compile_verify`.
- **`step_compile_unavailable` / `preview_unavailable` / `mesh_preview_*`** are appended to
  `job.errors` but are fail-soft — STEP and mesh never block the job.
- The pipeline prints `[factory] job=...` lines to stdout; per-job artifacts live under
  `FACTORY_DATA_DIR/<id>/`.

## Future improvements / known gaps

- Process-local `BackgroundTasks` mean a restart drops in-flight work (see above) — no durable queue.
- The `:8422` port is shared by the compile sidecar default and the frontend dev server in compose
  (see the TODO admonition above and [compile](compile.md)).
- The ingest/PaddleOCR sidecar (`:8209`) lives outside this tree and is referenced only as an HTTP
  dependency.

## Related

- [architecture/factory](../architecture/factory.md) — pipeline internals and IR
- [api/factory](../api/factory.md) — full endpoint reference
- [services/render](render.md) — OpenSCAD render sidecar
- [services/compile](compile.md) — CadQuery/STEP compile sidecar
- [evaluation/benchmarks](../evaluation/benchmarks.md) — how the pipeline is measured
- [glossary](../glossary.md)
