# Vision extraction prompts for FACTORY (Gemma 4 + mmproj)

Use with `response_format: {"type": "json_object"}` — required for structured SketchIR output.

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

## JA label hints

Vision should map common Japanese drafting labels:

- `φ` / `Φ` / `ø` → diameter dimension
- `R` → radius (emit clarify if hole expects diameter)
- `t=` / `厚` → thickness (often extrude height or rect height)
