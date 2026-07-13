---
title: Architecture Overview
tags:
  - getting-started
  - architecture
---

# Architecture Overview

SHINRAI runs as **two planes** on a single on-prem GPU workstation (and, at a client
site, on a local AI appliance). This split mirrors the client-site future: user
machines run only the SHINRAI shell; a local appliance serves the models.

## The two planes

```mermaid
graph TB
    subgraph CPU["CPU / Product plane (shinrai-net)"]
        FE[core-fe :3137]
        BE[core-be :3001]
        GB[gbrain :8210]
        GBF[gbrain-factory :8212]
        ING[ingest :8209]
        ASR[asr :8211]
        FAC[factory :8420]
        REN[factory-render :8421]
        COM[factory-compile :8422]
        HERMES[hermes runtimes :8801-8805]
    end
    subgraph GPU["AI appliance / VRAM plane"]
        GW[OpenAI-compatible gateway :8090]
        GENIUS[llm-genius :8003<br/>Gemma 4 26B QAT + mmproj]
        FAST[llm-fast :8004]
        EMB[llm-embed :8220 · bge-m3]
        RER[llm-rerank :8221 · bge-reranker]
        UOCR[unlimited-ocr :9010/9011]
    end
    FE --> BE
    BE --> GB & GBF & ING & ASR & FAC & HERMES
    BE -->|host.docker.internal| GENIUS & FAST
    GB --> EMB & RER
    FAC --> REN & COM
    FAC --> GENIUS
    ING --> UOCR
    CF[cloudflared tunnel] --> FE
    CF --> BE
```

!!! warning "The model boundary is a security boundary"
    The user-facing product and edge clients **must never** receive raw model ports,
    model keys, or model weights. Browsers talk to **Core BE**; Core BE talks to the
    local AI gateway by service identity and model alias. This is invariant across
    every deployment.

## Request lifecycle (a grounded assistant turn)

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant FE as Frontend :3137
    participant BE as Core BE :3001
    participant GB as GBrain :8210
    participant AG as Hermes runtime
    participant LLM as llm-genius :8003
    participant M as HMAC moat

    U->>FE: Ask assistant / draft email
    FE->>BE: POST /agent/... (Bearer JWT + x-shinrai-product)
    BE->>GB: /search (ns = tenant×product)
    GB-->>BE: chunks + bbox citations
    BE->>AG: run turn (grounded context + tools)
    AG->>LLM: chat/completions (on-prem)
    LLM-->>AG: draft + tool calls
    AG-->>BE: draft action (e.g. send email)
    BE->>M: stage action → HMAC token
    BE-->>FE: draft + citations + approval token
    U->>FE: Approve
    FE->>BE: POST approve (HMAC token)
    M-->>BE: verify token binds this payload
    BE->>BE: execute (send)
```

The **citations** returned by GBrain are what the frontend renders as highlighted
rectangles on the source PDF — the TRUST substrate. The **approval token** is the
moat: nothing outward-facing executes without a verified human approval.

## Product split {#product-split}

One codebase ships three SKUs. The split is enforced, not cosmetic:

```mermaid
graph LR
    subgraph Runtime gates
      A[SHINRAI_ALLOWED_PRODUCTS<br/>backend guard → 403]
      B[NEXT_PUBLIC_SHINRAI_PRODUCT<br/>frontend pin → hides switcher]
      C["namespace = (tenant, product)<br/>SQLite row PKs + per-ns GBrain files"]
    end
    A --> C
    B --> C
```

- **Backend:** `BE/src/lib/product.ts::currentProduct()` enforces
  `SHINRAI_ALLOWED_PRODUCTS`; a request for an unlicensed product gets **403**.
- **Frontend:** `NEXT_PUBLIC_SHINRAI_PRODUCT` pins the SKU and hides the product
  switcher. The App Router segment `(shell)/[product]/…` *is* the SKU boundary.
- **Data plane:** every row is PK-bound to `(tenant, product)`; GBrain stores one
  SQLite file per namespace (`ns-<sha256>.db`). Education data can never bridge into
  Corporate — see [ADR-0005](../adr/0005-edu-corp-namespace-separation.md).

A corporate request arriving with `x-shinrai-product: education` **dies twice**:
403 at `product.ts`, then 503 at `runtimeFor()` (no runtime configured).

## The core building blocks

| Block | Role | Deep dive |
|---|---|---|
| **Frontend** | Next.js shell, citation viewer, factory CAD viewport | [architecture/frontend](../architecture/frontend.md) |
| **Core BE** | The moat + tenancy + memory + RAG orchestration + audit boundary | [architecture/backend](../architecture/backend.md) |
| **GBrain** | ns-gated hybrid retrieval with bbox citations | [architecture/gbrain](../architecture/gbrain.md) |
| **Ingest** | Uploads → page-anchored chunks + tables (bbox spine) | [architecture/ingest](../architecture/ingest.md) |
| **Hermes runtime** | The agent "soul" — tool-using assistant turns | [architecture/agents](../architecture/agents.md) |
| **Factory** | Drawing → SketchIR → CAD (STEP/STL/DXF) | [architecture/factory](../architecture/factory.md) |
| **Moat** | HMAC approve-then-send | [architecture/authentication](../architecture/authentication.md) |
| **AI appliance** | On-prem model gateway + serving | [architecture/deployment](../architecture/deployment.md) |

## Read next

- [Overall System](../architecture/overall-system.md) — full C4 model + data flow diagrams.
- [Terminology](terminology.md) — the vocabulary.
- [Deployment](../architecture/deployment.md) — how the two planes are wired in Docker.
