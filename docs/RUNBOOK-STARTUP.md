---
title: Start SHINRAI (manual + SSH)
tags:
  - getting-started
  - operations
  - ssh
  - runbook
date: 2026-08-19
last_updated: 2026-08-19
---

# Start SHINRAI — manual, and over SSH

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
>
> **This is the operator bring-up page.** Copy a block, run it in order, then
> [verify](#7-verify-is-it-actually-up). Port-by-port detail lives in
> [`RUNBOOK-MANUAL-STARTUP.md`](RUNBOOK-MANUAL-STARTUP.md). Production day-2
> ops live in [`deployment/production.md`](deployment/production.md).

> 🔴 **2026-10-03 — this page describes a retired topology; read before following §1/§3 literally.**
> Everything below assumes the repo lives at `D:\shinrai` and the GPU host is the workstation
> `shristyverse-win` (RTX 6000 Ada 48 GB), reached via `ssh shristyverse-win` → `wsl.exe -d Ubuntu-24.04`.
> Neither is current:
>
> - **Repo path is now `D:\Ansh Gupta\downloads\SHINRAI`.**
> - **The GPU host is now `saveenas@192.168.30.206`** (plain Linux, no WSL hop, reachable directly by
>   SSH — 20 cores / 188 GB RAM / RTX 2060 SUPER 8 GB + RTX 3060 12 GB). The WS/H200 path is unused;
>   the H200 account (`192.168.2.69`) is still expired as of today.
> - **The one-command bring-up is `ops/SHINRAI-ONE-COMMAND.md`**:
>   `SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-laptop-plane-up.sh` — it folds the
>   model plane, the tunnel, and the product plane into one idempotent script, so most of §1 and all
>   of §3 below are unnecessary now.
> - The "genius" role currently resolves to **Qwen3.5-9B-vision** (the saveenas box's two GPUs can't
>   hold the 26B-A4B QAT genius §0's table below assumes), tunnelled to local `:8910`.
>
> §2 (one service at a time), §4 (generic Linux box from zero — the secrets/`mk-home` mechanics are
> still accurate), §6 (keep-alive), and §9 (failure→fix) are still broadly useful as reference even
> though they predate the saveenas pivot. Treat any `shristyverse-win` / `D:\shinrai` / `:8003` genius
> reference below as historical unless you've re-verified it against the current box.

| You are… | Jump to |
|---|---|
| On **this Windows box**, want the whole app | [1. Local Windows](#1-local-windows--manual-full-stack) |
| Iterating on **one service** (BE / FE / Factory / GBrain) | [2. One service at a time](#2-one-service-at-a-time) |
| On a **laptop, starting the live stack over SSH** | [3. SSH — workstation](#3-ssh--start-the-live-stack-on-the-workstation) |
| Bringing up a **fresh Linux GPU server** by hand | [4. SSH — generic Linux server](#4-ssh--generic-linux-server-manual-from-zero) |
| Already running remotely, need the **UI on your laptop** | [5. SSH tunnels](#5-see-the-ui-from-your-laptop-ssh-tunnels) |
| Afraid the session will die | [6. Stay up after logout](#6-keep-it-alive-after-you-log-out) |

---

## 0. What “starting SHINRAI” means

SHINRAI is **four planes**. Start them **in this order**. Never start plane N
before plane N−1 answers `/health`.

```
1. MODEL PLANE     llama.cpp / Ollama
                   genius :8003   fast-lane :8004   vision :8009
                   embed  :8220   rerank    :8221
        ↓
2. AGENT RUNTIMES  hermes host processes (NOT docker — they do not self-restart)
                   corporate :8801   education :8802   factory :8805
                   (optional fast: :8803 / :8804)
        ↓
3. PRODUCT PLANE   docker (or host Node/Python in local-dev)
                   core-fe :3137   core-be :3001
                   gbrain :8210    gbrain-factory :8212
                   factory :8420   ingest :8209   asr :8211
        ↓
4. EDGE            cloudflared → https://shinrai.shristyverse.com   (WS only)
```

A backend that boots without the genius still serves login, mail, files, and
Factory CAD. **Assistant chat** needs plane 2. **Brain search** needs GBrain
plus embed/rerank.

| Thing | Survives reboot / SSH logout? |
|---|---|
| Docker services (`restart: unless-stopped`) | Yes |
| Hermes gateways (`:8801`–`:8805`) | **Only if started with `setsid nohup` or systemd** |
| `next dev` / `tsx` / `uvicorn` in a shell | No — they die with the session |
| SSH `-L` tunnels | No — re-open them from your laptop |

Login is the **operator bootstrap** principal (email in `product.env` /
`BE/.env`, password in a `0600` file). There is no public signup. The retired
demo identity `user@shinrai.shristyverse.com` is disabled. See
[`AUTH-BOOTSTRAP.md`](AUTH-BOOTSTRAP.md).

---

## 1. Local Windows — manual full stack {#1-local-windows--manual-full-stack}

Repo: `D:\shinrai`. Each long-running service should get **its own PowerShell
window** so logs stay visible and Ctrl-C only kills that piece.

### 1.1 One-command (llama.cpp CPU stack)

Use this when GGUF files exist under `D:\models` (see table below).

```powershell
cd D:\shinrai
powershell -ExecutionPolicy Bypass -File .\start-shinrai.ps1
```

Then open <http://127.0.0.1:3137/login>.

Stop host services (models stay up):

```powershell
.\start-shinrai.ps1 -Stop
docker compose -f deploy\llm-stack\docker-compose.yml down   # optional: stop models too
```

`start-shinrai.ps1` order: models (`:8003`/`:8220`/`:8221`) → GBrain `:8210` →
ingest `:8209` → hermes corporate `:8801` → core-be `:3001` → core-fe `:3137`.

**If `D:\models` is missing**, do **not** run step 1 of that script — the
llama.cpp containers will restart-loop. Use [§1.2](#12-cold-start-by-hand-ollama-on-this-box)
(Ollama) or skip the model compose and point at a remote genius
(`.\start-shinrai.ps1 -GeniusUrl http://127.0.0.1:8910/v1` with a tunnel up).

Expected GGUFs for the local CPU compose (`deploy/llm-stack/docker-compose.yml`):

```
D:\models\gemma4-e4b\gemma-4-E4B-it-Q4_K_M.gguf
D:\models\gemma4-e4b\mmproj-gemma-4-E4B-it-bf16.gguf
D:\models\retrieval\bge-m3-Q8_0.gguf
D:\models\retrieval\bge-reranker-v2-m3-FP16.gguf
```

On CPU, search is tens of seconds and generation can take minutes. That is
normal. Do not copy those long timeouts onto a GPU host.

### 1.2 Cold start by hand (Ollama on this box)

Use this when Docker Desktop + Ollama are the model plane (no `D:\models`
GGUFs). Full machine-specific notes:
`RUNBOOK-THIS-MACHINE.md`.

```powershell
# 0. Docker Desktop running (wait for the whale). Ollama running:
curl.exe http://127.0.0.1:11434/api/tags

# 1. Sidecars (usually already up after a reboot)
docker start ingest-ingest-1 ingest-ocr-server-1 shinrai-factory-render factory-compile-run

# 2. Factory API — :8420
cd D:\shinrai\projects\shinrai\factory\api
$env:FACTORY_GENIUS_URL  = "http://127.0.0.1:11434/v1"
$env:FACTORY_RENDER_URL  = "http://127.0.0.1:8421"
$env:FACTORY_COMPILE_URL = "http://127.0.0.1:8422"
$env:FACTORY_INGEST_URL  = "http://127.0.0.1:8209"
$env:PYTHONUTF8 = "1"
uv run uvicorn main:app --host 127.0.0.1 --port 8420 --timeout-keep-alive 300

# 3. core-be — :3001  (MUST run from BE\ so it finds BE\.env)
cd D:\shinrai\projects\shinrai\BE
npm start

# 4. core-fe — :3137
cd D:\shinrai\projects\shinrai\frontend
npm run dev
```

**Assistant chat** also needs the hermes gateway on `:8801`. Hermes is a bindable
sidecar plugin (`ops/spark-role-bind.sh bind hermes shinrai-hermes`), same class
as OCR/ASR — Spark does not boot it, and chat is still Core → `:8801` → genius.
Point the runtime home at Ollama, then start it (do **not** delete the existing
home — `mk-home.sh` cannot recreate it on Windows Python):

```powershell
# Edit %USERPROFILE%\.shinrai\runtime\corporate\config.yaml:
#   model.base_url: http://127.0.0.1:11434/v1
#   model.default:  gemma4-26b-q4:latest   (or whatever `ollama list` shows)

cd D:\shinrai\projects\shinrai\agents\hermes
$env:HERMES_HOME = "$env:USERPROFILE\.shinrai\runtime\corporate"
$env:PYTHONPATH  = "D:\shinrai\projects\shinrai\agents"
& .\.venv\Scripts\python.exe -m hermes_cli.main gateway run --replace
# prove:  curl.exe http://127.0.0.1:8801/health
```

Put these two lines in `projects\shinrai\BE\.env` (copy the key from the
runtime home’s `.env` `API_SERVER_KEY=`) so a BE restart still finds the
gateway:

```
SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8801
SHINRAI_AGENT_RUNTIME_KEY_CORPORATE=<API_SERVER_KEY from the runtime .env>
```

`SHINRAI_MOAT_SECRET` in `BE/.env` **must equal** `MOAT_SECRET` in that same
runtime `.env`, or every approval returns 403.

### 1.3 Local login

Open <http://127.0.0.1:3137/login>. Sign in as
`SHINRAI_OPERATOR_BOOTSTRAP_EMAIL` with the password in
`%USERPROFILE%\.shinrai\operator-bootstrap-password`. Pick **Corporate**,
**Education**, or **Factory** on the login pills.

---

## 2. One service at a time

Each surface **fail-softs** if a dependency is down, so you can run a subset.

```powershell
# Backend — :3001
cd D:\shinrai\projects\shinrai\BE
npm install
$env:SHINRAI_DB_PATH = "$env:USERPROFILE\.shinrai\core-be.db"
$env:SUPABASE_JWT_SECRET = "dev-secret-at-least-32-characters-long"
$env:SHINRAI_ALLOW_DEV_LOGIN = "1"
npm run dev

# Frontend — :3137
cd D:\shinrai\projects\shinrai\frontend
npm install
npm run dev          # needs frontend\.env.local → NEXT_PUBLIC_SHINRAI_API_BASE=http://127.0.0.1:3001
```

```powershell
# GBrain — :8210  (FTS-only if embed/rerank are down)
cd D:\shinrai\projects\shinrai\brain
uv sync
$env:SHINRAI_EMBED_URL  = "http://127.0.0.1:8220"
$env:SHINRAI_RERANK_URL = "http://127.0.0.1:8221"
$env:SHINRAI_GBRAIN_DATA = "D:\shinrai\projects\shinrai\brain\.dev-data\gbrain"
uv run uvicorn shinrai_gbrain.server:app --host 0.0.0.0 --port 8210

# Ingest — :8209 (sidecar plugin: ops/spark-role-bind.sh bind ingest shinrai-ingest)
# Spark does not boot it. Core still POSTs SHINRAI_INGEST_URL /ingest.
# Other bindable sidecars (also not Spark-booted): search shinrai-searxng :8230,
# render factory-render :8421, compile factory-compile :8422,
# hermes-education :8802, hermes-factory :8805.
cd D:\shinrai\projects\shinrai\ingest
uv sync
uv run uvicorn shinrai_ingest.server:app --port 8209

# Factory API — :8420
cd D:\shinrai\projects\shinrai\factory\api
uv run uvicorn main:app --host 127.0.0.1 --port 8420 --reload
```

| You skipped | What breaks |
|---|---|
| Model plane (`:8003` / Ollama) | BE boots; Assistant / triage / `/suggest` fail |
| Runtime `:8801` | Assistant `503` / `runtime_unreachable`; everything else fine |
| GBrain `:8210` | Brain search 502; grounding silently off |
| Ingest `:8209` | File upload parse → 503 |
| Embed/rerank `:8220`/`:8221` | GBrain FTS-only (`embed_configured: false`) |

**Frontend trap:** if `NEXT_PUBLIC_SHINRAI_API_BASE` is unset, the FE falls
back to `http://127.0.0.1:3051` while the BE is on **3001**. Proxied `/agent/*`
still works; long ingest/OCR uploads (which bypass the proxy) hit nothing.
Keep `frontend/.env.local` set.

---

## 3. SSH — start the live stack on the workstation {#3-ssh--start-the-live-stack-on-the-workstation}

The live product runs on **`shristyverse-win`** → WSL2 **Ubuntu-24.04**, user
**`dev`**. Canonical checkout: `/home/dev/projects/shinrai-ws`.
Secrets: `/home/dev/.shinrai/product.env` (mode `0600`, never in git).

### 3.1 Connect

```bash
ssh shristyverse-win                 # Windows host
wsl.exe -d Ubuntu-24.04              # Linux side, user dev
cd /home/dev/projects/shinrai-ws
```

Non-interactive (what scripts use):

```bash
ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc 'cd /home/dev/projects/shinrai-ws && bash ops/campus-doctor.sh'"
```

**Always set these** after `ssh → wsl.exe`. `HOME` often arrives as a Windows
path, which sends secrets lookups to the wrong place:

```bash
export SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws
export SHINRAI_PRODUCT_ENV=/home/dev/.shinrai/product.env
```

Run ops scripts as **`dev`, never as root**. A root-owned hermes gateway
competing with a `dev`-owned one is the classic `401 Invalid API key` on every
agent turn.

Variables do not survive `ssh` + `wsl.exe` quoting. For anything non-trivial,
push a script as base64 and decode on the far side — do not embed `$VARS` in
the SSH command string.

### 3.2 One command (preferred)

```bash
cd /home/dev/projects/shinrai-ws
bash ops/ws-product-deploy.sh
```

That script, in order:

1. `ops/campus-doctor.sh` (docker + GPU + networks + Forgejo + restic)
2. `git pull --ff-only origin main` — skip with `SHINRAI_SKIP_GIT_PULL=1`
3. Auto-provision missing secrets in `~/.shinrai/product.env`
4. Sync hermes onto native ext4 + `uv sync` (`/mnt/d` is drvfs — venv builds fail there)
5. Kill all hermes gateways, start `:8801`/`:8802` (and `:8803`/`:8804` if the fast lane answers, `:8805` factory)
6. `socat` bridges `172.17.0.1:88xx → 127.0.0.1:88xx` so containers can reach the host runtimes
7. Product compose: `build` → `build --no-cache core-fe` → `up -d` → force-recreate `core-be`
8. Ingest sidecar, Factory vision, ASR
9. `ops/ws-product-smoke.sh`

Lighter variants:

```bash
bash ops/ws-llm-switch.sh product     # model plane only: genius+qwopus+qwen9b
bash ops/ws-hot-deploy-be-fe.sh       # rebuild + recreate core-be + core-fe
bash ops/ws-runtime-resync.sh         # re-key + restart gateways, recreate core-be
bash ops/ws-product-smoke.sh          # verify only
```

If step 5 dies with `[mk-home] ERROR: expected 5 nonsecret arguments and secret FDs 3, 4, 5`,
the ops callers still use the old 8-argument form. Provision homes by hand
([§4 step 5](#step-5--hermes-agent-runtimes)) then continue from compose
([§4 step 6](#step-6-product-plane)), or skip `mk-home` entirely when the
homes already exist and start the gateways with `run-api-server.sh`.

### 3.3 Get code onto the server (git pull hangs)

`git pull` on the WS through Forgejo-on-localhost **often hangs**. Pipe a git
bundle **straight into WSL**. `scp` to Windows `/tmp` does **not** reach the
WSL filesystem.

On your laptop:

```bash
git bundle create /tmp/shinrai-deploy.bundle origin/main..HEAD

cat /tmp/shinrai-deploy.bundle | ssh shristyverse-win \
  "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc 'cat > /tmp/shinrai-deploy.bundle'"

ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc '
  cd /home/dev/projects/shinrai-ws &&
  git fetch /tmp/shinrai-deploy.bundle main &&
  git merge --ff-only FETCH_HEAD'"

ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc '
  cd /home/dev/projects/shinrai-ws &&
  export SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws
  export SHINRAI_PRODUCT_ENV=/home/dev/.shinrai/product.env
  SHINRAI_SKIP_GIT_PULL=1 bash ops/ws-product-deploy.sh'"
```

Frontend source changed? It **must** be rebuilt with `--no-cache` or Next
serves a stale bundle. The deploy script already does this; a bare
`docker compose up -d` does not.

### 3.4 Manual start on the WS (when you do not want the full deploy script)

All of this is as user `dev`, from `/home/dev/projects/shinrai-ws`.

```bash
export SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws
export SHINRAI_PRODUCT_ENV=/home/dev/.shinrai/product.env
cd "$SHINRAI_WS_ROOT"

# 0. Infra
bash ops/campus-doctor.sh
docker network ls | grep -E 'shinrai-net|llm-stack-net'

# 1. Models (GPU) — wait until /health answers (26B takes 1–3 min)
bash ops/ws-llm-switch.sh product
bash ops/ws-llm-switch.sh status
for p in 8003 8004 8220 8221; do curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"; done

# 2. Web search (optional — without it, web_research says searxng_unconfigured)
docker compose -f deploy/searxng/docker-compose.yml up -d

# 3. Hermes gateways  (homes already exist on the WS)
bash ops/ws-runtime-resync.sh
for p in 8801 8802 8805; do curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"; done

# 4. Product plane
set -a; source "$SHINRAI_PRODUCT_ENV"; set +a
C="docker compose --env-file $SHINRAI_PRODUCT_ENV -f deploy/product/docker-compose.yml"
$C up -d
# after an env change:  $C up -d --force-recreate --no-deps core-be
# after FE source change: $C build --no-cache core-fe && $C up -d --force-recreate --no-deps core-fe

# 5. Sidecars
docker compose -f projects/shinrai/ingest/docker-compose.yml up -d --build
docker compose -f projects/shinrai/asr/docker-compose.yml    up -d --build

# 6. Smoke
bash ops/ws-product-smoke.sh
```

Live UI after this: <https://shinrai.shristyverse.com/login>
(or tunnel, [§5](#5-see-the-ui-from-your-laptop-ssh-tunnels)).

---

## 4. SSH — generic Linux server, manual from zero {#4-ssh--generic-linux-server-manual-from-zero}

Use this on a box that is **not** the canonical workstation. Ops scripts
default to `/home/dev/projects/shinrai-ws` and `/mnt/d/models`; override paths
or run the steps below yourself.

**Need:** Docker + Compose v2, `python3`, `uv`, `curl`, `openssl`, `rsync`,
`socat`, NVIDIA container toolkit (GPU serving), Git.

### Step 1 — networks

Both compose files join **external** networks that must already exist:

```bash
docker network create shinrai-net    2>/dev/null || true
docker network create llm-stack-net  2>/dev/null || true
```

### Step 2 — model plane

On a GPU Linux box, use the GPU definition of `deploy/llm-stack/docker-compose.yml`
(the Windows-CPU rewrite in a laptop working tree must **not** be what you
deploy here). Pin the image digest in `.env`:

```bash
cp deploy/llm-stack/.env.example deploy/llm-stack/.env
cd deploy/llm-stack && docker compose --env-file .env up -d
```

On the WS the registry does this plus fast-lane + vision, with mutual
exclusion between eval models:

```bash
bash ops/ws-llm-switch.sh product     # genius :8003 + qwopus :8004 + qwen9b :8009
```

Wait for health — the 26B takes 1–3 minutes to load:

```bash
for p in 8003 8004 8220 8221; do
  curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"
done
```

### Step 3 — SearXNG (web-research lane)

```bash
docker compose -f deploy/searxng/docker-compose.yml up -d      # :8230
```

### Step 4 — secrets + operator password

```bash
mkdir -p ~/.shinrai && chmod 700 ~/.shinrai
cp deploy/product/.env.example ~/.shinrai/product.env
chmod 600 ~/.shinrai/product.env

# mint the three required secrets (never commit, never paste into chat)
for v in SUPABASE_JWT_SECRET SHINRAI_MOAT_SECRET SHINRAI_RUNTIME_SERVICE_KEY; do
  sed -i "s|^${v}=.*|${v}=$(openssl rand -hex 32)|" ~/.shinrai/product.env
done

# operator password lives in its OWN 0600 file — never in product.env
umask 077
openssl rand -base64 48 | tr -d '\n' > ~/.shinrai/operator-bootstrap-password
chmod 600 ~/.shinrai/operator-bootstrap-password
```

Set in `product.env` (email is yours; path only — not the password bytes):

```dotenv
SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@example.com
SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=/home/dev/.shinrai/operator-bootstrap-password
```

Compose **fails to parse for every service** if any of these are unset:
`SUPABASE_JWT_SECRET`, `SHINRAI_MOAT_SECRET`, `RUNTIME_KEY_CORPORATE`,
`RUNTIME_KEY_EDUCATION`, `CLOUDFLARED_CREDENTIALS_FILE`,
`SHINRAI_OPERATOR_BOOTSTRAP_EMAIL`,
`SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE`.

If you are **not** fronting the site with Cloudflare, point
`CLOUDFLARED_CREDENTIALS_FILE` at any existing readable file and simply never
start the `cloudflared` service.

### Step 5 — hermes agent runtimes {#step-5--hermes-agent-runtimes}

Build the venv **on native ext4**, not a `/mnt/d` drvfs mount:

```bash
export SHINRAI_HERMES_VENV=$HOME/.shinrai/hermes-venv
cd projects/shinrai/agents/hermes
UV_PROJECT_ENVIRONMENT="$SHINRAI_HERMES_VENV" uv venv
UV_PROJECT_ENVIRONMENT="$SHINRAI_HERMES_VENV" uv sync --extra messaging --no-editable
```

`mk-home.sh` takes **exactly 5 positional arguments**. Secrets travel on
**file descriptors 3, 4, 5** — never argv. It prints the runtime API key on
stdout; write that into `product.env` as `RUNTIME_KEY_<LABEL>`:

```bash
set -a; source ~/.shinrai/product.env; set +a
R=$HOME/.shinrai/runtime
mkdir -p "$R"/{corporate,education,factory} "$R/logs"

KEY=$(bash projects/shinrai/agents/runtime/mk-home.sh \
        "$R/corporate" corporate http://127.0.0.1:8003/v1 8801 shinrai-genius \
        3</dev/null 4<<<"$SHINRAI_MOAT_SECRET" 5<<<"$SHINRAI_RUNTIME_SERVICE_KEY")
# if product.env already has RUNTIME_KEY_CORPORATE=, replace; else append
if grep -q '^RUNTIME_KEY_CORPORATE=' ~/.shinrai/product.env; then
  sed -i "s|^RUNTIME_KEY_CORPORATE=.*|RUNTIME_KEY_CORPORATE=${KEY}|" ~/.shinrai/product.env
else
  echo "RUNTIME_KEY_CORPORATE=$KEY" >> ~/.shinrai/product.env
fi
```

Repeat for `education` (port **8802**) and `factory` (port **8805**).
`3` from `/dev/null` means “no key supplied — mint one”. To **keep** an existing
key, pass it on FD 3: `3<<<"$RUNTIME_KEY_CORPORATE"`.

Homes bind `0.0.0.0` by default so containerized `core-be` can reach them via
`host.docker.internal`. For loopback-only, set
`SHINRAI_RUNTIME_BIND_HOST=127.0.0.1` and run the socat bridges.

Start the gateways **detached** so they outlive SSH:

```bash
for label in corporate education factory; do
  setsid nohup env SHINRAI_HERMES_VENV="$SHINRAI_HERMES_VENV" \
    bash projects/shinrai/agents/runtime/run-api-server.sh "$R/$label" \
    >>"$R/logs/$label.log" 2>&1 </dev/null &
done
for p in 8801 8802 8805; do
  curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"
done
```

A plain `&` (without `setsid nohup`) **dies when you disconnect**.

### Step 6 — product plane

```bash
set -a; source ~/.shinrai/product.env; set +a
C="docker compose --env-file $HOME/.shinrai/product.env -f deploy/product/docker-compose.yml"

$C build
$C build --no-cache core-fe
$C up -d
$C up -d --force-recreate --no-deps core-be    # plain `up -d` keeps the OLD env
```

### Step 7 — sidecars

```bash
docker compose -f projects/shinrai/ingest/docker-compose.yml up -d --build   # :8209 + :8829
docker compose -f projects/shinrai/asr/docker-compose.yml    up -d --build   # :8211
```

`asr/docker-compose.yml` hard-mounts `/mnt/d/models/asr:/models/asr:ro` —
edit it or stage models there. `unlimited-ocr` in the product compose reads
`SHINRAI_UOCR_MODEL_DIR` (default `/mnt/d/models/unlimited-ocr`) and requests
`gpus: all`. On a GPU-less box, do not start that service.

### Step 8 — smoke

```bash
bash ops/ws-product-smoke.sh
```

---

## 5. See the UI from your laptop (SSH tunnels)

Every service binds **loopback on the server** — nothing is on the LAN. Forward
ports to your laptop:

```bash
ssh -f -N -o ExitOnForwardFailure=yes \
  -L 3137:127.0.0.1:3137 \
  -L 3051:127.0.0.1:3001 \
  -L 3001:127.0.0.1:3001 \
  -L 8210:127.0.0.1:8210 \
  -L 8420:127.0.0.1:8420 \
  shristyverse-win
```

Then open <http://127.0.0.1:3137/login>.

| Local port | Reaches |
|---|---|
| `3137` | core-fe (the UI) |
| `3051 → 3001` | core-be — **3051 on purpose**: the FE fallback for direct uploads is `:3051` |
| `3001` | core-be as itself (curl / health / API tools) |
| `8210` / `8212` | GBrain / GBrain-factory |
| `8420` | Factory CAD API |
| `8003` | genius — or `bash ops/genius-tunnel.sh` |
| `8009` | vision — `bash ops/vision-tunnel.sh user@host 8009` |
| `13000 → 3010` | Forgejo — `bash ops/forge-tunnel.sh` |

**CORS:** production `core-be` sets `CORS_ORIGIN=https://shinrai.shristyverse.com`.
It is a comma-separated allow-list. To browse through a tunnel, add the tunnel
origin and **recreate** `core-be`:

```bash
# in ~/.shinrai/product.env
CORS_ORIGIN=https://shinrai.shristyverse.com,http://127.0.0.1:3137
```

Then:

```bash
docker compose --env-file ~/.shinrai/product.env \
  -f deploy/product/docker-compose.yml \
  up -d --force-recreate --no-deps core-be
```

`ExitOnForwardFailure=yes` makes a local port collision fail loudly instead of
giving you a tunnel that silently forwards nothing. `-f` backgrounds ssh.

Repo helpers:

```bash
bash ops/genius-tunnel.sh                  # localhost:8003 → WS genius
bash ops/vision-tunnel.sh user@gpu-host    # localhost:8009 → remote VLM
bash ops/forge-tunnel.sh                   # localhost:13000 → Forgejo
```

---

## 6. Keep it alive after you log out

### tmux (interactive work: builds, evals, watching logs)

```bash
ssh shristyverse-win
wsl.exe -d Ubuntu-24.04
tmux new -s shinrai
# … start things …
# detach: Ctrl-b  then  d
# reattach later:
tmux attach -t shinrai
```

A dropped SSH connection does **not** kill processes inside tmux.

### Hermes after logout (required)

```bash
setsid nohup env SHINRAI_HERMES_VENV="$HOME/.shinrai/hermes-venv" \
  bash projects/shinrai/agents/runtime/run-api-server.sh \
  "$HOME/.shinrai/runtime/corporate" \
  >>"$HOME/.shinrai/runtime/logs/corporate.log" 2>&1 </dev/null &
```

### Hermes after reboot (systemd, once, as root)

```bash
cp ops/systemd/shinrai-runtimes.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now shinrai-runtimes.service
```

The unit runs `ops/ws-runtime-resync.sh` as `dev` after `docker.service`, with
a 20 s pre-start sleep.

### Tunnels

Tunnels die with your laptop. Re-run the `ssh -L` command (or the
`ops/*-tunnel.sh` helper). For a standing tunnel, use your SSH config
`LocalForward` plus `ServerAliveInterval 30`.

---

## 7. Verify — is it actually up?

On the **machine that is running the stack** (or through the matching tunnel):

```bash
curl -sf http://127.0.0.1:8003/health  && echo genius OK
curl -sf http://127.0.0.1:8220/health  && echo embed OK
curl -sf http://127.0.0.1:8221/health  && echo rerank OK
curl -sf http://127.0.0.1:8801/health  && echo runtime-corporate OK
curl -sf http://127.0.0.1:8210/health  && echo gbrain OK
curl -sf http://127.0.0.1:8212/health  && echo gbrain-factory OK
curl -sf http://127.0.0.1:3001/health  && echo core-be OK
curl -sf http://127.0.0.1:8420/health  && echo factory OK
curl -sf http://127.0.0.1:8209/health  && echo ingest OK
curl -sf http://127.0.0.1:8211/health  && echo asr OK
curl -sf http://127.0.0.1:3137/login -o /dev/null && echo core-fe OK
```

Scripted (also proves embed/rerank with a real index + search round-trip):

```bash
bash ops/ws-product-smoke.sh       # → "ws-product-smoke: ALL GREEN"
```

Health endpoints prove **processes**, not product behavior. The real gate is a
browser: log in, send one Assistant turn, and confirm an approval draft lands
in the pending queue rather than sending anything.

Login body **must** include a product (`corporate` / `education` / `factory`)
or send `X-Shinrai-Product`. `{email, password}` alone → **400**.

---

## 8. Stop / restart / tear down

| What | Command |
|---|---|
| Local Windows host services | `.\start-shinrai.ps1 -Stop` |
| One product container | `docker compose --env-file ~/.shinrai/product.env -f deploy/product/docker-compose.yml restart core-be` |
| One container **after an env change** | same, but `up -d --force-recreate --no-deps core-be` |
| All product containers | `… -f deploy/product/docker-compose.yml down` |
| Models | `docker compose -f deploy/llm-stack/docker-compose.yml down` |
| One hermes runtime | kill the PID in `~/.shinrai/runtime/<label>.pid`, then re-run `ops/ws-runtime-resync.sh` |
| All hermes runtimes | `pkill -f "hermes_cli.main gateway"` |
| Swap to an eval model | `bash ops/ws-llm-switch.sh coder` — ⚠ takes the product **down** (GPU is full) |
| Restore the product brain | `bash ops/ws-llm-switch.sh product` |

Never restart `shinrai-factory` mid browser-eval. Never leave an eval model
(`north` / `coder` / `ernie` / `genie`) up expecting the product to still work.

---

## 9. Failure → fix

| Symptom | Cause | Fix |
|---|---|---|
| `[mk-home] ERROR: expected 5 nonsecret arguments…` | ops callers still use the old 8-arg form | Provision with the FD form ([§4 step 5](#step-5--hermes-agent-runtimes)); do not delete an existing home |
| llama.cpp containers restart-loop | GGUFs missing under the mounted models dir | Stage the files, or use Ollama / a remote genius instead |
| Compose: `set SUPABASE_JWT_SECRET…` on an unrelated service | Compose interpolates every service at parse time | Fill all `:?`-required vars in `product.env` |
| Script reads/writes the wrong `product.env` | `HOME` mangled by `ssh → wsl.exe` | Export `SHINRAI_WS_ROOT` + `SHINRAI_PRODUCT_ENV` |
| `scp`’d file “isn’t there” | Windows `/tmp` ≠ WSL `/tmp` | Pipe through `ssh … "wsl.exe … 'cat > /path'"` |
| Deploy hangs at `git pull` | Forgejo-over-localhost hang | `SHINRAI_SKIP_GIT_PULL=1` + the bundle route ([§3.3](#33-get-code-onto-the-server-git-pull-hangs)) |
| Assistant: `runtime_unreachable` / `fetch failed` | nothing on `:8801`, or stale socat | Start the gateway; `ops/ws-runtime-kill-socat.sh` or `ops/ws-runtime-bind-all-fix.sh`; recreate `core-be` |
| Assistant: `503 agent_runtime_unavailable` | BE started without runtime URL/key | Put `SHINRAI_AGENT_RUNTIME_URL_*` + `_KEY_*` in the BE env; recreate `core-be` |
| All agent turns `401 Invalid API key` | key desync, or a root-owned gateway | `ops/ws-runtime-resync.sh` as **`dev`** |
| Every approve → 403 | `SHINRAI_MOAT_SECRET` ≠ runtime `MOAT_SECRET` | Copy from the runtime home `.env`; recreate `core-be` |
| All authed routes 401 | JWT secret missing / &lt; 32 chars, or stale `localStorage` | Match FE/BE secret; hard-reload and log in again |
| Login 400 | no `product` in body / header | send `"product":"corporate"` |
| Search returns `[]` / Brain 502 | `SHINRAI_BRAIN_URL` unset or GBrain down | Start GBrain; grounding is silently OFF when unset |
| Web research `searxng_unconfigured` | gateway started without `SEARXNG_URL` | Start SearXNG; restart gateways |
| FE shows the old UI after deploy | Next build cache | `docker compose … build --no-cache core-fe` |
| Big-PDF ingest → opaque 500 | request went through the FE proxy | FE must call `NEXT_PUBLIC_SHINRAI_API_BASE` via `agentApiBase()` |
| Factory “Failed to fetch” / endless extracting | GPU contention, hung Unlimited-OCR | Clear jobs; restart `shinrai-unlimited-ocr`; don’t stack evals |
| Tunnel connects but nothing answers | forwarded the wrong bind | `LOCAL:127.0.0.1:REMOTE`, not `0.0.0.0` |
| Runtimes died overnight | started with plain `&` under a dead SSH session | `setsid nohup`, tmux, or the systemd unit |
| Everything model-ish dead | an eval model was left running | `ops/ws-llm-switch.sh product` |

---

## 10. Where things live

| Thing | Local Windows | Server (WS) |
|---|---|---|
| Repo | `D:\shinrai` | `/home/dev/projects/shinrai-ws` |
| Secrets | `%USERPROFILE%\.shinrai\dev-secrets.json` + `BE\.env` | `~/.shinrai/product.env` (`0600`) |
| Operator password | `%USERPROFILE%\.shinrai\operator-bootstrap-password` | `~/.shinrai/operator-bootstrap-password` |
| Runtime homes | `%USERPROFILE%\.shinrai\runtime\<label>\` | `~/.shinrai/runtime/<label>/` |
| Runtime logs | the per-service PowerShell window | `~/.shinrai/runtime/logs/<label>.log` |
| Core DB | `%USERPROFILE%\.shinrai\core-be.db` or `BE\.dev-data\` | docker volume `be-data` → `/data/shinrai.db` |
| Models | `D:\models\` **or** Ollama store | `/mnt/d/models/` |
| Hermes venv | `projects\shinrai\agents\hermes\.venv` | `~/.shinrai/hermes-venv` |
| Cloudflared creds | — | `~/.shinrai/cloudflared-credentials.json` |

Secrets never enter git, chat, commits, or issue threads.

---

## Related pages

- [`RUNBOOK-MANUAL-STARTUP.md`](RUNBOOK-MANUAL-STARTUP.md) — full port map
- `RUNBOOK-THIS-MACHINE.md` — this Windows box, live-probed
- [`getting-started/development-setup.md`](getting-started/development-setup.md) — per-service dev loops
- [`deployment/docker.md`](deployment/docker.md) — compose stacks
- [`deployment/production.md`](deployment/production.md) — live-site operations
- [`AUTH-BOOTSTRAP.md`](AUTH-BOOTSTRAP.md) — operator principal + password file
