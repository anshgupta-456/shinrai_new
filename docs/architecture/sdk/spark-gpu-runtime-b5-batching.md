---
title: Spark GPU Runtime — B5 Batching
description: Queue + admission vs continuous batching honesty.
date: 2026-08-08
status: ENGINE-LIMITED for continuous batching
---

# Spark GPU Runtime — B5 Batching

> **Queue + admission:** **IMPLEMENTED**  
> **Continuous / dynamic batching in Spark:** **ENGINE-LIMITED / DESIGNED ONLY** — do not build a fake batcher

## What Spark does

| Piece | Role |
|-------|------|
| `AdmissionController` | Fairness + memory reserve before queue |
| `BoundedQueuePolicy` | Single queue plane |
| `SchedulerLoop` | Dispatch up to `DispatchBudget` |
| Concurrency | llama-server `-np` + Spark `max_concurrent_sequences` |

**Queue ≠ continuous batching.** Requests wait, then run on engine slots. Spark does not merge prefill/decode across tenants into a custom batcher.

## Explicit non-implementation

- Spark continuous batching beyond engine `-np`
- Dynamic batch packing / microbatch scheduler in the control plane

Rollback for concurrency pressure: tune engine `-np` and admission caps — not a second batcher.
