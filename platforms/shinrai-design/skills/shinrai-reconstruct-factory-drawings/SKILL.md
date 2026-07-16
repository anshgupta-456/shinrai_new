---
name: shinrai-reconstruct-factory-drawings
description: Reconstruct SHINRAI Factory PDF or image drawing packages into complete, source-ordered, evidence-linked, editable, non-manufacturing review artifacts. Use for drawing review, page coverage, dimension extraction, provenance ledgers, conflict discovery, and document reconstruction before any geometry request.
---

# Reconstruct Factory Drawings

1. Require the product-bound `shinrai-drawing-reconstruction` execution skill. Stop as blocked if that reviewed implementation is unavailable; do not recreate its rasterizer, renderer, schemas, or scripts.
2. Process every attachment and every page in original order through that execution skill.
3. Preserve verbatim values separately from normalized values and record page or visible-region provenance, confidence, conflicts, and unresolved decisions.
4. Keep parts, orthographic views, revisions, quantities, materials, thickness, tolerances, bends, holes, notes, and process instructions distinct.
5. Produce only the reviewed evidence ledger, structured review data, and editable source-page HTML checkpoint owned by the execution skill.
6. Label every result `editable_review` and `non_manufacturing`.
7. Never create geometry, STEP, STL, DXF, quotation output, release records, or authorization.
8. Return extracted facts, inferred facts, conflicts, unresolved decisions, and the next review action.
