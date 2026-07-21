# Source-complete STEP quality gate

Use this contract before writing the typed Factory CAD request.

## Gate order

1. Verify intake readiness, every actual source-attachment digest, and durable
   human acceptance of the editable review.
2. Select exactly one part and account for every review requirement ID.
3. Stop on any pending requirement, conflict, decision, missing dimension,
   unsupported feature, or ambiguous datum.
4. Select one supported v2 geometry and map every geometric requirement to its
   exact geometry references.
5. Call the typed MCP without hashes. Let the MCP bind the live source files.

The deterministic Pipeline A precedent is fail-closed: it skips fallback only
when validation, drawing parity, and confidence all pass. Apply the same
principle here. A syntactically valid shape is not source-valid CAD.

Require `reviewState: accepted`, a valid `humanReview.reviewedAt` and
`humanReview.reviewedBy`, every requirement state `confirmed` or `revised`, and
empty `conflicts` and `decisions`. Browser-local edits or chat assent are not
durable review acceptance. Require a bounded `resolutions` array; each prior
conflict or decision resolution must retain exact `kind`, original `index`,
`source`, and human `resolution` instead of disappearing when the active blocker
list is cleared. Require intake `gates.reviewSha256` to equal the
raw-byte SHA-256 of that current review; a later review edit invalidates CAD
readiness until a human accepts the new review.

For every intake attachment, resolve only its declared project-local path,
reject path escape or symlinks, require a bounded regular file, and re-hash the
actual bytes against `attachments[].sha256`. Require every reviewed requirement
to retain non-empty `id`, `label`, `verbatim`, `normalized`, `confidence`, and
`provenance`; a naked number without this evidence record is not CAD-ready.

## Exact v2 authoring contract

Send exactly these seven top-level keys:

```json
{
  "schemaVersion": 2,
  "units": "mm",
  "partName": "source-derived part name",
  "geometry": {},
  "coverage": { "requirements": [] },
  "assumptions": [],
  "unresolvedDecisions": []
}
```

Do not send `sourceBinding`, source hashes, or `coverageSha256`. The trusted MCP
reads the current raw bytes of `project-intake.json` and
`.factory/review-data.json`, re-hashes every declared source attachment,
validates readiness, and persists:

```json
{
  "sourceBinding": {
    "intakeSha256": "64 lowercase hexadecimal characters",
    "reviewSha256": "64 lowercase hexadecimal characters",
    "requirementIds": ["every review requirement ID in review order"]
  },
  "coverage": {
    "requirements": [],
    "assertions": [
      {
        "requirementId": "page-001-requirement-002",
        "kind": "dimensions",
        "values": [
          {"geometryRef": "outer.width", "value": 100},
          {"geometryRef": "outer.height", "value": 60}
        ]
      },
      {
        "requirementId": "page-001-requirement-003",
        "kind": "hole_pattern",
        "face": "unspecified",
        "count": 2,
        "diameter": 6.5,
        "centers": [{"x": 0, "y": -20}, {"x": 0, "y": 20}]
      }
    ],
    "coverageSha256": "MCP-computed digest"
  }
}
```

The MCP derives `assertions`; the agent never supplies them. A `dimensions`
assertion binds source-visible scalar values to `length`, `legA`, `legB`, and
`thickness` for an L-angle, or to `depth`, `outer.width`, and `outer.height`
for a rectangular extrusion. It emits one only from these exact clauses in the
accepted requirement's `normalized` field:

```text
dim(length)=2400 mm
dim(legA)=40 mm; dim(legB)=80 mm
dim(thickness)=6 mm
dim(outer.width)=100 mm; dim(outer.height)=60 mm; dim(depth)=3 mm
```

The grammar is `dim(<geometryRef>)=<decimal> mm`. The only scalar
`geometryRef` tokens are `length`, `legA`, `legB`, `thickness`, `depth`,
`outer.width`, and `outer.height`. Tokens are canonical ASCII in English and
Japanese reviews; surrounding prose may use either language. The MCP applies
Unicode NFKC first so equivalent full-width entry is accepted. A bare numeric
token, a `verbatim` number, or a typed value for another reference is ignored
for the target and cannot satisfy it. Duplicate clauses, missing clauses, and
values that differ from geometry are rejected.

Hole assertions come only from one exact locale-independent grammar in the
accepted row's `normalized` field:

```text
face=unspecified; count=2; diameter=6.5; centers=[(0,-20),(0,20)]
face=top; count=6; diameter=5; longitudinal=[100,540,980,1420,1860,2300]; offsetFromBend=30
```

Use `face=unspecified` with `centers` for `sketch_extrude_v2`. Use
`face=top` or `face=vertical` with sorted `longitudinal` stations from End A
and one `offsetFromBend` for `l_angle_v1`. All keys are canonical ASCII in both
English and Japanese; the MCP applies Unicode NFKC before parsing. The entire
normalized row must consist of the required semicolon clauses (plus any exact
`dim(...)` clauses when the same requirement also defines a scalar). Unknown,
duplicate, malformed, missing, or conflicting tokens are rejected.

The MCP never derives face, count, diameter, or placement from `label`,
`verbatim`, or loose natural language such as `6 holes Ø5`, `5φ × 6`, or
`2-6.5キリ`; those fields remain source evidence and geometry-bearing signals
only. Each assertion binds one requirement to exact hole count, diameter, face,
and placement. Its mapping must reference exactly those holes with matching
geometry. Missing or partial typed placement is a readiness blocker; do not
derive it only inside the CAD request.

The coverage digest binds canonical
`{sourceBinding, requirements, assertions}` data. The agent never computes or
predicts it.

Contract bounds are identical in the MCP and executor: stable feature and
requirement IDs are ASCII `[A-Za-z0-9][A-Za-z0-9._-]*` with at most 80
characters; a geometry reference is at most 96 characters; one mapping has at
most 132 references; requirements and assertions each have at most 256 items;
geometry has at most 128 holes; `partName` has at most 120 characters; and
`assumptions` has at most 32 entries of 2,048 characters each.

## Typed requirement coverage

Include every review requirement exactly once and in review order:

```json
{
  "requirementId": "page-001-requirement-001",
  "disposition": "modeled",
  "geometryRefs": ["outer.width", "outer.height", "depth"],
  "corroboratesRequirementId": null
}
```

Every mapping has exactly those four keys. A geometry reference has exactly one
defining owner. A defining `modeled` row uses
`corroboratesRequirementId: null`. When a later source requirement confirms
some of that same geometry, use an explicit corroborating row:

```json
{
  "requirementId": "page-002-requirement-004",
  "disposition": "modeled",
  "geometryRefs": ["outer.width"],
  "corroboratesRequirementId": "page-001-requirement-001"
}
```

The named target must be an earlier defining row, and the corroborating
`geometryRefs` must be a non-empty subset of that target's references. A
corroborating row never becomes a second owner, cannot point to another
corroborating row, and cannot point forward.

Allowed dispositions are:

- `modeled`: require one or more exact geometry references; use a null
  corroboration target for the defining owner or an earlier defining ID for
  corroboration.
- `reference_only`: require an empty `geometryRefs` array and
  `corroboratesRequirementId: null`; use only for non-geometric material,
  finish, quantity, process, or descriptive notes.

Reject the request before the MCP call when any requirement is absent,
duplicated, pending, or does not have an honest disposition. Require every
geometry value and every hole to have exactly one defining modeled row; later
rows may only corroborate an explicit subset under the contract above.
Never use `reference_only` for a profile, dimension, thickness, explicit bend
angle/radius, hole diameter/count/pitch, edge distance, datum, or feature
placement. A process-only `laser bending` / `レーザー曲げ` note may be
`reference_only` when it contains no geometric value; a bend angle, radius,
relief, or other shape constraint may not.
Treat shorthand such as `R20`, `C1`, `M2`, `Ø`, `φ`, `corner`, `chamfer`,
`thread`, `tap`, `コーナー`, `面取り`, `ねじ`, and `タップ` as geometric.
It must be represented by a supported geometry reference or remain a blocker;
it cannot be hidden as `reference_only`.
For a hole-pattern row, include every `hole:<id>` described by that row; do not
split, reduce, or pad its source count. Preserve exact accepted centres or
L-angle stations and outside-bend offset.

## `sketch_extrude_v2`

Use only for one connected constant-depth planar profile:

```json
{
  "kind": "sketch_extrude_v2",
  "depth": 3.2,
  "outer": { "kind": "rectangle", "width": 100, "height": 60 },
  "holes": [
    { "id": "hole-01", "x": 0, "y": -20, "diameter": 6.5 },
    { "id": "hole-02", "x": 0, "y": 20, "diameter": 6.5 }
  ]
}
```

`outer` may instead be `{ "kind": "polygon", "points": [[x,y], ...] }`.
Coordinates use the profile centre as origin. Hole IDs must be unique and
stable. A rectangle uses exact references `outer.width` and `outer.height`; a
polygon uses `outer`. Both use `depth` and `hole:<id>`.

Use at most 128 simple polygon points and 128 non-overlapping circular
through-holes. Keep each hole fully inside the profile. Do not encode a bend,
disconnected body, hidden feature, or illustrative mesh as an extrusion.

## `l_angle_v1`

Use only for one straight 90-degree L-angle with a square modeled bend corner
and circular through-holes normal to its top and/or vertical face:

```json
{
  "kind": "l_angle_v1",
  "length": 300,
  "legA": 50,
  "legB": 75,
  "thickness": 4,
  "holes": [
    {
      "id": "top-01",
      "face": "top",
      "longitudinal": 40,
      "offsetFromBend": 25,
      "diameter": 6
    },
    {
      "id": "vertical-01",
      "face": "vertical",
      "longitudinal": 40,
      "offsetFromBend": 35,
      "diameter": 8
    }
  ]
}
```

Use these exact conventions:

- `length`: outside length from named End A to End B.
- `legA`: outside extent of the top/horizontal flange.
- `legB`: outside extent of the vertical leg.
- `thickness`: constant material thickness.
- `longitudinal`: positive distance from End A, the kernel x-min end.
- top `offsetFromBend`: positive distance from the outside bend datum/outer
  corner plane toward the top free edge.
- vertical `offsetFromBend`: positive distance from the outside bend
  datum/outer corner plane toward the bottom free edge.

The fixed kernel places a top-hole centre at `y = offsetFromBend` and a
vertical-hole centre at `z = legB - offsetFromBend`.

Allowed geometry references are `length`, `legA`, `legB`, `thickness`, and
`hole:<id>`. Use unique stable hole IDs. Keep every hole circle fully within its
named face, beyond the thickness overlap and away from both length ends and the
free edge. Require `thickness + radius < offsetFromBend < named leg - radius`.
Preserve an explicit source-defined End A. Stop if the source does
not identify the longitudinal datum, leg assignment, thickness, hole face,
diameter, count, or both coordinates.

`l_angle_v1` represents the source-visible orthogonal envelope; it does not
infer bend radius, reliefs, K-factor, springback, or a flat pattern. If any such
feature is visibly specified or required, stop because this geometry kind is
insufficient.

## Assumptions and blockers

Use an assumption only to record deterministic arithmetic from complete source
facts, for example `longitudinal[n] = end offset + n * pitch`. Record the named
datum, formula, input values, and result. Do not use assumptions to:

- omit or reduce a visible feature count;
- convert unresolved evidence into an accepted value;
- choose between conflicting dimensions;
- invent a face, datum, symmetry, bend, or hole placement;
- approximate an unsupported shape.

If any of those cases occurs, keep the CAD stage blocked and return to drawing
review. `unresolvedDecisions` is empty only after the typed readiness checks
pass; it is not a place to hide or erase a blocker.

## Authority and post-export validation

The agent writes only `.factory/cad-request.json` through the declared typed
operation. A human must re-enter the Factory password before a hash-bound,
single-use approval can reach the isolated executor.

The executor treats STEP as authoritative and STL/GLB as viewing derivatives.
It must reopen the STEP and reject unless source binding, coverage binding,
solid count, topology, bounds, volume, material thickness, leg extents, and
every requested hole's ID, face, axis, position, radius, and through-depth agree
with the admitted request. Derivatives must be connected, watertight,
consistently wound, digest-bound, and geometrically consistent with STEP.

The result remains `draft_non_manufacturing`. Normal UI identifies the
capability as Shinrai CAD and says it was built by Shinrai.
