---
title: Laptop + H200 Topology Correction (OCR + Hermes)
description: >-
  Audit and correction proving OCR, Hermes, Spark, SIL, GBrain, Genius run on
  H200; laptop is client/control plane with SSH tunnels only. Product WS unused.
date: 2026-08-08
status: corrected
authority: >-
  Founder compute-plane topology — laptop client/control · H200 AI/compute ·
  Product WS forbidden · WR/SIL/Spark unchanged · Plugin Runtime CLOSED
supersedes: docs/architecture/sdk/laptop-h200-infra-completion.md (Hermes/GBrain laptop-local)
---

# Laptop + H200 Topology Correction — OCR + Hermes

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Rule:** OCR and Hermes MUST run physically on the H200. Laptop `127.0.0.1:<port>` for AI services means **SSH LocalForward**, not a laptop process.

---

## 1. Intended topology

```
LAPTOP (client / control)
  ├── Core :3001
  ├── Frontend :3137
  ├── Desktop / Electron (optional)
  └── SSH tunnels → H200 loopback only

H200 (AI / compute)
  ├── Spark :8900
  ├── Genius proxy :8910 · engine :8082
  ├── SIL :8700
  ├── Hermes :8801
  ├── Unlimited-OCR :9010
  ├── GBrain :8210
  ├── ASR :8211 · ingest :8209 · Paddle :8829
  └── GPU model weights under ~/ansh/models/
```

---

## 2. Actual topology before correction

| Service | Before (physical) | Before (laptop access) | Defect |
|---|---|---|---|
| Spark | H200 | No tunnel (ports down on laptop) | Tunnel missing |
| Genius | H200 | No tunnel | Tunnel missing |
| SIL | H200 | No tunnel | Tunnel missing |
| Hermes | **Laptop** (`hermes_cli` python :8801) | Local process | **WRONG — must be H200** |
| OCR | H200 (down — gpurun preempted) | Expected tunnel, not listening | OCR dead + tunnel missing |
| GBrain | **Laptop Docker** `shinrai-gbrain` :8210 | Local container | **WRONG — must be H200** |
| ASR / ingest | H200 | No tunnel | Tunnel missing |
| Core / FE | Laptop | Local | OK (control plane) |

Prior report `laptop-h200-infra-completion.md` incorrectly treated Hermes/GBrain as laptop services. That is superseded.

---

## 3. Corrections performed

1. **Stopped laptop Hermes** PIDs (python `hermes_cli.main gateway run`) — freed `:8801`.
2. **Stopped laptop GBrain** Docker container `shinrai-gbrain` — freed `:8210`.
3. **Started H200 Hermes** `:8801` (CPU gateway; genius → H200 `:8910`).
4. **Started H200 GBrain** `:8210` (embed/rerank → H200 Spark `:8900`).
5. **Restarted H200 Unlimited-OCR** `:9010` under `gpurun` (`model_loaded=true`, ~7.8 GiB GPU).
6. **Extended** `ops/h200-spark-laptop-tunnel.sh` forwards: `8900,8910,8082,8700,8801,9010,8210,8211,8209,8829`.
7. **Started laptop SSH tunnel** (PID recorded in session) binding those ports to `ssh`.
8. **Synced** Core `SHINRAI_AGENT_RUNTIME_KEY_CORPORATE` to H200-minted Hermes key.
9. **Added** `ops/h200-hermes-gbrain-bringup.sh`; wired into `ops/h200-server-bringup.sh`; updated `ops/h200-server-port-audit.sh` (Hermes/GBrain/SIL = REQUIRED on H200).

No WR / SIL architecture / Spark architecture redesign. No Plugin Runtime. No Marketplace. No Product WS.

---

## 4. H200 service inventory (after)

| Service | PID (approx) | Port | Command / cwd | GPU |
|---|---|---|---|---|
| Spark gateway | 2628423 | 8900 | `python -m spark` · `projects/spark` | via engines |
| Genius engine | 2628764 | 8082 | `llama-server` Gemma 26B Q4 | ~16.7 GiB |
| Embed engine | 2628439 | 8080 | `llama-server` bge-m3 | ~1.2 GiB |
| Rerank engine | 2628605 | 8081 | `llama-server` bge-reranker | ~1.2 GiB |
| Genius OpenAI proxy | 981758 | 8910 | `h200-genius-openai-proxy.py` | CPU shim |
| SIL | 1607259 | 8700 | `python -m sil.main` · intelligence | CPU |
| Hermes | 2671634 | 8801 | `hermes_cli.main gateway run` | **CPU-only by design** |
| Unlimited-OCR | 2672160 | 9010 | `uvicorn server:app` under gpurun | **~7788 MiB** · `model_loaded=true` |
| GBrain | 2671662 | 8210 | `uvicorn shinrai_gbrain.server:app` | CPU (dense via Spark) |
| ASR | 980065 | 8211 | `shinrai_asr.server` | CPU |
| ingest | 980017 | 8209 | `shinrai_ingest.server` | CPU |
| PaddleOCR | 979528 | 8829 | ocr-server uvicorn | CPU |

Unrelated GPU occupant (not Shinrai): `finetuned_inference.py` (PatentLMM) ~100 GiB — **not stopped**.

---

## 5. Laptop tunnel inventory (after)

SSH LocalForward process listens on laptop loopback; **physical process = H200**.

| Laptop port | Listener | Remote | Classification |
|---|---|---|---|
| 8900 | `ssh` | H200:8900 Spark | SSH TUNNEL |
| 8910 | `ssh` | H200:8910 Genius proxy | SSH TUNNEL |
| 8082 | `ssh` | H200:8082 Genius engine | SSH TUNNEL |
| 8700 | `ssh` | H200:8700 SIL | SSH TUNNEL |
| 8801 | `ssh` | H200:8801 Hermes | SSH TUNNEL |
| 9010 | `ssh` | H200:9010 OCR | SSH TUNNEL |
| 8210 | `ssh` | H200:8210 GBrain | SSH TUNNEL |
| 8211 | `ssh` | H200:8211 ASR | SSH TUNNEL |
| 8209 | `ssh` | H200:8209 ingest | SSH TUNNEL |
| 8829 | `ssh` | H200:8829 Paddle | SSH TUNNEL |
| 3001 | `node` Core | — | EXPECTED CLIENT |
| 3137 | `node` FE | — | EXPECTED CLIENT |

Factory CAD Docker `:8420–8422` remains laptop product/CAD plane (not in this AI-plane correction scope).

---

## 6. Process-location evidence

| Service | PROCESS LOCATION | ACCESS LOCATION | Mechanism |
|---|---|---|---|
| Spark | **H200** | Laptop `127.0.0.1:8900` | SSH tunnel |
| Genius | **H200** | Laptop `127.0.0.1:8910` / `:8082` | SSH tunnel |
| SIL | **H200** | Laptop `127.0.0.1:8700` | SSH tunnel |
| Hermes | **H200** | Laptop `127.0.0.1:8801` | SSH tunnel |
| OCR | **H200** | Laptop `127.0.0.1:9010` | SSH tunnel |
| GBrain | **H200** | Laptop `127.0.0.1:8210` | SSH tunnel |
| ASR | **H200** | Laptop `127.0.0.1:8211` | SSH tunnel |
| ingest | **H200** | Laptop `127.0.0.1:8209` | SSH tunnel |
| Core | Laptop | Laptop `:3001` | Local process |
| Frontend | Laptop | Laptop `:3137` | Local process |

Terminology: **"H200-hosted, laptop-accessible through SSH tunnel"** — not "Laptop OCR/Hermes".

---

## 7. GPU evidence

Via `gpurun nvidia-smi` on H200 after correction:

- `llama-server` ×3 (embed/rerank/genius) on GPU0.
- Unlimited-OCR python PID **2672160** · **7788 MiB** · health `model_loaded=true`.
- Hermes: **no GPU process** — CPU gateway; inference via Genius on H200.
- Models remain under `/home/anshgupta456ansh/ansh/models/` (gemma4, bge-*, unlimited-ocr).

---

## 8. Environment variables (laptop Core `BE/.env`)

All AI URLs use laptop localhost **as tunnel endpoints** (not local AI processes):

| Variable | Value | Meaning |
|---|---|---|
| `SHINRAI_SPARK_URL` | `http://127.0.0.1:8900` | H200 THROUGH SSH TUNNEL |
| `SHINRAI_GENIUS_URL` / `SHINRAI_BE_GENIUS_URL` | `http://127.0.0.1:8910/v1` | H200 THROUGH SSH TUNNEL |
| `SIL_BASE_URL` | `http://127.0.0.1:8700` | H200 THROUGH SSH TUNNEL |
| `SHINRAI_UNLIMITED_OCR_URL` / `SIL_PRODUCT_OCR_URL` | `http://127.0.0.1:9010` … | H200 THROUGH SSH TUNNEL |
| `SHINRAI_BRAIN_URL` | `http://127.0.0.1:8210` | H200 THROUGH SSH TUNNEL |
| `SHINRAI_AGENT_RUNTIME_URL_CORPORATE` | `http://127.0.0.1:8801` | H200 THROUGH SSH TUNNEL |
| `SHINRAI_ASR_URL` | `http://127.0.0.1:8211` | H200 THROUGH SSH TUNNEL |
| `SHINRAI_INGEST_URL` | `http://127.0.0.1:8209` | H200 THROUGH SSH TUNNEL |

**Absent from active `.env`:** `shristyverse-win`, `shinrai.shristyverse.com`, Product WS, `:8003`/`:8004`.

Note: source comments in `llm.ts` still mention legacy Product WS default `:8003`; cutover env overrides to `:8910`. Inactive unless env is stripped.

---

## 9. Health verification (through laptop tunnels)

| Probe | Result |
|---|---|
| Core `/health` | 200 · `spark.live=true` · base `http://127.0.0.1:8900` |
| Spark `/health/ready` | 200 |
| Genius `/v1/models` | 200 |
| SIL `/health` | 200 · `spark_configured=true` |
| Hermes `/health` | 200 |
| OCR `/health` | 200 · `model_loaded=true` |
| GBrain `/health` | 200 · embed/rerank configured |
| ASR / ingest | 200 |

---

## 10. Request-path verification

| Path | Result |
|---|---|
| Spark `POST /v1/generate` | 200 (SSE tokens) |
| OCR `POST /v1/parse` (1×1 PNG) | 200 JSON markdown |
| Hermes `GET /v1/models` (Bearer runtime key) | 200 |
| GBrain `POST /search` | 200 · `dense_used=true` (empty corpus abstain OK) |
| SIL `POST /intel/v1/runs` → Spark | 200 · `status=completed` (intent selected `agent.tool_loop_v1`) |

Path shape:

`Laptop Core → localhost tunnel → H200 service → H200 GPU/model where applicable`

---

## 11. Product WS exclusion

| Check | Result |
|---|---|
| `BE/.env` Product WS / public domain / `:8003` | **None** |
| Live Core `spark.base_url` | `http://127.0.0.1:8900` (tunnel) |
| `shristyverse-win` in active runtime | **Unused** |

Inactive code references (not active config): OAuth default host string; `llm.ts` legacy comment default — overridden by env.

---

## 12. WR / SIL / Spark boundary

- WR **not modified**.
- SIL architecture **not modified** (already H200-hosted).
- Spark architecture **not redesigned** (ops bring-up / tunnel / Hermes-GBrain only).
- WR does not load OCR/Hermes models, schedule GPUs, or manage Spark residency.
- Intel path remains Core → (optional WR) → SIL → Spark on H200.

---

## 13. Remaining issues

1. **`ops/shinrai-stack-up.ps1` / `ops/laptop-hermes-cutover-up.sh`** still know how to start **laptop** Hermes/GBrain — do not use them for Era B H200 topology; prefer tunnel + H200 bring-up.
2. Core may need **restart** after Hermes key sync if a long-lived process cached the old key (tsx watch may not reload `.env` automatically).
3. Unrelated PatentLMM job still occupies ~100 GiB on an H200 GPU — out of scope; do not kill.
4. `npm run test:workspace` was attempted; capture incomplete in this session — re-run locally if needed (topology smokes above are the acceptance path).
5. Factory CAD remains on laptop Docker by prior cutover design — not moved.

---

## Acceptance checklist

- [x] OCR process runs on H200
- [x] Hermes process runs on H200
- [x] Spark / SIL / GBrain / Genius on H200
- [x] AI models remain on H200
- [x] Laptop AI ports are SSH tunnels (no duplicate OCR/Hermes)
- [x] Core reaches H200 (`spark.live=true`)
- [x] SIL → Spark works
- [x] OCR / Hermes / GBrain smokes pass
- [x] Product WS unused
- [x] WR unchanged · no Plugin Runtime · no Marketplace

---

## Operator commands (recurring)

**H200:**

```bash
bash ops/h200-server-bringup.sh          # includes OCR + Hermes/GBrain
# or: bash ops/h200-hermes-gbrain-bringup.sh
```

**Laptop:**

```powershell
ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -N `
  -L 8900:127.0.0.1:8900 -L 8910:127.0.0.1:8910 -L 8082:127.0.0.1:8082 `
  -L 8700:127.0.0.1:8700 -L 8801:127.0.0.1:8801 -L 9010:127.0.0.1:9010 `
  -L 8210:127.0.0.1:8210 -L 8211:127.0.0.1:8211 -L 8209:127.0.0.1:8209 `
  -L 8829:127.0.0.1:8829 `
  anshgupta456ansh@192.168.2.69
```

Or: `bash ops/h200-spark-laptop-tunnel.sh --background` (Git Bash/WSL).
