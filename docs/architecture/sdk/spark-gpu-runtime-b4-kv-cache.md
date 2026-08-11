---
title: Spark GPU Runtime — B4 KV Cache
description: Ledger reserve/release vs engine-owned paged KV.
date: 2026-08-08
status: PARTIAL — ledger IMPLEMENTED; paged KV ENGINE-LIMITED
---

# Spark GPU Runtime — B4 KV Cache

> **Ledger reserve/release:** **IMPLEMENTED**  
> **Paged KV / page reclaim:** **ENGINE-LIMITED** (llama-server owns pages)

## Spark owns (accounting)

- Admission reserves KV bytes on the memory ledger
- Scheduler `_wrap_stream` finally releases the lease (exhaustion, cancel, disconnect)
- Occupancy at load is observed when the budget exposes `snapshot`

## Engine owns (pages)

- llama-server paged attention / page tables
- Spark does **not** implement page-level preemption or reclaim
- Do not document Spark as a paged-KV OS

## Non-goals

- Building a fake page reclaimator on top of IPC
- Claiming continuous batching KV packing beyond engine `-np`
