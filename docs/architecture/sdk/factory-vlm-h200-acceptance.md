---
title: Factory VLM H200 Acceptance
description: >-
  Live + unit evidence that Factory Qwen3.5-9B VLM is a first-class Spark-managed
  resident co-resident with B1 genius/embed/rerank on H200 GPU 1.
date: 2026-08-08
status: ACCEPTED FOR LOCAL + H200 DEVELOPMENT (with called-out PARTIAL / LIVE-BLOCKED items)
authority: >-
  spark-compute-plane-acceptance.md · inference-topology.json ·
  projects/spark/models/qwen35-9b-vision/model.yaml · live H200 2026-08-08
---

# Factory VLM + Spark Compute Plane — H200 Acceptance

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Milestone:** Factory VLM validation only — **STOP** after this report  
> **Forbidden next programmes:** Plugin Runtime · Marketplace · WR redesign · SIL redesign · Product WS · Spark GPU-OS redesign

**Verdict:**

```
FACTORY VLM + SPARK COMPUTE PLANE = ACCEPTED FOR LOCAL + H200 DEVELOPMENT
```

---

## 1. Exact topology (LIVE 2026-08-08)

```
LAPTOP (client/control)                         H200 GPU 1 (gpurun -g 1)
  Core :3001  (node)                              Spark gateway     :8900  pid 2885848
  FE   :3137  (node)                              spark_engine UDS  /tmp/spark-engine-b1.sock
  SSH LocalForward → H200 loopback                embed llama       :8080  pid 2885858
    (incl. optional :8083 Factory VLM)            rerank llama      :8081  pid 2886025
                                                  genius llama      :8082  pid 2886178
                                                  Factory VLM+mmproj:8083  pid 2886425  ← THIS REPORT
                                                  SIL :8700 · Hermes :8801 · OCR :9010
                                                  GBrain :8210 · ASR :8211 · ingest :8209
```

Product WS: **unused**. PatentLMM / other campus jobs: **not killed**.

---

## 2. Factory VLM alias

| Field | Value | Status |
|-------|-------|--------|
| Spark alias | `factory-vlm` | **PASS** (bound) |
| Engine served name / OpenAI model id | `qwen35-9b-vision` | **PASS** |
| Residency tier | `warm` (manifest `policy.tier`) | **PASS** (CONFIGURED) |
| Residency class | `auxiliary` (does **not** consume `max_llm_residents`) | **PASS** |
| Idle timeout | `600s` | **PASS** (CONFIGURED) |

---

## 3. Model / digest

| Artifact | Digest / id | Status |
|----------|-------------|--------|
| Manifest `model.yaml` | `sha256:9f4a5a32daf1f3d17f162e24c95018dd17d8c859616cf685e23dfab373c89210` | **PASS** (MEASURED) |
| Live Spark alias digest | same as above | **PASS** (LIVE `/v1/status`) |
| Plugin name | `qwen35-9b-vision` | **PASS** |

---

## 4–5. GGUF path + mmproj path

| File | Path | sha256 | size | Status |
|------|------|--------|------|--------|
| Weights | `/home/anshgupta456ansh/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf` | `03b74727…52b7e8` | 5680522464 | **PASS** MEASURED |
| mmproj | `/home/anshgupta456ansh/models/qwen35-9b/mmproj-F16.gguf` | `f70dc350…ae029f` | 918166080 | **PASS** MEASURED |
| Plugin links | `…/models/qwen35-9b-vision/weights.gguf` → GGUF; `mmproj.gguf` → mmproj | — | — | **PASS** |

Matches manifest provenance comments and `resources.weight_bytes = 6598688544` (GGUF+mmproj).

---

## 6–7. Engine PID + port (DO NOT GUESS)

| Field | Value | Status |
|-------|-------|--------|
| PID | **2886425** (live after clean B1+VLM bring-up) | **PASS** MEASURED |
| Port | **8083** (`127.0.0.1` only) | **PASS** MEASURED (`ss` + cmdline `--port 8083`) |
| Parent | `spark_engine` pid 2885849 | **PASS** |
| mmproj loading | **Same process** (`--mmproj …/mmproj-F16.gguf`) — not a second process | **PASS** |
| Context / parallel | `-c 32768` `-np 1` | **PASS** MEASURED |
| GPU assignment | `gpurun -g 1` (Spark plane) | **PASS** CONFIGURED |
| Engine OpenAI capabilities | `["completion","multimodal"]` via `GET :8083/v1/models` | **PASS** |

Full argv (MEASURED):

```
llama-server -m …/Qwen3.5-9B-Q4_K_M.gguf --host 127.0.0.1 --port 8083
  -ngl 999 -c 32768 -np 1 -fa on -ctk q8_0 -ctv q4_0 --jinja
  --reasoning-format deepseek --mmproj …/mmproj-F16.gguf
  --alias qwen35-9b-vision --reasoning-budget 0
  --chat-template-kwargs {"enable_thinking":false}
```

---

## 8. GPU memory

| Figure | Value | Class | Status |
|--------|-------|-------|--------|
| Device total (Spark bring-up) | 144 000 000 000 B (~144 GiB usable budget) | **CONFIGURED** `SPARK_MEMORY__TOTAL_DEVICE_BYTES` | recorded |
| Reserve | 6 GiB | **CONFIGURED** | recorded |
| Weights pool | 29.5 GiB | **CONFIGURED** | recorded |
| Activation pool | 12 GiB | **CONFIGURED** | recorded |
| KV pool | 90 GiB | **CONFIGURED** | recorded |
| Genius weights (engine measure) | 14 618 145 824 B | **ENGINE-OWNED** MEASURED at `engine_started` | recorded |
| Embed weights | 1 157 671 200 B | **ENGINE-OWNED** | recorded |
| Rerank weights | 1 159 776 896 B | **ENGINE-OWNED** | recorded |
| Factory VLM weights (engine measure) | 5 680 522 464 B (GGUF only; mmproj mapped by same process) | **ENGINE-OWNED** | recorded |
| Factory VLM admission weight | 6 598 688 544 B (GGUF+mmproj) | **CONFIGURED** manifest | recorded |
| NVML HBM used/free | unavailable for this SSH user (`NVML Insufficient Permissions`; `gpurun nvidia-smi` queued behind GPU broker) | — | **LIVE-BLOCKED** (not fabricated) |
| `/v1/status` budget block | `capability=unavailable` (memory snapshot null on this control-plane path) | **SPARK-LEDGER** | **PARTIAL** |
| Co-residency headroom (weights) | genius+embed+rerank+VLM ≈ 23.6 GiB inside 29.5 GiB weights pool | **ESTIMATED** from engine measures + manifest | **PASS** (fits; no budget change) |

**Do not silently raise pools.** Current CONFIGURED weights pool is sufficient for B1 + Factory VLM.

---

## 9. Spark residency state (LIVE)

After clean bring-up + enable/flip:

| Alias | Digest prefix | state | ready | holds_memory |
|-------|---------------|-------|-------|--------------|
| `factory-vlm` | `9f4a5a32…` | `ready` | true | true |
| `genius` | `a63a89c3…` | `ready` | true | true |
| `embed` | `b6a972d4…` | `ready` | true | true |
| `rerank` | `e9f4c377…` | `ready` | true | true |

Unknown alias `definitely-not-factory-vlm` → HTTP **404** (`unknown_alias` metric +1). **PASS** fail-closed.

---

## 10. Residency tier

- Manifest: `tier: warm`, `idle_timeout_s: 600`, `residency_class: auxiliary`.
- Eviction enabled in deployment settings; WARM idle eviction observed earlier in session (`operator_drain` → `disabled` → `model_evicted`) **without** killing the remote llama-server (known Phase-1 disable limitation).
- Live cold eviction of Factory VLM **not re-run** after acceptance bring-up (would disrupt the validated co-resident set).

| Claim | Status |
|-------|--------|
| Tier = WARM auxiliary | **PASS** CONFIGURED |
| PINNED B1 never evicted for this test | **PASS** LIVE |
| Live idle→evict of Factory VLM | **NOT-PROVEN** this run (deliberately skipped) |
| Inflight blocks eviction | **PASS** UNIT (`test_warm_cold_eviction_refuses_while_inflight`) |

---

## 11. KV accounting

Spark owns **admission/accounting only**, not llama-server page tables.

| Step | Evidence | Status |
|------|----------|--------|
| Admission reserves KV | LIVE log `reservation_granted pool=kv reserved≈67120128` for `factory-vlm` | **PASS** LIVE |
| Lease release after complete | subsequent requests admit; `pending_completions=0` after complete | **PASS** LIVE |
| Status ledger pools | `budget.capability=unavailable` | **PARTIAL** (env CONFIGURED known; snapshot null) |
| Engine-owned KV pages | not claimed | honest |

---

## 12. Inflight accounting

| Path | Status |
|------|--------|
| Unit enter/leave | **PASS** (`test_inflight_enter_leave_updates_count`) |
| LIVE gauge sampled mid-request | **PARTIAL** (cancel/complete left `pending_completions=0`; gauge scrape did not always show labeled series at rest) |
| After normal generate | residents stay READY; no leaked pending | **PASS** LIVE |

---

## 13. Warm-path evidence (LIVE)

| Call | Path | Latency | Outcome |
|------|------|---------|---------|
| generate #1 | Spark `POST /v1/generate` model=`factory-vlm` | **0.064 s** | SSE includes `OK` |
| generate #2 | same | **0.053 s** | success; new `request_id` |
| Metrics | `already_ready` 4→7; **no** cold promote / second load | — | **PASS** |

---

## 14. Cold-path evidence

| Path | Status |
|------|--------|
| Unit `ensure_ready` cold promote | **PASS** (existing B2/B3 suite) |
| Live cold promote of Factory VLM | **NOT-PROVEN** (already READY; did not disable PINNED/B1 or force ABSENT for a live drill) |

---

## 15. Cancellation evidence

| Path | Status |
|------|--------|
| Unit `watch_disconnect` → `CLIENT_GONE` | **PASS** |
| LIVE early socket close on Factory VLM SSE | **PARTIAL** — HTTP 200, first tokens received, connection closed; `pending_completions=0` after; full lease/inflight gauge mid-flight not captured |

---

## 16. Recovery evidence

| Path | Status |
|------|--------|
| Unit `note_engine_lost` / recover residents | **PASS** (`test_b3_b7_hardening`) |
| LIVE kill shared engine | **NOT-PROVEN** (forbidden — would take B1 down) |
| LIVE clean B1+VLM restart via bring-up scripts | **PASS** (recovery of previously enabled VLM after Spark restart) |

---

## 17. Real vision inference evidence (LIVE)

Path proven:

```
image PNG
  → OpenAI multimodal chat on Spark-managed :8083
  → llama-server + mmproj (same PID)
  → vision tokens
  → structured text
```

| Case | Fixture | Latency | Result | Status |
|------|---------|---------|--------|--------|
| Simple sketch | `simple_rect_2d.png` | **0.400 s** | “rectangle … 50 mm … 30 mm” | **PASS** |
| Engineering drawing | `ja_plate_t10.png` | **0.606 s** | “t = 10 mm … Rectangle (80×50)” | **PASS** |
| Malformed image | invalid base64 data-URL | **0.009 s** | HTTP **400** | **PASS** |
| Text-only accepted as vision | — | — | rejected as proof | N/A |
| Genius used by mistake | model id `qwen35-9b-vision` on :8083 | — | engine alias + multimodal caps | **PASS** |

Spark `/v1/generate` is text-execute only; Factory vision uses the managed OpenAI chat surface on the resident port (see §18).

---

## 18. Factory integration evidence

Architecture (unchanged; no WR Qwen logic; no second scheduler/manager):

```
Factory Intelligence (extract_sketch_qwen9b / factory_conductor)
  → FACTORY_QWEN9B_VL_URL  (OpenAI-compatible /v1)
  → Spark-managed llama-server :8083 + mmproj
  → model id qwen35-9b-vision
  → H200
```

| Check | Status |
|-------|--------|
| Client selects alias/model id, not filesystem paths | **PASS** |
| Spark admin enable/flip binds `factory-vlm` → manifest digest | **PASS** |
| `ops/h200-spark-laptop-tunnel.sh` forwards `:8083` for laptop Factory URL | **PASS** (ops) |
| Env example | `FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8083/v1` `FACTORY_QWEN9B_VL_MODEL=qwen35-9b-vision` | documented |
| Optional auto-warm agent (`:8009` legacy) | **FUTURE**/legacy — Spark-managed :8083 is the accepted path |

---

## 19. Exact test counts

| Suite | Count | Status |
|-------|-------|--------|
| Spark unit (`tests/unit`) | **935 passed** | **PASS** |
| Spark integration (`tests/integration`) | **40 passed**, 1 deselected | **PASS** |
| Focused VLM/mmproj/scheduler/B3–B7 | included above; dispatch slot regression covered | **PASS** |
| BE `tsc --noEmit` / `test:workspace` | not run on this laptop (no BE `node_modules` / out of H200 scope) | **NOT-PROVEN** here |
| Live H200 matrix (health, status, READY, vision×3, warm×2, unknown alias, genius healthy, cancel probe) | executed | **PASS** / **PARTIAL** as labeled |

### Bug fixed during acceptance (required for `/v1/generate` on `np=1` models)

`CompletionRegistry.register()` previously incremented the alias concurrency count **before** dispatch. Combined with `active >= max_concurrent_sequences`, any model with `max_concurrent_sequences=1` (Factory VLM) was **permanently deferred** → HTTP hang / KV lease expiry.

**Fix:** sequence slots acquired at dispatch (`begin_sequence`) and released when the stream ends (`end_sequence`). Files: `scheduler/dispatch.py`, `scheduler/loop.py`. Also: admin `disable` now drains before ABSENT (`gateway/routes/admin.py`).

---

## 20. Remaining limitations

| Item | Label |
|------|-------|
| NVML HBM bytes for SSH user | **LIVE-BLOCKED** |
| `/v1/status` budget snapshot null | **PARTIAL** |
| Live WARM idle eviction drill after acceptance bring-up | **NOT-PROVEN** |
| Live engine-kill recovery | **NOT-PROVEN** (unit only; intentional) |
| Disable still does not always terminate remote llama (Phase-1 caveat); bring-up `fuser` cleans ports | **ENGINE-LIMITED** / ops |
| Engine `measured_bytes` at load excludes mmproj file bytes (still loaded in-process) | **PARTIAL** accounting honesty |
| BE workspace gates on this laptop | **NOT-PROVEN** |
| Multimodal chat not exposed as Spark `/v1/generate` body | **FUTURE** (Factory uses managed OpenAI port by design today) |

---

## STOP

No Plugin Runtime, Marketplace, WR/SIL redesign, Product WS, or Spark GPU-OS redesign started.

**FACTORY VLM + SPARK COMPUTE PLANE = ACCEPTED FOR LOCAL + H200 DEVELOPMENT**
