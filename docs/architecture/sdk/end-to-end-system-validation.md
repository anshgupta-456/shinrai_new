---
title: End-to-End System Validation (Laptop + H200)
description: >-
  Validation + bug-fix milestone proving Shinrai workflows on laptop Core/FE
  with H200 AI services via SSH tunnels. No architecture redesign.
date: 2026-08-08
status: GO
authority: >-
  Founder e2e validation directive · laptop-h200-topology-correction.md ·
  factory-vlm-h200-acceptance.md · h200-global-resource-management-acceptance.md ·
  local-h200-final-acceptance.md
---

# End-to-End Shinrai System Validation — Laptop + H200

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Scope:** Validate existing seams; fix smallest bugs only.  
> **Forbidden:** Plugin Runtime · Marketplace · Planner · Execution Graph · WR redesign · Product WS · second scheduler/GPU manager  
> **Companion:** `docs/architecture/sdk/local-h200-final-acceptance.md`

## FINAL STATUS

```
END-TO-END SHINRAI LOCAL + H200 = GO
```

Updated 2026-08-08 (Factory VLM in-pipeline fix): Factory sidecar points at Spark-managed `:8083` OpenAI surface with Spark `:8900` residency ensure for alias `factory-vlm`; Genius fallback disabled; live A–E + FI QA/report proven.

---

## 1. Topology (LIVE-PROVEN 2026-08-08; post-proof SSH LIVE-BLOCKED)

```
LAPTOP                                          H200 (anshgupta456ansh@192.168.2.69)
  Core  :3001  node (BE tsx)                      Spark gateway     :8900  python
  FE    :3137  next start-server                  genius llama      :8082
  Factory sidecar :8420                           Factory VLM+mmproj:8083
  ssh.exe LocalForward only ↓                     SIL :8700 · Hermes :8801
    8900,8910,8082,8083,8700,8801,                Unlimited-OCR :9010
    9010,8210,8211,8209,8829                      GBrain :8210 · ASR :8211
                                                  ingest :8209
```

| Check | Result | Tag |
|-------|--------|-----|
| AI ports owned by `ssh.exe` | full forward set incl. `:8083` during proofs | **LIVE-PROVEN** |
| Core/FE owned by `node.exe` | yes | **LIVE-PROVEN** |
| No local llama-server / hermes / gbrain / OCR / Spark | process scan empty of those | **LIVE-PROVEN** |
| Local `ollama` present | operator tooling; unused by Core | **EXPECTED LIMITATION** |
| H200 listeners | verified via SSH during proofs | **LIVE-PROVEN** |
| Product WS | unused | **LIVE-PROVEN** |
| PatentLMM | not disturbed | **LIVE-PROVEN** |
| Post-session H200 reachability | ping/SSH timeout | **LIVE-BLOCKED** (network) |

---

## 2. Service ownership

| Service | Physical host | Laptop access | Tag |
|---------|---------------|---------------|-----|
| Core / FE / Factory sidecar | Laptop | direct | LIVE-PROVEN |
| Spark, genius, embed, rerank, Factory VLM | H200 | SSH LocalForward | LIVE-PROVEN |
| SIL, Hermes, GBrain, OCR, ASR, ingest | H200 | SSH LocalForward | LIVE-PROVEN |

---

## 3. Workflow diagrams (as exercised)

### A — Chat (FE → Core → Hermes → Genius)

```
FE /api/dev-login → JWT → Core /agent/chats/:id/turns → Hermes :8801 → Genius :8082
```

Also: Spark `/v1/generate` model=`genius` (SSE).

Authenticated UI/API journey: **LIVE-PROVEN** (dev-login gated; `/auth/session` correctly rejects JWT).

### B — RAG / Brain

```
ingest :8209 → chunks
GBrain /index → Spark /v1/embed
GBrain /search → Spark /v1/embed + /v1/rerank
```

### C — Factory

```
Factory Runtime :8420
  → factory_vlm_spark.ensure (Spark :8900, alias factory-vlm)
  → OpenAI multimodal host.docker.internal:8083/v1 (qwen35-9b-vision + mmproj)
  → SketchIR → hydrate → Factory Intelligence QA/report
```

### D — OCR

```
Unlimited-OCR :9010 /health model_loaded=true
```

### E–F — Developer / Meeting

Meeting: Meetings Runtime transcript → Meeting Intelligence timeline/actions (**LIVE-PROVEN**).  
Developer Runtime: BE `test:workspace` (**UNIT-PROVEN**).

---

## 4. Test matrix

| ID | Workflow | Result | Tag |
|----|----------|--------|-----|
| A1 | Genius OpenAI :8082 | HTTP 200; empty `content` (thinking channel) | LIVE-PROVEN / ENGINE-LIMITED |
| A2 | Spark generate genius | SSE tokens | LIVE-PROVEN |
| A3 | Hermes `/v1/chat/completions` | PONG ~24s | LIVE-PROVEN |
| A4 | FE→Core→Hermes authenticated turn | PONG via `/api/dev-login` JWT | **LIVE-PROVEN** |
| B1–B3 | ingest / GBrain / isolation | prior session | LIVE-PROVEN |
| C1–C2 | VLM vision + warm | shape describe | LIVE-PROVEN |
| C3 | Spark factory-vlm | READY after enable | LIVE-PROVEN |
| C4 | malformed image | HTTP 400 | LIVE-PROVEN |
| C5 | Factory Runtime + FI hydrate QA/report | simple + engineering + malformed | **LIVE-PROVEN** |
| C6 | Factory Runtime → Spark factory-vlm in-pipeline | ensure+`:8083` extract; no Genius fallback | **LIVE-PROVEN** |
| C7 | Factory VLM eng/warm/malformed/Spark-down | 400 controlled; spark_unavailable | **LIVE-PROVEN** |
| D1–D2 | OCR | prior | LIVE-PROVEN |
| E* | Developer Runtime / Intelligence | workspace suite | UNIT-PROVEN |
| F1 | Meeting timeline/actions/followup | `adhoc-workspace` | **LIVE-PROVEN** |
| F2 | Calendar OAuth | — | CREDENTIAL-BLOCKED |
| G1 | Genius after VLM | generate 200 | LIVE-PROVEN |
| G2 | unknown alias | 404 | LIVE-PROVEN |
| GPU | four residents READY | genius/embed/rerank/factory-vlm | LIVE-PROVEN |
| R1 | C1 `resources{}` on live status | present; CONFIGURED + UNAVAILABLE tags | **DEPLOYMENT-VERIFIED** |
| R2 | inflight during cancel | 1 → 0; no FAILED | **LIVE-PROVEN** |
| R3 | SPARK-LEDGER kv_* on remote status | SNAPSHOT IPC → ledger gauges | **UNIT-PROVEN** (deploy for LIVE) |

---

## 5. Real user journeys

| Journey | Input | Services | Result | Tag |
|---------|-------|----------|--------|-----|
| 1 Chat | FE dev-login + turn “PONG” | FE, Core, Hermes, Genius | SSE message PONG ~24s | **LIVE-PROVEN** |
| 2 Engineering drawing QA | handwritten-sketch samples + hydrate | Factory Runtime, FI | QA + report | **LIVE-PROVEN** |
| 3 Meeting actions | `adhoc-workspace` | Meeting Intelligence | timeline + actions export | **LIVE-PROVEN** |
| 4 Workspace search | BE suite | Dev Runtime | green | UNIT-PROVEN |
| 5 Cross-context isolation | GBrain | GBrain, Spark | walls hold | LIVE-PROVEN (prior) |

---

## 6–9. GPU / KV / cancellation / residency

| Topic | Evidence | Tag |
|-------|----------|-----|
| PINNED genius/embed/rerank READY | `/v1/status` | LIVE-PROVEN |
| factory-vlm READY | after factory-vlm bringup | LIVE-PROVEN |
| Live `resources{}` | deployed after C1 sync+restart | **DEPLOYMENT-VERIFIED** |
| Configured capacity | managed 144GB, reserve 6GB | CONFIGURED |
| Ledger kv/weights on control plane | SNAPSHOT frame + `RemoteBudgetClient.refresh_snapshot` | **UNIT-PROVEN** |
| Per-model weights / inflight / leases | `models[]` | LIVE-PROVEN |
| Cancel CLIENT_GONE | inflight 1→0 | **LIVE-PROVEN** |
| Destructive eviction | not run | NOT-PROVEN (policy) |

---

## 10–15. OCR / Factory VLM / GBrain / Dev / Meeting / isolation

OCR remains **service-owned** (not Spark). Isolation: corporate index invisible to other tenant/education (**LIVE-PROVEN** prior). Meeting calendar OAuth **CREDENTIAL-BLOCKED**.

---

## 16. Performance baseline (samples)

| Path | Sample latency |
|------|----------------|
| Authenticated Core turn | ~24024ms |
| Spark generate genius | ~100–200ms class |
| Hermes chat | ~24s |
| Factory VLM vision | ~110–154ms |
| Cancel settle | ~2s to inflight=0 |

---

## 17–18. Bugs found / fixed

| Bug | Class | Fix | Tag |
|-----|-------|-----|-----|
| Live Spark missing C1 `resources{}` | DEPLOYMENT DRIFT | SCP C1 sources to H200; `h200-spark-b1-bringup.sh` + factory-vlm bringup | **DEPLOYMENT-VERIFIED** |
| Stale tunnel without `:8083` | ops (prior) | full LocalForward set | LIVE-PROVEN |
| factory-vlm ABSENT while engine warm | residency (prior) | admin enable / bringup | LIVE-PROVEN |
| FI `job_not_found` without hydrate | EXPECTED LIMITATION | use existing `POST /factory-intel/jobs/hydrate` with Runtime JSON | LIVE-PROVEN (seam) |

No architecture redesign. No Product WS. No auth weaken.

---

## 19. Remaining limitations

1. **Remote SPARK-LEDGER gauges** — **UNIT-PROVEN** via `FrameKind.SNAPSHOT` + `RemoteBudgetClient.refresh_snapshot` on `/v1/status`; live H200 proof is a deploy gate (still honest UNAVAILABLE if engine unreachable).
2. **Calendar OAuth** — CREDENTIAL-BLOCKED (explicitly non-blocking for this GO).
3. **Engine-kill recovery** — intentionally not live-tested.
4. Genius OpenAI empty content — ENGINE-LIMITED.
5. Multimodal vision uses Spark-managed OpenAI `:8083` (not `/v1/generate` body) — **CONFIGURED** by Spark Phase-3 text-only ABI; residency still Spark-gated.

---

## 20. Exact test counts

| Suite | Result |
|-------|--------|
| Spark unit+integration+architecture | **1023 passed**, 1 deselected |
| Factory `test_factory_vlm_spark` | **4 passed** |
| BE `npm run test:workspace` `SHINRAI_WORKSPACE_RUNTIME=0` | **exit 0** |
| BE `npm run test:workspace` `SHINRAI_WORKSPACE_RUNTIME=1` | **exit 0** |

---

## Acceptance checklist

- [x] Topology correct; AI on H200 via SSH
- [x] No accidental laptop Spark/Hermes/GBrain/OCR
- [x] Core / FE / Spark / Genius / Embed / Rerank / Factory VLM / OCR / Hermes / GBrain healthy
- [x] RAG index/search with isolation (prior)
- [x] Factory VLM vision warm path
- [x] Factory QA/report via Runtime hydrate
- [x] Factory → Spark factory-vlm in-pipeline
- [x] Genius healthy after VLM
- [x] Unknown alias 404; malformed VLM 400
- [x] FE authenticated chat (dev-login)
- [x] Safe cancel + inflight release
- [x] C1 `resources{}` deployed
- [x] Meeting timeline/actions
- [x] No Product WS / WR redesign / Plugin Runtime / Marketplace
- [x] Control-plane SPARK-LEDGER kv_* — UNIT-PROVEN (SNAPSHOT IPC; deploy for LIVE)
- [ ] Calendar OAuth — CREDENTIAL-BLOCKED (non-blocking)

**STOP.** See `local-h200-final-acceptance.md` for Factory VLM wiring evidence.
