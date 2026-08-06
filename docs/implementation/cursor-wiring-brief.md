---
title: SHINRAI — architecture + wiring brief
description: Binding port map, server/local split, invariants, traps, and gates for wiring work.
date: 2026-08-04
---

# SHINRAI — architecture + wiring brief

You are working in the SHINRAI monorepo. Wire the planes together exactly as the architecture
docs specify, not as the current code happens to behave. Where code and doc disagree, the doc
wins unless the doc is stale — and if it is stale, say so explicitly rather than silently
following code.

## 0. Read these first, in this order (authority order — lower never overrides higher)

1. `docs/architecture/spark-stateless-compute.md` — the local-first law. §1 executive answer, §2 target topology, §3 the six blockers.
2. `docs/architecture/desktop-runtime.md` — ownership tables; §29 build sequence.
3. `docs/implementation/spark-phase4-inference-orchestration-design.md` — SIL design of record.
4. `docs/implementation/spark-phase5-design.md` — desktop-owns-state; §4 authority order, §6 ownership matrix, §7 strangler fence.
5. `docs/architecture/sil-phase5-exit-arb-2026-08-02.md` and `docs/architecture/sil-phase6-exit-arb-2026-08-03.md` — signed decisions + binding conditions.
6. `projects/spark/config/inference-topology.json` — the current server/local topology contract.
7. `docs/implementation/spark-future-roadmap-2026-08-02.md` — what is deferred and why.

Also read, for state: `STATUS.md`, `AGENTS.md` §0, and `docs/architecture/spark-foundation-status-checklist-2026-08-02.md`.

## 1. H200 compute plane — ONE command

```bash
# On H200, from the shinrai_new checkout:
bash ops/h200-server-bringup.sh
```

Brings up (skip-if-healthy): Spark B1 `:8900` · **genius OpenAI proxy `:8910`** ·
Unlimited-OCR `:9010` · Paddle `:8829` · ingest `:8209` · ASR `:8211` (warm, fail-soft).
Ends with `ops/h200-server-port-audit.sh`.
Does **not** start Core/FE/GBrain/Hermes (laptop product plane).

Ownership matrix (Product WS GPU retired):
[`product-ws-to-spark-local-matrix.md`](product-ws-to-spark-local-matrix.md).
Combined done-state:
[`era-b-cutover-status-2026-08-05.md`](era-b-cutover-status-2026-08-05.md).

Free GPU when live proves are done:

```bash
bash ops/h200-server-teardown.sh          # stop Spark + Unlimited-OCR (GPU)
bash ops/h200-server-teardown.sh --all    # also stop CPU sidecars
```

### Laptop cutover — ONE command

```bash
# On laptop (Git Bash / WSL), from this repo:
bash ops/h200-laptop-cutover-up.sh          # tunnel 8900/8910/9010/8211/8209 + env
bash ops/h200-laptop-cutover-up.sh --prove  # after Core :3001 + GBrain :8210 are up
npx tsx ops/h200-live-ingest-e2e-prove.ts   # full Core→sidecar→GBrain→Spark ingest
npx tsx ops/h200-fe-cutover-smoke.ts        # FE-facing Core API smoke (no Next required)
# Hermes: SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1 ; unset SHINRAI_FASTLANE_URL
#   bash ops/ws-runtime-resync.sh
```

Docker product plane cutover (genius + embed/rerank + Factory → H200/Spark):

```bash
bash ops/ws-product-spark-cutover.sh            # validate + print recipe
bash ops/ws-product-spark-cutover.sh --up       # gbrain + core-be + factory
bash ops/ws-product-spark-cutover.sh --down     # rollback to llm-stack defaults
```

Windows PowerShell tunnel (if no bash):

```powershell
ssh -N -L 8900:127.0.0.1:8900 -L 8910:127.0.0.1:8910 -L 9010:127.0.0.1:9010 `
  -L 8211:127.0.0.1:8211 -L 8209:127.0.0.1:8209 anshgupta456ansh@192.168.2.69
```

## 2. Complete port map
### Product plane — `deploy/product/docker-compose.yml` (published to `127.0.0.1`)

| Port | Container | Service |
|---|---|---|
| 3001 | shinrai-core-be | Core backend API |
| 3137 | shinrai-core-fe | Next.js frontend |
| 8210 | shinrai-gbrain | GBrain (corporate + education) |
| 8212 → 8210 | shinrai-gbrain-factory | GBrain, Factory plane |
| 8420 | shinrai-factory | Factory CAD sidecar |
| 8421 | shinrai-factory-render | Factory render worker |
| 8422 | shinrai-factory-compile | Factory compile worker |
| 9011 → 9010 | shinrai-unlimited-ocr | Product OCR (`POST /v1/parse`, multipart `file`) |

Internal-only (service name on `shinrai-net`): `ingest:8209` (`SHINRAI_INGEST_URL`, `FACTORY_INGEST_URL`).

### Legacy GPU/model plane — `deploy/llm-stack/` (Product WS only — retiring)

| Port | Container | Model | Cutover target |
|---|---|---|---|
| 8003 → 8080 | llm-genius | Gemma 4 26B-A4B QAT + mmproj | H200 genius OpenAI proxy `:8910` |
| 8220 → 8080 | llm-embed | bge-m3 (1024-d) | Spark `:8900` alias `embed` |
| 8221 → 8080 | llm-rerank | bge-reranker-v2-m3 | Spark `:8900` alias `rerank` |
| asr:8211 | internal | `SHINRAI_ASR_URL` | H200 ASR sibling |

### Ops-launched (not compose)

| Port | What | Cutover |
|---|---|---|
| 8004 | Qwopus 4B fast lane | **Collapsed → genius** (B1) |
| 8005 | Retired manual 12B | Do not wire |
| 8007 / 8008 | ERNIE / Genie VL (opt-in Factory ABC only) | Eval only |
| 8009 | Qwen3.5-9B vision | Optional H200 sidecar |
| 8910 | Genius OpenAI proxy (H200) | Hermes/BE/Factory brain |
| 8700 | SIL sidecar (`SIL_BIND_PORT`, loopback) | Laptop/appliance |
| 8829 | PaddleOCR-jpn (not 8229) | H200 |

### Hermes runtimes

| Port | Runtime |
|---|---|
| 8801–8805 | corporate / education / fast / factory |

Must bind `0.0.0.0` (`SHINRAI_RUNTIME_BIND_HOST`) so Docker core-be reaches them via `host.docker.internal`.

### Spark inference server — `projects/spark/`

| Port | Purpose |
|---|---|
| 8900 | gateway `/v1/generate|embed|rerank|ocr`, `/health*` |
| 8901 | admin (loopback) |
| 8902 | metrics |
| 8903 | auditor |
| 8080+ | child engines (loopback) |

### Other

| Port | What |
|---|---|
| 8230 → 8080 | SearXNG |
| 7457 | Factory Open Design proxy (published) |
| 7456 / 7460 / 7461 | Open Design / mail intake / auth gateway (internal) |
| 3000 (3010 fallback) | Forgejo |

**Legacy `:8090` AI gateway** — hangs on OpenAI `tool_calls`. Do not wire product traffic through it; use `:8910` (cutover) or legacy `:8003`.

## 3. Server / local split

See `spark-stateless-compute.md` §1–3. Server = stateless compute. Local = Core persistence, auth, moat, vaults, FE, Context Builder, Citation Generator, Markdown Renderer. Six blockers B1–B6 remain open on Core.

## 4. Hard invariants

HMAC byte-parity · frozen 10-member `ApprovalActionKind` · Edu⟂Corp · on-prem only · fail-closed · product OCR ≠ Spark OCR (P5-C4) · no free-form LLM DAGs (P5-C5) · Spark freeze · `max_llm_residents == 1` · mint-only.

## 5. Known traps

- **`:9010` is not ours on the WS host.** SHINRAI publishes **`:9011`→`:9010`**. Sibling Hamro Sarkaar owns WS `:9010`. Container DNS `shinrai-unlimited-ocr:9010` is correct. Bare H200 process bind may use host `:9010` — document the exception; do not copy onto WS.
- **`projects/spark/config/inference-topology.json` host `default_url` is `:9011`** (container_url `:9010`). Do not copy H200 bare `:9010` onto a WS laptop.
- **8829, not 8229** (Paddle vs embed).
- Spark has **no reload-on-miss** — keep models `tier: pinned`, `idle_timeout_s: 0`.
- H200 Spark under token identity requires `Authorization: Bearer` even on `/health/*` (see `ops/h200-spark-b1-bringup.sh`).
- Next.js rewrites baked at build (`CORE_API_PROXY_TARGET=http://core-be:3001`).
- Long uploads bypass FE proxy via `NEXT_PUBLIC_SHINRAI_API_BASE` / `agentApiBase()`.
- Stale socat on `172.17.0.1:8801–8805` → clear with `ops/ws-runtime-kill-socat.sh`.
- Desktop Stage 5: dangling `stage0/.venv` — prefer `SHINRAI_SUDACHI_PYTHON` to a fresh venv.
- Reuse desktop Stage 1/4/5 storage — do not reimplement inside Core BE.

## 6. Gates

```bash
# SIL
cd projects/shinrai/intelligence
python -m pytest -q && python -m ruff check . && python -m mypy && lint-imports
python scripts/ci_phase4_exit_gate.py
python scripts/ci_phase5_exit_gate.py

# Spark
cd projects/spark
python -m pytest tests/unit tests/architecture tests/contract tests/integration -q
lint-imports

# Core BE
cd projects/shinrai/BE
npm run typecheck && npm run test:unit

# Moat
cd projects/shinrai/moat/hmac
node byte_parity_test.mjs
node save_generator_byte_parity_test.mjs

# Desktop
cd projects/shinrai/desktop/stage<N> && node scripts/run_stage<N>_gate.mjs
```

Phase-4 gate checks Spark tree unmodified. If `spark_tree_clean=False`, report dirty files and stop — do not weaken the check.

## 7. Rules of engagement

No git operations from agents on this mission (founder commits). Never weaken a gate. Do not modify `projects/spark/` unless the task is explicitly Spark work. Do not touch frozen moat oracle source. Claim only what you ran. Surface doc conflicts rather than guessing.
