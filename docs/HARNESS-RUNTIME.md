# Corporate and Factory on Shinrai Harness

Since 2026-11-15 the Corporate Assistant's agent runtime is **Shinrai Harness** (the separate `SHINRAI-HARNESS`
repository) instead of Hermes, and since 2026-11-27 the Factory Assistant's too (see "Factory" below). Education still
runs on Hermes. Core's code did not change: the harness serves the same HTTP contract Core already used, so the switch is
one line per product in `projects/shinrai/BE/.env`.

## Start everything

Double-click **`SHINRAI-START.cmd`** in the repo root (or run it from a terminal):

```
SHINRAI-START.cmd            start the GPU box's model plane and runtimes, the tunnel, and the laptop side
SHINRAI-START.cmd status     one table of every port
SHINRAI-START.cmd stop       stop the laptop side (the GPU box is left running)
```

It runs the one command, `ops/shinrai-laptop-plane-up.sh`, and shows its progress. A port that already answers is
left alone, so running it again is the fix for a half-started stack. The logon task (`ops/shinrai-autostart.ps1
-Install`) runs the same command unattended after a reboot, with retries until the VPN is up.

## The switch (one setting)

```
SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8811   # harness
SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8801   # Hermes (roll back)
```

The key (`SHINRAI_AGENT_RUNTIME_KEY_CORPORATE`) is the same for both. After editing the line, restart Core and run
`SHINRAI-START.cmd`. The one command reads that URL: when it names `:8811` it starts the gateway on the box, adds
`-L 8811` to the tunnel and lists `8811 harness-corp` in the plane table. Hermes Corporate keeps running on `:8801`
either way, so rolling back needs only the line and a Core restart.

## Factory

Factory has its own gateway process: same code, its own port, key and RAM home, and Factory's own tools.

```
SHINRAI_AGENT_RUNTIME_URL_FACTORY=http://127.0.0.1:8815   # harness
SHINRAI_AGENT_RUNTIME_URL_FACTORY=http://127.0.0.1:8805   # Hermes (roll back)
```

The key is Core's `SHINRAI_AGENT_RUNTIME_KEY_FACTORY` (never Corporate's). When the URL names `:8815` the one command
starts `ops/shinrai-box-harness-runtime.sh ... up factory` on the box (`SHINRAI_GATEWAY_PRODUCT=factory`, home in
`/run/user/<uid>/shinrai-harness-factory`), adds `-L 8815` to the tunnel and lists `8815 harness-fact`. Hermes Factory
keeps running on `:8805` for rollback.

| | Corporate (`:8811`) | Factory (`:8815`) |
|---|---|---|
| Read tools | mail, calendar, files, Brain | mail, files, Brain (no calendar) |
| Write tools (drafts for approval) | reply, new mail, calendar create/update, minutes, task create/update, vault | reply, new mail, vault |
| `clarify`, `agent_handover` | yes (handover to any page) | yes (handover to assistant, inbox, files, brain) |
| Data every read comes from | Corporate's database and Brain | Factory's database (`.dev-data/factory/shinrai.db`) and Brain |

The product is the gateway's, set at start; a run cannot change it. Core's read channel opens the store of the product in
the read's header, so a Factory gateway reads Factory's mail, files and Brain and nothing else. The gateway's `/health`
names its product, and the box script counts a gateway as up only when it serves the product asked for. Calendar,
Meetings and Projects stay Corporate's (the user's decision, 2026-11-27): Factory's pages do not show them and its
Assistant is not given those tools. Factory's mail and its document attachments reach Factory's own Brain
(`emailIngestEnabled`); a picture attached to Factory mail is left to the drawing intake, which labels the thread for
Cases (`attachmentForBrain`). Factory's backlog is indexed 100 threads a tick, not all at once, because its mailbox is the
same Gmail account Corporate's index already holds and a full-speed backlog would hold the box's embedder for half an
hour under every Corporate search.

Checked 2026-11-27, all on the box: gateway suite 56 pass (Factory's tool set, its reads and drafts naming `factory`,
an unserved product refused, a Factory gateway end to end with a model that asks for a calendar tool and gets no draft),
9 of 9 gateway mutants red; bring-up 33 pass (one runs the real box script against a stand-in gateway that names the
wrong product), Core `npm test` green (unit 2,980), Hermes home tests 14; 16 of 16 Core / ops / Hermes mutants red.
Live through the Factory pages: a Factory file answered with sources, `email_list` returned Factory's own newest threads,
an `email_send_new_draft` card landed in Factory's queue only (rejected, nothing sent), a `clarify` card was answered,
the context meter and token lines showed, the Trajectory tab drew the runs; Factory could not find a Corporate-only
file and Corporate could not find a Factory-only one, while each found its own.

## How a turn runs

```
Core (laptop :3001)  --POST /v1/runs + SSE-->  tunnel :8811  -->  harness gateway (box 127.0.0.1:8811)
                                                                     |  one fresh in-memory agent per run
                                                                     |--> model  (box 127.0.0.1:8009, qwen35-9b-vision)
Core read listener (laptop :3011)  <--reverse forward box :13011--  read tools (mail, calendar, files, brain)
```

- Core sends the message, its own instructions (persona, grounding excerpts) and the conversation. The gateway makes
  the instructions, plus one line with the current date and time, the agent's **whole** system prompt and replays the
  conversation as real turns.
- **Read tools** (`email_list`, `email_search`, `email_read`, `calendar_list`, `calendar_propose`, `files_list`,
  `file_read`, `brain_search`) call Core's `/internal/read` router with the service key and the run's tenant.
  Everything that comes back is fenced as untrusted third-party text.
- **Write tools** (`email_send_reply_draft`, `email_send_new_draft`, `calendar_create_event`,
  `calendar_update_event`, `meeting_minutes_writeback`, `task_create`, `task_update`, `vault_put`) are mint-only:
  they return an unsigned action intent. Core signs it and puts it in the approval queue. Nothing is sent, booked or
  saved by the gateway; approval still happens only through `/agent/approve`.
- **`clarify`** asks the user one question mid-run; the Assistant page shows it with answer buttons.
  **`agent_handover`** passes the ask to another page's agent.
- The tenant comes from Core's request (`user_id`), never from the model. A run with no tenant cannot mint or read.

## The context meter and the token line

The model has a fixed working memory (32,768 tokens on this box). Two things in the Assistant page show how
much of it a conversation uses — the harness's composer meter, in SHINRAI's colours:

- **A ring beside the send button.** It fills as the conversation fills the model's window, turns amber from
  70 % and red from 90 %. Click it for the figures: percent used, tokens used of the window, the last answer's
  tokens, the model steps the run took, and — only when it happened — how many earlier exchanges were left out
  to fit and how many long tool results were shortened.
- **A token line under each answer**, next to the thinking time: `23.2K tokens in · 71 out · 2 model steps`.
  "Tokens in" is everything the model read over the run's steps, so it can exceed the context reading.

How the numbers travel: the gateway reports them on `run.completed` (`usage`, `context`) → Core checks every field
(`BE/src/lib/runStats.ts`; a malformed report is dropped, never allowed to break the closing frame) and passes them
on the existing `run_finished` frame → the page shows them (`frontend/src/lib/runStats.ts`,
`components/chat/ContextMeter.tsx`). Core also stores them with the answer's turn (`chat_turns.run_stats`, an
additive column), so a reloaded chat keeps its meter and token lines. A runtime that reports nothing (Hermes for
Education and Factory) shows nothing — no meter, no line.

What it showed on first use: a one-line question already uses about 11–13.5K tokens (35–41 % of the window)
before the conversation adds anything — Core's instructions, grounding excerpts and the tool list.

## The Trajectory tab

The Assistant page has two tabs over a conversation: **Chat** and **Trajectory**. Trajectory is the harness's view
of the same name, drawn in SHINRAI's style on SHINRAI's own runs — so it covers mail, calendar, files and Brain
turns, behind Core's login like everything else on the page.

- **Three lanes on top**, one block per turn: *Reading* (the model reading its prompt before its first word),
  *Writing* (the model producing its step), *Tools* (tool calls; a failed one is red). With **Duration** on, each
  turn is as wide as it took. Click a bar to jump to its row.
- **One row per step underneath**, grouped by turn: your message, the context the run was given (memories,
  passages from your files), each model step with what it wrote (or "(tool call only)"), each tool call with the
  runtime's preview of its arguments and how long it took, approval drafts and questions (with a link back to
  Chat, where their cards are), handovers, notices, errors, and the citation check. A search box filters rows.
- A line of totals: turns, model steps, tool calls, and the time spent reading, writing and in tools.

Where the rows come from: `projects/shinrai/shared/trajectory.ts`, one pure function over the frames Core
already emits for a run. It runs twice on the same frames — in the page as they arrive (`turnReducer.ts`, at the
time Core stamped on each frame), and in Core (`agentRuntime.ts`, a second tap beside the run journal), which
stores the result with the answer (`chat_turns.trajectory`, an additive column, re-checked when read). So a
reloaded conversation shows the rows the live one showed. It needs nothing from the runtime: Education and Factory
chats on Hermes get the tab too.

What it keeps is deliberately small: up to 120 rows per run, 360 characters of what the model wrote in a step, a
tool's name and argument preview. Reasoning text and tool results are not kept in it. Three things it cannot show:
per-step token counts (the runtime reports tokens for the whole run only); the system prompt (the harness view
lists it; Core's instructions are not sent to the page); and answers given before this was added (2026-11-16),
which show their text with "steps were not recorded". A model step that wrote nothing is inferred from the time before a tool call
(250 ms or more), since the runtime marks no step boundaries.

## Scanned pages: the model sees the picture

When a question retrieves pages of a scanned document, Core attaches the pictures of those pages to the run
(`BE/src/lib/ocrPageVision.ts`: the retrieved pages of the top-ranked scans, at most 6; JPEG, longest edge 1024, at
most 350 KB each), each after a line naming its source and page. The model then reads what OCR could not put into
text: a chart, a stamp, a diagram, handwriting.

The gateway passes them on in place. The harness hands pictures to a model through its attachment service, and the
shipped one writes files — which this runtime must not do. So the gateway brings its own
(`gateway/src/attachments.ts`, `MemoryAttachments`): a picture lives in memory while a run holds it and is dropped
when the run ends; nothing reaches the server's disk and nothing about it is logged. It checks the picture's header
(type, size) and leaves decoding to the model server. Pictures are counted against the model's window when the
conversation is fitted.

Whether the model reads images is asked of the model server at start (`/props`, like the context window): the start
line says `page pictures 6`, or `0` for a text-only model, in which case pictures are left out and the model is told.

Measured 2026-11-17 on a one-page test scan whose heading OCR reads and whose shapes are described nowhere in its
text ("what marks are drawn on the page?"):

| | Answer | Tokens in |
|---|---|---|
| Before | "…only mentions that marks are drawn below… I would need to view the actual image" | 10,445 |
| After | "A red triangle · A blue circle · Three green horizontal bars" (all three correct) | 11,287 |

One page cost about 840 tokens. A question that pulled several pages of a real brochure used 12,319 tokens in
(38 % of the window).

## Times: the model is given local time, not asked to compute it

Core stores every time in UTC (`2026-11-18T21:00:00Z`). Until 2026-11-17 the read tools passed that through, and the
model converted it itself — wrongly, and differently each run: one meeting was reported as "09:30 UTC" and then as
"18:30 IST" (it is 02:30 on the 19th in India; the Meetings page had it right).

The read tools now write each time in the user's zone, with the offset in the value: `2026-11-19T02:30+05:30`
(`gateway/src/tools.ts`, `localIso`), and `calendar_list` adds the weekday of that local date. The UTC value is not sent
beside it, because the model could still pick it. This covers `calendar_list`, `email_list`, `email_search` and
`email_read`. The zone is the one the run's clock line uses: Core's `SHINRAI_DEFAULT_TZ` when set, otherwise the
server's own zone. A bare date (an all-day event) and a time that carries no offset are left as they are, since
moving them would be a guess.

Since 2026-11-25 every message from `email_search` and `email_read` also carries `sent`, and every thread from
`email_list` carries `last_message`: the local day and how many calendar days before today that was
(`Sunday, 22 Nov 2026 — 3 days before today`, `sentDay`), counted in the same zone. Each of those results also says that
"today" or "tomorrow" inside a message is relative to the day it was sent. Without it, a project answer called the
tndrr interview of Sunday 22 November "Today" three days later, because the mail said "your interview today". Core
does the same for the email excerpts it grounds a turn with (`BE/src/lib/relativeDates.ts`), and goes further there:
the excerpt block opens with today's date, and each "today" / "tomorrow" / 本日 / 明日 in an excerpt is followed by the
day it meant (`today [= Sunday, 22 Nov]`). Measured live: the model then always has the right date, but in 2 of 3 runs
the Qwen3.5-9B still answered that a 22 November interview "is today" on 25 November. Correct inputs alone do not fix it.

Hermes (the rollback runtime, and Education's and Factory's) follows the same rules since 2026-11-26
(`agents/shinrai_read/tools/_time.py`): local ISO times with the weekday, each mail's `sent` age and the same note. Its
zone is `SHINRAI_TIME_ZONE`, which the bring-up passes from Core's `SHINRAI_DEFAULT_TZ` exactly as it does for the
gateway, otherwise the box's own zone, so both runtimes tell the model one clock.

So Core checks the answer (`BE/src/lib/dateClaims.ts`, for every runtime): a "today" / "tomorrow" / "yesterday" that
an explicit date in the answer contradicts, or an asserted "today" where a cited source's own "today" meant another
day, gets one **Date check** line under the answer, carried in the final `message` frame and stored with the turn. The
answer text is never changed, and quoted, negated or self-consistent uses are left alone.

The gateway's test suite runs its gateway in `Asia/Tokyo` on purpose: the laptop and the server are both in India, and
with the configured zone equal to the machine's own, a zone that was never passed to the tools would still pass.

## What the harness adds, and what is deliberately off

| Harness capability | State | Why |
|---|---|---|
| Agent loop, tools, session, system-prompt assembly | on | the runtime itself |
| Model retry (`llm-retry`) | on | a transient model error is retried instead of failing the turn |
| Token meter + tool-result pruner + compaction engine | on | the model has 32,768 tokens; a long thread or file read is shortened to head and tail before the model reads it again. Pruning is tested; the engine's summarising step is mounted (fails soft) but was not triggered in tests |
| Token usage and context use per run | on | reported on `run.completed`; shown as the context meter and the answer's token line (above) |
| Bash, jobs, browser, MCP, code mode | off | they need a shell or the network; a tenant-bound runtime on a shared box must have neither |
| Pictures of scanned pages | on | Core attaches them; the gateway holds them in memory with its own attachment service and the model reads them (section above) |
| The harness's disk attachment store, document analysis, markdown brain, schedules, agent teams | off | they write to disk or need stored sessions; this runtime keeps nothing (SHINRAI's own Brain, ingest and approvals do those jobs on the laptop) |
| Subagents, goals, todo, skills | off | they multiply calls on a single model slot and are not evaluated for this model |
| Harness web UI | not used | it talks to the harness's own host server and session store, which would bypass Core's login, tenant separation, approval queue and citations. The SHINRAI Assistant page is the front end. Harness features are layered into it, drawn from Core's own run data: so far the context meter, the per-answer token line and the Trajectory tab. (For one evening, 2026-11-16, the whole harness web app was also framed as a separate "Harness" page, sandboxed on the box. It was removed the same night at the user's request: it sat beside the Assistant with none of the user's data. Its files are kept, unused, in the git-ignored `salvage/harness-workspace-2026-11-16/`.) |

## Security

- The gateway listens on loopback only and refuses to start on any other address. The Bearer key (64 characters,
  compared in constant time) is the only way in; the laptop reaches the port through the ssh tunnel.
- Core's read URL must be loopback too, so the read channel's service key cannot be sent to another machine.
- A malformed tenant id is refused before any agent exists; at most 8 runs are in flight; a run is cancelled after
  10 minutes; request bodies are capped.
- **Project scope (2026-11-24).** A turn asked from a Corporate project page carries `read_scope` (Core's opaque
  `rs_` + 32 hex id, `BE/src/lib/projects/readScope.ts`); the gateway refuses any other shape (400) and sends it back as
  `x-shinrai-read-scope` on every read, so Core's read channel answers from that project's items only. Core refuses a
  scope it did not issue, an expired one or another namespace's (403) instead of widening the read. Every read tool's
  result in a scoped run carries a `searched` note (this project's items only), so the model says "not in this project"
  rather than "not in your inbox". `calendar_propose` asks for `busy=1`, which returns every event's start and end only,
  so free slots stay correct inside a project, and it offers every slot a free stretch holds (until 2026-11-24 it
  offered only the first hour of each stretch, so an empty day gave one slot). Hermes (the rollback runtime) carries the
  same scope and the same slot arithmetic since 2026-11-24.
- Third-party text (mail, files, search excerpts) is fenced and pre-scanned for injection wording. Content cannot
  close its own fence.
- A page picture is third-party content too, and words inside a picture cannot be fenced or scanned. What bounds it
  is the same as for text: the model can only read with its tools and can only propose actions that wait for your
  approval. Only inline pictures are taken; a link is never fetched.
- Write tools cannot act: they only describe an action. Core verifies tenant, product and kind, signs, and waits for
  the human.

## What stays where

Processing on the box, data on the laptop — the same rule as the other box runtimes.

- No session store is mounted: each run is an in-memory agent, disposed when the run ends.
- The gateway's home, pid and log live in `/run/user/<uid>/shinrai-harness` (tmpfs), recreated at every start. The log
  holds one start-up line; prompts and answers are not logged.
- Keys reach the box on ssh's stdin and exist only in the gateway's environment.
- The code lives at `~/temp_data/shinrai-harness` on the box (source + `node_modules` + build output, no data).

## Files

| File | What it is |
|---|---|
| `SHINRAI-START.cmd`, `ops/shinrai-start.ps1` | The hand-run front door for the one command. |
| `SHINRAI-HARNESS/backend/packages/shinrai/gateway/` | The gateway package (`@shristyverse/snh-shinrai-gateway`): contract, tools, tests, `shinrai-runtime.cordis.yml`. |
| `ops/shinrai-box-harness-runtime.sh` | Box side: `up` / `status` / `stop`. Reads the model's context size from the model server at start. |
| `ops/shinrai-box-harness-deploy.sh` | Laptop side: ship the harness code to the box, install, build, swap in on success. |
| `ops/shinrai-laptop-plane-up.sh` | Starts the gateway and the `:8811` forward when the URL above names `:8811`. |

## Restarting Core or the page by hand

`SHINRAI-START.cmd` starts whatever is missing. Two things to know when restarting a single service:

- **The page is a production build.** A change under `frontend/` shows only after `npx next build` (about five
  minutes) and a page-server restart. Stop the page server first, and keep something listening on `:3137` during
  the build, so a bring-up that runs meanwhile does not start a development server over the half-built output.
- **A relaunch must write to its own fresh log.** Servers started by one launch keep that launch's log file open;
  a second launch that redirects into the same file fails on its first line and never runs, while reporting
  success. Judge a relaunch by a header line in its own log and by the port answering — never by the tail of a
  shared log. (2026-11-16: two relaunches "succeeded" this way and the page stayed down until the next reboot.)

## Updating the harness code

```bash
bash ops/shinrai-box-harness-deploy.sh
```

It builds in `~/temp_data/shinrai-harness.new` and swaps it in only when the build succeeds (the previous build is kept
as `.prev`). The running gateway keeps its loaded code; restart it to pick up the new build:

```bash
ssh saveenas@192.168.30.206 'bash -s -- stop' < ops/shinrai-box-harness-runtime.sh
```

then `SHINRAI-START.cmd`. The box needs Node >= 22.19 (it has 22.23 under `~/.local/share/pi-node`). The laptop's
Node 22.14 can run the gateway's tests but not the bundle step, so the build happens on the box.

## Checks (2026-11-15 / 16)

| Check | Command | Result |
|---|---|---|
| Gateway tests: real agent spine, real local-model adapter, real pruner and compaction engine; fake model and fake Core | in `SHINRAI-HARNESS`: `node node_modules/vitest/vitest.mjs run --config infra/config/vitest.config.ts backend/packages/shinrai/gateway/tests` | 26 pass |
| Gateway mutants: every safety and behaviour path (auth, tenant source and format, mint without tenant, intent delivery, fence, tenant header, whole-prompt persona, history replay and fitting, stop, loopback listen, loopback read URL, run cap, date line, clarify id and timeout, usage) plus the context report (size, steps, dropped history, pruned results) | break each, re-run the tests | 22 of 22 fail the tests |
| Core unit suite, including the run-stats sanitiser, the protocol's `run_finished` check and the stored-turn round trip (also on a database created before the column) | in `projects/shinrai/BE`: `npm run test:unit` | 2,859 pass |
| Core mutants: sanitiser (4) and storage (5: write, read, migration, trusting the stored row, storing an empty report) | break each, re-run the tests | 9 of 9 fail the tests |
| Page unit suite, including the stats helpers, the reducer and reload hydration | in `projects/shinrai/frontend`: `npm run test:unit` | 0 failures |
| Page mutants: zero window, percent over 100, oldest reading, warning levels, reducer dropping stats, half a report | break each, re-run the tests | 6 of 6 fail the tests |
| Bring-up wiring and the start file | `node --test ops/tests/bringup-automation.test.mjs` | 22 pass; 3 wiring mutants fail it |
| Start file, full mode | `SHINRAI-START.cmd` | box plane up and warmed, tunnel up, 16 of 16 ports UP |

Live, through Core's own chat route as the operator (every draft rejected and every chat deleted afterwards):

| What | Result |
|---|---|
| `email_list`, `email_search`, `email_read` | pass — real inbox through the read channel with the real tenant |
| `calendar_list`, `calendar_propose` | pass — slots on the right days |
| `files_list`, `file_read` | pass |
| `brain_search` and Core's own grounding | pass — answers cited, verified `supported` |
| `email_send_new_draft`, `email_send_reply_draft` (with its thread id) | pass — drafts in the approval queue, nothing sent |
| `calendar_create_event` | pass — "tomorrow 15:00" became `2026-11-17T15:00:00+05:30` (before the date line it landed on a wrong day) |
| `meeting_minutes_writeback`, `task_create`, `task_update`, `vault_put` | pass — drafts in the approval queue |
| `agent_handover` | pass — handover banner frame |
| `clarify` | pass — question shown with buttons in the Assistant page, answer reached the model |
| Follow-up in the same chat | pass — answered from the replayed conversation |
| Context meter, in the Assistant page | pass — ring read 35–36 %, panel showed `~11.9K of 32.8K tokens`, last answer and model steps |
| Token line under the answer | pass — `23.2K tokens in · 71 out · 2 model steps` on a two-step run, `11.6K tokens in · 12 out` on a one-step run |
| The same after a page reload | pass — the stored turn brought back the ring and the token line unchanged |
| Trajectory tab, a real run through Core (probe) | pass — 36 frames → 6 rows (memory, sources, a tool-only model step 7.0 s, `files_list` 44 ms, the answer 2.6 s, citation check); the stored trajectory has the same rows in the same order, 2 ms apart at most |
| Trajectory tab, in the Assistant page | pass — rows arrive while the run is going; two turns gave 13 rows, two lane blocks and `2 turns · 4 model steps · 2 tool calls · Reading 20 s · Writing 3.7 s · Tools 0.2 s` |
| The same after a page reload | pass — the same 13 rows, lanes and totals from the stored turns; an older answer shows its text with "steps were not recorded" |

Trajectory tests: `BE/tests/unit/trajectory.test.mts` (14: the builder, storage, an old database, strict read-back) and
`frontend/tests/unit/trajectoryView.test.mts` (8: the page builds exactly what Core stores, reload, lanes, totals);
30 of 30 mutants red.

Page-picture tests: `gateway/tests/pictures.spec.ts` in the harness repository (11: pictures reach the model in
place and byte for byte through the real model adapter; what cannot be shown is left out and counted; a stopped run
lets go at once; pictures count against the replayed conversation; a text-only deployment; the in-memory store);
19 of 19 mutants red. Gateway suite 37 pass. The harness's build type-checks tests as well: a first server build
failed on two older test files that did not pass the new settings, and the live gateway was untouched by it.

A turn takes 17–38 s through Core; a direct run against the gateway takes 0.5–3.5 s, so most of a turn is Core's own
planning and grounding plus the single model slot.

## Known limits

- **Corporate and Factory only.** Education's grading and exam tools are not ported; the gateway refuses to start for it.
- **Factory's attachments of mail already stored are not read.** Attachments are fetched when a thread is synced; the
  4,772 Factory threads stored before 2026-11-27 have their text indexed, not their attachments.
- **Pictures of scanned pages only.** Since 2026-11-17 the page pictures Core attaches reach the model (see "Scanned
  pages" above): at most 6 a run, JPEG or PNG. Anything over that, or that cannot be read as a picture, is left out
  and the model is told how many. You cannot attach a picture of your own to a chat message; that is a Core and page
  feature that does not exist on either runtime.
- **No web research.** The box has no search service (`:8230` is closed), so web research is unavailable on this box
  on either runtime; the tool is not ported and the globe toggle has no effect.
- **Context is the model's 32,768 tokens**, shared by instructions, conversation and tool results. Older exchanges are
  left out when a conversation does not fit, and the model is told so.
- **One model slot on the box.** Hermes (Education, Factory) and the gateway queue on the same model.
- **Gmail and Google Calendar need reconnecting** when the Assistant's side panel says "Reconnect needed" (the Google
  login expires about weekly while the OAuth app is in Testing). Until then the tools read what was last synced.
