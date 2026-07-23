# Drawing Review Boundary

Before handoff:

1. Write only source-backed JSON to `.factory/review-data.json`; keep the evidence ledger under `.factory/` too.
2. Run `/app/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs` for each PDF; do not call `pdftoppm` with an ad hoc output prefix.
3. Run `/app/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs` for each PNG, JPEG, or WebP drawing.
4. Run `/app/skills/shinrai-drawing-reconstruction/assets/render-review.mjs` with `--data` and a semantic `-drawing-review.html` output path.
5. Do not edit or copy `/app/skills` files and do not create replacement source or render helpers.
6. Include every real staged page in `reviewData.pages` in original order, using `.factory/pages/<document-stem>/page-NNN.<supported-image>`; verify each referenced file exists.
7. Include verbatim and normalized values, confidence, provenance, and pending state for every requirement.
   - Use exact CAD-ready tokens where supported: `dim(ref)=N mm` for `length|legA|legB|thickness|depth|outer.width|outer.height`, `face=...; count=N; diameter=N; centers=[(x,y),...]`, or `face=...; count=N; diameter=N; longitudinal=[N,...]; offsetFromBend=N`. On an L-angle, `legA` is top/horizontal and `legB` is vertical regardless of magnitude. An overall face span split into two adjacent segments is a face size plus complementary bend/free-edge hole offsets, not three alternative face sizes.
   - Bare `R`, `C`, `M`, `Ø`/`φ`, corner, chamfer, thread, tap, and Japanese-equivalent callouts are geometry. Keep unsupported geometry unresolved; never silently classify it as reference-only.
8. Open or read the generated file and verify:
   - it contains `input`, `textarea`, and `select` controls;
   - it contains `reviewIsResolved`, the product-local review API path, and a stale `baseReviewSha256` guard;
   - it contains no `alert(` or `confirm(` calls;
   - there is no bulk-confirm or bulk-revise action;
   - any added requirement uses an `operator-<UUID>` ID, `operator-confirmed` confidence, Revised state, and non-empty verbatim/normalized/provenance fields;
   - conflicts and decisions require a non-empty recorded resolution before removal;
   - Save Reviewed Evidence remains disabled in effect until every requirement is Confirmed or Revised and no issue remains;
   - the review commit is distinct from CAD generation approval and manufacturing authorization.
9. Verify the project root contains no `review_data.js`, `replace_data.py`, copied template, or other scratch artifact.
10. Do not replace the template with a new layout or custom interaction script.
