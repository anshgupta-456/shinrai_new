---
name: shinrai-coordinate-factory-work
description: Coordinate a SHINRAI Factory job across source intake, editable drawing reconstruction, evidence audit, engineering review, and constrained CAD-request preparation. Use for Factory assistant requests spanning multiple stages or when the correct next product skill must be selected without granting approval or manufacturing authority.
---

# Coordinate Factory Work

1. Confirm the authenticated Factory project and enumerate every supplied source in original order.
2. Classify the requested stage without performing a later stage early:
   - use `shinrai-reconstruct-factory-drawings` for source-to-editable-review work;
   - use `shinrai-review-factory-engineering` for independent evidence and constraint audit;
   - use `shinrai-author-factory-cad-request` only after the required review artifacts exist.
3. Keep source evidence, normalized interpretation, assumptions, conflicts, reviewer advice, and operator decisions separate.
4. Use at most the two declared read-only reviewers when admission triggers require them. Keep the primary agent as sole writer.
5. Never interpret chat assent, a generated file, a reviewer report, or a UI draft as authorization.
6. Never release manufacturing data, quotation output, or exports. The isolated Factory signer and deterministic executor own consequence-bearing actions.
7. Return the completed stage, generated review artifacts, blockers, and one evidence-backed next action.
