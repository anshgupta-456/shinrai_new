---
name: shinrai-parametric-cad
description: Create a constrained, evidence-linked parametric CAD request for the separate SHINRAI Factory CAD signer and executor.
---

# SHINRAI Parametric CAD

Use this skill only inside a SHINRAI Factory project after the drawing review is complete.

Read exactly these project artifacts before authoring the request:

- `project-intake.json`
- `.factory/evidence-ledger.md`
- `.factory/review-data.json`
- the editable `*-drawing-review.html` checkpoint

Write exactly one CAD input: `.factory/cad-request.json`. Never create or run Python, JavaScript, shell, OpenSCAD, CadQuery, FreeCAD, or another geometry program. Never write STEP, STL, DXF, GLB, or a manufacturing file. A separate browser-authenticated human signer and deterministic executor own those actions.

The JSON contract is:

```json
{
  "schemaVersion": 1,
  "units": "mm",
  "partName": "evidence-derived name",
  "geometry": {
    "kind": "sketch_extrude_v1",
    "depth": 3.2,
    "outer": { "kind": "rectangle", "width": 100, "height": 60 },
    "holes": [{ "x": 30, "y": 0, "diameter": 8 }]
  },
  "evidence": [{ "source": "Page 1, visible dimension callout", "claim": "100 x 60 x 3.2 mm; hole dia 8" }],
  "assumptions": [],
  "unresolvedDecisions": []
}
```

`outer` may instead be `{ "kind": "polygon", "points": [[x,y], ...] }`. Coordinates use the profile centre as the origin. Use at most 128 polygon points and 128 circular through-holes. The current bounded kernel supports one constant-depth extrusion only; bends, fillets, chamfers, countersinks, threads, assemblies, freeform surfaces, and inferred hidden geometry are unsupported.

Every dimension must trace to visible source evidence or an explicit assumption. If any required topology or dimension is unresolved, record it in `unresolvedDecisions`; the executor will then reject generation. Do not turn operator chat assent into an evidence claim or approval. The generated result, if separately approved, remains `draft_non_manufacturing`; never call it final, released, quote-ready, or manufacturing-ready.

After writing the JSON, read it back, validate the field names and number types, and stop. Tell the operator that direct password re-confirmation is required in the 3D CAD stage.
