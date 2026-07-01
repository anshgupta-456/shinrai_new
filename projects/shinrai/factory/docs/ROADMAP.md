# FACTORY Roadmap

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## P0 — Kernel + emitter ✅

- SketchIR schema + pydantic validation
- 2D plate + holes + `linear_extrude` resolver
- OpenSCAD emitter + 23 pytest gates (9 golden IR fixtures)
- Render sidecar (OpenSCAD docker `:8421`)

## P1 — Vision + API ✅

- Gemma 4 vision → SketchIR (`json_object`) in `vision/extract_sketch.py`
- Job pipeline: upload → extract → validate → emit → render (`api/main.py :8420`)
- Fail-closed 422 + clarify list
- Eval corpus: 5 fixtures incl. JA labels (`eval/run_eval.py`)

## P2 — FE + WS deploy ✅

- Upload / preview / copy SPA (`frontend/` `:8422`)
- `deploy/docker-compose.yml` (api + render + fe)
- Direct API URL via `VITE_FACTORY_API_URL`

## P3 — Clarify + tolerance report ▶

- [x] `PATCH /jobs/{id}/ir` operator clarify round-trip (re-emit + render)
- [x] `build_tolerance_report()` — requested vs resolved dimensions
- [x] FE `FactoryClarifyPanel` + tolerance table on `/factory/sketch`
- [ ] Complex drawing eval set (M1.4)

## P4 — 3D extensions

- Multiple holes, patterns, second-view fusion
