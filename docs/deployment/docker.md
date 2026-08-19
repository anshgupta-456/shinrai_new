---
title: Docker Deployment
tags:
  - deployment
  - docker
  - compose
---

# Docker Deployment

How the product plane is built and run with Docker Compose. The topology view lives in
[Architecture → Deployment](../architecture/deployment.md); this page is the hands-on
reference.

## Compose stacks

| Stack | File | Contents |
|---|---|---|
| **Product** | `deploy/product/docker-compose.yml` | gbrain ×2, core-be, core-fe, factory + render + compile, unlimited-ocr, cloudflared |
| **LLM stack** | `deploy/llm-stack/docker-compose.yml` | embed/rerank (and serving profiles) on `llm-stack-net` |
| **Ingest** | `projects/shinrai/ingest/docker-compose.yml` | ingest sidecar + PaddleOCR server on `ingest-net` (+ `shinrai-net`) |
| **ASR** | `projects/shinrai/asr/docker-compose.yml` | asr `:8211`, models mounted `:ro` |
| **SearXNG** | `deploy/searxng/docker-compose.yml` | on-prem web search `:8230` |
| **Factory (dev)** | `projects/shinrai/factory/deploy/docker-compose.yml` | render + api + frontend dev trio (omits compile/mesh — the product compose is authoritative) |

## Prerequisites

- Docker networks `shinrai-net` and `llm-stack-net` exist (external).
- `llm-embed` + `llm-rerank` healthy on `llm-stack-net`.
- The on-prem AI gateway exposes an OpenAI-compatible `/v1` on `:8090`
  (BE reaches raw llama-server ports `:8003`/`:8004` via `host.docker.internal`).
- Hermes runtimes bound on host loopback `:8801+` (BE reaches them via host-gateway).

## Bring-up

Full copy-paste order (models → hermes → compose → sidecars), including **SSH
to the workstation** and tunnels: [Start the stack (manual + SSH)](../RUNBOOK-STARTUP.md).

```bash
# one-time secrets
cp deploy/product/.env.example deploy/product/.env
# fill: SUPABASE_JWT_SECRET, SHINRAI_MOAT_SECRET, RUNTIME_KEY_CORPORATE, RUNTIME_KEY_EDUCATION, …

# the canonical path (also starts runtimes + runs smoke checks)
bash ops/ws-product-deploy.sh

# or raw compose
docker compose -f deploy/product/docker-compose.yml up -d --build
```

Parse-time fail-closed: missing `SUPABASE_JWT_SECRET`, `SHINRAI_MOAT_SECRET`,
`RUNTIME_KEY_*`, or `CLOUDFLARED_CREDENTIALS_FILE` aborts `docker compose` before
anything starts.

## Images worth knowing

| Image | Base | Notes |
|---|---|---|
| gbrain | `python:3.12-slim-bookworm` | non-root uid 10001; Sudachi dict baked at build (zero runtime egress) |
| core-be | `deploy/product/Dockerfile.be` | tsx runtime, no build step |
| core-fe | `deploy/product/Dockerfile.fe` | Next.js `standalone` output |
| unlimited-ocr | `nvidia/cuda:12.9.0-cudnn-runtime` | `gpus: all`; weights mounted `:ro` from `SHINRAI_UOCR_MODEL_DIR`; published `:9011` to avoid the shared `:9010` |
| factory-render | `factory/render/Dockerfile` | OpenSCAD + xvfb (GPL isolated) |
| factory-compile | `factory/compile/Dockerfile` | CadQuery/OCCT |

## Volumes (state that must survive)

`gbrain-data`, `factory-gbrain-data` (per-namespace brains), `be-data`
(`shinrai.db` + `factory/shinrai.db`), `factory-jobs`, `factory-render`,
`factory-compile`. Back these up — see the restic doctrine in
[Production](production.md).

## Health & smoke

```bash
docker ps --format 'table {{.Names}}\t{{.Status}}'
curl -s localhost:3001/health   # core-be: version + boot marker shinrai-be-p9
curl -s localhost:8210/health   # gbrain: embed/rerank capability flags
curl -s localhost:8420/health   # factory: sidecar urls + job counts
```

`ops/browser-*-verify.mjs` scripts run the Playwright browser smoke against the live app.

## Related

- [Architecture → Deployment](../architecture/deployment.md) — topology + SKU overlays
- [GPU](gpu.md) · [Production](production.md) · [Configuration](configuration.md)
