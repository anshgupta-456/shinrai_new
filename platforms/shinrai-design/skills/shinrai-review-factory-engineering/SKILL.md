---
name: shinrai-review-factory-engineering
description: Independently audit a SHINRAI Factory editable review against ordered source evidence, dimensional constraints, interpretation scope, authorization boundaries, and delivery quality. Use after drawing reconstruction, for evidence conflicts, or before preparing a CAD request.
---

# Review Factory Engineering

1. Require the product-bound `shinrai-engineering-review` execution skill. Stop as blocked if it is unavailable.
2. Verify that every page, part, view, revision, and instruction is represented and traceable.
3. Check dimensions, units, material thickness, tolerances, bends, feature counts, coordinates, quantities, and part relationships for internal and source consistency.
4. Separate visible evidence from derived geometry, assumptions, reviewer advice, and unresolved operator decisions.
5. Reject unsupported hidden geometry, collapsed parts or views, envelope dimensions used as feature dimensions, and manufacturing claims.
6. Verify that outputs remain editable and explicitly non-manufacturing and that no model-controlled artifact is treated as human approval.
7. Return findings first in severity order with precise source references.
8. End with exactly one state: `blocked` or `review_required`.
