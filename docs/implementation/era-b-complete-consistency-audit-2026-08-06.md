---
title: Era B complete — repository consistency audit + next programme gate
description: >-
  Full audit of Spark Phase 3, Platform Integration, Era B, and programme M1–M6
  against binding architecture. Verdict: Era B COMPLETE. Founder-gated items
  remain deferred. Next coding milestone = SIL expansion (not Era B extension).
date: 2026-08-06
status: stop-audit
---

# Era B complete — repository consistency audit (2026-08-06)

| Field | Value |
|---|---|
| Authority | [era-b-cutover-status](era-b-cutover-status-2026-08-05.md) · [inference-topology-server-local](inference-topology-server-local.md) · [product-ws-to-spark-local-matrix](product-ws-to-spark-local-matrix.md) · [cursor-wiring-brief](cursor-wiring-brief.md) · [platform-integration-progress](platform-integration-progress.md) · [spark-parallel-tracks](spark-parallel-tracks-2026-08-03.md) · `projects/spark/config/inference-topology.json` |
| Prior STOP | [post-m6-repository-consistency-audit](post-m6-repository-consistency-audit-2026-08-06.md) |
| Hygiene gate | `ops/tests/spark-cutover-env-hygiene.test.mjs` **9/9 pass** (re-run this audit) |
| Invent-work | **None required for Era B** |
| Verdict | **Era B is COMPLETE. Implementation should move to SIL expansion — not extend Era B.** |

---

## 1. Repository consistency report

### 1.1 Spark Phase 3

| Check | Result | Evidence |
|---|---|---|
| `max_llm_residents=1` | **MATCH** | `inference-topology.json` · `ops/h200-spark-b1-bringup.sh` |
| Aliases `genius` / `embed` / `rerank` | **MATCH** | topology + B1 bringup |
| Gateway `:8900` + token identity | **MATCH** | B1 `SPARK_SECURITY__IDENTITY_MODE=token` |
| Genius OpenAI product surface `:8910` | **MATCH** | cutover env · genius proxy |
| Spark ABI / scheduler untouched by product | **MATCH** | SIL/proxy consume public HTTP only |

### 1.2 Platform Integration

| Check | Result | Evidence |
|---|---|---|
| Core ↔ Spark binding / status | **MATCH** | `LAPTOP_CUTOVER_PROVE_OK` (sustainment) |
| Embed/rerank via Spark backends | **MATCH** | GBrain spark backends · `LIVE_INGEST_E2E_OK` · `FE_CUTOVER_SMOKE_OK` |
| Hermes → genius `:8910` | **MATCH** | `HERMES_DIRECT_CHAT_OK` · `CORE_HERMES_CHAT_OK` |
| Product OCR ≠ Spark `/v1/ocr` | **MATCH** | cutover `SIL_PRODUCT_OCR_URL` / Unlimited-OCR `:9010` |
| Dual-path Era A compose defaults | **INTENTIONAL DRIFT** | base `deploy/product/docker-compose.yml` Era A; cutover override + env fragment are Era B |

### 1.3 Era B + programme M1–M6

| Milestone | Result | Prove / gate |
|---|---|---|
| **Era B base** | **MATCH** | B1 + tunnel + cutover env + Core/Hermes/GBrain |
| **M1** env hygiene | **MATCH** | hygiene **9/9** |
| **M2** Factory CAD `:8420–8422` | **MATCH** | `LAPTOP_FACTORY_CAD_PROVE_OK` |
| **M3** Qwen optional fail-soft | **MATCH** | empty URLs · `LAPTOP_QWEN9B_FAILSOFT_OK` |
| **M4** Factory IR→STEP · FastLane Path A | **MATCH** | `LAPTOP_FACTORY_INTEGRATION_PROVE_OK` |
| **M5** Meetings TranscriptIR / omnisearch / ASR `:8211` | **MATCH** | `LAPTOP_MEETINGS_M5_PROVE_OK` |
| **M6** SIL `SIL_SPARK_*` → `:8900` · strangler opt-in | **MATCH** | `LAPTOP_SIL_M6_PROVE_OK` · hygiene row 9 |

### 1.4 Compose / launchers / env / health / proves

| Surface | Result |
|---|---|
| Cutover env fragment | **MATCH** — FastLane empty, Qwen empty, SIL opt-in, Spark URLs |
| `docker-compose.spark-cutover.yml` | **MATCH** — retargets genius/embed/rerank |
| `docker-compose.factory-cad.yml` | **MATCH** — laptop CPU CAD |
| `deploy/llm-stack/` | **INTENTIONAL** — Era A GPU plane retained until founder teardown |
| Era B launchers (`h200-server-bringup`, `h200-laptop-cutover-up`, `laptop-hermes`, Factory, SIL prove) | **MATCH** |
| Required proves use Bearer for Spark | **MATCH** |
| Soft unauthenticated DEGRADED probes (M4 optional) | **OK** — not required-path hard fails |

---

## 2. Bug report

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| B-1 | Medium (operator trap) | `ops/h200-platform-bringup.sh` / `ops/h200-restart-multi.sh` still raise `max_llm_residents` to 3 with no hard stop | **FIXED this audit** — hard-stop unless `SHINRAI_ALLOW_MULTI_LLM=1`; points to B1 path |
| B-2 | Low (prove flake) | M4 sample `POST /job` used 12s abort → false `status=0` under load | **FIXED earlier sustainment** — 120s timeout in `laptop-factory-integration-prove.ts` |
| — | — | No broken Era B required startup / routing / wrong default enablement | **None** |

No redesign. No invent-work beyond the two protective fixes above.

---

## 3. Drift report

| Drift | Intentional? | Notes |
|---|---|---|
| Base product compose still Era A (`:8003`/`:8004`/`llm-qwen9b`) | **Yes** | Cutover = override + env; teardown founder-gated |
| `deploy/llm-stack` present | **Yes** | Rollback / WS historical |
| Multi-LLM lab scripts remain in tree | **Yes** | Now hard-stopped for Era B |
| Soft genius/spark probes without Bearer mark DEGRADED | **Yes** | Optional; Bearer paths proven separately |
| `factory_conductor` qwen default URL if env unset | **Footgun off cutover** | Cutover sets empty → no default; do not “fix” into invent-work |
| SIL Phases 4–6 closed vs informal “Phase 4” naming | **Naming collision** | See blueprint — expansion ≠ reopen SIL P4 |

---

## 4. Files needing fixes (this audit)

| File | Change |
|---|---|
| `ops/h200-platform-bringup.sh` | Superseded banner + exit 2 unless `SHINRAI_ALLOW_MULTI_LLM=1` |
| `ops/h200-restart-multi.sh` | Same |
| `ops/laptop-factory-integration-prove.ts` | (prior) sample job timeout 120s |

---

## 5. Files intentionally untouched

- `deploy/llm-stack/**` — founder teardown gate
- `deploy/product/docker-compose.yml` Era A defaults — dual-path until founder go
- `projects/spark/**` scheduler / residency / ABI — black box
- SIL recipe YAMLs — no new recipes without OAD
- `SIL_ORCHESTRATOR` defaults — remain opt-in
- Meetings ADRs 0010–0020 kernel — deferred beyond M5
- mmproj / spark-vision wiring — blocked
- Moat / `ApprovalActionKind` union — sacred, unchanged

---

## 6. Remaining founder-gated items

| Item | Accidentally enabled? | Evidence |
|---|---|---|
| Product WS `llm-stack` teardown | **No** | Directory + Era A compose intact |
| Default `SIL_ORCHESTRATOR=1` | **No** | Cutover comments only; `silStrangler` requires `=== "1"`; hygiene asserts opt-in |
| Spark vision / mmproj | **No** | Gap notes in topology / Spark args; no Era B enablement |
| Multi-LLM Spark residency (`max_llm>1`) | **No** | topology `superseded_do_not_enable`; B1 `MAX_LLM=1`; multi scripts hard-stopped |

**Do not implement these.**

---

## 7–9. Roadmaps

See companion blueprint:

**[sil-expansion-programme-blueprint-2026-08-06.md](sil-expansion-programme-blueprint-2026-08-06.md)**

Covers: SIL expansion (user “Phase 4” intent, **not** closed SIL Phase 4), Phase 5 dependency map, production deployment roadmap, and next coding milestone.

---

## 10. Final recommendation

```text
Era B is COMPLETE.
Repository matches architecture on the cutover path.
Do NOT extend Era B with invent-work.
Next coding milestone = SIL Expansion Programme
  (warm-live strangler prove → OAD-gated new capabilities),
  using closed SIL Phases 4–6 as frozen baseline.
```

### Suggested next coding milestone (ordered)

1. **SIL-X.0** — Operator-gated warm-live: Core with `SIL_ORCHESTRATOR=1` + live `:8700`/`:8900` chat prove (no new recipes).
2. **SIL-X.1** — Founder OAD for first expansion slice (pick one: meeting-intelligence recipe **or** factory-intelligence bridge **or** multi-agent budget) — design-only until OAD signed.
3. Parallel founder ops: llm-stack teardown decision (separate from SIL-X).

---

## Sustainment evidence (already green this session)

| Marker | Status |
|---|---|
| `LAPTOP_CUTOVER_PROVE_OK` | Done |
| `LIVE_INGEST_E2E_OK` | Done |
| `FE_CUTOVER_SMOKE_OK` | Done |
| `HERMES_DIRECT_CHAT_OK` / `CORE_HERMES_CHAT_OK` | Done |
| `LAPTOP_FACTORY_CAD_PROVE_OK` / `LAPTOP_FACTORY_INTEGRATION_PROVE_OK` | Done |
| Hygiene 9/9 | Re-verified this audit |
