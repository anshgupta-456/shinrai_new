---
title: Factory API service — operations
tags:
  - factory
  - service
  - ops
  - api
---

# Factory API service — operations

Operational guide for running the FACTORY job API (`:8420`, `projects/shinrai/factory/api/main.py`):
local run, Docker wiring, job persistence, restart semantics, the tenant wall, and sidecar
dependencies. For the design rationale see [architecture/factory](../architecture/factory.md); for the
full endpoint reference see [api/factory](../api/factory.md); for the end-to-end data flow see
[pipelines/factory](../pipelines/factory.md).

## Purpose & responsibilities

A FastAPI service (`FACTORY API` v0.1.0, ~1340 lines) that owns the **JobRecord lifecycle**: it
accepts sketch uploads, runs the extraction pipeline as a background task, orchestrates artifact
emission (`.scad` / CadQuery / DXF) and the render/compile sidecars, enforces the per-tenant IDOR
wall, and derives the `quote_ready` readiness flag. It does **not** run any model itself — vision,
OCR, render, and compile are all remote HTTP dependencies.

## Architecture

```mermaid
graph LR
    BE[Core BE :3001<br/>X-Shinrai-Tenant bound] --> API[Factory API :8420<br/>api/main.py]
    API --> DATA[(FACTORY_DATA_DIR<br/>&lt;job&gt;/job.json + artifacts)]
    API --> ING[ingest OCR :8209<br/>FACTORY_INGEST_URL]
    API --> VLM[Qwen3.5-9B extract<br/>FACTORY_QWEN9B_VL_URL :8009]
    API --> QA[Gemma 26B QA<br/>FACTORY_GENIUS_URL :8003]
    API --> REN[render :8421<br/>FACTORY_RENDER_URL]
    API --> COM[compile :8422<br/>FACTORY_COMPILE_URL]
    API -.->|only if FACTORY_MESH_URL set| MESH[mesh TRELLIS.2]
    classDef store fill:#4051b5,color:#fff;
    class DATA store;
```

## How to run

The API package is uv-managed (`api/pyproject.toml`, with `factory-kernel` wired as an editable
path dependency via `[tool.uv.sources]`). The app module is `main:app`:

```bash
# from projects/shinrai/factory
uv --project api run uvicorn main:app --host 0.0.0.0 --port 8420 --app-dir api

# kernel tests first (no GPU needed)
cd kernel && uv sync && uv run pytest -q
```

### Docker

`api/Dockerfile` (`python:3.12-slim-bookworm`) copies `kernel/`, `vision/`, `adapters/`,
`eval/corpus/handwritten-sketch/` and `api/`, installs with `pip install ./kernel ./api`, and runs:

```dockerfile
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8420", "--app-dir", "/app/api"]
```

Baked-in container env: `FACTORY_DATA_DIR=/data/jobs` (declared `VOLUME`),
`FACTORY_RENDER_URL=http://factory-render:8421`, `FACTORY_COMPILE_URL=http://factory-compile:8422`,
`FACTORY_INGEST_URL=http://ingest:8209`, `FACTORY_GENIUS_URL=http://host.docker.internal:8003/v1`,
`FACTORY_SAMPLES_DIR=/app/eval/corpus/handwritten-sketch`.

`deploy/docker-compose.yml` starts `render` (:8421), `api` (:8420) and a `frontend` mapped to
:8422 — it **omits** the compile and mesh sidecars, which are wired via env only. The prod
product-level stack (`deploy/product/docker-compose.yml`, referenced from the README) adds
`factory:8420` + `factory-render:8421`.

## Public API

Full detail with request/response shapes and `curl` examples lives in
[api/factory](../api/factory.md). Summary:

| Group | Endpoints |
|---|---|
| Health / samples | `GET /health`, `GET /samples`, `GET /samples/{id}/image`, `POST /samples/{id}/job` |
| Job creation | `POST /jobs` (multipart, 202 async), `POST /jobs/from-ir` (idempotent) |
| Job state & mutation | `GET /jobs/{id}`, `PATCH /jobs/{id}/ir`, `POST /jobs/{id}/instruct` |
| Multi-part sheets | `GET /jobs/{id}/parts`, `POST /jobs/{id}/select-part`, `POST /jobs/{id}/split` |
| Text artifacts | `GET /jobs/{id}/{ir,scad,cadquery}` |
| Binary artifacts | `GET /jobs/{id}/{source,preview,stl,step,dxf,mesh}` |

## Persistence & restart semantics

Every job lives under `FACTORY_DATA_DIR/<job_id>/` (default `/tmp/factory-jobs`):

| File | Content |
|---|---|
| `job.json` | The persisted `JobRecord` (status, readiness, IR, errors, clarify, artifact state, mutation nonce) |
| `ir.json` | Canonical SketchIR |
| `model.scad` / `build.py` / `profile.dxf` | The three deterministic emitter outputs |
| `model.stl` / `preview.png` | Cached from the render sidecar |
| `model.step` | Cached from the compile sidecar |
| `preview_mesh.glb` | Optional TRELLIS.2 mesh preview |

!!! warning "BackgroundTasks are process-local"
    The pipeline runs in FastAPI `BackgroundTasks` inside the API process — there is no external
    queue. On startup, `_fail_orphaned_jobs()` scans every `job.json` and marks any job still in
    `pending`/`extracting`/`emitting`/`rendering` as `failed` with the error
    `worker_restarted_before_completion: previous status was <status>`. A restart therefore never
    leaves a job stuck in-flight; the operator re-submits.

Mutations (`PATCH /jobs/{id}/ir`, `POST /jobs/from-ir`, `/instruct`) are serialized per job via a
`mutation_nonce` + `mutation_state` pair on the JobRecord — replays of the same
`X-Idempotency-Key` (or SHA-256 of the canonical payload) return the current state instead of
re-running; a concurrent second mutation gets `409`.

## Tenant wall

- `X-Shinrai-Tenant` (bound by the Core BE from the verified principal; default `factory-local`
  for direct local use) is stored on the JobRecord at creation.
- Every read/patch passes through `_load_job(job_id, tenant_id)`: a tenant mismatch returns
  **404, never 403** — existence is not revealed across tenants.
- Job ids are server-minted `uuid4` hex, guarded by `^[0-9a-f]{32}$` (`_JOB_ID_RE`) so a crafted id
  can never escape `FACTORY_DATA_DIR` as a path segment.

See [architecture/authentication](../architecture/authentication.md) for how the BE binds the header.

## Sidecar dependencies

| Sidecar | Env var | Default | Role | Blocking? |
|---|---|---|---|---|
| Render (OpenSCAD) | `FACTORY_RENDER_URL` | `http://127.0.0.1:8421` | preview PNG + STL — [services/render](render.md) | yes (ready gate) |
| Compile (CadQuery/OCCT) | `FACTORY_COMPILE_URL` | `http://127.0.0.1:8422` | STEP + DXF + metrics — [services/compile](compile.md) | gated by `FACTORY_COMPILE_ENABLED` |
| Ingest OCR (PaddleOCR) | `FACTORY_INGEST_URL` | `http://127.0.0.1:8209` | OCR text + PDF page render — [services/ingest](ingest.md) | degrades (vision_degraded) |
| VLM extract | `FACTORY_QWEN9B_VL_URL` | `http://127.0.0.1:8009/v1` | Qwen3.5-9B JSON-schema extract on **every** drawing | required (fail-soft if cold) |
| QA genius | `FACTORY_GENIUS_URL` | `http://127.0.0.1:8003/v1` (fallback `SHINRAI_GENIUS_URL`) | Gemma 4 26B look-only QA + designer brief | must already be warm; never cold-starts from Factory |
| Mesh (TRELLIS.2) | `FACTORY_MESH_URL` | unset (disabled) | GLB reference mesh | never blocks (fail-soft) |

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `FACTORY_DATA_DIR` | `/tmp/factory-jobs` | Job + artifact persistence root |
| `FACTORY_CORS` | `*` | Comma-separated CORS allow-origins |
| `FACTORY_RENDER_URL` | `http://127.0.0.1:8421` | OpenSCAD render sidecar |
| `FACTORY_COMPILE_URL` | `http://127.0.0.1:8422` | CadQuery/OCCT compile sidecar |
| `FACTORY_COMPILE_ENABLED` | `1` | `0/false/no` disables STEP/DXF compilation |
| `FACTORY_INGEST_URL` | `http://127.0.0.1:8209` | Ingest/PaddleOCR sidecar |
| `FACTORY_QWEN9B_VL_URL` | `http://127.0.0.1:8009/v1` | Qwen3.5-9B extract worker |
| `FACTORY_WORKER_DEFAULT` | `qwen9b` | Conductor default extract backend |
| `FACTORY_GENIUS_URL` | `http://127.0.0.1:8003/v1` | Gemma 26B QA (falls back to `SHINRAI_GENIUS_URL`); not the extract worker |
| `FACTORY_VISION_MODEL` | `gemma-4-26b` | QA model id (legacy name; extract is Qwen) |
| `FACTORY_VISION_BACKEND` | `gemma` | VLM backend selector (`factory_model_policy.py`) |
| `FACTORY_MESH_URL` | unset | TRELLIS.2 mesh sidecar; empty = mesh disabled |
| `FACTORY_MAX_UPLOAD` | `10485760` (10 MB) | Upload cap → `413` |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` (s) | Whole-pipeline budget |
| `FACTORY_PIXELRAG_MAX_PAGES` | `20` | PixelRAG doc-lane page cap |
| `FACTORY_MAX_SKETCH_PAGES` | = `FACTORY_PIXELRAG_MAX_PAGES` | PDF page cap for vision |
| `FACTORY_SKETCH_RENDER_DPI` | `200` | PDF → PNG render DPI |
| `FACTORY_EUD` | `0` | `1` = understand-first EUD front-end (see [pipelines/vision](../pipelines/vision.md)) |
| `FACTORY_RAG` | unset | GBrain reference-only retrieval lane |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `fugu_legacy` / `vlm_first` disable deterministic Pipeline A. There is no `FACTORY_PIPELINE_A_MIN_CONF`; Qwen always looks. |
| `FACTORY_LOCATE_UNDECLARED` | `1` | One extra small VLM question for features the answer referenced and never declared (`undeclared_features.py`). Locates only; the first pass's diameter wins. `0` disables. |
| `FACTORY_LOCATE_UNDECLARED_MAX` | `12` | Past this many dropped features it is a different reading of the sheet, not a patch-up — no question is asked. |
| `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` | `0.2` | A doc-lane page that looped at t=0 is re-read ONCE off greedy (`0` restores discard-and-continue). The greedy default for every clean page is untouched. |
| `FACTORY_FAMILY_FROM_VISION` | **`off`** | What a LOOK may do to the shape family the OCR TEXT inferred. `off` records the disagreement and changes nothing · `fill` lets a look answer only where the text says `UNKNOWN` · `on` lets it win any disagreement. Load-bearing: Pipeline A branches on the family, so a shaft is a revolve and a plate an extrude. |
| `FACTORY_PARTS_DRAWN_VETO` | **`0`** | Whether the model's `parts_drawn` may VETO an ink split. **Off**: the corpus splits exactly one page in eighteen, so ink false-positives are rare and the veto risks undoing a measured win (KS-452). The disagreement is recorded either way, in `source_pages.parts_disagreement` and per page as `page_report.pages[].parts_drawn`. Downward only — it can never invent a part. |
| `FACTORY_PAGE_TRIAGE` | `1` | One Qwen look per page — `{kind, parts_drawn, has_dimensions}` — so a page whose OCR text cannot classify it is still classified (`vision/page_triage.py`). **Upgrade-only**: promotes a page to `drawing`, never demotes one the text already read as a drawing. Fail-soft to `None`. `0` disables. |
| `FACTORY_CAD_J_REPAIR` | `1` | OCR-grounded IR repair (`cad_j_repair.py`) |
| `FACTORY_QA_REQUIRED` | `1` | QA re-verify pass required |
| `FACTORY_VISION_THINKING` | `0` | Disable VLM thinking (llama.cpp workaround) |
| `FACTORY_VISION_CACHE_PROMPT` | `0` | Disable KV prompt cache (Gemma iSWA crash workaround) |
| `FACTORY_TROCR_MIN_PASS` | `0.10` | TrOCR val gate in `run_sketch_eval.py` |
| `FACTORY_SAMPLES_DIR` | `eval/corpus/handwritten-sketch` | Verified sample corpus served by `/samples` |

## GPU needs

The API process, the kernel, and the render/compile sidecars are **CPU-only**. GPU is consumed by
the remote endpoints the API calls:

- Extract worker: **Qwen3.5-9B vision** on `:8009` / factory-vlm (auto-warmed; may be cold).
- QA genius: **Gemma 4 26B-A4B QAT + mmproj, ~28 GB VRAM**, must already be warm;
  Factory never cold-starts it. Dev stand-in `gemma3:12b` (~10 GB) is an escape hatch.
- Mesh (TRELLIS.2-4B) needs **~22 GB+ free VRAM** and is mutually exclusive with the genius LLM —
  leave `FACTORY_MESH_URL` unset unless the GPU is free.

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/factory/api/main.py` | The service: JobRecord, endpoints, finalize orchestration, tenant wall |
| `projects/shinrai/factory/api/samples.py` | Verified corpus sample loader (`FACTORY_SAMPLES_DIR`) |
| `projects/shinrai/factory/api/Dockerfile` | Container image (:8420) |
| `projects/shinrai/factory/api/pyproject.toml` | uv project; `factory-kernel` editable dep |
| `projects/shinrai/factory/deploy/docker-compose.yml` | Local/WS stack: render + api + frontend |

## Failure modes & debugging

- The pipeline logs `[factory] job=...` lines to stdout; start there.
- Fail-closed: uncertain geometry → `needs_clarify` (HTTP 422 on finalize) with bilingual clarify
  codes — never a wrong solid. `quote_ready` requires status `ready`, zero critical verify codes,
  no review notes, **and** all four artifacts (`scad`+`stl`+`step`+`dxf`) present
  (`_finalize_readiness`).
- Inspect per-job state directly: `cat $FACTORY_DATA_DIR/<id>/job.json`.
- Sidecar down → binary artifact endpoints return `502`; `GET /health` reports
  `active_jobs` / `failed_jobs_24h` / `review_required_jobs` counts.

## Future improvements / known gaps

- `deploy/docker-compose.yml` omits the compile + mesh sidecars; full wiring lives in the
  product-level compose referenced from the README.

!!! warning "TODO – requires architectural clarification"
    Port **8422** is double-assigned: the frontend dev container in `deploy/docker-compose.yml`
    publishes `8422:8422` while `FACTORY_COMPILE_URL` also defaults to `:8422`. Prod uses
    different hosts, but a single-box local deploy could collide. Verify the actual deploy
    topology before co-hosting. See [services/compile](compile.md).

!!! warning "TODO – requires architectural clarification"
    The `/factory/sketch` cockpit frontend is referenced (compose build context `../frontend`) but
    its source is not under the factory tree; ownership and deploy path need confirmation.

## Related

- [architecture/factory](../architecture/factory.md) — subsystem map and trust model
- [api/factory](../api/factory.md) — full endpoint reference
- [pipelines/factory](../pipelines/factory.md) — end-to-end data flow
- [services/render](render.md) · [services/compile](compile.md) — the CAD sidecars
- [services/ingest](ingest.md) — the OCR dependency (:8209)
- [evaluation/benchmarks](../evaluation/benchmarks.md) — how this pipeline is scored
