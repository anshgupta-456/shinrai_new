---
name: shinrai-parametric-cad
description: Compile a source-complete typed SHINRAI Factory CAD request from a durably accepted drawing review for the separate human signer and deterministic executor.
---

# SHINRAI Parametric CAD

Prepare one evidence-bound, non-manufacturing CAD request. Never approve,
execute, export, or release CAD.

Do not read or reproduce the explicit developer payload in
`references/step-first-quality-gate.md` during an agent turn. The restricted
compiler and validator own that v2 contract; the reference is for audited
implementation and test maintenance.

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

## Compile the request

Do not transcribe reviewed dimensions, hole IDs, coverage rows, hashes, units,
or geometry into a second model-authored JSON document. That duplicates trusted
evidence and is vulnerable to small syntax drift. After the readiness checks
above pass, call the restricted MCP exactly once with this exact argument:

```json
{"mode":"compile_accepted_review"}
```

The product-local MCP reads only the durably accepted review. It deterministically
selects one supported geometry, assigns stable hole IDs, maps every requirement
in source order, derives source assertions, and then runs the same strict schema,
geometry, completeness, source-binding, and coverage validators used for an
explicit v2 request. It writes only `.factory/cad-request.json` atomically.

Compilation is allowed only for exact locale-independent typed evidence:
`dim(...)` scalar clauses plus either the planar `centers=[...]` hole grammar or
the L-angle `longitudinal=[...]; offsetFromBend=...` grammar. English and Japanese
labels may surround those tokens. If geometry is incomplete, mixed, duplicated,
conflicting, unsupported, or cannot cover every geometry-bearing requirement,
the MCP rejects it and CAD remains blocked. Do not retry with a hand-authored
payload and do not reinterpret the rejection in prose.

## Write boundary

Discover only the preconfigured product-local
`shinrai_factory_review__write_parametric_cad_request` operation with
`search_tool`, then call it once with `{"mode":"compile_accepted_review"}`. Do not pass a path
or filename to the MCP. Do not use a generic write tool. Do not create or run geometry
code, shell generation, OpenSCAD, CadQuery, FreeCAD, Python, JavaScript, or an
alternate exporter. Never write STEP, STL, DXF, GLB, or a manufacturing file.

Treat a successful MCP result as the terminal tool call. It confirms the fixed
path, request digest, source hashes, coverage digest, non-manufacturing state,
and Shinrai attribution. If it rejects readiness, source binding, compilation,
coverage, or geometry, stop and report the blocker; never retry with a custom
payload and never weaken the request.

Tell the operator that visible password re-confirmation is still required for
the separate hash-bound executor. Call any later artifact only a
`draft_non_manufacturing` result built by Shinrai.
