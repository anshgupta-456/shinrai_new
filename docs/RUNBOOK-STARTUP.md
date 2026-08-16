# RUNBOOK — Starting SHINRAI (locally, and on an SSH server)

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> **What this is:** the complete "how do I bring this thing up" document — every
> start path, in dependency order, with the commands that actually exist in this
> repo and the traps that have bitten before.
>
> Companion docs:
> `docs/RUNBOOK-MANUAL-STARTUP.md` (the full port map + per-service detail) ·
> `docs/getting-started/development-setup.md` (per-service dev loops) ·
> `docs/deployment/production.md` (live-site operations).

---

## 0. Pick your path

| Your situation | Path | Time to green |
|---|---|---|
| I want the whole app running on **this Windows box** | [Path A](#path-a-full-stack-on-this-windows-machine) — `start-shinrai.ps1` | 5–15 min (+ model load) |
| I'm only touching **BE / FE / one Python service** | [Path B](#path-b-one-service-at-a-time-local) | 1–2 min |
| The stack lives on a **remote Linux box I reach over SSH** | [Path C](#path-c-starting-it-on-an-ssh-server) | 10–30 min |
| I want to run code **locally but use a remote GPU** | [Path D](#path-d-local-code-remote-gpu-over-an-ssh-tunnel) | 2 min (tunnel only) |

All four paths end at the same verification checklist: [§5 Verify](#5-verify-is-it-actually-up).

---

## 1. What "starting SHINRAI" means

SHINRAI is not one process. It is **four planes that boot in order** — each one
depends on the one above it:

```mermaid
flowchart TB
    P1["1 · MODEL PLANE (llama.cpp servers)<br/>genius :8003 · fast-lane :8004 · vision :8009 · embed :8220 · rerank :8221"]
    P2["2 · AGENT RUNTIMES (hermes host processes, NOT docker)<br/>corporate :8801 · education :8802 · fast :8803/:8804 · factory :8805"]
    P3["3 · PRODUCT PLANE (docker)<br/>core-fe :3137 · core-be :3001 · gbrain :8210/:8212 · factory :8420 · ingest :8209 · asr :8211"]
    P4["4 · EDGE (optional)<br/>cloudflared → shinrai.shristyverse.com"]
    P1 --> P2 --> P3 --> P4
```

The rule that follows from this: **never start plane N before plane N−1 is
answering `/health`.** A BE that boots without the genius will run, but every
agent turn 502s; a runtime that boots without a model URL will accept requests
and fail on the first turn.

Two things are *not* containers and therefore do not restart themselves:

- the **hermes agent runtimes** (host Python processes), and
- anything you started by hand in a shell.

Everything in the product plane carries `restart: unless-stopped`, so Docker
brings it back after a reboot. Plan your SSH sessions around that asymmetry
(see [§C.5](#c5-keeping-it-alive-after-you-log-out)).

The full port table lives in `docs/RUNBOOK-MANUAL-STARTUP.md` §2.

---

## Path A — full stack on this Windows machine

`start-shinrai.ps1` at the repo root brings up all six local pieces in
dependency order, each in its own PowerShell window so you can watch the logs.

### A.1 Prerequisites

Checked on this machine (`d:\shinrai`, 2026-08):

| Need | Status here | Notes |
|---|---|---|
| Node.js ≥ 20 | ✅ `C:\Program Files\nodejs\node.exe` | BE (`tsx`) + FE (`next`) |
| npm | ✅ | `npm install` in `BE/` and `frontend/` once |
| Docker Desktop | ✅ installed — **engine was stopped** | the only WSL distro is `docker-desktop`, state `Stopped`. Launch Docker Desktop and wait for the whale before step 1 |
| uv | ✅ `C:\Users\akaks\.local\bin\uv.exe` | GBrain + ingest |
| Git Bash | ✅ `C:\Program Files\Git\bin\bash.exe` | ⚠ `bash` on `PATH` resolves to `C:\Windows\System32\bash.exe` = **WSL's** bash, not Git Bash — see [A.4](#a4-known-breakage-on-this-branch) |
| GGUF models under `D:\models` | ❌ **missing** | the local CPU compose mounts `D:/models:/models:ro`; without the files the three llama.cpp containers start and immediately fail |
| Hermes venv | ✅ `projects\shinrai\agents\hermes\.venv\Scripts\python.exe` | |
| Corporate runtime home | ✅ `%USERPROFILE%\.shinrai\runtime\corporate\` (`.env`, `config.yaml`, `SOUL.md`) | already provisioned — the script will reuse it, not regenerate it |

**Models the local CPU stack expects** (exact paths from
`deploy/llm-stack/docker-compose.yml`):

```
D:\models\gemma4-e4b\gemma-4-E4B-it-Q4_K_M.gguf
D:\models\gemma4-e4b\mmproj-gemma-4-E4B-it-bf16.gguf
D:\models\retrieval\bge-m3-Q8_0.gguf
D:\models\retrieval\bge-reranker-v2-m3-FP16.gguf
```

> The `deploy/llm-stack/docker-compose.yml` in this working tree is the **local
> CPU variant** (`shristyverse-llm-cpu`, `-ngl 0`, Windows `D:/models` mount, 64K
> ctx, thinking off). The original GPU/WS definition is preserved commented-out
> at the top of the same file. Don't push the CPU variant over the WS one.

### A.2 Start

```powershell
cd D:\shinrai
powershell -ExecutionPolicy Bypass -File .\start-shinrai.ps1
```

What it does, in order (idempotent — anything already healthy is left alone):

| # | Service | Port | How it's started |
|---|---|---|---|
| 1 | LLM stack (genius, embed, rerank) | 8003 / 8220 / 8221 | `docker compose -f deploy/llm-stack/docker-compose.yml up -d`, then waits up to 600 s for `/health` |
| 2 | GBrain | 8210 | host `uv run uvicorn shinrai_gbrain.server:app`, data in `projects\shinrai\brain\.dev-data\gbrain` |
| 3 | Ingest sidecar | 8209 | host `uv run uvicorn shinrai_ingest.server:app` |
| 4 | Hermes runtime (corporate) | 8801 | `mk-home.sh` if the home is missing, then `hermes_cli.main gateway run --replace` from the hermes venv |
| 5 | core-be | 3001 | `npx tsx src/server.ts` with dev env inline |
| 6 | core-fe | 3137 | `npm run dev` |

**Secrets** are generated once into `%USERPROFILE%\.shinrai\dev-secrets.json`
(`runtime_key`, `moat`, `jwt`) and reused every run — that's what keeps core-be
and the runtime in agreement. The runtime home's `.env` is the source of truth:
the script reads `API_SERVER_KEY` and `MOAT_SECRET` back out of it and passes
exactly those to core-be. If you ever delete one side, delete both.

**Then open:** <http://127.0.0.1:3137/login> — the script prints
`user@shinrai.shristyverse.com` / `password123`, which works because it sets
`SHINRAI_ALLOW_DEV_LOGIN=1`. That flag is dev-only; production is
email+password against provisioned operator credentials (`docs/AUTH-BOOTSTRAP.md`).

**Stop:**

```powershell
.\start-shinrai.ps1 -Stop                                          # host services (3137, 3001, 8801, 8209, 8210)
docker compose -f deploy\llm-stack\docker-compose.yml down          # models, if you want them down too
```

### A.3 Expect it to be slow

Models run on **CPU** here. The script itself warns: brain search ~30–40 s,
generation in minutes. That's why it raises
`SHINRAI_BRAIN_SEARCH_TIMEOUT_MS=90000` and `SHINRAI_TURN_TIMEOUT_MS=1800000`.
Leave those alone locally; drop them on a GPU host.

### A.4 Known breakage on this branch

`projects/shinrai/agents/runtime/mk-home.sh` was hardened (secrets moved off
argv onto file descriptors). It now requires **exactly 5 positional arguments
plus open FDs 3/4/5**:

```bash
bash mk-home.sh <home-dir> <product> <base-url> <api-port> <model-name> \
  3<<<"$api_key" 4<<<"$moat_secret" 5<<<"$runtime_service_key"
```

Every caller in `ops/` still uses the **old 8-argument form** and passes no FDs:
`ops/ws-product-deploy.sh:217,225` · `ops/ws-runtime-resync.sh:52,60` ·
`ops/ws-runtime-bind-all-fix.sh:20` · `start-shinrai.ps1:102`. Those calls die with:

```
[mk-home] ERROR: expected 5 nonsecret arguments and secret FDs 3, 4, 5
```

Consequences and workarounds:

- **On this Windows box:** the corporate runtime home already exists, so
  `start-shinrai.ps1` skips `mk-home.sh` entirely and Path A works. Do **not**
  delete `%USERPROFILE%\.shinrai\runtime\corporate\` — you cannot currently
  recreate it here (the script's path validation also calls `os.getuid()`,
  which does not exist on Windows Python).
- **On a Linux server:** provision homes with the FD form by hand (see
  [C.4 step 5](#step-5-hermes-agent-runtimes)) and then let the ops scripts
  reuse them, or fix the three call sites first.

---

## Path B — one service at a time (local)

Use this when you're iterating on one surface and don't need the whole stack.
Each service degrades **fail-soft** when its dependency is absent, so you can
run a subset.

```powershell
# Backend — :3001
cd D:\shinrai\projects\shinrai\BE
npm install
$env:SHINRAI_DB_PATH   = "$env:USERPROFILE\.shinrai\core-be.db"
$env:SUPABASE_JWT_SECRET = "dev-secret-at-least-32-characters-long"
$env:SHINRAI_ALLOW_DEV_LOGIN = "1"
npm run dev            # tsx watch

# Frontend — :3137
cd D:\shinrai\projects\shinrai\frontend
npm install
npm run dev            # reads .env.local
```

```powershell
# GBrain — :8210
cd D:\shinrai\projects\shinrai\brain
uv sync
$env:SHINRAI_EMBED_URL  = "http://127.0.0.1:8220"
$env:SHINRAI_RERANK_URL = "http://127.0.0.1:8221"
$env:SHINRAI_GBRAIN_DATA = "D:\shinrai\projects\shinrai\brain\.dev-data\gbrain"
uv run uvicorn shinrai_gbrain.server:app --port 8210

# Ingest — :8209
cd D:\shinrai\projects\shinrai\ingest
uv sync
uv run uvicorn shinrai_ingest.server:app --port 8209

# Factory API — :8420
cd D:\shinrai\projects\shinrai\factory\api
uv run uvicorn main:app --host 127.0.0.1 --port 8420 --reload
```

What breaks when you skip a dependency:

| Skipped | Effect |
|---|---|
| model plane (8003/8004) | BE boots; agent turns, triage, summaries, `/suggest` fail |
| runtime (8801) | Assistant returns 503 for that product; everything else fine |
| GBrain (8210) | grounding silently OFF — searches return `[]` |
| ingest (8209) | file upload → 503 on parse |
| embed/rerank (8220/8221) | GBrain reports `embed_configured: false`; retrieval degrades to FTS only |

**Frontend env trap (verified):** `resolveApiBase()` in
`projects/shinrai/frontend/src/lib/coreClient.ts:10` falls back to
`http://127.0.0.1:3051` on localhost when `NEXT_PUBLIC_SHINRAI_API_BASE` is
unset — the BE is on **3001**. The proxied routes still work (Next rewrites
`/agent/*` via `CORE_API_PROXY_TARGET`), but the direct-upload paths that
deliberately bypass the proxy (`agentApiBase()`, used for long ingest/OCR
uploads) will hit nothing. `projects/shinrai/frontend/.env.local` already sets
it here; keep it set.

---

## Path C — starting it on an SSH server

Two sub-cases. **C.1–C.3** are the canonical workstation (`shristyverse-win`,
Windows host → WSL2 Ubuntu, user `dev`) where the live product runs. **C.4** is
a generic Linux server from zero.

### C.1 Connect

```bash
ssh shristyverse-win                      # lands on Windows
wsl.exe -d Ubuntu-24.04                   # then into the Linux side, user dev
cd /home/dev/projects/shinrai-ws          # THE canonical checkout
```

One-shot, non-interactive form (what scripts use):

```bash
ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc 'cd /home/dev/projects/shinrai-ws && bash ops/campus-doctor.sh'"
```

> **Trap — `HOME` is mangled through `ssh → wsl.exe`.** It often arrives as a
> Windows path, which silently sends secrets lookups to the wrong place.
> `ops/ws-product-deploy.sh` defends against this by falling back to
> `/home/dev/.shinrai/product.env`, but **any command you type yourself should
> be explicit**:
>
> ```bash
> export SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws
> export SHINRAI_PRODUCT_ENV=/home/dev/.shinrai/product.env
> ```
>
> Related trap: run the ops scripts as **`dev`, never as root** — a root-owned
> gateway competing with a dev-owned one is the classic "Invalid API key" cause.

> **Trap — quoting.** Variables do not survive `ssh` + `wsl.exe` quoting layers.
> For anything non-trivial, push the script as base64 and decode on the far side.

### C.2 The one command

```bash
cd /home/dev/projects/shinrai-ws
bash ops/ws-product-deploy.sh
```

That script is the whole runbook automated, in this order:

1. `ops/campus-doctor.sh` gate (docker + GPU + networks + Forgejo + restic)
2. `git pull --ff-only origin main` — skip with `SHINRAI_SKIP_GIT_PULL=1`
3. auto-provision missing secrets into `~/.shinrai/product.env`
   (`SUPABASE_JWT_SECRET`, `SHINRAI_MOAT_SECRET`, `SHINRAI_RUNTIME_SERVICE_KEY`)
4. sync the hermes source to native ext4 + `uv sync` the venv
   (`/mnt/d` is drvfs — setuptools cannot build there)
5. **kill all hermes gateways**, then start 8801/8802 (+8803/8804 if the fast
   lane answers `/models`) — a surviving stale gateway running old code without
   the new env was a real incident, so this is unconditional
6. `socat` bridges `172.17.0.1:88xx → 127.0.0.1:88xx` for container reachability
7. product compose: `build` → `build --no-cache core-fe` → `up -d` →
   `up -d --force-recreate --no-deps core-be`
8. ingest sidecar, factory vision server, ASR sidecar
9. `ops/ws-product-smoke.sh`

⚠ **On this branch step 5 fails** at `mk-home.sh` — see [A.4](#a4-known-breakage-on-this-branch).
If the runtime homes already exist you can work around it by provisioning them
manually ([C.4 step 5](#step-5-hermes-agent-runtimes)) and then running the
compose steps directly ([C.4 step 6](#step-6-product-plane)).

Lighter-weight variants:

```bash
bash ops/ws-hot-deploy-be-fe.sh    # rebuild + recreate core-be + core-fe only
bash ops/ws-runtime-resync.sh      # re-key + restart the gateways, recreate core-be
bash ops/ws-product-smoke.sh       # verify only
```

### C.3 Getting code onto the server

`git pull` on the WS through Forgejo-on-localhost **hangs**. The working route
is a git bundle piped over SSH straight into WSL (`scp` to the Windows `/tmp`
does *not* reach the WSL filesystem):

```bash
# on your machine
git bundle create /tmp/shinrai-deploy.bundle origin/main..HEAD    # or a full bundle

cat /tmp/shinrai-deploy.bundle | ssh shristyverse-win \
  "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc 'cat > /tmp/shinrai-deploy.bundle'"

ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc '
  cd /home/dev/projects/shinrai-ws &&
  git fetch /tmp/shinrai-deploy.bundle main &&
  git merge --ff-only FETCH_HEAD'"

# then deploy without re-pulling
ssh shristyverse-win "wsl.exe -d Ubuntu-24.04 -u dev -- bash -lc '
  cd /home/dev/projects/shinrai-ws &&
  SHINRAI_SKIP_GIT_PULL=1 bash ops/ws-product-deploy.sh'"
```

**FE source changed?** It must be rebuilt with `--no-cache` or Next serves a
stale bundle — the deploy script already does this; a manual `up -d` will not.

### C.4 A generic Linux server, from zero

The ops scripts are shaped for the workstation (paths `/home/dev/projects/shinrai-ws`,
models at `/mnt/d/models`). They are overridable, but on a fresh box it's
clearer to do the six steps yourself.

**Prerequisites:** Docker + Compose v2, `python3`, `uv`, `curl`, `openssl`,
`rsync`, `socat`, and — for GPU serving — the NVIDIA container toolkit.

#### Step 1 — networks

Both compose files join **external** networks that must already exist:

```bash
docker network create shinrai-net    2>/dev/null || true
docker network create llm-stack-net  2>/dev/null || true
```

#### Step 2 — model plane

The compose file in this working tree is the Windows-CPU variant. On a Linux
GPU box use the WS definition preserved (commented) at the top of
`deploy/llm-stack/docker-compose.yml` — it mounts `/mnt/d/models:/models:ro`,
joins `llm-stack-net`, and pins the llama.cpp image by digest via `.env`:

```bash
cp deploy/llm-stack/.env.example deploy/llm-stack/.env   # pin LLAMACPP_IMAGE by digest
cd deploy/llm-stack && docker compose --env-file .env up -d
```

On the WS the registry script does this plus the fast lane and vision tier, with
mutual exclusion between eval models:

```bash
bash ops/ws-llm-switch.sh product     # genius :8003 + qwopus :8004 + qwen9b :8009
bash ops/ws-llm-switch.sh status
```

Wait for health before continuing — the 26B takes 1–3 minutes to load:

```bash
for p in 8003 8004 8220 8221; do curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"; done
```

#### Step 3 — SearXNG (only if you want the web-research lane)

```bash
docker compose -f deploy/searxng/docker-compose.yml up -d      # :8230
```

#### Step 4 — secrets

```bash
mkdir -p ~/.shinrai && chmod 700 ~/.shinrai
cp deploy/product/.env.example ~/.shinrai/product.env
chmod 600 ~/.shinrai/product.env

# mint the three required secrets
for v in SUPABASE_JWT_SECRET SHINRAI_MOAT_SECRET SHINRAI_RUNTIME_SERVICE_KEY; do
  sed -i "s|^${v}=.*|${v}=$(openssl rand -hex 32)|" ~/.shinrai/product.env
done
```

Compose **fails to parse** — for every service, not just the one you're
starting — if any of these are unset: `SUPABASE_JWT_SECRET`,
`SHINRAI_MOAT_SECRET`, `RUNTIME_KEY_CORPORATE`, `RUNTIME_KEY_EDUCATION`,
`CLOUDFLARED_CREDENTIALS_FILE`. If you're not fronting the site with Cloudflare,
point `CLOUDFLARED_CREDENTIALS_FILE` at any existing readable file and simply
never start the `cloudflared` service.

#### Step 5 — hermes agent runtimes

Build the venv once:

```bash
export SHINRAI_HERMES_VENV=$HOME/.shinrai/hermes-venv
cd projects/shinrai/agents/hermes
UV_PROJECT_ENVIRONMENT="$SHINRAI_HERMES_VENV" uv venv
UV_PROJECT_ENVIRONMENT="$SHINRAI_HERMES_VENV" uv sync --extra messaging --no-editable
```

Provision one home per product — **the FD form** (see [A.4](#a4-known-breakage-on-this-branch)).
It prints the runtime API key on stdout; write that into `product.env` as
`RUNTIME_KEY_<LABEL>`:

```bash
set -a; source ~/.shinrai/product.env; set +a
R=$HOME/.shinrai/runtime; mkdir -p "$R"/{corporate,education,factory} "$R/logs"

KEY=$(bash projects/shinrai/agents/runtime/mk-home.sh \
        "$R/corporate" corporate http://127.0.0.1:8003/v1 8801 shinrai-genius \
        3</dev/null 4<<<"$SHINRAI_MOAT_SECRET" 5<<<"$SHINRAI_RUNTIME_SERVICE_KEY")
echo "RUNTIME_KEY_CORPORATE=$KEY" >> ~/.shinrai/product.env
```

Repeat for `education` (:8802) and `factory` (:8805). `3</dev/null` means
"no key supplied — mint one"; pass the existing key on FD 3 to keep it stable.

Homes bind `0.0.0.0` by default so the containerized core-be can reach them via
`host.docker.internal`; override with `SHINRAI_RUNTIME_BIND_HOST=127.0.0.1` for
loopback-only dev (then you need the socat bridges).

Start the gateways detached — they must outlive the SSH session:

```bash
for label in corporate education factory; do
  setsid nohup env SHINRAI_HERMES_VENV="$SHINRAI_HERMES_VENV" \
    bash projects/shinrai/agents/runtime/run-api-server.sh "$R/$label" \
    >>"$R/logs/$label.log" 2>&1 </dev/null &
done
for p in 8801 8802 8805; do curl -sf http://127.0.0.1:$p/health >/dev/null && echo ":$p OK"; done
```

#### Step 6 — product plane

```bash
set -a; source ~/.shinrai/product.env; set +a
C="docker compose --env-file $HOME/.shinrai/product.env -f deploy/product/docker-compose.yml"

$C build
$C build --no-cache core-fe          # Next stale-bundle rule
$C up -d
$C up -d --force-recreate --no-deps core-be    # plain `up -d` keeps the OLD env
```

#### Step 7 — sidecars

```bash
docker compose -f projects/shinrai/ingest/docker-compose.yml up -d --build   # :8209 + :8829
docker compose -f projects/shinrai/asr/docker-compose.yml    up -d --build   # :8211
```

Note `asr/docker-compose.yml` hard-mounts `/mnt/d/models/asr:/models/asr:ro` —
edit it or stage models there. `unlimited-ocr` in the product compose reads
`SHINRAI_UOCR_MODEL_DIR` (default `/mnt/d/models/unlimited-ocr`) and requests
`gpus: all`; on a GPU-less box, don't start that service.

#### Step 8 — smoke

```bash
bash ops/ws-product-smoke.sh
```

### C.5 Keeping it alive after you log out

| Piece | Survives logout? | How |
|---|---|---|
| All docker services | ✅ | `restart: unless-stopped` in every compose file |
| Hermes gateways | ⚠ only if detached | `setsid nohup … &` (what the ops scripts do) — a plain `&` dies with the session |
| Hermes gateways after **reboot** | ✅ with the unit | `ops/systemd/shinrai-runtimes.service` |
| Your own foreground commands | ❌ | use `tmux` / `screen`, or `Bash(run_in_background)`-style detachment |
| SSH tunnels | ❌ | `ssh -f -N -L …` to background them |

Install the systemd unit once (as root on the server) so a reboot converges to
the operator-blessed state:

```bash
cp ops/systemd/shinrai-runtimes.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now shinrai-runtimes.service
```

It runs `ops/ws-runtime-resync.sh` as `dev` after `docker.service`, with a 20 s
pre-start sleep.

For long interactive work (a corpus eval, a build), use tmux so a dropped SSH
connection doesn't kill it:

```bash
tmux new -s shinrai       # ... work ...   Ctrl-b d to detach
tmux attach -t shinrai
```

### C.6 Seeing the UI from your laptop

Every service binds `127.0.0.1` on the server by doctrine — nothing is on the
LAN. Reach them with local forwards:

```bash
ssh -N \
  -L 3137:127.0.0.1:3137 \
  -L 3051:127.0.0.1:3001 \
  -L 8210:127.0.0.1:8210 \
  -L 8420:127.0.0.1:8420 \
  shristyverse-win
# then: http://127.0.0.1:3137/login
```

| Forward | Reaches |
|---|---|
| `3137` | core-fe (the UI) |
| `3051 → 3001` | core-be — **3051, deliberately**: the FE's `resolveApiBase()` falls back to `http://127.0.0.1:3051` on a localhost hostname, so the direct-upload paths resolve |
| `8210` / `8212` | GBrain / GBrain-factory |
| `8420` | Factory CAD API |
| `8003` | genius (`ops/genius-tunnel.sh` does exactly this) |
| `13000 → 3010` | Forgejo (`ops/forge-tunnel.sh`) |
| `8000` | `mkdocs serve`, if running on the server |

**CORS:** the deployed BE sets `CORS_ORIGIN=https://shinrai.shristyverse.com`.
It is a **comma-separated allow-list** (`BE/src/app.ts:70`), so to browse
through a tunnel add your tunnel origin and recreate core-be:

```bash
# in ~/.shinrai/product.env
CORS_ORIGIN=https://shinrai.shristyverse.com,http://127.0.0.1:3137
```

Add `ExitOnForwardFailure=yes` so a port collision fails loudly instead of
giving you a tunnel that silently forwards nothing; add `-f` to background it.

### C.7 SSH-specific gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Script reads/writes the wrong `product.env` | `HOME` mangled by `ssh → wsl.exe` | export `SHINRAI_WS_ROOT` + `SHINRAI_PRODUCT_ENV` explicitly |
| `scp`'d file "isn't there" | Windows `/tmp` ≠ WSL `/tmp` | pipe through `ssh … "wsl.exe … 'cat > /path'"` |
| Deploy hangs at `git pull` | Forgejo-over-localhost hang | `SHINRAI_SKIP_GIT_PULL=1` + the bundle route ([C.3](#c3-getting-code-onto-the-server)) |
| Agent turns `fetch failed` / `401 Invalid API key` | stale socat on `172.17.0.1:8801–8805`, or a root-owned gateway, or key desync | `ops/ws-runtime-kill-socat.sh`, or `ops/ws-runtime-bind-all-fix.sh`, then recreate core-be |
| Tunnel connects but nothing answers | remote service bound `127.0.0.1` and you forwarded the wrong side | forward `LOCAL:127.0.0.1:REMOTE`, not `0.0.0.0` |
| Env vars vanish across `ssh`+`wsl` | quoting layers | push the script base64-encoded and decode remotely |
| Runtimes died overnight | started with plain `&` under a dead session | `setsid nohup`, or the systemd unit |

---

## Path D — local code + remote GPU over an SSH tunnel

This is the split topology used for the Factory drawing→CAD evaluation lane
(documented in full at `docs/evaluation/ai-test-run.md`): the pipeline runs
locally, the vision model runs on a remote GPU, and an SSH tunnel joins them.

Why a tunnel rather than a published port: on the managed H200 host, GPU work
goes through a `gpurun` broker that blocks both `-p` publishing and
`--network host`. A **native** `llama-server` binds a host port normally — and
`ssh -L` forwards that.

```bash
# terminal 1 — hold the tunnel open (Ctrl-C closes it)
bash ops/vision-tunnel.sh user@h200-host 8009      # localhost:8009 → remote loopback:8009
bash ops/genius-tunnel.sh shristyverse-win         # localhost:8003 → WS genius

curl http://127.0.0.1:8009/v1/models               # must return the model list
```

Then point the local pipeline at the tunnel. The container-name defaults won't
work over a tunnel, so the URL override is required:

```bash
FACTORY_VISION_BACKEND=qwen9b
FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8009/v1
```

The Factory dev launcher on this machine already encodes this pattern —
`D:\shinrai_factory_image\dev\factory.env` points `FACTORY_GENIUS_URL` at
`http://127.0.0.1:11434/v1` (an Ollama server on the GPU box, tunnelled) and
`run-api.ps1` loads it before starting the API:

```powershell
D:\shinrai_factory_image\dev\run-api.ps1        # Factory API on :8420 against the tunnelled VLM
```

> **The trap that costs six hours:** `libggml-cuda.so` is `dlopen`ed at runtime,
> so `ldd llama-server` looks clean while the CUDA backend is missing
> `libcudart`/`libcublas`/`libnccl`. llama-server prints one line —
> `warning: no usable GPU found, --gpu-layers option will be ignored` — and then
> runs the whole corpus on CPU at 2.3 tok/s **while still holding the GPU
> allocation**. Verify with `ldd libggml-cuda.so` (not `ldd llama-server`) and by
> the absence of that warning. Fixed: 175 tok/s. Also ignore the first request's
> latency — no native `sm_90` SASS ships in that build, so CUDA JIT-compiles from
> PTX once and caches under `~/.nv/ComputeCache`.

---

## 5. Verify — is it actually up?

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

Or, on a server, the scripted version — which additionally proves the
embed/rerank wiring by doing a real index + search round-trip:

```bash
bash ops/ws-product-smoke.sh       # → "ws-product-smoke: ALL GREEN"
```

Health endpoints prove processes, not behavior. The real gate is a browser: log
in, send one Assistant turn, and confirm an approval draft lands in the pending
queue rather than sending anything.

---

## 6. Stop, restart, tear down

| What | Command |
|---|---|
| Local host services (Windows) | `.\start-shinrai.ps1 -Stop` |
| One product container | `docker compose --env-file ~/.shinrai/product.env -f deploy/product/docker-compose.yml restart core-be` |
| One container **after an env change** | same, but `up -d --force-recreate --no-deps core-be` |
| All product containers | `… -f deploy/product/docker-compose.yml down` |
| Models | `docker compose -f deploy/llm-stack/docker-compose.yml down` |
| One hermes runtime | kill the PID in `~/.shinrai/runtime/<label>.pid`, then re-run the resync |
| All hermes runtimes | `pkill -f "hermes_cli.main gateway"` |
| Swap to an eval model | `bash ops/ws-llm-switch.sh coder` — ⚠ takes the product **down** (GPU is full) |
| Restore the product brain | `bash ops/ws-llm-switch.sh product` |

⚠ Never restart `shinrai-factory` mid browser-eval run, and never leave an eval
model (`north`/`coder`/`ernie`/`genie`) up expecting the product to still work.

---

## 7. Failure → fix

| Symptom | Likely cause | Fix |
|---|---|---|
| `[mk-home] ERROR: expected 5 nonsecret arguments…` | ops callers still use the pre-hardening 8-arg form | provision the home with the FD form ([C.4 step 5](#step-5-hermes-agent-runtimes)) |
| llama.cpp containers restart-loop | GGUFs missing under the mounted models dir | stage the four files listed in [A.1](#a1-prerequisites) |
| Compose: `set SUPABASE_JWT_SECRET…` on an unrelated service | compose interpolates every service at parse time | fill all `:?`-required vars in `product.env` |
| Every approve → 403 | `SHINRAI_MOAT_SECRET` mismatch | compare BE env vs the runtime home's `.env` `MOAT_SECRET` |
| All authed routes 401 | `SUPABASE_JWT_SECRET` unset or < 32 chars | FE and BE must share it |
| `/agent/*` 401 in the browser | expired JWT in `localStorage` | hard-reload → log in again |
| Assistant 503 for one product | that runtime is down or its key is unset | `curl :880x/health`; re-provision the home |
| Agent turns 502 / `fetch failed` | runtime key desync or stale socat bridge | `ops/ws-runtime-resync.sh` as `dev`, or `ops/ws-runtime-kill-socat.sh` |
| Search returns `[]` everywhere | `SHINRAI_BRAIN_URL` unset or GBrain down | grounding is silently OFF when unset |
| Web research says `searxng_unconfigured` | gateway started without `SEARXNG_URL` | restart the gateways (the deploy script always does) |
| FE shows the old UI after deploy | Next build cache | rebuild `core-fe` with `--no-cache` |
| Big-PDF ingest → opaque 500 | request went through the FE proxy (ECONNRESET) | FE must call `NEXT_PUBLIC_SHINRAI_API_BASE` directly via `agentApiBase()` |
| Factory "Failed to fetch" / endless extracting | GPU contention — overlapping jobs or hung Unlimited-OCR | clear jobs / restart `shinrai-unlimited-ocr`; don't stack eval runs |
| Everything model-ish dead | an eval model was left running | `ops/ws-llm-switch.sh product` |

---

## 8. Where things live

| Thing | Local (Windows) | Server (WS) |
|---|---|---|
| Repo | `D:\shinrai` | `/home/dev/projects/shinrai-ws` |
| Secrets | `%USERPROFILE%\.shinrai\dev-secrets.json` | `~/.shinrai/product.env` (0600) |
| Runtime homes | `%USERPROFILE%\.shinrai\runtime\<label>\` | `~/.shinrai/runtime/<label>/` |
| Runtime logs | the per-service PowerShell window | `~/.shinrai/runtime/logs/<label>.log` |
| Core DB | `%USERPROFILE%\.shinrai\core-be.db` | docker volume `be-data` → `/data/shinrai.db` |
| Models | `D:\models\` | `/mnt/d/models/` |
| Hermes venv | `projects\shinrai\agents\hermes\.venv` | `~/.shinrai/hermes-venv` |
| Cloudflared creds | — | `~/.shinrai/cloudflared-credentials.json` |

Secrets never enter git. Don't paste them into chat, commits, or issue threads.
