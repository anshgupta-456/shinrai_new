# Product WS → Spark/H200 + laptop-local — ownership matrix
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# date: 2026-08-05
#
# There is no third plane. Everything that lived on Product WS GPU (`deploy/llm-stack`,
# `:8003/:8004/:8009/:8220/:8221`) moves to Spark/H200 compute or laptop-local state.

| Surface (was Product WS) | Target | How |
|---|---|---|
| Genius LLM `:8003` (Hermes, BE utility, Factory QA/designer) | **H200** via authenticated OpenAI proxy `:8910` → Spark loopback genius engine | `ops/h200-genius-openai-proxy.sh` + tunnel; `SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1` |
| Fast-lane Qwopus `:8004` | **Collapsed → genius** (B1 `max_llm_residents=1`) | Unset `SHINRAI_FASTLANE_URL` / `SHINRAI_BE_FASTLANE_URL`; Conductor falls back to genius |
| Embed `:8220` / Rerank `:8221` | **Spark** `:8900` aliases `embed`/`rerank` | `SHINRAI_EMBED_BACKEND=spark` (cutover default) |
| Unlimited-OCR `:9011` | **H200** `:9010` sibling | Tunnel + `SIL_PRODUCT_OCR_URL` |
| ASR `:8211` | **H200** sibling | Tunnel + `SHINRAI_ASR_URL` |
| Ingest `:8209` | **H200** sibling (or laptop when local-first) | Tunnel / local-first wedge |
| Qwen9B `:8009` (Factory VLM / PixelRAG) | **H200 sidecar** when warm (`FACTORY_QWEN9B_*`); else fail-soft Unlimited-OCR / Pipeline A | Not Spark-resident LLM |
| Retired `:8005` 12B | **Gone** | Escape hatch only; do not wire |
| Core / FE / Hermes runtimes / moat / vaults / catalog | **Laptop** (local-first desktop or laptop Core) | `SHINRAI_LOCAL_FIRST` + Stage-7 shell |
| GBrain HTTP (non local-first) | **Laptop** process; retrieval backends → Spark | Cutover env |
| Factory CAD CPU (render/compile) | **Laptop** (or appliance CPU) | Stay product-plane |
| `ws-llm-switch.sh product` | **Historical** for WS GPU box only | Laptop+H200 path does not use it |

## ONE-command paths

```bash
# H200
bash ops/h200-server-bringup.sh
bash ops/h200-genius-openai-proxy.sh --background

# Laptop
bash ops/h200-laptop-cutover-up.sh
# sources env with genius :8910 + spark embed/rerank + OCR/ASR; collapses fast-lane
```

## Invariants held

- Spark Phase 3 ABI untouched (proxy is product-plane sibling).
- Product OCR ≠ Spark `/v1/ocr` (P5-C4).
- `max_llm_residents=1` — no co-resident 4B/12B on Spark.
- On-prem only; Bearer identity on genius proxy matches Spark token.
<<<<<<< HEAD

**Combined done-state (2026-08-05):** [era-b-cutover-status-2026-08-05.md](era-b-cutover-status-2026-08-05.md) — design law, artifacts, live proves, bugs fixed, remaining work.

**Multi-model topology audit (2026-08-05):** [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) — read-only §§1–12 gap analysis (Conductor, Qwopus, Qwen, mmproj, Factory CAD, roadmap). No redesign.
=======
>>>>>>> origin/server
