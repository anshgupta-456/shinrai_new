---
title: Spark Compute-Plane Acceptance & Automatic Residency Validation
description: >-
  Acceptance evidence that bound-model request-path residency, warm path,
  inflight protection, cancellation, unknown-alias fail-closed, and engine
  recovery behave as designed — without inventing aliases or claiming
  engine-limited features.
date: 2026-08-08
status: GO with LIVE-BLOCKED items called out
authority: >-
  spark-gpu-runtime-*.md · spark-b2-residency-observability.md ·
  spark-gpu-runtime-audit.md (partially stale) · live H200 + tunnel evidence
---

# Spark Compute-Plane Acceptance & Automatic Residency Validation

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Milestone:** Validation / hardening only — **STOP** after this report  
> **Forbidden:** Plugin Runtime · Marketplace · Execution Graph · Planner · Product WS · WR/SIL/Core redesign

**Automatic residency** means: previously **registered / bound / approved** aliases may be promoted via `ensure_ready`. It does **not** mean download, invent, select, or Hugging Face fetch at request time.

---

## 1. Current topology

```
LAPTOP (client/control)                 H200 (AI/compute)
  Core :3001  (node)                      Spark :8900
  FE   :3137  (node)                      Embed llama :8080
  SSH LocalForward → H200 loopback        Rerank llama :8081
                                          Genius llama :8082
                                          Genius proxy :8910
                                          SIL :8700 · Hermes :8801
                                          OCR :9010 · GBrain :8210
                                          ASR :8211 · ingest :8209 · Paddle :8829
```

Product WS: **unused**.

---

## 2. H200 process ownership (live 2026-08-08)

| Port | Service | Owner (evidence) |
|------|---------|------------------|
| 8900 | Spark gateway | `python -m spark` pid≈2842667 |
| 8080 | embed engine | `llama-server` |
| 8081 | rerank engine | `llama-server` |
| 8082 | genius engine | `llama-server` |
| 8910 | genius OpenAI proxy | `python3` |
| 8700 | SIL | `python -m sil.main` |
| 8801 | Hermes | `hermes` / hermes_cli |
| 9010 | Unlimited-OCR | `python` under gpurun (`model_loaded=true`) |
| 8210 | GBrain | `uvicorn shinrai_gbrain` |
| 8211 / 8209 / 8829 | ASR / ingest / Paddle | H200 python |

Spark B1 brought up via `ops/h200-server-bringup.sh` (OCR skipped first, then `h200-unlimited-ocr-bringup.sh`). PatentLMM / other campus jobs **not** killed.

---

## 3. Laptop tunnel ownership (live)

| Port | Listener process |
|------|------------------|
| 8900, 8910, 8082, 8700, 8801, 9010, 8210, 8211, 8209, 8829 | **`ssh`** (LocalForward) |
| 3001, 3137 | **`node`** (Core / FE) |

Note: laptop `:8080` may host unrelated local `httpd` when tunnels are down; cutover tunnels do **not** forward 8080/8081 (engines are H200-only behind Spark). No laptop Hermes/GBrain/OCR/Spark AI owners observed on the AI tunnel ports.

---

## 4. Bound model inventory

| Alias | Digest (live) | Manifest | How bound |
|-------|---------------|----------|-----------|
| `genius` | `sha256:a63a89c3…f200d5` | `gemma-4-26b-a4b-qat` | admin enable+flip (B1 bring-up) |
| `embed` | `sha256:b6a972d4…903adf` | `bge-m3` | admin enable+flip |
| `rerank` | `sha256:e9f4c377…30e6bcca` | `bge-reranker-v2-m3` | admin enable+flip |

`autoload_aliases = []` in config (wired in code, **empty in deployment**).  
Present-as-manifest but **not** B1-bound: `gemma-4-e4b-it`, `gemma-4-12b-it`, `null-probe` (tier **warm**).

`max_llm_residents = 1` unchanged.

---

## 5. READY model inventory (live `/v1/status`)

All three bound digests: **`state=ready`**, `holds_memory=true`, `generation=1`, engine_state=`device_ready`, `request_path_residency=true`.

GPU block: `capability=ledger_only`, util/temp **null** (honest).

---

## 6. Cold promotion evidence

| Path | Result |
|------|--------|
| **Unit** `test_ensure_ready_promotes_cold_bound_alias` | **PASS** — bound+ABSENT → READY via `ensure_ready` |
| **Unit** `test_ensure_ready_single_flight_concurrent_cold_promote` | **PASS** |
| **Live** cold on non-PINNED alias | **NOT exercised** — no safe live non-PINNED **bound** alias; did **not** invent/bind `null-probe` or disable B1 PINNED residents |

Verdict: request-path cold promote is **IMPLEMENTED and unit-proven**. Live cold on production PINNED trio deliberately skipped (doctrine + safety).

---

## 7. Warm request evidence (LIVE)

| Call | Alias | Wall time | Outcome |
|------|-------|-----------|---------|
| generate #1 | `genius` | ~0.14 s | SSE chunks incl. `OK` / stop |
| generate #2 | `genius` | ~0.14 s | success; new `request_id` |

Metrics after: `spark_plugins_residency_promotions_total{outcome="already_ready"}` ≥ 6 — **no second load**. Digests unchanged; `generation` still 1.

---

## 8. Inflight protection evidence

| Path | Result |
|------|--------|
| `test_warm_cold_eviction_refuses_while_inflight` | **PASS** |
| `test_should_evict_cold_does_not_evict_when_inflight` | **PASS** |
| Scheduler `enter`/`leave` wiring | Code: `scheduler/loop.py` |
| Live concurrent eviction against non-PINNED | **NOT-PROVEN live** (B1 residents are PINNED; eviction inert) |

---

## 9. Cancellation evidence

| Path | Result |
|------|--------|
| `test_watch_disconnect_cancels_token` → `CLIENT_GONE` | **PASS** |
| `test_aiter_disconnect_stops_stream` | **PASS** |
| Engine IPC cancel conformance | Existing conformance suite (in Spark unit) |
| Live SSE disconnect + lease release | **NOT-PROVEN live** (unit-proven only this run) |

---

## 10. Unknown alias evidence (LIVE)

```
POST /v1/generate model=definitely-not-a-real-alias-xyz
→ HTTP 404
→ {"code":"MODEL_RESIDENCY_UNAVAILABLE","message":"unknown_digest:unknown_alias",...}
```

Metrics: `spark_plugins_residency_promotions_total{outcome="unknown_alias"}` incremented.  
No download, no invent, no GPU allocation for unknown.

---

## 11. Engine recovery evidence

| Path | Result |
|------|--------|
| `note_engine_lost` READY→DRAINING→ABSENT | Unit **PASS** |
| `recover_residents` re-enable / flag-off | Unit **PASS** |
| Container hooks `on_lost` / `on_recovered` | Wired in `bootstrap/container.py` |
| **Live** controlled engine kill + reload + new generate | **LIVE-BLOCKED** — not performed (campus GPU sharing / avoid collateral; prefer harness) |

Old request auto-resume: **NOT IMPLEMENTED** by design (unit + WR sticky law).

---

## 12. Qwen status

**Qwen is not registered/bound in Spark.**

- No `projects/spark/models/*/qwen*` manifest  
- Not in B1 topology / alias table  
- Name appears only as architecture forbid-list token + product cutover scrub of sidecar URLs  
- Factory VLM Qwen (historically `:8009`) is **outside** Spark residency  

> **Qwen cannot be request-path promoted because it is not currently registered/bound.**  
> This is expected behavior, not a failure.

---

## 13. B1 resident evidence

| Alias | Manifest `tier` | Live state | Eviction |
|-------|-----------------|------------|----------|
| genius | **pinned** | READY | Never (policy) |
| embed | **pinned** | READY | Never |
| rerank | **pinned** | READY | Never |

Manifests not changed this milestone. `max_llm_residents=1` intact. Warm generate did not reload.

---

## 14. KV ledger evidence

| Claim | Status |
|-------|--------|
| Admission reserves ledger KV | **IMPLEMENTED** (admission + budget) |
| Stream finally releases lease | **IMPLEMENTED** (`_wrap_stream`) |
| Cancel releases lease | **IMPLEMENTED** (cancel → stream finally) |
| Spark owns physical KV pages / page reclaim | **ENGINE-LIMITED** — llama-server |
| Continuous batching beyond `-np` | **ENGINE-LIMITED / not claimed** |
| Watermarks 75/85/93/97 | **FUTURE** — not claimed |
| NVML util/temp in control plane | **ENGINE-LIMITED** — nulls kept |

Live `/v1/status` GPU: `ledger_only` + null util/temp.

---

## 15. Admission evidence

Live: `admission_possible=true`, engine `device_ready`. Bring-up smoke: embed/rerank/generate **PASS**. Warm generate admitted in ~140 ms (resident path).

---

## 16. Exact test counts

| Suite | Result |
|-------|--------|
| Acceptance-focused Spark subset (earlier) | **43 passed** |
| Spark `tests/unit` + `tests/integration` (deselect local `.minisig` presence) | **966 passed**, 2 deselected |
| Spark `tests/architecture` + B2 observability (after fence fix) | **50 passed** |
| Final Spark `tests/unit` + `tests/integration` + `tests/architecture` | **1005 passed**, 2 deselected |
| BE `test:workspace` `SHINRAI_WORKSPACE_RUNTIME=0` | **180 pass / 0 fail** + smokes OK (exit 0) |
| BE `test:workspace` `SHINRAI_WORKSPACE_RUNTIME=1` | **180 pass / 0 fail** + smokes OK (exit 0) |
| WR ↔ Spark import fence (grep) | No WR→Spark or Spark→WR product imports |

**Bug found & fixed this acceptance run:**  
`spark.observability.status_report` imported `spark.memory.snapshot` → import-linter fail. Fixed by duck-typing snapshot (`Any`) so observability ↛ memory. Architecture **50/50 green** after fix.

---

## 17. Bugs discovered and fixes

1. **Layering:** observability → memory import — **FIXED** in `status_report.py`.  
2. No residency / cancel / recover regressions found in unit suite.  
3. Doc discrepancy: `spark-gpu-runtime-audit.md` still says request-path promote NOT IMPLEMENTED — **stale** vs code/B2 docs (reported, not rewritten beyond this acceptance note).

---

## 18. Remaining limitations

- Live cold promote on a non-PINNED **bound** alias: no safe candidate without inventing bindings  
- Live SSE disconnect cancel: not exercised this run  
- Live engine LOST→recover_residents: **LIVE-BLOCKED**  
- `autoload_aliases` wired but empty in H200 config  
- OCR was briefly DOWN before bring-up; restored under gpurun  
- Continuous batching / paged KV / watermark ladder / NVML: deliberately **not** claimed  

---

## 19. Status taxonomy

| Area | Tag |
|------|-----|
| Bound-alias `ensure_ready` / request-path promote | **IMPLEMENTED** (unit + route wiring; live warm) |
| Warm no-reload | **IMPLEMENTED** (LIVE) |
| Inflight blocks eviction | **IMPLEMENTED** (unit; live N/A for PINNED) |
| HTTP disconnect → `CLIENT_GONE` | **IMPLEMENTED** (unit) |
| Unknown alias 404 | **IMPLEMENTED** (LIVE) |
| `recover_residents` after engine restart | **IMPLEMENTED** (unit); live **LIVE-BLOCKED** |
| Old request resume | **NOT IMPLEMENTED** (by design) |
| Qwen Spark residency | **ABSENT / expected** |
| B1 PINNED trio | **IMPLEMENTED** (LIVE) |
| KV ledger reserve/release | **IMPLEMENTED** |
| Paged KV / continuous batch / watermarks / NVML | **ENGINE-LIMITED** or **FUTURE** |

---

## Final GO checklist

| Criterion | Result |
|-----------|--------|
| Approved bound model can cold-promote (request path) | **PASS** (unit); live cold **NOT-PROVEN** safely |
| READY model does not reload unnecessarily | **PASS** (LIVE) |
| Inflight blocks eviction | **PASS** (unit) |
| Disconnect cancellation works | **PASS** (unit); live **NOT-PROVEN** |
| KV leases release correctly | **PASS** (code + unit paths) |
| Unknown aliases fail closed | **PASS** (LIVE 404) |
| Previously-enabled residents recover after restart | **PASS** (unit); live **LIVE-BLOCKED** |
| Old inference never resumed | **PASS** (by design / unit) |
| Qwen honestly reported | **PASS** (not bound) |
| genius/embed/rerank remain PINNED | **PASS** |
| No fake GPU/KV/batching claims | **PASS** |
| AI processes H200-owned | **PASS** |
| Laptop AI ports tunnels only | **PASS** |
| Product WS unused | **PASS** |
| Spark regression green | **PASS** (966+; architecture fixed) |
| BE WR=0 / WR=1 green | **PASS** |
| Architecture fences green | **PASS** (after status_report fix) |

### Verdict

**GO for acceptance of the current Spark compute-plane residency/hardening design**, with explicit **LIVE-BLOCKED** / **NOT-PROVEN** markings where live crash or live cold non-PINNED paths were not safely exercised.

---

## STOP

Do not begin Plugin Runtime, Marketplace, Enterprise Extensions, Execution Graph, Planner, or another product intelligence programme from this milestone.
