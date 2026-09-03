# factory_kernel — the deterministic core

**No LLM anywhere in this package.** Given the same SketchIR, every output byte is
reproducible. This is the trust anchor of the Factory pipeline.

| Module | Role |
|---|---|
| `ir.py` | **SketchIR** (Pydantic v2) — the canonical IR; `parse_sketch_ir` is the fail-closed gate. Schema: `../docs/sketchir.schema.json` (GENERATED — `python -m factory_kernel.schema_export`) |
| `resolve.py` | SketchIR → `ResolvedModel` (numeric geometry, dimension overrides, plate-extrude sanitation, preview solidification) |
| `merge.py` | vision + OCR merge — **OCR numbers win**; sheet-thickness harvest; φ-hole injection |
| `verify.py` | `verify_sketch_ir` → `VerifyReport` — part-family topology gate; `build_shaft_ir_from_ocr` |
| `clarify_policy.py` | SOFT vs HARD clarify codes; unknown code ⇒ HARD (fail-closed) |
| `emit_openscad.py` | deterministic `.scad` (render sidecar → PNG+STL) |
| `emit_cadquery.py` | deterministic CadQuery script (compile sidecar → **STEP AP242** + face DXF + metrics) |
| `emit_dxf.py` | hand-rolled ASCII DXF R12, layers PROFILE/HOLES/BEND, bend-allowance flat pattern |
| `spec_text.py` / `tolerance.py` | bilingual spec panel + requested-vs-rendered diff |
| `cad_j_repair.py`, `constraint_graph.py`, `ir_from_constraints.py` | Pipeline A back half + OCR-grounded repair |

Invariant: **"needs_clarify over wrong CAD."** New geometry = a union member in `ir.py`
**plus** branches in all three emitters, in one PR.

Tests: `uv run pytest -q`. IR eval: `uv run python ../eval/run_eval.py`.

Docs: [architecture/cad](../../../../docs/architecture/cad.md) ·
[architecture/vision](../../../../docs/architecture/vision.md) ·
[ADR-0002](../../../../docs/adr/0002-sketchir-intermediate-representation.md)
