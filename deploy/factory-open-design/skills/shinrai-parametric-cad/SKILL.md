---
name: shinrai-parametric-cad
description: Create a constrained, evidence-linked parametric CAD request for the separate SHINRAI Factory CAD signer and executor. Use for Factory CAD request or 3D CAD preparation only after drawing reconstruction is complete and its review artifacts contain no unresolved geometry decision.
---

# SHINRAI Parametric CAD

Use this skill only inside a SHINRAI Factory project after the drawing review is complete.

Read `references/step-first-quality-gate.md` before authoring the request. It
defines the evidence brief, geometry-integrity checks, and the separate
post-export STEP validation that the bounded executor will enforce.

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
    "holes": [{ "x": 0, "y": -29, "diameter": 6.5 }, { "x": 0, "y": 29, "diameter": 6.5 }]
  },
  "evidence": [{ "source": "Page 1, visible dimension callouts", "claim": "16 x 72 x 3 mm plate; 2 x dia 6.5 holes; 58 mm centre spacing" }],
  "assumptions": ["The visibly centred symmetric two-hole pattern is represented at y = +/- 58/2 around the profile centre; derived end offset is (72 - 58)/2 = 7 mm."],
  "unresolvedDecisions": []
}
```

The seven top-level keys shown above are exact and exhaustive:
`schemaVersion`, `units`, `partName`, `geometry`, `evidence`, `assumptions`, and
`unresolvedDecisions`. Do not substitute review-oriented fields such as
`documentId`, `title`, `model_scope`, `exclusions`, or `status`. `geometry` must
contain `kind`, `depth`, `outer`, and `holes`. Use an empty `holes` array only
when the selected source part has no visible hole feature. Never omit, exclude,
or ignore a visible hole because its placement is unresolved while also sending
an empty `unresolvedDecisions` array; that request is contradictory and the MCP
rejects it.

`outer` may instead be `{ "kind": "polygon", "points": [[x,y], ...] }`. Coordinates use the profile centre as the origin. Use at most 128 polygon points and 128 circular through-holes. The current bounded kernel supports one constant-depth extrusion only; bends, fillets, chamfers, countersinks, threads, assemblies, freeform surfaces, and inferred hidden geometry are unsupported.

The outer polygon must be simple and non-self-intersecting. Every hole must fit
fully inside the profile and must not touch or overlap another hole. The
executor requires exactly one valid, positive-volume solid. Never split one
request into disconnected bodies or encode a decorative/illustrative mesh.

Every dimension and every selected-part feature must trace to visible source
evidence or an explicit derivation assumption. For a two-hole pattern, use
coordinates `+/- pitch/2` around the profile centre only when the visible
centreline and symmetric layout support that derivation; record the exact
formula and resulting edge offset in `assumptions`. Otherwise record the missing
placement in `unresolvedDecisions` and stop with the CAD stage locked. Hole
diameters must fit fully inside the profile. Do not turn operator chat assent
into an evidence claim or approval. The generated result, if separately
approved, remains `draft_non_manufacturing`; never call it final, released,
quote-ready, or manufacturing-ready.

Treat the successful MCP result as the terminal tool call; do not search for or
invoke any other operation afterward. The MCP result confirms the fixed path,
request SHA-256, non-manufacturing state, and Shinrai attribution. If the MCP
rejects the request, correct the JSON and retry the same typed operation once.
Stop only after the valid JSON exists. Tell the operator that direct password
re-confirmation is required in the visible 3D CAD workspace. The separately
authorized executor treats STEP as the primary artifact, reopens it through the
pinned read-only Shinrai CAD validator, and compares solid count, topology,
bounds, volume, and artifact digests before it exposes the interactive draft.
