---
name: shinrai-engineering-review
description: Audit a Factory design artifact against source evidence, constraints, workflow state, and release claims.
triggers:
  - "engineering review"
  - "verify this design"
  - "release gate"
  - "技術レビュー"
  - "設計を検証"
od:
  mode: prototype
  category: factory-engineering
---

# SHINRAI Engineering Review

Review the artifact as an independent verifier.

## Checks

1. Source coverage: every page, part, view, and instruction is accounted for.
2. Dimensional consistency: bounds, feature locations, counts, units, and tolerances agree.
3. Geometry consistency: the visual result matches the confirmed requirement model.
4. Claim integrity: concept, review-ready, deterministic CAD, manufacturing-ready, and quote-ready are not conflated.
5. Human gate: unresolved choices are explicit and block only the actions they affect.
6. Delivery quality: layout, keyboard use, responsive rendering, contrast, and error states are usable.

Return findings first, ordered by severity, with source references. End with exactly one gate: `blocked`, `review_required`, or `approved_for_next_stage`.
