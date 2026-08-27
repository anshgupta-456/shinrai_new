# SHINRAI command center — two steps

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## Order

1. **STEP 1 — Spark / H200** (this box): turn on the AI plane  
2. **STEP 2 — Laptop**: tunnel every H200 port + start Core / FE / Hermes / Factory  

Do **not** start laptop product services on the H200. Do **not** expect Spark on the laptop GPU.

---

## STEP 1 — H200 / Spark

SSH to the H200, then:

```bash
cd ~/ansh/shinrai/shinrai_new   # or your checkout
bash ops/shinrai-h200-up.sh
bash ops/shinrai-h200-up.sh --status
```

Home copies of these scripts are **wrappers** (`bash ~/shinrai-h200-up.sh` execs the checkout). Do not keep a second implementation in `$HOME` — `ops/h200-install-home-wrappers.sh` is the installer. A stale `$HOME` copy computes `ROOT` as `/home` and does nothing useful.

Optional:

```bash
bash ops/shinrai-h200-up.sh --force          # restart even if healthy
bash ops/shinrai-h200-up.sh --with-qwen      # pre-warm Factory VLM :8009
bash ops/shinrai-h200-up.sh --with-12b       # pre-warm Gemma 12B vision :8005
bash ops/shinrai-h200-up.sh --skip-ocr
```

| Port | Service | Need |
|---|---|---|
| 8900 | Spark B1 (genius + embed + rerank) | REQUIRED |
| 8910 | Genius OpenAI proxy | REQUIRED |
| 8080/8081/8082 | Spark engines | REQUIRED |
| 9010 | Unlimited-OCR | REQUIRED |
| 8829 | PaddleOCR | REQUIRED |
| 8209 | Ingest | WARM |
| 8211 | ASR | WARM |
| 8700 | SIL | REQUIRED |
| 8210 | GBrain | REQUIRED |
| 8801 | Hermes | REQUIRED |
| 8009 | Qwen Factory VLM | **COLD OK** (auto-warm from laptop) |
| 8005 | Gemma 12B QAT vision | **COLD OK** sidecar today (`FACTORY_12B_PLANE=sidecar`) — Spark-staged for later (`factory-vision-12b`) |

Underlying: `ops/h200-server-bringup.sh` + `ops/h200-spark-b1-bringup.sh`.  
Download 12B QAT (once): `bash ops/h200-download-gemma12b-qat-q4.sh`.  
Stage for Spark (no enable): `bash ops/h200-stage-gemma12b-for-spark.sh`.  
Later Spark cutover: `bash ops/h200-spark-enable-factory-vision-12b.sh` then laptop `FACTORY_12B_PLANE=spark`.

---

## STEP 2 — Laptop (after STEP 1 is green)

```powershell
cd "D:\Ansh Gupta\downloads\SHINRAI"
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -Status
```

Starts / verifies:

| Port | Service |
|---|---|
| tunnels | 8900 · 8910 · 8700 · 9010 · 8211 · 8209 · 8829 · **8009** · **8005** |
| 8098 | VLM auto-warm agent (`/warm`, `/warm-12b`) |
| 3001 | Core BE |
| 3137 | Frontend |
| 8801 | Hermes (local) |
| 8210 | GBrain (local) |
| 8420/8421/8422 | Factory CAD |

Underlying: `ops/shinrai-stack-up.ps1`.

---

## VLM auto-warm (cold sidecars)

Qwen / Gemma12B do **not** need to be running at STEP 1.

When Factory needs them:

1. Factory `POST http://host.docker.internal:8098/warm` or `/warm-12b`
2. Laptop agent SSHes to H200 → start script
3. Tunneled `:8009` / `:8005` become healthy

Disable Qwen warm with `FACTORY_QWEN_AUTO_WARM=0`. Disable 12B warm with `FACTORY_12B_AUTO_WARM=0`.
