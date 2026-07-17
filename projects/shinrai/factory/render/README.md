# Factory render sidecar — :8421 (OpenSCAD, GPL-isolated)

Executes emitted `.scad` scripts headlessly and returns the preview PNG + STL. Lives in
its own container so the GPL OpenSCAD binary never links into the product process.

- `POST /render {scad, include_stl, camera}` → runs
  `xvfb-run -a openscad -o <out> --export-format …` → PNG (+ STL).
- `GET /preview/{id}` · `GET /stl/{id}` · `GET /health`.
- CPU-only; timeout-bounded (`FACTORY_RENDER_TIMEOUT`).

Inputs are trusted only after `compile_verify` passes upstream (the kernel checks the
script before any sidecar call). See `server.py` + `Dockerfile`.

Docs: [services/render](../../../../docs/services/render.md) ·
[architecture/cad](../../../../docs/architecture/cad.md)
