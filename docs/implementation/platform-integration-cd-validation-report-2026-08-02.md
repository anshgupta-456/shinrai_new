---
title: Platform Integration C/D — live Spark validation report
description: Hermetic client validation passed; live Spark gateway unreachable in this environment.
date: 2026-08-02
last_updated: 2026-08-02
---

# Live Spark validation report (Steps 2–10)

## Environment

| Item | Value |
|---|---|
| Machine | Windows checkout (no Spark process on :8900) |
| `:8900/health/ready` | unreachable |
| `:8080/health/ready` | 404 (not Spark) |
| Hermetic suite | `tsx tests/spark-client.smoke.mjs` — **10/10 passed** |

## Step 1 — pre-change audit

See [platform-integration-cd-pre-audit-2026-08-02.md](platform-integration-cd-pre-audit-2026-08-02.md). Confirmed SparkClient, env vars, Hermes chat path, zero Spark internal imports.

## What was validated (hermetic / protocol-accurate fake gateway)

| Capability | Result |
|---|---|
| Health report (reachable, latency, auth mode, endpoints, api_surface) | ✅ |
| Generate SSE aggregate | ✅ (bugfix: gateway always SSE) |
| Generate stream iterator | ✅ |
| Generate cancel (AbortSignal) | ✅ |
| Embed single | ✅ |
| Embed OpenAI-compat batch adapter | ✅ |
| Rerank `passages` | ✅ |
| Rerank `documents` adapter | ✅ |
| OCR optional path | ✅ |
| Error mapping (503 → SparkProductError) | ✅ |
| Unset URL fail-soft | ✅ |

## Live gateway

| Capability | Result |
|---|---|
| Wire to running Spark | ❌ **BLOCKED** — no live Spark in this environment |
| GET /health on live | not run |
| Live generate/embed/rerank/ocr | not run |

**How to complete live later:**

```bash
# On host with Spark up (typical :8900):
export SHINRAI_SPARK_URL=http://127.0.0.1:8900
export SHINRAI_SPARK_TOKEN=...   # if TokenIdentity
export SHINRAI_SPARK_LIVE=1
export SHINRAI_SPARK_LIVE_URL=$SHINRAI_SPARK_URL
cd projects/shinrai/BE && npm run test:spark-client
```

## Decisions

| Topic | Decision | Doc |
|---|---|---|
| Embed mismatch | BE-side OpenAI-compat adapter sufficient | [embed-adapter-decision](platform-integration-embed-adapter-decision.md) |
| Rerank mismatch | `documents`→`passages` adapter sufficient | same client |
| OCR | Optional only; do not replace product OCR | [ocr-recommendation](platform-integration-spark-ocr-recommendation.md) |
| Chat | Remains Hermes | — |

## Bugs fixed

1. **`sparkGenerate` assumed JSON for `stream:false`** — Spark always SSE on admit; client now consumes SSE and aggregates.
2. Health probe too thin — extended to reachable/latency/auth/endpoints/failure_reason without leaking internals.
3. Coarse errors — `SparkProductError` + `mapSparkHttpError` for product status mapping.

## Remaining blockers

1. **Live Spark deployment** reachable from Core BE (compose link / URL / token or mTLS)
2. Model aliases registered for generate/embed/rerank/ocr before live functional calls succeed
3. Optional: GBrain `SHINRAI_EMBED_URL` still llm-stack (path `/v1/embeddings`) — needs proxy or GBrain mode to use Spark
4. Identity: Core JWT ≠ Spark tenant token mapping

## Production readiness

| Plane | Ready? |
|---|---|
| Product path (Hermes + llm-stack) | Yes (unchanged) |
| BE SparkClient contract | Yes (hermetic proven) |
| Unified live Spark integration | **No** until live gateway smoke green |

## Files modified

- `BE/src/lib/sparkClient.ts` — SSE generate, adapters, health report, errors
- `BE/src/app.ts` — `/health.spark` via `sparkHealthReport`
- `BE/tests/spark-client.smoke.mjs` — expanded suite + live gate
- Docs: pre-audit, embed decision, OCR recommendation, this report, progress
