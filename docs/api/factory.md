---
title: Factory API reference
tags:
  - factory
  - api
  - jobs
---

# Factory API reference

Endpoint reference for the FACTORY job API (`projects/shinrai/factory/api/main.py`, FastAPI
`FACTORY API` v0.1.0, port **8420**). Operations view:
[services/factory](../services/factory.md); design: [architecture/factory](../architecture/factory.md);
data flow: [pipelines/factory](../pipelines/factory.md);
**18-step live map:** [FACTORY-END-TO-END-PIPELINE](../factory/FACTORY-END-TO-END-PIPELINE.md).

**Common headers**

| Header | Meaning |
|---|---|
| `X-Shinrai-Tenant` | Owning tenant, bound by Core BE from the verified principal (default `factory-local`). Mismatch on any job read/mutation → **404** (never 403 — existence is not revealed). |
| `X-Shinrai-Product` | Product SKU, default `factory`. |
| `X-Idempotency-Key` | Optional (≤128 chars) nonce for mutations; otherwise the SHA-256 of the canonical JSON payload is used. |

Job ids are server-minted `uuid4` hex and validated against `^[0-9a-f]{32}$` — anything else is
`400 invalid job id`.

## Job lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: POST /jobs → 202
    pending --> extracting: background pipeline starts
    extracting --> needs_clarify: fail-closed (clarify codes)
    extracting --> emitting: SketchIR verified
    emitting --> rendering: scad+cadquery pass compile_verify
    rendering --> ready: STL/PNG + STEP/DXF done
    needs_clarify --> emitting: PATCH /jobs/id/ir · POST /jobs/id/instruct
    ready --> emitting: operator mutation (re-finalize)
    pending --> failed
    extracting --> failed
    emitting --> failed
    rendering --> failed
```

!!! note "Readiness is a second axis"
    `readiness` (`draft` / `review_required` / `quote_ready`) is separate from `status`.
    `quote_ready` requires `status=ready`, zero quote-critical verify codes, no review notes, and
    all four artifacts (`scad`+`stl`+`step`+`dxf`) present.

---

## Health & samples

### `GET /health`

Liveness plus operational counters. **200**:

```json
{
  "status": "ok", "mesh_enabled": false, "mesh_url": "",
  "genius_url": "http://127.0.0.1:8003/v1",
  "compile_url": "http://127.0.0.1:8422", "compile_enabled": true,
  "samples_available": 14, "active_jobs": 0,
  "failed_jobs_24h": 0, "review_required_jobs": 0
}
```

```bash
curl -s http://127.0.0.1:8420/health
```

### `GET /samples`

Lists the verified demo samples from the eval corpus (`FACTORY_SAMPLES_DIR`; every entry has a
ground-truth SketchIR that parses). **200** with the samples payload.

```bash
curl -s http://127.0.0.1:8420/samples
```

### `GET /samples/{sample_id}/image`

The sample's sketch PNG. Sample ids match `^[a-z0-9_]+$`. **200** `image/png` · **400** invalid id ·
**404** unknown sample.

```bash
curl -o sample.png http://127.0.0.1:8420/samples/ja_plate_t10/image
```

### `POST /samples/{sample_id}/job`

Creates a job **from the sample's ground-truth IR** and finalizes it synchronously (parse → verify
→ emit → render → compile). Deterministic demo path — no VLM. **200** finalized JobRecord ·
**422** `needs_clarify` · **400** finalize failed / invalid id · **404** unknown sample.

```bash
curl -s -X POST http://127.0.0.1:8420/samples/ja_plate_t10/job \
  -H 'X-Shinrai-Tenant: acme'
```

---

## Job creation

### `POST /jobs` — upload a drawing

Multipart upload (`file`: PNG/JPG/WEBP/PDF). Returns **202 immediately** with the pending
JobRecord; the extraction pipeline (`_run_upload_pipeline` →
`run_factory_fugu_pipeline`) runs as a process-local background task. Poll `GET /jobs/{id}`.

| Aspect | Value |
|---|---|
| Request | `multipart/form-data`, field `file` |
| Headers | `X-Shinrai-Tenant`, `X-Shinrai-Product` |
| 202 | JobRecord, `status: "extracting"` |
| 413 | upload larger than `FACTORY_MAX_UPLOAD` (10 MB default); job persisted as `failed` |

```bash
curl -s -X POST http://127.0.0.1:8420/jobs \
  -H 'X-Shinrai-Tenant: acme' -H 'X-Shinrai-Product: factory' \
  -F 'file=@drawing.pdf'
# → 202 {"id":"<32-hex>","status":"extracting",...}
```

### `POST /jobs/from-ir` — create from a SketchIR dict

Creates a job whose body **is** the SketchIR (no vision), then finalizes asynchronously under the
mutation protocol below. Used by the eval `api` gate and operator tooling.

| Aspect | Value |
|---|---|
| Request | JSON body = SketchIR dict |
| Headers | `X-Shinrai-Tenant`, optional `X-Idempotency-Key` |
| 202 | mutation accepted, `status: "emitting"` (or still running on replay) |
| 200 | idempotent replay of a completed mutation (same nonce) |
| 409 | a different mutation is already running on this job |

```bash
curl -s -X POST http://127.0.0.1:8420/jobs/from-ir \
  -H 'Content-Type: application/json' -H 'X-Shinrai-Tenant: acme' \
  -H 'X-Idempotency-Key: quote-4711' \
  -d '{"units":"mm","entities":[{"kind":"rect","id":"e1","corner":[0,0],"width":40,"height":30}],"ops":[{"kind":"extrude","profile":"e1","height":10}]}'
```

!!! info "Mutation protocol (shared by from-ir / PATCH ir / instruct)"
    The nonce is `X-Idempotency-Key` if supplied (≤128 chars), else SHA-256 of the canonical JSON
    payload. Same nonce → replay (202 while running, 200 when done). Different nonce while one is
    running → 409. The finalize itself runs in the background and flips
    `mutation_state` to `completed`/`failed`.

---

## Job state & mutation

### `GET /jobs/{job_id}`

Full JobRecord: `status`, `readiness`, `quote_ready`, `ir`, `errors`, `clarify[]` (bilingual
codes), `verify_report`, `tolerance`, `spec_text`, `artifact_state`, `part_catalog`,
`doc_lane/doc_pages/doc_chars`, mutation fields. **200** · **400** invalid id · **404** unknown or
tenant mismatch.

```bash
curl -s http://127.0.0.1:8420/jobs/$JOB -H 'X-Shinrai-Tenant: acme'
```

### `PATCH /jobs/{job_id}/ir` — operator correction

Submit a corrected SketchIR after `needs_clarify` (or to amend a ready job). Accepted
immediately; re-verify → re-emit → re-render happens in the background. Status codes follow the
mutation protocol: **202** accepted / **200** replay / **409** concurrent mutation, plus
**400/404** id/tenant failures.

```bash
curl -s -X PATCH http://127.0.0.1:8420/jobs/$JOB/ir \
  -H 'Content-Type: application/json' -H 'X-Shinrai-Tenant: acme' \
  -H 'X-Idempotency-Key: fix-thickness-1' \
  -d @corrected-ir.json
```

### `POST /jobs/{job_id}/instruct` — sketch copilot

Natural-language instruction → `plan_instruction()` (`kernel/factory_kernel/instruct.py`)
classifies it as a source correction vs an operator addition and produces an IR patch.

| Aspect | Value |
|---|---|
| Request | `{"instruction": str (1–2000), "locale": "en"\|"ja", "confirm": bool}` |
| 202 | plan applied — patched IR enters the mutation protocol |
| 409 | job has no IR yet, **or** plan status `confirm_required` (re-send with `"confirm": true`) |
| 422 | plan rejected (instruction cannot be applied safely) |

```bash
curl -s -X POST http://127.0.0.1:8420/jobs/$JOB/instruct \
  -H 'Content-Type: application/json' -H 'X-Shinrai-Tenant: acme' \
  -d '{"instruction": "穴径を6mmに変更", "locale": "ja", "confirm": false}'
```

---

## Multi-part sheets

### `GET /jobs/{job_id}/parts`

**200** `{job_id, parts: [...], selected_part_id}` — the labeled part catalog detected on a
multi-part sheet.

### `POST /jobs/{job_id}/select-part`

Body `{"part_id": str}`. Re-runs extraction scoped to that part's OCR section; resets artifacts
and readiness to `draft`. **202** JobRecord (`status: extracting`) · **422** `part_id` not in the
catalog.

### `POST /jobs/{job_id}/split`

Fans out **one tenant-scoped child job per labeled part**, copying the source file into each child
dir (`parent_job_id` links back). **202** `{parent_job_id, jobs: [...]}` · **422** fewer than 2
parts · **409** source file unavailable.

```bash
curl -s -X POST http://127.0.0.1:8420/jobs/$JOB/split -H 'X-Shinrai-Tenant: acme'
```

---

## Text artifacts

All three: **200** on success · **404** not ready · **400/404** id/tenant failures.

| Method/Path | Returns |
|---|---|
| `GET /jobs/{id}/ir` | `application/json` — canonical SketchIR |
| `GET /jobs/{id}/scad` | `text/plain` — deterministic OpenSCAD (`model.scad` fallback on disk) |
| `GET /jobs/{id}/cadquery` | `text/plain` — generated CadQuery script (`build.py` fallback on disk) |

```bash
curl -s http://127.0.0.1:8420/jobs/$JOB/ir   -H 'X-Shinrai-Tenant: acme'
curl -s http://127.0.0.1:8420/jobs/$JOB/scad -H 'X-Shinrai-Tenant: acme'
```

---

## Binary artifacts (proxied + cached)

Preview/STL are fetched from the [render sidecar](../services/render.md) and STEP/DXF from the
[compile sidecar](../services/compile.md) **once**, then cached into the job dir and served locally
thereafter.

| Method/Path | Media type | Codes |
|---|---|---|
| `GET /jobs/{id}/source` | `image/png` or `application/pdf` — the uploaded original (first page image when a PDF was split) | 200 · 404 |
| `GET /jobs/{id}/preview` | `image/png` (cached `preview.png`) | 200 · 404 not ready · **502** render sidecar failed |
| `GET /jobs/{id}/stl` | `model/stl` (cached `model.stl`) | 200 · 404 · **502** render sidecar failed |
| `GET /jobs/{id}/step` | `application/step` (cached `model.step`) | 200 · 404 · **502** compile sidecar failed |
| `GET /jobs/{id}/dxf` | `application/dxf` (cached `profile.dxf`) | 200 · 404 (sidecar miss degrades to 404, not 502) |
| `GET /jobs/{id}/mesh` | `model/gltf-binary` (`preview_mesh.glb`, only if mesh sidecar enabled) | 200 · 404 |

```bash
curl -o model.step  http://127.0.0.1:8420/jobs/$JOB/step    -H 'X-Shinrai-Tenant: acme'
curl -o profile.dxf http://127.0.0.1:8420/jobs/$JOB/dxf     -H 'X-Shinrai-Tenant: acme'
curl -o preview.png http://127.0.0.1:8420/jobs/$JOB/preview -H 'X-Shinrai-Tenant: acme'
```

!!! tip "Typical operator loop"
    `POST /jobs` → poll `GET /jobs/{id}` → on `needs_clarify` inspect `clarify[]` → fix via
    `PATCH /jobs/{id}/ir` or `/instruct` → when `quote_ready`, pull `/step`, `/dxf`, `/preview`.
    A worked request→response example lives in [pipelines/factory](../pipelines/factory.md#example).

## Related

- [services/factory](../services/factory.md) — running the service, env vars, persistence
- [architecture/factory](../architecture/factory.md) — trust model, subsystems
- [pipelines/factory](../pipelines/factory.md) · [pipelines/cad](../pipelines/cad.md) — stage-by-stage flow
- [evaluation/benchmarks](../evaluation/benchmarks.md) — the `api` eval gate exercises `/jobs/from-ir`
