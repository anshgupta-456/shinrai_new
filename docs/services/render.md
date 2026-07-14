---
title: Render sidecar (OpenSCAD) — operations
tags:
  - factory
  - render
  - openscad
  - service
---

# Render sidecar (OpenSCAD) — operations

Operational guide for the FACTORY render sidecar (`:8421`,
`projects/shinrai/factory/render/server.py`) — a minimal FastAPI wrapper around headless
**OpenSCAD** that turns the kernel's deterministic `.scad` into a preview PNG and an STL. For where
this sits in the pipeline see [pipelines/cad](../pipelines/cad.md) and
[architecture/cad](../architecture/cad.md); the caller is the
[Factory API service](factory.md).

## Purpose & responsibilities

One job: `POST /render` with OpenSCAD source, get back a `job_id` plus rendered artifacts on disk,
fetchable via `GET /preview/{id}` and `GET /stl/{id}`. It holds no job state beyond the artifact
files, knows nothing about SketchIR, and never calls any other service.

!!! info "Why a separate process — GPL isolation"
    OpenSCAD is **GPL-licensed**. Keeping it behind an HTTP boundary in its own container
    (`render/Dockerfile`) isolates the GPL tool from the proprietary kernel and API code — the
    only coupling is `.scad` text in, PNG/STL bytes out. This is the same sidecar-isolation
    pattern used for the other native engines in the platform.

## Architecture

```mermaid
sequenceDiagram
    participant API as Factory API :8420
    participant R as Render sidecar :8421
    participant OS as xvfb-run -a openscad

    API->>R: POST /render {scad, include_stl, camera}
    R->>OS: -o preview.png --export-format png<br/>--viewall --autocenter --colorscheme=DeepOcean<br/>--imgsize=800,600 --camera=...
    OS-->>R: preview.png (or non-zero exit → 422)
    opt include_stl
        R->>OS: -o model.stl --export-format binstl
        OS-->>R: model.stl (failure → stl_path null, PNG still returned)
    end
    R-->>API: {job_id, preview_path, stl_path}
    API->>R: GET /preview/{job_id} · GET /stl/{job_id}
```

OpenSCAD's PNG preview needs an X display, so every invocation is wrapped in `xvfb-run -a` for
headless GLX. Each render gets a fresh `uuid4` hex job dir under `FACTORY_RENDER_DIR`.

## Public API

| Method | Path | Request | Response |
|---|---|---|---|
| `GET` | `/health` | — | `{"status": "ok"}` |
| `POST` | `/render` | `{scad: str (min 1), include_stl: bool = false, camera: str = "0,0,0,62,0,38,520"}` | `200 {job_id, preview_path, stl_path\|null}` · `422` with OpenSCAD stderr on render failure |
| `GET` | `/preview/{job_id}` | — | `200 image/png` · `404` |
| `GET` | `/stl/{job_id}` | — | `200 model/stl` (`model.stl`) · `404` |

```bash
curl -s http://127.0.0.1:8421/render \
  -H 'Content-Type: application/json' \
  -d '{"scad": "cube([40,30,10]);", "include_stl": true}'
# → {"job_id":"<hex>","preview_path":".../preview.png","stl_path":".../model.stl"}
curl -o preview.png http://127.0.0.1:8421/preview/<hex>
```

!!! note "STL is fail-soft, PNG is not"
    A PNG failure is a hard `422` (the caller treats the SCAD as broken). An STL export failure is
    swallowed — the response simply carries `stl_path: null`, and the Factory API records the STL
    artifact as missing (which blocks `quote_ready`, not the job itself).

## How to run

```bash
# from projects/shinrai/factory/render — needs openscad + xvfb on PATH
uvicorn server:app --host 0.0.0.0 --port 8421
```

`render/Dockerfile` (`python:3.12-slim-bookworm`) apt-installs `openscad xvfb xauth`, pip-installs
`fastapi uvicorn pydantic`, and runs the same uvicorn command. In
`deploy/docker-compose.yml` it is the `render` service with a `factory-render:/tmp/factory-render`
volume.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `FACTORY_RENDER_DIR` | `/tmp/factory-render` | Per-render artifact root (`<job_id>/model.scad`, `preview.png`, `model.stl`) |
| `FACTORY_RENDER_TIMEOUT` | `120` (s) | Per-OpenSCAD-invocation subprocess timeout |

**CPU-only.** OpenSCAD renders under Xvfb software GL; no GPU is used or required.

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/factory/render/server.py` | The whole sidecar (~100 lines): `/render`, `/preview`, `/stl`, `/health` |
| `projects/shinrai/factory/render/Dockerfile` | GPL-isolated image (:8421) |
| `projects/shinrai/factory/kernel/factory_kernel/emit_openscad.py` | Produces the `.scad` this sidecar consumes |

## Failure modes & debugging

- `422` from `/render` carries OpenSCAD stderr (or stdout) as `detail` — usually a syntax error
  that escaped `compile_verify`, or degenerate geometry.
- Subprocess timeout (`FACTORY_RENDER_TIMEOUT`) raises inside the render and surfaces as `422`.
- Artifacts are inspectable on disk: `FACTORY_RENDER_DIR/<job_id>/` keeps the exact `model.scad`
  that was rendered — re-run `xvfb-run -a openscad ...` by hand to reproduce.
- The Factory API caches fetched PNG/STL under its own `FACTORY_DATA_DIR/<job>/`, so the render
  dir is safe to garbage-collect.

## Related

- [services/factory](factory.md) — the caller and its render/compile orchestration
- [services/compile](compile.md) — the sibling sidecar for STEP/DXF
- [pipelines/cad](../pipelines/cad.md) — SketchIR → three emitters → artifacts
- [api/factory](../api/factory.md) — `/jobs/{id}/preview` and `/jobs/{id}/stl` proxying
