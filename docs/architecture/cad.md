---
title: CAD Subsystem
tags:
  - factory
  - cad
  - step
  - openscad
  - dxf
---

# CAD Subsystem

The CAD emit subsystem turns one validated **SketchIR** into **three deterministic CAD
artifacts in parallel** — plus an optional neural preview. There is no LLM anywhere in
this path: given the same SketchIR, the output is byte-stable.

Live pipeline (how SketchIR is produced): [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md)
steps 14–17. `resolve.py` applies **per-profile thickness** — a joined 3.2 / 10 / 3.2 sheet
does not `max()` one gauge onto every extrude.

!!! abstract "Precision matters here"
    **STEP comes from CadQuery** (OpenCASCADE/OCCT under the hood, via `cq.exporters`,
    schema **AP242**, fallback AP214) — *not* build123d, *not* raw OCCT calls in-repo.
    **STL + PNG come from OpenSCAD** (headless via `xvfb-run`). **DXF is a hand-rolled
    ASCII R12 emitter** with bend-allowance flat patterns — no external library.

## The fan-out

```mermaid
graph TD
    IR[(SketchIR — validated)] --> RES[resolve.py<br/>ResolvedModel: numeric geometry]
    RES --> EO[emit_openscad.py → model.scad]
    RES --> EC[emit_cadquery.py → build.py]
    RES --> ED[emit_dxf.py → profile.dxf<br/>R12 · PROFILE/HOLES/BEND layers<br/>bend-allowance flat pattern]
    EO --> CV1[compile_verify — openscad syntax]
    EC --> CV2[compile_verify — python ast.parse]
    CV1 --> REN["render sidecar :8421<br/>xvfb-run openscad<br/>→ preview.png + model.stl"]
    CV2 --> COM["compile sidecar :8422<br/>python3 build.py<br/>cq.exporters.export(STEP, AP242)<br/>→ model.step + face DXF + metrics.json"]
    IR -.->|opt-in FACTORY_MESH_URL| MESH["mesh sidecar (TRELLIS.2)<br/>→ preview_mesh.glb — reference only"]
```

All three primary emitters run from the **same resolved SketchIR** in
`api/main.py::_finalize_job_from_ir_inplace`, and both the `.scad` and CadQuery scripts
must pass `adapters/compile_verify.py` (sandboxed syntax check, fail-soft
`{ok, stderr}`) before the sidecars execute them.

## resolve.py — SketchIR → ResolvedModel

`kernel/factory_kernel/resolve.py::resolve(ir)` produces numeric
rects/circles/polygons/holes/cutouts + extrude/revolve parameters. It also applies the
hard-won sanity passes:

- **Dimension overrides** — `dimensions[]` values override entity geometry.
- **Preview solidification** — a pure-2D IR gets a default thin `linear_extrude` so the
  CAD viewer always shows a solid.
- **Plate-extrude sanitation** — fixes the classic "Height: 340 → solid cube" failure by
  cross-checking against OCR sheet gauge.
- **Per-profile thickness** — each body's `profile.t` stays on that profile; a joined
  3.2 / 10 / 3.2 sheet is not collapsed with `max()`. Only ADD extrudes take thickness.
- **L-profile depth normalization** — prevents paper-thin extrudes.

## The three emitters

| Emitter | Output | How |
|---|---|---|
| `emit_openscad.py` | `model.scad` | deterministic OpenSCAD: bend/loft/tray/revolve/extrude, holes/cutouts via `difference()` |
| `emit_cadquery.py` | `build.py` (CadQuery Python) | executed by the compile sidecar; exports **STEP AP242** (fallback AP214) + a `>Z` face DXF + `metrics.json` |
| `emit_dxf.py` | `profile.dxf` | hand-rolled ASCII **DXF R12 (AC1009)**, layers `PROFILE`/`HOLES`/`BEND`; computes the bend-allowance flat pattern |

!!! note "Two DXFs can exist"
    Both the hand-rolled emitter and CadQuery can produce a DXF; **the compile sidecar's
    DXF wins** when present.

## The sidecars

- **Render** (`render/server.py`, `:8421`) — `POST /render {scad, include_stl, camera}`
  runs `xvfb-run -a openscad -o out --export-format …` → PNG (+ STL). GPL-isolated in its
  own container. See [Services → Render](../services/render.md).
- **Compile** (`compile/server.py`, `:8422`) — `POST /compile {cadquery, dxf}` writes
  `build.py`, runs it with `OUT_STEP`/`OUT_DXF`/`OUT_METRICS` env, timeout
  `FACTORY_COMPILE_TIMEOUT=180`. Real ~20 KB ISO-10303-21 STEP output confirmed. See
  [Services → Compile](../services/compile.md).
- **Mesh** (`mesh/server.py`, optional) — image → GLB via `microsoft/TRELLIS.2-4B`;
  needs ~22 GB free VRAM (mutually exclusive with the genius LLM); **fail-soft, never
  blocks a job**; reference preview only, not manufacturing CAD.

## quote_ready gating

A job's readiness reaches `quote_ready` only when (`_finalize_readiness`):

1. `status == ready`,
2. zero **critical** (HARD) clarify codes,
3. no review notes, and
4. **all four artifacts present**: `model.scad`, `model.stl`, `model.step`, `profile.dxf`.

Anything less is `review_required` or `draft` — the quote flow never consumes unverified CAD.

## Extension points

- New `Op`/`Feature` in `ir.py` requires an emitter branch **in all three** `emit_*.py` —
  a partial implementation will fail `compile_verify` or produce inconsistent artifacts.
- A new export format should follow the sidecar pattern: deterministic emitter in the
  kernel + isolated execution service (keep GPL/AGPL tools out of the API process).

## Failure modes & debugging

- Emitter output failing `compile_verify` → job fails before any sidecar call; check
  the `stderr` captured in the job record.
- Render/compile sidecar down → job fails at that stage (mesh alone is fail-soft).
- Per-job artifacts live under `FACTORY_DATA_DIR/<id>/`: `job.json`, `ir.json`,
  `model.scad`, `build.py`, `profile.dxf`, `model.stl`, `model.step`, `preview.png` —
  diff `ir.json` against emitted scripts to localize a geometry bug.
- Kernel tests: `cd factory/kernel && uv run pytest -q`; IR eval:
  `uv run python ../eval/run_eval.py`.

## Related

- [CAD pipeline data flow](../pipelines/cad.md) · [Factory pipeline](../pipelines/factory.md)
- [Vision subsystem](vision.md) — what produces the SketchIR
- [ADR-0003: OpenSCAD emit](../adr/0003-openscad-cad-emit.md) · [ADR-0002: SketchIR](../adr/0002-sketchir-intermediate-representation.md)
- [Services → Render](../services/render.md) · [Services → Compile](../services/compile.md)
