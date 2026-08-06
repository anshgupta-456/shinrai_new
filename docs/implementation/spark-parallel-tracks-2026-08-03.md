---
title: Parallel tracks after Phase 6 — 2026-08-03
description: Active parallel work after desktop Stages 0–12 exit.
date: 2026-08-03
last_updated: 2026-08-03
---

# Parallel tracks after Phase 6

Phase 6 desktop Stages **0–12** are complete ([exit ARB](../architecture/sil-phase6-exit-arb-2026-08-03.md)). These tracks run **in parallel** — not as Stage 13.

| Track | Status | Next concrete step | Evidence / authority |
|---|---|---|---|
| **Platform live cutover** | ✅ code path + **genius OpenAI `:8910`** | H200 bringup → proxy → laptop cutover-up; matrix [product-ws-to-spark-local-matrix](product-ws-to-spark-local-matrix.md) | [platform-integration-progress](platform-integration-progress.md) |
| **Product WS GPU retirement** | 🟡 cutover wired | Live prove Hermes chat via `:8910`; stop `llm-stack` on WS once green | `docker-compose.spark-cutover.yml` · `h200-genius-openai-proxy` |
| **B1–B6 desktop-owns-state** | 🟡 B1 chats ✅ + **B4 history inject ✅** | Next: B6 moat move / SessionDB write-disable / runs on desktop | `localFirst/history.ts` · `npm run test:local-first` |
| **MCP three-plane** | ✅ Stage 9 gate 53/53 | Optional live invoke vs H200 + Unlimited-OCR URL | [inference-topology-server-local](inference-topology-server-local.md) · `desktop/stage9` |
| **Local↔server ingest slice** | ✅ hermetic + **live** Unlimited-OCR + Spark · Paddle `:8829` | Optional: wire ingest sidecar `:8209` → paddle on H200 | [evidence](evidence/local-first-live-h200-2026-08-04.json) |
| **Platform OCR policy** | ✅ Policy held | Keep Unlimited-OCR product path; Spark OCR optional only | P5-C4 · OCR recommendation |
| **B9 Spark-host privacy** | 🟡 Code+preflight shipped; live prove open | Run `ops/spark-b9-host-preflight.sh` on appliance; Spark `ZeroPersistenceAuditor` already fail-closes | Phase 6 exit ARB §2 · hostguard |
| **DT-2 vector CoW** | ✅ CoW + arbiter + utilityProcess | Full Electron shell product UI still later | Stage 5 gate · `gate:electron-compact` |
| **M0-b / arm64 / sm_121** | 🟡 Hardware-blocked | Resume when DGX/empirical spike host available | [HARDWARE-BLOCKED](spark-m0b-hardware-blocked-2026-08-02.md) |
| **Retrieval quality lift** | 🟡 Local half + text_reports slice; Spark answer-acc open | Spark verify/rerank + synth for answer accuracy >31.3% | Stage 5 **50/50** · `gate:text-reports` **7/7** · doc Recall@5=0.917 · support=0.85 |
| **Electron shell RSS** | ✅ Product-plane footprint ≤260 MB proven | Optional: main process budget headroom (elevated at ~70% of 128 MB) | `rssGovernor` product_rss · `gate:electron-rss` **11/11** |
| **Desktop product shell** | ✅ picker + chrome + rail + dock + Hermes + page lists/sync + meetings + RSS | Next: live OAuth Google sync prove on WS | `desktop/shell` · hermetic 22/22 · attach 19/19 |
| **Factory** | Own plane | Factory roadmap — not blocked on Phase 6 | Factory docs |
| **Multi-Spark scale-out** | Later | After single-box local-first is live | Roadmap §4 |

## Tool-loop cutover (done this exit)

When `SIL_ORCHESTRATOR=1`, Core routes `agent.tool_loop_v1` → **SIL** (no longer Hermes). Rollback: matrix row → `"hermes"` or flag off.

## Suggested session order

1. Platform live cutover on WS/Spark host  
2. B9 live prove on appliance (`ops/spark-b9-host-preflight.sh` + Spark boot)  
3. Retrieval quality lift / Electron product shell (DT-2 ✅; local eval n=16 ✅; fleet RSS governor ✅)  
