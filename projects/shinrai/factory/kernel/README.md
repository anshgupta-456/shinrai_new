# factory_kernel — the deterministic core

**No LLM anywhere in this package.** Given the same SketchIR, every output byte is
reproducible. This is the trust anchor of the Factory pipeline.

Live 18-step map: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md).
File map: [`docs/factory/FACTORY-CAD-WORKING-TREE.md`](../../../../docs/factory/FACTORY-CAD-WORKING-TREE.md).

| Module | Role |
|---|---|
| `ir.py` | **SketchIR** (Pydantic v2) — the canonical IR; `parse_sketch_ir` is the fail-closed gate. Schema: `../docs/sketchir.schema.json` (GENERATED — `python -m factory_kernel.schema_export`) |
| `resolve.py` | SketchIR → `ResolvedModel`. **Per-profile thickness** — a joined 3.2 / 10 / 3.2 sheet keeps each wall; only ADD extrudes take `t=` |
| `merge.py` | vision + OCR merge — **OCR numbers win**; sheet-thickness harvest; φ-hole injection |
| `verify.py` | `verify_sketch_ir` → `VerifyReport` — part-family topology gate; `build_shaft_ir_from_ocr` |
| `clarify_policy.py` | SOFT vs HARD clarify codes; unknown code ⇒ HARD (fail-closed) |
| `perimeter_holes.py` | Words + dimension chains that sum to a side locate a rectangular perimeter. Count is the guard: if N does not match, place nothing |
| `hole_pattern.py` | `n-φ` / キリ / 長穴 / PCD parse + expand |
| `cad_j_repair.py` | ≤3 OCR-grounded repair loops. Operator order: **perimeter before hole-count**; bend→L is page-local (`_repair_child_page`), never a whole-document rebuild |
| `constraint_graph.py`, `ir_from_constraints.py` | Pipeline A back half |
| `page_catalog.py` | One part vs many; `combine_page_irs` keeps per-page text and a fair budget |
| `emit_openscad.py` | deterministic `.scad` (render sidecar → PNG+STL) |
| `emit_cadquery.py` | deterministic CadQuery script (compile sidecar → **STEP AP242** + face DXF + metrics) |
| `emit_dxf.py` | hand-rolled ASCII DXF R12, layers PROFILE/HOLES/BEND, bend-allowance flat pattern |
| `spec_text.py` / `tolerance.py` | bilingual spec panel + requested-vs-rendered diff |

Invariant: **"needs_clarify over wrong CAD."** New geometry = a union member in `ir.py`
**plus** branches in all three emitters, in one PR.

Tests: `uv run pytest -q`. IR eval: `uv run python ../eval/run_eval.py`.

Docs: [architecture/cad](../../../../docs/architecture/cad.md) ·
[architecture/vision](../../../../docs/architecture/vision.md) ·
[ADR-0002](../../../../docs/adr/0002-sketchir-intermediate-representation.md)
