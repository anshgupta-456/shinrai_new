---
name: shinrai-drawing-reconstruction
description: Reconstruct scanned or handwritten engineering documents as evidence-linked, editable review artifacts.
triggers:
  - "reconstruct drawing"
  - "drawing review"
  - "dimension extraction"
  - "図面再現"
  - "寸法抽出"
od:
  mode: prototype
  category: factory-engineering
---

# SHINRAI Drawing Reconstruction

## Required source pass

Before writing any review artifact:

1. List every attachment in the order supplied.
2. For each PDF, run `pdfinfo` and record page count, page size, and rotation.
3. Raster every page through the immutable helper below. It invokes `pdftoppm -png -r 220`, caps pathological page dimensions, validates the PDF page count, and atomically writes zero-padded page names.

```bash
node /app/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs \
  <source.pdf> \
  .factory/pages/<document-stem>
```
4. For a PNG, JPEG, or WebP source, stage it as page 1 through the immutable image helper:

```bash
node /app/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs \
  <source-image> \
  .factory/pages/<document-stem>
```
5. Resolve the project root once with `pwd`. Read every generated page image with vision using the exact absolute path `<project-root>/.factory/pages/<document-stem>/page-NNN.<supported-image>`. Never pass `/.factory/...` or a relative path to the vision read tool. Read pages in strict numerical order, finish the evidence notes for page N before opening page N+1, and carry source-backed context forward without copying uncertain context forward as fact.
6. Use `pdftotext -layout` only as a secondary PDF text lane. Empty text from a scanned page is expected and must never stop the visual pass.
7. Write `.factory/evidence-ledger.md` before the HTML review. Every value in the review must point back to a document and page, with a visible region or label when available.

Do not skip a blank-looking, repeated, or cover page. Record what it contains and whether it changes the interpretation.

Read quantity notation in manufacturing context. A multiplication mark before a numeral, such as `x 1`, `X1`, or `× 1枚`, normally means quantity one; it is not an unknown variable. Preserve the verbatim glyph in the ledger, extract the adjacent numeric count, and lower confidence only when the numeral itself is visually unclear.

Read sheet-thickness notation in manufacturing context. Expressions such as `SUS 2B t 3mm`, `t3`, or `板厚3` identify a nominal 3 mm sheet thickness. A handwritten lowercase `t` must not be read as `±`; record a tolerance only when an explicit plus/minus glyph and tolerance value are visibly attached to a dimension. Preserve the verbatim mark and lower confidence if its shape remains genuinely unclear.

## Required artifact

Do not read `template.html`, `render-review.mjs`, or `references/checklist.md`; this skill is the complete execution contract and the immutable renderer owns the implementation. Reading those files wastes the document-analysis context.

After the final page vision read, the next tool call must write `.factory/evidence-ledger.md`. Then write `.factory/review-data.json` and invoke the renderer. Do not narrate, summarize, claim completion, or repeat inspection between those tool calls. Use this exact top-level JSON shape:

```json
{
  "documentId": "source filename without extension",
  "title": "source-backed drawing title",
  "locale": "en",
  "metadata": ["source-backed metadata string"],
  "pages": [{"label": "Page 1", "src": ".factory/pages/<document-stem>/page-001.png"}],
  "requirements": [{
    "id": "requirement-1",
    "label": "requirement name",
    "verbatim": "source value",
    "normalized": "normalized value",
    "confidence": "medium",
    "provenance": "Page 1, visible region",
    "state": "pending"
  }],
  "conflicts": [],
  "decisions": []
}
```

`metadata` must be an array of strings, never an object. Write the source-backed data as JSON to `.factory/review-data.json`, including `locale: "en"` or `locale: "ja"` to match the active UI language, then render the semantic `-drawing-review.html` output with the immutable helper:

```bash
node /app/skills/shinrai-drawing-reconstruction/assets/render-review.mjs \
  --data .factory/review-data.json \
  --output <document-stem>-drawing-review.html
```

Never edit or copy files under `/app/skills`. Never create a custom replacement script. The renderer preserves the trusted rendering and edit-state code, validates pending review state, escapes untrusted source text, and writes the final artifact atomically.

Use only the immutable executable helpers under `/app/skills/shinrai-drawing-reconstruction/assets`. Never probe or read `.od-skills`, `/app/.od-skills`, workspace copies of `assets` or `references`, or any other discovered skill snapshot.

Every `reviewData.pages[].src` must point to the real staged page using `.factory/pages/<document-stem>/page-NNN.<supported-image>`. Keep page names zero-padded and verify each file exists before rendering; the renderer rejects missing, duplicate, non-padded, remote, unsupported, or symbolic-link page sources.

Create one self-contained HTML review file that makes the source readable and the interpretation editable.

The artifact must include:

- page navigation in original order;
- source-page reference beside the reconstruction;
- parts, views, notes, dimensions, tolerances, materials, finishes, quantities, and process instructions;
- an editable dimension and requirement table using real `input`, `textarea`, or `select` controls;
- confidence and provenance for every extracted engineering value;
- conflict and ambiguity lists;
- explicit Mark Revised, Reject, and Reset controls that visibly update a browser-local edit state; do not use alert-only or inert placeholder buttons, and do not present local state as authorization;
- visible `editable_review` and `non_manufacturing` labels on the review artifact.

Keep intermediate data and the evidence ledger under `.factory/`. The only new user-facing file from this step must be the semantic `-drawing-review.html` artifact. Do not leave `review_data.js`, `replace_data.py`, copied templates, or other scratch files in the project root.

Embed or link every page raster beside its reconstruction so the operator can compare them without changing screens. Keep every source page at readable scale and preserve the original page order.

## Geometry discipline

- Keep each part and each orthographic view separate.
- Link dimensions only to visible geometry or an explicit note.
- Preserve units exactly and add a normalized value in a separate field.
- Do not collapse multiple parts, pages, revisions, or views into one plate.
- Do not convert an overall height into material thickness.
- Hole count requires visible centers, a complete pitch pattern, or an explicit count note.

## Completion boundary

Phase 1 ends with the editable source-page review. Do not create geometry, meshes, STEP, DXF, manufacturing CAD, release records, or quotation output. Issue #22 blocks downstream concept activation until an isolated human-approval signer exists; this baseline contains no authorization path. Finish with a concise list of extracted facts, inferred facts, contradictions, and unresolved decisions.

Ask the operator only to describe revisions or resolve an evidence conflict. A chat phrase, HTML control, model response, or project file cannot authorize advancement in this baseline.

Before finishing, inspect the generated HTML and verify all of the following:

- every extracted value has editable form control markup;
- Mark Revised, Reject, and Reset controls change only the visible browser-local edit state;
- the source page is rendered at a readable scale beside the reconstruction;
- every quantity was checked for `x`, `X`, or `×` prefix notation followed by a numeric count;
- no requirement or review is labeled as human-authorized;
- the generated HTML contains no `alert(` or `confirm(` calls and retains the template's `applyAllState` implementation.
- the project root contains no renderer scratch files or copied template assets.

Call source-supported values `extracted facts for editable review`, not authorized or released facts.
