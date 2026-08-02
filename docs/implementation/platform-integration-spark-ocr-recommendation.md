---
title: Platform Integration — Spark OCR recommendation
description: Keep product Unlimited-OCR; Spark /v1/ocr remains optional architectural proof only.
date: 2026-08-02
last_updated: 2026-08-02
---

# Spark OCR — recommendation (Step 7)

| Question | Answer |
|---|---|
| Does Spark expose `/v1/ocr`? | Yes — text `input` → extracted text (architectural kind) |
| Should it replace Unlimited-OCR / Paddle? | **No** |
| Should product ingest call it by default? | **No** |
| Role | Optional compute-plane proof / SIL capability later |

## Why not replace product OCR

1. Product OCR owns **PDF/image → markdown + bbox regions** (TRUST spine).
2. Spark OCR is a **text-shaped** execute kind for kind-cardinality proofs (S3-M12) — not a document vision pipeline.
3. Doctrine already separates `product_ocr` from `spark_ocr` (Phase 4 design OAD).

## Recommendation

Keep `sparkOcr()` on the BE SparkClient for integration tests and optional ops probes.
Product `/agent/ingest` continues Unlimited-OCR / LiteParse / Paddle only.
