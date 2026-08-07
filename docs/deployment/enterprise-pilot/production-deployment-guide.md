---
title: Production Deployment Guide — Laptop + H200
description: Era B production-like topology for enterprise pilot (Product WS unused).
date: 2026-08-08
status: binding-ops
---

# Production Deployment Guide

> **Topology of record for this pilot:** Laptop (or client CPU appliance) product plane + H200 AI plane.  
> **Product WS (`shristyverse-win`):** unused — never required.  
> **Plugin Runtime / Marketplace:** closed.

## 1. System architecture

```mermaid
graph TB
  subgraph CLIENT["Users"]
    BR[Browser FE]
    DESK[Desktop Experience]
  end
  subgraph PRODUCT["Product plane — laptop / client CPU"]
    RP[Reverse proxy TLS]
    FE[core-fe :3137]
    BE[core-be :3001]
    GB[GBrain :8210]
    HM[Hermes :8801+]
  end
  subgraph AI["AI plane — H200"]
    SIL[SIL :8700]
    SP[Spark :8900]
    GEN[Genius proxy :8910]
    OCR[Unlimited-OCR :9010]
    ASR[ASR :8211]
    ING[Ingest :8209]
  end
  BR --> RP --> FE
  BR --> RP --> BE
  DESK --> BE
  BE --> HM
  BE --> GB
  BE -->|SIL_INTEL_TOKEN| SIL
  BE -->|bearer| SP
  GB -->|embed/rerank| SP
  SIL --> SP
  BE --> OCR
  BE --> ASR
  BE --> ING
  GEN --> SP
```

**Path law (frozen):** Desktop → Core → WR → Pipeline → Recipe → Tool → ToolPort → SIL → Spark.

## 2. Deployment topology options

| Profile | Product plane | AI plane | Ingress |
|---|---|---|---|
| **A — Laptop + H200 tunnel (pilot default)** | Windows laptop processes / optional Docker | H200 loopback + SSH LocalForward | Loopback + optional nginx |
| **B — Client on-prem appliance** | `deploy/product` Compose on CPU box | Co-host or adjacent GPU box (Spark) | cloudflared or site nginx |
| **C — Historical single WS** | Product WS | Same host llm-stack | cloudflared — **not for this pilot** |

Use **Profile A** for the enterprise pilot package. Profile B is the client-site target shape (`docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`).

## 3. Ports

### Product plane (loopback only unless behind RP)

| Port | Service | Public? |
|---|---|---|
| 3137 | Frontend | Via RP only |
| 3001 | Core BE | Via RP only |
| 8210 | GBrain | **Internal** |
| 8801 | Hermes corporate | **Internal** |
| 8802 | Hermes education | **Internal** (if SKU) |
| 8805 | Hermes factory | **Internal** (if SKU) |

### AI plane (H200 loopback; tunnel to product)

| Port | Service | Notes |
|---|---|---|
| 8900 | Spark gateway | Bearer required |
| 8910 | Genius OpenAI proxy | Bearer / API key |
| 8700 | SIL | `SIL_INTEL_TOKEN` |
| 9010 | Unlimited-OCR | |
| 8211 | ASR | |
| 8209 | Ingest | |
| 8829 | Paddle OCR | Optional |
| 8220 | Standalone embed | **N/A Era B** (Spark owns embed) |

Tunnel script: `ops/h200-spark-laptop-tunnel.sh`.

## 4. Firewall rules

**Product host**

| Direction | Rule |
|---|---|
| IN | 443/tcp from corporate LAN / VPN only (RP) |
| IN | Deny direct 3001/3137/8210/8801 from non-localhost |
| OUT | SSH to H200 (22) for tunnels **or** private L3 to H200 AI ports |
| OUT | Deny Product WS hosts |

**H200**

| Direction | Rule |
|---|---|
| IN | AI ports from product host / tunnel source only |
| IN | Deny public internet on 8700/8900/8910/9010 |
| OUT | No tenant data egress to cloud LLMs |

## 5. Reverse proxy / TLS / DNS

See [Reverse Proxy](reverse-proxy.md). Summary:

- **TLS** terminates at nginx/Caddy (or cloudflared for lab).
- **DNS:** `shinrai.<client-domain>` → FE; `shinrai-api.<client-domain>` → Core.
- **SSE / long poll:** disable buffering; raise proxy read timeouts ≥ 600s.
- **Never** expose Spark/SIL/OCR/ASR/GBrain on public DNS.

## 6. Environment variables (minimum)

### Core BE (required)

| Variable | Purpose |
|---|---|
| `SUPABASE_JWT_SECRET` | ≥32 chars; shared with FE |
| `SHINRAI_MOAT_SECRET` | HMAC moat; never in git |
| `CORS_ORIGIN` | Exact FE origins (comma list; include both `localhost` and `127.0.0.1` in lab) |
| `SHINRAI_SPARK_URL` / `SHINRAI_SPARK_TOKEN` | Spark gateway |
| `SHINRAI_GENIUS_URL` / `SHINRAI_GENIUS_API_KEY` | Genius `:8910/v1` |
| `SIL_BASE_URL` / `SIL_INTEL_TOKEN` | SIL intel seam |
| `SHINRAI_BRAIN_URL` | GBrain |
| `SHINRAI_AGENT_RUNTIME_URL_CORPORATE` + `_KEY_` | Hermes |
| `SHINRAI_UNLIMITED_OCR_URL` | OCR |
| `SHINRAI_ASR_URL` | ASR |

### Feature flags (pilot)

Set `=1` only when the pilot scope includes that surface:

`SHINRAI_WORKSPACE_RUNTIME` · `SHINRAI_DEV_RUNTIME` · `SHINRAI_DEV_INTELLIGENCE` · `SHINRAI_DESKTOP_EXPERIENCE` · `SHINRAI_MEETING_INTELLIGENCE` · `SHINRAI_FACTORY_INTELLIGENCE` · `SHINRAI_BRAIN_INTELLIGENCE` · `SHINRAI_PLATFORM_INTEGRATION` · `SHINRAI_PLATFORM_VALIDATION` · `SHINRAI_EXTENSION_SDK`

### Production must-off

| Variable | Value |
|---|---|
| `SHINRAI_ALLOW_DEV_LOGIN` | `0` |
| FastLane / Product WS URLs | **absent** |
| Plugin / Marketplace envs | **absent** |

Full templates: `deploy/enterprise-pilot/.env.example`, `deploy/product/.env.example`, `projects/shinrai/BE/.env.example`.

## 7. Startup order

1. **H200 AI plane:** Spark → Genius proxy → SIL → OCR → ASR → Ingest (health ready).
2. **Tunnels** (Profile A): `ops/h200-spark-laptop-tunnel.sh`.
3. **GBrain** (points embed/rerank at Spark).
4. **Hermes** corporate (and edu/factory if SKU) — genius URL = tunnel `:8910`.
5. **Core BE** — confirm `/health` `spark.live=true`, flags as intended.
6. **Frontend** / Desktop Experience.
7. **Reverse proxy** + TLS.

Compose shortcut (product plane):

```bash
docker compose -f deploy/product/docker-compose.yml \
  -f deploy/product/docker-compose.spark-cutover.yml \
  -f deploy/enterprise-pilot/docker-compose.era-b.yml \
  up -d
```

## 8. Shutdown order

1. Drain RP (maintenance page) / stop accepting sessions.
2. Frontend / Desktop.
3. Core BE (finish in-flight; orphaned runs reaped on next boot).
4. Hermes gateways.
5. GBrain.
6. Tunnels.
7. H200 AI services (OCR/ASR/Ingest → SIL → Genius → Spark) — only if AI plane shared downtime is approved.

## 9. Recovery order

1. Restore AI plane health (`/health/ready` on Spark; SIL `/health`).
2. Restore tunnels; probe ports from product host.
3. GBrain `/health` (`embed_configured`).
4. Hermes `/health` + `/v1/models`.
5. Core `/health` — if `spark.live=false`, do not open FE to users.
6. FE login smoke; one WR/SIL intel ping if flags on.
7. Optional: `bash ops/ws-restore-drill.sh` after DB restore.

## 10. Related

- [Operator Runbook](operator-runbook.md) · [Deployment Checklist](deployment-checklist.md)
- `docs/architecture/deployment.md` · `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`
- `docs/architecture/sdk/laptop-h200-infra-completion.md`
