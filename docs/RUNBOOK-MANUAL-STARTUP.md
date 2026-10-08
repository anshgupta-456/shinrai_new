# RUNBOOK — Manual startup: every port, every service, boot order

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Personal operator notes: what each port is, how to start each piece by hand,
> and the order the whole app comes up in. The one-command path is
> `bash ops/ws-product-deploy.sh` (on the WS as user `dev`) — this doc is what
> that script does, unrolled, so you can start/debug any piece alone.
>
> **SSH + copy-paste bring-up** (Windows, workstation, generic Linux, tunnels):
> [`RUNBOOK-STARTUP.md`](RUNBOOK-STARTUP.md).

> 🔴 **2026-10-03:** `ops/ws-product-deploy.sh` and the WS (`shristyverse-win`) described below are
> not the current dev path — see [`RUNBOOK-STARTUP.md`](RUNBOOK-STARTUP.md)'s 2026-10-03 banner and
> `ops/SHINRAI-ONE-COMMAND.md`. The model plane now runs on
> `saveenas@192.168.30.206`, brought up with `ops/shinrai-laptop-plane-up.sh`; the port map and plane
> order below are still a correct mental model, but the 26B-A4B genius at `:8003` is currently
> standing in for Qwen3.5-9B-vision tunnelled to `:8910` instead, and `https://shinrai.shristyverse.com`
> is not the current verification target (use `http://127.0.0.1:3137/login`).

---

## 1. The big picture — 4 planes

SHINRAI is not one process. It is **four planes** that boot in order:

```mermaid
flowchart TB
    subgraph P1["1 · MODEL PLANE (GPU, llm-stack-net)"]
        genius["llm-genius :8003<br/>Gemma 4 26B-A4B + mmproj"]
        qwopus["llm-qwopus :8004<br/>Qwen 4B fast-lane"]
        qwen9b["llm-qwen9b :8009<br/>Qwen3.5-9B vision"]
        embed["llm-embed :8220<br/>bge-m3"]
        rerank["llm-rerank :8221<br/>bge-reranker-v2-m3"]
    end
    subgraph P2["2 · AGENT RUNTIMES (host processes, loopback)"]
        r1["corporate :8801"]
        r2["education :8802"]
        r3["corporate-fast :8803"]
        r4["education-fast :8804"]
        r5["factory :8805"]
    end
    subgraph P3["3 · PRODUCT PLANE (docker, shinrai-net)"]
        fe["core-fe :3137"]
        be["core-be :3001"]
        gb["gbrain :8210"]
        gbf["gbrain-factory :8212"]
        fac["factory :8420 (+render :8421, compile :8422)"]
        uocr["unlimited-ocr :9011"]
        ing["ingest :8209 (+ocr :8829)"]
        asr["asr :8211"]
    end
    subgraph P4["4 · EDGE"]
        cf["cloudflared tunnel<br/>shinrai.shristyverse.com"]
    end
    P1 --> P2 --> P3 --> P4
    be --> r1 & r2 & r5
    r1 --> genius
    be --> gb & gbf & ing & asr & fac
    fac --> qwen9b & genius & uocr
    gb --> embed & rerank
```

- **Model plane** — llama-server containers serving the LLMs. Everything above depends on these.
- **Agent runtimes** — 5 hermes `api_server` processes (NOT docker), one per product/lane. They hold the moat tools and talk to the genius.
- **Product plane** — the app itself: FE, BE, brains, factory CAD, ingest, ASR.
- **Edge** — cloudflared publishes FE+BE to the public domains. Everything else binds `127.0.0.1` only.

---

## 2. The port map — what each port has

### Model plane (GPU · `deploy/llm-stack/` · network `llm-stack-net`)

| Port | Container | Model | Role |
|------|-----------|-------|------|
| **8003** | `llm-genius` | Gemma 4 26B-A4B QAT + mmproj | THE brain — chat, tools, vision, JA keigo, grading. Container-internal `:8080`. |
| **8004** | `llm-qwopus` | Qwen 4B (Qwopus) | Fast lane — triage, summaries, /suggest, web-research synthesis, Conductor. |
| **8009** | `llm-qwen9b` | Qwen3.5-9B vision | Doc-markdown worker + Factory extract on every drawing (`ops/ws-qwen9b-vision.sh`). |
| **8220** | `llm-embed` | bge-m3 | Embeddings for GBrain (always on). |
| **8221** | `llm-rerank` | bge-reranker-v2-m3 | Reranking, `POST /rerank` (always on). |

Eval-only, mutually exclusive with the product (GPU is full — never leave these up):
`:8005` (12B factory-vision escape hatch) · `:8007` (ERNIE-VL) · `:8008` (Genie/InternVL) · north/coder via `ops/ws-llm-switch.sh`.

### Agent runtimes (hermes `api_server` — host processes, not docker)

| Port | Runtime | Serves |
|------|---------|--------|
| **8801** | corporate | Corporate assistant turns (genius model) |
| **8802** | education | Education assistant turns (genius model) |
| **8803** | corporate-fast | Corporate web-research turns (fast-lane model) |
| **8804** | education-fast | Education web-research turns (fast-lane model) |
| **8805** | factory | Factory assistant turns |

They bind loopback; containers reach them through `host.docker.internal` /
`172.17.0.1` (socat bridges or `SHINRAI_RUNTIME_BIND_HOST=0.0.0.0`). Each has an
API key in `~/.shinrai/product.env` (`RUNTIME_KEY_*`) that must match what
`core-be` was started with — desync → 401/`fetch failed` on every agent turn.

### Product plane (`deploy/product/docker-compose.yml` · network `shinrai-net`)

| Port | Container | Role |
|------|-----------|------|
| **3137** | `shinrai-core-fe` | Next.js frontend (what cloudflared publishes as `shinrai.shristyverse.com`) |
| **3001** | `shinrai-core-be` | Node backend — auth, moat approvals, chats, ingest routing, everything (`shinrai-api.shristyverse.com`) |
| **8210** | `shinrai-gbrain` | GBrain RAG for Corporate + Education (per-tenant SQLite, FTS5 + dense + rerank) |
| **8212** | `shinrai-gbrain-factory` | Separate GBrain for FACTORY (own volume; container-internal `:8210`) |
| **8420** | `shinrai-factory` | Factory CAD API — drawing parse → SketchIR → verify → emit (Pipeline A) |
| **8421** | `shinrai-factory-render` | OpenSCAD render sidecar (STL/preview) |
| **8422** | `shinrai-factory-compile` | CadQuery/STEP compile sidecar |
| **9011** | `shinrai-unlimited-ocr` | Unlimited-OCR doc→Markdown MCP, GPU (container-internal `:9010`) |
| — | `shinrai-cloudflared` | Tunnel to the public domains (no listening port; egress only) |

### Sidecars (separate compose files)

| Port | Container | Compose file | Role |
|------|-----------|--------------|------|
| **8209** | `ingest` | `projects/shinrai/ingest/docker-compose.yml` | Deterministic doc parse: LiteParse + ODL tables + chunker → `/ingest` contract |
| **8829** | `ocr-server` | (same file) | PaddleOCR-jpn behind the ingest sidecar |
| **8211** | `shinrai-asr` | `projects/shinrai/asr/docker-compose.yml` | Whisper ASR (kotoba JA + large-v3-turbo), CPU — meeting transcription |
| **8230** | `shinrai-searxng` | `deploy/searxng/docker-compose.yml` | On-prem meta-search for `web_research` |

### Infra / dev

| Port | What | Notes |
|------|------|-------|
| **3000** | Forgejo (WS) | On-prem git remote of record |
| **8000** | `mkdocs serve` | This docs site, local dev only |

---

## 3. Manual startup — the order and the commands

All commands run **on the WS** in WSL as user `dev`, from the canonical checkout
`/home/dev/projects/shinrai-ws`. Secrets live in `~/.shinrai/product.env`
(never in git). Steps are idempotent — re-running a step that's already up is safe.

### Step 0 — prerequisites (once per boot)

```bash
cd /home/dev/projects/shinrai-ws
bash ops/campus-doctor.sh          # docker + GPU + networks + Forgejo + restic all green?
docker network ls | grep -E 'shinrai-net|llm-stack-net'   # both must exist (ws-bootstrap.sh creates them)
```

### Step 1 — model plane (GPU) — everything depends on this

```bash
bash ops/ws-llm-switch.sh product
# = stops any eval model, then starts: genius :8003 + qwopus :8004 + qwen9b :8009
#   (embed :8220 + rerank :8221 are always-on and untouched)
bash ops/ws-llm-switch.sh status   # confirm
```

Or raw compose (embed/rerank/genius only):

```bash
cd deploy/llm-stack && docker compose --env-file .env up -d
```

Wait for health before moving on (the genius takes ~1–3 min to load):

```bash
curl -sf http://127.0.0.1:8003/health && echo genius OK
curl -sf http://127.0.0.1:8004/health && echo qwopus OK
curl -sf http://127.0.0.1:8220/health && echo embed OK
curl -sf http://127.0.0.1:8221/health && echo rerank OK
```

### Step 2 — SearXNG (web-research lane)

```bash
docker compose -f deploy/searxng/docker-compose.yml up -d
curl -sf http://127.0.0.1:8230/ >/dev/null && echo searxng OK
```

### Step 3 — hermes agent runtimes (:8801–8805)

The deploy script does this via its `start_runtime` helper; the standalone way:

```bash
SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws bash ops/ws-runtime-resync.sh
# mints/reuses RUNTIME_KEY_* in ~/.shinrai/product.env, (re)starts all 5 gateways
for p in 8801 8802 8803 8804 8805; do curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"; done
```

If `core-be` later logs `fetch failed` / `401 Invalid API key` on agent turns:
stale socat bridges → `bash ops/ws-runtime-kill-socat.sh` or
`bash ops/ws-runtime-bind-all-fix.sh`, then recreate `core-be` so it picks up
the current `RUNTIME_KEY_*` values.

### Step 4 — product plane (the app)

```bash
set -a; source ~/.shinrai/product.env; set +a
docker compose --env-file ~/.shinrai/product.env -f deploy/product/docker-compose.yml up -d
# brings up: gbrain, gbrain-factory, core-be, core-fe, factory(+render+compile),
#            unlimited-ocr, cloudflared
```

Gotchas baked into the deploy script that apply here too:

- FE source changed? `docker compose ... build --no-cache core-fe` first (Next.js stale-bundle trap).
- Changed anything in `product.env`? `docker compose ... up -d --force-recreate --no-deps core-be` (plain `up -d` keeps the old env).

### Step 5 — ingest + ASR sidecars

```bash
docker compose -f projects/shinrai/ingest/docker-compose.yml up -d --build   # :8209 + :8829
docker compose -f projects/shinrai/asr/docker-compose.yml up -d --build     # :8211
```

### Step 6 — verify the whole stack

```bash
bash ops/ws-product-smoke.sh
```

Manual spot checks:

```bash
curl -sf http://127.0.0.1:3001/health   && echo BE OK
curl -sf http://127.0.0.1:3137/login -o /dev/null && echo FE OK
curl -sf http://127.0.0.1:8210/health   && echo gbrain OK
curl -sf http://127.0.0.1:8212/health   && echo gbrain-factory OK
curl -sf http://127.0.0.1:8420/health   && echo factory OK
curl -sf http://127.0.0.1:8209/health   && echo ingest OK
curl -sf http://127.0.0.1:8211/health   && echo asr OK
```

Then the real proof: open `https://shinrai.shristyverse.com/login` in a browser
(or from the Mac: `ssh -L 3137:127.0.0.1:3137 shristyverse-win` →
`http://127.0.0.1:3137/login`).

---

## 4. The one-command path (what the steps above automate)

```bash
bash /home/dev/projects/shinrai-ws/ops/ws-product-deploy.sh
```

does, in order: campus-doctor gate → `git pull` (skip with
`SHINRAI_SKIP_GIT_PULL=1`) → auto-provision secrets in `~/.shinrai/product.env`
(JWT, moat secret, runtime service key) → hermes venv sync → export
SearXNG/fast-lane env → **restart all hermes gateways** (fresh code+env — a
surviving stale gateway was a real incident) → start runtimes 8801/8802 (+
8803/8804 if the fast lane answers, 8805 factory via resync) → socat bridges →
product compose build+up (FE `--no-cache`, `core-be` force-recreate) → ingest
sidecar → ASR sidecar → `ws-product-smoke.sh`.

---

## 5. Shutdown / restart of a single piece

| What | Command |
|------|---------|
| One product container | `docker compose --env-file ~/.shinrai/product.env -f deploy/product/docker-compose.yml restart core-be` (or `up -d --force-recreate --no-deps core-be` after env changes) |
| All product containers | `docker compose --env-file ~/.shinrai/product.env -f deploy/product/docker-compose.yml down` |
| One hermes runtime | kill the PID in `~/.shinrai/runtime/<label>.pid`, then re-run `ops/ws-runtime-resync.sh` |
| Model plane → eval model | `bash ops/ws-llm-switch.sh coder` (⚠ takes the product DOWN — GPU is full) |
| Restore the product brain | `bash ops/ws-llm-switch.sh product` |

⚠ Never restart `shinrai-factory` mid browser-eval run; never leave an eval
model (`north`/`coder`/ernie/genie) up expecting the product to still work.

---

## 6. This Windows machine (local dev) vs the WS

This checkout (`d:\shinrai`) is a **dev terminal**, not the live product host.
The live product runs on the WS (`shristyverse-win` → WSL Ubuntu-24.04, user
`dev`); UI verification happens on `https://shinrai.shristyverse.com`, not on
localhost.

Local-only things that DO run here:

| Port | What | Start |
|------|------|-------|
| 8000 | mkdocs docs site | `cd d:\shinrai && mkdocs serve` |
| 8003/8220/8221 | **CPU** llm-stack (E4B Q4_K_M, `-ngl 0`, `D:/models`) — the locally modified `deploy/llm-stack/docker-compose.yml` | `cd deploy/llm-stack && docker compose up -d` |

Note: the llm-stack compose in this working tree is currently rewritten for
local CPU serving (`shristyverse-llm-cpu`, Windows `D:/models` mount, 64K ctx,
no reasoning). The WS/original GPU definition is preserved commented-out at the
top of the same file — don't push the local variant over the WS one.

---

## 7. Quick failure → fix table

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| Agent turns 502/`fetch failed` | runtime key desync or stale socat on 172.17.0.1 | `ops/ws-runtime-resync.sh` (as `dev`), or `ops/ws-runtime-kill-socat.sh` + recreate core-be |
| `/agent/*` 401 in browser | expired JWT in localStorage | FE clears it; hard-reload → login again |
| Web research says `searxng_unconfigured` | gateway started without env | restart gateways (deploy script always does) |
| Factory "Failed to fetch" / endless extracting | GPU contention: overlapping factory jobs or hung Unlimited-OCR | clear jobs / restart `shinrai-unlimited-ocr`; don't stack eval runs |
| FE shows old UI after deploy | Next build cache | rebuild `core-fe` with `--no-cache` |
| Ingest of big PDFs → opaque 500 | going through the FE proxy | FE must call `NEXT_PUBLIC_SHINRAI_API_BASE` directly (`agentApiBase()`) |
| Everything model-ish dead | eval model left running | `ops/ws-llm-switch.sh product` |
