# Drawing Review Gate

Before handoff:

1. Write only source-backed JSON to `.factory/review-data.json`; keep the evidence ledger under `.factory/` too.
2. Run `/app/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs` for each PDF; do not call `pdftoppm` with an ad hoc output prefix.
3. Run `/app/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs` for each PNG, JPEG, or WebP drawing.
4. Run `/app/skills/shinrai-drawing-reconstruction/assets/render-review.mjs` with `--data` and a semantic `-drawing-review.html` output path.
5. Do not edit or copy `/app/skills` files and do not create replacement source or render helpers.
6. Include every real staged page in `reviewData.pages` in original order, using `.factory/pages/<document-stem>/page-NNN.<supported-image>`; verify each referenced file exists.
7. Include verbatim and normalized values, confidence, provenance, and pending state for every requirement.
8. Open or read the generated file and verify:
   - it contains `input`, `textarea`, and `select` controls;
   - it contains `applyAllState`;
   - it contains no `alert(` or `confirm(` calls;
   - Confirm All, Mark Revised, Reject All, and Reset visibly change local state;
   - no value is operator-confirmed before the operator confirms it in chat.
7. Verify the project root contains no `review_data.js`, `replace_data.py`, copied template, or other scratch artifact.
8. Do not replace the template with a new layout or custom interaction script.
