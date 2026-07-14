---
title: "ADR-0003: OpenSCAD render + deterministic multi-emitter CAD"
tags:
  - adr
  - factory
  - cad
  - openscad
---

# ADR-0003: OpenSCAD render + deterministic multi-emitter CAD

- **Status:** Accepted (implemented: `emit_openscad.py` + render sidecar `:8421`; extended by `emit_cadquery.py` → STEP `:8422` and `emit_dxf.py`)
- **Date:** 2026-07 (Factory M0; STEP/DXF lanes added on the M4.1 path)
- **Deciders:** Founder / Factory team

## Context

Factory v1 needed a CAD output that is (a) **deterministic** from SketchIR, (b)
**human-auditable** (an operator can read the script and see the geometry), (c)
renderable **headless on CPU** on-prem, and (d) license-safe to ship. The intro deck
ultimately asks for DXF/DWG interchange, and quoting workflows want a B-Rep STEP —
more than any single tool provides.

## Decision

Emit CAD as **deterministic scripts from SketchIR, one emitter per artifact family**,
each executed in an isolated sidecar:

1. **OpenSCAD** (`emit_openscad.py` → render sidecar `:8421`, `xvfb-run openscad`) for
   the **preview PNG + STL**. OpenSCAD's script form is the operator-auditable "source ↔
   render" surface of the cockpit. The sidecar isolates the GPL binary from the product
   process.
2. **CadQuery** (`emit_cadquery.py` → compile sidecar `:8422`) for **STEP AP242**
   (fallback AP214) B-Rep via OpenCASCADE/OCCT through `cq.exporters` — the
   manufacturing interchange artifact.
3. A **hand-rolled ASCII DXF R12 emitter** (`emit_dxf.py`, layers PROFILE/HOLES/BEND,
   bend-allowance flat pattern, no external library) for 2D laser/CAM.

Both generated scripts must pass `compile_verify` (sandboxed syntax check) before any
sidecar executes them. Neural mesh output (TRELLIS.2 GLB) is preview-only and fail-soft
— never a manufacturing artifact.

## Consequences

- Every artifact is reproducible and diffable; a geometry bug is localized by diffing
  `ir.json` against the emitted script.
- License isolation: GPL (OpenSCAD) and heavyweight OCCT dependencies live in their own
  containers, not in the API image.
- `quote_ready` can be gated on **all four** artifacts being present — the quote flow
  never consumes partial CAD.
- Cost: three emitters to keep in lockstep per new IR feature (accepted; enforced by
  eval fixtures).

## Alternatives considered

- **OpenSCAD only** (the M0 state) — kept as the render lane, but it cannot produce
  B-Rep STEP or clean DXF; the deck requires DXF/DWG.
- **build123d / raw OCCT bindings** for STEP — not chosen; CadQuery's exporter met the
  AP242 need with a smaller surface (confirmed: no build123d, no raw OCCT calls in-repo).
- **DWG output** — deferred; DXF R12 is the widely-ingestible subset and needed no
  external library.
- **Cloud CAD APIs** — forbidden by the on-prem invariant.

## Related

- [CAD subsystem](../architecture/cad.md) · [CAD pipeline](../pipelines/cad.md)
- [Services → Render](../services/render.md) · [Services → Compile](../services/compile.md)
- [ADR-0002: SketchIR](0002-sketchir-intermediate-representation.md)
