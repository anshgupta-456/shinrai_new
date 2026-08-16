---
title: Spark GPU Runtime — B2 Model Residency
description: Request-path residency and alias allowlist (bound aliases only).
date: 2026-08-08
status: IMPLEMENTED
---

# Spark GPU Runtime — B2 Model Residency

> **Status:** **IMPLEMENTED**  
> **Authority companions:** `spark-b2-residency-observability.md`, `spark-gpu-runtime-validation.md`

## What is implemented

| Piece | Behavior |
|-------|----------|
| `ModelManager.ensure_ready(alias)` | Single-flight promote under manager lock |
| Gateway routes | generate / embed / rerank / ocr call ensure before admission |
| Unknown alias | Fail-closed (`MODEL_RESIDENCY_UNAVAILABLE` / 404) |
| Alias allowlist | **Effective allowlist = bound aliases** (no invent-on-request) |
| `autoload_aliases` | Boot promote for **already-bound** aliases only after registry scan |
| `/v1/status` + `/metrics` | See B8 + existing B2 observability doc |

## What is not

| Piece | Tag |
|-------|-----|
| Silent remap to another model | Forbidden |
| Autoload inventing unbound aliases | Forbidden |
| GPU-OS COLD/ACTIVE label mapping | Not this machine (9-state residency) |

H200 B1 continue to use admin enable+flip in bring-up; request-path `ensure_ready` remains the request seam.
