# SHINRAI — the product

Bilingual (JA+EN) on-prem agentic workspace for Japanese enterprises. Corporate + Education SKUs share one codebase with namespace separation.

Live: [shinrai.shristyverse.com](https://shinrai.shristyverse.com)

## Contents

| Path | Role |
|------|------|
| `BE/` | Express API, moat gate, agent proxy, files, ingest routing |
| `frontend/` | Next.js shell (Assistant, Email, Brain, Files, Approvals, Education) |
| `brain/` | GBrain — ns-scoped hybrid RAG (FTS + dense + rerank) |
| `ingest/` | Document parse sidecar (LiteParse, ODL, OCR) |
| `agents/` | Hermes runtime overlay, moat signer, personas, kaizen |
| `events/` | Shared SSE protocol (`protocol.ts`) |
| `deploy/` | Docker compose, llm-stack, product images |
| `docs/` | Product architecture, citation viewer, local run |

The workstation root (`shinrai-ws` on Mac / WS) also contains `ops/` (deploy scripts), repo-level `docs/`, `STATUS.md`, and `AGENTS.md`.

## Prerequisites

- Node.js 20+
- Python 3.12+ with `uv` (BE tests, ingest, brain)
- Docker (full stack on WS)

## Quick start (local dev)

```bash
# Backend
cd BE && npm install && npm run dev

# Frontend (proxies /agent → BE)
cd frontend && npm install && npm run dev
```

Set `SHINRAI_BRAIN_URL` and runtime URLs per `docs/LOCAL-DEV.md`.

## Citation viewer

Sources and Brain search open the stored PDF original with **quote-based text-layer highlights** (pdf.js `TextLayer` + fuzzy quote match). See `docs/CITATION-VIEWER.md`.

## Tests

```bash
cd BE && npm test
cd frontend && npm run typecheck
```
