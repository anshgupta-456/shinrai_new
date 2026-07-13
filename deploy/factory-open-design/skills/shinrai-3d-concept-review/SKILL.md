---
name: shinrai-3d-concept-review
description: Build dimension-driven interactive 3D engineering concepts for human review without misrepresenting them as CAD.
triggers:
  - "3d concept"
  - "geometry review"
  - "interactive part model"
  - "3D コンセプト"
  - "形状レビュー"
od:
  mode: prototype
  category: factory-engineering
---

# SHINRAI 3D Concept Review

Create an interactive, full-bleed Three.js engineering review only after a requirement or drawing checkpoint exists.

## Confirmation gate

- If `.factory/review-data.json` exists, read it and require a matching daemon-signed `.factory/operator-confirmation.json` before creating or changing any 3D artifact.
- Never create, edit, repair, or imitate `.factory/operator-confirmation.json`; it is daemon-owned proof of a direct operator message.
- If the confirmation is absent, invalid, or bound to an older review hash, stop with `review_required` and create no 3D artifact.
- If no drawing review exists, proceed only from dimensions and constraints the operator explicitly supplied as confirmed in the current request. List omissions as unresolved rather than inventing them.

## Requirements

- Derive every modeled feature from confirmed evidence and list its source.
- Use engineering units and show the resolved overall bounds.
- Provide ISO, top, front, right, fit, wireframe, and section-friendly views when relevant.
- Include a compact constraint table beside or below the viewport.
- Visually distinguish confirmed geometry from assumed or unresolved geometry.
- Keep proportions faithful; do not add decorative geometry.
- Verify that the canvas is nonblank and framed at desktop and mobile sizes.

## Honesty boundary

Label the result `concept_only`, `3D concept`, and `not manufacturing CAD`. Do not expose or promise STEP, DXF, toolpath, final CAD, or quote-ready actions. Phase 1 has no deterministic manufacturing CAD backend.
