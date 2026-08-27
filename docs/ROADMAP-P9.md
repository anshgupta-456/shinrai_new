# SHINRAI — P9 ROADMAP
**Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
Baseline: P8·7/P8·8 complete — all 7 pages real, AssistantDock everywhere, episodic memory live, all 7 moat executor kinds, Google OAuth + 4 executors, BE-persisted chat history, read-only inbox/calendar live proxies.

**Standing invariants (every phase, no exceptions):** 100% on-prem / zero runtime egress (Google/M365 APIs are the only sanctioned external calls, OAuth'd per tenant) · one genius (**topology moved: under the Spark/H200 cutover it is the authenticated `:8910` OpenAI proxy running `-c 131072 -np 4` = FOUR slots at 32768 ctx each. The `:8003` / `-np 2` this line used to state is the legacy Product-WS `deploy/llm-stack` engine — corrected 2026-08-23**) · ALL writes mint-only behind the HMAC moat + human approval · Edu ⟂ Corp (per-product `HERMES_HOME`, ns-gated data) · JA-first (every user-facing string bilingual) · Producer header (`SHRISTYVERSE G.K (JAPAN)` / `スリスティバース合同会社`) on every new file · VENDOR.md doctrine: never modify the vendored hermes tree — extend via the `agents/shinrai` overlay or Core.

---

## P9·1 — Voice-Meetings Pipeline (founder priority)

**Goal:** Meetings page becomes a real transcription workspace: record/upload → on-prem ASR + diarization → transcript indexed into GBrain → "Generate minutes" mints the existing `meeting_minutes_writeback` approval. **Zero new moat code.**

### Tasks (slice order)
1. **ASR sidecar** — new service `projects/shinrai/asr/` (FastAPI, `127.0.0.1:8211`, joins `shinrai-net`), pattern-cloned from `projects/shinrai/ingest/`. Contract: `POST /transcribe` (multipart: file, `tenant_id`+`product` fail-closed, `language ja|en|auto`, `diarize`, `num_speakers_hint`, `initial_prompt`) → `{language, duration_s, model, rtf, text, speakers[], segments[{start,end,text,speaker}]}`; `GET /health`. Model routing inside sidecar: `ja` → `kotoba-whisper-v2.0-faster`; else → `faster-whisper-large-v3-turbo-ct2` (both already cached at `/mnt/d/models/asr` — verified live; mount read-only). Diarization: pyannote `speaker-diarization-community-1` (CC-BY-4.0, offline) + ~50-line segment-midpoint speaker assignment (kotoba-v2.2's own pipeline shape). CPU int8 default, `SHINRAI_ASR_DEVICE` env for later CUDA flip. Guards reused from ingest: size cap (~250MB), extension allowlist (m4a/mp3/wav/webm/ogg/aac/mp4/flac), ~3h duration cap after PyAV probe. `HF_HUB_OFFLINE=1`.
2. **Stage script** — `ops/ws-asr-stage.sh`: git-lfs clone pyannote community-1 into `/mnt/d/models/asr/pyannote-community-1`, verify checksums; add CC-BY attribution to the sidecar's `THIRD-PARTY-LICENSES.md` (ingest pattern).
3. **BE job route** — `BE/src/routes/meetings.ts`: `POST /agent/meetings/:meeting_id/audio` (raw body) → insert `files` row `kind:'recording'` meta `{meeting_id, status:'transcribing'}`, return 202, background multipart to sidecar **with ns bound from the verified principal exactly as `BE/src/routes/ingest.ts` does** → on completion write `kind:'transcript'` row (meta: language/speakers/segments) and index transcript text via the existing Node-owned `POST {SHINRAI_BRAIN_URL}/index`. Sidecar never touches GBrain (D1). No schema change — job status lives in `files.meta`; MeetingsView's existing 8s poll surfaces it for free.
4. **FE** — `frontend/src/components/meetings/MeetingsView.tsx` + `coreClient.ts` (`uploadMeetingAudio()`, `generateMinutes()`): MediaRecorder record button (`audio/webm;codecs=opus`, 録音/録音停止 + elapsed), upload picker, status chip (文字起こし中…→完了), collapsible transcript with 話者N labels + timestamps, 「議事録を作成 / Generate minutes」 button.
5. **Minutes endpoint** — `POST /agent/meetings/:meeting_id/minutes` on core-be: server-side genius turn via existing `runtimeFor(product)` (chats.ts pattern), full transcript inlined (chunk + hierarchical-summarize if needed — the dock's 6000-char cap is why this is a dedicated endpoint), attendees fed as prompt hints; agent mints `meeting_minutes_writeback` → existing ApprovalCard → existing executor lands `kind:'minutes'`.
6. **Stretch:** reuse the sidecar for AssistantDock voice dictation (mic → ASR → composer text) on Email/Brain — pure FE+coreClient work once the sidecar exists.

### Reuse
- **Voice research / odysseus:** STT shape from `research/odysseus/services/stt/stt_service.py`, push-to-talk UX from `static/js/voiceRecorder.js` (pattern only).
- **Hermes (do NOT reuse):** `agents/hermes/tools/transcription_tools.py` — wrong trust zone, auto-downloads, cloud providers. Leave untouched.
- **SHINRAI:** ingest sidecar guards/compose/Dockerfile, files table, GBrain `/index`, `shinrai_meetings` toolset + moat + ApprovalCard + minutes executor (`recordExecutors.ts`), 8s poll.

### Gates
- Sidecar smoke vs **both** models on a real recorded JA meeting; **CER eval (not WER)** decides the JA default before fixing routing.
- E2E live: record on Meetings page → transcript chip → indexed in Brain (ns-gated query) → minutes draft → approve → `kind:'minutes'` rendered. JA meeting with 2–3 speakers, mixed JA/EN meeting routes to large-v3-turbo.
- `docker ps` + netstat confirm :8211 loopback-only; no egress from container (HF_HUB_OFFLINE).
- VRAM check: genius stack untouched (sidecar on CPU).

---

## P9·2 — Page-Agent Mesh (clarify · delegate · mirror · tool hygiene)

**Goal:** personas can ask structured questions mid-run, fan out subagents, and hand off context across pages — the communication substrate every later phase rides on.

### Tasks
1. **Clarify** — enable `clarify` toolset (vendored, KEPT: `agents/hermes/tools/clarify_tool.py` + `clarify_gateway.py`). New SSE frame `clarify.request` + answer POST in `BE/src/lib/agentRuntime.ts`, symmetric to existing `approval.request`. FE: render as chips in AssistantDock. Per-page payoff immediate (Grading: "Rubric A or B?"; Email: "敬語 / casual / English?"; Calendar: "which Tanaka-san?").
2. **Delegate** — add `delegate_task` (`agents/hermes/tools/delegate_tool.py`, KEPT) to selected `platform_toolsets` in `agents/runtime/home-template/config.yaml` + `agents/shinrai/mint_toolsets.py`. Set per-child budgets (`delegation.max_iterations`) in config. **Prereq fix:** activate `tools/thread_context.py` contextvar propagation (approval/session context into worker threads — the GHSA-qg5c-hvr5-hjgr class bug) and verify children inherit interrupt (`tools/interrupt.py`). First consumers: Grading (one child per submission, each minting its own draft), Exams (parallel item drafts), Email batch triage. The slot config gives physical parallelism for the fan-out — **FOUR slots under the H200 (`-c 131072 -np 4`), not the two this line used to claim** (that was the legacy Product-WS engine; corrected 2026-08-23). This is the number that sizes batch grading, so getting it wrong meant planning a 30-sheet fan-out against half the real capacity — see education-known-issues E-007.
3. **A2A mirror** — implement a SHINRAI "platform" whose delivery target is a `(tenant, page-persona)` session key; copy the **mirror record format verbatim** from `agents/hermes/gateway/mirror.py` / upstream `gateway/channel_directory.py` + `tools/send_message_tool.py`. Use: inbox persona mirrors "3 meeting requests, propose slots" into calendar persona's session; Meetings mirrors action items into inbox.
4. **Stop button audit** — `POST /v1/runs/{id}/stop` exists in the contract; verify FE exposes stop on every page's dock; wire interrupt propagation into delegate children.
5. **Tool search / progressive disclosure** — enable `tools/tool_search.py` (KEPT) threshold gating now, before P9·4/5 multiply the tool count. **Schema diet SHIPPED (E2.3):** SHINRAI mint+read tools are never-deferrable. **Per-page distinct toolsets ACCEPTED BLOCKED (E-017):** `POST /v1/runs` has no toolset parameter; VENDOR.md forbids changing the vendored gateway as a passing slice. Product-scoped `mk-home.sh` remains the real gate.

### Gates
- Clarify round-trip live on Grading + Email docks (JA + EN chips).
- Delegate: 5-submission grading batch → 5 independent `grading_commit` drafts, all moat-gated, parent under budget; stop on parent kills children.
- Mirror: triage→calendar handoff visible in target session transcript; **ns assertion: mirror never crosses Edu⟂Corp or tenant.**
- Schema-size snapshot per persona before/after tool_search; exams tool-variance re-run shows no regression.

---

## P9·3 — Dataset-Driven Real-Data Testing

**Goal:** replace synthetic fixtures with license-clean real data; turn P8's smoke tests into measurable evals; ship the grading self-consistency feature the eval motivates.

### Tasks
1. **Fixture harness** — `projects/shinrai/testdata/` with `fetch.sh` per corpus + `LICENSES.md` ledger (every entry: URL, license, allowed use). Corpora: **NapierOne** (modern docx/xlsx/pptx/csv/pdf, attribution license) for ingest format coverage; **e-Gov / e-Stat / 白書** (CC-BY, real JA gov CSV/XLSX/PDF) for JA layout+table ingestion; **JDocQA** (5.5K real JA PDFs + 11.6K QA, CC BY-SA) as the Brain/RAG eval set; **NDL Lab pdmocrdataset part1/2** (Public Domain Mark, scanned JA + ground truth) for OCR; **AMI** (+ICSI) CC BY 4.0 for EN meetings/minutes; **EnronSent + Clinton FOIA** for EN email; **JMMLU CC-BY-SA subset + IgakuQA + JGLUE** for exams/grading. JA meetings: **Kokkai API Diet transcripts** + in-house recorded JA mock meeting (zero risk, best demo).
2. **Eval gates wired into CI/smoke scripts:** ingestion pass-rate per NapierOne file type; JDocQA answer accuracy with TRUST citations; NDL OCR CER; AMI minutes vs reference transcript; JA ASR CER on the in-house recording (feeds back into P9·1 model routing); inbox triage precision on EnronSent threads.
3. **Grading self-consistency (MoA pattern, re-implemented Core/overlay-side — do NOT re-vendor `mixture_of_agents_tool.py`):** N temperature-varied passes of the same 26B per essay → aggregate score → disagreement surfaces as a 「要確認 / low-confidence, review manually」 flag on the grading cockpit; agreement feeds `trust_score`. Same pattern for Exams item drafting (N drafts → aggregator merge — also mitigates the P8·5 variance). Validate against JMMLU/IgakuQA-derived answer sheets scored by humans in-house (RIKEN-SAA is academic-only — use its rubric **schema** as design reference only).
4. **Negative list enforced in `LICENSES.md`:** XFUND (CC BY-NC-SA — internal testing only, never ship), NIER 全国学力 questions (reproduction prohibited), CSJ/CEJC (paid), ReazonSpeech (training-only carve-out, never play in demos), Kaggle ASAP.

### Gates
- Every corpus entry has a verified license line before the fetch script merges.
- Baseline numbers recorded in `docs/EVALS.md`; grading self-consistency demo on real JA exam content with human-scored sample agreement; demo-day script runs only on clean corpora.

---

## P9·4 — Email/Calendar Agent Read + Triage + Sync (the plan's core gap)

**Goal:** the inbox persona can finally **read**. Today it can mint sends but cannot list a single email — the highest-leverage unbuilt item in EMAIL-CALENDAR-PLAN.md.

### Tasks
1. **Data model** — add the plan's 6 tables to `BE/src/db/shinraiDb.ts`: `email_accounts`, `inbox_threads`, `inbox_messages`, `calendar_cals`, `calendar_events` (uid/rrule/origin, `source=local|google|caldav`), `email_ai_cache`. All ns-gated.
2. **Sync layer** — `BE/src/lib/google/sync.ts`: Gmail `history` delta polling (tenant-scoped + jittered) as the default; `users.watch`→Pub/Sub push optional later via the cloudflared tunnel. Calendar `events.watch` + `syncToken` or polled delta. Kills the per-request live proxy.
3. **Agent READ/TRIAGE tools** (read-only — no moat needed, ns-gated, added to `agents/shinrai/mint_toolsets.py` `shinrai_inbox`/`shinrai_calendar`): `email_list`, `email_search`, `email_read`, `calendar_list`, `calendar_propose`. Drafting stays mint-only.
4. **Untrusted-content hardening (ships WITH read tools, not after):** email bodies are the canonical injection vector — any run reading third-party content gets a **constrained toolset** (copy the `_HERMES_WEBHOOK_SAFE_TOOLS` pattern, `agents/hermes/.../toolsets.py` ~line 78); activate `tools/url_safety.py` + `website_policy.py` on every link before web_extract; `tirith_security.py` + `threat_patterns.py` pre-scan on email-derived prompts.
5. **`tool_result_storage` + `tool_output_limits`** (both KEPT) — enable so a 40-message JA thread persists to `{tool_use_id}.txt` instead of being chopped mid-keigo; also benefits Brain chunk sets and Grading CSVs.
6. **Triage cache + "Needs you"** — port the logic shape of `research/odysseus/routes/email_pollers.py` `_auto_summarize_pass` into a Core job writing `email_ai_cache` (summary / suggested-reply / spam / urgency); FE `email/page.tsx` gains the triage rail. **Writing-style injection** from sent-mail samples into draft prompts.
7. **Email→calendar extraction as SUGGESTION** — extraction pipeline that mints `calendar_create_event` drafts, never auto-applies (the plan's explicit REFUSE).

### Gates
- Inbox persona triages a real (EnronSent-seeded + live tenant) inbox: lists, reads, summarizes, drafts replies — every send still an ApprovalCard.
- Injection red-team: hostile email body cannot trigger any tool outside the constrained set; url_safety blocks loopback/private targets.
- Sync: edit in Gmail UI appears locally within one poll interval; zero `Cache-Control: no-store` live-proxy paths left on hot reads.

---

## P9·5 — Routines + Event Triggers (cron + webhooks, moat-shaped)

**Goal:** the assistant works while the tenant sleeps — but every output is a minted suggestion, never an auto-apply.

### Tasks
1. **Cron enablement** — the full CRUD already ships key-gated in the vendored `api_server.py` (`/api/jobs` lines 3140–3321). **Core owns scheduling** (avoids the process-global-per-`HERMES_HOME` tenancy trap): a Core scheduler table + loop triggers `POST /api/jobs/{id}/run` or `/v1/runs` with tenant carried in prompt/origin (the `user_id` contextvar seam, VENDOR.md edit 11). Optionally expose `tools/cronjob_tools.py` to admin personas only.
2. **Per-page routines (all deliver as mints/digests):** Email 7am inbox digest + reply-needed triage · Calendar daily brief + conflict scan · Meetings T-30min prep pack (agenda + GBrain context per attendee) · Brain nightly re-index/drift report · Grading deadline reminders + overnight batch pre-grade **drafts** (founder approves in the morning, mint-only) · Exams window open/close monitors. Adopt the `[SILENT]` no-spam and `no_agent` script patterns from `research/hermes-agent/cron/jobs.py`.
3. **Webhook trigger platform** — re-import the **pattern** (file deleted in vendor) from `research/hermes-agent/gateway/platforms/webhook.py` as a Core-BE ingress: per-route HMAC, fixed-window rate limit, idempotency cache, prompt template, **constrained toolset per route** (reuses P9·4 hardening), `deliver_only` zero-LLM mode. Core BE is the only caller into the runtime. First routes: ingest-sidecar completion → auto-summarize new doc into Brain; Gmail push (if enabled) → triage run; LMS submission → queue grading draft.
4. **Odysseus scheduled-action ideas** (shape only, from `src/builtin_actions.py`/`task_scheduler.py`): daily brief, urgency check, sender-signature learning — all re-expressed as poll→mint.

### Gates
- Tenancy proof: two tenants' jobs on one product runtime never cross ns (origin-tagged run inspection).
- Overnight pre-grade run produces N pending approvals and **zero** committed writes.
- Webhook replay (same idempotency key) executes once; bad HMAC rejected; webhook-triggered run's tool surface verified constrained.
  - **2026-08-27 (E5.1/E5.2/E-018/E-020/E-019) status.** MET IN SOURCE: replay-executes-once (in-process cache + ns-gated `edu_webhook_deliveries` ledger — restart replay still duplicate), bad HMAC / wrong secret / tampered body / stale timestamp all rejected, ns-from-config — `hooks.smoke.mjs`. MET LIVE: overnight pre-grade minted a pending `grading_commit` score 0 on a filename trap, **zero** committed grades, draft rejected (E-018). MET BY CONSTRUCTION: Core never mints/signs/approves on the webhook path. **ACCEPTED NOT MET:** "tool surface verified constrained" — no per-run toolset parameter on `POST /v1/runs`; VENDOR doctrine forbids changing the vendored gateway as a passing slice (E-017). Product-scoped homes remain the real gate.
- Hermes hooks remain observability-only (fail-open — never a security property).

---

## P9·6 — Self-Improving Genius (review fork · curator · GBrain memory)

**Goal:** the agent compiles "how THIS school grades / how THIS company writes minutes" into auditable on-disk skills, and remembers per-tenant via GBrain.

### Tasks
1. **GBrain memory provider** — implement the `agent/memory_provider.py` ABC in the `agents/shinrai` overlay package, activated via `memory.provider` config: recall becomes **ns-gated per-tenant** (unlike process-global MEMORY.md), searched via the existing Sudachi FTS5 + dense RRF + rerank stack, citable through TRUST. Brain page doubles as the "what does the agent remember about me" inspection UI. Reference impls in `research/hermes-agent/plugins/memory/` (all cloud — pattern only).
2. **Background review** — enable `agent/background_review.py` (present in vendor): post-turn fork on the same provider (shares prefix cache), tool-whitelisted to memory + skill management, using its shipped `_MEMORY_REVIEW_PROMPT` / `_SKILL_REVIEW_PROMPT`. Payoff: teacher corrects grading tone once → skill patched for next session; same for email tone, minutes format.
3. **Curator + agent-created skills** — wire `tools/skill_manager_tool.py` (`skill_manage`) + `agent/curator.py` idle-triggered maintenance + lifecycle from `tools/skill_usage.py`; home-template already anticipates it (`skills.guard_agent_created: true`, `inline_shell: false`). Activate the guard chain: `skills_guard.py`, `skills_ast_audit.py`, `skill_provenance.py`, `skills_hub.py` quarantine/audit-log/lockfile.
4. **Tenancy gate (blocking for GA):** memory/skills are per-PRODUCT `HERMES_HOME`, not per-tenant — restrict P9·6 features to single-tenant homes OR enforce tenant-scoped skill naming + the contextvar seam before multi-tenant exposure. GBrain provider (task 1) is the long-term fix for memory; skills need the naming scheme.
5. **Seed skills** — copy proven SKILL.md shapes from upstream `research/hermes-agent/skills/` (google-workspace, ocr-and-documents) into JA/EN per-page seeds.

### Gates
- Correction→skill-patch loop demonstrated live on Grading (correct rubric weighting in session 1; session 2 starts already knowing); skill file is human-readable markdown the founder inspects.
- Edu skill never visible from Corp home; tenant-A memory never recalled in tenant-B session (GBrain ns test).
- skills_guard blocks a deliberately malicious test skill.

---

## P9·7 — Toolbelt + Production Hygiene (vision · UX trio · ops · i18n)

**Goal:** cheap high-leverage enables and the genius-loop hardening that keeps the 26B reliable in production.

### Tasks
1. **Vision** — add `vision` toolset (`tools/vision_tools.py`, KEPT) pointed at genius :8003 + mmproj via the auxiliary router (`agent/auxiliary_client.py` custom endpoint — chat-level vision already PASS in P8·5; this exercises the tool path). Pages: Files diagram Q&A, **Grading photographed handwritten answer sheets** (huge for JP schools), Exams figure verification.
2. **Session UX trio** (all KEPT): `agent/title_generator.py` → auto-titles for the P8·7 chat history; `hermes_cli/session_recap.py` → zero-LLM "while you were away: 2 drafts minted, 1 awaiting approval" in the dock; `agent/insights.py` → per-tenant admin "agent activity" panel (would have surfaced the exams variance from data).
3. **Loop hardening:** tune `agent/prompt_caching.py` discipline + make Core's instruction assembly prefix-stable (don't nuke llama.cpp slot cache per turn); wire `error_classifier.py`/`retry_utils.py` typed backoff to match Core's `runtime_unreachable`/`runtime_protocol` split; `stream_diag.py` against the tunnel; `gateway/memory_monitor.py` + `shutdown_forensics.py` watching per-product runtime RSS.
4. **Runtime JA i18n** — wire `agent/i18n.py` + `locales/ja.yaml` so runtime-originated error/status text stops being EN-only.
5. **Context engine** — custom SHINRAI engine via `agent/context_engine.py` ABC that **pins approval_draft + TRUST citation frames as never-compress** for 90-turn grading/meeting marathons.
6. **Hooks→telemetry** — `gateway/hooks.py` handler POSTing session/agent/tool events to Core's event bus for the FE activity rail (observability only).
7. **NeuTTS local TTS** — re-enable a local-only `tts_tool` backed by `tools/neutts_synth.py` (the one on-prem-safe TTS the blanket stub discarded): Exams listening-comprehension audio + accessibility read-aloud.

### Gates
- Prefix-cache hit-rate measured before/after instruction-assembly fix; vision tool path PASS on a photographed JA answer sheet; ja.yaml strings visible in a forced runtime error; insights panel shows real tool failure rates; NeuTTS verified zero-egress.

---

## P9·8 — Provider Expansion (M365 · IMAP/SMTP · CalDAV)

**Goal:** enterprise-Japan parity — Japanese enterprises are heavily M365; SMBs live on hosted IMAP.

### Tasks
1. **Microsoft Graph** — mirror the Google executor shape in `BE/src/lib/` using the **KEPT** `tools/microsoft_graph_client.py` + `microsoft_graph_auth.py` as reference: Outlook mail read + mint-only send executors, Outlook calendar create/update executors; Graph change notifications later (pattern: `gateway/platforms/msgraph_webhook.py`, deleted) feeding the P9·5 webhook ingress; Teams transcripts via the `plugins/teams_pipeline/` pattern.
2. **IMAP/SMTP** — the plan's LIFT from `research/odysseus/routes/email_helpers.py` + `email_routes.py` + `src/email_thread_parser.py`: SSL/STARTTLS discipline, provider-aware folders, XOAUTH2 (Gmail/M365) + app-password (Yahoo!JP/hosted), into the P9·4 data model behind `source=local`.
3. **CalDAV** — one-way pull per `research/odysseus/caldav_sync.py` (URL-hash cal id, upsert-by-VEVENT-UID, windowed prune) **with the SSRF hardening shipped first** (`url_safety.py`/`url_security.py`: block loopback/link-local/private after DNS resolution, `max_redirects=0` — critical for tenant-supplied URLs); local RRULE expansion (dateutil) since `singleEvents=true` is Google-only.
4. **Email-as-channel** — per-tenant "forward this to your assistant" address (pattern: `research/hermes-agent/gateway/platforms/email.py`, deleted): IMAP poll + sender allowlist + **P9·4 constrained toolset** (inbound mail is untrusted), replies surfaced as mints in the web UI.
5. **Stretch / backlog:** Google Meet caption-scrape bot as a sandboxed Playwright sidecar (ingest trust posture, `plugins/google_meet/` v1 blueprint; v3 remote-node pattern fits WS-beast topology).

### Gates
- Outlook send/calendar drafts go through the identical ApprovalCard + HMAC path as Google (executor diff review); SSRF suite green against a tenant-supplied hostile CalDAV URL; forwarded email produces a draft, never a send; Yahoo!JP app-password account round-trips.

---

## Master Feature + Tool Checklist

| Feature / tool | Status | Owner phase |
|---|---|---|
| Google OAuth + AES-256-GCM token store | **done** | P8·4 |
| 10 mint tools + HMAC moat + 7 executor kinds | **done** | P8 |
| Gmail send/reply executors (proper threading) | **done** | P8·4 |
| Read-only inbox/calendar proxy + FE 3-pane/week grid | **done** | P8 |
| Meetings workspace + minutes mint + executor | **done** (no audio) | P8·7 → fed by P9·1 |
| BE-persisted chat history | **done** | P8·7 |
| Episodic memory (file-based MEMORY.md) | **done** | P8 |
| ASR sidecar (faster-whisper + kotoba + pyannote, :8211) | **SHIPPED** — `projects/shinrai/asr/`; Core `POST /agent/transcribe` + meetings audio job | P9·1 |
| FE record / upload / transcript viewer | **SHIPPED** — `MeetingAudio.tsx` + `uploadMeetingAudio` | P9·1 |
| BE audio job + GBrain transcript indexing | **SHIPPED** — `POST /agent/meetings/:id/audio` in `meetings.ts` | P9·1 |
| Minutes-generation endpoint (server-side genius turn) | **SHIPPED** — `POST /agent/meetings/:id/minutes/generate` | P9·1 |
| Dock voice dictation (mic → ASR → composer) | **partial** (FE `ChatComposer` + BE `POST /agent/transcribe`; requires ASR sidecar live) | P9·1 stretch |
| Clarify tool + `clarify.request` SSE frame + chips | **SHIPPED** — `agentRuntime` maps `clarify.request`; `AgentThread` `ClarifyCard`; home template enables `clarify` | P9·2 |
| `delegate_task` subagent fan-out + per-child budgets | **SHIPPED (E2.1)** — wired, `delegation.max_iterations: 20` / `max_turns: 90` in the home template; tenancy proven by `shinrai/tests/test_delegate_tenancy.py`. UNTESTED AT SCALE (E-007: no run has fanned 30 children) | P9·2 |
| `thread_context` contextvar propagation | **SHIPPED (E2.1)** — `propagate_context_to_thread` is called; a non-propagated child fails closed rather than inheriting the last tenant | P9·2 |
| Stop button on every dock + child interrupt propagation | partial (API exists) | P9·2 |
| send_message + mirror A2A (tenant, page-persona) | missing (pattern KEPT upstream) | P9·2 |
| tool_search progressive disclosure | **SHIPPED 2026-08-23 (E2.3)** — it was never "missing": `model_tools` calls `assemble_tool_defs` on every assembly, `auto` @10%. What shipped is the SCHEMA DIET around it: SHINRAI's 20 mint+read tools pinned never-deferrable (VENDOR.md #13), the config declared in the home template, and `ws-tool-audit.py --schemas` as the per-product budget snapshot + guard | P9·2 |
| License-clean fixture harness + LICENSES.md ledger | missing | P9·3 |
| Ingestion/RAG/OCR/minutes/triage eval gates (JDocQA, AMI, NDL, NapierOne) | missing | P9·3 |
| JA ASR CER eval (both cached models, real meeting) | missing | P9·1 gate / P9·3 full |
| Grading self-consistency + low-confidence flag (MoA pattern) | **SHIPPED** — `BE/src/lib/consistency.ts`, advisory 要確認 flag on the grading draft (was listed "missing" long after it shipped: E-011) | P9·3 |
| Exams N-draft aggregation | **SHIPPED 2026-08-23 (E2.3)** — `BE/src/lib/examConsistency.ts`: 3 temperature-varied passes ANSWER the drafted paper (never shown the key), majority per question → advisory `key_disputed` / `unstable` on the approval card. **MEASURED 2026-08-27 (E-015)**: gold-correct 7-item paper, FAR **0.0** (0/7), unstable 0. Does not measure true-positive detection of a wrong key (same-model D-009) | P9·3 |
| 6-table email/calendar data model (ns-gated) | missing | P9·4 |
| Gmail/Calendar sync layer (history delta / syncToken) | missing | P9·4 |
| Agent READ/TRIAGE tools (email_list/search/read, calendar_list/propose) | missing | P9·4 |
| Constrained toolset for untrusted content (webhook-safe pattern) | missing | P9·4 |
| url_safety / website_policy / tirith / threat_patterns active | missing (vendored, inert) | P9·4 |
| tool_result_storage + output limits | missing (vendored) | P9·4 |
| AI triage cache + "Needs you" + writing-style injection | missing | P9·4 |
| Email→calendar extraction as suggestion (mint) | missing | P9·4 |
| Cron/routines (Core-owned scheduling over vendored /api/jobs) | **partial — Core-owned loop SHIPPED for Education (E5.1)**: `startEducationRoutinesLoop`, env-gated, overnight window, per-namespace, jittered/fail-soft. It does NOT use the vendored `/api/jobs` CRUD and needs no scheduler table — the routine derives its work from domain state each pass, which is what makes it safe to re-enter after a restart. A general per-tenant job CRUD is still unbuilt | P9·5 |
| Per-page routines (digest, brief, prep pack, pre-grade, monitors) | **partial — Grading only (E5.1)**: overnight pre-grade drafts + an age-based reminder digest. Email digest, calendar brief, meetings prep pack, brain drift report and exam window monitors remain unbuilt | P9·5 |
| Webhook trigger ingress (HMAC + idempotency + rate limit) | **SHIPPED (E5.2 + E-020 + E-019)** — `POST /hooks/:route`: per-route HMAC over `${ts}.${rawBody}` with skew window, fixed-window rate limit, in-process cache + ns-gated `edu_webhook_deliveries` ledger (replay after restart is duplicate). `deliver_only` zero-LLM default, recorded in `hook:<route>` and listed read-only on the grading cockpit (`WebhookInbox`) — not a dock thread. First route = LMS submission → grading draft. Namespace bound to the route, never the body. **Constrained toolset per route NOT built** — no mechanism; accepted (E-017, VENDOR doctrine) | P9·5 |
| GBrain memory provider (per-tenant, TRUST-citable) | missing | P9·6 |
| background_review post-turn fork | partial (vendored, disabled) | P9·6 |
| curator + skill_manage + skills_guard chain | partial (config anticipates, unwired) | P9·6 |
| Tenant-scoped skill naming / single-tenant-home gate | missing (GA blocker for P9·6) | P9·6 |
| Per-page JA/EN seed skills (google-workspace, ocr shapes) | partial (own seeds exist) | P9·6 |
| vision_analyze → 26B+mmproj (tool path) | **SHIPPED (E2.4) + LIVE-PROVEN 2026-08-26 (E-004)** — `vision` on home `api_server` toolsets; unused-page handwritten cohort 10/10 mint, item acc 90%, FC 0. Evidence stays `review` (Paddle ≠ vision quotes) | P9·7 |
| Auto-titles / session recap / insights panel | missing (all vendored) | P9·7 |
| Prefix-cache-stable instruction assembly | partial (untuned) | P9·7 |
| Typed error/retry, stream_diag, memory_monitor, shutdown_forensics | partial (default-tuned) | P9·7 |
| Runtime JA i18n (ja.yaml wired) | partial (catalog exists) | P9·7 |
| SHINRAI context engine (pin moat/TRUST frames) | missing | P9·7 |
| Hooks → Core event bus telemetry (fail-open, observability only) | missing | P9·7 |
| NeuTTS local TTS re-enable | missing (vendored standalone) | P9·7 |
| M365 Graph executors (Outlook mail/calendar, Teams transcripts) | missing (client/auth KEPT) | P9·8 |
| IMAP/SMTP (XOAUTH2 + app-password, JP providers) | missing | P9·8 |
| CalDAV pull + SSRF hardening + local RRULE | missing | P9·8 |
| Email-as-channel forward address | missing (pattern, deleted) | P9·8 |
| Google Meet caption-scrape sidecar | missing | P9·8 (stretch) |
| Kanban work-queue boards (grading/exams/FORGE) | missing (tools vendored) | backlog |
| checkpoint_manager workspace versioning | missing (inert — no file tools) | backlog (with sandboxed workspaces) |
| Per-tenant BYO OAuth client | missing | backlog |
| Notes/contacts/signatures/reminders/mobile pairing (odysseus periphery) | missing | backlog (deliberate adopt/refuse pass) |
| Trajectory datagen → 26B fine-tune (brand engraving applies) | missing | backlog |

**Sequencing logic:** P9·1 is founder-priority and self-contained (zero moat changes). P9·2 builds the communication substrate P9·4–6 depend on (clarify/delegate/mirror + schema diet before tools multiply). P9·3 establishes the measurement floor so every later phase ships against real-data gates. P9·4 closes the single biggest product gap (write-only inbox persona) and ships the injection hardening that P9·5's triggers and P9·8's email-as-channel mandate. P9·5–6 turn the assistant proactive and self-improving inside the moat. P9·7 is continuous-hardening; P9·8 expands market reach (M365 Japan) once the single-provider loop is proven.