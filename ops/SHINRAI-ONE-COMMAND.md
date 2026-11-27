# SHINRAI — starting everything, in 2 files

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · updated 2026-10-04

Exactly two scripts start the whole product. Nothing else. (After a reboot a logon task runs the laptop one
for you — see [After a reboot](#after-a-reboot-nothing-to-do).)

| File | Runs where | Starts |
|---|---|---|
| **`ops/shinrai-box-plane-up.sh`** | the GPU server, `saveenas@192.168.30.206` | all the processing: Qwen3.5-9B-vision, the Gemma 4 E4B fast lane, bge-m3 embed, bge-reranker, PaddleOCR, document parsing (ingest), speech-to-text (ASR) |
| **`ops/shinrai-box-runtimes.sh`** | the GPU server (piped over SSH by the laptop script, with the runtimes' keys on stdin) | the three Hermes agent runtimes, homes in RAM (`/run/user/<uid>/shinrai-runtime`), keeping no conversation |
| **`ops/shinrai-laptop-plane-up.sh`** | this laptop | what holds the data (Core BE + its database, GBrain + its index) and the FE — **and runs the server scripts for you automatically over SSH**, then tunnels back to them |

**Rule (2026-11-08): processing runs on the server, data stays on the laptop.** Nothing the server runs keeps your
documents, mail or chats: audio and pages arrive per request and only the result comes back. The agent runtimes are
made stateless for this:
- **Core sends each run its conversation** (`SHINRAI_RUNTIME_STATELESS=1` in `BE/.env`); a run with none sends an empty
  one, so the runtime never opens a session store.
- **The runtime's home is in RAM** and recreated at every start, with `SHINRAI_SESSIONDB_EPHEMERAL=1`: after each run it
  deletes its session store and session files, request dumps included.
- **Approvals are signed by Core**: the runtime emits unsigned intents (`SHINRAI_MOAT_UNSIGNED_INTENT=1`), so the
  approval-signing secret never leaves the laptop.
- **Reading files and mail goes back to the laptop**: the tunnel's reverse forward (the server's `127.0.0.1:13011`) leads
  only to Core's `/internal/read` listener (`SHINRAI_INTERNAL_READ_PORT=3011`, service-key gated), never to Core's main port.

`SHINRAI_RUNTIMES_LOCAL=1` keeps the runtimes on the laptop instead.

## In practice: one command

You never have to run the server script yourself — the laptop script does it, over SSH, as its
first step. So from this laptop, in Git Bash:

```bash
cd "D:\Ansh Gupta\downloads\SHINRAI"
SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-laptop-plane-up.sh
```

That's the whole bring-up. It:

1. Pipes `shinrai-box-plane-up.sh --warm` over SSH to the server (idempotent — starts whatever's
   down, skips what's already healthy, then sends one real request to each model so the first
   actual user isn't the one who pays the cold start). Can take 10+ minutes on a genuinely cold box.
2. Opens a **self-healing** SSH tunnel from the server's `:8009`/`:8220`/`:8221`/`:8829` to this
   laptop's loopback `:8910`/`:8220`/`:8221`/`:8829`. If the network blips, it reconnects on its
   own — it is not a one-shot tunnel you have to re-run. Since 2026-11-17 it also recovers from a VPN
   that vanishes: the server used to keep the dead session, which held the read channel's port
   (`13011`) and so refused every reconnect with the VPN back up. Each tunnel session now carries a
   marker named after this laptop (`shinrai-tunnel-<hostname>`), and the loop ends its own dead
   sessions before it connects. A change to the loop is picked up by the next run of the one command
   (the record in `~/.shinrai/pids/tunnel.forwards` carries the loop's revision).
3. Starts what runs locally: GBrain `:8210`, a host-OCR fallback on `:8829` (only if the server's
   isn't reachable), Core BE `:3001` (+ its runtime read channel on `127.0.0.1:3011`) and the FE `:3137`.
   The three Hermes runtimes (`:8801`/`:8802`/`:8805`) start on the server and are tunnelled here, as are
   speech-to-text (`:8211`) and document parsing (`:8219`). `SHINRAI_RUNTIMES_LOCAL=1` / `SHINRAI_ASR_LOCAL=1` /
   `SHINRAI_INGEST_LOCAL=1` start local copies instead (e.g. with no server).
4. Finishes with a wiring check run **from inside** the Factory container — it asks the container
   to probe every URL its own env points at and fails by name on any port nothing answers, rather
   than a silent timeout showing up later as a confusing user-facing error.

Check it worked:

```bash
bash ops/shinrai-laptop-plane-up.sh --status
```

Every row should say `UP`. Then open <http://127.0.0.1:3137/login>.

## If you're SSH'd into the server directly

Run the server file on its own — useful for warming the box ahead of time, or checking it without
touching the laptop:

```bash
bash ops/shinrai-box-plane-up.sh --warm
bash ops/shinrai-box-plane-up.sh --status
```

## Other flags

```bash
bash ops/shinrai-laptop-plane-up.sh --stop        # stop everything (docker + FE included); leaves the server running
bash ops/shinrai-laptop-plane-up.sh --no-remote   # server/tunnel already up — laptop side only
bash ops/shinrai-laptop-plane-up.sh --rebuild     # rebuild the Factory docker image from the working tree
                                                   #   (needed after editing kernel/ · vision/ · api/ — the
                                                   #   Dockerfile COPYs code in at build time, it is not mounted live)
bash ops/shinrai-laptop-plane-up.sh --no-docker --no-fe
```

## After a reboot — nothing to do

A logon task, **`SHINRAI stack (logon)`**, restores the stack by itself. It runs `ops/shinrai-boot.ps1`, a thin
wrapper around the one command above. On every logon it:

1. waits for Docker Desktop **only if something is starting it** (a logon task fires long before the engine
   accepts connections). Whether Docker starts at sign-in is your setting, not the task's: if nothing starts it,
   the task does not wait, Corporate and Education come up anyway, and the Factory stack is skipped until Docker
   runs (each retry checks again). Install with `-StartDocker` to have the task launch Docker Desktop itself;
2. runs `ops/shinrai-laptop-plane-up.sh` and **runs it again until the plane is complete** (every row `UP`).
   The VPN to the server is usually not up when the desktop appears, and the command is idempotent, so retrying
   is safe. Once the server is up, retries skip it (`--no-remote`). An attempt that overruns its 30 minutes (a
   laptop that slept mid-attempt) is stopped and retried; the servers it already started keep running. It tries
   for about an hour, then stops and says why;
3. runs `ops/shinrai-verify.ps1`, which checks what a port scan cannot: the brain on `:8210` is the real GBrain
   and not a stale container, a login with credentials that cannot exist is refused with a clean `401` (a `500`
   there means Core's database module is broken even though `/health` is green), and retrieval returns real chunks;
4. backs up the blob store and catalog (`ops/shinrai-backup-data.ps1`) to `%USERPROFILE%\.shinrai\backups`
   (newest 10 kept; each archive is read back before it counts).

Everything is written to **`%USERPROFILE%\.shinrai\stack\boot.log`**. Read that first if the app looks wrong after
a restart; the latest verification is in `verify-latest.log` beside it.

**After a change to the page (frontend):** `bash ops/shinrai-fe-build-on-box.sh` builds it on the GPU box and swaps the
result in (the laptop only serves it; the previous build is kept at `%USERPROFILE%\.shinrai\stack\next-previous`,
`--restore` puts it back). Tests run there too: `bash ops/shinrai-box-tests.sh sync`, then `run '<command>'`.

The task fires twice: at logon and again five minutes later. The second run is the retry for a first run that was
killed before it could start (2026-11-25: with memory at its limit, PowerShell died at logon before writing a line and
the stack stayed down for five hours). It is dropped while the first run is still going, and it ends at once when the
first one already brought the plane up for this boot (a marker, `boot-done-<boot time>.marker`, beside the log).
`-RunNow` clears that marker, so a run by hand always runs.

Uploads cut off by the restart need nothing either. Core runs again every document still `processing` and every
recording still `transcribing` from its stored original, a few seconds after it starts (waiting for the ingest
sidecar and the transcriber to answer first). One that cannot run again is marked failed with the reason, so
nothing spins for ever. Details: `docs/pipelines/ingest.md`, "After a restart".

```powershell
# once (and to change the server): saves the GPU box, because a logon task has no command line to carry it
powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Install -ModelHost saveenas@192.168.30.206
# the same, but the task also launches Docker Desktop when it is not running
powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Install -StartDocker

powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Status    # task, Docker mode, saved box, last log lines
powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -RunNow    # a real run, same as a logon
powershell -ExecutionPolicy Bypass -File ops/shinrai-autostart.ps1 -Uninstall
```

Limits worth knowing:

- It runs when **you** log on, not at power-on: the tunnel needs your SSH key and the servers are user processes.
- The data backup is **local only**. No off-machine copy is configured; where a copy of personal documents should
  go is the operator's decision.
- It uses Git for Windows' own `bash.exe` (the installer checks it exists), never the WSL `bash.exe` that sits
  on `PATH`.
- Do not pipe the wrapper's output (`... | tee`, `... | Out-File`): the servers it starts inherit that pipe and
  your command will not return until they exit. Run it by hand with no pipe; the log file is the record.

## What's actually running where (port map)

| Port | Service | Where it really runs |
|---|---|---|
| 8910 | genius (chat/vision role) | tunnelled from the server's Qwen3.5-9B-vision `:8009` |
| 8004 | fast lane (Gemma 4 E4B) — Core's per-turn planning (the conductor) and utility calls such as email triage, summaries, suggestions | tunnelled from the server's `:8004` |
| 8220 / 8221 | embed / rerank | tunnelled from the server's bge-m3 / bge-reranker-v2-m3 |
| 8829 | OCR (PaddleOCR japan,en) | tunnelled from the server; local Windows-host fallback if the server's is down |
| 8210 | GBrain (search + the index) | local, this laptop — it is the data |
| 8219 | document parsing (ingest) | tunnelled from the server's `:8209` |
| 8211 | speech-to-text (ASR, CPU int8) | tunnelled from the server's `:8211` (since 2026-11-08) |
| 8801 / 8802 / 8805 | Hermes corporate / education / factory | tunnelled from the server (`ops/shinrai-box-runtimes.sh`), stateless, homes in RAM |
| 8811 | Shinrai Harness gateway — the Corporate assistant's runtime when Core's Corporate URL names it (`docs/HARNESS-RUNTIME.md`) | tunnelled from the server (`ops/shinrai-box-harness-runtime.sh`), stateless, home in RAM |
| 8815 | Shinrai Harness gateway for Factory — the Factory assistant's runtime when Core's Factory URL names it | tunnelled from the server (`ops/shinrai-box-harness-runtime.sh ... up factory`), stateless, home in RAM |
| 3011 → server 13011 | Core's runtime read channel (`/internal/read` only) | this laptop; reverse-forwarded to the server's loopback |
| 3001 / 3137 | Core BE / Core FE | local, this laptop |
| 8420 / 8421 / 8422 | Factory API / render / compile | tunnelled from the server's containers (`ops/shinrai-factory-on-box.sh`; `SHINRAI_FACTORY_ON_BOX=0` for the old local docker) |

🔑 **The "genius" is currently Qwen3.5-9B-vision, not Gemma 4 26B-A4B.** The server's two GPUs
(8 GB + 12 GB) can't hold the 26B-A4B QAT genius that a larger host used to serve. Until a
large-VRAM host is back in the loop, Corporate/Education chat and Factory's VLM all run on the
smaller Qwen3.5-9B model through this one tunnel port. `AGENTS.md`/`CLAUDE.md` still describe the
26B-A4B single-genius doctrine as the long-term intent — this is the live interim state, not a
reversal of that.

The server is a private machine — keep it out of anything public. A Docker Desktop restart (on
either machine) can drop an in-flight Factory job even with `restart: unless-stopped` — see memory.

---

Superseded H200/WS three-step flow (pre-2026-09, account expired, do not use):
[`SHINRAI-ONE-COMMAND-RETIRED-H200.md`](SHINRAI-ONE-COMMAND-RETIRED-H200.md).
