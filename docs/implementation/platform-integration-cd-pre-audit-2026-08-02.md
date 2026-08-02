---
title: Platform Integration C/D — pre-change audit
description: Read-only confirmation before live Spark validation work.
date: 2026-08-02
last_updated: 2026-08-02
---

# Step 1 — pre-change audit (read-only)

| Check | Result |
|---|---|
| `BE/src/lib/sparkClient.ts` exists | ✅ |
| `/health` includes `spark` probe | ✅ (`app.ts` → `sparkHealthProbe`) |
| `SHINRAI_SPARK_URL` | ✅ |
| `SHINRAI_SPARK_TOKEN` | ✅ |
| `SHINRAI_SPARK_TIMEOUT_MS` | ✅ |
| Chat via Hermes | ✅ `agentRuntime.ts` → `/v1/runs` |
| Spark internals imported in BE | ✅ **none** (HTTP only) |
| Spark runtime isolated | ✅ sibling `projects/spark/` |
| Gaps before C/D | Health probe thin (no latency/endpoints); generate non-stream only; error mapping coarse; no OpenAI-compat embed/rerank shim for GBrain callers; no live-gated integration suite |

**Proceed:** extend client + health + adapters + tests. No Spark source edits.
