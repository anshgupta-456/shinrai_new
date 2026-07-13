---
name: shinrai-engineering-review
description: Audit an editable Factory review artifact against source evidence, constraints, and scope claims.
triggers:
  - "engineering review"
  - "verify this design"
  - "review boundary"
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
3. Interpretation consistency: each normalized value remains linked to the source page and verbatim evidence.
4. Claim integrity: every artifact remains editable and explicitly non-manufacturing.
5. Authorization boundary: issue #22 remains blocking; no model output or same-process file is treated as a human decision.
6. Delivery quality: layout, keyboard use, responsive rendering, contrast, and error states are usable.

Return findings first, ordered by severity, with source references. End with exactly one review state: `blocked` or `review_required`.
