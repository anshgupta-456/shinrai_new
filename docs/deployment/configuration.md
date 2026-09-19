---
title: Configuration Reference
tags:
  - deployment
  - configuration
  - env
---

# Configuration Reference

The consolidated environment-variable matrix, grouped by service. **Bold** = required /
fail-closed when missing. Defaults are shown where the code defines one. Service pages
carry the narrower per-service tables; this page is the cross-cutting index.

## Ports (canonical)

| Port | Service | | Port | Service |
|---|---|---|---|---|
| 3137 | core-fe | | 8420 | factory API |
| 3001 | core-be | | 8421 | factory-render (OpenSCAD) |
| 8210 | gbrain | | 8422 | factory-compile (CadQuery) |
| 8212 | gbrain-factory | | 8801–8805 | hermes runtimes (default 8642) |
| 8209 | ingest | | 8003 / 8004 / 8005 | genius / fast / factory-vision |
| 8829 | ocr-server (PaddleOCR) | | 8220 / 8221 | llm-embed / llm-rerank |
| 9010 / host 9011 | unlimited-ocr | | 8090 | AI gateway (**legacy — do not wire**; use `:8003`) |
| 8211 | asr | | 8230 | searxng |

## Core BE

| Var | Default | Purpose |
|---|---|---|
| `PORT` | 3001 | listen port |
| **`SUPABASE_JWT_SECRET`** | — | HS256 JWT secret (≥32 chars); unset → all authed routes 401 |
| **`SHINRAI_MOAT_SECRET`** | — | HMAC moat secret (≥32); also derives AES-256-GCM key for OAuth/IMAP vaults; unset → approve 403 |
| **`SHINRAI_RUNTIME_SERVICE_KEY`** | — | `/internal/read` gate (≥32); unset → 503 |
| `CORS_ORIGIN` | `http://localhost:3137` | the ONE allowed FE origin |
| `SHINRAI_DB_PATH` / `SHINRAI_FACTORY_DB_PATH` | `./.dev-data/shinrai.db` / `<dir>/factory/shinrai.db` | the two SQLite planes |
| `SHINRAI_BRAIN_URL` / `SHINRAI_FACTORY_BRAIN_URL` | — | GBrain per plane; unset → grounding OFF |
| `SHINRAI_AGENT_RUNTIME_URL_<PRODUCT>` / `…_KEY_<PRODUCT>` | — | per-product hermes seam; unset → 503 (never a shared default) |
| `SHINRAI_GENIUS_URL` / `SHINRAI_GENIUS_MODEL` | `http://127.0.0.1:8003/v1` / `shinrai-genius` | genius lane |
| `SHINRAI_FASTLANE_URL` / `SHINRAI_FASTLANE_MODEL` | falls back to genius | fast lane |
| `SHINRAI_INGEST_URL` / `SHINRAI_ASR_URL` / `SHINRAI_FACTORY_URL` | host `127.0.0.1:8209` / `:8211` / `:8420` (compose: service DNS) | sidecars |
| `SHINRAI_UNLIMITED_OCR_URL` | unset (fail-soft) | VLM doc lane — WS host `:9011`, container `:9010` |
| `SHINRAI_DOC_LANE` | `pixelrag` | `pixelrag` \| `qwen9b` \| `unlimited-ocr` \| `hybrid` |
| `SHINRAI_SYNC_ENABLED` / `SHINRAI_SYNC_INTERVAL_S` | `1` / `180` | Gmail/Calendar/IMAP poller |
| `GOOGLE_OAUTH_CLIENT_ID/_SECRET/_REDIRECT_URI` | unset | Corporate-only Google integration |
| `SHINRAI_ALLOW_DEV_LOGIN` / `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_DEMO_ONLY_AUTH` | `0` | auth posture flags |
| `SHINRAI_ALLOWED_PRODUCTS` | — | licensed SKUs; others → 403 |
| `SHINRAI_PRODUCTS` | corporate education | hermes homes deploy/resync/bind-all mint; unset follows `SHINRAI_ALLOWED_PRODUCTS` |
| `SHINRAI_PUBLIC_HOST` / `SHINRAI_API_PUBLIC_HOST` | shinrai.shristyverse.com / shinrai-api.shristyverse.com | cloudflared FE/API hostnames |
| `CLOUDFLARED_TUNNEL_ID` | workstation tunnel UUID | locally-managed tunnel id |
| `CLOUDFLARED_CONFIG_FILE` | `~/.shinrai/cloudflared-config.yml` after deploy | compose mount; unset → repo `cloudflared-config.yml` |

## Frontend

| Var | Purpose |
|---|---|
| `NEXT_PUBLIC_SHINRAI_API_BASE` | API origin override |
| `CORE_API_PROXY_TARGET` (default `http://127.0.0.1:3001`) | `/agent/*` rewrite target |
| `NEXT_PUBLIC_SHINRAI_PRODUCT` | single-SKU pin (hides switcher). Baked at `core-fe` image build; unset/empty = workstation |
| `NEXT_PUBLIC_SHINRAI_DEV_LOGIN` / `SHINRAI_ALLOW_DEV_LOGIN` | dev-login panel / route |
| `NEXT_PUBLIC_SHINRAI_DISABLE_SIGNUP` / `NEXT_PUBLIC_SHINRAI_FACTORY_EVAL_PANEL` | UI gates |

## GBrain

| Var | Default | Purpose |
|---|---|---|
| **`SHINRAI_EMBED_URL`** / **`SHINRAI_RERANK_URL`** | — | llama.cpp peers (`:8220`/`:8221`) |
| `SHINRAI_EMBED_MODEL` | `BAAI/bge-m3` | registry active model |
| `SHINRAI_GBRAIN_DATA` | `/data/gbrain` (Docker) | ns store dir |
| `SHINRAI_GBRAIN_GRAPH` | unset | `1` creates graph DDL (v1: OFF) |

## Ingest + OCR

| Var | Default | Purpose |
|---|---|---|
| `SHINRAI_OCR_URL` | unset | PaddleOCR seam; unset + scan → 503. **Must include the `/ocr` path** — a bare origin makes LiteParse POST `/` → 404 → misleading `error decoding response body` |
| `SHINRAI_LAYOUT_MODE` | `off` | `odl` enables tables lane |
| `SHINRAI_INGEST_DPI` | 300 | render dpi (JA recall-critical) |
| `SHINRAI_OCR_DET_LIMIT` / `SHINRAI_OCR_LANGS` | 2880 / `japan,en` | Paddle det limit (downscale **cap**) / language allowlist |
| `SHINRAI_OCR_MIN_SIDE` | 0 (off) | optional upscale **floor** (`1440` = the measured knee). Lifts OCR *text* recall 53%→83% but gained the **pipeline nothing** in an A/B (same 26 correct drawings, +47 false dims) and is a no-op on real 300dpi scans — enable only on an end-to-end A/B. See [services/ocr](../services/ocr.md) |
| `UOCR_MODEL_DIR` / `UOCR_PDF_DPI` / `UOCR_MAX_PAGES` | `/models/unlimited-ocr` / 200 / 60 | Unlimited-OCR |
| `SHINRAI_TESSERACT_FALLBACK` | 0 | dev-only OCR fallback |

## ASR

| Var | Default | Purpose |
|---|---|---|
| `SHINRAI_ASR_MODELS` | `/models/asr` | model dir (mounted `:ro`) |
| `SHINRAI_ASR_DEVICE` / `SHINRAI_ASR_COMPUTE` | `cpu` / `int8` | runtime profile |
| `SHINRAI_DIAR_THRESHOLD` / `SHINRAI_DIAR_THREADS` | 0.5 / 2 | diarization |

## Factory

See the full table on [Services → Factory](../services/factory.md). Highlights:
`FACTORY_RENDER_URL` (:8421), `FACTORY_COMPILE_URL` (:8422), `FACTORY_INGEST_URL`
(:8209), `FACTORY_GENIUS_URL`/`FACTORY_VISION_MODEL` (`gemma-4-26b`),
`FACTORY_PIPELINE_MODE` (`pipeline_a`), every drawing reaches Qwen3.5-9B,
`FACTORY_EUD` (0), `FACTORY_DATA_DIR`, `FACTORY_PIPELINE_TIMEOUT` (1800),
`FACTORY_MESH_URL` (opt-in), `FACTORY_DOC_LANE` (`pixelrag`), `FACTORY_PAGE_TRIAGE` (`1` — one Qwen look per
page to classify it; upgrade-only, fail-soft), `FACTORY_DIRECT_OCR_LANGUAGE` (`auto` — two-engine OCR; the
Japanese engine transliterates Latin at high confidence and a drawing is mostly digits), `FACTORY_LOCATE_UNDECLARED`
(`1`), `FACTORY_DOC_LOOP_RETRY_TEMPERATURE` (`0.2`), `FACTORY_FAMILY_FROM_VISION` (**`off`** — a look's shape family is recorded
beside the OCR text's but may not supply or overrule it until measured), `FACTORY_PARTS_DRAWN_VETO` (**`0`** — the model's part count is
recorded beside the ink count but may not withhold a split until a measured run says it should).

The ingest sidecar's own `SHINRAI_OCR_LANGUAGE` is a **deployment** choice — its code default stays `ja` because
Corporate and Education share the sidecar. Every Factory bring-up script exports `auto`
(`h200-ingest-bringup.sh`, `phase0-box/start_ocr_ingest.sh`, `shinrai-box-plane-up.sh`,
`shinrai-laptop-plane-up.sh`).

## Agent runtime (per home `.env`, chmod 600)

| Var | Purpose |
|---|---|
| **`API_SERVER_KEY`** | Bearer gate; server refuses to start without it |
| `API_SERVER_PORT` | 8801–8805 per home (default 8642) |
| **`SHINRAI_PRODUCT`** | binds the home's product |
| **`MOAT_SECRET`** | must equal Core's `SHINRAI_MOAT_SECRET` |
| `SHINRAI_CORE_INTERNAL_URL` | default `http://127.0.0.1:3001/internal/read` |
| `SEARXNG_URL` | on-prem web search |
| `HERMES_MAX_ITERATIONS` | 90 |

## Storage layout (workstation doctrine)

| Drive | Role |
|---|---|
| **D:** (NVMe) | hot: WSL vhdx, docker data, **active serving models**, checkouts, Forgejo |
| **E:** (HDD) | bulk: datasets (`/mnt/e/ai/datasets/...`), model archive, restic repo #1, append-only archive |
| **F:** | restic repo #2 + cache, snapshots, scratch |

## Related

- [Docker](docker.md) · [GPU](gpu.md) · [Production](production.md)
- Per-service tables: [Backend](../services/backend.md) · [GBrain](../services/gbrain.md) · [Ingest](../services/ingest.md) · [Factory](../services/factory.md) · [ASR](../services/asr.md)
