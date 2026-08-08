# SHINRAI — two one-commands (H200 AI plane + Laptop product plane)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

## 1) H200 (Spark · models · OCR · ASR · ingest)

SSH to the H200, then:

```bash
cd ~/ansh/shinrai/shinrai_new   # or your checkout
bash ops/shinrai-h200-up.sh
bash ops/shinrai-h200-up.sh --status
```

Optional:

```bash
bash ops/shinrai-h200-up.sh --force          # restart even if healthy
bash ops/shinrai-h200-up.sh --with-qwen      # pre-warm Factory VLM :8009 (optional)
bash ops/shinrai-h200-up.sh --skip-ocr
```

Starts / verifies:

| Port | Service |
|---|---|
| 8900 | Spark B1 (genius + embed + rerank) — **scheduler + KV (90GB)** |
| 8910 | Genius OpenAI proxy |
| 9010 | Unlimited-OCR (1 GPU) |
| 8829 | PaddleOCR |
| 8209 | Ingest |
| 8211 | ASR |
| 8009 | Qwen (optional pre-warm; otherwise auto-warmed from laptop) |

Underlying: `ops/h200-server-bringup.sh` + `ops/h200-spark-b1-bringup.sh`.

## 2) Laptop (Core · FE · Hermes · GBrain · Factory)

On Windows (this repo):

```powershell
cd "D:\Ansh Gupta\downloads\SHINRAI"
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -Status
```

Starts / verifies:

| Port | Service |
|---|---|
| tunnels | 8900 · 8910 · 8700 · 9010 · 8211 · 8209 · 8829 · **8009** |
| 8098 | Qwen auto-warm agent |
| 3001 | Core BE |
| 3137 | Frontend |
| 8801 | Hermes |
| 8210 | GBrain |
| 8420/8421/8422 | Factory CAD |

Underlying: `ops/shinrai-stack-up.ps1`.

## Qwen auto-warm

Qwen does **not** need to be running at bring-up.

When Factory Pipeline A misses confidence and Feature Recognition needs the VLM:

1. Factory `POST http://host.docker.internal:8098/warm`
2. Laptop agent SSHes to H200 → `bash ops/h200-start-qwen9b-8009.sh`
3. Waits for tunneled `:8009/v1/models`, then extract continues

Disable with `FACTORY_QWEN_AUTO_WARM=0`. Manual one-shot warm:

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-qwen-warm-agent.ps1 -Once
```

## Order

1. **H200 first:** `bash ops/shinrai-h200-up.sh`
2. **Laptop second:** `ops\shinrai-laptop-up.ps1`

Product WS is never used. Plugin Runtime is not started.
