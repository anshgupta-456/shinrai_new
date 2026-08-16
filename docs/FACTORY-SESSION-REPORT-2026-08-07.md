# Factory stack on a remote GPU — session report

> **Date:** 2026-08-07 · **Branch:** `feat/preset-ui-port` · **Subject:** SHINRAI Factory
> drawing→CAD pipeline running locally on Windows against the departmental H200
> (`hcd-dept-h200`, 192.168.2.69) over an SSH tunnel.

| | |
|---|---|
| Local stack | **All down** (see §1) |
| GPU host | **Unreachable** from this network |
| Defects found | **2 real** — 1 fixed in code, 1 patched at runtime only |
| GPU quota left | **29.8 h** of 90 / week |

---

## 1. Bottom line

The pipeline works. The environment keeps moving.

Every stage of the Factory path was verified end to end in a real browser: upload a
scanned PDF → clarify panel → click **Generate design** → `ready` job, verify score
**1.0**, all five artifacts (OpenSCAD, STL, STEP, DXF, preview). That run completed in
**15 seconds** against `gemma3:12b` on the H200.

Getting there required fixing two defects that had nothing to do with the models. Both
were invisible to command-line testing and only appeared in a browser — which is why the
first several diagnostic passes came back clean.

### Current state, as of this report

Everything is down. This machine's IP moved from `10.86.77.189` to `192.168.0.158` — a
different network — and the GPU box at `192.168.2.69` is not reachable from it (`ping`
and `tcp/22` both fail). The SSH tunnel process is gone, Docker Desktop has stopped, and
the three host services exited with it. Nothing is broken; the environment simply moved.

---

## 2. Topology

The split is unusual and worth holding in your head: the entire product runs locally on
Windows, but the only multimodal model lives on a shared departmental GPU reached through
a single forwarded port. **Every Factory vision call crosses that tunnel.**

```mermaid
flowchart LR
  subgraph L["This Windows box"]
    FE["core-fe :3137"]
    BE["core-be :3001"]
    FA["factory-api :8420"]
    IN["ingest :8209 + ocr :8829"]
    RN["render :8421"]
    CP["compile :8422"]
  end
  subgraph T["SSH tunnel"]
    TU["-L 11434:localhost:11434"]
  end
  subgraph H["hcd-dept-h200 (192.168.2.69)"]
    OL["ollama :11434<br/>gemma3:12b"]
    G26["llama-server :8082<br/>gemma-4-26B (no mmproj)"]
    EM["embed :8080 / rerank :8081"]
    UO["Unlimited-OCR :9010"]
  end
  FE --> BE --> FA
  FA --> IN & RN & CP
  FA --> TU --> OL
```

### Browser calls bypass the Next proxy

Most of the app reaches core-be through the Next.js rewrite, but `factoryApiUrl()`
deliberately targets `agentApiBase()` directly, because sketch polling can run for
minutes and the proxy drops long connections. That makes every Factory call
**cross-origin** — `localhost:3137` → `127.0.0.1:3001` — which is precisely why defect A
exists and why `curl` never caught it.

---

## 3. Defects found

### Defect A — CORS preflight blocks "Generate design" · FIXED IN CODE

| | |
|---|---|
| **Symptom** | Clicking **Generate design** immediately shows "Factory CAD service is unavailable or reconnecting." |
| **Scope** | Any cross-origin browser session — **including production**, where the FE at `shinrai.shristyverse.com` calls `shinrai-api.shristyverse.com`. |
| **Files** | `BE/src/app.ts` (fix) · `frontend/src/lib/coreClient.ts:937` (caller) |

**Mechanism.** `updateFactoryJobIr()` — the function behind the Generate button — sends an
`X-Idempotency-Key` header on `PATCH /agent/factory/jobs/:id/ir`. The BE's CORS middleware
advertised only three allowed headers. The browser's preflight therefore failed and the
actual PATCH *never left the browser*, surfacing as `net::ERR_FAILED`. The FE's
`factoryUserError()` maps any network-class failure to the "service unavailable" string,
so a pure CORS misconfiguration reads to the operator as a dead backend.

**Evidence.**

```
$ curl -X OPTIONS .../agent/factory/jobs/abc/ir \
    -H 'Access-Control-Request-Headers: ...,x-idempotency-key'

before:  Access-Control-Allow-Headers: Content-Type, Authorization, x-shinrai-product
after:   Access-Control-Allow-Headers: Content-Type, Authorization, x-shinrai-product, x-idempotency-key
```

**Fix applied.**

```diff
+// Sketch clarify round-trip (PATCH /factory/jobs/:id/ir) sends this; omitting it
+// from the preflight allow-list blocks "Generate design" cross-origin.
+const IDEMPOTENCY_HEADER = "x-idempotency-key";

-    `Content-Type, Authorization, ${PRODUCT_HEADER}`,
+    `Content-Type, Authorization, ${PRODUCT_HEADER}, ${IDEMPOTENCY_HEADER}`,
```

**Verification.** Driven in headless Chromium: upload PDF → clarify → Generate design.
`PATCH …/ir` returned **202** where it previously produced `NETFAIL`; job reached `ready`
at verify 1.0 with zero `[factory-proxy]` errors in the BE log.

> ⚠ **Not yet committed.** The change sits uncommitted in your working tree on
> `feat/preset-ui-port`, alongside your own in-progress edits to the same file (the
> `actionsRouter` import and mount are yours, not mine). BE typecheck and tests have not
> been run.

---

### Defect B — keep-alive socket race kills the job poll · RUNTIME PATCH ONLY

| | |
|---|---|
| **Symptom** | A sketch job polls normally for a minute or two, then fails with the same "service unavailable" banner. Intermittent. |
| **Scope** | Any long-running job. More likely the longer the pipeline stage. |
| **Files** | factory-api launch flags · `BE/src/routes/factory.ts` · `coreClient.ts:826-853` |

**Mechanism.** The FE polls the job every **2 seconds**. Node's `undici` keeps the
core-be→factory socket pooled between polls. Uvicorn's default `--timeout-keep-alive` is
**5 seconds**, and while the pipeline blocks on a long stage the server closes that pooled
connection. The next poll reuses a socket the server has already dropped, core-be catches
the error and returns `502 {"error":"factory_failed"}`, and the FE treats a 502 as
terminal — it retries network errors eight times but gives an upstream 502 no retry at
all, so one unlucky socket ends the whole run.

**Evidence.**

```
[factory-proxy] TypeError: fetch failed
  [cause]: SocketError: other side closed
  socket: { remoteAddress: '127.0.0.1', remotePort: 8420,
            bytesWritten: 19032, bytesRead: 24576 }
```

**Patch applied.**

```
uv run uvicorn main:app --host 127.0.0.1 --port 8420 --timeout-keep-alive 300
```

This lives only in the launcher script, not in the repo. Restart the Factory API any other
way and the race returns.

**Durable fixes worth making.**

- Bake `--timeout-keep-alive` into the Factory API Dockerfile and any launcher.
- Make `waitForFactoryJob` treat a `502 factory_failed` as transient, reusing the retry
  budget it already has for network errors. A single upstream blip should not discard a
  job that is still running.

---

## 4. Also found — environment gaps, not application bugs

| Finding | Effect | Status |
|---|---|---|
| **Ingest sidecar not running.** Only its `ocr-server` companion on `:8829` was up; `:8209` had nothing. | Every PDF upload logged `ingest_failed`, and the source-preview path returned `502 source_preview_failed` — same banner. PNG uploads were unaffected, which masked it. | Started |
| **`mk-home.sh` argument contract broke its callers.** Hardened to 5 positional args + secret FDs 3/4/5; every caller still passes 8–9 positional args. | `ws-product-deploy.sh`, `ws-runtime-resync.sh` and `ws-runtime-bind-all-fix.sh` all die at runtime-home provisioning. On Windows the path validation calls `os.getuid()`, so homes cannot be created here at all. | Documented |
| **`D:\models` absent.** | The local CPU llm-stack in `deploy/llm-stack/docker-compose.yml` cannot serve — all three llama.cpp containers would start and immediately fail. Irrelevant while using the remote GPU. | Noted |
| **Email returns 502** (`/agent/inbox/threads`). | IMAP/Gmail is not configured on this machine. Unrelated to Factory; visible in the browser console on every page load. | Out of scope |
| **Factory Assistant returns 503.** | No hermes runtime on `:8805`, and one cannot be provisioned on Windows on this branch (see `mk-home.sh` above). Sketch → CAD is unaffected. | Out of scope |

---

## 5. How the diagnosis went — including the two turns I got wrong

You reported the same error message three times while every command-line test I ran
passed. That gap was the whole problem: the failing calls only fail in a browser. Two of
my intermediate conclusions were wrong and are worth recording so they don't get repeated.

1. **Claimed core-be was corrupting uploads.** I measured a stored image 201 bytes larger
   than the original and not a valid PNG, and called it a BE bug. It was my test: the route
   takes **raw bytes** with the filename in `?filename=`, and I sent multipart, so the BE
   stored the MIME envelope. The FE↔BE contract was correct all along.

2. **Chased a "FAILED" string that wasn't an error.** My browser script flagged the word
   *FAILED* on the page after a sample run. The regex had matched a status label in the
   corpus review table. The job it referred to was `ready` at verify 1.0.

3. **What actually resolved it.** Two changes in method. First, capturing core-be's stdout
   to a log file so upstream failures were readable instead of inferred. Second, driving the
   real flow in headless Chromium with request/response interception — which produced the
   502 keep-alive evidence, and then, once you named the exact action, the
   `net::ERR_FAILED` on the PATCH that exposed the CORS defect.

**Takeaway:** for anything the browser does that `curl` cannot replicate — preflights,
pooled connections, long polls — reach for the browser harness early rather than after
several rounds of shell testing. Playwright is already a devDependency of the frontend.

---

## 6. Verification record

### Pipeline runs

| Input | Route | Outcome | Verify | Time |
|---|---|---|---|---|
| `ja_plate_t10` (sample) | BE proxy | ready | 1.0 | ~5 s |
| `vlm_test.png` | BE proxy | needs_clarify · `dimension_mismatch` | 0.65 | 20 s |
| `054-…-DUY.pdf` | BE proxy | needs_clarify · `hole_position` | 0.90 | 35 s |
| `054-…-DUY.pdf` | Browser, Generate | ready | 0.90 | — |
| `054-…-DUY.pdf` | Browser, Generate | ready | 1.00 | 15 s |

> **Read this correctly.** `needs_clarify` is **not** a failure. Both real drawings
> returned it with zero errors — that is the operator-confirmation loop working as
> designed. Only the curated `ja_plate_t10` fixture goes straight to `ready` unaided.
> Expect clarify to be the common outcome on real scans.

### Artifacts from the final run

```
scad     419 bytes      stl      684 bytes      step  15,583 bytes
dxf      320 bytes      preview  6,309 bytes
```

A 15 KB STEP file means the CadQuery/OCCT B-Rep path is producing real solid geometry, not
a stub.

### Model plane

One measurement nearly misled me: the first timed generation read **23.5 tok/s**, which
looks exactly like the silent CPU-fallback trap documented in
`docs/evaluation/ai-test-run.md`. It was a cold 9.4 GB model load. Hot, the same request
runs at **78.2 tok/s**, and `ollama ps` reports `100% GPU` at 131,072 context. Genuinely on
the H200.

---

## 7. The GPU box has changed

Partway through the session, `hcd-dept-h200` picked up what looks like the real SHINRAI
model plane, running natively under the `gpurun` broker rather than in containers:

| Service | Port | Note |
|---|---|---|
| gemma-4-26B-A4B-it Q4_0 | 8082 | 131k ctx, `--jinja --reasoning-format deepseek`. **No `--mmproj`** — text-only. |
| bge-m3 embed | 8080 | Would let GBrain do real retrieval if tunnelled. |
| bge-reranker-v2-m3 | 8081 | |
| Unlimited-OCR | 9010 | Doc→Markdown lane. |
| Spark runtime | UDS | `projects/spark`, engine mode remote. |
| ollama (`gemma3:12b`) | 11434 | What Factory actually uses. Multimodal. |

The 26B is the better brain, but it was launched without a projector, so it cannot read a
drawing. That is the only reason Factory stays pointed at `gemma3:12b` through Ollama.
Available Ollama tags: `gemma3:12b` (8.1 GB), `gemma4-26b-q4` (14.6 GB), `qwen2.5vl:7b`
(6.0 GB).

> ⚠ **Quota is draining faster than the work justifies.** Your weekly allowance went from
> **51.7** to **29.8** GPU-hours during this session. The broker preempts Ollama repeatedly
> (`killed by owner … job was preempted`), and each restart claims a fresh *guaranteed*
> allocation that keeps billing while idle. You were last holding **three** concurrent jobs
> — 2857, 2858 and 2859 — and at least some are likely leftovers from earlier restarts.
>
> ```bash
> ssh anshgupta456ansh@192.168.2.69 'gpurun --status'
> ssh anshgupta456ansh@192.168.2.69 'gpurun --kill <job_id>'
> ```

---

## 8. The recurring outage — five restart cycles, two distinct causes

### Cause 1 — GPU preemption

`gpurun` is a shared broker with preemption rights. When the owner reclaims the GPU, Ollama
receives SIGTERM and the port simply stops answering. From this side it looks identical to
a broken tunnel: `curl: (56) Recv failure: Connection was reset`. The distinguishing test
is whether the remote loopback is listening.

### Cause 2 — this machine changing networks

Twice today the laptop moved subnets — `10.86.77.189`, now `192.168.0.158` — and
`192.168.2.69` is only routable from some of them. That kills the tunnel outright; when the
machine also sleeps, Docker Desktop and the three host services go with it. This is the
current state.

### Telling them apart in one command

```bash
# reset on :11434 but SSH works      -> GPU job preempted, restart ollama
# SSH itself times out               -> wrong network / host down, nothing to do here
ssh anshgupta456ansh@192.168.2.69 'ss -tln | grep 11434 || echo NOT-LISTENING'
```

---

## 9. Restarting it

Once you are back on a network that can reach `192.168.2.69`:

```bash
# 1. tunnel
ssh -L 11434:localhost:11434 anshgupta456ansh@192.168.2.69

# 2. model, only if :11434 resets
ssh anshgupta456ansh@192.168.2.69 'gpurun --status'
ssh anshgupta456ansh@192.168.2.69 \
  'setsid nohup gpurun ~/ollama/bin/ollama serve >> ~/ollama-gpurun.log 2>&1 </dev/null &'

# 3. docker sidecars (Docker Desktop must be running)
docker start shinrai-factory-render factory-compile-run
docker compose -f projects\shinrai\ingest\docker-compose.yml up -d

# 4. host services — factory-api :8420, core-be :3001, core-fe :3137
powershell -File <scratchpad>\start-all.ps1
```

Then <http://127.0.0.1:3137/login>, sign in as `user@shinrai.shristyverse.com` /
`password123`, and hard-reload if the tab predates the restart.

### Where the logs are

```
C:\Users\akaks\.shinrai\logs\core-be.log       # [factory-proxy] lines name upstream failures
C:\Users\akaks\.shinrai\logs\factory-api.log
```

These were added during this session specifically so the next failure is readable rather
than inferred. Note the files are UTF-16 (PowerShell `Tee-Object`), so `grep` needs a
decode step.

---

## 10. Delivered this session

| Item | Location | State |
|---|---|---|
| **Startup runbook** — four start paths (local full stack, per-service, SSH server, local-code/remote-GPU), port map, verification checklist, failure→fix table | `docs/RUNBOOK-STARTUP.md` | Untracked |
| **Same runbook as .docx** — headings, tables and code blocks preserved; upload to Drive and open with Google Docs | `docs/RUNBOOK-STARTUP.docx` | Untracked |
| **This report** | `docs/FACTORY-SESSION-REPORT-2026-08-07.md` | Untracked |
| **CORS fix** | `BE/src/app.ts` | Uncommitted |
| **Launcher + browser harnesses** — `start-all.ps1`, `repro-generate.mjs`, `repro-upload.mjs`, `md2docx.py` | scratchpad only | Not in repo |

The runbook page is reachable in the MkDocs site at `/RUNBOOK-STARTUP/` and is searchable,
but it does not appear in the sidebar: `mkdocs.yml` excludes all docs-root markdown from
the curated nav. `mkdocs build` produces zero warnings for it; the 33 that remain are
pre-existing broken anchors in the `implementation/spark-*` pages.

---

## 11. Recommended next steps

1. **Commit the CORS fix** after running `npm run typecheck && npm test` in `BE/`. Generate
   design is broken cross-origin without it, production included, so this should not sit in
   a working tree.
2. **Bake the keep-alive flag** into the Factory API Dockerfile and launcher, and make the
   FE poll retry an upstream 502. Together these remove the intermittent mid-job failure
   permanently.
3. **Commit a real launcher** as `ops/start-factory-remote-gpu.ps1`, with a
   `gpurun --status` preflight and the model restart built in. Five manual bring-ups in one
   session is the argument for it.
4. **Reclaim the stale GPU jobs** before the weekly quota runs out.
5. **Fix the `mk-home.sh` callers** to pass secrets on FDs 3/4/5. Until then
   `ws-product-deploy.sh` cannot complete a deploy on the workstation either — this is not a
   Windows-only problem.
6. **Optional:** tunnel `:8080` and `:8081` to give GBrain real embeddings and reranking,
   and route core-be's text calls to the 26B on `:8082` while Factory vision stays on
   Ollama.

---

*Prepared from live measurements taken on this machine and `hcd-dept-h200` during the
session. Every status, timing and byte count above was observed, not estimated; where
something was inferred rather than measured it is labelled as such.*
