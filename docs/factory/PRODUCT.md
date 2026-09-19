# FACTORY — Product

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

> **Live CAD loop (2026-09-14):** [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).
> Manufacturing emit is **OpenSCAD + CadQuery STEP AP242 + DXF**, not OpenSCAD-only.
> The v1 notes below are the original product sketch and are kept as history.

## Promise

A designer uploads a **hand-drawn sketch with labeled dimensions**. FACTORY returns:

1. A **parametric OpenSCAD script** (`.scad`) matching the drawing within tolerance
2. A **rendered preview** (PNG / optional STL) to verify before copying the script
3. **Clarify prompts** when dimensions are missing or ambiguous — never silent guesses

## v1 scope

- Single primary orthographic view
- 2D profiles: rectangle, circle, polygon; holes with diameter
- Simple 3D: `linear_extrude` over a 2D profile
- Units: mm (default), in
- Export: OpenSCAD only

## Non-goals (v1)

- Full CAD assemblies, mates, threads, GD&T, sheet metal
- FreeCAD / Fusion / SolidWorks emitters
- Cloud sketch APIs or cloud render farms
- Integration into SHINRAI Corporate SKU (future optional slice)

## User loop

Upload sketch → extract entities + dimensions → (clarify if needed) → generate script →
preview → copy `.scad` into the designer's OpenSCAD / pipeline.
