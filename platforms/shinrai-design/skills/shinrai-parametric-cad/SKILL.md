---
name: shinrai-parametric-cad
description: Create a constrained, evidence-linked parametric CAD request for the separate SHINRAI Factory CAD signer and executor. Use for Factory CAD request or 3D CAD preparation only after drawing reconstruction and engineering review are complete.
---

# SHINRAI Parametric CAD

Use this skill only inside a SHINRAI Factory project after the drawing review is complete.

Read exactly these project artifacts before authoring the request:

- `project-intake.json`
- `.factory/evidence-ledger.md`
- `.factory/review-data.json`
- the editable `*-drawing-review.html` checkpoint

Keep the CAD turn compact. Do not concatenate whole artifacts into one shell
result and do not print the embedded page images from the HTML checkpoint. Read
`project-intake.json` and `.factory/review-data.json` with bounded field
selection, read only the relevant page section from the evidence ledger, and
verify the checkpoint by its filename, non-zero size, review-data markers, and
source references. The structured review JSON and evidence ledger are the
authoritative text inputs for CAD authoring.

Write exactly one CAD input: `.factory/cad-request.json`. Discover the exact
preconfigured product-local
`shinrai_factory_review__write_parametric_cad_request` MCP operation with
`search_tool`, then call it once with the complete JSON contract below. The MCP
validates the active project boundary, exact fields, bounded geometry, evidence,
and assumptions, and atomically writes the fixed path. Do not use any generic
write operation and do not pass a path or filename to the MCP. Never create or
run Python, JavaScript, shell, OpenSCAD, CadQuery, FreeCAD, or another geometry
program. Never write STEP, STL, DXF, GLB, or a manufacturing file. A separate
browser-authenticated human signer and deterministic executor own those actions.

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

The seven top-level keys shown above are exact and exhaustive:
`schemaVersion`, `units`, `partName`, `geometry`, `evidence`, `assumptions`, and
`unresolvedDecisions`. Do not substitute review-oriented fields such as
`documentId`, `title`, `model_scope`, `exclusions`, or `status`. `geometry` must
contain `kind`, `depth`, `outer`, and `holes`; represent intentional exclusions
in `assumptions` and use an empty `holes` array when no holes are in scope.

`outer` may instead be `{ "kind": "polygon", "points": [[x,y], ...] }`. Coordinates use the profile centre as the origin. Use at most 128 polygon points and 128 circular through-holes. The current bounded kernel supports one constant-depth extrusion only; bends, fillets, chamfers, countersinks, threads, assemblies, freeform surfaces, and inferred hidden geometry are unsupported.

Every dimension must trace to visible source evidence or an explicit assumption. If any required topology or dimension is unresolved, record it in `unresolvedDecisions`; the executor will then reject generation. Do not turn operator chat assent into an evidence claim or approval. The generated result, if separately approved, remains `draft_non_manufacturing`; never call it final, released, quote-ready, or manufacturing-ready.

Treat the successful MCP result as the terminal tool call; do not search for or
invoke any other operation afterward. The MCP result confirms the fixed path,
request SHA-256, non-manufacturing state, and Shinrai attribution. If the MCP
rejects the request, correct the JSON and retry the same typed operation once.
Stop only after the valid JSON exists. Tell the operator that direct password
re-confirmation is required in the 3D CAD stage.
