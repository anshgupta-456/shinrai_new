---
name: shinrai-author-factory-cad-request
description: Author a constrained, evidence-linked SHINRAI Factory CAD request for the isolated human signer and deterministic executor. Use only after drawing reconstruction and engineering review are complete, for supported constant-depth draft geometry that remains non-manufacturing.
---

# Author Factory CAD Request

1. Require the product-bound `shinrai-parametric-cad` execution skill. Stop as blocked if it is unavailable; do not recreate its JSON contract or geometry tooling.
2. Verify the project intake, evidence ledger, structured review data, editable HTML checkpoint, and engineering review belong to the same Factory project and source revision.
3. Use only dimensions and topology tied to visible evidence. Record explicit assumptions and unresolved decisions separately.
4. Permit only the bounded geometry supported by the execution skill. Never approximate unsupported bends, assemblies, threads, freeform surfaces, hidden features, or missing dimensions.
5. Author only `.factory/cad-request.json` through the execution skill and validate it after writing.
6. Never run CAD software or create STEP, STL, DXF, GLB, quotation, release, or manufacturing output.
7. Never treat operator chat, model output, a project file, or reviewer advice as approval.
8. State that direct password re-confirmation through the isolated Factory signer is required and that any separately generated artifact remains `draft_non_manufacturing`.
