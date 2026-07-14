# Factory compile sidecar — :8422 (CadQuery/OCCT → STEP)

Executes emitted CadQuery scripts and produces the manufacturing B-Rep artifacts.

- `POST /compile {cadquery, dxf}` → writes `build.py`, runs it with
  `OUT_STEP`/`OUT_DXF`/`OUT_METRICS` env → **STEP (schema AP242**, fallback AP214)
  via `cq.exporters.export` on OpenCASCADE/OCCT, plus a `>Z` face DXF and
  `metrics.json`.
- `GET /step/{id}` · `GET /dxf/{id}` · `GET /health`.
- Timeout `FACTORY_COMPILE_TIMEOUT=180`; CPU-only. When both DXF sources exist, the
  compile sidecar's DXF wins over the kernel's hand-rolled R12.

See `server.py` + `Dockerfile`. Scripts are pre-checked by `compile_verify`
(`ast.parse`) before execution.

Docs: [services/compile](../../../../docs/services/compile.md) ·
[architecture/cad](../../../../docs/architecture/cad.md) ·
[ADR-0003](../../../../docs/adr/0003-openscad-cad-emit.md)
