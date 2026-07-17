---
title: Introduction
tags:
  - getting-started
  - overview
---

# Introduction

## What SHINRAI is

**SHINRAI (信頼 = TRUST)** is an on-prem, bilingual (Japanese + English) agentic
workspace for Japanese enterprises. It unifies **mail, calendar, meetings, files,
approvals, and cited memory** behind a single assistant — with **no cloud on tenant
data**. Every model and every byte of customer data stays on the client's own GPU
appliance.

It is built by **Shristyverse G.K / スリスティバース合同会社**, an AI startup in Japan.

## The one-paragraph mental model

> ONE codebase, THREE products (**Corporate**, **Education**, **Factory**),
> namespace-separated so the release split is a SKU flip. The **soul** is the
> Hermes agent runtime; the **brain** is an on-prem graph-RAG (**GBrain**) with
> **bbox-anchored citations** (every claim traces to a highlighted rectangle on the
> source — that is the TRUST). The **moat** is **HMAC approve-then-send** (the AI
> drafts; the human approves before anything sends) plus **Edu ⊥ Corp separation**.

## Why "TRUST" is the product, not a feature

Enterprises in regulated / conservative industries distrust AI that "just answers."
SHINRAI's answer to that distrust is structural, not cosmetic:

- **Citations are bounding boxes.** When GBrain grounds an answer, each claim points
  to an exact rectangle on the source page. The UI can highlight it. See
  [RAG pipeline](../pipelines/rag.md) and [GBrain](../architecture/gbrain.md).
- **Nothing sends without a human.** The [HMAC moat](../architecture/authentication.md)
  gates every outward action (send email, file a quote) behind an explicit human
  approval, cryptographically bound so the backend can prove the human approved
  *this exact* payload.
- **Nothing leaves the building.** All inference runs on a local
  [AI appliance](../architecture/deployment.md); browsers never receive model keys
  or weights.

## The three products

| Product | Audience | Core surfaces | Status |
|---|---|---|---|
| **Corporate** | Enterprise back-office | Email · Calendar · Meetings · Files · Brain · Approvals · Assistant | Live (`shinrai.shristyverse.com`) |
| **Education** | Schools / cram schools | AI grading · exam authoring · files · brain | Live |
| **Factory** | Manufacturing (町工場) | Handwritten drawing → OCR + vision → **SketchIR** → CAD preview → quote | In progress |

See the [Manufacturing plan](../pipelines/factory.md) for the Factory vision and its
three deck use cases (email→digitize, quote matching, sketch→CAD→quote).

## What to read next

1. [Repository Overview](repository-overview.md) — how the monorepo is laid out.
2. [Architecture Overview](architecture-overview.md) — the runtime topology and product split.
3. [Terminology](terminology.md) and the [Glossary](../glossary.md) — the words this team uses.
4. [Development Setup](development-setup.md) — run the backend + frontend locally.

!!! info "House rule for these docs"
    Documentation is generated from the implementation. Anything the code did not
    make clear is marked **TODO – requires architectural clarification** rather than
    invented. If you find a TODO you can answer, fix it in the same PR as your change.
