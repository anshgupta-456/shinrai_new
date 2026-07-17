---
title: "ADR-0002: SketchIR as the canonical Factory IR"
tags:
  - adr
  - factory
  - sketchir
---

# ADR-0002: SketchIR as the canonical Factory IR

- **Status:** Accepted (implemented in `factory/kernel/factory_kernel/ir.py`, schema `factory/docs/sketchir-v1.schema.json`)
- **Date:** 2026-07 (Factory M0/M1, per `projects/shinrai/docs/MANUFACTURING-PLAN.md`)
- **Deciders:** Founder / Factory team

## Context

The Factory pipeline sits between two unreliable worlds: **vision models** that
hallucinate geometry, and **CAD emitters** that will happily produce a precise, wrong
solid. Going straight from VLM output to CAD couples every emitter to every model quirk
and makes verification impossible — there is nothing stable in the middle to check.

## Decision

Introduce **SketchIR**, a strict Pydantic v2 model, as the *only* interface between
extraction and CAD:

- 2D **entities** (rect/circle/polygon/line/arc), **dimensions**, **features**
  (hole/rect_cutout), and modeling **ops** (extrude/revolve/sheet_bend/loft/sheet_tray),
  plus annotations, multi-part candidates, per-view provenance, clarify items, and metadata.
- **Fail-closed validation** (`parse_sketch_ir`): unique ids, referential integrity
  (every `op.profile` must name a real entity), positive dimensions; violations become
  clarify codes or hard errors — never silently repaired geometry.
- Anything upstream (one-shot VLM JSON, the lenient **EUD** understanding document,
  Pipeline A's constraint graph) must be *converted into* SketchIR at a trust boundary
  before it can touch CAD.

## Consequences

- **Three emitters, one truth:** OpenSCAD, CadQuery/STEP, and DXF all render the same
  validated IR — artifacts cannot drift from each other.
- **Verification has a substrate:** `verify.py`'s part-family topology gate, the merge
  rule "OCR numbers overwrite vision," and the operator's `PATCH /jobs/{id}/ir` all
  operate on the IR, not on model output.
- **Determinism:** given a SketchIR, every downstream byte is reproducible; evals can
  score extraction (IR vs golden IR) separately from CAD correctness.
- A second, richer IR (the **EUD**) was later added *in front of* SketchIR for
  understand-first extraction — accepted because it converts through the same strict
  gate (`eud_to_sketchir.py`) rather than bypassing it.
- Cost: every new geometry kind must be added to the IR **and** all three emitters.

## Alternatives considered

- **VLM → CAD script directly** — rejected: unverifiable, per-model coupling, and a
  prompt regression silently changes geometry.
- **A full B-Rep kernel format as the interchange** — rejected: far too wide a surface
  to validate; SketchIR deliberately models only the v1 manufacturing scope
  (plates/holes/extrude → bends/lofts/revolves).

## Related

- [Vision subsystem](../architecture/vision.md) — the IR's producers
- [CAD subsystem](../architecture/cad.md) — the IR's consumers
- [ADR-0003: OpenSCAD emit](0003-openscad-cad-emit.md)
