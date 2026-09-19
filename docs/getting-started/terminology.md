---
title: Terminology
tags:
  - getting-started
  - glossary
---

# Terminology

The words this team uses daily. The [Glossary](../glossary.md) is the full
alphabetical reference; this page groups the terms that matter most for orientation.

## Core concepts

TRUST (信頼)
: The product thesis: an AI whose every claim is verifiable. Delivered through
  **bbox-anchored citations** + **human approval**. "SHINRAI" literally means trust.

Moat
: The defensible core: **HMAC approve-then-send** + **Edu ⊥ Corp separation**. The
  AI drafts; a human approves; the backend cryptographically verifies the approval
  binds *this exact* payload. See [Authentication & Moat](../architecture/authentication.md).

Namespace (ns)
: The tenancy unit: `(tenant, product)`. Every DB row and every GBrain file is
  PK-bound to a namespace. GBrain files are named `ns-<sha256>.db`.

Bbox citation
: A retrieval result carrying a bounding box (`bbox`), page range, and char offsets
  so the frontend can highlight the exact rectangle on the source page.

## Products / SKUs

Corporate
: The enterprise SKU: mail, calendar, meetings, files, brain, approvals, assistant.

Education
: The schools SKU: AI grading + exam authoring. Zero external integrations.

Factory
: The manufacturing SKU: handwritten drawing → CAD → quote.

## Factory-specific

SketchIR
: The canonical intermediate representation for the Factory pipeline — a Pydantic
  model (`kernel/factory_kernel/ir.py`, schema `docs/sketchir-v1.schema.json`)
  describing units, entities, dimensions, features, and CAD ops. The crown jewel.

EUD (Engineering Understanding Doc)
: A richer AI-stage understanding representation (`vision/eud.py`) converted to
  strict SketchIR at a trust boundary. Gated by `FACTORY_EUD=1`.

Pipeline A
: The deterministic Factory extraction path (`vision/pipeline_a.py`). It always
  produces a candidate SketchIR; the vision model (Qwen3.5-9B) then looks at every
  drawing. Every drawing then reaches the vision model.

Trust invariant (Factory)
: **OCR owns numbers. Ink owns position. Models propose topology. The kernel decides.**
  When they can't be reconciled, the kernel fails closed to `needs_clarify` rather than
  emit wrong CAD (`merge.py`, `verify.py`). Live map:
  [`FACTORY-END-TO-END-PIPELINE.md`](../factory/FACTORY-END-TO-END-PIPELINE.md).

CAD emitters
: Three deterministic emitters from the same SketchIR: **CadQuery→STEP** (compile
  sidecar), **OpenSCAD→STL/PNG** (render sidecar), and a hand-rolled **DXF** emitter.

## Runtime / infra

Core BE / core-be
: The Node backend (`:3001`) — the moat, tenancy, memory, RAG orchestration, and
  audit boundary.

GBrain
: The graph-RAG retrieval service (`:8210`). "Graph" is DDL-only / env-gated in v1;
  today it is hybrid dense + BM25 + rerank.

Hermes
: The agent runtime ("soul") that runs tool-using assistant turns (`:8801-8805`).

AI appliance / gateway
: The on-prem model plane: an OpenAI-compatible gateway (`:8090`) fronting genius
  (Gemma 4 26B QAT + mmproj), fast lane, embed, and rerank servers.

Genius / fast lane
: `llm-genius` (`:8003`, the strong model) and `llm-fast` (`:8004`, utility calls
  like triage/summaries).

## Documents you'll hear referenced

STATUS.md
: One-glance current state + the exact next step. Read first on resume.

AGENTS.md
: The project brain — invariants, resume state, gotchas, decisions.

DESIGN-V2-SYNTHESIS.md
: The binding v2 design synthesis.

See the full [Glossary](../glossary.md) for everything else.
