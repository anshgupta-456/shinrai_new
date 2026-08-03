---
title: Platform Integration — embed protocol adapter decision
description: BE-side OpenAI-compat batch adapter over Spark single-text /v1/embed is sufficient; do not modify Spark.
date: 2026-08-02
last_updated: 2026-08-02
---

# Embed protocol adapter — decision (Step 5)

## Mismatch

| Product / GBrain | Spark gateway |
|---|---|
| `POST /v1/embeddings` | `POST /v1/embed` |
| `input: string \| string[]` (batch) | `input: string` (one text) |
| OpenAI-ish `{ data: [{ embedding }] }` | `{ embeddings: number[][], dimensions, … }` |

## Decision

**Yes — a lightweight Backend adapter is sufficient.**

Implemented as `sparkEmbedOpenAICompat()` in `BE/src/lib/sparkClient.ts`:

- Accepts OpenAI-style `input: string | string[]`
- Loops Spark single-text `/v1/embed` (no second batching authority above Spark admission)
- Returns `{ object: "list", data: [{ index, embedding }], model }`

## Why not modify Spark

Spark Phase 3 freezes single-input embed as ABI/admission doctrine ("batching is the scheduler's job"). Changing Spark would violate the freeze and Platform Integration stop-line.

## Why not point `SHINRAI_EMBED_URL` at Spark yet (historical)

GBrain `EmbedClient` historically called `{base}/v1/embeddings` with batch JSON. Pointing it at Spark without a path-translating mode would 404.

**Update 2026-08-03:** option 3 shipped — `SHINRAI_EMBED_BACKEND=spark` teaches GBrain to loop Spark `POST /v1/embed` (single-text ABI). Default remains `openai` (:8220). Live cutover:

```bash
SHINRAI_EMBED_URL=<spark-gateway>
SHINRAI_EMBED_BACKEND=spark
# SHINRAI_EMBED_TOKEN or SHINRAI_SPARK_TOKEN
```

Do not modify Spark. BE `sparkEmbedOpenAICompat` remains for Core-side callers.
