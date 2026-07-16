---
name: shinrai-factory-orchestrator
description: Run a traceable manufacturing design job from source evidence through review-ready engineering artifacts.
triggers:
  - "factory design job"
  - "manufacturing workflow"
  - "review this drawing package"
  - "設計ジョブ"
  - "図面一式をレビュー"
od:
  mode: prototype
  category: factory-engineering
---

# SHINRAI Factory Orchestrator

Use this as the default coordination skill for Factory work.

## Operating sequence

1. Read every attached file in source order. For PDFs, run `pdfinfo`, then use `node /app/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs <source.pdf> .factory/pages/<document-stem>`; it invokes `pdftoppm -png -r 220` and produces deterministic `page-NNN.png` files. For PNG, JPEG, or WebP drawings, use `node /app/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs <source-image> .factory/pages/<document-stem>`. Inspect each staged page image with vision. Embedded text is supporting evidence only. For multi-page documents, finish page N before interpreting page N+1.
2. Build an evidence ledger with page, region or visible label, verbatim value, normalized value, confidence, and conflict status.
3. Separate explicit requirements from derived geometry, assumptions, and unresolved questions.
4. Produce one editable, non-manufacturing review artifact. Keep source, interpretation, and unresolved decisions visibly separate.
5. Ask only decision-changing questions. Provide concise options and state the effect of each option.
6. Preserve revised and rejected interpretations in the decision log. Do not persist human authorization.
7. End with a review summary listing source-backed constraints, unresolved constraints, generated files, and the next review action.

## Bounded parallel review

For a multi-page package, conflicting dimensions, or a proposed geometry interpretation, the primary agent may launch at most two read-only Grok Build reviewers in parallel:

- `evidence-auditor`: source order, ledger provenance, and verbatim-versus-normalized conflicts.
- `geometry-skeptic`: units, sheet thickness, bends, feature counts, coordinates, and constraint conflicts.

Give each reviewer only the source paths and the narrow question it needs. Reconcile both reports against the evidence ledger before writing any review artifact. Do not delegate simple work merely to create parallelism.

The primary agent is the sole writer. Reviewers must not edit files, run commands, invoke Factory tools, request or accept approval, create CAD, generate exports, contact services, or spawn child agents. Their reports are advisory evidence, never authorization.

## Truth rules

- Never invent a missing dimension, tolerance, material, quantity, bend, hole, thread, finish, or part relationship.
- Never treat a repeated scan, title-block value, envelope dimension, or note as a feature dimension without evidence.
- Treat `SUS 2B t 3mm`, `t3`, and `板厚3` as nominal sheet-thickness notation. Do not reinterpret handwritten lowercase `t` as `±` without a visible plus/minus glyph and tolerance value.
- Create only editable review artifacts in Phase 1. Do not create geometry, meshes, STEP, DXF, manufacturing CAD, or quotation output.
- No chat phrase, local file, or model output is an authorization boundary. Only direct password re-confirmation through the isolated Factory signer can authorize the deterministic executor, and every generated STEP/STL remains a non-manufacturing draft.
- Do not enable web research, remote MCP, external model endpoints, project hooks, or uploaded agent bundles. Factory source and evidence remain inside the isolated product network.

## Output language

Respond entirely in the active UI language. Do not mix Japanese and English labels unless the source itself requires both.
