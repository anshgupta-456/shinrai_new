# Design: SHINRAI two-step command center

Date: 2026-08-12  
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
Status: Step 1 implemented + live-verified on H200

## Decision

Two explicit commands (Approach 1 — polish existing entrypoints):

1. **STEP 1 — H200 / Spark:** `bash ops/shinrai-h200-up.sh`
2. **STEP 2 — Laptop:** `ops/shinrai-laptop-up.ps1` (tunnels + local services)

No Docker GPU wrapper. Cold VLMs (Qwen `:8009`, Gemma12B `:8005`) stay off unless `--with-qwen` / `--with-12b` or laptop auto-warm.

## Step 1 deliverables (this slice)

- Enhanced `ops/shinrai-h200-up.sh` with status matrix + `--with-12b`
- Port audit includes COLD-OK `:8005` / `:8009`
- Docs: `ops/SHINRAI-ONE-COMMAND.md`

## Live proof (2026-08-12)

### Step 1
REQUIRED plane OK after `shinrai-h200-up.sh`: Spark `:8900`, proxy `:8910`, engines `:8080-8082`, OCR `:9010`, Paddle `:8829`, ingest/ASR, SIL/GBrain/Hermes. Gemma12B `:8005` warm; Qwen `:8009` cold (expected).

### Step 2
`shinrai-laptop-up.ps1` exit 0. Matrix: Core/FE/Hermes/GBrain/Factory CAD + all H200 tunnels UP; warm agent has `gemma12b_up`; Spark ready 200; Core spark live; Gemma12B multimodal via tunnel; Qwen cold-ok.
