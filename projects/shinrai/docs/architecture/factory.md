---
title: Factory — Drawing→CAD SKU
tags:
  - factory
  - architecture
  - cad
  - vision
---

# Factory — Drawing→CAD SKU

FACTORY is the third SHINRAI product SKU (alongside `corporate` and `education`). It converts a dimensioned engineering or hand drawing (PNG/JPG/WEBP or multi-page PDF) into a set of **validated** CAD artifacts — STEP (B-Rep), STL, DXF, OpenSCAD, bilingual spec text and a tolerance report — for manufacturing quoting. It runs 100% on-prem with no cloud egress, and its governing rule is **"needs_clarify over wrong CAD"**: when geometry is uncertain the pipeline stops and asks a human rather than emit a misleading solid.

Root: `projects/shinrai/factory/`. Producer: SHRISTYVERSE G.K (JAPAN).

Live 18-step map: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md). Extract worker = Qwen3.5-9B (`:8009`) on **every** drawing. Gemma 26B (`:8003`) is look-only QA. There is no skip-score (`FACTORY_PIPELINE_A_MIN_CONF` / `pipeline_a_confidence` do not exist).

## Purpose & responsibilities

- **Input** — an uploaded sketch/drawing (handwritten or printed), optionally a multi-page PDF that is split to per-page PNGs.
- **Output** — a canonical `SketchIR` JSON plus `model.step` (AP242/AP214 B-Rep), `model.stl`, `preview.png`, `profile.dxf` (2D laser/CAM), `model.scad`, `build.py` (CadQuery), bilingual (JA/EN) spec text, a tolerance report, and a `quote_ready` readiness flag.
- **Trust invariant** — four owners, one boundary:

!!! info "The trust invariant"
    **OCR owns printed numbers** (φ, `t=`, `n-φ`, W×H) — `merge_sketch_ir` lets OCR overwrite a model's readings.
    **Ink owns position** (outline, mm/px, drawn-hole centres).
    **Models propose topology** (Qwen3.5-9B JSON-schema) — never the authoritative millimetres.
    **The kernel fails closed** — it is fully deterministic (no LLM), validates the IR, and routes any uncertainty to `needs_clarify` rather than guessing.
    `SketchIR` is the boundary between the AI stage and the deterministic stage; `verify.py` is the final authority.

## Architecture

The API service orchestrates one vision/kernel core and three (optionally four) CPU/GPU sidecars. Each artifact backend is process-isolated so a GPL tool (OpenSCAD) and a heavy GPU model (TRELLIS) never contaminate the core.

```mermaid
graph TD
  UP[Upload PNG/JPG/PDF] --> API["api/main.py<br/>FACTORY API :8420"]
  API --> ING["ingest / OCR sidecar :8209<br/>PaddleOCR-jpn"]
  API --> VIS["vision/<br/>Pipeline A + VLM orchestration"]
  VIS --> KRN["kernel/factory_kernel/<br/>deterministic core (no LLM)"]
  KRN --> RND["render sidecar :8421<br/>OpenSCAD + xvfb → STL + PNG"]
  KRN --> CMP["compile sidecar :8422<br/>CadQuery/OCCT → STEP + DXF"]
  KRN -.optional.-> MSH["mesh sidecar<br/>TRELLIS.2 → GLB"]
  VIS --> GEN["Qwen3.5-9B extract :8009<br/>Gemma 26B QA :8003"]
  API --> JOB["JobRecord → job.json<br/>readiness draft/review/quote_ready"]
```

Full data flow is on the pipeline page: [../pipelines/factory.md](../pipelines/factory.md).

## Public API

`api/main.py` (~1340 lines, FastAPI "FACTORY API" v0.1.0) owns the `JobRecord` lifecycle, artifact orchestration, the tenant IDOR wall and readiness.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Status, sidecar URLs, job counts |
| `POST` | `/jobs` | Upload sketch (multipart) → `202`, async pipeline |
| `POST` | `/jobs/from-ir` | Create job from a `SketchIR` dict (idempotency key) |
| `GET` | `/jobs/{id}` | Full `JobRecord` state |
| `PATCH` | `/jobs/{id}/ir` | Operator submits corrected IR → re-verify/emit/render |
| `POST` | `/jobs/{id}/instruct` | Sketch copilot: NL instruction → classified IR patch |
| `GET`/`POST` | `/jobs/{id}/parts`, `/select-part`, `/split` | Multi-part sheet handling |
| `GET` | `/jobs/{id}/ir`,`/scad`,`/cadquery` | Text artifacts |
| `GET` | `/jobs/{id}/source`,`/preview`,`/stl`,`/step`,`/dxf`,`/mesh` | Binary artifacts (proxied from sidecars, cached) |
| `GET`/`POST` | `/samples`, `/samples/{id}/image`, `/samples/{id}/job` | Verified-corpus samples |

## Subsystem map

| Subsystem | Path | Role |
| --- | --- | --- |
| API | `factory/api/` | FastAPI job pipeline (:8420), JobRecord lifecycle, tenant wall |
| Kernel | `factory/kernel/factory_kernel/` | Deterministic core: `SketchIR`, resolve, 3 emitters, verify, clarify policy |
| Vision | `factory/vision/` | Pipeline A + ink holes + page catalog; Qwen9B fallback; 26B look-only QA |
| Render | `factory/render/` | OpenSCAD GPL sidecar (:8421) → STL + PNG |
| Compile | `factory/compile/` | CadQuery/OCCT sidecar (:8422) → STEP + DXF |
| Mesh | `factory/mesh/` | TRELLIS.2 image→GLB sidecar (optional, GPU-gated) |
| Adapters | `factory/adapters/` | Thin sidecar clients (`compile_verify`, `mesh_preview`) |
| Eval | `factory/eval/` | Benchmarks + corpora (`factory_bench.py`, `run_sketch_eval.py`) |

Deep dives: [vision.md](vision.md) (extraction) and [cad.md](cad.md) (emit).

## State machines

Two orthogonal axes are tracked on every `JobRecord`. `JobStatus` (`api/main.py:84`) is the processing lifecycle; `JobReadiness` (`api/main.py:94`) is the quoting-grade axis.

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> extracting
  extracting --> needs_clarify: uncertain geometry (422)
  extracting --> emitting: verify.ok
  needs_clarify --> emitting: operator PATCH /ir
  emitting --> rendering
  rendering --> ready
  extracting --> failed: exception (400)
  emitting --> failed
  rendering --> failed
```

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> review_required: soft clarify / review notes
  draft --> quote_ready: status=ready AND no critical codes AND all artifacts
  review_required --> quote_ready: operator resolves + re-finalize
  quote_ready --> review_required: new clarify on re-edit
```

!!! note "quote_ready gate"
    `_finalize_readiness` sets `quote_ready` **only** when `status=ready`, there are no critical (HARD) verify codes, no outstanding review notes, and **all** artifacts (`scad` + `stl` + `step` + `dxf`) are present. Any missing artifact or HARD code holds the job at `review_required`.

## Tenant IDOR wall

Every job is bound to the `X-Shinrai-Tenant` header at creation. Reads and mutations must present the same tenant or the API returns **`404`** (not `403` — existence is not leaked). Job ids are `uuid4` hex, regex-guarded against path traversal, and jobs persist under `FACTORY_DATA_DIR/<id>/`. Because `BackgroundTasks` are process-local, on restart `_fail_orphaned_jobs()` marks any in-flight job `failed`.

## Configuration

| Env var | Default | Role |
| --- | --- | --- |
| `FACTORY_DATA_DIR` | `/tmp/factory-jobs` | Per-job persistence root |
| `FACTORY_RENDER_URL` | :8421 | OpenSCAD render sidecar |
| `FACTORY_COMPILE_URL` | :8422 | CadQuery/STEP compile sidecar |
| `FACTORY_COMPILE_ENABLED` | — | Toggle STEP compile |
| `FACTORY_INGEST_URL` | :8209 | PaddleOCR ingest sidecar |
| `FACTORY_GENIUS_URL` | :8003 | Vision genius (Gemma 4 26B) |
| `FACTORY_VISION_MODEL` | `gemma-4-26b` | Production vision model |
| `FACTORY_VISION_BACKEND` | `gemma` | VLM backend selector |
| `FACTORY_MESH_URL` | unset | TRELLIS mesh sidecar (off unless set) |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `pipeline_a` \| `fugu_legacy` \| `vlm_first` |
| `FACTORY_EUD` | `0` | Enable understand-first EUD path |
| `FACTORY_MAX_UPLOAD` | 10 MB | Upload cap |
| `FACTORY_PIPELINE_TIMEOUT` | `1800` | Pipeline wall-clock (s) |
| `FACTORY_QA_REQUIRED` | `1` | Require QA re-verify |
| `FACTORY_CAD_J_REPAIR` | `1` | OCR-grounded IR repair |

Ports: API 8420, render 8421, compile 8422, ingest/OCR 8209, eng-OCR 8829, genius 8003. See [deployment.md](deployment.md).

## Key files

| Path | Role |
| --- | --- |
| `factory/api/main.py` | JobRecord lifecycle, endpoints, readiness, tenant wall |
| `factory/kernel/factory_kernel/ir.py` | `SketchIR` + `parse_sketch_ir` (fail-closed gate) |
| `factory/kernel/factory_kernel/verify.py` | `verify_sketch_ir` part-family topology gate |
| `factory/kernel/factory_kernel/clarify_policy.py` | SOFT vs HARD clarify classification |
| `factory/vision/factory_pipeline.py` | `run_factory_fugu_pipeline` master orchestrator |
| `factory/vision/pipeline_a.py` | Deterministic Pipeline A (candidate IR; Qwen always looks) |
| `factory/vision/eud.py` | `EngineeringUnderstandingDocument` (rich lenient IR) |

## Extension points

- **New geometry** — add an `Op`/`Feature`/`Entity` union member in `ir.py` and a branch in each of the three `emit_*.py` emitters.
- **New clarify code** — add it to the SOFT or HARD set in `clarify_policy.py` (unknown codes default to HARD).
- **New VLM backend** — register in `factory_model_policy.py`, add `extract_sketch_*.py`, wire `resolve_vision_url`.
- **New eval case** — drop a golden IR JSON + PNG into `eval/corpus`.

## Failure modes & debugging

- **Fail-closed everywhere** — uncertain geometry → `needs_clarify` (HTTP 422) with bilingual clarify codes, never a wrong solid.
- **Classic bugs guarded in code** — "plate-extrude cube" (`sanitize_plate_extrude`), L-profile paper-thin extrude (`_normalize_l_profile_extrude_depth`), EUD null-field collapse (`_tolerate_nulls`).
- **Debugging** — pipeline emits `[factory] job=...` log lines; kernel tests `cd kernel && uv run pytest -q`; per-job artifacts under `FACTORY_DATA_DIR/<id>/` (`job.json`, `ir.json`, `model.scad`, `build.py`, `profile.dxf`, `model.stl`, `model.step`, `preview.png`).

## Future improvements / known gaps

From recon §7/§8 and `docs/EUD-PIPELINE.md`:

- Hole detection is OCR-dependent: `hole_count` scores 0% and `primary_op` ~10% image-only; hole under-counting persists on multi-hole plates.
- Rotated real-world OCR crops recall ~14% (TrOCR-engineering; gate `FACTORY_TROCR_MIN_PASS`).
- `sources_used.backend` mislabels the `gemma3:12b` dev stand-in as `gemma26b`.
- EUD tier eval **with OCR** not yet measured.

!!! warning "TODO – requires architectural clarification"
    Port **8422 is double-assigned**: `deploy/docker-compose.yml`/`ARCHITECTURE.md` map it to the frontend dev server, while `FACTORY_COMPILE_URL` defaults to the compile sidecar on :8422. Prod uses separate hosts, but a single-box local deploy could collide. Verify the actual deployment.

!!! warning "TODO – requires architectural clarification"
    `deploy/docker-compose.yml` omits the compile + mesh sidecars (only render + api + frontend). Full wiring lives in `deploy/product/docker-compose.yml`, which is referenced but not present in this tree.

## Related

- [vision.md](vision.md) — extraction subsystem
- [cad.md](cad.md) — CAD emit subsystem
- [../pipelines/factory.md](../pipelines/factory.md) — end-to-end data flow
- [../pipelines/vision.md](../pipelines/vision.md) · [../pipelines/cad.md](../pipelines/cad.md)
- [deployment.md](deployment.md) · [../glossary.md](../glossary.md)
