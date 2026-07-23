---
name: shinrai-parametric-cad
description: Author a source-complete, typed SHINRAI Factory CAD request for the separate human signer and deterministic executor. Use for Factory 3D CAD preparation only after intake is ready, drawing review has durable human acceptance, every requirement is confirmed or revised, and no conflict, decision, dimension, feature placement, or supported-geometry question remains unresolved.
---

# SHINRAI Parametric CAD

Prepare one evidence-bound, non-manufacturing CAD request. Never approve,
execute, export, or release CAD.

Read `references/step-first-quality-gate.md` completely before authoring the
request. It defines the exact v2 input, geometry conventions, coverage rules,
and STEP validation boundary.

## Readiness gate

Read these project-local artifacts with bounded field selection:

- `project-intake.json`
- `.factory/review-data.json`
- the relevant section of `.factory/evidence-ledger.md`
- the filename, non-zero size, review markers, and source references of the
  editable `*-drawing-review.html` checkpoint
- every intake attachment path and its raw-byte SHA-256, without rendering or
  printing the source payload

Proceed only when all conditions hold:

1. Intake declares `extraction: complete`, `parametricCad: ready`,
   `humanConfirmation: required`, and `manufacturingExport: blocked`; its
   `reviewSha256` equals the raw-byte SHA-256 of the current accepted review,
   and every regular project-local attachment still matches its intake digest.
2. Review declares `reviewState: accepted` and a valid durable `humanReview`
   record containing `reviewedAt` and `reviewedBy`; `resolutions` is a bounded
   array preserving each resolved conflict or decision.
3. Every review requirement state is `confirmed` or `revised`.
   Each row retains non-empty `id`, `label`, `verbatim`, `normalized`,
   `confidence`, and `provenance` evidence fields.
4. Review `conflicts` and `decisions` are both empty.
5. Every geometric dimension and feature has a visible value and placement.
6. Exactly one supported geometry kind represents every geometric requirement.

Otherwise stop before calling the CAD MCP. Name each blocking requirement ID,
missing value, conflict, or unsupported feature and ask for drawing-review
correction. Do not guess. Do not move a blocker into `assumptions`, mark it
`reference_only`, omit it, or clear it in prose.

## Author the request

Choose exactly one geometry:

- `sketch_extrude_v2` for one constant-depth planar profile.
- `l_angle_v1` for one orthogonal L-angle with circular through-holes normal to
  its top and/or vertical face.

Create one coverage row for every review requirement ID, in review order:

- Use `modeled` with one or more exact geometry references and
  `corroboratesRequirementId: null` when the requirement defines those geometry
  features. Every geometry reference must have exactly one defining row.
- When a later source row only corroborates geometry already defined by an
  earlier row, use `modeled`, name that earlier defining requirement in
  `corroboratesRequirementId`, and provide a non-empty `geometryRefs` subset of
  the defining row. Never point forward or chain corroboration.
- Use `reference_only` with an empty `geometryRefs` array and
  `corroboratesRequirementId: null` only for a genuinely non-geometric
  requirement such as material, finish, quantity, process, or a descriptive
  note.

Never classify profile, length, leg, thickness, explicit bend angle/radius,
diameter, count, pitch, edge distance, feature placement, or another shape
constraint as `reference_only`. A process-only note such as laser bending or
`レーザー曲げ` may be `reference_only` only when it specifies no geometric
value. Never invent a requirement ID or omit a review requirement.
For each source hole-pattern requirement, list every `hole:<id>` that the
pattern describes. The trusted MCP derives hole count, diameter, and named face
assertions from the accepted review and rejects any mismatch. It also derives
source-visible scalar assertions for profile dimensions, length, legs, and
thickness and rejects geometry that differs from those accepted values.
Scalar assertions come only from exact typed clauses in the accepted
requirement's `normalized` field:

```text
dim(length)=2400 mm
dim(legA)=40 mm; dim(legB)=80 mm
dim(thickness)=6 mm
```

Allowed keys are `length`, `legA`, `legB`, `thickness`, `depth`,
`outer.width`, and `outer.height`. Use those ASCII keys in both English and
Japanese reviews. Surrounding prose may be English or Japanese, and the MCP
normalizes full-width Unicode before parsing. A bare number, a number in
`verbatim`, or a number belonging to another key never proves a dimension.
Common drawing shorthand—including `T6`, `t=6`, `板厚 6`, `厚み 6`, `肉厚 6`,
`全長 2400`, `OAL 2400`, and `L=2400`—is geometry-bearing and can never be
`reference_only`; first preserve it in `verbatim`, then encode its confirmed
meaning as the corresponding exact `dim(...)` clause in `normalized`.
Require the accepted hole row's `normalized` field to use one exact
locale-independent semicolon grammar. A planar sketch uses
`face=unspecified; count=N; diameter=N; centers=[(x,y),...]`. An L-angle uses
`face=top|vertical; count=N; diameter=N; longitudinal=[...]; offsetFromBend=N`.
The keys are ASCII in both English and Japanese; full-width equivalents are
NFKC-normalized. The MCP takes no hole fact from `label` or `verbatim` and
rejects natural-language clauses, duplicate keys, unknown keys, incomplete
lists, or conflicting typed values. If the exact row is absent, return to
drawing review even when pitch arithmetic looks derivable.

Supply this exact v2 MCP input shape:

```json
{
  "partName": "source-derived part name",
  "geometry": {
    "kind": "sketch_extrude_v2",
    "depth": 3.2,
    "outer": {"kind": "rectangle", "width": 100, "height": 60},
    "holes": []
  },
  "coverage": {
    "requirements": [
      {
        "requirementId": "page-001-requirement-001",
        "disposition": "modeled",
        "geometryRefs": ["outer.width", "outer.height"],
        "corroboratesRequirementId": null
      },
      {
        "requirementId": "page-001-requirement-002",
        "disposition": "modeled",
        "geometryRefs": ["depth"],
        "corroboratesRequirementId": null
      }
    ]
  },
  "assumptions": [],
  "unresolvedDecisions": []
}
```

The five model-authored input keys are exact: `partName`, `geometry`,
`coverage`, `assumptions`, and `unresolvedDecisions`. Do not supply protocol
version, units, hashes, or `sourceBinding`. The trusted MCP fixes the persisted
contract to schema v2 and millimetres, reads the live intake and review,
computes their raw-byte SHA-256 digests, verifies readiness and complete
coverage, and adds the bound `sourceBinding` plus `coverageSha256`.

Use `assumptions` only for an explicit deterministic derivation from complete
source dimensions, such as coordinates from a stated pitch chain. Include the
formula and result. An assumption may not replace missing source evidence,
unresolved placement, unsupported geometry, or an operator decision.

Keep `unresolvedDecisions` empty only because the readiness gate has already
proved there are none. If anything becomes uncertain while authoring, do not
call the MCP; return to drawing review.

## Write boundary

Discover only the preconfigured product-local
`shinrai_factory_review__write_parametric_cad_request` operation with
`search_tool`, then call it once with the complete v2 input. Do not pass a path
or filename to the MCP. Do not use a generic write tool. Do not create or run geometry
code, shell generation, OpenSCAD, CadQuery, FreeCAD, Python, JavaScript, or an
alternate exporter. Never write STEP, STL, DXF, GLB, or a manufacturing file.

Treat a successful MCP result as the terminal tool call. It confirms the fixed
path, request digest, source hashes, coverage digest, non-manufacturing state,
and Shinrai attribution. If it rejects a mechanical JSON error, correct the
same typed input and retry once. If it rejects readiness, source binding,
coverage, or geometry, stop and report the blocker; never weaken the request.

Tell the operator that visible password re-confirmation is still required for
the separate hash-bound executor. Call any later artifact only a
`draft_non_manufacturing` result built by Shinrai.
