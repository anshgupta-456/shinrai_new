---
title: Platform Integration Phase — progress
description: >-
  Progress ledger for integrating Spark into the Shinrai product plane without
  modifying Spark Phase 3 architecture or starting Meetings/SIL application work.
date: 2026-08-02
last_updated: 2026-08-02
---

# Platform Integration Phase — progress

| Field | Value |
|---|---|
| Audit A/B | [platform-integration-phase-audit-2026-08-02.md](platform-integration-phase-audit-2026-08-02.md) |
| C/D validation | [platform-integration-cd-validation-report-2026-08-02.md](platform-integration-cd-validation-report-2026-08-02.md) |
| Spark Phase 3 | Frozen — no runtime/ABI changes |

---

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| **A** Audit | ✅ | Subsystem inventory + dependency graph |
| **B** Matrix | ✅ | Integration matrix |
| **C** Wiring | ✅ | SparkClient + OpenAI embed/rerank adapters + SSE generate |
| **D** Live validation | 🟡 | Hermetic **10/10**; live gateway **BLOCKED** (no Spark on host) |
| **D–H** product plane | ✅ verify | GBrain/Ingest/Factory/Moat/Memory already wired (Hermes path) |
| **I** E2E | 🟡 | Hermetic integration smoke; live pending |
| **J** Bugfixes | ✅ | SSE generate fix; health/error mapping |
| **K** Deliverables | ✅ | See validation report |

---

## Phase C/D — what landed

| File | Role |
|---|---|
| `BE/src/lib/sparkClient.ts` | Public-gateway client: health report, SSE generate/stream/cancel, embed(+OpenAI compat), rerank(+documents), ocr, error map |
| `BE/src/app.ts` | `/health` → `spark` = full health report |
| `BE/tests/spark-client.smoke.mjs` | Hermetic protocol suite + optional `SHINRAI_SPARK_LIVE=1` |
| Embed decision | [platform-integration-embed-adapter-decision.md](platform-integration-embed-adapter-decision.md) |
| OCR recommendation | [platform-integration-spark-ocr-recommendation.md](platform-integration-spark-ocr-recommendation.md) |

Env:

| Var | Meaning |
|---|---|
| `SHINRAI_SPARK_URL` | Gateway base; unset = OFF |
| `SHINRAI_SPARK_TOKEN` | Optional Bearer |
| `SHINRAI_SPARK_TIMEOUT_MS` | Default 30000 |
| `SHINRAI_SPARK_LIVE` / `SHINRAI_SPARK_LIVE_URL` | Optional live probe in smoke |

Hermes chat path **unchanged**. Product OCR **unchanged**.

---

## Phase K — deliverables

1. **Dependency graph / matrix** — A/B audit + canvas  
2. **Files modified** — listed above  
3. **Bugs fixed** — SSE generate assumption; thin health; coarse errors  
4. **Integration tests** — hermetic 10/10 passed  
5. **Live Spark report** — blocked pending deploy  
6. **Remaining blockers** — live URL + models + identity mapping; GBrain path still `:8220` — tracked in [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md) §4 (platform live cutover)  
7. **Embed adapter** — **sufficient** BE-side; do not modify Spark  
8. **OCR** — optional only; policy aligns **P5-C4**  
9. **Production readiness** — product plane ready; Spark plane client-ready, not live-proven here  

## Out of scope (stop line)

- Meetings pipeline  
- SIL DAG / recipes (see Phase 4/5 programmes)  
- Hermes replacement  
- Spark scheduler/residency/ABI changes  
- MCP broker  
