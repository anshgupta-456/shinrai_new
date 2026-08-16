---
title: Spark GPU Runtime — B6 Cancellation
description: Channel CANCEL + HTTP disconnect → CancelToken.CLIENT_GONE.
date: 2026-08-08
status: IMPLEMENTED
---

# Spark GPU Runtime — B6 Cancellation

> **Status:** **IMPLEMENTED** (IPC cancel + HTTP disconnect → token)

## Paths

1. **CancelToken → engine IPC CANCEL** — existing channel path; conformance covered
2. **HTTP disconnect → `CancelReason.CLIENT_GONE`** — `spark.gateway.cancel_watch`
   - SSE: `aiter_with_disconnect_watch` on generate / embed / rerank / ocr streams
   - Unary helper: `run_with_disconnect_watch` available for non-stream work
3. Lease release remains in `_wrap_stream` finally (KV ledger honest on abort)

## Metrics

- `spark_scheduler_cancels_total{reason="client_gone"}` when app metrics sink is present

## Not claimed

- Auto-resume of cancelled inference (see B7 — in-flight work is not resumed)
