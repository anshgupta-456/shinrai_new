---
title: Overall System (C4)
tags:
  - architecture
  - c4
  - system
---

# Overall System

The SHINRAI platform documented with the **C4 model**: context → containers →
components. Level 4 (code) is deferred to the per-module pages, which link to real
files.

!!! note "2026-10-03 — the genius role, not the literal port"
    Diagrams below label the chat/vision model `llm-genius :8003 Gemma 4 26B QAT + mmproj` — read
    this as the **role**, not a live claim. The current model plane runs on
    `saveenas@192.168.30.206` and serves that role with Qwen3.5-9B-vision (tunnelled to local
    `:8910`); `:8003`/the 26B are not currently served anywhere. See
    [`deployment/gpu.md`](../deployment/gpu.md) for the live detail.

## Level 1 — System Context

```mermaid
graph TB
    USER([Enterprise user<br/>JA/EN, browser only])
    OPERATOR([Factory operator<br/>drawing review cockpit])
    ADMIN([Site operator / IT])
    GOOGLE[Google APIs<br/>Gmail · Calendar<br/>opt-in, Corporate only]
    IMAP[On-prem IMAP/SMTP]
    subgraph SITE["Client site (100% on-prem)"]
        SHINRAI[**SHINRAI platform**<br/>agentic workspace<br/>Corporate · Education · Factory]
        APPLIANCE[AI appliance<br/>GPU model serving]
    end
    USER --> SHINRAI
    OPERATOR --> SHINRAI
    ADMIN --> SHINRAI
    SHINRAI <--> APPLIANCE
    SHINRAI <-->|OAuth, sync poller| GOOGLE
    SHINRAI <-->|poll + send| IMAP
```

**Boundary rules:** browsers never receive model ports, keys, or weights. Tenant data
never leaves the site. The only optional external integration is Google
(Corporate SKU); Education ships with **zero** external integrations.

## Level 2 — Container Diagram

```mermaid
graph TB
    subgraph EDGE[Ingress]
        CF[cloudflared tunnel<br/>shinrai / shinrai-api .shristyverse.com]
    end
    subgraph PRODUCT["CPU / product plane · shinrai-net"]
        FE[core-fe · Next.js 15<br/>:3137]
        BE[core-be · Express/TS<br/>:3001 (dev 3051)]
        GB[gbrain · FastAPI :8210]
        GBF[gbrain-factory :8212]
        ING[ingest · FastAPI :8209]
        OCRP[ocr-server · PaddleOCR :8829]
        ASR[asr · FastAPI :8211]
        FACAPI[factory · FastAPI :8420]
        REN[factory-render · OpenSCAD :8421]
        COM[factory-compile · CadQuery :8422]
        RT[hermes runtimes<br/>:8801-8805, host processes]
    end
    subgraph VRAM["AI appliance / VRAM plane · llm-stack-net"]
        GW[AI gateway :8090 /v1]
        GEN[llm-genius :8003<br/>Gemma 4 26B QAT + mmproj]
        FASTM[llm-fast :8004]
        EMB[llm-embed :8220 · bge-m3]
        RER[llm-rerank :8221 · bge-reranker-v2-m3]
        UOCR[unlimited-ocr :9010/:9011 · GPU VLM]
        SEARX[searxng :8230]
    end
    DB1[(shinrai.db<br/>core plane)]
    DB2[(factory/shinrai.db)]
    NSDB[("ns-&lt;sha256&gt;.db × N<br/>GBrain per namespace")]

    CF --> FE & BE
    FE --> BE
    BE --> DB1 & DB2
    BE --> GB & GBF & ING & ASR & FACAPI & RT
    BE -->|host-gateway| GEN & FASTM
    GB --> EMB & RER
    GB --> NSDB
    ING --> OCRP
    BE --> UOCR
    FACAPI --> REN & COM & ING & GEN
    RT --> GEN
    RT --> SEARX
    RT -.->|/internal/read| BE
```

Containers are defined in `deploy/product/docker-compose.yml` (product plane) and
`deploy/llm-stack/` (model plane). Hermes runtimes run as host processes booted by
`agents/runtime/run-api-server.sh` (systemd at client sites).

## Level 3 — Component Diagrams

### Core BE components

```mermaid
graph LR
    subgraph BE[core-be]
        AUTH[middleware/auth.ts<br/>JWT gate]
        PROD[lib/product.ts<br/>header discriminant]
        CHATS[routes/chats.ts<br/>the agent turn]
        APPR[routes/approvals.ts<br/>the moat gate]
        EXEC[lib/actionExecutors.ts<br/>sole side-effect site]
        EMITR[events/emitter.ts<br/>SSE serializer]
        GBC[lib/gbrainClient.ts + brainClient.ts]
        ART[lib/agentRuntime.ts]
        SYNC[lib/google/sync.ts + lib/imap/*]
        NSDBM[db/shinraiDb.ts<br/>ns-gated data plane]
    end
    AUTH --> PROD --> CHATS
    CHATS --> GBC & ART & EMITR
    APPR --> EXEC
    CHATS --> NSDBM
    SYNC --> NSDBM
```

### Factory components

```mermaid
graph LR
    subgraph FACTORY[factory :8420]
        MAIN[api/main.py<br/>JobRecord + readiness]
        PIPE[vision/factory_pipeline.py]
        PA[vision/pipeline_a.py<br/>deterministic]
        VLM[extract_sketch / EUD]
        KERN[factory_kernel<br/>ir · resolve · verify · merge]
        EMITS[emit_openscad · emit_cadquery · emit_dxf]
    end
    MAIN --> PIPE --> PA & VLM --> KERN --> EMITS
```

Component detail per container: [Backend](backend.md) · [GBrain](gbrain.md) ·
[Ingest](ingest.md) · [Factory](factory.md) · [Vision](vision.md) · [CAD](cad.md) ·
[Agents](agents.md) · [Frontend](frontend.md).

## The two data walls

Everything above is organized around two structural walls:

1. **The namespace wall** — `(tenant, product)` is in every PK, every GBrain filename,
   and every runtime home. Cross-namespace access behaves as *not found*, never
   *forbidden* (no existence oracle). [ADR-0005](../adr/0005-edu-corp-namespace-separation.md)
2. **The action wall (moat)** — the agent can only *mint*; Core can only *verify and
   execute*; the union of executable actions is frozen at 10.
   [ADR-0004](../adr/0004-hmac-approve-then-send.md)

## Deployment view

The full runtime wiring (networks, volumes, healthchecks, env fail-closed rules) is on
the [Deployment](deployment.md) page; the operational runbook is under
[Deployment → Production](../deployment/production.md).

## Related

- [Architecture Overview](../getting-started/architecture-overview.md) — the orientation version
- [Deployment](deployment.md) · [Repository Overview](../getting-started/repository-overview.md)
- [Glossary](../glossary.md)
