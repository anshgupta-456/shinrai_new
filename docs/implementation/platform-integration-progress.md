---
title: Platform Integration Phase — progress
description: >-
  Progress ledger for integrating Spark into the Shinrai product plane without
  modifying Spark Phase 3 architecture or starting Meetings/SIL application work.
date: 2026-08-02
last_updated: 2026-08-03
---

# Platform Integration Phase — progress

| Field | Value |
|---|---|
| Audit A/B | [platform-integration-phase-audit-2026-08-02.md](platform-integration-phase-audit-2026-08-02.md) |
| C/D validation | [platform-integration-cd-validation-report-2026-08-02.md](platform-integration-cd-validation-report-2026-08-02.md) |
| Spark Phase 3 | Frozen — no runtime/ABI changes |
| After Phase 6 | **Next parallel track** — [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) |

---

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| **A** Audit | ✅ | Subsystem inventory + dependency graph |
| **B** Matrix | ✅ | Integration matrix |
| **C** Wiring | ✅ | SparkClient + OpenAI embed/rerank adapters + SSE generate |
| **D** Live validation | 🟡 | Hermetic **14/14**; live gateway **BLOCKED** (no Spark on host) — **unblocks next** |
| **D–H** product plane | ✅ verify | GBrain/Ingest/Factory/Moat/Memory already wired (Hermes path) |
| **I** E2E | 🟡 | Hermetic integration smoke; **live pending** — **unblocks next** |
| **J** Bugfixes | ✅ | SSE generate fix; health/error mapping |
| **K** Deliverables | ✅ | See validation report |

### Live cutover checklist (next session on WS/Spark)

1. Start Spark gateway; set `SHINRAI_SPARK_URL` + token in product env
2. `SHINRAI_SPARK_LIVE=1` smoke (`BE/tests/spark-client.smoke.mjs`)
3. Point GBrain embed off host `:8220` → Spark:
   - `SHINRAI_EMBED_URL=$SHINRAI_SPARK_URL`
   - `SHINRAI_EMBED_BACKEND=spark`
   - optional `SHINRAI_EMBED_TOKEN` / `SHINRAI_SPARK_TOKEN`
4. Core JWT ↔ Spark identity binding — **hermetic done** (`sparkIdentity.ts` +
   `SHINRAI_SPARK_TOKEN_MAP` / `REQUIRE_MAP` + authed `/agent/spark/binding`); **live proof still needs WS**
5. Record live evidence in this ledger (Phase D/I → ✅)

**Hermetic prep (2026-08-03):** GBrain `EmbedClient` supports `SHINRAI_EMBED_BACKEND=spark` (single-text `/v1/embed` loop) — unit tests green; live flip still needs WS.

**Hermetic identity (2026-08-03):** Core tenant → Spark Bearer map + auto `session_id=core:{tenant}:{product}:{user}`; fail-closed when `SHINRAI_SPARK_REQUIRE_MAP=1`. Smoke covers map hit, require miss, default-token fallback. Authed binding probe never returns the token.

---

## Phase C/D — what landed

| File | Role |
|---|---|
| `BE/src/lib/sparkClient.ts` | Public-gateway client: health report, SSE generate/stream/cancel, embed(+OpenAI compat), rerank(+documents), ocr, error map, optional `identity` |
| `BE/src/lib/sparkIdentity.ts` | Core tenant → Spark Bearer map + session_id correlation + auth helper |
| `BE/src/routes/spark.ts` | Authed `GET /agent/spark/binding` + `/agent/spark/status` (token never returned) |
| `BE/src/app.ts` | `/health` → `spark` = full health report; mounts spark router |
| `BE/tests/spark-client.smoke.mjs` | Hermetic protocol suite + identity map/require + optional `SHINRAI_SPARK_LIVE=1` |
| Embed decision | [platform-integration-embed-adapter-decision.md](platform-integration-embed-adapter-decision.md) |
| OCR recommendation | [platform-integration-spark-ocr-recommendation.md](platform-integration-spark-ocr-recommendation.md) |

Env:

| Var | Meaning |
|---|---|
| `SHINRAI_SPARK_URL` | Gateway base; unset = OFF |
| `SHINRAI_SPARK_TOKEN` | Optional Bearer (single-tenant fallback) |
| `SHINRAI_SPARK_TOKEN_MAP` | JSON `coreTenantId → token \| {token, spark_tenant}` |
| `SHINRAI_SPARK_REQUIRE_MAP` | `1` = fail-closed if tenant missing from map |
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
6. **Remaining blockers** — live URL + models; identity **hermetic done**, live map proof pending; GBrain path still `:8220` — tracked in [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md) §4 (platform live cutover)  
7. **Embed adapter** — **sufficient** BE-side; do not modify Spark  
8. **OCR** — optional only; policy aligns **P5-C4**  
9. **Production readiness** — product plane ready; Spark plane client-ready, not live-proven here  

## Out of scope (stop line)

- Meetings pipeline  
- SIL DAG / recipes (see Phase 4/5 programmes)  
- Hermes replacement  
- Spark scheduler/residency/ABI changes  
- MCP broker  
