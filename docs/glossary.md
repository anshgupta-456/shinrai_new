---
title: Glossary
tags:
  - glossary
  - reference
---

# Glossary

Alphabetical reference for SHINRAI terms, services, and acronyms. See
[Terminology](getting-started/terminology.md) for the grouped orientation version.

| Term | Definition |
|---|---|
| **ASR** | Automatic Speech Recognition. SHINRAI's voice→text sidecar (`:8211`), Whisper-family models. See [services/asr](services/asr.md). |
| **AP242** | The STEP application protocol CadQuery exports for Factory B-Rep solids. |
| **Bbox** | Bounding box. A rectangle `[x0,y0,x1,y1]` in PDF point space (top-left origin) anchoring a citation to a source page. |
| **BM25** | Lexical ranking function used by GBrain's FTS5 keyword lane (Sudachi-tokenized for Japanese). |
| **bge-m3 / bge-reranker** | The embedding (`llm-embed`) and reranking (`llm-rerank`) models GBrain uses. |
| **CadQuery** | Python CAD library (OpenCASCADE/OCCT backed) that emits **STEP** in the Factory compile sidecar (`:8422`). |
| **Citation** | A retrieval result linked back to its source with page + bbox + char offsets. The TRUST substrate. |
| **Clarify / needs_clarify** | Factory terminal state when extraction can't be trusted; the operator is asked instead of emitting wrong CAD. |
| **Core BE / core-be** | The Node backend (`:3001`): moat, tenancy, memory, RAG orchestration, audit boundary. |
| **DXF** | 2D CAD interchange format; Factory emits R12 ASCII DXF via a hand-rolled emitter (`emit_dxf.py`). |
| **Degraded mode** | GBrain's honest fallback behavior: embed-down → BM25-only; rerank-down → RRF order. |
| **EUD** | Engineering Understanding Doc — the richer Factory AI-stage IR (`vision/eud.py`) converted to strict SketchIR at a trust boundary. |
| **Factory** | The manufacturing SKU: drawing → SketchIR → CAD → quote. |
| **Fast lane** | The utility model (`llm-fast` `:8004`) for triage, summaries, suggestions. |
| **FTS5** | SQLite full-text search extension backing GBrain's BM25 lane. |
| **GBrain** | SHINRAI's ns-gated hybrid RAG retrieval service (`:8210`) with bbox citations. |
| **GD&T** | Geometric Dimensioning & Tolerancing. Deferred beyond Factory v1 (plates/holes/extrude). |
| **Genius** | The strong on-prem model (`llm-genius` `:8003`): Gemma 4 26B-A4B QAT + mmproj. |
| **Hermes** | The agent runtime ("soul") that runs tool-using assistant turns (`:8801-8805`). |
| **HMAC moat** | Approve-then-send: outward actions are staged into an HMAC token a human must approve before execution. |
| **Ingest** | The stateless doc-ingest sidecar (`:8209`) producing page-anchored chunks + tables. |
| **LiteParse** | The text-extraction adapter (2.0.7) ingest uses for pdf/office/image/pptx. |
| **mmproj** | Multimodal projector weights that give a text model vision (used by genius + factory vision). |
| **Namespace (ns)** | Tenancy unit `(tenant, product)`; DB rows + GBrain files are PK-bound to it. |
| **ODL** | The table-extraction adapter (2.4.7) ingest runs as a bounded subprocess (opt-in). |
| **OpenSCAD** | Script-based CAD; the Factory render sidecar (`:8421`) uses it (headless via `xvfb-run`) for STL + PNG preview. |
| **PaddleOCR** | The CPU OCR engine in `ocr-server/` (`:8829`). |
| **Pipeline A** | Deterministic Factory extraction that skips the VLM when confidence ≥ 0.72. |
| **PixelRAG** | Doc lane fusing Unlimited-OCR baseline with per-page Qwen9B vision. |
| **RRF** | Reciprocal Rank Fusion (k=60) merging GBrain's dense + BM25 result lists. |
| **SKU** | A shippable product: Corporate, Education, or Factory. |
| **SketchIR** | The canonical Factory intermediate representation (Pydantic; `sketchir-v1.schema.json`). |
| **STEP** | ISO 10303 CAD solid interchange; Factory emits AP242 via CadQuery. |
| **Sudachi** | Japanese morphological tokenizer used for GBrain's FTS5 BM25 lane. |
| **Supabase JWT** | HS256 JWT auth scheme (shared `SUPABASE_JWT_SECRET`) used by FE ↔ BE. |
| **TRELLIS.2** | Optional neural mesh model producing a GLB reference preview (GPU-gated, off by default). |
| **TRUST (信頼)** | The product thesis and name: verifiable AI via citations + human approval. |
| **Unlimited-OCR** | baidu VLM OCR (`:9010`/`:9011`, GPU) producing markdown from documents. |
| **VLM** | Vision-Language Model (e.g. Gemma + mmproj) used for drawing/vision understanding. |
| **xvfb** | Virtual framebuffer letting OpenSCAD render headless in the render sidecar. |
