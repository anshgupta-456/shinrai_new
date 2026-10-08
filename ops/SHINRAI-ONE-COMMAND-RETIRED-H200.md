# RETIRED — the H200 three-step doctrine

> Moved out of [`SHINRAI-ONE-COMMAND.md`](SHINRAI-ONE-COMMAND.md) on 2026-10-03 to keep that page
> to the current 2-file story. This is history, not instructions — the H200 (`192.168.2.69`)
> account expired 2026-09 and was re-confirmed still unreachable (`Permission denied`) on
> 2026-10-03. Re-verify everything below before trusting it, if the account is ever restored.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Do **not** start laptop product services on the H200. Do **not** start Spark on the laptop. **One GPU**
on H200 — Spark + Unlimited-OCR share a single `gpurun`; Qwen `:8009` and Gemma12B `:8005` stay off.

## STEP 1 — H200 (one GPU)

SSH to the H200, then:

```bash
cd ~/ansh/shinrai/shinrai_new
bash ops/shinrai-h200-up.sh
bash ops/shinrai-h200-up.sh --status
```

Home copies are wrappers (`bash ~/shinrai-h200-up.sh`). Install with `ops/h200-install-home-wrappers.sh`.

| Port | Service | Need |
|---|---|---|
| 8900 | Spark (genius + embed + rerank) | REQUIRED |
| 8910 | Genius OpenAI proxy | REQUIRED |
| 8080/8081/8082 | Spark engines | REQUIRED |
| 9010 | Unlimited-OCR (same GPU as Spark) | REQUIRED |
| 8829 | PaddleOCR | REQUIRED |
| 8209 | Ingest | WARM |
| 8211 | ASR | WARM |
| 8210 | GBrain | REQUIRED |
| 8899 | Hermes SKU warm (demand-start) | REQUIRED |
| 8801 / 8802 / 8805 | Hermes corporate / education / factory | **one HOT, other two COLD** |
| 8009 / 8005 | Qwen / Gemma12B | **MUST STAY DOWN** |

`--with-qwen` / `--with-12b` start a **second GPU** and are refused unless you also pass `--allow-extra-gpu`.

Spark keeps genius+embed+rerank **resident** (`max_llm_residents=1`). Hermes is a **SKU mutex**: using Corporate stops Education+Factory gateways (separate homes, never a shared runtime). Core warms the SKU you switch into via `:8899`.

## STEP 2 — Tunnel (laptop)

VPN up, then:

```powershell
cd "D:\Ansh Gupta\downloads\SHINRAI"
powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-tunnel-up.ps1 -Watch   # reconnects if VPN drops
```

Forwards H200 loopback to laptop `127.0.0.1` and reverse-forwards Core `:3001` so H200 Hermes can call the laptop. Stops **local** Hermes/GBrain so they cannot steal those ports.

## STEP 3 — Laptop product plane

```powershell
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1
powershell -ExecutionPolicy Bypass -File ops\shinrai-laptop-up.ps1 -Status
```

Starts Core `:3001`, FE `:3137` (Corporate / Education / Factory picker — no SKU lock), Factory CAD. Does **not** start Hermes, GBrain, or a Qwen warm agent. If the tunnel is down, this step starts it.

Factory VLM = Pipeline A + genius `:8910` on the one GPU.
