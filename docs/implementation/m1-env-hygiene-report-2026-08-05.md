---
title: M1 Environment Hygiene — verification report
description: >-
  Milestone 1 after Era B cutover: scrub stale Qwen/FastLane URLs so optional-off
  sidecars never produce llm-qwen9b / :8004 connection spam. No behaviour change
  for Genius/Spark/OCR/ASR. No Spark/OAD changes.
date: 2026-08-05
status: complete
milestone: M1
---

# M1 Environment Hygiene — verification report

| Field | Value |
|---|---|
| Milestone | **M1 — Environment Hygiene** |
| Status | Complete — awaiting review before M2 |
| Constraint | No redesign · no OAD · no Spark mods · no behaviour change for required paths |
| Authority | [multi-model-topology-audit-2026-08-05](multi-model-topology-audit-2026-08-05.md) §12 M1 |

## 1. Objective

Clean remaining stale environment values so Era B cutover never inherits base-compose defaults:

- `http://llm-qwen9b:8080/v1` (Qwen doc/VL)
- `http://host.docker.internal:8004/v1` (FastLane)

Document optional variables. Disabled optional services must not produce repeated connection errors.

## 2. Files changed

| File | Change |
|---|---|
| `ops/h200-spark-product-cutover-env.sh` | Explicit empty FastLane/Qwen; `FACTORY_*=gemma`; `--scrub`; `--apply` hygiene merge |
| `deploy/product/docker-compose.spark-cutover.yml` | Blank `SHINRAI_QWEN9B_DOC_URL` on core-be; keep FastLane/Qwen blanks; gemma defaults |
| `ops/ws-product-spark-cutover.sh` | Validate M1 keys; reject `llm-qwen9b`; `--up` clears host-env leaks unless `SHINRAI_CUTOVER_ENABLE_QWEN/FASTLANE=1` |
| `ops/laptop-hermes-cutover-up.sh` | Unset/blank FastLane + Qwen on Hermes cutover bring-up |
| `deploy/product/.env.example` | Document optional Qwen/FastLane + cutover enable flags |
| `projects/shinrai/factory/vision/doc_vision_markdown.py` | Default DOC URL → empty (fail-soft; no hard-coded DNS) |
| `projects/shinrai/factory/vision/pixelrag_doc.py` | Prefer empty over `llm-qwen9b` when unset |
| `projects/shinrai/factory/vision/extract_sketch.py` | Qwen URL resolve → empty when unset |
| `projects/shinrai/factory/vision/extract_sketch_qwen9b.py` | Fail-soft `qwen9b_vision_unavailable` when URL unset |
| `ops/tests/spark-cutover-env-hygiene.test.mjs` | **New** M1 gate |
| `docs/implementation/m1-env-hygiene-report-2026-08-05.md` | This report |

## 3. Files intentionally untouched

| Surface | Why |
|---|---|
| Spark runtime / ABI / scheduler / residency / admission / ModelManager | Frozen Phase 3 |
| Hermes agent loop / SIL | Out of M1 scope |
| `deploy/product/docker-compose.yml` base defaults | Era A path preserved; cutover **override** blanks |
| Genius proxy / tunnel / OCR / ASR / embed / rerank wiring | Already complete |
| Conductor routing policy | Classifier unchanged; still genius when FastLane empty |

## 4. Tests

```bash
node --test ops/tests/spark-cutover-env-hygiene.test.mjs
bash ops/ws-product-spark-cutover.sh   # expect WS_SPARK_CUTOVER_VALIDATE_OK
bash ops/h200-spark-product-cutover-env.sh | grep -E 'FASTLANE|QWEN|VISION_BACKEND'
```

Expected: all M1 tests pass; fragment shows empty FastLane/Qwen; vision backend `gemma`.

## 5. Static analysis

- Cutover override must not contain `llm-qwen9b|llm-qwopus|llm-genius` (script-enforced).
- BE `qwen9bDoc.ts` / `llm.ts` already treat empty URL as disabled (source assertion in test).
- Factory Qwen path returns ValidationResult error without HTTP when URL unset.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Host shell still exports stale `SHINRAI_QWEN9B_DOC_URL` into compose | `--up` forces empty unless `SHINRAI_CUTOVER_ENABLE_QWEN=1` |
| Operators re-enable Qwen via base compose only | Document cutover overlay + enable flag |
| Softening Factory default URL changes bare-metal runs without env | Compose Era A still injects URL; bare runs fail soft instead of DNS spam |

## 7. Rollback

```bash
git checkout -- ops/h200-spark-product-cutover-env.sh \
  deploy/product/docker-compose.spark-cutover.yml \
  ops/ws-product-spark-cutover.sh \
  ops/laptop-hermes-cutover-up.sh \
  deploy/product/.env.example \
  projects/shinrai/factory/vision/doc_vision_markdown.py \
  projects/shinrai/factory/vision/pixelrag_doc.py \
  projects/shinrai/factory/vision/extract_sketch.py \
  projects/shinrai/factory/vision/extract_sketch_qwen9b.py
rm -f ops/tests/spark-cutover-env-hygiene.test.mjs
# recreate without override if needed:
bash ops/ws-product-spark-cutover.sh --down
```

## 8. Architecture preservation

| Rule | Honored |
|---|---|
| No new OAD | Yes |
| No Spark runtime/ABI/residency/scheduler/admission | Yes |
| No Hermes replacement | Yes |
| Product services stay off Spark | Yes |
| Era B B1 collapse FastLane → genius | Yes (explicit empty) |
| Qwen remains optional non-Spark sidecar | Yes (explicit empty + opt-in flag) |

## 9. Integration report

No live product behaviour change for required Era B path: Genius `:8910`, Spark embed/rerank, OCR, ASR remain authoritative. Optional Qwen/FastLane stay off unless explicitly re-enabled. PixelRAG / ingest Qwen fusion skips when URL empty → Unlimited-OCR / deterministic fallback (existing fail-soft).

## 10. Remaining work (do not start until review)

- **M2** Factory CAD `:8420/:8421/:8422` bring-up
- **M3** Optional Qwen9B sidecar (warm + env + tunnel)
- M4+ per founder programme

## Optional variables (operator reference)

| Variable | Era B default | When to set |
|---|---|---|
| `SHINRAI_FASTLANE_URL` / `SHINRAI_BE_FASTLANE_URL` | empty | Founder gate + `SHINRAI_CUTOVER_ENABLE_FASTLANE=1` |
| `SHINRAI_QWEN9B_DOC_URL` | empty | M3 sidecar warm + `SHINRAI_CUTOVER_ENABLE_QWEN=1` |
| `FACTORY_QWEN9B_VL_URL` / `FACTORY_QWEN9B_DOC_URL` | empty | Same as above |
| `FACTORY_VISION_BACKEND` / `FACTORY_WORKER_DEFAULT` | `gemma` | `qwen9b` only when sidecar warm |

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
