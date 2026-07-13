---
title: Render Sidecar (OpenSCAD)
tags:
  - factory
  - service
  - cad
---

# Render Sidecar (OpenSCAD)

The render sidecar rasterises OpenSCAD source into a PNG preview and an optional binary STL. It runs
headless via `xvfb-run` and listens on **:8421**. It is defined in
`projects/shinrai/factory/render/server.py` (FastAPI title `FACTORY Render`, version `0.1.0`) and
containerised by `render/Dockerfile`.

It is deliberately isolated: OpenSCAD is **GPL**, so it never links into the Factory API process —
the API talks to it only over HTTP. See [services/factory](factory.md) for the caller.

## Purpose & responsibilities

- Accept SketchIR-derived `.scad` text and produce a `preview.png` (always) and `model.stl` (when
  requested).
- Serve those artifacts back by render-job id.
- Stay CPU-only and GPL-isolated from the rest of the platform.

## Architecture

```mermaid
sequenceDiagram
  participant API as Factory API :8420
  participant R as Render sidecar :8421
  participant SCAD as xvfb-run openscad
  API->>R: POST /render {scad, include_stl, camera}
  R->>SCAD: --export-format png (+ binstl)
  SCAD-->>R: preview.png (+ model.stl)
  R-->>API: {job_id, preview_path, stl_path}
  API->>R: GET /preview/{job_id}
  API->>R: GET /stl/{job_id}
```

## Public API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | liveness — `{"status":"ok"}` |
| `POST` | `/render` | render `.scad` → PNG (+ optional STL); returns render `job_id` |
| `GET` | `/preview/{job_id}` | fetch the rendered PNG |
| `GET` | `/stl/{job_id}` | fetch the STL (`model/stl`) |

### `POST /render`

Request body (`RenderRequest`):

| Field | Type | Default | Notes |
|---|---|---|---|
| `scad` | string | *(required, min length 1)* | OpenSCAD source |
| `include_stl` | bool | `false` | also export a binary STL |
| `camera` | string | `0,0,0,62,0,38,520` | OpenSCAD `--camera` gimbal string |

Response: `{"job_id", "preview_path", "stl_path"}` — `stl_path` is `null` unless STL export succeeded.
A failed OpenSCAD run returns **422** with the captured stderr.

```bash
curl -s http://127.0.0.1:8421/render \
  -H 'Content-Type: application/json' \
  -d '{"scad":"cube([10,10,10]);","include_stl":true}'
# → {"job_id":"...","preview_path":"...","stl_path":"..."}
```

## Internal flow

1. `POST /render` mints a uuid4-hex render job, writes `model.scad` under `FACTORY_RENDER_DIR/<id>/`.
2. `_run_openscad` invokes:

   ```text
   xvfb-run -a openscad -o <out> --export-format {png|binstl} \
     --viewall --autocenter --colorscheme=DeepOcean --imgsize=800,600 \
     --camera=<camera> model.scad
   ```

   `xvfb-run` supplies a headless X display for OpenSCAD's GLX-backed PNG preview.
3. PNG is always exported; STL is exported only when `include_stl` is true (failure is swallowed —
   the PNG still returns).
4. `/preview/{id}` and `/stl/{id}` serve the artifacts; a missing file returns **404**.

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `FACTORY_RENDER_DIR` | `/tmp/factory-render` | per-render artifact root |
| `FACTORY_RENDER_TIMEOUT` | `120` | OpenSCAD subprocess timeout (s) |

Port: **8421** (CPU-only; no GPU).

## Key files

| Path | Role |
|---|---|
| `render/server.py` | FastAPI app, `/render` + artifact endpoints |
| `render/Dockerfile` | image with OpenSCAD + `xvfb` |

The upstream `.scad` is produced deterministically by
`kernel/factory_kernel/emit_openscad.py` — this sidecar only rasterises it.

## Failure modes & debugging

- **Non-zero OpenSCAD exit** → **422** with the OpenSCAD stderr in `detail`. Usually invalid SCAD
  (the API guards against this by running `compile_verify` before calling render).
- **Timeout** → the subprocess is killed at `FACTORY_RENDER_TIMEOUT`, surfacing as a render error;
  the API records `preview_unavailable`.
- **Missing X display** → ensure `xvfb` is installed in the image; the `xvfb-run -a` wrapper handles
  display allocation.

## Related

- [services/factory](factory.md) — the caller and its `_render_scad` proxy
- [services/compile](compile.md) — the sibling STEP compile sidecar
- [architecture/factory](../architecture/factory.md) — where `.scad` comes from
- [api/factory](../api/factory.md) — `GET /jobs/{id}/preview` and `/stl`
