# FACTORY OSS adapters

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Pattern-steal only (MIT/Apache where license-clean). Production path stays:

**SketchIR → deterministic verify → emit → compile sandbox → STEP/STL/DXF**

## Integrated / planned

| Source | What we take | SHINRAI home |
|--------|----------------|--------------|
| [earthtojake/text-to-cad](https://github.com/earthtojake/text-to-cad) | compile-verify loop, export skills | `adapters/compile_verify.py` |
| CadQuery | parametric kernel + STEP | `kernel/factory_kernel/emit_cadquery.py` ✅ |
| DXF (2D profile) | laser/CAM handoff | `kernel/factory_kernel/emit_dxf.py` ✅ |
| OpenSCAD (current) | fast preview | `kernel/factory_kernel/emit_openscad.py` ✅ |
| CAD-Coder / Qwen-VL OpenSCAD / C3D-v0 | SketchIR Worker eval | `vision/workers/` (P8, eval-gated) |
| **microsoft/TRELLIS.2-4B** (MIT) | mesh preview only (GLB viewport) | `adapters/mesh_preview.py` (P8.5) |
| tencent/Hunyuan3D-2.1 | alt mesh preview backend | P8.5 optional |
| Seed3D 2.0 | ❌ **NOT open weights** — Volcengine API only; GitHub repo is demo README | do not wire to production |

## Rules

1. Workers propose **SketchIR JSON** or draft script — never bypass `verify_sketch_ir`.
2. `compile_verify.py` runs generated scripts in an isolated subprocess; syntax/runtime errors → clarify, not crash.
3. UI lives in main SHINRAI FE `/factory/sketch` — not the standalone Vite SPA (`factory/frontend/` = dev-only, deprecate).
4. AGPL/GPL engines (FreeCAD macros) = optional client-site escape hatch only.

## Next

- P8.2 build123d emitter (optional second OCCT API) — eval-gated
- P8.4 eval harness comparing Workers vs 26B+skill on `ai-test-data`
