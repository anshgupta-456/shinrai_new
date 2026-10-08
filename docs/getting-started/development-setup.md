---
title: Development Setup
tags:
  - getting-started
  - dev
---

# Development Setup

This page gets the **product shell** (backend + frontend) running locally. The
model plane (genius, embed, rerank) and GPU services run on the workstation; for
most product work you can point at a running GBrain or stub the AI calls.

!!! tip "Bring the whole stack up"
    For a copy-paste **manual start** (Windows) and **SSH start** (workstation or
    a generic Linux GPU box), use
    [Start the stack (manual + SSH)](../RUNBOOK-STARTUP.md).

!!! note "Two-machine model"
    The canonical dev split is a **thin dev terminal** (edit, typecheck, unit tests,
    git) + a GPU box that runs the models. You do **not** need a GPU to work on the
    backend, frontend, or the deterministic Factory kernel.

!!! warning "2026-10-03 — the GPU box changed; the H200/WS steps below are retired"
    The workstation `shristyverse-win` (RTX 6000 Ada 48 GB) and the H200 (`192.168.2.69`,
    account expired 2026-09, still unreachable) are **not** the current model plane. It now
    runs on **`saveenas@192.168.30.206`** (Linux, RTX 2060 SUPER 8 GB + RTX 3060 12 GB), brought
    up with one command — see `ops/SHINRAI-ONE-COMMAND.md`:
    `SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-laptop-plane-up.sh`. The "genius"
    role currently resolves to Qwen3.5-9B-vision (tunnelled to local `:8910`), not the 26B-A4B QAT
    model the port table below assumes — the saveenas box's GPUs can't hold the 26B. The
    [`RUNBOOK-STARTUP.md`](../RUNBOOK-STARTUP.md) manual/SSH steps below predate this pivot too.

## Prerequisites

| Tool | Version | For |
|---|---|---|
| Node.js | ≥ 20 (LTS) | `BE/`, `frontend/` |
| npm | bundled | JS deps |
| Python | 3.11–3.13 | `brain/`, `ingest/`, `asr/`, `factory/` |
| [uv](https://docs.astral.sh/uv/) | latest | Python deps (exact-pinned; `uv.lock`) |
| Docker + Compose | latest | full-stack / GPU services |
| OpenSCAD, CadQuery | see sidecars | Factory CAD emit (only for factory work) |

## Backend (`BE/`) — port 3001

```bash
cd projects/shinrai/BE
npm install
export SHINRAI_DB_PATH=/tmp/shinrai-dev.db
export SUPABASE_JWT_SECRET=dev-secret-at-least-32-characters-long
npm run dev
```

Optional wiring (only what you need):

```bash
export SHINRAI_BRAIN_URL=http://127.0.0.1:8210      # GBrain search + grounding
export SHINRAI_INGEST_URL=http://127.0.0.1:8209     # doc ingest
export SHINRAI_FACTORY_URL=http://127.0.0.1:8420    # factory jobs
export SHINRAI_GENIUS_URL=http://127.0.0.1:8003/v1  # on-prem genius model
```

## Frontend (`frontend/`) — port 3137

```bash
cd projects/shinrai/frontend
npm install
export CORE_API_PROXY_TARGET=http://127.0.0.1:3001   # proxy /agent/* to the BE
npm run dev
```

Open <http://localhost:3137>. The frontend rewrites `/agent/*` to the BE.

!!! tip "Dev login"
    Set `SHINRAI_ALLOW_DEV_LOGIN=1` to enable `/api/dev-login`, which mints a JWT for
    an allow-listed demo tenant so you can skip real auth. **Never** enable this in
    production — it is fail-closed OFF by default.

## Python services

Each Python service uses `uv` against its pinned lockfile. Example (GBrain):

```bash
cd projects/shinrai/brain
uv sync
export SHINRAI_EMBED_URL=http://127.0.0.1:8220
export SHINRAI_RERANK_URL=http://127.0.0.1:8221
export SHINRAI_GBRAIN_DATA=/tmp/gbrain-data
uv run uvicorn shinrai_gbrain.server:app --port 8210
```

Ingest (`:8209`), ASR (`:8211`), and Factory API (`:8420`) follow the same pattern
(`uv sync` → `uv run uvicorn <pkg>.server:app --port <port>`). See each service's
README and the [Configuration reference](../deployment/configuration.md) for the
full env-var matrix.

## Full stack via Docker

To bring up the whole product plane the way the workstation does:

```bash
cp deploy/product/.env.example deploy/product/.env   # fill secrets once
bash ops/ws-product-deploy.sh
```

This is documented in [Deployment → Docker](../deployment/docker.md). The compose
file also expects `shinrai-net` and `llm-stack-net` networks plus healthy
`llm-embed` / `llm-rerank` and an OpenAI-compatible gateway on `:8090`.

## Verification gates

Before committing, run the local gates for the surface you touched:

```bash
# Backend / frontend
npm run typecheck
npm run test:unit

# Python services
uv run pytest
```

The workstation additionally runs browser smoke checks (Playwright) against the live
app — see [Developers → Testing](../developers/testing.md).

## Platform documentation (MkDocs)

Engineering docs for this site live under `docs/` and build with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/).

!!! tip "Already have mkdocs?"
    If `mkdocs --version` works, skip install and run **`mkdocs serve`** from the
    repo root. Open **http://127.0.0.1:8000** — **Pipelines → Meetings → SHINRAI Meet**
    is the GMeet companion / in-person guide; **Workflow** is the ASR → minutes pipeline.

**Windows (recommended — isolated venv, Python 3.13):**

```powershell
# From repo root (D:\...\SHINRAI)
.\scripts\docs-serve.ps1 -Install   # once: creates .venv-docs + pip install
.\scripts\docs-serve.ps1            # every time: live preview
```

**Manual install (any OS):**

```bash
python -m venv .venv-docs
# Windows: .\.venv-docs\Scripts\Activate.ps1
# macOS/Linux: source .venv-docs/bin/activate
python -m pip install -U pip
pip install -r requirements-docs.txt
mkdocs serve
```

**Build static site** (outputs to `./site`):

```bash
mkdocs build
```

!!! note "Python version"
    Product Python services target **3.11–3.13**. MkDocs usually works on **3.14** if
    already installed globally, but use **3.13** for a fresh docs venv if `pip install`
    misbehaves. A `KeyboardInterrupt` during `pip install` means the command was
    cancelled (Ctrl+C) — rerun and let it finish.

## Next

- [Coding Guidelines](../developers/coding-guidelines.md)
- [Adding a Service](../developers/adding-service.md)
- [Configuration reference](../deployment/configuration.md)
