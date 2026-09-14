# Vision extraction for FACTORY (Pipeline A first; Qwen3.5-9B VLM fallback; Gemma 26B look-only QA)

Canonical pipeline: [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md).

Default extract worker is **Qwen3.5-9B** (`FACTORY_WORKER_DEFAULT=qwen9b`, `:8009` / factory-vlm).
Gemma 4 26B (`:8003`) is **already-warm QA + designer brief** — it must not cold-start from Factory,
and it does not own millimetres or hole positions. Pipeline A (`pipeline_a.py`) runs first and
**skips the VLM** when verify + parity are ok and confidence ≥ `FACTORY_PIPELINE_A_MIN_CONF` (0.72).

The request carries `response_format: {"type": "json_schema"}` built by
`vision/sketchir_grammar.py` — bounded arrays (the same budgets the prompt asks for),
property order, explicit `additionalProperties: false`; llama.cpp compiles it to GBNF. A
server that refuses the grammar is re-sent the same attempt (same seed) as `json_object`,
and every attempt's record says which mode was enforced (`grammar`, `schema_violations`).
`FACTORY_VLM_JSON_SCHEMA=json_object` keeps the legacy ask; `off` sends no response_format.
The model proposes topology only — it never draws a bbox; coordinates come from the ink
and OCR lanes (`docs/factory/CAD-ARCHITECTURE-PLAN-2026-09-05.md` §3).

The skill text with the v2 section (paths, ordered add/cut ops, patterns as ONE feature)
lives in `vision/skills/cad_extraction.md`.

System prompt lives in `vision/extract_sketch.py` (`SYSTEM_PROMPT`).

## Output contract

Must validate against `docs/sketchir.schema.json` before kernel emit. That document is
GENERATED from `kernel/factory_kernel/ir.py` (§3.6) — regenerate with
`python -m factory_kernel.schema_export`, never hand-edit it.

## Clarify codes (fail-closed)

| Code | When |
|------|------|
| `units` | mm vs in ambiguous |
| `radius_diameter` | R vs φ vs Ø unclear |
| `no_entities` | No profile detected |
| `extrude_height` | Missing or non-positive height |
| `hole_count_overrun` / `feature_count_overrun` | hard — the cap removed more than the callout allows (`kernel/feature_cap.py`) |
| `hole_count_mismatch_note` | soft — drawn holes and the `n-φD` callout disagree (`kernel/ink_holes.py`) |
| `material_thickness_conflict` | soft — a side-view depth and a `t=` label disagree |

Soft codes leave the job emittable; hard codes block SCAD/render until the operator answers
(`kernel/factory_kernel/clarify_policy.py`).

## JA label hints

Vision should map common Japanese drafting labels:

- `φ` / `Φ` / `ø` → diameter dimension
- `R` → radius (emit clarify if hole expects diameter)
- `t=` / `厚` → thickness (often extrude height or rect height)
