---
title: Compile sidecar (CadQuery/OCCT) — operations
tags:
  - factory
  - compile
  - cadquery
  - step
---

# Compile sidecar (CadQuery/OCCT) — operations

Operational guide for the FACTORY compile sidecar (`:8422`,
`projects/shinrai/factory/compile/server.py`) — a FastAPI wrapper that executes the kernel's
generated **CadQuery** script on OpenCASCADE (OCCT) to produce the manufacturing-grade **STEP
B-Rep**, plus DXF and geometry metrics. Design context: [architecture/cad](../architecture/cad.md);
data flow: [pipelines/cad](../pipelines/cad.md); caller: [services/factory](factory.md).

## Purpose & responsibilities

The render sidecar gives visual truth (PNG/STL); this sidecar gives **exchange-format truth**: an
ISO-10303-21 STEP file a customer's CAD/CAM can open. It executes untrusted-shaped but
kernel-generated Python (`build.py` from `kernel/factory_kernel/emit_cadquery.py`) in a
subprocess with a hard timeout, then reports which artifacts materialized.

## Architecture

```mermaid
sequenceDiagram
    participant API as Factory API :8420
    participant C as Compile sidecar :8422
    participant PY as python3 build.py (CadQuery→OCCT)

    API->>C: POST /compile {cadquery, dxf?}
    C->>C: write build.py (+ pre-write profile.dxf if supplied)
    C->>PY: subprocess, env OUT_STEP/OUT_DXF/OUT_METRICS,<br/>cwd=job dir, timeout FACTORY_COMPILE_TIMEOUT
    PY-->>C: model.step (AP242 via cq.exporters, fallback AP214)<br/>+ optional profile.dxf + metrics.json
    C-->>API: {job_id, step_ok, dxf_ok, ap242, geometry_metrics, stderr}
    API->>C: GET /step/{job_id} · GET /dxf/{job_id}
```

The generated script exports STEP through `cq.exporters` with `schema='AP242'` and falls back to
plain STEP (AP214) if the AP242 export path fails — confirmed real ~20 KB ISO-10303-21 output.
The sidecar sniffs the first 4 KB of the produced file and reports `ap242: true/false`.

!!! note "Two DXF sources, one file"
    The request may carry the kernel's hand-rolled DXF (`emit_dxf.py`, ASCII R12, layers
    PROFILE/HOLES/BEND, computed bend-allowance flat pattern). The sidecar pre-writes it to
    `profile.dxf`; the executed CadQuery script can then overwrite that same path via `OUT_DXF`
    with the OCCT `>Z`-face DXF. Whatever is on disk after the run — the compile-side DXF when the
    script produced one — is what `/dxf/{id}` serves.

## Public API

| Method | Path | Request | Response |
|---|---|---|---|
| `GET` | `/health` | — | `{"status": "ok"}` |
| `POST` | `/compile` | `{cadquery: str (min 1), dxf: str\|null}` | `200 {job_id, step_path, dxf_path\|null, step_ok, dxf_ok, ap242, geometry_metrics, stderr}` · `422` timeout or STEP missing (detail = script stderr/stdout, first 2000 chars) |
| `GET` | `/step/{job_id}` | — | `200 application/step` (`model.step`) · `404` |
| `GET` | `/dxf/{job_id}` | — | `200 application/dxf` (`profile.dxf`) · `404` |

Success is defined by artifact size, not exit code: `step_ok` requires `model.step` > 64 bytes;
`dxf_ok` requires `profile.dxf` > 32 bytes. `geometry_metrics` is the parsed `metrics.json` the
script wrote via `OUT_METRICS` (volume/bounds used by the tolerance report), `stderr` is a
500-char tail for diagnostics.

```bash
curl -s http://127.0.0.1:8422/compile \
  -H 'Content-Type: application/json' \
  -d '{"cadquery": "<generated build.py source>"}'
# → {"job_id":"<hex>","step_ok":true,"ap242":true,...}
curl -o model.step http://127.0.0.1:8422/step/<hex>
```

## How to run

```bash
# from projects/shinrai/factory/compile — needs cadquery==2.4.0 installed
uvicorn server:app --host 0.0.0.0 --port 8422
```

`compile/Dockerfile` (`python:3.12-slim-bookworm`) apt-installs the OCCT runtime libs (`libgl1`,
`libglib2.0-0`, `libgomp1`) and pins `numpy>=1.26,<2`, `cadquery==2.4.0`, `fastapi==0.115.12`,
`uvicorn[standard]==0.34.0`, `pydantic==2.12.5`. It sets `FACTORY_COMPILE_DIR=/tmp/factory-compile`
(declared `VOLUME`) and `FACTORY_COMPILE_TIMEOUT=180`.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `FACTORY_COMPILE_DIR` | `/tmp/factory-compile` | Per-compile artifact root (`<job_id>/build.py`, `model.step`, `profile.dxf`, `metrics.json`) |
| `FACTORY_COMPILE_TIMEOUT` | `180` (s) | `build.py` subprocess budget → `422 "cadquery compile timeout"` |

On the API side, `FACTORY_COMPILE_URL` (default `http://127.0.0.1:8422`) points here and
`FACTORY_COMPILE_ENABLED=0` turns the STEP/DXF lane off entirely. **CPU-only** — OCCT B-Rep
construction uses no GPU.

!!! warning "TODO – requires architectural clarification"
    Port **8422 is double-assigned**: `deploy/docker-compose.yml` maps the *frontend* dev
    container to `8422:8422`, while `FACTORY_COMPILE_URL` defaults to `:8422` for this sidecar
    (and `api/Dockerfile` targets `factory-compile:8422`). Production separates these by host, but
    a single-box local deploy running both the compose frontend and a local compile sidecar will
    collide. The intended canonical port split needs to be confirmed against the product-level
    compose (`deploy/product/docker-compose.yml`, not in this tree).

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/factory/compile/server.py` | The whole sidecar: `/compile`, `/step`, `/dxf`, `/health` |
| `projects/shinrai/factory/compile/Dockerfile` | OCCT/CadQuery image (:8422) |
| `projects/shinrai/factory/kernel/factory_kernel/emit_cadquery.py` | Emits the `build.py` this sidecar executes (STEP AP242 → AP214 fallback, DXF face, metrics.json) |
| `projects/shinrai/factory/kernel/factory_kernel/emit_dxf.py` | Kernel-side ASCII DXF R12 emitter (request `dxf` field) |

## Failure modes & debugging

- `422 cadquery compile timeout` — script exceeded `FACTORY_COMPILE_TIMEOUT`; check for
  pathological geometry (huge fillets/lofts).
- `422` with script stderr — CadQuery/OCCT construction failed; the exact `build.py` is preserved
  under `FACTORY_COMPILE_DIR/<job_id>/` and can be re-run by hand with `OUT_STEP=... python3 build.py`.
- A successful run with `dxf_ok: false` is normal for non-sheet parts — the Factory API falls back
  to the kernel DXF already cached in the job dir.
- Both `scad` and `cadquery` sources must pass `adapters/compile_verify.py` (sandboxed
  `ast.parse` syntax check) **before** the API ever calls this sidecar.

## Related

- [services/factory](factory.md) — orchestration, `FACTORY_COMPILE_ENABLED`, artifact caching
- [services/render](render.md) — the sibling OpenSCAD sidecar (STL/PNG)
- [pipelines/cad](../pipelines/cad.md) — how one SketchIR feeds all three emitters
- [api/factory](../api/factory.md) — `/jobs/{id}/step` and `/jobs/{id}/dxf` proxying
- ADR: [OpenSCAD CAD emit](../adr/0003-openscad-cad-emit.md)
