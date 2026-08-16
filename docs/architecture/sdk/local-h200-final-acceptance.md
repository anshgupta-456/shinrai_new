---
title: Local + H200 Final Acceptance
description: >-
  Final integration acceptance for laptop Core/FE + H200 AI via SSH tunnels,
  including Factory sidecar → Spark factory-vlm in-pipeline wiring.
date: 2026-08-08
status: GO
authority: >-
  Founder final local+H200 integration directive ·
  end-to-end-system-validation.md · factory-vlm-h200-acceptance.md
---

# Local + H200 Final Acceptance

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Forbidden:** Plugin Runtime · Marketplace · Planner · Execution Graph · WR/SIL redesign · Product WS  
> **STOP** after this report.

## FINAL STATUS

```
END-TO-END SHINRAI LOCAL + H200 = GO
```

---

## 1. Exact topology

```
LAPTOP                                          H200 GPU 1
  Core  :3001                                   Spark :8900
  FE    :3137                                   genius :8082
  Factory CAD :8420 (docker)                    Factory VLM+mmproj :8083
  ssh LocalForward ↓                            embed :8080 · rerank :8081
    8900,8910,8082,8083,8700,8801,              SIL/Hermes/OCR/GBrain/ASR/ingest
    9010,8210,8211,8209,8829
```

Product WS: **unused**. PatentLMM: **not disturbed**.

---

## 2. Factory VLM configuration change (this milestone)

### Audit (discovered, not guessed)

| Item | Value |
|------|-------|
| Config key | `FACTORY_QWEN9B_VL_URL` |
| Model key | `FACTORY_QWEN9B_VL_MODEL` (default `qwen35-9b-vision`) |
| Client | `projects/shinrai/factory/vision/extract_sketch_qwen9b.py` → OpenAI `/v1/chat/completions` |
| Prior drift | container had `http://host.docker.internal:8009/v1` (legacy) |
| Spark text ABI | `/v1/generate` is **text-only** — multimodal remains on Spark-managed OpenAI engine port |

### Canonical path (implemented)

```
Factory Intelligence
  → Factory Runtime (:8420)
  → extract_sketch_qwen9b
  → factory_vlm_spark.ensure_factory_vlm_ready()
       → Spark :8900  (Bearer SHINRAI_SPARK_TOKEN)
       → alias factory-vlm  (ensure_alias_ready / status)
  → OpenAI multimodal FACTORY_QWEN9B_VL_URL
       → host.docker.internal:8083/v1  (SSH tunnel → H200 loopback)
       → model qwen35-9b-vision + mmproj (same llama-server PID)
  → SketchIR → Runtime → hydrate → QA → report
```

**Honesty:** vision bytes do **not** travel inside Spark `/v1/generate` (no multimodal body). Spark owns **residency/identity** of alias `factory-vlm`; the OpenAI surface is the Spark-managed resident on `:8083` (loopback only, not public).

### Files changed

| File | Change |
|------|--------|
| `factory/vision/factory_vlm_spark.py` | **new** — Spark ensure + auth headers + model identity gates |
| `factory/vision/extract_sketch_qwen9b.py` | Spark ensure before chat; Bearer; refuse Genius models |
| `factory/vision/factory_pipeline.py` | no Genius/Gemma fallback when `FACTORY_VLM_NO_GENIUS_FALLBACK=1` |
| `factory/vision/qwen_auto_warm.py` | skip :8009 warm agent for Spark-managed `:8083` |
| `factory/api/main.py` | `/health` exposes `qwen9b_vl_url`, `spark_url`, … |
| `deploy/product/docker-compose.factory-cad.yml` | default VL URL `:8083`, Spark URL/token, auto_warm=0 |
| `deploy/product/docker-compose.spark-cutover.yml` | same Factory VLM defaults |
| `ops/laptop-factory-cutover-up.sh` | default Spark factory-vlm bring-up (legacy :8009 opt-in) |
| `factory/tests/test_factory_vlm_spark.py` | unit identity / fallback gates |

### Live Factory `/health` (after recreate)

```
qwen9b_vl_url=http://host.docker.internal:8083/v1
qwen9b_vl_model=qwen35-9b-vision
vision_backend=qwen9b
spark_url=http://host.docker.internal:8900
```

Secrets: `SHINRAI_SPARK_TOKEN` / `OPENAI_API_KEY` injected server-side only (not FE).

---

## 3. Live Factory → Spark factory-vlm evidence

| Case | Result | Tag |
|------|--------|-----|
| A Simple `simple_rect_2d.png` | ensure `factory_vlm_ready`; extract ok; entities≥1 | **LIVE-PROVEN** |
| B Engineering `ja_plate_t10.png` | extract ok | **LIVE-PROVEN** |
| C Malformed bytes | HTTP 400 `Failed to load image`; no crash | **LIVE-PROVEN** |
| D Warm #2 | ok; alias stayed READY; no reload required | **LIVE-PROVEN** |
| E Spark URL `127.0.0.1:1` | `factory_vlm_spark_unavailable` — **no Genius fallback** | **LIVE-PROVEN** |
| Before | factory-vlm was `absent` | **LIVE-PROVEN** |
| After ensure | factory-vlm `ready`, inflight=0 | **LIVE-PROVEN** |
| Model id | `qwen35-9b-vision` (approved); Genius ids refused in unit+policy | **LIVE-PROVEN** / **UNIT-PROVEN** |
| FI hydrate → QA → report | sample job QA findings≥1; report kind=qa | **LIVE-PROVEN** |

### Resource accounting

| Metric | Evidence | Tag |
|--------|----------|-----|
| residency | factory-vlm ABSENT → READY via Spark ensure | **LIVE-PROVEN** |
| inflight | 0 before/after suite | **LIVE-PROVEN** |
| kv_*/weights_* control-plane | SNAPSHOT IPC → SPARK-LEDGER (unit); live = deploy gate | **UNIT-PROVEN** |

---

## 4. Other LIVE-PROVEN workflows (retained)

Authenticated FE→Core chat · Hermes→Genius · Spark genius/embed/rerank · OCR · GBrain + isolation · Meeting timeline/actions · safe SSE cancel · C1 `resources{}` · H200 topology.

---

## 5. Explicit non-blockers

| Item | Tag |
|------|-----|
| Calendar OAuth | **CREDENTIAL-BLOCKED** (do not weaken) |
| Control-plane SPARK-LEDGER kv/weights | **UNIT-PROVEN** (live deploy gate) |
| Destructive engine-kill | **NOT-PROVEN** (policy) |

---

## 6. Regression counts

| Suite | Result |
|-------|--------|
| Spark unit+integration+architecture | **1023 passed**, 1 deselected |
| Factory `test_factory_vlm_spark` | **4 passed** |
| BE `test:workspace` RUNTIME=0 | **exit 0** |
| BE `test:workspace` RUNTIME=1 | **exit 0** (see companion run) |

---

## 7. Acceptance checklist

- [x] Factory sidecar VLM URL configured (`:8083/v1`)
- [x] Factory uses Spark ensure client (`factory_vlm_spark`) + managed OpenAI surface
- [x] Factory → Spark → factory-vlm works
- [x] Qwen model identity verified
- [x] mmproj on Spark-managed `:8083` process (prior + this path)
- [x] QA / report path
- [x] malformed fails safely
- [x] warm second request
- [x] no Genius fallback
- [x] no public `:8083`
- [x] H200 topology preserved
- [x] Spark authentication preserved
- [x] inflight baseline restored
- [x] regressions pass

**STOP.**
