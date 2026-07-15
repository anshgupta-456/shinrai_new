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
2. Invoke the immutable reconstruction runner once for each attachment, in the order supplied. It validates the source, rasters every PDF page through `pdftoppm -png -r 220` (or stages a supported source image), sends the complete ordered page set to the private SHINRAI Factory genius in one bounded multimodal analysis, validates exact page coverage, writes the evidence ledger and review JSON atomically, and invokes the trusted renderer.

   The multimodal pass can exceed the shell tool's 120-second default. When invoking this command with the `bash` tool, always set the tool input `timeout` to `900000` milliseconds. Do not run the command with the default timeout and do not wrap it in a shell `timeout` process.

```bash
node /app/skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs \
  --source <source.pdf-or-image> \
  --locale <en-or-ja>
```
3. Treat a successful runner invocation as the terminal tool call for that attachment. Do not separately raster pages, open page images with the conversational vision tool, synthesize custom review JSON, or rerun the renderer. Those legacy multi-turn actions defeat the Factory genius latency boundary and can split evidence across changing context. If the tool reports a timeout, do not improvise around it; retry the same runner once with the required `timeout: 900000` tool input.
4. Confirm from the runner's final JSON line that every source page was inspected, the result is `editable_review`, and `manufacturing` is `false`. Every value in the review points back to a document page and visible region or label.

Do not skip a blank-looking, repeated, or cover page. Record what it contains and whether it changes the interpretation.

Read quantity notation in manufacturing context. A multiplication mark before a numeral, such as `x 1`, `X1`, or `× 1枚`, normally means quantity one; it is not an unknown variable. Preserve the verbatim glyph in the ledger, extract the adjacent numeric count, and lower confidence only when the numeral itself is visually unclear.

Read sheet-thickness notation in manufacturing context. Expressions such as `SUS 2B t 3mm`, `t3`, or `板厚3` identify a nominal 3 mm sheet thickness. A handwritten lowercase `t` must not be read as `±`; record a tolerance only when an explicit plus/minus glyph and tolerance value are visibly attached to a dimension. Preserve the verbatim mark and lower confidence if its shape remains genuinely unclear.

## Required artifact

Do not read `template.html`, `render-review.mjs`, or `references/checklist.md`; this skill is the complete execution contract and the immutable renderer owns the implementation. Reading those files wastes the document-analysis context.

The immutable reconstruction runner writes `.factory/evidence-ledger.md`, `.factory/review-data.json`, and invokes the renderer. Its validated review JSON uses this exact top-level shape:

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

This skill ends with the editable source-page review. Do not create geometry, meshes, STEP, DXF, manufacturing CAD, release records, or quotation output in this run. After the review artifacts exist, the separate `shinrai-parametric-cad` skill may author only `.factory/cad-request.json`; direct password re-confirmation and the isolated deterministic executor are required for draft STEP/STL generation. Finish with a concise list of extracted facts, inferred facts, contradictions, and unresolved decisions.

Ask the operator only to describe revisions or resolve an evidence conflict. A chat phrase, HTML control, model response, or project file cannot authorize CAD generation; only the isolated browser signer can do so.

The immutable runner validates exact page coverage; the renderer validates the review schema, embeds every staged source page, and supplies the trusted editable controls and browser-local state behavior. A successful reconstruction-runner invocation is the terminal tool call. Do not read, inspect, list, grep, chmod, rerasterize, rewrite, or otherwise touch the generated HTML or staged pages afterward. Immediately return the concise completion summary from the runner result.

Call source-supported values `extracted facts for editable review`, not authorized or released facts.
