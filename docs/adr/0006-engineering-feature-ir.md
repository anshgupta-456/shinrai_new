---
title: "ADR-0006: Engineering-feature IR — open unions + semantic collections"
date: 2026-07-24
tags:
  - adr
  - factory
  - sketchir
  - hitl
---

# ADR-0006: Engineering-feature IR — open unions + semantic collections

- **Status:** Accepted (implemented across `factory/kernel/factory_kernel/`,
  `factory/vision/`, and `frontend/src/components/factory/`)
- **Date:** 2026-07-24
- **Deciders:** Founder / Factory team
- **Extends:** [ADR-0002](0002-sketchir-intermediate-representation.md)

## Context

SketchIR (ADR-0002) deliberately modelled only the v1 manufacturing scope: `Feature =
{hole, rect_cutout}`, `Dimension = {linear, diameter, radius}`, no relationships. After
reviewing many customer drawings, this proved to be the wrong *shape*, not just a small
scope: Factory read numbers but did not understand engineering **features** (chamfers,
fillets, slots, counterbores, countersinks, threads, bolt circles, patterns, keyways,
pockets, bosses, grooves, tapers), **relationships** (symmetry, concentricity), or
**manufacturing metadata** (finish, GD&T, heat treatment, thread specs).

Because `Feature`/`Dimension` were **closed discriminated unions**, a detected
`counterbore` did not degrade gracefully — it made `parse_sketch_ir` reject the entire IR.
The extraction prompt was written to match the closed schema, even instructing the model to
collapse a counterbore into a plain through-hole and to treat chamfers/fillets as advisory
notes. Every extraction path (Pipeline A, EUD, one-shot VLM) funnelled through this
chokepoint, and `resolve.py` was a closed switch that silently dropped anything else.

The requirement: recognise engineering entities *before* assigning dimensions, never
silently discard a detected feature, and keep the deterministic-validation + HITL workflow —
without breaking the TRUST invariant that the kernel owns coordinates and never fabricates
geometry.

## Decision

Expand the Engineering IR **additively** — carry, never reject:

- **Open the unions.** Add `SemanticFeature` (`kind:"feature"`, `feature_type`, `params`,
  `bbox`, `confidence`, `source`, `status`, `linked_dimensions`, `linked_ocr`) and
  `SemanticDimension` (`dim_type` for angular/thickness/depth/pitch/…) as fallback union
  members. `_scrub_invalid_geometry` coerces any unknown kind into the carrier *before*
  validation, so `parse_sketch_ir` never rejects a detected feature — it carries it as
  `proposed`.
- **Add semantic collections.** First-class `relationships[]` and a typed `manufacturing`
  block (material, finish, tolerance, GD&T, heat treatment, thread specs, revision, part
  number, notes) promoted out of the loose `metadata` dict.
- **Realize the tractable subset, carry the rest.** The emitters build
  `counterbore/countersink/slot/obround/pocket` as deterministic cuts at a known position
  (`REALIZED_FEATURE_TYPES`); every other feature is carried for HITL review, never turned
  into guessed geometry.
- **Make verification honest, not looser.** `verify.py` gains an `unrealized_feature` gate:
  a **structural** feature that could not be realised hard-blocks quote-readiness; a
  **cosmetic** edge feature (chamfer/fillet/thread) surfaces as an advisory.
- **The EngineeringIR v2 envelope is the rich semantic layer.** It tracks the new
  collections and populates per-element `location` (bbox) and feature↔dimension/OCR links.

Existing `hole/rect_cutout/linear/diameter/radius` items parse and render **byte-identically**
— strict backward compatibility.

## Consequences

- **Recognition-first extraction.** Prompts now detect-then-classify the full vocabulary
  with bbox + confidence; the "collapse counterbore to hole" rule is removed.
- **Nothing is silently discarded.** Low confidence → `proposed`; unknown kind → carried;
  invalid corner-radius arc → carried as a `fillet`. HITL sees every feature.
- **The readiness gate got stricter.** Parts that used to false-pass as `quote_ready`
  (features dropped before verify saw them) now correctly report `review_required`.
- **Populated review UI.** The Manufacturing tab sources features from the envelope instead
  of the dimension-tolerance report.
- **Costs.** Every new *realised* feature kind must be added to `resolve.py` **and** the
  emitters (unchanged from ADR-0002's cost note); and the benchmark metrics must extend in
  lockstep with the IR or additive detection reads as a regression.

## Alternatives considered

- **A discrete Pydantic model per feature type** (Chamfer, Counterbore, Thread, …) — richer
  validation, but re-closes the union: any type not yet modelled is rejected again, exactly
  the failure this ADR removes. The open `SemanticFeature` carrier keeps the boundary
  fail-open for detection while the *realised* subset stays strictly typed via `params`
  checks.
- **A parallel semantic IR replacing dimension-centric SketchIR** — rejected: highest blast
  radius, breaks every existing consumer, and abandons the strict CAD boundary that ADR-0002
  established.
- **Keep features as advisory clarify notes only** (the status quo) — rejected: loses the
  engineering information at the IR, so CAD can never represent it and the operator can never
  verify it against geometry.

## Related

- [ADR-0002: SketchIR as the canonical Factory IR](0002-sketchir-intermediate-representation.md)
- [ADR-0003: OpenSCAD emit](0003-openscad-cad-emit.md)
- [Engineering-Drawing Understanding](../pipelines/engineering-feature-understanding.md) — the full audit + implementation
- [HITL v2 design](../planning/hitl-v2-design.md)
