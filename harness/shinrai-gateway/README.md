# @shristyverse/snh-shinrai-gateway

SHINRAI's agent runtime on Shinrai Harness. The `shinrai-gateway` plugin serves the HTTP contract SHINRAI Core already uses to drive an agent runtime, so Core switches to the harness by changing one runtime URL and key — no Core code changes.

## Contract

| Route | Behaviour |
|---|---|
| `GET /health` | `{status: "ok", platform: "shinrai-harness", product}`; no key needed. |
| `POST /v1/runs` | Bearer key required. Body `{input, instructions?, user_id, conversation_history?}`. Answers `202 {run_id}` and starts one fresh harness agent. `400` for a malformed `user_id`, `429` when too many runs are in flight. |
| `GET /v1/runs/{id}/events` | Data-only SSE; the event name sits inside the JSON. Buffered from the start of the run, so a late reader misses nothing. Ends with `: stream closed`. |
| `POST /v1/runs/{id}/stop` | Cancels the run's agent; the stream ends with `run.cancelled`. |
| `POST /v1/runs/{id}/approval` | Always `denied`: harness-native approvals are never a SHINRAI execution path. |
| `POST /v1/runs/{id}/clarify` | Body `{clarify_id, response}`: answers the question a run is waiting on. `404` when no such question is waiting. |

Session events map to the runtime events Core consumes:

| Harness session event | Runtime event |
|---|---|
| `assistant/chunk` text delta / reasoning delta | `message.delta` / `reasoning.available` |
| `tool/call` | `tool.started {tool, preview}` |
| `tool/result` | `tool.completed {tool, duration, error}`, plus `tool.result {action_intent}` for a write tool and `tool.result {handover}` for `agent_handover` |
| `tool/call` of `clarify` | also `clarify.request {clarify_id, question, choices?}`; the run waits for the answer |
| `turn/end` completed / max-tokens | `run.completed {output, usage {input_tokens, output_tokens, total_tokens}, context {used_tokens, window_tokens, steps, history_dropped, results_pruned}}` — `context` feeds the page's context meter |
| `turn/end` aborted / error / other | `run.cancelled` / `run.failed {error}` |

## How a run works

1. Core sends the user's message, its own instructions (persona, grounding excerpts, directives) and the earlier conversation.
2. The gateway creates one in-memory agent: the conversation becomes its seed as real user and assistant turns, the instructions plus one line with the current date and time become its **complete** system prompt, and SHINRAI's tools are registered on that agent only, with the run's tenant held in a closure.
   - The conversation is fitted to the model: the newest exchanges that fit under about half the context window are replayed, and the model is told when older ones were left out.
   - Before each step the compaction engine has the pruner shorten an oversized tool result to its head and tail.
   - Page pictures Core attached for scanned pages go into the user message in place, each after the line Core labels it with. They are held in memory by `MemoryAttachments` (this package's own attachment service — the shipped one writes to disk) and counted against the window when the conversation is fitted.
3. When the turn ends the agent is disposed and its pictures are dropped. No persistence plugin is mounted, so nothing reaches disk.

## Tools

- **Read** (`email_list`, `email_search`, `email_read`, `calendar_list`, `calendar_propose`, `files_list`, `file_read`, `brain_search`): a GET on Core's service-key-gated `/internal/read` router with the run's tenant and product headers. Everything returned is fenced as UNTRUSTED third-party content and pre-scanned for injection patterns.
- **Write** (`email_send_reply_draft`, `email_send_new_draft`, `calendar_create_event`, `calendar_update_event`, `meeting_minutes_writeback`, `task_create`, `task_update`, `vault_put`): mint-only. Each builds an unsigned action intent; Core signs it and parks it in the approval queue. Nothing is sent, booked or saved by this process. Without a tenant bound by Core the tool fails closed.
- **`agent_handover`**: passes context to another page agent; Core shows the banner.
- **`clarify`**: asks the user one question mid-run. Core shows it with answer buttons; the tool returns the answer, or `no_answer` after `clarifyTimeoutMs`, so a run never hangs on an unanswered question.

Names, parameters and intent fields match the runtime this replaces, so personas and Core's approval allow-list need no change.

## Config

| Field | Default | Meaning |
|---|---|---|
| `host` / `port` | `127.0.0.1` / `8811` | Listen address. Loopback only: any other host is refused at start. |
| `product` | `corporate` | Only Corporate is supported. |
| `provider` / `model` | `shinrai-local` / required | Model route for every agent. |
| `apiKeyEnv` | `SHINRAI_GATEWAY_API_KEY` | Environment variable holding the Bearer key (≥ 32 characters). |
| `serviceKeyEnv` | `SHINRAI_RUNTIME_SERVICE_KEY` | Environment variable holding the read-router key. |
| `coreReadUrl` | `http://127.0.0.1:13011/internal/read` | Core's read router as seen from this process. Must be a loopback URL, so the service key cannot be sent to another machine. |
| `contextWindow` | `32768` | The model's window in tokens; the replayed conversation is fitted to it. |
| `timeZone` | this machine's zone | IANA zone for the date and time the model is told. |
| `maxImages` | `6` | Page pictures one run may show the model. `0` for a model that cannot read images: pictures are then left out and no attachment service is provided. The model entry must list `image` in `inputModalities` when this is above 0. |
| `maxImageBytes`, `maxImageDimension` | 1 MiB, 2048 px | Limits for one picture; Core sends JPEGs of at most 350 KB with a longest edge of 1024. |
| `maxConcurrentRuns` | `8` | Runs in flight at once. |
| `clarifyTimeoutMs` | 5 min | How long a `clarify` question waits for the human. |
| `readTimeoutMs`, `maxRunMs`, `keepFinishedRunsMs`, `maxBodyBytes` | 20 s, 10 min, 5 min, 16 MiB | Limits. |

`shinrai-runtime.cordis.yml` is the deploy composition: `snh-llm-local` + the agent spine (no bash, jobs, skills, workspace context or harness identity) + the token meter, tool-result pruner and compaction engine + this gateway. `snh-shinrai-gateway <config>` boots it and keeps serving until SIGTERM/SIGINT.

## Model Experience

The model sees Core's instructions followed by one current-date line as the whole system prompt, the earlier conversation as ordinary turns, the current message as the last user turn, and the SHINRAI tools listed above. Tool results are JSON; third-party text inside them is wrapped in `<<<UNTRUSTED-…>>>` fences.

#### KV Cache effect

Each run is a fresh agent whose prefix is Core's instructions plus the seeded conversation, so prefix reuse across runs depends on Core sending the same instructions and history.

## Known Limitations and Deferred Work

- **Corporate only.** Education's grading and exam tools are not ported.
- **Page pictures only, and only as many as fit.** The pictures Core attaches for scanned pages reach the model when it reads images (`maxImages`, default 6; JPEG or PNG, up to `maxImageBytes` and `maxImageDimension` each). Anything else — more than the limit, another format, a link, a broken file — is left out and the model is told how many were. No other kind of attachment is accepted.
- **No web research.** The web tools of the previous runtime are not ported; the web toggle has no effect.
- **Compaction is proven here only for pruning.** The engine's summarising step is mounted (it fails soft) but the package's tests never triggered it.
- **Not mounted, on purpose.** Bash, jobs, browser, MCP, code mode, attachments, document analysis, the markdown brain, schedules and agent teams need a shell, the network, a disk or stored sessions, which a tenant-bound runtime that keeps nothing must not have. Subagents, goals, todo and skills are not mounted either: they multiply calls on a single model slot and have not been evaluated for this model.
