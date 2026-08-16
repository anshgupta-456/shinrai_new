# RUNBOOK — turning SHINRAI on, on *this* machine

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> **Scope:** the Windows box at `D:\shinrai`. Every line below was verified live
> against the running system on **2026-08-13**, not read off a doc.
>
> Companions: `docs/RUNBOOK-STARTUP.md` (all four start paths incl. SSH/WS) ·
> `docs/RUNBOOK-MANUAL-STARTUP.md` (full port map) · `AGENTS.md` §0 (project state).

---

## 1. Bottom line

**The app is already running.** Open <http://127.0.0.1:3137/login> and sign in with
`user@shinrai.shristyverse.com` / `password123` (the seeded demo principal —
`SHINRAI_ALLOW_DEV_LOGIN=1` in `projects/shinrai/BE/.env`).

| | |
|---|---|
| **Working now** | Email cockpit against **real Gmail**, Calendar, Action layer, Files, Approvals, Factory CAD (upload → render → STEP), document ingest + OCR |
| **Dead now** | Assistant chat (hermes runtime `:8801` not running) · Brain search (GBrain `:8210` not running) · Meetings transcription (ASR `:8211`) · web research (SearXNG `:8230`) |
| **The brain** | **Ollama on `:11434`**, not the llama.cpp stack. `gemma4-26b-q4:latest` (genius) + `gemma3:12b` (fast lane) + `qwen2.5vl:7b` (vision) |
| **Speed** | GPU is a **GTX 1650 / 4 GB** — a 26 B model does not fit, so generation is effectively CPU-bound. Expect tens of seconds per call |

---

## 2. Live port map (verified)

Legend: ● up · ○ down (not started) · ◍ not used on this box

| Port | Service | Runs as | State | Proof |
|---|---|---|---|---|
| **3137** | **core-fe** — the web UI | host `next dev` (no `.next/BUILD_ID`) | ● | `GET /login` → 200, 15.9 KB |
| **3001** | **core-be** — the API | host `tsx src/server.ts`, pid reads `BE/.env` | ● | `/health` → `{"boot_marker":"shinrai-be-p9"}` |
| **11434** | **Ollama** — the model plane | Windows service | ● | 3 models tagged |
| **8420** | **Factory API** — drawing→CAD | host `uvicorn main:app` from `factory/api/.venv` | ● | `/health` ok, 14 samples, 0 active jobs |
| **8421** | factory-render (OpenSCAD → PNG/STL) | docker `shinrai-factory-render` | ● | `/health` ok |
| **8422** | factory-compile (CadQuery → STEP) | docker `factory-compile-run` | ● | `/health` ok |
| **8209** | ingest sidecar — doc parsing | docker `ingest-ingest-1` | ● | `/health` healthy |
| **8829** | OCR server (PaddleOCR-jpn) | docker `ingest-ocr-server-1` | ● | `/health` healthy |
| 8801 | hermes runtime — corporate | host python | ○ | connection refused |
| 8802 / 8805 | hermes runtime — education / factory | host python | ○ | never provisioned here |
| 8210 | GBrain — retrieval | host `uv` / docker | ○ | `/agent/brain/search` → **502** |
| 8212 | GBrain-factory | docker | ○ | — |
| 8211 | ASR — meeting transcription | docker | ○ | — |
| 8230 | SearXNG — web research | docker | ○ | — |
| 8003 / 8004 / 8009 | llama.cpp genius / fast / vision | docker | ◍ | superseded by Ollama here |
| 8220 / 8221 | bge-m3 embed / reranker | docker | ◍ | **no model files** — `D:\models` does not exist |
| 9011 | Unlimited-OCR MCP | docker, GPU | ◍ | needs more VRAM than this box has |

---

## 3. The dependency ladder

Four planes. **Never start plane N before plane N−1 answers `/health`.**

```
1 · MODEL PLANE      Ollama :11434   (on the WS: llama.cpp 8003/8004/8009)
        ↓
2 · AGENT RUNTIMES   hermes gateways :8801 corporate · :8802 education · :8805 factory
        ↓            (host processes — NOT docker, they do not self-restart)
3 · PRODUCT PLANE    core-be :3001 · core-fe :3137 · gbrain :8210 · factory :8420
                     ingest :8209 · render :8421 · compile :8422
        ↓
4 · EDGE (WS only)   cloudflared → shinrai.shristyverse.com
```

A BE that boots without plane 1 or 2 still serves every non-agent route — that is
exactly the state this box is in.

---

## 4. What works — probe by probe

All probed through `POST /auth/login` → bearer token + `X-Shinrai-Product: corporate`.

| Endpoint | Result |
|---|---|
| `POST /auth/login` | **200** — token, `tenant-corp-0001`, product corporate |
| `GET /agent/inbox/threads` | **200** — real Gmail threads |
| `GET /agent/inbox/health` | **200** — inbox score 100, metrics computed |
| `GET /agent/inbox/briefing` | **200** — counts + briefing lines |
| `GET /agent/actions` | **200** — Action layer live (this branch's feature) |
| `GET /agent/calendar/events?from&to` | **200** — `connected: true` |
| `GET /agent/connectors` | **200** — Gmail connected, OAuth granted 2026-08-13 09:41Z |
| `GET /agent/approvals` | **200** — moat queue empty ⚠ the path is `/agent/approvals`, **not** `/approvals/pending` (404) |
| `GET /agent/chats` · `GET /agent/files` | **200** |
| `POST /agent/chats/:id/turns` | **200** SSE, then `run_error: runtime_unreachable — fetch failed` |
| `POST /agent/brain/search` | **502** — GBrain down |

Two API shapes that cost time if you guess:

- **`/auth/login` needs a product.** `{email, password}` alone → **400**. Send
  `{"email","password","product":"corporate"}` or the `X-Shinrai-Product` header.
- **The turn endpoint is `/agent/chats/:id/turns`** (plural). `/turn` → 404.

### Why the Assistant fails, precisely

The BE's pre-flight `runtimeFor()` did **not** throw — so the running process
*does* have `SHINRAI_AGENT_RUNTIME_URL_CORPORATE` + `_KEY` in its environment
(inherited at launch; they are **not** in `BE/.env`). It failed one layer later:
nothing is listening on `:8801`. So the wiring is intact and only the gateway
process is missing.

⚠ **Consequence:** if you restart core-be with a plain `npm start` from `BE/`, it
picks up `BE/.env` only, those two vars vanish, and the Assistant degrades from
"runtime unreachable" to a hard `503 agent_runtime_unavailable`. See §5.3.

---

## 5. Turning it on

### 5.1 It is already up

```powershell
start http://127.0.0.1:3137/login
```

### 5.2 Cold start after a reboot

Nothing here is a Windows service except Docker and Ollama, so a reboot leaves
you with plane 1 + the docker containers and nothing else. In order:

```powershell
# 1 — model plane. Launch Docker Desktop (wait for the whale), then:
curl.exe http://127.0.0.1:11434/api/tags        # Ollama must list gemma4-26b-q4

# 2 — sidecars (docker; they carry restart: unless-stopped, so usually already up)
docker start ingest-ingest-1 ingest-ocr-server-1 shinrai-factory-render factory-compile-run

# 3 — Factory API (:8420) — needs the VLM URL pointed at Ollama
cd D:\shinrai\projects\shinrai\factory\api
$env:FACTORY_GENIUS_URL = "http://127.0.0.1:11434/v1"
$env:FACTORY_RENDER_URL = "http://127.0.0.1:8421"
$env:FACTORY_COMPILE_URL = "http://127.0.0.1:8422"
$env:FACTORY_INGEST_URL = "http://127.0.0.1:8209"
$env:PYTHONUTF8 = "1"
uv run uvicorn main:app --host 127.0.0.1 --port 8420 --timeout-keep-alive 300

# 4 — core-be (:3001) — MUST run from BE\ so it finds BE\.env
cd D:\shinrai\projects\shinrai\BE
npm start                                        # = tsx src/server.ts

# 5 — core-fe (:3137) — reads frontend\.env.local
cd D:\shinrai\projects\shinrai\frontend
npm run dev
```

Each in its own PowerShell window — they are foreground processes and die with
the shell.

> **Do not use `start-shinrai.ps1` as-is.** It is written for the llama.cpp CPU
> stack and expects four GGUF files under `D:\models`, which **does not exist on
> this machine**. Its steps 2–6 are still correct in shape; step 1 will spin
> restart-looping containers. See §7.

### 5.3 Adding the Assistant (chat)

Two things must be true, and on this box **neither is** by default.

**(a) Point the runtime at Ollama.** `%USERPROFILE%\.shinrai\runtime\corporate\config.yaml`
currently reads:

```yaml
model:
  default: shinrai-genius
  base_url: http://127.0.0.1:8003/v1     # llama.cpp — DOWN here
```

Change to:

```yaml
model:
  default: gemma4-26b-q4:latest
  base_url: http://127.0.0.1:11434/v1
```

**(b) Start the gateway.** The runtime home and the hermes venv both already
exist — do **not** delete the home, `mk-home.sh` cannot currently recreate it on
Windows (it calls `os.getuid()`, and every `ops/` caller still uses the
pre-hardening 8-argument form — `docs/RUNBOOK-STARTUP.md` §A.4).

```powershell
cd D:\shinrai\projects\shinrai\agents\hermes
$env:HERMES_HOME = "$env:USERPROFILE\.shinrai\runtime\corporate"
$env:PYTHONPATH  = "D:\shinrai\projects\shinrai\agents"
& .\.venv\Scripts\python.exe -m hermes_cli.main gateway run --replace
# verify:  curl.exe http://127.0.0.1:8801/health
```

**(c) Make the wiring survive a BE restart.** Add to `projects/shinrai/BE/.env`,
copying the values out of `%USERPROFILE%\.shinrai\runtime\corporate\.env`:

```
SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8801
SHINRAI_AGENT_RUNTIME_KEY_CORPORATE=<the API_SERVER_KEY from the runtime .env>
```

`SHINRAI_MOAT_SECRET` in `BE/.env` must equal `MOAT_SECRET` in that same runtime
`.env`, or every approval returns 403. They match today — keep them together.

### 5.4 Adding Brain search

```powershell
cd D:\shinrai\projects\shinrai\brain
$env:SHINRAI_GBRAIN_DATA = "D:\shinrai\projects\shinrai\brain\.dev-data\gbrain"
uv run python -m uvicorn shinrai_gbrain.server:app --host 0.0.0.0 --port 8210
```

It starts fine without embed/rerank: `/health` reports `embed_configured: false`
and the dense-vector lane raises `EmbedUnavailable`, leaving keyword/FTS
retrieval only. Full hybrid retrieval needs bge-m3 + bge-reranker on `:8220`/`:8221`,
which needs model files this box does not have.

### 5.5 What you cannot get here

| Want | Blocker |
|---|---|
| Hybrid (dense) Brain retrieval | no `bge-m3` / `bge-reranker` weights; `D:\models` absent |
| Meeting transcription | ASR sidecar hard-mounts `/mnt/d/models/asr` (a WSL/WS path) |
| Unlimited-OCR doc lane | wants `gpus: all` + 6 GB of weights; 4 GB card |
| Full-speed 26 B inference | 4 GB VRAM — the model runs on CPU |
| Education / Factory Assistant | runtimes `:8802` / `:8805` were never provisioned here |

---

## 6. Stop and restart

| What | Command |
|---|---|
| Host services (FE, BE, factory, runtime) | `Ctrl-C` in the window, or `.\start-shinrai.ps1 -Stop` (kills 3137, 3001, 8801, 8209, 8210 by port) |
| One docker sidecar | `docker restart ingest-ingest-1` |
| All factory sidecars | `docker restart shinrai-factory-render factory-compile-run` |
| Ollama model unload | `ollama stop gemma4-26b-q4:latest` |

Never restart `shinrai-factory` (or the `:8420` API) in the middle of a Factory
eval run — in-flight jobs are lost.

---

## 7. Failure → fix

| Symptom | Cause | Fix |
|---|---|---|
| Assistant: `runtime_unreachable / fetch failed` | gateway `:8801` not running | §5.3(b) |
| Assistant: `503 agent_runtime_unavailable` | BE restarted without the runtime URL/key | §5.3(c) |
| Assistant hangs, then errors | runtime still pointed at `:8003` | §5.3(a) |
| Brain search 502 | GBrain down | §5.4 |
| Login 400 | no `product` in body and no `X-Shinrai-Product` header | send `"product":"corporate"` |
| All authed routes 401 | `SUPABASE_JWT_SECRET` missing or < 32 chars, or a stale JWT in `localStorage` | check `BE/.env`; hard-reload and log in again |
| Approve → 403 | `SHINRAI_MOAT_SECRET` ≠ runtime `MOAT_SECRET` | re-copy from the runtime `.env` |
| BE boots but every route misbehaves | started from the wrong cwd — `BE/.env` is loaded from `process.cwd()` | always `cd` into `BE\` first |
| llama.cpp containers restart-loop | `D:\models` GGUFs absent | don't start that compose; use Ollama |
| **Model returns empty content** | gemma4 reasons first; a tight `max_tokens` is consumed by `reasoning` and `content` comes back `""` | give it a real token budget — reproduced live at `max_tokens: 10` |
| Big-PDF ingest → opaque 500 | request went through the Next proxy | FE must call `NEXT_PUBLIC_SHINRAI_API_BASE` directly (already set in `.env.local`) |

---

## 8. Where things live

| Thing | Path |
|---|---|
| Repo | `D:\shinrai` |
| BE config | `projects\shinrai\BE\.env` (gitignored) |
| FE config | `projects\shinrai\frontend\.env.local` |
| Dev secrets | `%USERPROFILE%\.shinrai\dev-secrets.json` |
| Runtime home | `%USERPROFILE%\.shinrai\runtime\corporate\` (`.env` = source of truth for key + moat) |
| Core DB | `%USERPROFILE%\.shinrai\core-be.db` |
| Factory DB + blobs | `%USERPROFILE%\.shinrai\factory\` |
| Factory eval corpus | `%USERPROFILE%\.shinrai\factory-corpus\` (69 PDFs, easy/standard/complex) |
| Logs | `%USERPROFILE%\.shinrai\logs\` |
| Models | Ollama store (`ollama list`) — **not** `D:\models` |

Secrets never enter git or chat.
