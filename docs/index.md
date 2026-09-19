---
title: SHINRAI Platform Documentation
description: Engineering documentation for the on-prem SHINRAI platform — Corporate, Education, Factory.
tags:
  - overview
  - trust
  - on-prem
date: 2026-07-25
last_updated: 2026-08-20
---

# SHINRAI Platform

!!! info "Documentation status"
    Site-wide review: **2026-08-20**. Live product:
    [shinrai.shristyverse.com](https://shinrai.shristyverse.com).

!!! abstract "SHINRAI (信頼 = TRUST)"
    **SHINRAI** is a bilingual (JA + EN), **100 % on-prem** agentic AI workspace for
    Japanese enterprises, built by **Shristyverse G.K / スリスティバース合同会社**.
    One codebase ships **three products** — **Corporate**, **Education**, and **Factory** —
    separated by namespace so the release split is a SKU flip, not a fork.

This site is the engineering documentation for the SHINRAI platform. It is generated
from the real repository under `projects/shinrai/` and is meant to take a new engineer
from *zero* to *productive* without tribal knowledge.

## What makes SHINRAI different

| Pillar | What it means | Where it lives |
|---|---|---|
| **TRUST via citations** | Every answer traces to a **highlighted bbox rectangle** on the source document. | [GBrain](architecture/gbrain.md) · [Files/RAG pipeline](pipelines/files-rag.md) |
| **The moat** | **HMAC approve-then-send** — the AI *drafts*; a human *approves* before anything sends. | [Authentication & Moat](architecture/authentication.md) |
| **Meetings minutes** | Record → CPU ASR → genius minutes → moat commit (Corporate). GMeet companion: Google hosts video; SHINRAI records this machine. | [SHINRAI Meet](meetings/SHINRAI-MEET.md) · [Workflow](pipelines/meetings-workflow.md) · [Architecture](architecture/meetings/index.md) |
| **On-prem only** | All models + tenant data stay on the client's GPU. No cloud on tenant data. | [Deployment](architecture/deployment.md) |
| **Edu ⊥ Corp separation** | Namespaces are PK-bound to `(tenant, product)`; memory can never bridge products. | [ADR-0005](adr/0005-edu-corp-namespace-separation.md) |
| **Factory drawing → CAD** | Handwritten sketch → OCR + vision → **SketchIR** → OpenSCAD → 3D preview. | [Factory pipeline](pipelines/factory.md) |

## The three products (SKUs)

```mermaid
graph TD
    CODE[One codebase · projects/shinrai/]:::code
    CODE --> CORP[Corporate SKU<br/>mail · calendar · meetings · files · assistant]
    CODE --> EDU[Education SKU<br/>AI grading · exam authoring]
    CODE --> FAC[Factory SKU<br/>handwritten drawing → CAD → quote]
    classDef code fill:#4051b5,color:#fff,stroke:#333;
```

Products are gated at runtime by `SHINRAI_ALLOWED_PRODUCTS` (backend) and
`NEXT_PUBLIC_SHINRAI_PRODUCT` (frontend). See
[Architecture: Product Split](getting-started/architecture-overview.md#product-split).

## Start here

<div class="grid cards" markdown>

-   :material-rocket-launch: **New to SHINRAI?**

    Read the [Introduction](getting-started/introduction.md) → [Repository Overview](getting-started/repository-overview.md) → [Architecture Overview](getting-started/architecture-overview.md).

-   :material-play-network: **Starting the stack?**

    [Manual startup + SSH](RUNBOOK-STARTUP.md) — local Windows, one service at a time, SSH to the workstation, tunnels.

-   :material-source-branch: **Setting up locally?**

    Jump to [Development Setup](getting-started/development-setup.md).

-   :material-sitemap: **Understanding the system?**

    See the [Overall System](architecture/overall-system.md) architecture and its [C4 diagrams](architecture/overall-system.md#level-1-system-context).

-   :material-microphone: **Corporate meetings?**

    Start with **[SHINRAI Meet](meetings/SHINRAI-MEET.md)** (in-person / GMeet companion — what is live today).
    Then [Meetings workflow](pipelines/meetings-workflow.md) (ASR → minutes → moat) and [ASR sidecar](services/asr.md).
    Deep API tables: [Meetings full reference](pipelines/meetings.md).

-   :material-factory: **Working on Factory?**

    Read the [Factory pipeline](pipelines/factory.md), [Vision](pipelines/vision.md), and [CAD](pipelines/cad.md).

-   :material-file-document: **Document RAG & eval?**

    [RAG as built](RAG-SYSTEM-AS-BUILT.md) · [Corporate RAG v2](CORPORATE-RAG-V2-PIPELINE.md) · [Files → Ingest → GBrain](pipelines/files-rag.md) · [Corporate RAG runbook](evaluation/corporate-rag-eval.md).

-   :material-book-open-variant: **Design records?**

    Binding architecture, moat, ingest/GBrain plans, and Factory intake live under **Design records** in the sidebar. Start at [ARCHITECTURE.md](ARCHITECTURE.md) and [PRODUCT-DESIGN.md](PRODUCT-DESIGN.md).

-   :material-puzzle: **Model roles & SKU packs?**

    [Role / plugin / SKU pack design](superpowers/specs/2026-08-19-model-role-plugin-sku-pack-design.md) · [Slice A bind](superpowers/plans/2026-08-19-model-role-bind-slice-a.md) · [Slice B packs](superpowers/plans/2026-08-20-sku-pack-export-import-slice-b.md).

</div>

## Platform map (one glance)

```mermaid
graph LR
    User([User / Browser]) --> FE[Frontend<br/>Next.js :3137]
    FE --> BE[Core Backend<br/>Node :3001]
    BE --> GB[GBrain RAG<br/>:8210]
    BE --> ING[Ingest<br/>:8209]
    BE --> ASR[ASR<br/>:8211]
    BE --> FAC[Factory API<br/>:8420]
    BE --> AG[Hermes agent runtimes<br/>:8801-8805]
    BE --> MOAT{{HMAC moat<br/>approve-then-send}}
    GB --> EMB[llm-embed / llm-rerank]
    FAC --> VIS[Vision VLM] --> IR[SketchIR] --> SCAD[OpenSCAD render]
    ING --> OCR[Unlimited-OCR / PaddleOCR]
    BE --> GW[On-prem AI gateway<br/>Gemma :8003/:8004]
    classDef moat fill:#b53f3f,color:#fff;
    class MOAT moat;
```

!!! note "Source of truth"
    This documentation is generated from the code. Where the implementation was
    ambiguous, sections are marked **TODO – requires architectural clarification**
    rather than guessed. Binding design records are in the sidebar under
    [Design records](getting-started/repository-overview.md#design-records)
    ([ARCHITECTURE.md](ARCHITECTURE.md), [DESIGN-V2-SYNTHESIS.md](DESIGN-V2-SYNTHESIS.md), and related plans).
