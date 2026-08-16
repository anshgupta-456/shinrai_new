---
title: M6 SIL cutover wiring — verification report
description: >-
  Programme Milestone 6: Era B SIL env/topology honesty + prove.
  No new recipes, no Spark redesign, strangler stays opt-in.
date: 2026-08-06
status: complete
milestone: M6
---

# M6 SIL cutover wiring — verification report

| Field | Value |
|---|---|
| Milestone | **M6 — SIL / recipes** (programme) |
| Status | Complete — awaiting review |
| Constraint | No Spark/OAD/Hermes redesign · no new recipes · `SIL_ORCHESTRATOR` stays opt-in |
| Authority | User programme M6 · Phases 4–6 already shipped SIL package |

> **Numbering note:** Architecture audit §12 “M6” is Conductor complexity (optional). This deliverable is the **programme M6 SIL cutover wiring** named by Era B / M4–M5 reports.

## 1. Objective

Phases 4–6 already built SIL + Core strangler (incl. `agent.tool_loop_v1 → sil`). Era B wired Hermes/Factory/GBrain to `:8910`/`:8900`/OCR but left SIL off the laptop cutover fragment.

Close that seam:

```text
Core (:3001)  --opt-in SIL_ORCHESTRATOR=1-->  SIL (:8700)
                                              ├─ SIL_SPARK_BASE_URL → Spark :8900
                                              └─ SIL_PRODUCT_OCR_URL → OCR :9010
Hermes / BE llm / Factory  →  Genius OpenAI :8910   (unchanged)
```

## 2. Files changed

| File | Change |
|---|---|
| `ops/h200-spark-product-cutover-env.sh` | Emit `SIL_SPARK_BASE_URL` + `SIL_SPARK_TOKEN`; document opt-in strangler; `--apply` merges keys |
| `ops/ws-sil-ga-env.sh` | Fix stale tool-loop comment; cross-link cutover `SIL_SPARK_*` |
| `ops/laptop-sil-m6-prove.ts` | **New** prove |
| `ops/tests/laptop-sil-m6.test.mjs` | **New** shape gate |
| `ops/tests/spark-cutover-env-hygiene.test.mjs` | M6 SIL fragment assertions |
| `deploy/product/.env.example` | Commented SIL Core keys |
| `docs/implementation/sil-sessiondb-retirement-path.md` | Tool-loop cutover landed at P6 |
| `docs/implementation/m6-sil-cutover-wiring-report-2026-08-06.md` | This report |
| `docs/implementation/era-b-cutover-status-2026-08-05.md` | M6 pointer |

## 3. Explicitly not done

| Item | Why |
|---|---|
| Default `SIL_ORCHESTRATOR=1` in cutover | Unstarted `:8700` would break chat |
| New recipe YAMLs / free-form DAGs | Forbidden / already complete |
| Retarget SIL generate via `:8910` | Wrong protocol (OpenAI vs Spark native) |
| Hermes replacement / SessionDB delete | Out of programme |
| Audit-track Conductor complexity “M6” | Different track |

## 4. Gates

| Gate | Result |
|---|---|
| `ops/tests/laptop-sil-m6.test.mjs` | shape |
| `ops/tests/spark-cutover-env-hygiene.test.mjs` | includes M6 row |
| `ops/laptop-sil-m6-prove.ts` | **`LAPTOP_SIL_M6_PROVE_OK`** |
| BE `silStrangler` / `silClient` units | hermetic (via prove) |
| Live `:8700` / `:8900` / OCR | soft (DEGRADED OK when tunnels down) |

## 5. Doctrine

| Check | Result |
|---|---|
| `SIL_SPARK_BASE_URL` → `:8900` | Required |
| Recipes alias-only (no host:port) | Required |
| Matrix `agent.tool_loop_v1` → `sil` | Required (source) |
| `SIL_ORCHESTRATOR` default off | Required |
| No `:8003` / `llm-genius` in active cutover | Required |
| Product OCR ≠ Spark `/v1/ocr` | Held |

## 6. Ops

```bash
# Shape + hermetic prove
node --test ops/tests/laptop-sil-m6.test.mjs
node --test ops/tests/spark-cutover-env-hygiene.test.mjs
npx --yes tsx ops/laptop-sil-m6-prove.ts

# Lab enable (only when SIL warm):
bash ops/ws-sil-ga-env.sh --apply
# source cutover env (has SIL_SPARK_*)
# export SIL_ORCHESTRATOR=1 SIL_BASE_URL=http://127.0.0.1:8700 SIL_INTEL_TOKEN=…
# cd projects/shinrai/intelligence && python -m sil.main
```

## 7. Resume / next

Awaiting review. Suggested later (not started): warm-live `chat.simple` under explicit `SIL_ORCHESTRATOR=1` when H200 tunnels are up; Product WS `llm-stack` retirement after sustained green.
