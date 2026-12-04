# AGENTS.md — SHINRAI project brain (REBORN 2026-06-10)
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> The single source of truth. Read first, every session; write durable facts here, newest at the top.
> One autonomous coding agent + the founder. **Predecessor brain destroyed in the 2026-06-10 wipe —
> this file is its continuation, rebuilt from the surviving agent context + memory.**

> 🔴 **2026-06-22 CODING-LANE OVERRIDE — NO CLAUDE CODE.**
> Founder directive: Claude Code subscription was cancelled. Treat every older instruction that routes
> implementation, review, verification, greploop fixes, or subagent work through Claude Code / Claude Code
> supervisor / Claude-owned coding lanes as stale and overridden. Codex implements and verifies directly
> with available Codex tools, shell, tests, Browser, Computer Use, repo-local scripts, and live deploy proof.
> Keep the quality bar, Greptile discipline where available, deploy+remote-sync rule, and live Browser proof.

---

## 0. RESUME — where things stand

> 🟠 **2026-12-04 CORPORATE RECOVERED ON THE LAPTOP; GOOGLE RECONNECT AND THE PUBLIC ORIGIN ARE STILL OUTSTANDING.**
> The logon task had started the stack, but requests to Core timed out while Factory's inbox warmed 6,830 classifications
> in 833 s. Corporate and Factory share the Core event loop. `warmSmartCache` now uses the async classifier. It yields
> between the store reads and after roughly 25 ms of classification work, alongside the existing thread cap. Startup
> now checks the forwarded parser on :8219 and leaves an existing Core listener in place when its health probe times out.
> Restarted just Core on Windows. The next Factory warm-up classified 6,893 threads in 15.4 s under a lighter host load.
> Live: all 18 ports UP; signed-in Chrome navigation and APIs for Home, Assistant, Email, Calendar, Meetings, Projects,
> Files, Brain, Approvals and Settings; document upload → parse → cited Assistant answer with Trajectory → test data removed;
> actual speech-to-text on a synthetic clip. Google OAuth reports `login_expired`, so the owner must reconnect for fresh
> Gmail/Calendar/Meet sync. The public frontend and API return Cloudflare 1033. The old public origin's hostname and
> documented Tailscale address were unreachable. Current runbook verification target is `http://127.0.0.1:3137/login`.

> 🟢 **2026-11-27 (evening) FACTORY'S ASSISTANT RUNS ON THE HARNESS, ON FACTORY'S OWN MAIL, FILES AND BRAIN.** User:
> "just like in corporate do all the features of mail files … in factory also like harness everything enable them".
> FOUND (code + live rows, not the docs): Factory is a Core product (the 2026-07-12 Open Design reset is only the
> `/factory` launcher page) with its own DB (`.dev-data/factory/shinrai.db`), blobs and Brain namespace; its Email,
> Files, Brain and Approvals pages and routes already served Factory's data, and the Trajectory tab already covered it.
> Missing: the harness gateway allowed `corporate` only (config schema, read channel); Factory mail never reached its
> Brain (`emailIngestEnabled` Corporate-only; `email_brain_index` 0 rows for 4,772 threads); Hermes's Factory home had
> no file-reading tools. Factory's Gmail is the SAME Google account as Corporate's, and its login expired on 27 Oct.
> USER'S DECISIONS: Calendar, Meetings and Projects stay Corporate-only; Factory mail text and document attachments go
> to Factory's Brain, pictures stay with the drawing intake; the user reconnects Google. BUILT: (1) gateway
> (SHINRAI-HARNESS, untracked package): one process per product, `SHINRAI_GATEWAY_PRODUCT` = corporate | factory (else it
> refuses to start); `PRODUCT_TOOLS` — Factory gets mail/files/Brain reads, `email_send_reply_draft`,
> `email_send_new_draft`, `vault_put`, `clarify`, `agent_handover` (assistant/inbox/files/brain), no calendar tools; a
> product with no plan gets no tools. (2) `ops/shinrai-box-harness-runtime.sh up|status|stop [corporate|factory]`:
> Factory on :8815 with its own key (`RT_KEY_FACTORY`) and tmpfs home; "up" only when `/health` names that product.
> (3) plane-up starts and tunnels it when `SHINRAI_AGENT_RUNTIME_URL_FACTORY` names :8815 (`8815 harness-fact`); Hermes
> :8805 stays for rollback. BE/.env now names :8815. (4) Core: `emailIngestEnabled` = Corporate | Factory;
> `attachmentForBrain` keeps Factory's pictures out, decided before any download (Gmail and IMAP); Factory's index backlog
> goes 1 batch (100) a tick (≈2.5 h for 4,772) so it does not hold the box's embedder under Corporate's searches.
> (5) Hermes Factory home gains `shinrai_files_read`. (6) FOUND LIVE: the follow-up chips described every Factory chat
> as "Corporate (email, calendar, meetings…)" and offered "Check calendar for next week" — now `suggestionProductHint`.
> TESTS (all on the box): gateway 56 pass, 9/9 mutants red; bring-up 33 (one runs the real box script against a
> stand-in gateway naming the wrong product); Core `npm test` green, unit 2,980/0, tsc clean; Hermes home 14; 16/16
> Core/ops/Hermes mutants red. The first harness build FAILED on my test file (the build type-checks tests; the swap did
> not happen, the live gateway was untouched). LIVE (both gateways restarted on the new build, Core restarted twice,
> through the Factory pages in the in-app browser): a Factory file answered with sources; `email_list` returned
> Factory's own three newest threads (27 Oct, its last sync); an `email_send_new_draft` card landed in Factory's queue
> only (rejected from the card, nothing sent); a `clarify` card asked English or Japanese and its answer reached the
> model; the context meter ("17% of context used") and token lines showed; Trajectory drew the runs. Separation: through
> Core's read channel and both Assistants, Factory never found a Corporate-only test file and Corporate never found a
> Factory-only one, while each found its own. AFTER THE USER RECONNECTED GOOGLE (22:20): the mailbox synced (4,772 →
> 4,814 threads, newest 27 Nov), Factory's Brain index started (296 threads in the first minutes) and a mail attachment
> (a PDF) was read into Factory's Files. Attachments of the threads stored before then are not fetched (attachments are
> read at sync). 🔴 FOUND RIGHT AFTER, user: "why is it merging, with mail it should not merge" — the RFQ Cockpit listed
> 156 ordinary threads as "Drawing emails and case candidates" (TCS HackQuest, broker picks, bounces of the user's own
> applications with the résumé attached, phone bills, textbooks mailed to self): the drawing intake counted ANY PNG,
> JPEG or PDF in a thread, and Factory's Gmail is the owner's own mailbox. Not one was a drawing. FIXED
> (`drawingEmailHook.ts`): a thread is a candidate only when a PERSON sent the mailbox the drawing — not the owner's
> own mail (SENT/DRAFT, or the mailbox's own address when stored with no label), not Gmail's Promotions/Social/Forums
> tabs, not list mail or Auto-Submitted (`mailSignals`), not a no-reply/mailer-daemon sender (`isStrongMachineSender`);
> a real picture or PDF (`isMailDecoration`, now shared with the attachment lane's `worthIngesting`); and the subject,
> message or file name speaks of a drawing or a quote (`DRAWING_EVIDENCE`: 図面, 見積, 加工 …, drawing, sketch, RFQ,
> quotation …; not bare 図 or ご注文). `recheckDrawingLabels` looks again at every stored labelled thread once per
> Core start (it only ever removes the label). Replayed on the real mailbox: 156 → 0. Unit 8 (11 with the attachment
> tests), tsc clean, email-ingest smoke green, 13/13 mutants red (one survived first: the recheck without the owner's
> address — case added). LIVE after the 22:41 restart: 0 labelled, the Cockpit shows only its three sample cases.
> Factory's Email page still shows the whole mailbox: it IS the same Google account; a separate Factory mailbox needs a
> different account connected there. Test data REMOVED on the user's yes: both test files (and their Brain
> copies), the Factory test chat, and my turns in two older test chats I had appended to (Factory "f", the Corporate
> project check chat) with their runs and the summaries they produced — only the record of the rejected test draft is
> left in Factory's approval history. (The "Kestrel-5" rows in Corporate are an e2e check of 2026-10-06, not this.) RULES: a runtime that serves one product per process must say which on /health, or a start script
> counts the wrong one as up; when one mailbox is connected to two products, the second index must trickle; type-check
> harness tests before shipping them to the box build. Committed 2026-11-27 as a0bd98d0 (Factory on the harness) and a478ac41 (the
> drawing intake); the gateway package itself is in SHINRAI-HARNESS.

> 🟢 **2026-11-27 (later) OLD TRANSCRIPTS WERE NEVER LOOKED AT FOR A NEXT MEETING; A MEET CODE WAS A MEETING'S NAME; THE
> BRAIN AND FILES NAMED ONE TRANSCRIPT TWO WAYS.** Found by reading the live rows after this morning's work. (1) The
> next-meeting look ran only when a transcript was first INDEXED, and the catch-up listed only transcripts the Brain did not
> hold — so the 23 Nov transcript (indexed before the look existed) was never looked at, and a look that found the fast model
> away (nothing stored) was never tried again. Now the catch-up looks at every Corporate transcript with no `follow_up` that
> is under a week old (`listTranscriptRowsWithoutFollowUp`, `followUpDue`), one at a time. (2) A Meet recording that matched
> no calendar event was named by its file name: `meet-tcg-jbwk-bqv-2026-11-23 — transcript (23 Nov 2026).md`, and a
> follow-up drafted from it would have been titled the same. Now "Google Meet <code>" (`readableMeetingTitle`, the
> recorder's and Projects' own wording). (3) The Brain titled the 31 Oct transcript "recording-1793339589309" while Files
> called it "meeting test": the Brain copy is now titled from the same meeting (`transcriptTitle(…, meetingTitle)`).
> Documents carry `doc_version` (now 2); the catch-up rewrites every older one and re-indexes it when the Brain holds it.
> LIVE after the 16:29 restart: "3 transcript(s) indexed"; Files shows "Google Meet tcg-jbwk-bqv — transcript (23 Nov
> 2026).md"; the Brain's titles are "Meeting transcript: meeting test / Google Meet tcg-jbwk-bqv / orion-review"; the 23 Nov
> transcript's look stored `none` (it names no day or time); the two older than a week are left alone. FOUND WITH IT, MY
> MISS THIS MORNING: `interrupted-jobs.smoke` (in the chain) looked the resumed transcript up by its old name
> `transcript:<meeting>` — red since the rename; it now finds it by meeting id and checks its (Japanese) document name. No
> product code looks transcripts up by name. Also: tests that index a meeting transcript could reach a real model (the
> default 127.0.0.1:8003 is the box tunnel on the laptop; nothing listens there on the box) — the catch-up and the index take
> a stand-in (`followUpDeps`), the document and Brain smokes set `SHINRAI_MEETING_FOLLOW_UP=0`. Tests on the box: Core unit
> 2,978/0, the whole `npm test` chain green, tsc clean; 15/15 mutants red (2 survived first: the test transcripts had no
> document, so the document backfill re-indexed them and started the look itself — they now have a current document).
> SEEN, NOT FIXED: GBrain reset two email /index connections today (`read ECONNRESET`, one on a fresh connection seconds
> after Core started; nothing in gbrain.log); both threads were indexed on the next pass, 0 pending. RULES: a look that runs
> on a FIRST event must also be reachable for rows made before it existed; when a fix changes what a stored document says,
> version it, or the rows written before it keep the old text forever; after renaming rows, search the tests for lookups by
> the old name. Deployed: Core 16:29. Committed 2026-11-27 as 3a70578b.

> 🟢 **2026-11-27 THE BRAIN HELD 26 FEWER DOCUMENTS THAN FILES SAID; A MEETING NOW LEAVES A DOCUMENT AND A NEXT-MEETING
> DRAFT.** User: "make the brain work properly … transcription should make a document, go to files and projects, and if
> there is a next meet date and time then schedule". (1) BRAIN: 26 of the operator's `done` documents were in no index —
> uploads from August (résumé, JDs, reports, the JA test PDFs) indexed into an earlier deployment's Brain before this
> one's existed, plus 2 attachments taken out as spam whose rows still said done. Files still previewed their text:
> `documentText` falls back to the row's own copy, so nothing showed the gap. `lib/brainReconcile.ts` (retry sweep, 2 min
> after start then every 30 min) asks the Brain per document (`gbrainClient.documentInBrain`, no fallback; "cannot tell"
> stops the pass) and reads a missing one again from its original through the normal job; spam rows now say so. LIVE:
> 158 checked → 24 re-read, 2 spam, 1 without an original → 153 of 153 in the Brain, index coverage 71 → 76 %. FOUND
> WITH IT: sending 24 at once overloaded the box's OCR (3 replicas at 76–194 % CPU, 9–12 GB each): pages waited behind
> each other (82 s for one) and LiteParse's own OCR request gave up ("error sending request for url …/ocr", 34 pages in
> `ingest.log`) → those documents read without image pages, `ocr_pending` re-reads them — now 8 a pass. LiteParse 2.0.7
> exposes no timeout. CORRECTION, same day: I first said the balancer's "down" made the parser skip OCR; the parser never
> reads that health. What reads it is the box bring-up: `start()` curls /health with a 3 s limit and, on a miss, starts the
> service AGAIN — a second `run_replica.sh` loop on a busy replica's port fails "address in use" forever (5–6 in each
> replica log). FIXED: the balancer counts a replica holding pages, or one that answered a page in the last 120 s, as
> busy, not down, and never health-checks one holding pages (`backends_busy`; 10 s check otherwise); a replica's /health
> is `async` (no worker thread); `start()` never starts a service whose port is listening (`[busy]`). Measured on the box,
> 9 dense pages at once: balancer "healthy, 3 up, 3 busy" in 2–3 ms while replica 8830's own /health took 30 s; pages
> 61–133 s each. Tests: balancer 16 (3 new), bring-up 31 (1 new, runs the real helpers on Linux), 5/5 mutants red.
> Deployed: balancer.py + server.py on the box (old copies `.bak-20261127`); the balancer restarted (DOWN ~3 min — my
> `pkill -f` inside `ssh '…'` killed its own shell before the start ran; no document was read in that window); the
> replicas take the new server.py at their next self-restart; the bring-up script is piped over on every run. (2) TRANSCRIPT DOCUMENT: Files hid every transcript; now each meeting transcript row carries a Markdown
> original `<id>.md` beside its `.json` (`lib/transcriptDocument.ts`: header — date from the calendar event, length,
> speakers, language — then one paragraph per turn with time and the given names), is renamed `<meeting> — transcript
> (<day>).md` after its event, and Files lists it in Transcripts (`frontend/src/lib/filesShown.ts`; badge from
> `meta.brain`). ONE row: the Brain copy and citations unchanged (a separate document would index every passage twice).
> Written before every index (first, catch-up, rename); old transcripts backfilled (`listTranscriptRowsWithoutDocument`).
> LIVE: the 3 transcripts in Files, one named after its event ("meeting test"), the viewer shows the document. (3) NEXT
> MEETING: `lib/meetingFollowUp.ts`, Corporate, once per transcript text: only lines naming a day/time go to the fast model
> with a printed 2-week calendar; code checks the quote is in the transcript, the weekday, "tomorrow", the clock time,
> future, ≤ 120 days; a pass becomes a Core-signed `calendar_create_event` DRAFT (nobody invited, notes quote the
> transcript, valid until the start, ≥ 1 h ≤ 14 days — the email suggestions' 15 min would expire unseen) + a calendar-chat
> note. Live on the real fast model (a DB copy), 2 × 4 cases all right after two fixes it found: the model quoted "S1:
> Right, let's…" (label now stripped) and offered titles like "Next Meeting" (now `<meeting> — follow-up` / `（次回）`).
> (4) Projects: meetings already reach them through the sorter (meeting items carry transcript text + Brain ids).
> Tests on the box: Core unit 2,973/0, page 701 (19 skipped)/0, tsc clean (page: only the pre-existing trajectoryView
> test errors), smokes green; 22 mutants red (1 survived first: the store guard flagged a handle named `h` — renamed).
> PRE-EXISTING, NOT TOUCHED: `meeting-transcript.smoke` (local-first writes, Core reads), `workspace-projects.smoke` (401).
> RULES: a status the system wrote once ("done") must be checked against the store it claims, or a migration leaves it
> lying; a fallback that fills a gap silently also hides it; a repair that queues work must trickle it into a shared
> service. Deployed: Core 14:33, page server (box build). Committed 2026-11-27 as 3a70578b.

> 🟢 **2026-11-26 (night) A PROJECT'S REPLIES ARE CITABLE SOURCES; CORE NO LONGER RE-CLASSIFIES THE WHOLE MAILBOX EVERY
> 3 MINUTES.** (1) Every sync tick spent 10–20 s of Core's loop (once 45 s) recomputing all 6,937 threads' inbox
> classification. Two causes, measured: the header backfill found the same two threads every tick (a draft later sent under
> a new id stays stored with no headers and Gmail no longer lists it), fetched them, counted progress and dropped the WHOLE
> mailbox's cached classifications; and the warm-up's newest-message lookup read every message of the namespace (bodies
> included) per 100-thread chunk — 110 ms a chunk, ~70 chunks. Now an unlisted stored message is read-as-nothing (as a 404
> thread already was), only the threads read are dropped (`smartCache.forgetThreadClassifications`; a change in who the owner
> writes to still reaches every thread through the correspondents' version in the key), and the lookup is a CROSS JOIN driven
> from each thread (`mapLatestMessageIdsForThreads`, same rows, 112 → 2 ms per 100; plan pinned by a test). On a copy, a warm
> pass over a cached mailbox 15.2 s → 2.1 s. LIVE after the 21:04 restart: the two threads left the queue on the first
> tick; the ticks after it (one with new mail) log no warm-up at all (under 1.5 s; was 10–21 s every tick). (2) The replies list of the evening entry is now part of the turn's numbered
> sources (`projectReplies` + `withProjectReplies`, after the Brain's excerpts, inside its fence, each [n] an
> `email-thread-…` citation checked against its own text); mail-server "not delivered" notices are not replies (2 of 15
> places). LIVE, 3 runs: BrowserOps, Lyzr, Snapvibr cited to their own replies, supported (run 3: 7 of 7 supported; before
> almost every chip read unsupported/partial and one run called tndrr's assignment round a rejection). STILL WRONG: Galoy
> called a rejection in 1 of 3, listed-but-"no rejection" in another; Grow2Grab listed that way once (9B, not inputs).
> (3) An address is read whatever atext comes before its @ (`careersY2xtaWNyb21lZC5jb20=@naukri.com` was "unknown sender";
> 2 of 14,743 headers). FOUND, NOT CHANGED: a naukri walk-in alert for a biomedical job was filed into the project on
> 23 Nov (model "yes"), and 18 bounce threads of the user's applications are filed (they are those applications; fine).
> The backlog pass finished: 482 items, 0 suggestions left, 8 declined (all reasonable). Pre-existing, not looked into:
> `tests/workspace-projects.smoke.mjs` gets 401 on create (auth; none of these files). Tests on the box: Core unit 2,951/0,
> tsc clean, projects/calendar-citations/date-check/email-ingest/email-brain-catchup/sync smokes; 20 mutants red (2 first
> survived or did not apply: the outer join without the namespace — test now pins the index — and a heredoc-mangled spec).
> RULES: a retry queue must remove what can never succeed, or "progress" repeats for good; invalidate the entries a change
> touched, not the namespace; a fact shown to the model must be citable, or the chips beside correct answers say
> "unsupported". Deployed: Core restarted 21:04. My test chats were removed from the project (user's yes). Committed 2026-11-27 as 3a70578b.

> 🟠 **2026-11-26 (evening) A PROJECT CHAT SAID "NO COMPANY REJECTED YOU" — FOUR HAD. NOW IT NAMES THREE, AND THE
> PROJECT HOLDS WHAT ITS SORTER LEFT WAITING.** Asked from "Internship applications" ("Which companies rejected my
> application this month?"), the chat searched `rejected`, then `not selected | not shortlisted | …`, and answered none.
> Lyzr, Snapvibr, BrowserOps and Rocketlane had said no, in words like "won't be able to take your application forward".
> FOUR CAUSES, each measured on the real mailbox. (1) The project chat reads only what is IN the project, and 313 emails
> sat as suggestions for good: a run may ask the model about 12 items, the first Find everything asked about 12, and a
> suggestion is never looked at again. Each sweep now spends what is left of its budget on suggestions inside the model
> band, newest first (`sorter.checkSuggestions`). Asked about 31 by hand, the model was right about all 31; on a copy of
> the database 37 runs filed 311 and declined 5 (~5 of the 311 are course / programme announcements). LIVE: running
> since 18:34 — Lyzr's and BrowserOps' threads filed in the first run; 164 → 247 emails by 19:05, 12 more a run (~231 left). (2) The model's
> "no" left no row, and the next sweep's rules-only pass suggested the item again 3 min later: now an automatic removal
> (`store.declineAutomatically`, source `model`, event `declined`), never touching a filed or person-decided item.
> (3) Lyzr answered from janani@lyzr.com in a thread of its own, to an application sent to hiring@lyzr.ai: new rule,
> "from an organisation you wrote to in this project" 0.6 (`match.orgOf`: the domain's own name, shared mail services
> and no-reply senders excluded; only addresses the user wrote to). On the mailbox: 6 threads, all the project's
> (6 Razorpay receipts dropped by the no-reply rule). Rocketlane stays out — that application was for a job.
> (4) Even with the mail in the project, the chat answered from the overview's TITLES with no tool call ("Update on
> your application – Lyzr AI" = "a confirmation"), and the Brain cannot find a rejection by meaning (Lyzr's reply scored
> −7.6 for the question, below unrelated threads; chunking and the rerank cap made no difference). Project turns now get
> `projectRepliesBlock`: the latest message of the 15 newest threads someone else wrote, sender, day and 400 chars,
> fenced as data (page context is capped at 6,000 chars, so not there). LIVE, 3 runs: BrowserOps, Lyzr, Snapvibr named
> with their reasons every time (before: none, twice). STILL WRONG: Galoy listed as a rejection every time (its last
> mail asks about a missed meeting — a thread waiting for a reply), Grow2Grab once (it invited an interview). Tried and
> NOT kept: "report what each message says, not what it might imply" in the block's header — Galoy stayed 3/3 and one
> answer listed every company first. Also: email search takes `a | b` / `a OR b` as alternatives (`lib/searchQuery.ts`,
> each still as written; plain words unchanged), and an empty search says it is no evidence of absence and to read the
> thread list (gateway + Hermes, same words); the calendar block's titles can no longer close its fence. Deployed:
> Core (18:57), harness gateway rebuilt on the box, Hermes `email_tools.py` on the box (old copy beside it). Tests on
> the box: Core unit 2,945/0, tsc clean, project/read-scope/routes/turn-memory/calendar-citations smokes, gateway 49,
> Hermes 32; 38 mutants red (2 survived first: a filter the band made redundant — removed; capital OR — test added).
> RULES: a budget per run must have a way to finish what it could not reach, or the remainder is decided by nobody;
> a model's "no" must be stored or the next rules-only pass undoes it; a list question over a set ("which companies…")
> is not a top-k retrieval question — give the model the set's recent content, or it answers from titles. My test
> chats ("bring-up check", "Which companies…") are filed in the project — the user may remove them. Committed 2026-11-27 as 3a70578b.

> 🟠 **2026-11-26 CORPORATE ANSWERS: THE CALENDAR REACHES THE TURN, A CITATION MUST HOLD ITS CLAIM, MAIL INDEXED AS RAW
> HTML IS INDEXED AGAIN.** After the user reconnected Google, "When is my Arkadhi interview?" was answered "I cannot find
> any information" beside the event in the synced calendar, then listed unrelated retrieved mail with [n] chips all reading
> "Supported 100%", one showing `<!DOCTYPE html PUBLIC …` and a screen of blank lines as its text. (1) The Brain holds files
> and mail, not the calendar, and the model opened the calendar only when told to: `lib/calendarMatches.ts` puts the events
> whose TITLE shares a distinctive word with the message into the turn (fenced, local times, "in 6 days"), Corporate only,
> never in a project turn; a capitalised name in the message must be in the title (given both interviews for "Do I have a
> Google interview?", the 9B said "Yes"). LIVE: both questions answered right. (2) `verifyCitations` checked only that the
> number named a source: now the claim's words must be in it (`claimSupport`, ≥ 0.4 supported, ≥ 0.2 partial), measured on
> stored eval answers — right e-mail 1.8–2.1% unsupported, closest wrong document 58–67% (was 100% supported for both);
> tool turns included (first left out; a live project turn with 3 tool calls then showed mismatched sources at 100%).
> (3) A text part that is really an HTML page was converted only for mail indexed after that fix:
> `email_brain_index.text_format` (+ `EMAIL_BRAIN_TEXT_FORMAT`) re-queued 1,532 of 6,916 threads once, all re-indexed clean.
> The mail catch-up now runs 100 a pass and keeps passing while batches come back full (≤ 50 a run), and the Gmail poller
> starts it without waiting (it used to hold the mailbox's tick): the last 490 took 3 min (was 25 a 3-min tick, ~3 h),
> Gmail sync unaffected; `email-brain-catchup.smoke` 10, 3/3 mutants red. (4) Tried and NOT kept: two longer no-answer lines in the grounded task ("do not list /
> describe the excerpts"). Held-out: listing in refusals 10 → 5, accuracy unchanged (91.7 → 92.4%), but answers carrying
> a citation 96.2% → 83–84% — any sentence added there drops the closing [n]. `turnGates.ts` is unchanged; Core restarted on
> it. (5) Search speed: GBrain's reranker on the box read 50 passages × 4,000 chars (7.7 s mean, p90 12.8 s on the real
> mailbox); `SHINRAI_GBRAIN_RERANK_MAX_CHARS` (new, read when used) = 2000 for the laptop GBrain → 4.8 s / 6.7 s, both
> labelled eval sets unchanged (pool 30 or 1,200 chars were faster and lost questions; corporate_rag_result.md round 5).
> The header search's e-mail query also searched `body_html` (283 MB) synchronously on Core's loop (2–6 s, 237 of 244 HTML-only
> hits were markup): now text only, newest first via `inbox_messages_ns_sent` (6–300 ms). Header search 10–19 s → 2–7 s with
> Brain results. Also fixed a 1-in-6 flaky rubric test (equal timestamps ordered by a random id; now rowid). Unit 2,933/0,
> GBrain backends 129, bring-up 30, 5/5 mutants red. RULES: a check that can only say yes is not a check — measure it on a known-wrong
> case (here: the same claim against another document); an eval judge model is not a stable refusal counter — count
> refusals deterministically; a fix to how data is stored must also reach the data stored before it. Tests (all on the
> box): unit 2,932/0, tsc clean, `calendar-citations.smoke` 4 (in the chain) + 10 related smokes green, 17/17 mutants red.
> Committed by the user at 13:38 while the trial wording was in `turnGates.ts`; its revert and the round-4 notes are not.

> 🟢 **2026-11-24 FACTORY: A FORMED PART IS ANY SECTION, NOT AN L — ONE GENERAL SHEET-METAL BUILDER (`kernel/factory_kernel/sheet_form.py`).**
> Every bent part was hard-wired as a single 90° L at every layer: the constraint graph wrote a fixed six-point polygon,
> the bend look asked for ONE flange, `bend_build` made one L and **dropped every hole of the plate**, and both emitters
> ignored the section and unioned two boxes (`leg_a`×t + t×`leg_b`) and `return`ed — so the angle, the radius, a second
> bend and every cut through a leg (incl. the ink-read flange holes/corners) were **dead code after that return**
> (verified by emitting one). Trays were five boxes that returned before their bottom holes were cut. `Z曲げ` was built
> as an L with a note. NOW: a section is a chain of legs (outside extents) joined by signed bends with inner radii — L,
> channel/コ, Z, hat, joggle, any angle ≤150°; the polygon holds the virtual sharps where the printed outside dimensions
> put them (bbox = the printed numbers, with or without R). `sheet_bend` is the FORMING RECORD beside the section's
> extrude (`legs`/`turns_deg`/`start_deg`/`radii`, additive; old `leg_a`/`leg_b` still read), no longer a "whole part" —
> so one IR can hold several formed parts. CadQuery gets true bend arcs (`threePointArc`) when the polygon is the op's
> section; DXF develops ANY section (bend deduction, K 0.33) with every bend line and leg holes placed on the blank.
> `SideCut` gained `plane: "leg"` (inclined legs) and `kind: "rect"` (windows). `bend_build.form_flat_plate` builds 1–2
> flanges on parallel plan edges (same way = channel, opposite = Z) and **carries the plan's holes/windows onto the web**
> (a hole in a bend zone is counted, never moved); vertical-edge flanges map as a rotation, never a mirror. The bend look
> now asks per edge (top/bottom/left/right): height, which way, printed included angle, + same/opposite for two
> (old answer shape still read). A text-built L for a sheet naming Z/U/hat keeps the plate it replaced
> (`flat_before_bend_repair`) and the look may rebuild it as the named section (only if it sees ≥2 bends).
> PROVEN ON THE BOX's own td-compile/td-render (no deploy): L+4 holes+window, channel, Z bar, 45° flare with a hole
> through the inclined leg, hat, KS-452's 70×66.5×2582 angle, tray with holes — all STEP ok, bounds = printed dims,
> volume = section×length − cuts within 0.1%. Tests: kernel 1788 pass (+30 new) + 2 known reds that are the other
> lane's unwired switches (FACTORY_ARC_FROM_INK / FACTORY_HOLE_MARKS); vision 1199 pass + 2 async tests that need
> pytest-asyncio; eval 49; api 34 + 2 (vision guard wants a live model); 11/11 mutants red. Also fixed on the way: the
> join now moves an inclined-leg cut with its part; verify counts a window/hole carried onto a web; the CAD-J planner
> lists every bend. RUN VISION TESTS FROM `vision/` (from `factory/` collection dies). NOT DONE: flanges on ADJACENT edges
> (non-parallel bends — trays stay their own op), text-only multi-bend reading. NOT COMMITTED.
> **DEPLOYED TO THE BOX THE SAME DAY (td-* rebuilt twice) AND MEASURED, before vs after, one job at a time.** The box's
> source differed from this tree in exactly the 15 files of this change, so the A/B isolates it. 🔴 **THE GENERAL
> QUESTION FOUND A NEW WAY TO BE WRONG ON THE ONE CORPUS SHEET WITH A BENT PART** (7013-DUY, "two strips and a
> bracket"): asked for every flange, the model listed the bracket's ONE 25 mm flange TWICE (top-down + bottom-up — once
> per view it is drawn in) and it was built as a Z, losing its ink-read R10/R20 corners and Ø6 flange hole. FIXED
> (`bend_look.corroborated_flanges`): >1 flange is built only when the sheet's WORDS name a multi-bend form (Z曲げ,
> U曲げ, コの字, ハット, チャンネル, channel…); otherwise one is kept (bottom edge first) and `flanges_reduced` records it.
> Re-measured live: "saw 2 flanges … building one" → L 25 mm → 5 cuts read from the views — identical to before.
> RULE: when a vision model enumerates things, it enumerates them PER VIEW — corroborate a count >1 with the sheet's
> own words before building it. The sweep was blind to formed parts (counted only rect/path plates and `features`
> holes): `eval/box_sweep.py` now counts side-cut holes, the plate a part was formed from (`plan_mm`), writes JSON
> lines (`FACTORY_SWEEP_JSON`) and retries a slow poll; 7013-DUY's expectation corrected 11 → 12 on the sheet (the φ6
> in the flange was never counted). RESULT: RK, 7131, 1823 unchanged ok; 7013 correct (L + 12 holes); hand sketch,
> 4586-HT, saddle photo unchanged (gap / gap / 1800 s pipeline timeout both times). KS-452: still not formed — 曲げ is
> in the joined text but NOT in the per-page text the bend gate reads, and its pages read as wrong plates (650×20 for
> the 2582 Z bar, gauges 16/25 vs a stated 3.2): an upstream reading gap, not bending. Vision 1211 pass (0 fail with
> `--with pytest-asyncio`), kernel 1788 + the 2 known switch reds.
> **SAME DAY, LATER — A BAR DRAWN BY ITS CROSS-SECTION IS NOW BUILT AS THAT SECTION (KS-452's L bar, live).** Two causes,
> both fixed: (1) page 3 draws `t3.2 L曲げ` as a 70×66.5 L outline + `ℓ=2582` (both garbled by OCR) and the reader built
> the OUTLINE as a flat plate 3.2 thick; the flange look only knows plan views. New `bend_look.ask_section` /
> `clean_section` + `bend_build.form_bar_from_section`: the model says which way each leg RUNS on the page (down,
> right…) — bends are computed here, not asked — plus thickness, a single printed length, and the numbers of a length
> chain (summed here; a chain of ≥5 terms wins, a shorter one is an abbreviated ditto pattern and loses to ℓ=). Built
> ONLY when the answer agrees with itself (its letter L/Z/U/hat vs its bend count and sign pattern) and is a bar
> (length ≥ 3× the section). Measured on the real pages: page 3 every field right; page 2's tiny Z beside an L bracket
> was called "L" with three legs → refused, nothing invented. Switch `FACTORY_SECTION_LOOK` (default on). (2) The child
> loop gave the bend hook only the PARENT's OCR slice of the page; the child's own reading had `一曲げ`. Now every
> reading of the page (`_bend_gate_text`). LIVE: "section look: bent bar — 70 x 66.5 mm section (L), t3.2, 2582 mm
> long from the printed length"; KS-452 errors 3 → 1 (`feature_count_underfit`: its 7 holes along the bar are not read
> yet), STEP bounds 2582. Also: `FACTORY_ARC_FROM_INK` / `FACTORY_HOLE_MARKS` wired in compose and an `api/tests/
> conftest.py` (vision guard off for API tests, as for vision tests) → kernel 1790/0, api 36/0, eval 49/0.
> STILL OPEN then (the Z is CLOSED 2026-11-25, below): KS-452 page 2's Z bar; plate gauges 16/25 vs 3.2 (K-034).
> **2026-11-25 — THE HOLES ALONG A BAR (KS-452's L bar, live).** Once a section is believed, one more small question
> about the face view (`bend_look.ask_bar_holes` / `clean_bar_holes`): size, count, which face (must equal exactly one
> END leg), distance to the bend edge and to the free edge (must add up to that leg), and the position chain. Measured
> twice on page 3: every field right except the chain (`31 420 '' '' '' '' '' 31` read as 31 + 420×5 + 31). THE COUNT
> AND THE BAR'S LENGTH DECIDE THE CHAIN: used as read if it has count+1 terms summing to the bar; else expanded as
> margin + (count−1)×pitch + margin only if that equals the bar; else NOTHING is placed. The kernel places them through
> their leg (`form_bar_from_section(..., holes=)`) all-or-none, refusing any that would cut a bend or leave the leg.
> LIVE: "7 hole(s) Ø5 along it (margin_pitch)" at 31/451/…/2551, 53.5 from the bend; STEP volume −439.8 mm³ = 7 × π·2.5²·3.2.
> KS-452 "~14 holes, 8 modelled" — the rest are on the plates and the Z bar. 8/8 mutants red (one survived first: a chain
> that sums to the bar with a different count — test added). Kernel 1790/0, api+eval 85/0.
> **2026-11-25 (later) — KS-452's Z BAR IS BUILT AS A Z (live).** Page 2 draws an L bracket ×4 ABOVE the Z ×1 and was a
> flat 650×20 strip. Five things stood in the way, each fixed and measured on the real page: (1) the bend gate: the OCR
> wrote `曲け` (dakuten lost) — now bend evidence — and the page triage's own `bent` family counts too (`_SEEN_FAMILY`);
> (2) the flange look offered a 125 mm flange that does not fit a strip — a BAR-LIKE plate (aspect ≥ 8) is now asked the
> section question instead; (3) asked for "the longest bar" the model MIXED the bracket and the Z, so the page is asked
> to LIST every bent part (`_BARS_PROMPT`) and the longest consistent one is taken; (4) a Z dimensioned on BOTH faces
> (125/70 left, 128.2/66.8 right) reads one leg twice and `70` as `170` — `reconcile_two_sided`: rows differ by t, both
> columns add to one height, ONE misread corrected, and the face view's own height chain (20+49+56+70 = 195) picks between
> the symmetric corrections; (5) the model's WALK of the Z came back "down 125, up 128.2, down 66.8" (a U-turn, refused)
> on every run while its letter, t, length chain and the numbers around the section were stable — `section_from_numbers`:
> the letter's own walk (L/U/Z/hat), each leg from the numbers on its axis (one leg: ≤2 faces, outside kept; stacked legs:
> the two-face rules; legs side by side, a U's walls, are REFUSED — the numbers cannot say which is which). LIVE: "built
> as the letter Z from the numbers around its section: [70.0, 69.7, 128.2]" → "bent bar — 70 x 69.7 x 128.2 mm section
> (Z), t3.2, 2582 mm long from the chain length". Section bbox 69.7 × 195 = the face view; STEP volume 6,240,490 mm³ =
> the IR exactly (two plates + L 419.69 mm² + Z 823.07 mm² × 2582 − 7 Ø5 bar holes − one Ø25 through the 25 mm plate).
> The operator is told the section was built from its letter (`section_read_by_model_note`, EN/JA). Sweep of the other
> six drawings identical to before (RK, 7131, 7013 still a 25 mm L with 12 holes, 1823 ok; hand sketch + HT the same
> gaps). Tests: section file 60, vision 1271/0, kernel 1790/0; 7/7 new mutants red (the side-by-side guard survived
> first — its test was refused earlier for another reason; fixed). RULE: when a model's DESCRIPTION of a shape is
> unstable but its READINGS are stable, build from the readings plus what the words name — and refuse the shapes the
> readings cannot place. FOUND, NOT FIXED: (a) the Z's 16 holes (Ø13, 4 groups of 4, staggered in TWO rows 20 and 69
> from the top of the 128.2 leg) — the model counts 12, its own chain locates 16, the reader knows one row, so the count
> guard places nothing; (b) a JOINED document drops every `sheet_bend` forming record (`combine_page_irs`, written when a
> bend op owned the whole solid; `emit_dxf` still develops only ONE) — the solids are right, but the joined DXF has no
> flat pattern for the bars and the sweep's `formed` is always [] on KS-452.
> **2026-11-26 — A BAR'S HOLES ARE READ FROM ITS FACE VIEW: CROPPED, COUNTED IN PIXELS, PLACED BY ITS PRINTED CHAINS
> (KS-452's Z, live).** MEASURED on page 2 (twice per setting): the model keeps every pixel it is sent (one token per
> ~32 × 32 px: 1150 × 1600 → 1,815 tokens), so detail is lost only where we shrink the page to 1,600 px. Whole page:
> 12 holes counted (16 drawn), wrong face. Face view alone at native resolution: both chains read exactly (17 along,
> 20/49/56/70 across), 16 counted. Enlarged 2×: 14. A later live run counted 14 on the same crop. So
> `vision/bar_face.py` gives each reader only what it does reliably. PIXELS find the face view (two long sides joined
> by drawn ends; an end is the line where the sides END, not a dimension line drawn beyond; nested boxes are inner
> lines), its hole marks (compact, 4–20 % of the box height, after long and dashed lines are removed), reject boxes
> that are text (other solid blobs > half the marks: the real header table had 144 per 155 marks) or bunched (spread
> < half the width), deskew by the sides' slope, and group the marks into columns and rows. THE MODEL reads only the
> two chains, on a native-resolution crop. THE STITCH: the along chain must place exactly one position per column
> (`_hole_positions`), the across chain must add up to the section's height (a side view), and the rows take its
> heights in order (monotone match). THE KERNEL (`bend_build._bar_hole_placements`) drills each row through the ONE
> vertical leg whose flat band holds the hole, and refuses ALL when none or two could. The whole-page answer is kept
> raw for its hole size (`穴は13φ` sits outside the crop); the stitch runs only when that answer says holes are drawn
> and its own placement is refused. Switch `FACTORY_FACE_VIEW_STITCH`. LIVE: KS-452 holes 8 → 24 (L 7, Z 16, plate
> 1), the 16 exactly where drawn (lower, upper, upper, lower per group); STEP without vs with holes 2,126,573.6 −
> 2,119,777.7 = 6,795.9 mm³ = 16 · π · 6.5² · 3.2. Tests: 21 new; 18/18 mutants red (clutter and specks survived
> first; the median-size rule proved redundant and was removed, as was a spacing rule that would reject dense
> perforation). RULE: show a vision model ONE view at the page's own resolution and ask it to READ printed numbers;
> never build from its counts — count from the pixels; never enlarge.
> **SAME DAY — THE FACTORY'S PROCESSING MOVED TO saveenas@192.168.30.53 (RTX A5000 24 GB; user: "it has a better
> gpu").** Its OS (Ubuntu 20.04, glibc 2.31) and CUDA 11.1 toolkit cannot run .206's venvs or build current llama.cpp,
> so everything is a container: `ops/shinrai-box-docker-services.sh` (llama.cpp commit 992cb503, the same as .206,
> built static for sm_86 in `nvidia/cuda:12.2.2-devel`; the Qwen files copied from .206 through the laptop, sha256
> equal; 3 OCR replicas + balancer and ingest from the repo's Dockerfiles; published on 172.17.0.1 only), then
> `ops/shinrai-factory-on-box.sh` as before. `--gpus` alone gave "Failed to initialize NVML: Unknown Error" (cgroupfs
> v1) and llama.cpp ran silently on the CPU at 5 tok/s; naming `/dev/nvidia*` fixed it: 95 tok/s vs 55 on .206,
> KS-452 152 s vs 278 s. 🔴 FOUND: THE SAME MODEL READS THE SAME PAGE DIFFERENTLY ON ANOTHER GPU — page 3 came back a
> 258 × 53.5 plate instead of a 66.5 × 70 outline, and the bar-like gate (≥ 8:1, made for page 2's 650 × 20 strip)
> never asked the section question: the L shipped flat. Gate removed (the section answer guards itself); test added,
> the old gate in a mutant is red. RULE: a gate on the SHAPE of a model's first reading is a gate on its noise —
> move the work to new hardware, re-run the corpus. Suites on .53 (throwaway td-api container): kernel 1759, vision
> 1286 (+ the tests that read repo files outside /app, green locally). Corporate's plane and the laptop's Factory
> tunnel still point at .206. 🔴 THE CORPUS SWEEP ON .53 IS NOT YET EQUAL TO .206 (same code): RK ok 4 holes, 7131 ok
> 6, KS-452 24 (same) — but 7013 FAIL 7 holes (.206: 12), 1823 FAIL 11 (.206: 14), HT 7 holes / 1 error (.206: 4 / 2),
> hand sketch 6 (.206: 2). OCR code and paddle versions are identical (OpenCV 5.1 vs 5.0); .53's ingest is the working
> tree's (hardening only: zip-bomb guard, pages closed, pixel cap), .206's an older copy. Suspected: the model's
> readings on another GPU (seen on KS-452 page 3). NOT YET DIAGNOSED — compare the two boxes' OCR text and VLM answers
> page by page before relying on .53 for the corpus.
> **DIAGNOSED AND FIXED THE SAME DAY — EVERY LOSS ON .53 WAS A DETERMINISTIC STEP UNDOING A CORRECT MODEL ANSWER.**
> The model's answers differ between the two GPUs (numerics flip greedy near-ties), and on .53 they were as good or
> better; three rules downstream were too narrow for a reading they had never seen. (1) 1823 page 1: the model wrote
> the 80 × 80 plate as a closed four-line `path`; the stated-hole search, hole marks, corner radii and bend look all
> require ONE `rect`, so they stepped aside (4 Ø5 holes, R5 corners lost). `kernel/factory_kernel/outline_rect.py`
> `canonical_rects`: a path/polygon whose corners are exactly its bounding box becomes a `rect` (same id), applied
> where `_bend_from_look` and `_read_plate_from_page` begin. (2) 7013's 18 × 500 strip: the model listed all 7 holes;
> the sheet's text says only `φ7 φ10`, so `feature_cap` expected 2, allowed 6 and cut 7 to 2 — blind to the `80`
> pitch chain the model read (and the pitch layout trusts). `_pitch_chain_count`: a linear value read ≥ 2× on the
> holes implies k + 1 holes, never more than fit ((n − 1) × pitch ≤ the plate's LONGEST span), so a runaway list is
> still cut. (3) 1823 page 2: the pitch layout laid a Ø30 bore + four Ø5.5 corner holes, all placed right, onto a
> 2-cell "chain" of the small numbers bound to h1/h2 and deleted three; its guard against shrinking read holes only
> recognised holes with NO position source, and the shared normalizer stamps every model hole `vlm_proposed` (the
> guard was dead). Now `""` and `vlm_proposed` both count as a reading; only `midline_default` stand-ins may be
> re-laid. Found by replaying the stored raw answer through the post-model steps one by one inside the container
> (`trace/extractions/*.json` keep `parsed`; stage traces keep no IR versions). RESULT on .53: RK ok 4 · 7131 ok 6 ·
> 7013 ok 12 (was 7) · 1823 ok 14 (was 11) · KS-452 24 · HT gap 7 holes (6 stated) · hand sketch gap 7 (14 stated).
> Tests: 16 new (kernel); 2 + 4 mutants red (one survived first: a single value counted as a chain — test sharpened).
> Suites on .53: kernel 1775, vision 1288 (+ the container-only file tests). The SAME code on .206: RK 4, 7131 6, 7013
> 12, 1823 14, KS-452 24, HT 4 / 2 errors, hand sketch 2 — identical to before the fixes. The boxes now agree on every
> passing drawing and differ only on the two known gaps, where .53 is nearer the stated counts; .53 is ~2× faster
> (KS-452 162 s vs 337 s). RULE: when a model's answer improves and the part gets worse, look downstream — a rule
> tuned on one model's habits is a rule about that model.
> **SAME DAY, LATER — "FIX THESE ERRORS": HT, KS-452's PLATES, AND WHAT THE HAND SKETCH STILL NEEDS.**
> (1) 4586-HT, two plates `6ᵗ-1` / `4ᵗ-1`: each child read its own note (44 → 6, 25 → 4) but the joined part shipped
> 6 / 6 — the note was written as a bare `thickness`, the join prefixed it to `p1b_thickness` (names no part), and
> `resolve` gave every plate the larger. `page_catalog._own_thickness`: a page's bare `thickness`/`t` becomes
> `<its one flat part>.t` before the join (rect/circle only; a formed part's extrude is its length). The model read
> HT's `4-5φ` spacings 90 and 56, parked them on `plate.d1`/`plate.d2` and placed the holes 60 × 30 apart
> ("estimated"): `hole_normalize.reconcile_grid_pitches` centres one model-placed 2 × 2 grid at exactly two values
> parked on the plate under non-geometry names, only when one axis assignment fits (or, both fitting, the one keeping
> the model's own wider/narrower order). A group named as a pattern (`h2` for `h2_1..h2_4`) is no longer an undeclared
> hole to locate (`ir_self_consistency.names_a_group`: it was placed as a 5th Ø5 in the bore). The note re-read prompt
> now names material notes with a raised t (`SUS304 (2B) 6t-1`): 6 / 4 on HT twice, still 9 / 9 on 3d_3_2 / 3d_4_1.
> HT's expectation corrected: the second plate is 170 × 125 (the sheet's 7, drawn 1.4:1; the note says so too).
> (2) KS-452 page 1, two plates dimensioned ONLY by chains: the model read 290 × 145 (no total of anything printed)
> with no holes, and 308 × 308 with one Ø25 "hole" (a chain's 25). NEW `vision/plate_face.py`, the plate version of
> the bar's face view: PIXELS find the outline (two horizontal + two vertical drawn lines; a hand-ruled side is kept
> as short straight runs — asked for runs as long as the side, KS-452's 308 plate had no outline) and the hole marks
> inside it (straight lines removed, NO gap-closing: closed, a leftover of the slanted top side joined the 7th hole
> and both were removed); THE MODEL reads the four chains on a crop of the PAGE around the plate (the part crop cut
> the top chain: 300 for 308); the stitch: a side's total is believed when two chains agree (or one agrees with the
> model's own side — a lone chain may run between holes, HT's 90), each mark takes the chain place nearest it as a
> SHARE of the drawn outline (sketches are not to scale), clearly nearest (≤ 0.8 of the next), no two marks on one
> place; the hole size from the crop, else asked once of the whole sheet (`穴は13φ`). Holes stamped
> `margin_pitch_chain`, sizes `chain_sum`; the model's guessed holes go, read ones stay. Runs first in
> `_read_plate_from_page`; where it settles the size nothing after re-tests it against the ink; switch
> `FACTORY_PLATE_CHAINS`; operator note `plate_from_chains_note` (carried through the join). MEASURED on the real
> crops, twice: 308 × 170 + 7 holes, 308 × 308 + 12, Ø13 from the sheet — exactly the sheet. Thickness: the OCR read
> the chain `74 80 80 74` as `n4 80 8t 14`; `t 14` was a "gauge" (a `t` glued to a number is now its suffix, it
> prefixes the next number only when nothing separates them) and `8t` a stock gauge (a bare `Nt` with no material
> word is now refused when it is one number of a row of numbers); a part CROP that read no thickness of its own now
> takes the one its SHEET's note states (asked once per page; a part's own note or a printed gauge always wins):
> both plates t3.2.
> (3) normaldrawing_2 page 2: two Ø4 holes laid out on the model's 130 plate stayed at y = 116 / 125 after the chain
> cross-check shrank it to 110 (`holes_off_plate`). The normalizer's off-plate re-lay is now its own step
> (`relay_off_plate_holes`) and runs again after any resize. The hand sketch's real gaps are shapes (chamfer, notch,
> diagonal slots, a stepped triangle, R corners) and two hole sizes on one plate — not built.
> FOUND, NOT FIXED: HT part 2's `10φ` read as Ø100 (the φ after a handwritten number reads as a 0; OCR reads none of
> the handwriting and the ink fit cannot size hand-drawn circles); HT part 1 is a channel (44 mm flanges, no bend word
> on the sheet) and is built flat.
> RESULT, full sweep on .53 after deploy: RK ok 4 · 7131 ok 6 · 7013 ok 12 · 1823 ok 14 · HT ok 6, no errors (6 / 4 mm,
> grid 90 × 56) · KS-452 ok — 308 × 170 + 308 × 308, 42 holes (7 + 12 + 7 + 16), plates t3.2 · saddle photo ok 7 (it
> had timed out earlier today) · hand sketch gap 7 of 14 (`holes_off_plate` gone). KS-452's expectation now counts its 42
> holes. Tests (all on .53): kernel 1892/0, vision 1324/0 + 4; 21 + 3 mutants red (the first pass had 4 survivors: two
> were stale tests in the image, two were rules the real crops showed redundant — outline-growing and piece-joining —
> and were removed; the rule that mattered, short straight runs, got its test). RULES: a number written as one
> dimension (`thickness`) must name its part before parts are joined; the model's PARKED readings (`plate.d1`) are
> evidence — tie them to what they measure before calling a position a guess; a size the sheet writes once for every
> part on it reaches each part crop, or the crops lose it; when a step resizes a part, everything laid out on the old
> size must be looked at again. (Committed and pushed to branch 2026-11-26 as 3eba67a7 / aa4d2430.)
> **THEN (user: "fix the issues … make the pipeline much better") — HT's channel and Ø10, KS-452 error-free.**
> (1) HT part 2's `10φ` read as Ø100: `plate_face.phi_read_as_zero` measures the ring DRAWN at the hole (Hough in two
> radius bands, a ring counts only if ≥ 90 % of its circumference is on ink — a sketch also yields 200 px phantom
> circles strung through its lines), at the scale of the plate's own outline (`outline_for`: the largest box within
> 1.4× of the plate's proportions and under half the image — the page frame on 1823 p2 was taken first). Corrected
> only for a size ending in 0, ≥ 20, taking ≥ 60 % of the plate's short side, when the size without its 0 agrees with
> the drawn one within 2× (agreement makes the stated size ≥ 5× too big, so no separate "contradicted" rule — a mutant
> showed it redundant). LIVE: "drawn about 10.2 mm" → Ø10; 1823's Ø30 bore never a suspect. Switch
> `FACTORY_DRAWN_HOLE_SIZE`. (2) KS-452's `feature_count_underfit` ("~52 called out" vs 42) was ten of the model's
> dimensions about hole ids it never made or that the chain lane replaced: once the chains place every drawn mark,
> those are parked `_superseded` (the cross-check's convention). (3) KS-452 plate B still took `8t` as 8 mm: the OCR
> also lists the chain a number per line (`n4 80` / `8t` / `14`); a token alone on its line between lines of bare
> numbers is now a column of numbers. Measured on every stored job's text: only KS-452's 14 page texts change
> (8 → none), 125 others identical. Both plates t3.2. (4) HT part 1 is a CHANNEL with no word for it: the bend look is
> now also asked when the part's own note replaced a model "thickness" ≥ 3× the gauge and ≤ the short side (HT: 44
> vs 6 — the flange height); the plan view's flange WALLS are found in pixels (`plate_face.drawn_bend_edges`: a second
> line within 1.5 gauges inside an edge, measured from the hand-ruled outline itself; 3 gauges took HT's hole-row
> centre lines for walls); two flanges are built when their walls are drawn (7013's bracket shows at most one), and
> when the plan draws walls on ONE opposite pair the flanges go there at the height the model gave — the model said
> one 44 mm flange on the BOTTOM edge. LIVE: 150 × 44 channel, 6 mm walls with bends, 90 long, its 5 holes through
> the web. (5) Two bugs that appeared once a joined document held a formed part: the verifier took the FIRST
> extrude (the channel's 150 mm length) as the material of the other plate's Ø10 (`hole_smaller_than_material`) —
> now each hole is judged against the flat body it sits in; and `resolve`'s one-plate rule read the channel's own
> OCR `.t` (6) as the drawing's reading for the other plate (4) — now another body's `.t` is not this one's.
> RESULT, full sweep on .53: 7 / 8 as before (RK, 7131, 7013, 1823, HT, saddle, KS-452 ok; hand sketch gap) — KS-452
> now with NO errors, HT formed correctly with no errors. Tests on .53: kernel 1824 + 87 repo-layout / 0, vision
> 1365 + 1 / 0; 14 + 1 mutants red (3 survived first: one redundant rule removed, two tests sharpened).
> NOT DONE — the hand sketch (normaldrawing_2): page 1 stacks parts ① and ② vertically and the splitter only splits
> side-by-side parts (so ② is set aside); ① has a chamfer and a notch (not rectangles: the outline finder needs
> rectangles); part ③'s Ø4.2 holes are not dimensioned at all; the slots are diagonal. Each is a lane of its own.
> (Committed and pushed as d749cd24 / 881a1c7c.)
> **THEN — THE HAND SKETCH'S STACKED PARTS: SPLIT CORRECTLY, READ WORSE; BUILT, MEASURED, LEFT OFF.** The page look
> counts its parts right (page 1: 2, page 2: 3) but nothing rules them apart and the OCR reads no circled number.
> NEW `vision/stacked_parts.py`: the model reads the circled numbers (how many, in what order — its "how far down"
> put ⑤ between ④'s header and ④'s drawing, so positions are NOT used), pixels find rows of white across the page
> (the photo's dark page edge, down every row, is left out — page 1 had no white row until it was), and the cuts are
> the white bands that leave a part in every piece (never a lone header line: `MIN_PART` 4 %) through the most
> white. Asked only for pages the look counted ≥ 2 parts and no other splitter split. MEASURED live: cuts right on
> both pages (① | ②; ③ | ④ | ⑤), twice; KS-452 (no numbered parts) never split. BUT the parts built from the crops
> came back worse than the whole page: ① became a Ø70 disk, no crop got one hole (the whole page had ①'s three),
> ②'s stepped outline had an impossible arc — sweep 7 holes → 0. So `FACTORY_STACKED_PARTS` defaults OFF (back to 7
> holes, checked live). Known limit, in the code: a header can still be cut off when the white under it is the widest.
> Tests: 10 for the splitter (3/3 mutants red).
> **WHY THE CROPS CAME BACK WORSE — DIAGNOSED FROM THE STORED ANSWERS, AND IT WAS NOT THE CROPS.** (I first wrote that
> ①'s crop got an empty answer; wrong — that was ⑤, correctly: it draws no part.) The model read each crop as well as or
> BETTER than the page: ③ 110 × 110 (the page: 130 × 130), ④ 12.9 × 12.9 t3.2 + M8 (the page never read ④), ⑤ "no
> geometry", ① its notch (a `path`). What it did on ①, ③ AND on the whole page 2 alike: it measured holes (`8 → h1`,
> `20/70 → h1..h9`) and never listed them; on whole page 1 it happened to list three (at guessed diagonal positions —
> the "7 holes" were mostly wrong). Then three things after the model: (1) every answer carries the skill's
> `hole_position` clarify, so `ok` is false and the child takes the degraded route through the hybrid merge, where
> (2) a φ > 50 in the OCR "promotes" the part to a disk unless a READ RECTANGLE stands against it — the OCR read ①'s
> handwritten `20 | 70` as `2O 70` ("Ø70"), ①'s traced path had no protection, and the disk replaced it (the page,
> read as rectangles, was protected). FIXED in `merge._apply_ocr_to_ir`: a path or polygon the reader traced is a
> reading too, and a lone φ does not replace it (`test_a_traced_outline_is_not_a_disk.py`, 3 tests, the mutant red).
> Measured: of every stored job on both boxes, only that split run had a disk built over a model's outline. Re-run
> alone, ① now keeps its outline (still 110 × 121 where the sheet says 110 × 110). (3) The holes can be placed by
> nothing: the OCR garbles `φ8.2穴` as `5$827`, so no size; the re-ask (`undeclared_features`) refuses an id the model
> sized only with a LINEAR number (the 7098-TN rule); and the chain lane (`plate_face`) finds no outline, because it
> takes only a plain rectangle and ① and ③ have a chamfered corner (① a notch too) — and their plates are full of
> text whose φ glyphs are circles the size of ③'s Ø4.2 holes. The log line "named holes filled from page OCR (9 ids)"
> printed though nothing was filled; it now says how many were (0 of 9 here). The split stays OFF. NEXT: the chain
> lane for a plate with cut corners and text inside it (① 3 holes and ③ 4 of 6 stand on printed chain places; ③'s
> other two Ø4.2 sit mid-span, undimensioned), then ②'s arc, then ④'s centred M8.
> **THEN (user: "Yes, build it") — A PLATE WITH A CUT CORNER IS READ FROM ITS CHAINS; AND EVERY SINGLE PART'S STEP
> HAD ITS HOLES OFFSET.** (1) NEW `vision/plate_outline.py`, asked only where `plate_face` finds no rectangle
> (`NO_RECT_OUTLINE`) or the model traced the outline (`_one_traced_plate`; every rect-only step is skipped after it).
> PIXELS: the outline is the white its lines enclose (`outline_faces`: ink thickened 1 px, `approxPolyDP` 1.2 % — exactly
> ③'s 5 and ①'s 7 corners, a 4-corner face is `plate_face`'s and refused); each side's dimension line is the course of
> line pieces nearest it that COVERS 60 % of the side with drawn line (first measured by extent: two 40 px extension
> stubs 900 px apart beside ① were taken for its right dimension line), and its ticks are the strokes across it.
> THE MODEL reads the four chains and the hole callouts with counts (one question, `plate_outline_chains`; asked "exactly
> as written with its decimals", ①'s φ8.2 came back 8.2, not 8). THE STITCH: a chain whose ticks (both ends within 6 % of
> the edges, or the interior ones only) number its terms gives each tick its millimetres; every corner and hole takes the
> tick it LINES UP WITH, clearly nearer (≤ 0.5×) than any tick of another value, within 6 % of the side — nothing by
> proportion: ①'s top chain puts `20` at 360 px and its bottom chain `11` at 335 px, so a corner on the bottom edge is
> read against the bottom chain (`_corner_values`: corners sharing a vertical edge share x, and a group on the top or
> bottom side uses that side's chain). A hole is a drawn ring on a crossing of two tick lines: Hough in a window round
> each crossing, the circle refined within 3 px to the ink (③'s lower Ø7.9 was fitted 0.82 inked; refined, 1.0), ≥ 0.85
> of it inked, the OUTERMOST at the crossing (the ⊕ hole's crossed lines make a half-size false circle inked 1.0 — without
> this ① got no holes); text sits beside the holes, off that grid. Sizes: the rings fall into drawn sizes (a step over
> 1.4×) and each takes the printed diameter that keeps every size at one drawing scale; a diameter repeated beside its
> holes is the same holes (largest count, not the sum: the model listed `φ4.2 ×3` and `φ4.2` again), a callout no ring
> matches is recorded (`callouts_not_matched`: ③'s `φ7.9` misread as 2.9), a printed hole no tick places is counted
> (`unplaced`), never laid out. The model's one outline becomes a polygon of the placed corners (same id), `chain_sum`
> w/h, the model's guessed holes go, its hole dimensions are parked. LIVE, twice each: ① 110 × 110 with the 11 × 11
> notch and the 20 × 20 chamfer, 3 × Ø8.2 at (20, 90), (90, 90), (90, 20); ③ the chamfer, 3 × Ø7.9 + 1 × Ø4.2 exact, 2 Ø4.2
> unplaced. (2) 🔴 **`emit_cadquery`: `part.faces('>Z').workplane()` starts at the PREVIOUS workplane's origin — after
> the first `.center(...).hole()`, that hole's centre — so every hole after the first was cut at the sum of the offsets.**
> Measured on td-compile (CadQuery 2.4): a 100 × 50 × 5 plate with Ø10 at x = 20, 50, 80 → 24,214.6 mm³ (two holes) vs
> 23,821.9; a Ø100 disk with four Ø8 lost one; on the corpus the saddle photo's STEP carried 2,548.5 mm³ of uncut holes.
> Every single-part flat plate with more than one top-face hole or countersink/slot/pocket (RK, 7131, the saddle) had a
> wrong STEP; joined documents cut at absolute positions and were right; the sweep counts IR holes, so it never saw it.
> Fixed: `TOP_FACE` = `workplane(centerOption='ProjectedOrigin', origin=(0, 0, 0))` and absolute positions. After: all
> exact, the saddle's new STEP = its IR to 0.0 mm³. (3) `verify`: a parked reading (target cleared, `*_superseded`)
> names no shape and is no longer a `dimension_mismatch` (① had 9). (4) `_thickness_from_sheet_note` also reaches a
> polygon this lane built (any other polygon is a bent section whose extrude is a length). (5) The operator note and the
> join carry cut corners, every hole size and the holes left unplaced. (6) `eval/box_sweep.py` counts a polygon extruded
> by a gauge (≤ ¼ of its size) as a flat plate. RESULT, full sweep on .53 (split still OFF): RK, 7131, 7013, 1823, HT,
> saddle, KS-452 unchanged; hand sketch 7 → 9 holes and NO errors (verify 1.0): ① exact, ③ chamfered with its 4
> dimensioned holes — still a gap (14 stated: ② and ④ not read whole-page, ③'s 2 mid-span). Tests on .53: kernel 1835 +
> 74 repo-layout / 0, vision 1393 + 3 / 0; 17/17 mutants red (5 survived first: two tests drew the wrong shape —
> redrawn; the corner-wobble filter and a group-count guard proved redundant on the real crops and were removed).
> FOUND, NOT FIXED: the OCR reads ③'s handwritten corner mark `R5` as `1t p5`, a bare `1t` the last-resort stock-gauge
> scan takes as 1 mm and the size-note re-read then defers to (the real jobs still ship 3.2 via the sheet note).
> RULES: a check that counts what the IR says cannot see what the CAD script builds — measure the solid; read a sketch's
> positions off its own ticks, not as shares of a drawing that is not to scale. (Committed as ab412170.)
> MEASURED AFTER THE PUSH, the split ON (`FACTORY_STACKED_PARTS=1`, a throwaway copy of td-api, removed after): cuts
> right again (① | ②, ③ | ④ | ⑤); ① and ③ as above; but ②'s stepped outline is `outline_rebuilt` (an ERROR: its
> impossible R3 arc), ③ ships 1.0 mm (the `1t` misread above wins over the sheet's t3.2), ④ 12.9 × 12.9 t3.2 without
> its centred M8 — 7 holes, verify 0.55, against the whole-page read's 9 holes, no errors, right gauges. The split STAYS
> OFF; to turn it on: ②'s arc, the bare `1t`, ④'s `中心にM8タップ`.
> **2026-11-27 (user: "Yes, fix them") — ③'s 1 mm AND ④'s M8 FIXED; ② LEFT HONESTLY FLAGGED; THE SPLIT-ON MEASUREMENT
> WAS CUT SHORT BY ANOTHER USER OF THE BOX.** (1) `merge._beside_a_callout`: the last-resort stock-gauge scan no
> longer takes a bare `Nt` that runs straight into a feature callout (`R5`, `p5`, `C5`, `M8`, `φ8`; not `x`, a size) —
> ③'s `1t p5` was the leader arrow and `R5`. Census of every stored job text on both boxes: two readings change, both
> wrong ones (this sheet 1 → none; an old KS-452 text 14 → none; the saddle's lone `3.2t` unchanged). With no gauge in
> the text the size-note re-read answers (it read t3.2 for ③). (2) `plate_face.centre_thread_hole`, the plate reader's
> LAST step and only if nothing placed a hole: ONE plate, ONE thread in the model's `thread_specs`, ONE ring drawn at
> the centre of the plate's drawn outline (≤ 12 % of its short side off, drawn within 2× of the thread's size as a
> share of the plate — a small ring at ①'s centre was 0.43 and is refused) → a hole at the exact centre, NOMINAL size
> (the pipeline's convention), `ink_measured`, soft note `tapped_hole_at_centre_note` (EN/JA); switch
> `FACTORY_CENTRE_THREAD_HOLE`. The outline is found with the cut-corner face finder at a lower floor (`min_share`
> 0.5 %: ④'s square is 2 % of its full-width crop). LIVE pixels on the real crop: Ø8 at (6.45, 6.45); ① and ③ refused.
> (3) ② is NOT fixed: its outline needs the two 3 mm flats the model does not read and a reader for 1.6 mm steps on a
> sloping hand-drawn edge (~10 px); the face finder smooths them and the chains (`right: [1.6]`, a partial chain)
> refuse its height. It stays `outline_rebuilt` (a review error), never a guessed shape. Tests: 3 + 8 new; 10/10
> mutants red (one first had to be sharpened: "another body" was a second rect the rect count already refused).
> Suites on .53: kernel 1838 + 74 repo-layout / 0, vision 1401 + 3 / 0. Sweep, split OFF (deployed): unchanged — 7 of
> 8, hand sketch 9 holes no errors (the two fixes act only on crops). Sweep, split ON (throwaway `td-api-ab`): RK and
> 7131 identical, then 7013 failed at 24 s and every later job got 503 — at 11:08:24 box time `td-api` and
> `shinrai-vlm` were stopped by hand (docker events; another account had just logged in; the GPU then read 0 MiB).
> Restarted on the user's yes (GPU idle; `docker start`, model loaded at 7.5 GB). A second split-on run lost its own
> container mid-sweep (exit at 11:26:05, cause unread — my script removed it in the same second, with its log): the
> A/B script now keeps the sweep's unbuffered output, the container's log and exit state, and copies the jobs with
> `docker cp` (`scratchpad/ab_split_on.sh`, output in `~/temp_data/ab_out`). THE THIRD RUN, all eight drawings,
> split ON vs OFF: RK, 7131, 7013, 1823, HT, saddle, KS-452 IDENTICAL (KS-452's unnumbered stacked page: "numbered
> parts []", not split); the hand sketch reads FOUR parts instead of two — ① exact (7 corners, 3 × Ø8.2), ② 1.6 thick
> and flagged `outline_rebuilt`, ③ exact and now t3.2 (the sheet note, no `1t`), ④ 12.9 × 12.9 t3.2 with Ø8 at its
> centre — 8 holes against the whole page's 9, which counted ①'s two slots at guessed positions (the crop's answer
> did not list them) and silently set ② and ④ aside (verify 0.55 against 1.0: the honest flag on ②, L-018).
> `FACTORY_STACKED_PARTS` NOW DEFAULTS ON (`0` reads such a page whole). (Committed and pushed as 9f28d8b0 / 0a7966a1.)
> **2026-11-27 (later; user: "fix the issues") — ② IS READ EXACTLY, ON A SECOND LOOK.** ② is a 90 × 91.6 triangle
> whose foot steps down 1.6 mm twice (`10 | 20 | 30 | 20 | 10`) and whose two sharp ends are cut off by 3 mm flats,
> each `3` written on a little bracket; R3 at both. The first look refused it, for four measured reasons: its left
> chain `90 | 1.6` "disagreed" with the right side's `1.6`, which dimensions only the right END; the coarse
> simplification smooths the 25 px steps away (6 corners); the photo leans (the foot falls 0.058 px/px, the upright
> side 0.043), so the foot's two levels overlap across the plate; and the whole-plate question never lists the
> flats' `3`s (top `[]`, right `[1.6]`, while the right bracket alone reads `[3, 1.6]` 3/3). NEW
> `plate_outline.second_look`, taken only when the first look refuses: simplify at 0.006 and drop any corner on the
> line through its neighbours (a hand's wobble: ② had one, 3 px off a 120 px edge, on no tick); stand the outline
> upright by its own edges (`edge_shear` / `deshear`: length-weighted median slope of the near-horizontal and of the
> near-vertical edges, kept apart, since a hand rules each its own way); find the short brackets beside the ENDS of
> the sides in pixels (`short_lines`: a straight line under 0.6 of the side, a stroke CROSSING it at both ends — a
> numeral, or a `3` written touching the bar, crosses at most once — one end at an outline edge); and ask the model
> for the numbers of THAT bracket, boxed in red on the plate (`boxed_b64`; a tight crop read the same, 3/3, but needs a
> margin that fits where the numbers sit: ②'s `1.6` is 100 px right of its bracket, a title line 40 px above the
> other). In every stitch now: a chain far shorter than the longest on its axis (< 0.5) has no vote on the side's
> total (`axis_total`); a lone chain is believed when its own ticks run edge to edge (`spans_edges`); a short chain
> is counted from the edge it is drawn at (`partial_anchors`); THE EDGE VALUES GO BY WHERE A CORNER GROUP IS DRAWN — a
> group with a corner on a side takes that side's value, a group on no side takes no edge's value (the left chain's
> `90` tick is drawn 15 px below the foot's upper level: the lower level's corners stood as near it as the edge, the
> upper level's within a pixel); two drawn corners that read as one point refuse the outline unless one is a wobble.
> In the IR: the model's R3 arcs are built square and said (`rounded_corners_square`, operator note EN/JA, carried
> through the join); a repair recorded against the outline that was replaced (`arc_chord_repair`,
> `outline_rebuilt_from_extent`, from which verify raises `outline_rebuilt`) goes with it. MEASURED on the real crop,
> one reading given to old and new: ② 90 × 91.6 with exactly its 13 corners; ① and ③ identical to before (7 corners
> + 3 × Ø8.2; 5 corners + 4 holes, 2 unplaced). No second look when an axis has no chain at all (seen live: one was
> taken, with its model questions, for a part read with none). Tests: 10 new (vision) + 1 (kernel); 17/17 mutants red
> (2 survived first: "both ends crossed" and "the nearest bracket only" each masked the other — the nearest rule
> removed, since every bracket at an end dimensions something, and a decoy line added to the test sheet). Suites on
> .53: kernel 1839 / 0, vision 1414 / 0 (the repo-layout tests apart; 3 of them are red on the unmodified image too).
> 🔴 FOUND ON THE SWEEP, AND IT WAS LAST ROUND'S: with the numbered parts read apart (the default since 9f28d8b0)
> the hand sketch stopped at `needs_clarify` and built NO STEP — the split-on A/B job of that round (2e72cf7d) too;
> missed, because `eval/box_sweep.py` reads plates, holes and error codes from the IR and printed four right parts
> and no error. Two causes: ⑤ is a pipe described in words under its number (`t1.6 x 16 x 16 x 760`), its crop read
> `no_entities` + `complex_drawing`, and both the parent's per-page clarify and the join's copy of each IR's clarify
> carried `no_entities` into the document — the one code `blocks_geometry` reads as "no solid to build"; and ②'s
> `path_geometry_invalid` (raised by verify on the model's path before the outline lane replaced it) stayed. FIXED:
> `factory_pipeline._clarify_of_parts` — a part that gave no body while another part of its page did keeps none of
> its own clarify, in its IR too (the join still names it: `parts_without_body` -> `part_not_modelled`); a page read
> whole is its only part and keeps every word, as does a page none of whose parts gave a body.
> `plate_outline.without_replaced_outline_clarify` — what verify said of an outline the lane replaced
> (`path_geometry_invalid`, `outline_rebuilt`, `outline_self_crossing`) goes with it, from the IR and from the part's
> list. `box_sweep.py` now prints `step=yes/NO (status)` and fails a drawing that built no solid. Tests 5; 5/5
> mutants red (one survived first: a page-was-split condition the body rule already implies — removed).
> SWEEP on .53 after both fixes (deployed): EVERY drawing `ready` with a STEP — RK, 7131, 7013, 1823, HT, saddle,
> KS-452 unchanged; the hand sketch 4 parts, no errors: ① 110 × 110 (notch, chamfer, 3 × Ø8.2), ② 90 × 91.6 (13
> corners; live log "on a second look …, short lines top [3], right [3, 1.6]; 2 rounded corner(s) built square"),
> ③ 110 × 110 (chamfer, 4 holes, 2 unplaced), ④ 12.9 × 12.9 + Ø8 — 8 holes; STEP volume 63,536.9 mm³ = the four
> outlines × their gauges less their holes, to 0.1 mm³; clarify only `plate_from_chains_note`, `pages_modelled`,
> `part_not_modelled` (⑤).
> **THEN (user: "Yes, build it") — ①'s TWO DIAGONAL CUT-OUTS ARE PLACED BY THE CHAIN PRINTED ALONG THEM.**
> `切抜 1.6×20×2`, on the diagonal from the notch's corner (11, 11) to the Ø8.2 at (90, 90), dimensioned by a chain
> `10 | 20 | 30 | 20` drawn beside them — by hand, in TWO strokes at 6.4° and 1.9° off their axis, so no tick reader
> could follow it. NEW in `plate_outline` (`slots_along_a_chain`, run after either look succeeds): PIXELS find the
> slots (`drawn_slots`: closed thin shapes inside the outline — long ≥ 2.5 × wide, 0.08–0.4 of the plate; MEASURED
> 117 × 32 and 114 × 38 px; the callout's leader, a long open stroke, is not one), the one axis through them
> (`slot_axis`: centres on a line, each within 8° of it), the plate's KNOWN points on that axis (the stitch now
> returns `known`: every corner and placed hole, px with mm — the notch corner 4 px off, the hole 9 px) and the
> chain beside them (`chain_beside`: straight pieces within 10° of the axis, more than a slot's width off it, all on
> one side; it runs from 7 px before the notch corner to 1 px past the far slot's end); THE MODEL, shown the chain
> boxed in red, reads its numbers and the slot callout (`[10, 20, 30, 20]`, 1.6 × 20 × 2, three times in three); THE
> STITCH (`place_slots`): the chain starts at ONE known point, and its positions are the slot ends in order along
> the axis — accepted only when there are exactly two per slot drawn, the callout counts the slots drawn, every slot
> spans the callout's length, no slot lies behind the start and the chain ends at the last slot; a chain read from
> its other end is turned round; the direction in mm is through two known points on the axis, either side, never
> the drawn angle (the sketch's own scales give 47.3° for 45°). The slots replace any the model drew
> (`position_source: margin_pitch_chain`, so no `slot_position` note); the operator note says they are cut with
> round ends (CadQuery `slot2D`; the sketch draws square ones), carried through the join. MEASURED on the real crop:
> centres (25.142, 25.142) and (60.497, 60.497) = 11 + 20/√2 and 11 + 70/√2, 1.6 × 20 at 45°; ② and ③ find no slots
> and are unchanged. Built on td-compile: the slots remove exactly 100.64 mm³ = 2 × 31.451 mm² (a 1.6 × 20 obround)
> × 1.6. Tests 19 (vision) + 1 (kernel); 19/19 mutants red (one survived first: "slots on one line" can only be
> tested with three slots — two define the line; case added). Suites on .53: kernel 1840 / 0, vision 1433 / 0 (the
> repo-layout ones apart). SWEEP on .53 (deployed, live code = this tree): every drawing `ready` with a STEP; the
> seven others' volumes identical to the run before; the hand sketch 10 holes and slots (8 + 2), its solid
> 63,436.24 mm³ = the run before (63,536.88) less exactly the two slots' 100.64; slots in the joined IR at
> (25.142, 25.142) and (60.497, 60.497), 1.6 × 20, 45°. The sweep's new "no solid built" check first fired on
> five correct drawings: it stopped waiting when extraction ended, while the job was still `rendering` — it now
> waits through `emitting` / `rendering` too (fixed in the tree; NOT on the box, see below).
> 🔴 **2026-11-27 ~15:38 IST: `~/temp_data` ON .53 WAS DELETED — not by this session.** A second `saveenas` login
> (pts/8, 15:26, from 192.168.51.121, an Antigravity IDE server active at 15:32) was on the box; the home folder
> changed at 15:38; nothing this session ran removes it. Gone with it: the Factory's model files and llama.cpp
> build (`shinrai-vlm` mounts `~/temp_data/models/qwen35-9b` and `llama.cpp/build/bin`), the build sources
> (`src/`), `factory.env`, the compose files, every `factory_src_backup_*.tgz`, the sweep inputs and hand crops.
> STILL RUNNING at 15:56: td-api (code in its image; jobs in a docker volume), td-compile, td-render, ingest, OCR,
> and shinrai-vlm (its deleted files stay open until it stops). Any restart of shinrai-vlm, and any redeploy, fails
> until the folder is rebuilt (`ops/shinrai-box-docker-services.sh` + `ops/shinrai-factory-on-box.sh`; the models
> come from .206 through the laptop). NOT rebuilt: the user's call — someone may have removed it on purpose.
> **REBUILT THE SAME DAY (user: "Yes, rebuild it").** `factory.env` and `compose.override.yml` exist nowhere else, so
> they were read back from the RUNNING containers before anything restarted (`scratchpad/reconstruct_env.py`): the
> compose file maps `KEY: ${VAR:-default}`, td-api holds each KEY's value, and only the 14 values that differ from
> the compose defaults were written (600; values never printed) — the override sets the `td-*` names and images.
> Proof: `docker compose config` from the rebuilt files gives td-api's 97 settings with 0 different and 0 missing.
> llama.cpp source (commit 992cb503, 0 files off its git index) and the two model files (sha256 equal to .206's)
> streamed .206 → laptop → .53 (~6 MB/s; 18 min for the 5.7 GB model). The sweep PDFs and sweep files re-uploaded
> (md5 equal). The OCR balancer is the one file the OCR containers mount from the folder: the working tree's copy
> carries ANOTHER lane's uncommitted change (busy-is-not-down health), so the copy the running balancer still had
> open was written back instead (md5 equal) — the box runs what it ran. The llama-server build then FAILED from
> fresh source: inside the build container llama.cpp cannot tell its own version, fetches the "latest" web UI from
> Hugging Face, and that UI does not match commit 992cb503's asset list (the old .53 build had come with .206's).
> Fixed: .206's `build/tools/ui/dist` copied into the source's `tools/ui/dist` (70 files, md5 equal; the build
> uses it before any download), and `ops/shinrai-box-docker-services.sh` now refuses to build without it and STOPS
> when the model server fails to build or start (it had carried on to OCR/ingest and printed OK).
> 🔴 **THEN SOMEONE TOOK THE FACTORY OFF .53, DELIBERATELY.** Docker's own events: at 16:35:57 all nine of our
> containers (td-api/render/compile, shinrai-vlm, -ocr ×4, -ingest) were killed and destroyed in one second — four
> minutes after the restart, while this session was only reading files; at 16:45:50 the llama build container was
> killed and this session's SSH connections were closed in the same second. The Docker daemon did not restart (up
> since 2026-10-09), the box did not reboot (up 50 days); the second `saveenas` login (192.168.51.121, since 15:26)
> was still on. Left as it stands, NOT rebuilt again: `~/temp_data` (as rebuilt: models, llama.cpp + UI, factory.env,
> override, sweep inputs), the images (td-*, shinrai-ocr/-ingest) and the jobs volume; NO containers — the Factory
> on .53 is DOWN. The Factory on .206 is up (td-api healthy, :8009 answering) with code from before 2026-11-27.
> Whether to stay on .53 is for the user and whoever else uses that account.
> **AT ~18:30 .53 REFUSED THIS LAPTOP'S KEY** (the same key still logs into .206): our line was taken out of the
> account's authorized keys. **THE FACTORY IS BACK ON .206** (user: "Use .206 for now"; and "keep everything secret
> like temp file": everything stays inside `~/temp_data`, now 700, every `factory.env*` 600 — one backup was 664;
> throwaway containers `td-*`). Today's code deployed with `ops/shinrai-factory-on-box.sh` (wiring all ok); suites in
> a throwaway container: kernel 1840, vision 1435 (red only the repo-layout tests). SWEEP on .206 (2060 SUPER + 3060,
> about 2× slower than .53): RK, 7131, 7013, 1823 ok as on .53; the hand sketch identical to .53 (4 parts, 10 holes,
> STEP); the saddle photo TIMED OUT (25 min at 100 % of one core in td-api after the outline step; it has timed out
> on .206 before); HT 4 holes where .53 gave 6.
> **HT ON .206, DIAGNOSED AND FIXED (user: "fix the HT holes").** The same model on this GPU listed NO features for
> part 1: `90 → h1.center.x`, `56 → h1.center.y`, the same pair again on `h2` (sized nowhere), `h1.diameter 25.4`,
> `h3.diameter 5`. Three steps then lost the part's holes: (1) the re-ask (`undeclared_features`) skipped every id
> because each was described only by attributes — it took `h1.diameter` for a shape's `.w`/`.h` (`_size_kind`: a
> size is a bore's however it is written); (2) the re-ask could bring back one hole per id, and `h3` stood for
> `4-5φ` — it now asks for the printed `count` and takes a group only when every entry states the same count, there
> are exactly that many, all inside the part, no two within a diameter, ids `h3_1..h3_n` (all or none); (3) the
> named-hole fallback gave every id the SMALLEST size read, so the Ø25.4 bore became a Ø5 (`_own_diameter_mm`). And
> the shared pair: one centre given to two holes, one of them unsized, is where neither is — parked once on the one
> rectangle as `plate.d1` / `plate.d2`, the copies `*_superseded` (`ir_self_consistency.park_shared_centres`), which
> is what .53's model wrote and `reconcile_grid_pitches` places. MEASURED on .206's model with HT's crop, twice per
> wording: asked to "set count to the number printed" it listed four Ø5 entries with count 1 each; reworded ("count
> is how many holes that id's callout prints …"), count 4 on all four, bore Ø25.4 at (75, 45), the four at a 60 × 30
> guess that the grid step moves to the printed 90 × 56. Tests: 18 new; with the related ones 64 pass; on the old
> code every new check fails. RULE: a guard that tells shapes from bores must read sizes from the attribute as well
> as the type; a question that can return one answer per id cannot return a group the sheet prints as `n-φ`.
> Mutants: 15/15 red. DEPLOYED to .206 and re-swept (load 3–10 by then): HT ok — 6 holes, no errors, the Ø25.4 bore
> at (75, 45), the four Ø5 `pitch_centred` at 30/120 × 17/73, part 2's Ø10 (log: "located 5 feature(s) … h1, h3_1 ..
> h3_4"); RK, 7131, 7013, 1823 ok; KS-452 ok, 308 × 170 + 308 × 308, 42 holes, no errors (it timed out in the first
> sweep, at load 22: the other session's harness build at 500 % and another person's job); the hand sketch unchanged
> (the known gap). 🔴 THE SADDLE PHOTO BUILDS NO SOLID ON .206, three runs, before any model call:
> `service_unavailable` — ingest answers 503 because LiteParse's request to the OCR fails ("error sending request
> for url …/ocr") while the OCR server spends ~110 s on this 7306 × 5189 photo (an orientation sweep 0/90/270, then
> the Latin re-read; `logs/ocr3.log` 21:37:26 → 21:39:15). The same rendered page sent straight to :8829 answers in
> 11.6 s. Not this change (it never reaches the model); on .53 it passed. NOT FIXED: it is in the OCR/ingest lane,
> whose files carry another lane's uncommitted changes.
> The R corners (①'s four R5, ②'s two R3) are built square. RULES: a sweep that does not ask whether a solid was
> built cannot see the worst outcome there is; a part that has nothing to build must not speak for the document;
> what a check said about a shape goes when the shape is replaced. (Committed as 0f184ec2 on branch 2026-11-27.)

> 🟢 **2026-11-23 (night) PROJECTS: ONE FOLDER PER PROJECT ACROSS MAIL, FILES, MEETINGS AND CHATS — BUILT AND LIVE.**
> Plan and measured results: `docs/PROJECTS-PLAN.md`. Corporate only (403 elsewhere). Own tables (`projects`,
> `project_items`, `project_events`, `project_sweeps`; not the workspace runtime's). Items are sorted automatically with a
> visible reason (follows its parent thread/meeting 1.0 · project word in the title 0.9 / text 0.6 · listed person 0.8 ·
> learned person 0.5 · Brain reranker score · fast-model yes/no only for borderline items); ≥ 0.8 filed, 0.5–0.8
> suggested; a person's add/remove always wins and a removal is sticky. A sweep every 3 min (items active since the last
> look, 7-day overlap), Find everything on create/edit/demand, project ideas from inbox topics, a status note (genius), and
> the Assistant dock answering from the project's documents (GBrain `/search` now takes `document_ids`, 1..200, a longer
> list refused). Email attachments now record `origin_thread`. Meetings take `?meeting=`. FOUND LIVE AND FIXED: job alerts
> flooded a broad project (mailings never filed on words alone now); a project turn searched with the 40-line overview and
> GBrain refused it (422 — searched with the typed text now); Create waited ~8 s on a synchronous mailbox read. RULES:
> measure a sorter on the real mailbox before trusting it — the fixture said 7 of 7, the mailbox said 250 job alerts;
> a word's weight depends on how common it is in THIS mailbox; anything appended to a user's message must not reach a
> query with a length limit. Tests: BE 11 + routes 5, GBrain 755, FE 691. Created on the live system: the project
> "Internship applications" (keep or delete). NOT COMMITTED.
> **2026-11-24 — the Assistant's OWN tools are project-scoped too.** Core gives a project turn a read scope
> (`lib/projects/readScope.ts`), the harness gateway (`read-channel.ts` / `gateway.ts`, deployed + restarted on the box)
> sends it back on every read, and `/internal/read` limits mail, calendar, files and Brain to the project; an unknown /
> expired / foreign scope is refused, never widened. Live A/B, same tool: ordinary chat listed 3 HDFC alerts, project
> chat 0. Core smoke 5 (5/5 mutants red), gateway 43 (2/2 red). RULE: a scope that cannot be resolved must REFUSE the
> read — falling back to "no scope" silently restores the whole mailbox. NOT COMMITTED (either repository).
> **2026-11-24 (later) — four follow-ups found live, fixed.** (1) The model called a 22 Nov mail's "today" today: email
> excerpts' `Date:` lines are now local, with weekday and "N days before today" (`lib/relativeDates.ts`), plus one rule
> per turn that relative words in a message are relative to when it was sent. (2) "[476 conversations waiting…]" leaked
> into a project answer from the inbox briefing: project turns get no briefing; its lines lost the trailing bracket.
> (3) Hermes carries the read scope too (`runtime_hooks.py` + `shinrai_read/_read.py`; malformed → `rs_unusable`, which
> Core refuses). (4) "Not in your inbox" → "not in this project": scoped tool results carry a `searched` note and the
> turn a scope instruction. `calendar_propose` asks `busy=1` (every event's start/end only), or a project chat would have
> offered slots that clash with meetings outside the project. RULE: when you narrow what a tool sees, check every tool
> whose answer depends on what it does NOT see (free time is the absence of meetings). Found while proving that live:
> `calendar_propose` (both runtimes) gave only the first hour of each free stretch — an empty day = one slot, and the model
> told the user "only one available slot"; now it fills each stretch. And a project chat offered to "search your full
> inbox", which it cannot; the instruction + tool note now say only the Assistant page can. Details: `docs/PROJECTS-PLAN.md`.
> **2026-11-24 (evening) — a project turn remembers only the project** (user's call). Durable facts only from the
> project's own chats (`source_ref: chat:<id>`), open actions only on its own threads/meetings, no handovers
> (`lib/projects/turnMemory.ts`, `memory.ts` `MemoryScope`). Live: the project HDFC answer used no memory; ordinary chats
> unchanged. RULE: scoping a turn means its TOOLS and everything Core puts in its INSTRUCTIONS — list every context source
> (memory, workspace facts, actions, handovers, briefing) and decide each one. NOT COMMITTED.
> **2026-11-25 — 🔴 NONE OF THE PROJECT SCOPING REACHED THE BROWSER: TWO DOCKS PER PAGE.** Calendar, Meetings, Files and
> project pages mount their own AssistantDock (selected event / open document / `projectId`); the shell layout mounted a
> second one (`ShellAssistantDock`) at the same place and z-index, later in the page, so it was the one typed into. A
> project-page question went to `dock-projects-…` with no `project_id` (live: "2 memories used: handover, workspace"),
> page context never arrived, and a `dockAsk` to "calendar" ran in both docks. Since the preset-design port (`0de2f035`).
> Fixed (`lib/dockLauncher.ts`): a page dock registers while mounted (`registerPageDock`), the shell dock shows only while
> none is (`shellDockShown`, `useSyncExternalStore`). FE tests `pageDock.test.mts` 4 (5/5 mutants red), FE unit 714/0.
> RULE: every API-level proof of a page feature needs one run through the page itself — the API said "scoped", the page
> never sent the scope. THE THREE FOUND WITH IT, FIXED THE SAME DAY: (1) the logon run's PowerShell died before its
> first line (0xC000013A; one trigger, no retry → stack down 10:02–15:05). Measured after: the laptop sits at its commit
> limit (23.7/25.7 GB: Claude app 5.5 GB, Docker's WSL VM 3.8 GB, Chrome 1.3 GB) and PowerShell took 3 min 44 s to write
> its first line. The task now has a SECOND logon trigger at +5 min (`IgnoreNew` drops it while the first runs) and the
> boot script ends at once when this boot's marker says the plane already came up (`Get-ShinraiBootMarker`, written
> only on success; `-RunNow` clears it so a hand re-run still runs). Installed live; skip path seen live; two later
> reboots came up by the first trigger. (2) The status note is told today's date and each item's day + "N days before
> today" (`summaryPrompt(…, now, zone)`); live: the 22 Nov interview moved from Next steps to Recent activity — but a
> meeting whose date is only in an email's TEXT (KorInno, 16–17 Nov) was still offered as "confirm attendance".
> (3) `GET /chats/:id/turns` returns a user turn as typed (`typedByUser`); the stored turn keeps the fence for the model.
> Tests: note 3 (3/3 mutants red), history 1 (in `projects-turn-memory.smoke`, 1/1 red), bring-up 27 (incl. the new one).
> 🔁 **TESTS NOW RUN ON THE BOX** (user, 2026-11-25: "use server for processing"): `ops/shinrai-box-tests.sh sync | run`
> copies code only (no `.env*`, data, databases, venvs) to `~/temp_data/shinrai-check` in the repo layout. There:
> Core unit 2,893/0, page unit 714/0 (19 skipped), bring-up 27/0, the project/memory/turn/grounding smokes all green —
> the two Core tests that failed on the laptop were memory pressure. The page-server `next build` still runs on the
> laptop (needed 3 tries at 0.1 GB free).
> **"TODAY" IN AN OLD MAIL — EVERY INPUT IS NOW RIGHT; THE 9B MODEL STILL GETS IT WRONG.** Gateway email tools give each
> message `sent` ("Sunday, 22 Nov 2026 — 3 days before today") + a note (`sentDay`, 48 tests on the box, 3/3 mutants).
> Core's excerpts: the block opens "Today is Wednesday, 25 Nov 2026"; each Date line names the days its "today" /
> "tomorrow" meant; every today/tomorrow/本日/明日 in the text carries its day inline ("today [= Sunday, 22 Nov]", from
> its own message's Date line; quoted lines left alone). Core unit 2,895/0 on the box, 6/6 mutants red. LIVE, three runs
> of "When is my tndrr interview? Is it today?": the date is right every time, but 2 of 3 still say "it is today" and
> the third "it was yesterday" (3 days). RULE: when every input is correct and the answer is still wrong, more input
> will not fix it — the next step is a deterministic check of the ANSWER (a stated "today" whose date is not today).
> **BUILT THE SAME NIGHT — THE DATE CHECK** (`BE/src/lib/dateClaims.ts`, called in `agentRuntime.ts` beside the citation
> check). When the answer's "today / tomorrow / yesterday / 本日 / 明日 / 昨日" and an explicit date in it disagree, or the
> answer asserts "today" while a source it cites [n] meant another day by its own "today", ONE line is added under the
> answer (`> **Date check:** today is Wednesday, 25 Nov 2026. Sunday, 22 Nov was 3 days ago, not today.` / `The "today"
> in source [1] means the day it was sent, Sunday, 22 Nov — 3 days ago.`; Japanese for a Japanese answer). The answer is
> never rewritten; the note rides the canonical `message` frame, so the page shows it and the stored turn keeps it.
> Never flagged: quoted or negated words, "today is <today>", a date beside the word that agrees, a neighbouring
> sentence's date about something else (it must share a word), sources the answer does not cite. Tests: unit 5 (all live
> answers + 11 correct ones), `date-check.smoke` 3 through the real route (in the chain); 10/10 mutants red (one survived
> first — reading uncited sources — case added). Server: Core unit 2,900/0, moat-loop and the other smokes green
> (`ops/shinrai-box-tests.sh` now links the box's own Hermes for the moat test). LIVE, 7 runs: every "Yes, it is today"
> answer got the note (incl. "today, Wednesday 25 Nov" via its source), both correct answers got none; seen rendered as
> a quote block in the project dock. NOT COMMITTED.
> **2026-11-26 — THREE LEFTOVERS FIXED, AND NO PROCESSING ON THE LAPTOP ANY MORE** (user: "make sure every processing
> task is done on server only"). (1) Hermes's read tools gave the model Core's UTC: now local ISO + weekday + each mail's
> `sent` age + the "today means the day it was sent" note (`shinrai_read/tools/_time.py`; zone = `SHINRAI_TIME_ZONE`,
> which the bring-up now passes from Core's `SHINRAI_DEFAULT_TZ` exactly as for the gateway, else the box's zone). LIVE
> on :8801: `sent_at 2026-11-22T11:56+05:30`, `sent: Sunday, 22 Nov 2026 — 4 days before today`. Tests 31 (3 new; the
> test's import guard was narrowed — it had read our own missing module as "Hermes unavailable" and SKIPPED), 5/5
> mutants red. (2) The status note's items carry the distance of every date written in them ("16th November 2026 [= 9
> days ago]", `markDatesInText`; a year-less date counts from the day the mail was written). Live: "confirm attendance"
> is gone, but the 9B still writes "prepare for or follow up on the KorInno interview" from a mail whose own text says
> only "a meeting scheduled for now" — inputs right, model hedging. 3/3 mutants red. (3) The dock header said
> `project-prj_…`; now "Projects · <name> · N items" (EN/JA). 2/2 mutants red.
> 🔁 **THE PAGE SERVER IS BUILT ON THE BOX:** `bash ops/shinrai-fe-build-on-box.sh` (sync code → `next build` in the box's
> copy, ~70 s vs ~5 min + failures here → fetch only the output → `ops/shinrai-fe-swap.ps1` stops :3137, keeps the old
> build at `~/.shinrai/stack/next-previous`, swaps, starts via the one command, restores if /login does not answer;
> `--restore` puts it back). Proven twice end to end, 2 min each. Mutation runs too: `ops/shinrai-box-mutate.py` (spec
> in base64, run with the box's Hermes Python 3.12 — its system python3 is 3.5; matches CRLF files). Server results:
> Core unit 2,901/0, page unit 717 (19 skipped)/0, Hermes 31/0, bring-up 29/0, all smokes green. NOT COMMITTED.

> 🟢 **2026-11-23 THE MEET RECORDER WENT SILENT ON A WORD; EMAIL TIMES WERE UTC.** (1) The extension took ANY page text
> mentioning "transcript" (a menu item, a tab, a tooltip) for Google's "Transcription started" notice and then stayed quiet
> for the whole meeting — no question, no recording, no `lastError`. Reproduced in headless Edge with one
> `role="menuitem"` "Transcripts" (bar never shown; without it, shown at 20 s). Fixed in 0.2.3: control labels (menu,
> menuitem, tab, option, tooltip) are not notices (`content.js` `noticeText`), and Google transcribing keeps SHINRAI quiet
> only when SHINRAI can import it (`googleExpected`, a Workspace account) — on a personal Gmail it can never arrive
> (`logic.js` `nextAction`). Extension tests 87 pass, 2 mutants red; real browser: both cases now ask, and a full run
> recorded → Core → box ASR → correct transcript (the two test meetings were deleted). The user's Chrome must press
> **Reload** on the extension. The 15 Nov failures ("server did not answer") were Core being restarted mid-meeting: audio
> still unsent ~2 min after the meeting ends is lost. Not verified: the real Google Meet (needs the user's login).
> (2) Email's "Today's context", thread timeline and related events printed `starts_at.slice(0,16)` = the UTC clock
> ("09:30" for a 15:00 IST meeting); now `formatLocalDateTime` (`frontend/src/lib/emailFormat.ts`, 7 tests, 3 mutants
> red); FE rebuilt and live. Also seen: the Google login expired again (Testing-mode, weekly). NOT COMMITTED.

> 🟢 **2026-11-17 (midday) FULL CORPORATE BRING-UP CHECK: TWO REAL DEFECTS FOUND AND FIXED — THE ASSISTANT GAVE WRONG MEETING
> TIMES, AND A VANISHED VPN LEFT THE TUNNEL REFUSED WITH THE VPN BACK UP.**
> Asked to "start Corporate fully, everything must work". The logon task had already brought all 16 ports up; the check went
> past the port table: every Corporate route through Core's API, each page in the browser, live Assistant turns, and one
> upload → parse on the box → index → cited answer → delete round trip. All of that works.
> 🔴 **(1) The Assistant converted UTC to local time in its head, and got it wrong differently each run.** Core stores
> `21:00Z`; the gateway's `calendar_list` handed that to the model, which reported the same meeting as "09:30 UTC" on one run
> and "18:30 IST" on the next (it is 02:30 on the 19th in India; the Meetings page showed it correctly). Fix in the harness
> gateway (`gateway/src/tools.ts`, `localIso` / `localWeekday`): the read tools now write every time in the user's zone, the
> same zone as the run's clock line, with the offset in the value (`2026-11-19T02:30+05:30`) and the weekday; the UTC value is
> not sent beside it. Applies to `calendar_list`, `email_list`, `email_search`, `email_read`. A bare date (all-day) and a time
> with no offset are left alone. LIVE: three calendar questions and the Assistant page all answer "Thursday, Nov 19, 02:30–03:15".
> Gateway suite 41 pass (4 new), 11 of 11 mutants red; the suite's gateway now runs in `Asia/Tokyo` on purpose, because the
> laptop and the box are both in India and a zone that was configured but never passed on would otherwise pass by coincidence.
> 🔴 **(2) FortiClient ended its session at 11:36; the VPN was back at 11:49; the tunnel was refused until 11:53.** A VPN that
> vanishes removes the laptop's end and tells the box nothing, so the box's sshd keeps the dead session and with it the reverse
> forward's port (`127.0.0.1:13011`, added 2026-11-08). Every reconnect then fails `remote port forwarding failed for listen
> port 13011`, and `ExitOnForwardFailure` makes that one port the whole tunnel: models, parser, speech-to-text and runtimes all
> unreachable WITH THE VPN UP. It cleared after four minutes only because a probe touched the dead session; untouched it lasts
> as long as the box's TCP keepalive (about two hours). Fix in `ops/shinrai-laptop-plane-up.sh` (the generated `tunnel.sh`):
> each tunnel session runs a marker process named after this laptop (`shinrai-tunnel-<hostname>`, instead of `-N`), and before
> every connection the loop ends the sessions still carrying that marker (the marker's sshd ancestor, then the marker). Only
> this loop starts sessions with this marker, one at a time, so nobody else's session on the shared account is matched. The
> tunnel record now carries a revision (`TUNNEL_REV`), so a loop started by an older script is replaced on the next run — it was
> (`[restart] model tunnel`). Proven on the box against real processes and against a real sshd session with its own reverse
> port; cutting the live tunnel's ssh: every port answers again in 8 s, exactly one marked session. Bring-up tests 25 pass on
> the laptop + 1 that needs Linux and passes on the box; 12 of 12 mutants red.
> RULES: a model must be GIVEN local times, not asked to compute them (the same rule as "a model must be told the date");
> a test whose configured value equals the machine's own default proves nothing about the wiring; a reverse forward makes the
> SERVER's view of a dead client part of reconnecting — give every session an identity and end your own dead ones;
> a stand-in process in a test must outlive what the code under test is supposed to kill, or "it is gone" proves nothing
> (the first version of the box test passed for the wrong reason and failed for the wrong reason).
> NOT FIXED, the operator's call: the VPN itself drops (11:17, 11:25, 11:36 today); 43 "failed" files are password-protected
> PDFs from mail (correct; Files has Unlock); the Calendar page's "Suggested: decline the 4 PM sync… Sana is out" card is
> hard-coded sample text (`calendar/page.tsx:615`); Hermes (the rollback runtime, and Education/Factory) still passes UTC.
> Details: `docs/HARNESS-RUNTIME.md`, `ops/SHINRAI-ONE-COMMAND.md`. NOT COMMITTED (either repository).

> 🟢 **2026-11-17 ON THE HARNESS THE MODEL NOW SEES THE PICTURES OF SCANNED PAGES (the "text only" limit of 11-15 is gone).**
> Core always attached the retrieved pages of scanned documents to a run (≤ 6 JPEGs); the gateway dropped them, because the
> harness hands pictures to a model through an attachment service and the shipped one writes files. The gateway now brings its
> own (`gateway/src/attachments.ts`, `MemoryAttachments`): pictures live in memory while a run holds them, are dropped when it
> ends, and go into the user message in place, each after Core's label line; they count against the window when the conversation
> is fitted. Core is unchanged. Whether the model reads images is read from the model server's `/props` at start, like the
> context window (`page pictures 6`, or 0 = left out and the model told). LIVE, same test scan before and after (heading readable
> by OCR, shapes described nowhere in its text): before "I would need to view the actual image" (10,445 tokens in), after "a red
> triangle, a blue circle, three green horizontal bars" — all correct (11,287 in; ~840 tokens a page). A real multi-page
> question: 12,319 in, 38 % of the window. No picture on the box's disk, none in the log. Gateway suite 37 pass (11 new), 19/19
> mutants red; bring-up 23 pass. 🔴 **The first server build FAILED and I had not checked for it: the harness build type-checks
> TESTS too** (`tsc -b tsconfig.host.json` includes every package's `tests/`), and two older test files did not pass the new
> required settings; vitest does not type-check, so the laptop was green. The deploy swaps only after a good build, so the live
> gateway was untouched. RULES: before shipping harness changes, type-check the package's tests as well (a temporary tsconfig
> including `src` and `tests`); a capability that needs a service the deployment must not run (here: disk) can often be met by
> providing that service yourself in the form the deployment allows; ask the engine what it can do instead of assuming it.
> Not added: attaching your own picture to a chat message (no such feature in Core or the page). NOT COMMITTED (either repository).

> 🟢 **2026-11-16 (late night) THE ASSISTANT HAS A TRAJECTORY TAB — HARNESS FEATURES GO INTO THE ASSISTANT AS A LAYER, NOT
> BESIDE IT.** The user's correction to the entry below ("why have u added as it is harness shouldn't it be added as a layer in
> assistant?"): the framed harness app sits next to the Assistant with none of the user's data. So the harness's Trajectory view is
> now a tab of the Assistant page, on SHINRAI's own runs: three lanes (the model reading its prompt, writing, tools) over one row
> per step (your message, context given, each model step, each tool call, drafts, questions, citation check), with totals and a
> search. `projects/shinrai/shared/trajectory.ts` is ONE pure builder over the frames Core already emits, run twice on the same
> frames — by the page as they arrive, and by Core (a second tap beside the run journal), which stores the result with the answer
> (`chat_turns.trajectory`, additive, re-checked when read; the journal is pruned after a day). No runtime change, so Hermes
> products get it too. LIVE on a real Corporate run: 36 frames → 6 rows, stored == live (same rows and order, 2 ms apart), same 13
> rows after a page reload. Tests: Core 14, page 8, 30 of 30 mutants red; Core unit 2,873 (one unrelated timing test flaked under
> load and passes alone). Limits: no per-step token counts (the runtime reports the run's total), no system-prompt row, answers
> from before this show their text with "steps were not recorded", and a model step that wrote nothing is inferred from a gap of
> 250 ms or more before a tool call. RULES: when a user asks for a harness feature "in SHINRAI", they mean in the Assistant, on
> their data — build it from Core's own events, do not frame the other app; what the page shows live and what is stored must come
> from the same function over the same input, or they will drift. Details: `docs/HARNESS-RUNTIME.md`. NOT COMMITTED.
> **THE SEPARATE HARNESS PAGE IS GONE (same night, on the user's "Yes, remove it").** Removed: the sidebar entry and page (the old
> address is a 404), its frame allowance in the page's content policy, its texts and styles, the tunnel forward, table row and
> start step in the one command (16 ports UP, `:3080` closed), the box start script, the workspace document, and the plugin, patch
> file and backdrop in the harness gateway package (its 26 gateway tests still pass; the server copy matches the laptop source).
> The app is stopped on the box. Nothing was deleted: every removed file is in the git-ignored
> `salvage/harness-workspace-2026-11-16/`. A bring-up test now fails if the one command ever starts or forwards a harness web app
> again (3 of 3 mutants red). The harness GATEWAY on `:8811` — the Assistant's runtime — is a different thing and is unchanged.
> STILL TRUE, AND WORTH KEEPING FROM THE ENTRY BELOW: the box account is in the `docker` group (root on the box) and its home holds
> other people's work, so nothing with a shell may run under it outside a sandbox.

> ⚪ **REMOVED the same night — see the entry above. Kept as the record of what was built and why it was sandboxed.**
> **2026-11-16 (night) THE WHOLE HARNESS WEB APP IS INSIDE SHINRAI (Corporate → Harness), IN SHINRAI'S COLOURS, SANDBOXED ON THE
> BOX.** The user asked for every harness front-end feature (trajectory and the rest), not ports of single panels. The Harness page
> frames the REAL harness web app (`snh web`), so each panel is the harness's own component; a plugin in the gateway package
> (`…/gateway/src/workspace.ts`, `shinrai-workspace.patch.yml`) adds SHINRAI's palette, typeface and chat backdrop through the web
> server's two extension points, with no harness package modified. `ops/shinrai-box-harness-web.sh` runs it; the one command starts
> it, forwards it and counts it (`3080 harness-web`, 17 ports UP). 🔴 **THE FIRST RUN SHOWED THE BOX ACCOUNT'S WHOLE HOME FOLDER IN
> THE APP'S FOLDER PICKER, AND THAT ACCOUNT IS IN THE `docker` GROUP (root on the box).** The harness web server has no login and
> gives its user an agent with a shell. So the app runs in user+network+mount+process namespaces: no network (its `:3080` exists only
> inside; the way in is a 0600 unix socket the laptop reaches with `ssh -L 3080:<socket>`; the one way out is a socket to the model
> server), every real disk read-only, `/home` `/root` `/run` `/storage` hidden behind RAM folders, a RAM-only home, an emptied
> environment, and the namespace's root given up (a nested user namespace) before the app starts. No key goes in. Checked from
> inside and from the agent's own shell: `ls /home` → `saveenas shinrai`, internet `curl` exit 6, and with the harness's widest
> mode approved in its own approval card, `echo hello > /etc/…` still "Read-only file system". **ISHIZUE fails every turn without
> the harness memory program** (`gbrain`, off here: it keeps a store on disk) — "required configured tools are not installed"; a
> preset cannot be patched, so the start script derives a `shinrai` preset from the shipped file at every start (the four
> `mcp__gbrain__*` names removed) and stops if the file changes shape. Seen working: files, capability cards, skills, shell,
> to-dos, a background job, the question card, the approval card, the Trajectory tab, inside SHINRAI's page. **LIMITS, on purpose:**
> the workspace has NO SHINRAI data (no login → no tenant's mail, calendar, files or Brain; those stay on the Assistant page behind
> Core); nothing survives a restart; no internet inside (web, browser tool, account connections, installs); one model slot shared
> with the Assistant. Tests: bring-up 23 pass with 15/15 mutants red, page unit 678 pass, gateway package unchanged (31 pass).
> RULES: an app with no login and a shell does not get a port on a shared machine — it gets namespaces and a socket; check what the
> ACCOUNT can reach (groups, sockets, mounts) before running anything agentic under it; hiding with mounts is only real once the
> privilege that made them is gone; a required capability you switched off will fail somewhere else — send one real message
> before calling a composition working. Details: `docs/HARNESS-WORKSPACE.md`. NOT COMMITTED (either repository).

> 🟢 **2026-11-15/16 THE CORPORATE ASSISTANT RUNS ON SHINRAI HARNESS; HERMES STAYS UP AS THE ROLLBACK; `SHINRAI-START.cmd` STARTS
> EVERYTHING.** A new harness package (`SHINRAI-HARNESS/backend/packages/shinrai/gateway`) serves the runtime contract Core already
> used (`POST /v1/runs` + SSE, `/stop`, `/approval`, `/clarify`, `/health`), so **Core's code did not change**: ONE line decides it,
> `SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8811` in `BE/.env` (`:8801` = Hermes; same key for both).
> `ops/shinrai-laptop-plane-up.sh` reads that URL and, when it names `:8811`, starts the gateway on the box
> (`ops/shinrai-box-harness-runtime.sh`), forwards `:8811` and counts it in the plane. Each run is one fresh in-memory agent:
> Core's instructions plus ONE current-date line are the WHOLE system prompt, the conversation is replayed as real turns (fitted to
> the model's window, oldest exchanges dropped and said so), read tools go through Core's `/internal/read` with the run's tenant
> and are fenced untrusted, write tools only mint unsigned intents that Core signs (moat unchanged, 8 Corporate kinds ⊆ the frozen
> union), `clarify` asks the human mid-run. Mounted from the harness: model retry, token meter, tool-result pruner + compaction
> engine (pruning tested; its summarising step was never triggered in tests). NOT mounted, on purpose: bash, jobs, browser, MCP,
> code mode, attachments, document analysis, markdown brain, schedules, teams (shell / network / disk / stored sessions) and
> subagents, goals, todo, skills (unevaluated on one model slot); the harness web UI is not used because it talks to the harness's
> own host and session store, past Core's login, tenant wall, approvals and citations. Security: loopback-only listen and
> loopback-only read URL (refused at start otherwise), tenant-id format check, 8 runs in flight, 10-minute run cap. Nothing persists
> on the box (tmpfs home, no session store, no prompts in the log). Verified: gateway tests 26 pass, 18 of 18 mutants red, bring-up
> tests 22 pass (+3 wiring mutants red), and LIVE through Core's chat route — every Corporate tool (mail list/search/read, calendar
> list/propose, files list/read, brain search, all 8 mint tools, handover, clarify) plus the approval and clarify cards in the
> Assistant page. **Found and fixed on the way:** nothing told the model the date, so "tomorrow" was booked on a wrong day (Hermes
> injected a clock itself) — the gateway now appends one clock line per run; the composition assumed a 65,536-token window on a
> 32,768 box — the start script reads it from the model server; the plane table glued `fct-compile` to its role. **Limits:**
> Corporate only; text only (page images dropped — the harness carries images only through its on-disk attachment store); no web
> research (this box has no search service on either runtime); Gmail/Calendar show "Reconnect needed" until the Google login is
> renewed. RULES: a runtime swap that keeps the wire contract is a URL, not a code change — keep the old runtime running until the
> new one has been used for real; a model must be TOLD the date; never mount a capability you could not make fire once.
> **THE CONTEXT METER (2026-11-16)** — the harness's composer meter, in SHINRAI's colours: a ring by the send button (amber from
> 70 %, red from 90 %) with a panel, and a token line under each answer. The gateway reports `usage` + `context` on
> `run.completed` → Core sanitises (`BE/src/lib/runStats.ts`) and passes them on the EXISTING `run_finished` frame (no new event
> type) → the page shows them; Core also stores them with the turn (`chat_turns.run_stats`, additive), so a reload keeps them.
> First reading: a one-line question already fills 35–41 % of the 32,768-token window (instructions + grounding + tool list).
> Found on the way: the model server reports only NEWLY read tokens when its prompt cache hits, and the harness keeps cached and
> uncached input apart — summing only the uncached count showed 502 tokens of context for an 11K prompt. Verified: gateway 26 pass
> (22/22 mutants red), Core unit 2,859 pass (9/9 red), page suite 0 failures (6/6 red), live in the Assistant page incl. after a
> reload. 🔴 **CORRECTION to my own report of 2026-11-16 00:45:** the page server did NOT "stop after Ready" — it was never
> restarted. The detached relaunch appended to ONE shared log; the Core it had started earlier kept that file open, so the next
> launch's first redirect failed and nothing ran, while the launcher returned 0 and I read the old log tail as new. RULES: a
> relaunch writes to its OWN fresh log and is judged by that log's header and the port; a token count from a caching model
> server is cached + uncached.
> Details, the start file, update and rollback steps: `docs/HARNESS-RUNTIME.md`. NOT COMMITTED (either repository).

> 🔴 **2026-10-12 DOCUMENTS WERE READ INCOMPLETELY AND NOBODY WAS TOLD; NOW EVERY PAGE IS READ, PICTURES INCLUDED, AND A POOR
> READING SAYS SO.** User: the TPC brochure was "poorly extracted". Measured (word-level completeness probe, text layer + full-page
> OCR vs the index): 93.3% of visible words arrived; the rest sat in pictures. Fixed test-first, mutation-proven, live-verified:
> OCR concurrency was "all cores" against a one-page-at-a-time OCR server, so LiteParse silently DROPPED timed-out pages
> (`SHINRAI_INGEST_OCR_WORKERS`=2 + a bounded rescue pass); text inside embedded PDF pictures was never read (picture pass,
> `adapters/image_text.py`); the "sparse pages" alarm was a character count (an unread page is now blank, or a picture page nobody
> OCR-read); PPTX/DOCX/XLSX read notes, groups, charts, SmartArt, text boxes, headers/footers, comments and pictures; a document
> read while OCR was down was stored `done` forever (now `ocr_pending` + retry sweep + user-facing **Read again**,
> `POST /agent/files/:id/reread`); long OCR hit undici's 300 s header timeout (`postLongForm`, 20-min budget). Found live: a
> 22 MB / 78-page deck was refused (`ingest 413`) because the size cap was hardcoded and DIFFERENT in the BE (25 MB) and the
> sidecar (20 MB), and a file over the BE's own limit was a bare `500` (the global handler flattened body-parser's 413) — now ONE
> setting `SHINRAI_INGEST_MAX_UPLOAD_MB` (default 100) read when used by both, a real 413 with the limit, a clear UI message, and
> **Read again on a failed document**. That deck is handwriting: PaddleOCR returns garbage for it ("Heuard" for "Reward") and the
> card said "OCR" — the low-confidence safeguard was DEAD CODE (the adapter never passed the per-item confidence on; the 0.6 line
> was unreachable anyway). **Measured: printed pages 0.957–0.971, handwriting 0.755–0.806 → `LOW_OCR` = 0.85**, pages weighed
> by the OCR items behind them, weak pages named; the same line drives the Assistant's "low-confidence OCR" chunk cue.
> RULES: (1) a safeguard that has never fired has not been shown to work — find where its input comes from; (2) a limit that
> lives in two places will disagree — make it one setting read when used; (3) never let the global error handler flatten a
> client error into a 500; (4) a quality flag must be calibrated on measured good AND bad examples, and then checked on a
> document that should NOT trip it (the first rule flagged the printed brochure for a 3-item cover page); (5) "Read again" is
> for unread pages, never for a reading the OCR itself distrusts. HANDWRITING (K-038), same day: flagged, then BUILT — the box's
> vision model reads a handwritten page cleanly in ~6 s, so `BE/src/lib/weakPageVision.ts` reads exactly the pages in
> `quality.low_confidence_pages` and ADDS page-numbered chunks (`source_lane: qwen9b`) to the deterministic ones — never replaces
> them (their boxes are the citation substrate), a down model never fails the document. Off unless `SHINRAI_WEAK_PAGE_VISION_URL`
> is set — NOT `SHINRAI_QWEN9B_DOC_URL`, which switches on the replacing PixelRAG lane (which, as built, read only the first 20
> pages and replaced the whole index with them: fixed to refuse a partial reading). LIVE-VERIFIED: a 78-page handwritten deck → all 76 weak
> pages re-read, 365 chunks, the Assistant answered from the handwriting with a `supported` citation. The first live run FAILED at the Brain
> (503): the box's embedder (bge-m3, llama.cpp) has a 512-TOKEN physical batch, not the 8192 GBrain assumed, so one oversized chunk refused the
> whole document — fixed by honouring the engine's "too large" refusal (halve, embed, pool) AND capping vision chunks at 1500 chars. RULES:
> never let a lane that replaces an index run on a partial read; a limit assumed from one deployment (8K on the H200) must be read from the
> engine that is actually there — react to its refusal instead of a constant; fakes prove the logic, only the real box finds the deployment facts.
> Evidence: brochure
> 66 → 94 chunks, recall 93.3 → 95.3%, the certificate's Paper Id answered with a `supported` citation from text that exists only
> in an image; 9 flagged documents re-read clean; the deck refused → fully read and honestly flagged (mean 0.79). Ingest 796 pass
> (+1 known Windows ODL drill; `numpy` needed for the 5 eviction tests), BE 2356 + all smokes, FE unit/typecheck/build. Details:
> `STATUS.md`, `docs/pipelines/ingest.md`. NOT COMMITTED.

> 🔴 **2026-10-10 (late night) THE IMAP CLIENT AUTHENTICATED IN THE CLEAR WHEN THE SERVER OFFERED NO STARTTLS; FIXED. THE PROMISE
> DETECTOR WAS NEARLY BLIND; REWRITTEN.** `lib/imap/imapClient.ts` passed `requireTLS: true` (nodemailer's name — `imapflow`
> ignores it; its default is opportunistic STARTTLS), so a server without STARTTLS, or a MITM stripping it, was sent `AUTHENTICATE
> PLAIN` over an unencrypted socket. Found by `BE/tests/email-imap-wire.verify.mjs` (real `imapflow` + real sync loop vs the
> `hoodiecrow-imap` test server, implicit TLS and STARTTLS; run with `npm i --no-save hoodiecrow-imap`; 6 mutants red); fixed
> with `doSTARTTLS: true`, pinned in the chain by `tests/unit/imapClientOptions.test.mts`. The same run confirmed on a real
> server that `UID n:*` re-sends the newest message (the guard is needed) and that SMTP's `requireTLS` is real.
> RULE: a security option taken from another library's docs is a claim, not a control — watch the wire (or the effect) once.
> Separately: `unsupportedCommitments` caught 3 of 24 real commitments (a 9-verb list tested on the 3 sentences it was written
> from); now a corpus-tested vocabulary (73 commitments / 65 harmless, 28 mutants red, 27/30 + 28/30 on an unseen batch before
> tuning). `platform-ingest-gbrain.smoke` rotted since the auth boundary and is back in the chain; `SHINRAI_ASR_BEAM_SIZE`
> (default 5) is the speed lever for the final transcript. Details: `STATUS.md`.
> 🔴 **2026-10-11 MEETING MINUTES CUT THE TRANSCRIPT AT 20,000 CHARACTERS** (≈ the first 22 min of English speech), so the
> ending of any longer meeting — where decisions live — was silently missing. Now read in parts, noted, merged, written from
> everything (`meetingMinutes.ts`, `MEETING_MINUTES_NOTES_SIG`); a failing part gives the `[TBD]` review draft naming it.
> 13 tests, 9 mutants red, live on a 54k-char meeting: 6/6 planted facts. RULE: a silent `.slice(0, N)` on model input is a
> data-loss bug, not a limit — it needs a chunk-and-merge or a visible refusal. Cost: ~1 s per 1,000 chars.
> Same family, found by auditing for it: the exam answerability check read only the first 16,000 chars of the source and
> flagged questions from later text as "not inferable"; now overlapping windows merged ("not inferable" only if NO window
> derives it; a source past 8 windows is marked `source_partial`). 19 tests, 11 mutants red, live 75k-char source correct.

> 🟠 **2026-10-07 THE EMAIL READER DRAFTS REPLIES FROM THE BRAIN; TRANSCRIPTS SURVIVE A BRAIN OUTAGE; EVERY BRAIN SEARCH HAD BEEN
> CAPPED AT 5 s.** `lib/google/replyDraft.ts`: thread + Brain (files, mail, attachments, transcripts) → genius draft in the email's
> language, `[n]` per sourced fact, placeholders instead of guesses, figures checked, never accepting a requested qty/price/date;
> on request and ≤ 1 per poller tick in the background; the compose form shows the sources and will not prepare a reply with a
> placeholder left; sending is still mint → approve. `lib/transcriptBrainIndex.ts`: meeting/audio transcripts carry `meta.brain`
> and are retried and caught up; speaker renames re-index. Fixed: **`BE/.env` loaded after modules read settings** (the Brain
> search timeout never applied — now `src/loadLocalEnv.ts` is `server.ts`'s first import; `.env` timeout set to 30 s), IMAP
> mailboxes with no owner address, keigo requests not counted as asks, triage only after a successful sync. Live-verified until
> the box went away (~11:05); still owed: transcript → Brain → Assistant citation, a redraft after the last prompt change.
> RULE: a module must not read a setting at load time unless `.env` is already loaded — read it when used. Details: `STATUS.md`.

> 🟠 **2026-10-06 (evening) EMAIL + FILES REACH THE BRAIN EVEN WHEN THE GPU BOX IS AWAY; DIARIZATION ON; ASSISTANT CITATIONS NOT
> RE-VERIFIED (box unreachable from ~17:25).** The outage exposed the pipeline's behaviour without the box: every PDF/image 422'd for
> good (LiteParse reported the unreachable OCR server as "OCR failed"), a DOCX that parsed but could not be indexed was marked
> `done` with nothing in the Brain, and email threads synced meanwhile were never indexed. Fixed, test-first and mutation-proven:
> email threads go through a durable catch-up (`email_brain_index` + `catchUpEmailBrainIndex`, newest first, stop at the first
> refusal, every sync and tick). Documents that met a down service are `retryable` with backoff (5 min doubling to 6 h, 12 tries,
> `retryFailedJobs` every 5 min). The parser reads the text layer when OCR is unreachable and returns a retryable 503 for scans.
> GIF goes through the image lane and multi-page TIFF is read page by page. Attachments: 20 per message, TIFF/GIF/BMP, small
> screenshots, forwarded `.eml` read as documents. Diarization staged and attributed per word (S1/S2 by appearance).
> `GET /meetings/:id/transcript` unshadowed, with a route-uniqueness guard. IMAP connect resolves names (loopback via
> `localhost` was allowed). RULE: never `uv sync` a venv whose service is running on Windows — it uninstalls first and dies on a
> loaded `.pyd` (it half-removed the ASR venv today); add packages with `uv pip install`. RULE: a background job must not mark
> `done` what the Brain refused. Details: `STATUS.md`.

> 🟢 **2026-10-06 A REBOOT NO LONGER STRANDS ANYTHING — THE STACK AND THE UPLOADS IN FLIGHT BOTH COME BACK.**
> The first REAL reboot broke the logon task: Docker Desktop does not start at sign-in here (the operator's setting, left
> alone); the wrapper waited 5 min for it, `docker compose up` then blocked 26 min on the dead engine with the FE queued
> behind it, and the wrapper gave up after ONE attempt (plane INCOMPLETE, Corporate down ~40 min). Fixed: FE before the
> Factory stack; Factory skipped unless `timeout 20 docker info` answers; Docker waited for only when something starts it
> (`-Install -StartDocker` opt-in); an overrunning attempt is stopped and retried (its servers are NOT its descendants —
> measured); `--no-remote` once the box is up. The same reboot left a recording `transcribing` for good:
> `BE/src/lib/interruptedJobs.ts` now reruns, 5 s after Core starts, every file row still in progress that predates the
> process, from its stored blob (≤ 2 resumes, counted before the job can crash anything; no blob → `failed` with the
> reason; waits ≤ 15 min for the lane's service `/health`; recordings one at a time); meeting uploads record
> `asr_language`. `BE/src/lib/asrTranscribe.ts`: background transcriptions wait out the ASR's 503 "capacity reached —
> retry shortly" (≤ 20 min). Without it every recording resumed after a Core-only restart failed (the ASR is still
> finishing the dead process's request), and so did any upload made while another recording transcribed. Proven:
> 16 mutants red, full `npm test` green, and LIVE — kill Core mid-transcription → restart via the logon task →
> `[resume] 1 interrupted job(s)` + `[asr] transcriber busy (503); retrying` → done in 97 s → correct minutes (the first
> Meetings run completed end to end). RULE: a job whose status lives in a row must be resumable from what the row stores.
> TIP: restart Core detached from any terminal by stopping only the :3001 process tree, then
> `ops/shinrai-autostart.ps1 -RunNow` (~2 min, idempotent, also verifies and backs up). Found, not fixed:
> `BE/tests/platform-ingest-gbrain.smoke.mjs` 401s since the auth boundary (not in the chain). Details: `STATUS.md`.

> 🟢 **2026-10-05 (later) THE IMAP LOOP NOW HAS A REAL TEST; IT FOUND AND FIXED SIX DEFECTS IN HOW MAIL REACHES THE BRAIN.**
> `BE/tests/email-ingest-imap.smoke.mjs` runs the REAL `syncImapInboxOnce` + REAL `mailparser` against a stub mailbox
> (`tests/_imapflow-stub.mjs`, resolve hook; models "`n:*` always returns the highest UID") and a fake Brain that enforces
> GBrain's replace-on-reindex + doc-id rules. Fixed: a thread's Brain entry held only the LAST message synced (GBrain
> replaces per document id — always index the WHOLE thread, once per touched thread); the newest message re-processed
> every empty tick; thread ids over 256 chars / with control chars silently refused (now hashed); `last_uid` not reset
> after a `UIDVALIDITY` change; HTML in `multipart/mixed`/`related` gave an EMPTY body (mailparser leaves `text`
> undefined unless the HTML is the whole message); long threads dropped their newest messages. Gmail HTML-only mail leaked
> raw markup (`lib/htmlText.ts`). **`SHINRAI_SYNC_ENABLED` was 0 in `BE/.env`: Gmail is ONLY ingested by the poller, so a
> connected Gmail mailbox would never have been ingested — now 1, Core BE restarted.** Known limits (bootstrap coverage,
> no un-index on disconnect, no backfill after the kill switch) are in `docs/pipelines/ingest.md`. 14 new mutants red;
> BE unit 2207 pass; FE unit 513 pass. **Not verified:** a REAL mailbox; the IMAP WIRE protocol (stubbed); the anchor in a
> browser. RULE: a test that only ever passed has not been shown to detect anything — write the checks first, watch them
> fail, then fix. Details: `STATUS.md`.

> 🟢 **2026-10-05 THE EMAIL HOOKS ARE TESTED END TO END (loopback fakes) AND THE FAST LANE IS CONFIRMED LIVE.**
> `BE/tests/email-ingest.smoke.mjs` (`npm run test:email-ingest`, in the umbrella chain) runs the REAL Gmail sync →
> `getAttachmentBytes` → ingest job against fake Google/Brain/sidecar servers: stable ids + `thread_id` stamp, download
> once, type gate before download, re-sync downloads nothing, Corporate-only, kill switch, fail-soft + retry, IMAP
> attachment function. 13 mutants red. FE: the email-citation → Inbox link is a pure helper
> (`frontend/src/lib/emailCitation.ts`) with 7 tests incl. a FE↔BE prefix contract check. Fast lane `:8004` verified
> live (one Assistant turn = one E4B request). **Not verified:** a REAL mailbox; the IMAP wire protocol (imapflow); the
> anchor rendered in a browser. One unexplained `test:sync` flake (1 in ~35, not reproducible). RULE: mutate-in-place
> needs retried, hash-checked restores on Windows — a bare `finally` once left `sync.ts` mutated. Details: `STATUS.md`.

> 🟢 **2026-10-04 THE LOGON TASK NOW RUNS THE ONE COMMAND — a reboot restores everything (the old task had silently done
> nothing for four hours).** `ops/shinrai-boot.ps1` is a thin wrapper: wait for Docker → `ops/shinrai-laptop-plane-up.sh`
> **retried until the plane is complete** (the VPN is rarely up at logon; the command is idempotent) →
> `ops/shinrai-verify.ps1` → `ops/shinrai-backup-data.ps1`; log: `~/.shinrai/stack/boot.log`. Install:
> `ops/shinrai-autostart.ps1 -Install -ModelHost saveenas@192.168.30.206` (the box is saved to `~/.shinrai/model-host`).
> 🔴 **The old wrapper piped the bring-up through `| ForEach-Object`; the servers it starts inherit the pipe, so it never
> ended — and verification plus the data backup never ran (newest archive: 2026-08-30; the blob store has no second
> copy).** RULE: never run a child that starts daemons through a PowerShell pipeline and never `Start-Process -Wait` it;
> send output to files and wait on the launcher only (`Invoke-ShinraiBash`, `ops/shinrai-common.ps1`). Measured here:
> processes started inside a scheduled task survive the task finishing; `ExitCode` is empty on PS 5.1 unless `.Handle`
> is read first; `"$x:"` in a string is a 5.1-only parse error, so parse with `powershell.exe`, not pwsh.
> `tunnel_loop_alive` now checks the pid's command line (a stale `tunnel.pid` plus Windows pid reuse would have stopped
> the tunnel ever starting after a reboot). Verified by a real task run and stub-plane tests of the retry and timeout
> paths; 5 new regression tests (16/16), 14 mutants red. **Not verified:** a true cold reboot; VPN-down-at-logon end
> to end. **Open, the operator's call:** the backup is local only — no off-machine target chosen. Details: `STATUS.md`.

> 🟢 **2026-10-04 EMAIL → BRAIN → ASSISTANT IS WIRED (synthetic-verified; no real mailbox connected).** Synced mail now
> indexes itself: thread bodies as `email-thread-<id>` (`source_kind: "email"`) and document attachments through the
> same pipeline as a Files upload (`ingestDocumentBytes()` in `routes/ingest.ts`; `lib/google/emailBrainIndex.ts` +
> `emailAttachmentIngest.ts`), hooked into the Gmail poller and IMAP sync, fire-and-forget, Corporate-only,
> `SHINRAI_EMAIL_INGEST=0` kills it. Bounded: ≤ 5 attachments/message, inline + small images skipped, type gate before
> any Gmail download, dedupe by `att_<sha1(msg|name|size)>` (Gmail attachment ids are unstable). Every chunk is stamped
> `[Email thread_id: … | Subject: …]` because `email_send_reply_draft` needs a `thread_id` the model otherwise cannot
> see (it asked questions instead of drafting; now it mints a correct pending reply — moat intact, nothing sent).
> FE: email citations show "Open email thread" instead of loading a non-existent file. Live proof: Assistant answered
> from a synthetic email and a synthetic attachment, both `supported`. **Not proven:** the real Gmail/IMAP hooks and
> `getAttachmentBytes()` have never run against a mailbox; the FE link was typechecked, not seen. (The logon task used
> to restore only part of the stack after a reboot; fixed the same day, see the entry above.) Details: `STATUS.md`.

> 🟠 **2026-10-03 DOCS-VS-REALITY AUDIT + THE CURRENT SERVER IS `saveenas@192.168.30.206`, CONFIRMED
> LIVE; CORPORATE BRING-UP STARTED, BLOCKED ON A DROPPED TUNNEL.** Full account in `STATUS.md`'s top
> entry (same date). Short version: this branch (`feat/spark-role-bind-sku-packs`) carries **281
> commits `main` does not have** and is the real mainline — `main` is stale, not this file. The H200
> (`192.168.2.69`) was re-tested today and is still `Permission denied` (expired since September,
> unchanged). The model plane is `saveenas@192.168.30.206` (RTX 2060 SUPER 8 GB + RTX 3060 12 GB,
> Qwen3.5-9B-vision serving the "genius" role — **not** the 26B-A4B QAT this file's model doctrine
> below still describes; the saveenas box physically cannot hold it). Five top-level bring-up docs
> (`ops/SHINRAI-ONE-COMMAND.md`, `ops/SHINRAI-STACK-UP.md`, `docs/RUNBOOK-STARTUP.md`, `docs/
> getting-started/development-setup.md`, `docs/deployment/gpu.md`) still pointed at the expired H200
> / the old WS and were patched with dated banners to the current saveenas flow — none had been
> touched since before the September pivot. The documented `SHINRAI_ALLOW_DEV_LOGIN` bypass does not
> exist in `BE/src` at all (zero grep hits); only real `/auth/login` works now. The local dev DB had
> the retired demo principal (`user@shinrai.shristyverse.com`) enabled and the real operator
> disabled — backwards from the documented invariant — so a fresh `operator@shinrai.local` was
> provisioned via `SHINRAI_OPERATOR_BOOTSTRAP_EMAIL`/`_PASSWORD_FILE` in `BE/.env` rather than logging
> in as the demo identity. Running `ops/shinrai-laptop-plane-up.sh` brought the box fully up (verified
> live: vlm/embed/rerank/ocr/ingest all healthy, independently re-checked over a second SSH session)
> and brought GBrain/ingest/ASR/Core BE/Core FE/Factory-docker up locally clean — but the SSH tunnel
> back to this laptop dropped mid-run (`Connection timed out`, looks like a VPN/FortiClient drop, not
> a box problem) and took genius/embed/rerank + all three hermes runtimes down with it. The
> self-healing tunnel loop is still running and will reconnect on its own; hermes will not and needs
> a re-run once the VPN is confirmed back.
> 🟢 **Resolved, same session — Corporate is live and verified.** VPN returned, the tunnel self-healed,
> and a re-run of `ops/shinrai-laptop-plane-up.sh --no-remote` brought all 15 ports up with a clean
> Factory wiring check. **Separately found a real, unrelated bug**: Core BE's `better-sqlite3` native
> addon was built for Node 22 (`NODE_MODULE_VERSION 127`) but this machine's active `nvm` Node had
> drifted to **v24.21.0** (`137`) — every DB call, including login, threw `internal_error`. Not a
> tunnel symptom; would have blocked Corporate regardless. Fixed with `nvm use 22.14.0` +
> `npm rebuild better-sqlite3` (prebuild fetched cleanly, no VS Build Tools needed) + a Core BE
> restart. `projects/shinrai/.nvmrc` already pins `22` — it just wasn't being honored, and nothing in
> `ops/shinrai-laptop-plane-up.sh` calls `nvm use` before starting BE/FE, so a future `nvm` default
> bump will break this the same way again.
> Verified live in browser as `operator@shinrai.local`: Home, **Assistant** (real grounded reply
> through Hermes → Qwen3.5-9B on the saveenas box, 25 s, 1 memory used), Email (correct "not
> connected" fail-soft), Calendar (correct OAuth-not-configured fail-soft), Files (GBrain: 30 docs /
> 624 chunks / 93 % coverage) — all clean, no live errors. Full account: `STATUS.md` same date.

> 🟠 **2026-09-15 THE SHAPE FAMILY IS DECIDED FROM OCR TEXT AND NEVER FROM THE DRAWING — drafted, recorded, OFF.**
> `classify_part_family(ocr_text)` decides plate / disk / shaft / bend / tray from **strings alone** and never looks at
> the part. That is a judgement about SHAPE made without seeing the shape, on text that arrives as `ł3.2` when the JA
> engine transliterates a gauge callout. It is load-bearing: **Pipeline A branches on it**, so a shaft becomes a
> REVOLVE and a plate an EXTRUDE — a wrong family does not blur a number, it builds the wrong KIND of solid. The scar
> is already in the source: *"Disk/flange before shaft: concentric φ drawings used to become shafts or bends."*
> `page_triage` now carries a **`shape`** field on the call it ALREADY makes, so the answer is free. Asked in the
> vocabulary of what is DRAWN (`flat_plate` / `bent_sheet` / `l_bracket` / `box_or_tray` …), not in this taxonomy — the
> model should reason about the picture and the translation stays ours; `other` maps to nothing, never a guess.
> 🔑 **RECORDED, ACTED ON BY NOBODY.** `source_pages.family_disagreement` is written on every run;
> `FACTORY_FAMILY_FROM_VISION` is **`off`** (also `fill` — answer only where the text says `UNKNOWN` — and `on`).
> `UNKNOWN` is not rare where it matters: it is reached when almost no dimensions parse, the garbled-fax case.
> 🔑 **THE LINE, and it is not about cost:** vision for what something IS, deterministic code for where it is and
> whether it is right. A shaft LOOKS like a shaft. A coordinate does not — a model's own bbox scored **IoU≈0** against
> known positions on this stack, which is why the ink lane owns position and verify stays arithmetic.
> 🔑 An existing guard fired and was RIGHT to: `test_it_asks_for_one_word_not_a_drawing` pinned the triage schema as
> exactly three fields. It pinned a frozen LIST where the principle is "no geometry in the small question" — rewritten
> to assert scalars only, small enums, no coordinate-shaped names, ≤5 fields; mutation-proved with a `bbox` field.
> **GATES:** kernel **1543** · vision **947** · zero failures. Tracked as **K-037**.

> 🟢 **2026-09-15 A CHILD PART NOW KEEPS ITS OWN TRACE — the multi-part branch stops being unreadable.**
> Children ran with `NullRecorder()`, and that was the RIGHT first answer: a child writes the same `StageId`s as its
> parent into the same `{job}/trace/trace.json`, so the parent's recorder would have the last child overwrite the
> document's own trace. The cost was that a multi-part job produced **no stage trace for any of its parts** — and
> every multi-part drawing in the corpus sits at the bottom (rk01 0.3 · nam182 0.0 · ks452 0.0, against 1.0/1.0/1.0/0.9
> for the single-part ones). **All three holes found in this branch were dug out of source one at a time, because
> there was nothing recorded to read**: a child never offered the repair a single-page job gets (4th instance of
> registered-but-unreachable) · a joined document never verified · a joined document never repaired (9th instance).
> Now `{job}/children/page-01/trace/`, named with the id `GET /parts` already shows and the prefix `combine_page_irs`
> assigns, so a trace can be read against the part list. Fail-soft both ways — tracing off stays off
> (`FACTORY_TRACE=0` is ONE kill switch), no job dir or an unusable directory returns `NullRecorder()`.
> 🔑 **Raw model answers were never lost** and the first draft of this said they were: `recording()` is opened once
> in the PUBLIC wrapper, so a child's `extraction_record` blobs already landed under the parent — which is how ks452's
> children were caught returning `ha1`. What was missing is the reasoning BETWEEN them.
> 🔑 Also worth keeping: the left branch of the flowchart is **not** missing pipeline steps. A child is a real
> recursion, so 7–14 run inside each one. What the branch was missing is everything AFTER them — a joined document
> returns straight out of `_verify_joined_document`, reaching neither the Mechanical Review repair nor
> `finalize_verified`, and the API-level repair lives in `_refresh_verify_on_operator_ir`, the OPERATOR-EDIT path. So
> until 2026-09-15 a fresh multi-part job had **no repair available to it at all**.
> **GATES:** kernel **1543** · vision **947** · zero failures · 2 mutants proven red.

> 🟠 **2026-09-15 THE MODEL COUNTED THE PARTS AND NOBODY WROTE IT DOWN.** The crop is made BEFORE the vision model
> reads the part, and that ordering is right and measured — uncropped, part ②'s `4-φ9` leaks into part ①, and KS-452's
> unpadded crops read `272 × 200`, a guess. But it makes a wrong split **UNRECOVERABLE**: every lane after the crop
> reads the crop, so the model never sees the whole sheet again and can never say *"that was one part"*. And the split
> was decided by ink contours + OCR ①②③ markers alone while `page_triage` — which runs BEFORE it — already asks every
> page for `parts_drawn` and the pipeline kept only `kind`. `triage_pages_verdicts` now keeps the raw answer
> (`drawing_map` / `parts_drawn_map` are its two views); the count is recorded per page as
> `page_report.pages[].parts_drawn` and, when it differs from the ink, as `source_pages.parts_disagreement`.
> 🔑 **RECORDED, ACTED ON BY NOBODY.** `FACTORY_PARTS_DRAWN_VETO` defaults to **0**, because the corpus does not yet
> justify it — eleven drawings, eighteen pages, exactly ONE splits, so ink false-positives are rare, while turning it
> on risks undoing a measured win (KS-452: three flat rectangles → four parts on the strength of that split). Flipping
> it without a measured run would be the same mistake as reading a bare score (L-018). When on, the veto is
> **DOWNWARD ONLY** — it may withhold a split the ink proposed, never create one, so a model counting three where the
> ink found one changes nothing; no opinion never vetoes.
> 🔑 **A mutant survived the first test pass and is worth remembering**: writing the veto as
> `looked_parts != lone_page_parts` passes every obvious test, because no test exercised ink=2 / model=3 — the case
> that separates "downward only" from "any disagreement". Added; both mutants now red.
> **GATES:** kernel **1543** · vision **947** · zero failures.

> 🔴 **2026-09-15 A DRAWING WAS BEING READ BY A JAPANESE-ONLY OCR ENGINE, AND THAT ENGINE DOES NOT READ LATIN — IT TRANSLITERATES IT.**
> PaddleOCR-japan turns Latin glyphs into kana/kanji lookalikes **at high confidence**, so nothing downstream can tell
> a reading from a garbling. The OCR server's own code says so and gives the examples (`"macro avg"` → `"MaCrO コVB"`,
> `"0.608"` → `"ō.608"`), and on `452-260702-100-KS-452` page 1 `5φ穴` came back `Ｓゃ穴`. An engineering drawing is the
> WORST possible page for that engine — almost entirely digits, Ø, R, t and material codes with a little Japanese
> around the edges. **MEASURED against the server's own `prefers_latin_engine`: a typical drawing page scores
> `cjk_ratio 0.000`, a drawing carrying `穴は13φ` and `曲げ` scores 0.148, both under the 0.30 ceiling — while a
> Japanese covering letter scores 1.000 and is correctly left alone.** The server has had the two-engine `auto` path
> all along (primary pass, then ONE upright Latin re-read only when the page reads non-Japanese, kept only if it
> covers the page, fail-soft to primary).
> **`FACTORY_DIRECT_OCR_LANGUAGE` defaulted to `japan` and is set by NO deployment**, so that default applied
> everywhere — now `auto`. 🔑 **And the sidecar was already settled**: `h200-ingest-bringup.sh`,
> `phase0-box/start_ocr_ingest.sh` and `shinrai-box-plane-up.sh` all export `SHINRAI_OCR_LANGUAGE=auto`;
> **`shinrai-laptop-plane-up.sh` did not** — and that is the plane this session's entire corpus sweep ran on, so those
> numbers were taken with the JA-only engine on the ALWAYS path. Now set. The sidecar's CODE default stays `ja`
> because it serves Corporate and Education too; `auto` is a deployment choice.
> **NOT CHANGED, because they need a measured run and not a guess** (`docs/planning/known-issues.md`):
> **K-034** — `enrich_payload_with_doc_md` inserts the LLM reading at chunk 0 and KEEPS the garbled OCR chunks, and
> `ocr_text_from_ingest` joins them all, so every number-miner reads both; ks452 ships gauges of 16 and 25 against a
> stated 3.2. Keeping both readings is deliberate; what is missing is a measure of which to TRUST.
> **K-035** — three separate VLM looks at one page (triage · extents · doc fusion). Each is justified by the
> size-of-the-question rule, and merging small questions is exactly what `page_extents` was created to undo.
> **GATES:** kernel **1543** · vision **947** · zero failures.

> 🟢 **2026-09-15 FACTORY CAD: THE MODEL DECIDES WHAT A PAGE IS, AND A DEGRADED TUNNEL IS NO LONGER MISTAKEN FOR A REGRESSION.**
> **A PAGE THE TEXT CANNOT READ IS STILL LOOKED AT.** Page kind was decided from OCR text alone, which fails on exactly
> the pages that matter: `590-260625-9253-MH`'s page 1 scores under `DRAWING_SCORE_MIN`, so the record said
> `kind: document` / `drawing_pages: []` / `no_drawing_page_found` about a sheet that plainly draws a part. New
> `vision/page_triage.py` — a sibling of `page_extents.py`, built to the same rule that module proved (**ask for two
> numbers and you get two numbers**): show Qwen the page and ask for THREE fields, `{kind, parts_drawn, has_dimensions}`.
> A `form` that draws a dimensioned part IS a drawing (`is_a_drawing`) — the order-sheet-with-a-hand-drawn-part case.
> The verdict is **UPGRADE-ONLY**: it can promote a page to `drawing`, never demote one the text already read as a
> drawing, so a model wrong about a good page cannot take it away. `page_report` now carries `kind_source`
> (`text` / `looked`) so the ledger says which lane decided. Fail-soft to `None`; `FACTORY_PAGE_TRIAGE=0` disables.
> VERIFIED LIVE on MH: `kind: drawing`, `kind_source: looked`, `drawing_pages: [1]`. (Correcting an earlier claim of
> mine: that misclassification was **not** blocking geometry outright.)
> **A BETTER READ IS NOT REPLACED BY A WORSE ONE THAT MERELY FINISHED.** The older guards (`_pipeline_a_grounded`,
> `_pipeline_a_outverifies`) sit under `if not vision_result.ok` and cannot fire while vision works — but the model
> that broke `162-260701-940-BIN` did not fail, it read badly. `_keep_the_better_read` is asked in the **public
> wrapper**, the only funnel every exit passes; asking it in the success branch and then in `finalize_verified`
> (whose docstring says *"every route returns through here"*) both silently missed 596-BIN. **Eighth recorded
> instance of an operator that is registered and unreachable.** A joined document is never swapped: children call the
> inner pipeline, so the contextvar ends the loop holding the LAST CHILD's read, and preferring it would delete three
> parts to fix a score.
> 🔴 **A DEGRADED TUNNEL PRODUCES STABLE, REPEATABLE WRONG GEOMETRY THAT READS EXACTLY LIKE A CODE REGRESSION.**
> This cost most of a session and **four wrong attributions** (conductor-per-child, `_document_lane_url`, "model
> variance", and a bisect pointing at `pipeline_a.py`), each retracted. There was never a regression: restarting the
> SSH tunnel made the **identical tree** go from 3 holes to **19**. `scratchpad/sweep.sh` now counts tunnel-log drops
> **across** each job, not just probing the plane before and after — a ~4 min job can span a drop that heals before
> the "after" probe, which is the dangerous case. Anything spanning a drop prints **SUSPECT** instead of a number.
> Also learned the hard way: `git checkout HEAD --` reverted uncommitted work and I wrongly blamed "another editor";
> and a bulk regex deleted **118 load-bearing lines**. Precise anchored edits on live files, always.
> 🟠 **THE SKILL RULE IS LIVE AND MEASURABLY NOT ENOUGH.** `cad_extraction.md` gained **OUTPUT DISCIPLINE rule 5**
> — every `dimensions[].target` must name an id declared in the same object, *model it or drop the dimension* — plus
> a note that the examples own their ids (`ha1` was being copied out of the example into real readings). With that
> rule live in the image, `596-BIN` still returned a dimension targeting `plate.t`, `225-KS` **five** targeting `h1`,
> `tn7098` **eight**. Prompt-side instruction alone does not close it. **And the consequence I previously recorded
> was wrong:** `dangling_targets` is a **re-sample predicate** in `extract_sketch_qwen9b.py`, not a gate — when the
> attempts run out the answer is used anyway; the verifier's `dimension_target_missing` is deliberately narrower
> (`<id>.w` / `<id>.h` only, because orphaned HOLE targets are ordinary and `feature_count_underfit` already reports
> them), so a bare `h1` never reaches it. A deterministic answer is still OPEN.
> **CLEANUP:** nine dead `ops/_tmp-*.sh` one-offs removed — each self-labelled *"Lab-only … Not a product gate"* /
> *"One-shot H200 correction"*, all aimed at the expired-SSH H200 through a checkout path that no longer exists;
> nothing referenced them but a doc table. `.dev-data/` gitignored. The 293 MB under `factory/` is `.venv`, needed.
> **GATES:** kernel **1537** · vision **845** · zero failures (the kernel venv was missing `numpy`, which masqueraded
> as 1 failure + 4 collection errors — environment, not code). **NOT COMMITTED** since `b17eb104`.
> 🔵 **THE SWEEP RAN CLEAN (0 drops) AND FOUND NO REGRESSION — IT FOUND THAT THE INSTRUMENT IS WRONG.**
> Nine drawings, zero SUSPECT. Five scored under the 2026-09-14 baseline and I reported five regressions. That was
> wrong, and so was the instrument. **A VERIFY SCORE IS NOT MONOTONIC IN READING QUALITY.** `225-260702-100-KS`
> scored **0.9 on 367 characters of OCR with `doc_markdown: 0` and `doc_lane: None`** — nothing had been read, so
> nothing could contradict the model and no issue could be raised. On 4000 characters the SAME code scores **0.55,
> twice, deterministically**, carrying one honest `feature_count_underfit`: the sheet calls out holes, the reader did
> not place them, and it now says so. Every other "regression" is the same shape — `rk01` 2488→4000 chars and gains
> `multi_part_drawing` because it really is a multi-part sheet; `nam182` goes from **0 characters and no geometry** to
> a full read with **13 holes**; `ks452` LOSES 24 holes that had been raising `holes_off_plate` and
> `hole_smaller_than_material`, i.e. they were invented. A blind pass and a correct read are indistinguishable by
> score, **and the blind pass scores better**. Record `ocr_text` length, `doc_markdown` length and the lane beside
> every score; when they differ, compare GEOMETRY, not scores. Lesson **L-018**.
> Four causes were tested and killed on the way, none of them retracted after the fact: the **page triage** is
> provably inert (`page_report` is built, stamped and never consulted by anything); **keep-A** never fired
> (`kept_pipeline_a_over_vision` null on all nine); **doc-lane starvation** was an artifact of reading the parent
> record of a join, which rebuilds metadata (the lane ran on every one); and the removed **`form_only_recheck`**
> enrich could not have fired, because `form_without_drawing_geometry` is False on all four sheets.
> 🔴 **THE MODEL PLANE IS SINGLE-SLOT.** A second container running one parallel job took the plane DOWN and
> marked three jobs of a repeat pass SUSPECT with **zero tunnel drops**. Everything that measures must be serial.
> 🛠 **ALL FIVE REAL DEFECTS FIXED, unit-gated; end-to-end UNMEASURED because the box went unreachable.**
> **A JOINED DOCUMENT IS NOW REPAIRED, NOT ONLY JUDGED.** Last session gave a multi-part join its first
> `verify_report` — and it stamped the report and stopped there, so the joined IR was the one geometry in this
> pipeline that could be told exactly what was wrong with it and never offered an operator that fixes it.
> `repair_unbuildable_geometry` is reached from Mechanical Review and from `finalize_verified`; a join returns
> through NEITHER. **Ninth recorded instance of registered-but-unreachable.** `182-260302-NAM` shipped **0.0 and no
> solid** on one arc claiming R5 across a 40 mm chord while `arc_to_chord` — written for exactly that, gated on
> exactly that code — sat unreached; `452-KS-452`'s `dimension_mismatch` / `feature_count_underfit` /
> `bend_geometry` are answered by `dimension_match` / `perimeter_holes` / `bend_l_profile`. 🔑 **A REPAIR MAY NOT
> COST A BODY** — the one rule a join needs and a single part never does: every operator was written for ONE part,
> so turned loose on four laid out side by side the cheapest way to answer a complaint about part three is to stop
> having part three, and `repair_verifies_better` would approve because the score goes up.
> **AN ANSWER IS MADE TO AGREE WITH ITSELF.** 29 of 40 stored extractions reference an id they never declared, and
> it is TWO faults needing opposite answers. A NAMING slip (`plate.t` against an entity called `outline`) is renamed
> deterministically **when exactly one candidate exists** — nothing invented, and it no longer costs a re-sample
> (`residual_dangling`). A feature the model measured, wrote a cut op for and never declared — ks225 returned four
> `extrude/cut` ops against `h1`..`h4`, five dimensions measuring them, the `hole_position` clarify, and
> `features: []` — has NO centre anywhere to compute from (not OCR, not ink: `detect_circles` raw_count 0), so
> `undeclared_features` asks for it once, the size of question `page_extents` proved. Guards: only ids the answer
> itself referenced, the first pass's diameter WINS (it locates, it does not re-size), a centre must be strictly
> inside the outline, and each feature stands alone — unlike a perimeter pattern, these are independent measurements.
> **A HOLE MEASURED TWICE IS ONE HOLE.** `_dimensioned_but_unmodelled` counted DIMENSIONS, so ks225's
> `linear 180 -> h1` plus `radius 9 -> h1` read as two features and the operator was told "~5 holes" about a sheet
> whose reader had seen four — a number that also sends the repair gate hunting a hole nobody drew.
> **A LOOPED DOC-LANE PAGE IS RE-READ ONCE OFF GREEDY.** Degenerate repetition is what greedy decoding does when it
> sticks, so re-asking at t=0 returns the same loop by construction; tn7098 reached every downstream reader with
> **187 characters**. One page, one retry, only after a loop is detected, and if both loop the older discard stands.
> The measured greedy default (t=0.05 turned one sheet into 1,129 vs 44,059 chars) is untouched for every clean page.
> **GATES:** kernel **1543** · vision **947** · zero failures · 3 mutants proven red (repair-not-called,
> body-count-guard-removed, loop-never-detected). **NOT COMMITTED** since `b17eb104`.
> **NEXT:** re-run the nine-drawing sweep when the box returns, comparing GEOMETRY and text yield rather than bare
> scores (**L-018**) · **do NOT revert anything, no code regression exists** · plate A's 7 holes remain unplaceable
> from evidence (`detect_circles` `raw_count: 0`) and are correctly refused rather than fabricated.

> 🟢 **2026-09-14 FACTORY CAD: QWEN ALWAYS LOOKS; THE SKIP-SCORE IS GONE.**
> Pipeline A is a candidate. Every drawing reaches Qwen3.5-9B. There is no `FACTORY_PIPELINE_A_MIN_CONF`, no `skipped_vlm`, no `combined_conf = min(conf, qa.score)`, no `PipelineAResult.confidence`, no job `pipeline_a_confidence`. Stage evidence scores (constraint graph / CAD workspace / OCR-bound share) remain on the engineering trace; they do not skip the model. Keep-A fires only when the VLM does not return `ok`. Live map: `docs/factory/FACTORY-END-TO-END-PIPELINE.md`.

> 🟢 **2026-09-14 FACTORY CAD: THE CUSTOMER FAX READS AS FOUR PARTS, AND A JOINED DOCUMENT IS FINALLY VERIFIED.**
> Full report: `docs/factory/STL-GATE-ON-THE-BOX-2026-09-05.md` **§36**. One sheet in the eleven-drawing customer
> corpus — `452-260702-100-KS-452`, a three-page Metalman fax — exercised more of the reader's assumptions than the
> other ten together: page 1 draws **two plates side by side** (308×170, 308×308, `x 4` beside each, **no part numbers
> anywhere**), pages 2–3 are `t3.2 Z曲げ` / `t3.2 L曲げ` at `ℓ=2582`. It produced **three flat rectangles**. It now
> produces **four parts, two formed, 14 holes**.
> **A PAGE THAT DRAWS TWO PARTS IS TWO PARTS** (`detect_parts_on_page`: not a text block · not overlapping ·
> comparable size · **side by side not stacked** — 11 drawings / 18 pages, exactly ONE splits; a found part is CROPPED
> with a 45 % pad clamped at the midline, because **the part's box is the part and its numbers are drawn around it**).
> **A CROP HAS NONE OF ITS SHEET'S STANDING NOTES** (`穴は13φ` sits above both plates and inside neither → 6 holes → 0).
> **EVERY PAGE OF A JOINED DOCUMENT GETS TO SPEAK** — the join truncated at 4000 chars AFTER concatenation, so two
> crops ate the budget and pages 2–3 contributed ZERO characters; a fair share with donation restored all four.
> **THE DOC LANE STATES THE BORE IN ENGLISH** — PaddleOCR's page 1 is unusable, so `**Hole:** 13 φ` was the only
> surviving statement of size and the φ-reader knew only `穴は13φ`: 18 holes shipped at Ø7 against a document saying 13.
> 🔴 **A JOINED DOCUMENT WAS NEVER VERIFIED.** Every single-part exit stamps `verify_report`; the multi-page join
> stamped nothing, so multi-part drawings shipped `score: None, errors: none` — which never meant "nothing wrong", it
> meant **nobody looked**. Judged LAST on the joined IR (every child report is stale by then, in both directions):
> **KS-452 `None` → 0.55 · rk01 `None` → 0.65.** Also: the part picker now names the parts MODELLED (`page-01`,
> `page-01b`, …) — built per PAGE it offered three entries for a four-part model and the second plate was unselectable;
> and a LONE page can draw several parts (the splitter sat behind `page_count > 1`), with the sheet's own ① ② numbering
> still outranking the geometric guess.
> 🆕 **HOLES PLACED FROM THE DESCRIPTION — founder's call, taken deliberately after the risk was stated.**
> `detect_circles` on page 1 returns **`raw_count: 0`** (no candidates at all), so no CV lane could ever find these
> holes; the sheet states them instead — `74 | 80 | 80 | 74` → 74/154/234 along each edge, `25 | 258 | 25` → rows at
> 25/283, twelve centres, corners empty. Chain-located (`margin_pitch_chain`), not laid out.
> **THE COUNT IS THE GUARD**: chains that cannot produce exactly the stated number place NOTHING. A bare count opens
> nothing — admitting `feature_count_underfit` let the midline-row repair answer it with four invented positions
> reading `verify_ok: True`, caught twice by `test_pipeline_characterization`. New module
> `kernel/factory_kernel/perimeter_holes.py`; the operator warning is a **standing note** a clarify rebuild cannot drop.
> 🔑 **Each child crop runs its OWN doc lane**, so the perimeter and the bore live in DIFFERENT children and never
> coexist during the loop (four rebuilds lost to guessing before tracing the run settled it in one pass);
> `_all_page_texts` is NOT the doc-lane markdown (measured `[421, 425, 392]` chars of PaddleOCR). The placement runs
> BETWEEN the child loop and the join. 🔑 **`φ5穴` is a DIAMETER, not a count of five** — reading it as a count put a
> warning on a correct drawing (BIN-596 1.0 → 0.9 → 1.0). 🔑 **MH is not a regression**: it swings 0.0–1.0 across
> identical runs and has never produced a hole; read `/data/jobs` before calling one score a regression.
> **GATES:** kernel **1527** · vision **809** · zero failures · **21 mutants** red across the work · corpus sweep clean
> (ngn 1.0 · bin596 1.0 · ks225 0.9 · sketch6536 0.9 · tn7098 0.9 · rk01 0.65 · nam182 0.55 · ks452 0.55) — no drawing
> lost holes or gained invented ones. **NOT COMMITTED** (40 source files, +4195 lines, 29 new test files).
> **NEXT:** plate A's 7 holes (no chains in its description, so the count guard correctly refuses) · KS-452's page-1
> gauges read 16/25 against a stated 3.2 · `074-NAM` at 0.0 (pages 2–4 are CAD-dialog screenshots — a document
> classification problem) · hole ANGLES still have no measured case in this corpus.

> 🟢 **2026-09-05 FACTORY CAD: EVIDENCE-FIRST INK LANE BUILT; EVERY RECORDED CORPUS FAILURE REPLAYS CORRECTLY; THE BOX RUN DECIDES THE DEFAULTS.**
> The 2026-09-04 re-score was 0/5 on the customer drawing+STL pairs (`STL-RESCORE-2026-09-04.md`). Each failure now has
> a deterministic, gated, per-job-recorded answer, built and unit/end-to-end tested on synthetic sheets (the GPU box was
> unreachable all day, so nothing here is measured on real drawings — the plan says so where it applies):
> **feature cap** (`kernel/feature_cap.py`: duplicates · off-outline · overrun vs `n-φ` callouts → the 152-hole runaway is 5)
> · **grammar** (`vision/sketchir_grammar.py`: `response_format json_schema` bounded arrays; every attempt records `grammar`
> + `schema_violations`, so "enforced / refused / ignored" is a fact in the trace) · **merge orientation** (`_orient_extent_pair`:
> no 660×495 transposition) · **per-view crops** (`view_crops.py`, OFF) · **extent by position** (`kernel/dimension_binding.py`:
> width/height from the outline's dimension BANDS, then from DIMENSION LINES — `ink_span`, rank 5 — with mm/px; the 991×911
> guess is impossible by construction) · **callout re-read reader** (`callout_reread.py`, OFF) · **v2 taught** (paths, add/cut tree,
> patterns as ONE feature + `hole_pattern.expand_pattern_features`) · **vector PDFs** (`vector_pdf.py`: exact segments, text runs
> as regions, outline sidecar for the §6 mask) · **raster ink lane** (`ink_faces.py`: the outline = the face the THICK lines
> enclose — JIS line weight as a filter; `ink_dimensions.py`: dimension lines by extension lines → spans; `ink_holes.py`: drawn
> holes at scale; side-view depth = thickness, a `t=` that disagrees is a soft clarify) · **multi-part** (`part_catalog.locate_parts`
> + `part_crops.py`: each ① part located from its marker + ink; a selected part is CROPPED and every lane reads the crop) ·
> **best-of-N** (`factory_pipeline.sample_best_of_n`, OFF at N=1: N−1 more proposals at distinct seed offsets, each expanded +
> capped like the first, the §6 silhouette picks, `never_worse_than_first` asserted, `metadata.best_of_n`) ·
> **per-job switches** (`kernel/switches.py` + `x-factory-switches` header, 403 unless `FACTORY_ALLOW_SWITCH_OVERRIDES=1`) ·
> **`eval/phase0_ab.py`** (the STL gate under crops×EUD configs, verdicts read from the records, IoU distribution → `MIN_VIEW_IOU`).
> Evidence ranks now: operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 › constraint_graph 3 › guess 1.
> Found and closed on the way: `2x3-φ6` read as a 2×3 plate; substring region match binding `60` to `660`; Otsu-after-blur
> keeping 1-px lines as thick; `_apply_thickness_to_extrude` resetting a v2 cut to add; glyph counters as holes.
> **GATES:** kernel 617/1 · vision 364/1 (both pre-existing) · api 10/0 · eval 42/0 · `git diff --check` clean.
> **NEXT = Phase 0 on the box** (`CAD-ARCHITECTURE-PLAN-2026-09-05.md` §4): deploy the OCR eviction, run `phase0_ab.py`
> four ways, read the records, verify 10 goldens, get 15–20 more STL pairs. Flip defaults only on those numbers.
> 🔑 Working rule confirmed this session: no multi-agent workflows in this repo (token cost); the repo's own gates are the check.

> 🟢 **2026-08-30 WEB IS OPT-IN AND ACTUALLY WORKS — SearXNG :8230 live on the H200; the vendored web toolset gate leak CLOSED.**
> **Founder directive REVERSES the 2026-07-02 "web is always/auto" decision:** the composer 🌐 globe is now the SOLE
> authority for outbound web access, and it defaults **OFF**. `routes/chats.ts` reads `body.web_enabled === true` with no
> `|| plan.web`; the conductor still plans local GBrain grounding, but its web signal no longer reaches the gate.
> `detectWebIntent` survives only as an input to that plan. FE: `useState(false)` **and** both chat-switch re-seeds
> (`openChat` / `startNewChat`) now set `false` — the mount default alone was not enough, the first navigation used to
> turn web back on silently. AssistantDock has no globe and passes `false`.
> **THE BACKEND DID NOT EXIST.** `SEARXNG_URL` gates the whole hermes research toolset and nothing on the H200 ever set
> it, so an enabled turn was told "WEB ACCESS: ENABLED" and then answered from stale parametric memory — indistinguishable
> from a working search. Now: `ops/h200-searxng-bringup.sh` (rootless **podman** — `docker info` fails for this account,
> same reason llama.cpp is built from source) runs `searxng/searxng` on loopback **:8230**, health-checked by a real
> `format=json` search (`/healthz` answers 200 with JSON disabled or every engine blocked). Wired into
> `h200-server-bringup.sh` (fail-soft CPU sidecar) AND into `h200-hermes-gbrain-bringup.sh` **before mk-home**, so the
> `:8899` SKU warm path configures it with no manual step — verified: all three homes carry
> `SEARXNG_URL=http://127.0.0.1:8230`. Tunnels forward :8230; Core probes it via `SHINRAI_BE_SEARXNG_URL` for health only
> (the searching happens on the H200, loopback-local).
> 🔴 **SECURITY — the ironclad gate covered only ONE door.** `web_research` is SHINRAI's own tool and always checked
> `web_disabled()`. The **vendored `web` toolset (`web_search` / `web_extract`) did not** — only the persona instruction
> stood in front of it, which is probabilistic. Proven live: one globe-OFF run correctly refused `web_research` while the
> next reached kubernetes.io through `web_search`. Inert for as long as no SearXNG existed; live the moment one did.
> Closed additively in `agents/shinrai/runtime_hooks.py`: `_install_web_toolset_guard()` wraps every `web`-toolset handler
> with the same fail-closed check, installed from the existing `configure_session_from_run_body` seam (**no new vendored
> edit**), re-scanned every run (hermes discovers web plugins lazily — a one-shot latch leaves late arrivals unguarded),
> and refusing through `tool_error` so a blocked call is an ERROR frame, not a result that merely reads like one.
> 🔑 **Two measurement traps cost a cycle each, both worth remembering:** (1) the unit fake exposed `registry.get()`,
> which `ToolRegistry` does not have — the guard's broad `except Exception` swallowed the AttributeError, so 12 green
> tests sat on top of a completely ungated gateway. `test_fake_matches_the_real_registry_api` now compares the fake's
> surface against the real class. (2) The live audit scored `tool.started` and then a non-error result as "reached the
> web", so a correct refusal read as a leak. Only `tool.completed` **without** an error means the network was touched.
> **GATES:** `ops/tests/bringup-automation.test.mjs` **10/10** (2 new, 7 mutations proven) · `test_web_gate.py` **13/13**
> (5 new, 3 mutations proven, run under the H200 venv where the real `ToolRegistry` is importable) · BE + FE typecheck.
> **LIVE PROOF** (`ops/h200-web-optin-prove.py`, education): globe OFF → `web_search` attempted, refused, answer tells the
> operator to enable the toggle; globe ON → `web_search` succeeds, answers `1.37 (kubernetes.io/releases)`.


> 🟢 **2026-07-14 FACTORY ACCEPTED MAINLINE ASSEMBLED; SOURCE-VERIFIED, DEPLOY GATE OPEN.**
> The clean Factory baseline and independently accepted mail-intake, relational catalog, immutable routing-evidence,
> and crash-atomic promotion slices are reconstructed in one linear candidate. Open Design remains an unmodified
> submodule pinned at `4567a0d57557b29eb79ef1f7a40826f2b801d982`; SHINRAI owns four reproducible edition patches.
> Local gates pass: Factory Python **72/72**, deploy/helper Node **13/13**, operator verifier **6/6**, focused Core auth,
> project layout, Bash syntax, patch reconstruction, and `git diff --check`. This is an intake-and-filing foundation,
> not a CAD release. The evidence-frontier fork was not merged because its accepted standalone schema conflicts with
> the accepted promotion fork; approval, release-hardening, and CI branches also remain unmerged after independent
> findings. Live Gmail/Graph, active GBrain indexing, page-ordered extraction, deterministic CAD, quotation, canonical
> WS deploy, restore, and browser acceptance remain gates. Authoritative scope and sequence:
> `docs/FACTORY-ROADMAP-2026-07-14.md`.

> 🟠 **2026-07-14 PR #25 INDEPENDENT AUTH-BOUNDARY FINDINGS CLOSED; SOURCE-VERIFIED, NOT DEPLOYED.**
> Runtime shutdown now accepts only `pgrep` status 1 as stopped; status 0 retries and every other status fails closed.
> Operator bootstrap owns a singleton active principal: first migration revokes all enabled pre-boundary accounts, normal
> password rotation preserves the principal, and an email handoff atomically revokes the old operator without allowing a
> retired account to be re-enabled. Token-file records bind principal ID, normalized operator email, tenant, and product;
> `/auth/session` accepts only a rich password token for the active operator, so product-scoped ops tokens cannot qualify.
> All four `RUNTIME_PORT_*` values are required from the protected literal `product.env`, validated and canonicalized once,
> then passed explicitly to both Hermes launchers and Core Compose; ambient assignments, missing/duplicate/invalid ports,
> and Compose defaults are rejected. Corporate/Education separation tests remain green. Final source gates: auth boundary
> **25/25**, operator verifier **6/6**, focused BE **267/267**, full BE units **1354 pass / 3 todo**, BE smokes **12/12**,
> BE type/build, Bash syntax, ShellCheck, Compose rendering, and `git diff --check`. Ingest/Brain/FE were untouched. PR #25
> remains draft; canonical WS migration, deploy, container inspection, and live browser proof remain a separate release
> gate. Do not deploy or merge.

> 🟠 **2026-07-13 CORE AUTH P1 FOLLOW-UP BUILT; SOURCE-VERIFIED, NOT DEPLOYED.**
> Core bootstrap custody now uses an operator-owned `0600` regular, non-symlink secret file. `product.env` and Compose
> carry only its path; only `core-be` receives a read-only mount. The deploy validates both files and trusted parent
> directories before sourcing, then launches Hermes runtimes through an explicit nonsecret `env -i` allowlist. Password
> sessions and switch tokens bind the current per-user `auth_version`; disabling the retired public identity or changing
> the operator password revokes prior tokens, while an unchanged restart preserves them. Public signup remains retired,
> EN/JA expose login only, and scoped sub-only ops tokens cannot represent password-auth sessions. Draft PR #25 remains
> blocked on the canonical WS deploy/migration/rotation replay, live container inspection, and browser proof; this lane
> must not deploy or merge.

> 🟠 **2026-07-13 FACTORY CLEAN BASELINE CANDIDATE — ISSUE #17, SOURCE-ONLY.**
> The Phase-1 Open Design reset is being reconstructed from exact `origin/main` `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`
> on `codex/factory-open-design-baseline-clean`. The blocked PR #4 head `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8`
> is reference material only; none of its commits are merged, rebased, or cherry-picked. This candidate contains the pinned
> Open Design engine, the Phase-1 edition patch, Factory retirement, and minimum redirect/deploy/backup/doctor hooks only.
> PR #5/#6 mail intake and routing are explicitly absent. The 2026-07-12 live evidence below remains historical evidence
> for the reference release and is not proof that this reconstruction SHA was deployed. The parent Guru/PM alone owns the
> Hubble architecture gate, integration, deployment, and merge. All older Factory pipeline blocks remain historical.
> **ISSUE #22 SECURITY CORRECTION:** this candidate exposes only Drawing review, Design workspace, and Engineering review.
> Every source-page review remains editable and non-manufacturing. The same-UID HMAC key, chat-confirmation parser,
> persisted confirmation record, 3D concept skill, and 3D UI entry are removed because the agent runtime could forge that
> proof and it did not bind complete source/evidence identity. Downstream concept activation and human-decision persistence
> stay blocked until an isolated human-approval signer satisfying issue #22 ships. The signed-confirmation and 3D statements
> in the 2026-07-12 block below are retained as historical evidence only and are superseded for this candidate.

> 🟢 **2026-07-12 FACTORY PHASE-1 RESET — OPEN DESIGN IS THE ONLY ACTIVE FACTORY APP.**
> Founder-directed clean restart: the prior Factory RFQ/email/file/CAD/mesh/quote/GBrain implementation, its Core
> routes and product namespace, its eval corpus, old runtime services, and duplicate pointer trees are retired. Factory
> now lives only at `projects/Factory`, an unmodified `nexu-io/open-design` git submodule pinned to
> `4567a0d57557b29eb79ef1f7a40826f2b801d982` (`0.14.2`, Apache-2.0). SHINRAI-owned integration is restricted to
> `deploy/factory-open-design/` and `ops/ws-factory-open-design-deploy.sh`: isolated data volume, local-model network,
> daemon token, Basic Auth edge, and `factory.shristyverse.com`. Corporate and Education remain in Core;
> `/factory` redirects to the standalone app. **All older Factory status blocks below are historical and superseded.**
> The replaceable edition layer now exposes four bounded workflows: drawing review, design workspace, 3D concept, and
> engineering review. Drawing review reads PDF/image pages in order, requires a complete evidence ledger + review JSON +
> editable HTML checkpoint, and binds direct operator confirmation to the review hash. Desktop and mobile expose a clean
> Agent/Preview workspace; English and Japanese are explicit single-language modes. 3D output is honestly `concept_only`;
> no STEP/DXF/manufacturing-CAD claim exists. Live PDF + PNG workflows, repair-after-failed-confirmation, signed approval,
> mobile preview, backup, isolation, and deployment health were verified on 2026-07-12. Future slices remain: email intake →
> deterministic client/project folders → GBrain evidence indexing → deterministic CAD → quotation rules.

> 🟢 **2026-07-10 FACTORY PRODUCTION HARDENING BUILT — deploy/corpus proof is the remaining gate.**
> Manufacturing readiness is now explicit (`draft` / `review_required` / `quote_ready`) and server-derived.
> `operator_confirmed` is audit intent only: it cannot soften topology, feature-count, bend, degraded-vision,
> multi-part, QA, or emit/artifact gates. Multi-part sheets expose per-part catalog/select/split; selected-part
> extraction scopes OCR and remains async/idempotent. Constraint geometry no longer fabricates hole midlines:
> hole count requires coordinate or pitch+offset/centerline evidence. Formed L/tray/hopper operations emit a shared
> deterministic model to CadQuery/STEP + OpenSCAD + DXF/unfold; compile records volume/bounds. Pipeline A runs once
> after complete document evidence, processes all selected pages, and retains page/view/bbox provenance. FE persists
> active jobs across refresh, distinguishes draft/review/quote-ready, clears blocked previews, hides manufacturing
> exports, and RFQ no longer treats `job_id` as CAD-valid. Release eval rejects false-ready/wrong-CAD and records SHA,
> model hashes, effective env, artifact state, bounds, and volume. Standalone Vite Factory FE removed.
> **LOCAL GATES:** kernel 107 · vision 24 · honesty 3 · FE unit/type/build · BE typecheck · API/compile/script smokes.
> **NEXT:** deploy same SHA to WS → 1-doc/tier API+browser → full 69-PDF zero-false-ready gate (easy 80% / standard
> 60% / complex 40%) → live `/factory/sketch` + RFQ proof → push GitHub+Forgejo and record measured baseline.

> 🟢 **2026-07-10 FACTORY SKETCH HARDENING — plate-extrude cube bug CLOSED + operator Generate/Confirm path fixed.**
> **Cube bug:** OCR `Height: 340` was misread as `t=340` → solid block on SPHC hoppers. Fix: `merge.harvest_sheet_thickness` / `sanitize_plate_extrude` prefer `SPHC 3.2t` gauges, reject outline dims; resolve + PATCH finalize clamp flat-plate extrude ≠ W/H. Live job `89e0e137…` re-finalized at **extrude=3.2mm** (STEP/STL regenerated). Formed hopper geometry still underfit (flat plate ≠ quote-ready).
> **Also this slice:** Spec↔Review sync · Generate no-op (stale verify_report) · L-profile bend repair · operator_confirmed soft gates · FE clarify/pipeline dock. Kernel tests green (`test_merge` + thickness cases).
> **NEXT:** formed/hopper multi-view IR (not flat plate); full `--limit 10` tier API + browser gates.

> ⚠ **SUPERSEDED 2026-09-14:** Qwen runs on **every** drawing. There is no confidence skip.
> 🟢 **2026-07-08 FACTORY PIPELINE v2 SHIPPED (Pipeline A strangler) — deterministic drawing parse → constraint graph → SketchIR → CadQuery/STEP; then VLM.**
> **Decision:** evolve in-place (`projects/shinrai/factory/`), NOT full scrap. Default `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`).
> **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen9B VLM on every drawing.
> **P5.4 bend kernel:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present.
> **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE poll 1_800_000 ms). PixelRAG deferred until Pipeline A fails on ingest OCR; complex cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`.
> **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export (compile sidecar validates header).
> **WS verified:** `ops/ws-factory-workflow-verify.sh` on `ja_plate_t10.png` → **`ready` in ~8min**, Pipeline A metadata, STL 684B; tier eval `--limit 2` running (`/tmp/pipeline-v2-tier-eval.log`).
> **Baseline before v2 (browser 30-doc):** easy 3/10 ready · standard 0/10 · complex 0/10 (7 timeout @900s). **NEXT:** full `--limit 10` tier API + browser gates; tune eng-parser for standard tier lift.

> 🟢 **2026-07-02 (later) SINGLE-GENIUS RESTORED + FACTORY VISION CONSOLIDATED — the brain is repo-owned + restart-safe again, with real VRAM headroom.**
> The 26B-A4B QAT GGUFs were restored to `/mnt/d/models/gemma4-qat/` and the stack flipped back to the compose-managed
> single-genius doctrine: **`llm-genius` = 26B + mmproj on :8003** (image `llama-cpp-turboquant:cuda`, **turbo4 KV**, 256K×2
> kv-unified, ~145 tok/s — the MoE ~4B-active is FAST) + **`llm-qwopus` fast-lane on :8004** (Conductor Worker rides it,
> unchanged code), both `restart: unless-stopped`. **`ops/ws-llm-switch.sh product` is VALID again** (it always encoded this
> exact topology); the interim sibling-served 12B+E4B stack is gone. `.env` phase-2 config documented in
> `deploy/llm-stack/.env.example`. **FACTORY vision consolidated onto the genius** (A/B on real sketches: 26B found
> plate+holes, was faster, and parsed the JA φ-disk the 12B broke on) → the manual 12B server on :8005 RETIRED
> (`ops/ws-factory-vision-12b.sh` = escape hatch only; compose default now `:8003`/`shinrai-genius`). That freed ~8GB:
> **GPU now ~39.7/49GB (~9.4GB headroom)** with everything live (genius, qwopus, embed, rerank, Unlimited-OCR).
> `extract_sketch._normalize_vision_ir` hardened: rect `points`→corner/w/h coercion, geometry backfill from the model's own
> dimensions[], position-unlabeled holes placed on the plate midline + `hole_position` clarify (operator round-trip →
> ready SCAD + rendered holes — verified live e2e), duplicate circle-outline drop. Git reconciled: the WS's 5 FACTORY M1
> commits were already in Mac history (no divergence — WS was just behind); WS fast-forwarded to main.
> 🔑 **THE REAL MEMORY ROOT CAUSE FOUND + FIXED (VENDOR.md #11e):** hermes `POST /v1/runs` PERSISTED every turn to
> SessionDB but NEVER REPLAYED it — every turn ran `history=0` (agent.log proof), so in-chat memory was broken at the
> runtime layer regardless of the earlier BE single-runtime fix (necessary but not sufficient; the model denied knowing
> or CONFABULATED, e.g. invented "KITSUNE-7" for a codename it was told was HOSHIZORA). Fix: `_handle_runs` now hydrates
> `conversation_history` from SessionDB for existing caller-supplied session ids — the exact loader `/v1/chat/completions`
> always used. Explicit history/previous_response_id still win; flush `start_idx` guarantees no re-persist duplication.
> VERIFIED live: corporate + factory follow-up turns answer from history (`history=2` in agent.log). The BE-side rolling
> summary (every 6 turns) is now the compression layer on top, not the sole memory.

> 🟢 **2026-07-02 CONDUCTOR (Fugu-Ultra-style role orchestration) LIVE for all 3 products + OCR container decoupled.**
> **Conductor** (`BE/src/lib/conductor.ts`, wired in `routes/chats.ts`): the **E4B Worker** (fast lane :8004) plans every
> turn in one cheap JSON call — `{web, ground, complexity}` — replacing the brittle keyword regexes with a real classifier;
> the **26B/12B Thinker** (the hermes agentic runtime) is UNCHANGED and still owns tools + the moat mint + the streamed
> answer (the plan only shapes its web-gate + grounding inputs, never its authority). **Verifier** role is reserved for the
> next eval-gated slice (a grounded-faithfulness trust signal, NOT a blocking rewrite — post-answer reflexion measured
> net-negative here). FAIL-SOFT: any error/timeout/non-JSON → the deterministic regex heuristics; `SHINRAI_CONDUCTOR=0`
> forces pure-heuristic. Signals are UNION-biased (classifier OR heuristic says web/ground → honour it) so the founder's
> "always/auto web" intent holds even if the tiny router is unsure. **Eval gate PASSED** (`BE/tests/conductor.eval.mjs`,
> 16 labeled turns vs live E4B): web 14/16 (heuristic 13/16 — Conductor ≥ heuristic), ground 16/16. **Live-verified all 3
> products:** memory continuity (corporate recalled a fact across turns), auto-web (factory "latest LME price", globe OFF →
> `web_research` fired), Conductor plans logged `source=conductor`, moat intact (email tool → `approval_draft` in the pending
> queue, nothing sent), Edu⟂Corp/Factory separation intact (corporate token + factory header → 403). Commit: bfa2e90.
> **⚠ SUPERSEDED (2026-07-02 later):** the paragraph below was written when compose genius died briefly; **26B + qwopus is restored** via `ops/ws-llm-switch.sh product` (see block above). Ignore the 12B sibling-stack note.
> ~~The intended live brain is now the **12B (:8003 sarkaar-genius) + E4B (:8004 sarkaar-basic)** stack~~ … `llm-genius`/`llm-qwopus` compose containers are the stale 26B path — leave stopped.

> 🟢 **2026-07-02 UNLIMITED-OCR = THE DOC-PROCESSING LANE FOR ALL 3 PRODUCTS (founder directive, LIVE).**
> **CUTOVER (2026-07-02):** SHINRAI now runs its OWN `unlimited-ocr` container (repo: `projects/shinrai/ingest/unlimited-ocr/`,
> in `deploy/product/docker-compose.yml`, host :9011, reached by core-be as `http://shinrai-unlimited-ocr:9010`), decoupled
> from the SHARED :9010 MCP that Hamro Sarkaar also uses (do NOT seize :9010). The container cleans the model's
> `<|ref|>/<|det|>` grounding tags → plain `<PAGE>` Markdown. `SHINRAI_UNLIMITED_OCR_URL=http://shinrai-unlimited-ocr:9010`
> in `~/.shinrai/product.env`. All 3 products verified through it.
> **baidu/Unlimited-OCR** (3B MoE R-SWA long-doc parser, MIT, OmniDocBench 93.9, beats DeepSeek-OCR) is now the on-prem
> doc→Markdown MCP feeding corporate + education + factory. The plumbing already existed (`routes/ingest.ts`
> `unlimitedOcrChunks` → `SHINRAI_UNLIMITED_OCR_URL/v1/parse` → sidecar `/chunk-markdown`); it was just OFF. Wired
> `SHINRAI_UNLIMITED_OCR_URL=http://host.docker.internal:9010` in `deploy/product/docker-compose.yml` + core-be. Because
> core-be owns `/agent/ingest` for EVERY product, one env flip upgraded all three at once; each still indexes into its OWN
> per-(tenant,product) GBrain (separation unchanged). **Proven live:** a doc ingested for all 3 → core-be logs
> `[ingest] unlimited-ocr lane: N chunks` ×3. **FAIL-SOFT:** unset/unreachable MCP → BE silently falls back to the
> deterministic LiteParse/ODL/PaddleOCR-jpn chunks, so a down MCP never breaks ingest. **Weights:** `/mnt/d/models/unlimited-ocr`
> (6.4GB, HF snapshot). **Serving:** the live :9010 is a manual venv process in the sibling `shristyverse-train`
> (`shared.mcp.doc_processing_server`, backend=local, GPU). **Hardened replacement committed:** `projects/shinrai/ingest/
> unlimited-ocr/` (Dockerfile + FastAPI `/v1/parse` wrapping `model.infer_multi` → `<PAGE>` markdown; CUDA 12.9 base;
> eager/SDPA attn — no flash-attn, runs on the Ada sm_89 card). Cutover of :9010 to the container = low-risk follow-up (do
> in a window; don't kill the sibling process blind). **FACTORY sketch** = Pipeline A candidate then Qwen9B on `:8009` every drawing; Unlimited-OCR owns generic doc parsing. mmproj on the E4B (:8004) present but unused for docs.

> 🟢 **2026-07-02 PA-GRADE FIXES LIVE + BRAIN-TOPOLOGY MEASURED (founder session).** Two ship-and-verified fixes (commit
> `de93524`): **(1) conversation memory no longer fractures** — chat turns previously rerouted to the fast-lane runtime
> (:8803/8804) when web toggled ON, and that runtime keeps its OWN hermes SessionDB → toggling web mid-thread split the
> conversation across two brains ("i enabled the web" → model forgot everything). `runChatTurn` now ALWAYS uses the single
> per-product genius runtime (fast lane stays for BE utility calls only). Proven live: state-fact-web-off → recall-web-on = OK.
> **(2) web is always/auto** — composer globe defaults ON (opt-out); BE `detectWebIntent()` auto-enables web on any query
> needing current/external info (latest/today/price/news/stock/weather +JA), so no more "turn on the globe and resend"
> dead-end. Proven: "latest Nepal stock prices today" with globe OFF auto-fired web_research. Only the QUERY hits the web;
> tenant data never leaves; fetched content stays UNTRUSTED.
> **PER-USER KG-RAG INDEPENDENCE CONFIRMED (already built):** each product has its own DB plane + own GBrain (`gbrain` vs
> `gbrain-factory`) + per-(tenant,product) semantic/episodic/workspace memory. The 3 products are genuinely separate +
> separately sellable today.
> **"FUGU ULTRA" (Sakana) = learned Thinker/Worker/Verifier orchestration over a MODEL POOL (TRINITY+Conductor papers), NOT
> speculative decoding.** Founder directed an e4B+12B Fugu-style orchestration for all 3 products. **MEASURED on the WS
> (side port :8006, product untouched, torn down after):** llama.cpp spec-decode **does NOT engage** for the Gemma-4 QAT
> GGUFs — both `-md E4B` and the 12B MTP head log `no implementations specified for speculative decoding` (MTP head also
> `failed to create llama_context`). Dense 12B ≈37–41 tok/s, reasons-first (needs `--reasoning-format deepseek` or emits
> EMPTY content — same qwopus/coder bug); JA keigo strong. The live genius is the **26B-A4B MoE (~4B active) + mmproj** —
> FASTER than the dense 12B AND multimodal. **DECISION (founder): do NOT swap the brain** (12B = slower + text-only + no
> working spec-decode = regression). **KEEP 26B as the brain; build the Fugu Conductor AROUND it** — Thinker=26B (unchanged),
> Worker=E4B (:8004-class: intent/route/draft/readouts), Verifier=E4B (selective, grounded turns only). ⚠ On OUR stack a
> naive post-answer reflexion verifier was already measured net-negative (llmSelfCorrect removed 2026-07-02) — the Conductor
> Verifier MUST be eval-gated (P5/P6 corpus) to beat that bar before going live. Conductor = next build session.
> **Also this session (commit `2a6242d`):** route-by-route BE security audit + fixes — CRITICAL factory job IDOR closed
> (sidecar tenant-scoped; owner 200 / foreign 404 proven), IMAP-connect SSRF guard, blob tenant/product path validation,
> file_id validation, /auth rate-limit; dead code purged (stale `projects/dimdraft/`, unused symbols, orphan UI wrappers);
> FACTORY got its own hermes runtime (:8805) + gbrain-factory so its Assistant works. Runtime-key desync (live 502s on all
> agent turns) fixed via `ops/ws-runtime-resync.sh` (now also mints/starts the factory runtime).

> 🟢 **2026-06-17 HYBRID MEETINGS STACK (founder directive) — CPU ASR + Gemma 4 genius minutes (+ audio-in path queued).**
> **Gemma 4 is audio-in natively** (same mmproj family as vision) — hybrid doctrine locked:
> **Layer 1 (verbatim backbone, CPU):** kotoba-whisper (JA) + faster-whisper-large-v3-turbo + sherpa-onnx
> pyannote-seg diarization (`asr:8211`) → diarized `transcript` segments with speaker labels. Stays on CPU
> to avoid GPU contention with the 26B genius.
> **Layer 2 (structured minutes, GPU genius):** `BE/src/lib/meetingMinutes.ts` + `MEETING_MINUTES_SIG` —
> Gemma 4 26B synthesises Granola/Otter-style minutes (Summary · Decisions · Action Items table · Open
> Questions · Notes; `[TBD]` anti-hallucination; ~600w cap) from the diarized transcript via `POST
> /agent/meetings/:id/minutes/generate`. FE shows preview then moat-commits via `meeting_minutes_writeback`.
> **Layer 3 (queued, eval-gated):** when llama-server exposes Gemma 4 audio-in on the genius stack, optional
> `SHINRAI_MEETINGS_GENIUS_AUDIO=1` — pass the recording alongside the transcript for name/decision
> disambiguation and JA proper-noun polish. Do NOT replace Layer 1 verbatim ASR; augment only. Qwopus stays
> OFF this path (minutes = correctness-critical JA keigo → genius only). **Playback:** originals persisted
> to blobStore; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic containers (incl. Apple **.qta** iPhone
> 16 Pro voice memos → MP3) for HTML5 `<audio controls>`; ASR extracts QTA AAC fallback track pre-whisper.

> 🟢 **2026-06-16 P10·A UI ELEVATION (Slices 1–8) + P10·F1 BACKUP — Mac=GitHub=Forgejo @ `edcba34`; WS product @ `14df062`(FE)+`30eb181`(F1).**
> Dual-agent mode (founder directive): **Cursor=FE implementation, Claude=BE+chrome-verify+plan; founder relays Cursor output.** Per slice:
> static-review diff → deploy-as-patch to WS (ssh STDIN for >600-line diffs) → **chrome-verify LIVE on shinrai.shristyverse.com** → commit
> → push both → ff-merge WS git. **Slices 1–8 shipped+verified:** Assistant (conversation·"Thought for Ns"·composer·hero) · Email (kbd/search/
> triage, STATIC — no mailbox) · **Approvals+4.5 (real 信 hanko seal · consequence clarity · 422-error mapping)** · **Grading (full moat loop
> e2e: draft→seal→committed record)** · **Brain (search · bbox-TRUST rectangle on source)** · Files (upload→ingest·per-format viewer·
> delete-confirm) · Exams (structure). **BE moat-UX fix `c5897dc`:** approve precondition (no mailbox) → **422+reason+release-to-pending**, NOT a
> Cloudflare-masked 502 (live-caught during S4 verify). **P10·F1 `30eb181` (CRITICAL, restore-verified e2e):** `ops/ws-sqlite-consistent-backup.sh`
> — online `.backup` of all 20 live DBs (Core-BE+18 GBrain+Forgejo)→integrity-staging→restic, wired into campus-backup (daily 03:30); closed WAL
> crash-consistency AND the product-DBs-were-in-no-backup gap (restore core-be → integrity=ok, chat_turns=77). **Both moats — hanko seal +
> bbox citation — PROVEN LIVE.** OPEN (founder): Mutant D/D' web-lane doctrine (recommend sanction-as-exception) · Email/Calendar mailbox cred
> (set in WS `~/.shinrai/product.env`) · next = F1b Litestream / F2 fs-immutability+restore-drills / cross-page shell polish. Details: STATUS.md +
> memory `state-2026-06-16` + `moat-approve-error-semantics-2026-06-16`.

> ❌ **2026-06-15 P10·C1 DEPLOYED + MEASURED → NO RECALL LIFT; DEFAULT OFF.** WS synced `78e5ceb→44348f9`
> (Forgejo-pull hangs → thin git bundle ff-merge), core-be rebuilt via compose (fastlane env preserved),
> C1 multi-query+RRF measured on JDocQA (`evals/c1_recall_eval.py`): baseline hit@1 0.70/@4 0.70/@8 0.75 vs
> multi-query 0.65/0.667/0.733 — **regressed** (Δ −0.05/−0.033/−0.017; ≈neutral even with original×3 weighted
> RRF) for **~8× latency** (169s vs 22s/60q). Root cause: monolingual-JA + strong bge-reranker → equal-weight RRF
> discards rerank order, variants dilute the good original signal, cross-lingual variant = noise. **Flipped
> `MULTIQUERY_ON` to opt-in (`SHINRAI_MULTIQUERY=1`); code kept fail-soft.** Revisit only on a genuinely
> cross-lingual / lexical-gap corpus + with variant-tail-only augmentation (recall-only, can't regress hit@1).
> Recorded: testdata/evals/README.md. **NEXT = P10·F1 crash-consistent SQLite backup (CRITICAL).**

> 🟢 **2026-06-11 P6/P7 LIVE on public domains.** `shinrai.shristyverse.com` + `shinrai-api.shristyverse.com`
> serve 200 via containerized cloudflared on `shinrai-net`. CF dashboard Public Hostnames fixed
> (`core-fe:3137` / `core-be:3001`); **ingress-shim removed.** ⏳ Rotate tunnel token (transited chat).
> Secrets: `/home/dev/.shinrai/product.env` + `cloudflared-credentials.json` (never in git).
> BE `CORS_ORIGIN=https://shinrai.shristyverse.com`. WS canonical checkout: `/home/dev/projects/shinrai-ws`.

> 💥 **2026-06-10 THE WIPE.** A rogue AI agent deleted: the Mac workspace (`~/Desktop/SHRISYVERSE-WS`,
> incl. the SHINRAI-Core git repo + the frozen oracle clone), the WS source trees (`/mnt/e/mac-share/projects/*`),
> ALL docker images+volumes (live product, genius, supabase, tenant data), ALL models
> (`/mnt/d/models` — gemma4-qat 31G + retrieval), and every recent backup (`/mnt/d/backups`,
> `/mnt/e/ai/backups` incl. same-day `core-data-pre-reseed`). The live domain is DOWN.
>
> 🔐 **OFF-SITE BACKUP (founder 2026-06-10): pushed to GitHub `jaishy0x/SHINRAI` (private) + on-prem Forgejo.**
> `git push origin main` now pushes to BOTH (origin has dual pushurls). gh account = **jaishy0x** (NOT 0xjaishy —
> different account; token in the Mac keychain, `gh auth switch --user jaishy0x`). Salvage tars were PURGED from
> git history (they held the restic+forgejo passwords) — `salvage/` is gitignored, lives on disk + WS restic only.
>
> 🧠 **SINGLE-GENIUS DOCTRINE (founder 2026-06-10): ONE model does everything, squeezed to MAX.** Dropped the 12B
> tier. The **Gemma 4 26B-A4B QAT (MoE ~4B active) + its mmproj** is the SOLE brain: text + tools + vision/doc-
> understanding + voice-understanding. Config (deploy/llm-stack): `-c 524288 -np 2 --kv-unified --reasoning-budget -1`
> → FULL 256K context per conversation (n_ctx_train=262144), 2 concurrent, UNLIMITED thinking. **Measured full
> stack 26.3/48GB (22GB headroom); TEXT+VISION verified live.** ASR→CPU. TRUST LAW: the VLM NEVER draws bboxes
> (deterministic extractors own coordinates; the 26B reads/verifies — G0-proven). Design supplement updated:
> docs/DESIGN-V2-SYNTHESIS.md + docs/EMAIL-CALENDAR-PLAN.md (odysseus IMAP/CalDAV lift, all writes moat-gated).
>
> ✅ **REBIRTH MILESTONES (2026-06-10, same day):** WS beast REBUILT FROM ZERO as code
> (`ops/ws-bootstrap.sh`, campus-doctor 8/8: docker+GPU-in-container, Forgejo :3000 loopback,
> dual restic E:+F: with real snapshots, networks, drives). Workspace home = `~/Desktop/SHINRAI-WS`
> (founder-chosen), **pushed to Forgejo `shristyverse-ops/shinrai-ws`** (tunnel: `ops/forge-tunnel.sh`;
> creds: Mac ~/.git-credentials + WS /mnt/d/secrets/). Design of record: `docs/PRODUCT-DESIGN.md`.
> NEXT: re-clone hermes-agent+odysseus refs → P2 models (gemma4 QAT, bge-m3, reranker, ASR) → P3 moat
> rebuild-from-spec → P4 persona-mesh build.
>
> **SALVAGED (verified 2026-06-10):**
> - ✅ restic snapshot `a52cfe60` (2026-05-19, repo `/mnt/e/shristyverse/backup-repo`,
>   password `/home/dev/.config/restic/password`) — frozen **Shinrai Production v0.1.0** (THE MOAT,
>   genius, mcps), factory, llm-stack, ops, docs → restoring to WS `/mnt/d/restore-20260519/`.
> - ✅ `/mnt/e/mac-share/factory/train-model/` — the live factory tree (untouched).
> - ✅ Codex's final 28-file FE/BE harvest → Mac `salvage/codex-ws-harvest-28files-20260610.tgz`
>   (files-DELETE route, deleteFile/deleteDoc store methods, oauth typo fix, moat save-generator
>   byte-parity test 6/6, FE polish + i18n).
> - ✅ This agent's context+memory: the COMPLETE old AGENTS.md, all gotchas/decisions, and the full
>   G1–G3 doc-ingest code (tables[], ODL adapter, PaddleOCR adapter + density gate + tests) — regenerable.
> - ✅ ollama + `gemma-code`; `/mnt/d/docs/WS-LAYOUT.md`; ops scripts (campus-backup/doctor, bootstrap-restic).
> - 🔒 TWO LOCKED restic repos with many snapshots (`/mnt/f/restic-snapshots`, `/mnt/e/archive/restic`)
>   — **FOUNDER: find these passwords** (password manager?); they may hold newer source.
> - ❌ Lost for good (unless the locked repos open): SHINRAI-Core git history (commits `38f4364`→`6ea3c30`),
>   live tenant/demo data, the QAT models (re-downloadable), cutover overrides + BRING-UP.sh.
>
> **NOW EXECUTING: `ROADMAP.md` — the from-zero rebuild.** P0 salvage → P1 survivability
> (Forgejo remote + 3-2-1 restic + blast-radius rules) → P2 WS infra → P3 moat resurrection →
> P4 core re-architecture → P5 doc-ingest/retrieval → P6 real datasets → P7 deploy+verify → P8 hardening.
> Architecture + drive doctrine: `docs/ARCHITECTURE.md`. Mac root: `~/Desktop/SHINRAI-WS/` (founder-chosen, 2026-06-10).

> 🟢 **2026-06-10 P4·5 MOAT-IN-LOOP SHIPPED + LIVE-VERIFIED (resume here → next = the KAIZEN loop).**
> Built exactly to `docs/MOAT-IN-LOOP-PLAN.md`, all 10 steps: `agents/shinrai/moat_signer.py` (path-bound
> shim to the byte-intact moat) · MOAT_SECRET plumbing (mk-home 6th arg; BE `src/lib/moat.ts` computed-
> specifier import + boot self-test; doctor containment check) · **10 mint-only tools 1:1 with the frozen
> union** (`agents/shinrai/tools/`, `_mint.py` core: tenant from the run session contextvar (BE-bound
> `user_id`, key-gated, never model input), product from home env, mint-then-self-verify, fail-closed on
> missing secret/tenant/product) · shinrai_* toolsets product-gated in the home config (corp: inbox/calendar/
> meetings/files/brain; edu: files/brain/grading/exams) · 3 ADDITIVE vendored hooks (toolsets merge, discovery
> import, advisory mutating union — VENDOR.md #10/#11; absent overlay → vanilla, fail-closed) · api_server
> pushes ONE additive `tool.result` frame for allowlisted mint results · agentRuntime validates fail-closed →
> persists token BYTE-INTACT into the ns-gated approvals table → emits `approval_draft` · landing SOLELY via
> `POST /agent/approve`: one-shot CAS → verify (NEVER re-sign) → tenant/product cross-check → sole executor
> dispatch (`src/lib/actionExecutors.ts`; real executors land P4·6+, no executor → 501 + claim released).
> **Gates: moat-loop.smoke 13/13 (mutants A–G + concurrency race; CAS-drop + neutered-signer drills RED-
> verified) · byte-parity 20/20 · save-gen 6/6 · turn/store/separation green · tsc clean.**
> **LIVE vs the real 26B (tunnel): JA email mint→approve→landed EXACTLY once→replay 409; EN calendar mint;
> foreign tenant/product walled (409/empty list); reject = no side effect; BE log clean.** Live finding fixed:
> the model CLAIMED a draft without calling the tool → persona now carries the approve-then-send tool doctrine
> (never claim a draft without a draft_id) + write toolsets; re-verified one-shot EN mint. Recipe in STATUS.md.
>
> 🟢 **2026-06-10 P4·7–P4·10 BUILD LADDER COMPLETE (resume here → next = P5 real datasets).**
> **P4·7 GBrain ✅** degraded-mode RAG (Sudachi FTS5 + dense/BM25 RRF → rerank; ns SQLite; BE groundInBrain→agent_sources; brain pytest 54/54).
> **P4·8 FE shell ✅** Next.js :3137, brand tokens, EN/JA i18n, Assistant SSE + trace + approvals + sources panel.
> **P4·9 TRUST ✅** citationLadder [n] verifier → citation_verification frames; FE bbox overlay + clickable refs.
> **P4·10 persona mesh ✅** orchestrator/inbox/calendar/grading/exams personas; FE handover/plan frames; Education skeleton pages.
> Kaizen persona fix merged. P4·6 recall gate: proceed with measured baseline (founder decision locked in STATUS).
>
> 🟢 **2026-06-10 P4·6 INGEST SIDECAR BUILT + ADVERSARY-HARDENED (historical — see above for current next step).**
> Built to `docs/INGEST-PLAN.md` (11 steps) in `projects/shinrai/ingest/` (uv pkg `shinrai_ingest`).
> **Hybrid engine:** LiteParse 2.0.7 text+bbox+page-segment spine (real engine, Mac-runnable) · ODL
> 2.4.7 tables lane (hardened DIRECT-child JVM spawn — the wheel's `run_jar` is timeoutless — +
> `-Xmx`/concurrency-sem; the ONE bottom-left→top-left flip lives in `coords.py`; fail-soft `[]`;
> `layout_mode` default off) · PaddleOCR-jpn 2.10 behind LiteParse's `ocr_server_url` (separate
> OCR_API_SPEC image, `det_limit_side_len=2880`, polygon-forwarding, thread-locked, **language
> allowlist = zero runtime egress**) · chunker **lifted verbatim** from internal-rag @8b90cc7
> (char-span + page-span tracking — the citation primitive). `POST /ingest` additive contract
> `{source_kind, chunks[], tables[], regions[], assets[]}`; the sidecar **NEVER embeds / writes-brain /
> egresses** (Node owns those); ns fail-closed defense-in-depth. `coords.py` = THE single conversion
> module, every parser ships a render-verified golden bbox overlay. **THE HIGH pixel-cap finding
> CLOSED** (per-page budget now WIRED into the live parse path + PIL ceiling).
> **Gates: Mac `uv run pytest` 99/99 · mutants A–H RED-verified · adversarial-verify (workflow
> w40nil470) 20 findings, ALL survived refutation → distinct defects FIXED** (zip-bomb prefix
> fail-open, dead pixel-budget, NUL→cells, OCR engine thread-safety, OCR-egress language allowlist,
> ODL heap/concurrency caps, tenant control-char log-injection, ghostscript no-op, license-manifest
> vs the real JAR incl. JJ2000-use-restricted) — ledger `agents/ADVERSARIAL-VERIFY-P4S6.md`.
> **AGPL gate (resolved clean):** the gs build-assertion fired, but it was a FALSE POSITIVE — the regex
> `libgs` matched the base image's `libgssapi-krb5` (Kerberos, MIT). Verified real `ghostscript`/`libgs10`
> are a *Recommends* excluded by `--no-install-recommends` (NOT installed even with LO+IM). So the
> office/image funnel STAYS, the image IS AGPL-clean, and the assertion now matches package identity
> (`ghostscript|libgs[0-9]+|libgs-common`). Lesson: a too-broad license grep is itself a defect.
> **⚠️ RECALL = FOUNDER-GATED (the INGEST-PLAN step-10 OPEN item, NOT a code bug):** WS real-engine JA
> char-bigram recall on SYNTHETIC rasterized-born-digital fixtures = **s104 0.858 · 085 0.724 · ja 0.761**
> (dpi 150→300 was a real fix, lifted s104 from 0.293). The 0.907 threshold came from a DIFFERENT
> pre-wipe corpus; **G0's own best was 0.883 (< 0.907)** so it was never met even there. Per the plan:
> do NOT improvise a second text lane — threshold-recalibration / spine-fallback is a founder decision,
> and genuine-scanned validation deepens at P5/P6 with real datasets. Numbers in `ingest/eval/`.
> **NEXT = P4·7 GBrain** (degraded-mode RAG first; consumes the `/ingest` contract).

> **P4·5b KAIZEN ✅ SHIPPED + LIVE-VERIFIED (same day, founder pulled forward):** `agents/kaizen/kaizen.py`
> — offline PROPOSE-ONLY improvement loop (reads logs → 26B proposes → `kaizen/<ts>` branch via detached
> worktree, main untouched, human merges = the approval). Allow-list 6/6 verified (moat/BE/hermes/traversal
> refused). First live run detected the real claim-without-mint incident from logs and proposed the persona
> fix → **branch `kaizen/20260610-051359` MERGED ✅** (STATUS P4·5b). Rejected SIA levers: weights +
> scaffolding self-rewrite (the wipe's failure mode). 🔑 GOTCHA: open-ended review asks → the 26B deliberates
> forever; `response_format:{"type":"json_object"}` makes it answer (use for EVERY structured synth call);
> distill SSE before feeding. ✅ MOAT_SECRET gate RESOLVED at P6: 64-char auto-provisioned in WS
> `~/.shinrai/product.env` (never in git; PM auto-provision authority per Learned Preferences).

---

## 0.5 THE COMPANY (read this as identity)
**Shristyverse G.K / スリスティバース合同会社** — an AI startup in Japan. Every product is
**bilingual JA+EN by construction** (never an afterthought). Every product **deploys on-prem at
client sites** — infra, AI models, RAG, the Brain: ALL local, zero cloud on client data; develop
with the client-on-prem deployment in mind at every step. And everything we build must be
**latest + SOTA** in technique and technology — we do not ship yesterday's stack.
The Mac workspace (`~/Desktop/SHINRAI-WS`) and the WS drives serve MULTIPLE company projects:
today `projects/shinrai` (corporate + education); future products land as siblings.

## 1. THE PROJECT
**SHINRAI (信頼)** — bilingual (EN/JA) **on-prem agentic AI workspace for Japanese enterprises**.
Two products on shared infra: **Corporate** (email · calendar · meetings · files · approvals · knowledge)
and **Education** (grading · exams · files). The moat = the **HMAC approve-then-send HITL gate** +
**Edu⟂Corp data separation**. Live domain: `shinrai.shristyverse.com` (LIVE since 2026-06-11).
The product LLM is ONE on-prem model: **Gemma 4 26B-A4B QAT + mmproj** (text+vision+voice-understanding);
bge-m3 embed, bge-reranker-v2-m3, faster-whisper ASR (CPU utility). **NO TIERS** (DECISIONS-2026-06-10 #6).

## 2. SACRED INVARIANTS (never violate)
1. **HMAC byte-parity** — Python==Node canonicalJson+sign+verify byte-identical (20/20 + save-gen 6/6).
2. **The 10-member frozen `ApprovalActionKind` union never widens.**
3. **Edu⟂Corp separation** — bidirectional zero-leak at every layer; `product` from header/context, never a body.
4. **On-prem** — no cloud LLM/ASR/embed/OCR on tenant/student/corp data. Ever.
5. **Fail-closed** — auth/approval/separation gates BLOCK on error.
6. **The frozen oracle is read-only** — never mutate its SOURCE (runtime env/config OK).
7. **Brand engraving** — every shipped model artifact carries SHRISTYVERSE G.K (JAPAN) + スリスティバース合同会社.
8. **Verify-state before asserting** — check the live system before baking IPs/paths/ports/ids anywhere.
9. **EN+JA bilingual, zero leakage** (language policy in §3).
10. 🆕 **SURVIVABILITY** — every repo has the Forgejo remote; commit+push at every green step; restic
    snapshot before ANY destructive op; archives MOVE to `/mnt/e/archive/`, never delete; restore drills monthly.

## 3. HOW I WORK (durable rules)
- **Chrome-devtools full-stack verify** before declaring product work done: real rendered behavior,
  EN⟂JA, separation, moat surfaces, console clean. Never off the diff alone.
- **Full autonomy** (founder mandate 2026-06-10): never ask between steps; plan as PM; execute via /loop
  until verified. Surface only founder-only creds/decisions + broad-blast-radius destructive ops.
- **Verify by runtime effect; trust-but-verify; re-run real gates.** Mutation-prove security/separation tests.
- **NO TIERS** — one model, one endpoint; orchestrator = a role, not a model (DECISIONS #6). **Agentic, not toggles.** **UI cleanliness** (one affordance).
- **Language policy:** chat mirrors the user's message language; artifacts follow recipient/source language;
  UI chrome follows locale; user content never auto-translated; identifiers stay canonical.
- `Cache-Control: no-store` on tenant-private reads; new HTTP verbs need CORS allow-list updates.
- Restart daemons before smoke after BE changes; `run_in_background` for anything outliving a turn.
- **Test fixtures travel by file path (curl -F), never hand-transcribed base64** (same-length corruption bit us).
- **Before any ws-sync/deploy: check for divergence** (the WS may carry uncommitted work from parallel agents — md5-manifest diff, harvest first). Prefer git push/pull via Forgejo over tar sync.

## 4. KEY DECISIONS (carried from the old brain)
- **ADR-0001 strangler clean-core**: carry the moat byte-intact; redesign accreted layers. The frozen tree = parity oracle.
- **ADR-0002 durable workflows** (DAG IR, nonce idempotency) · **ADR-0003 brain graph-RAG** (bge-m3 + ns-gated VDB,
  groundInBrain pre-step, honest-503) · **ADR-0004 vertical packs** (action_kinds ⊆ frozen union) ·
  **ADR-0005 genius-proxy** (Core proxies the genius; tokens pass byte-intact, no re-sign) — P4 evolves this
  behind a clean orchestrator interface (a seam only — NO second model behind it, DECISIONS #6).
- **Model doctrine:** official high-level models only (no custom finetunes for now); swap-by-env;
  engrave-by-metadata pre-GA (founder-gated). ONE model, NO TIERS (DECISIONS #6).
- **Extend UI (extend-hq/ui) — evaluated 2026-06-11, ADOPT SELECTIVELY post-GA (FE polish track).**
  MIT, shadcn-registry copy-in (source lands in OUR tree — doctrine-perfect: customizable, no vendor
  runtime, no API key documented). 502★, prod-tested by Extend. Adopt: `pdf-viewer` +
  `bounding-box-citations` (upgrade the hand-rolled P4·9 TRUST overlay), `docx/xlsx/csv viewers`
  (real gap — sources panel can't preview office docs we ingest), `file-upload`/`thumbnail`
  (composer). SKIP: e-signature (approvals are HMAC moat, not e-sign). Adoption gates: per-component
  transitive-license check (the AGPL lesson — verify what the viewers wrap), chrome-devtools
  zero-egress check (invariant #4), JA fixture render check (CJK undocumented). github.com/extend-hq/ui
- **Knowhere (Ontos-AI) — evaluated 2026-06-11, NOT adopted; pattern-steal the hierarchy idea (eval-gated).**
  Founder raised the doc-memory layer github.com/Ontos-AI/knowhere (Apache-2.0, 1.2k stars, open-sourced
  2026-05-07). Verified blockers: default pipeline calls CLOUD LLMs (DeepSeek summarize, Qwen-VL image
  descriptions; self-hosted variant still expects provider APIs) — violates invariant #4 on-prem; default
  parser = MinerU (we DROPPED it at the license gate); infra = Postgres+Redis+Milvus — replaces GBrain's
  ns-gated one-SQLite-per-tenant×product separation primitive; no JA/CJK support documented (we are
  Sudachi-first); chunks would not carry our bbox/char-span TRUST citation primitive; benchmarks are
  internal, no methodology. Per OSS=pattern-steal doctrine: the VALID idea is hierarchy retention —
  a deterministic `section_path` (heading-trail) per chunk derived from ingest's existing layout data
  (NO LLM, bbox TRUST intact) + path signal in GBrain retrieval fusion + optional offline 26B section
  summaries. Recorded as a POST-GA eval-gated GBrain enhancement (same gate as graph: only if eval shows
  recall/accuracy lift on the P5/P6 real-corpus baseline). Do NOT adopt the stack.
- **yuxinlu1/gemma-4-12B-coder-fable5-composer2.5 — downloaded + LIVE-TESTED 2026-06-16; DEV/EVAL coding model only, NEVER product.**
  Founder: "get this model in the WS, test it, + a system to easily switch models such that others stop." Facts (HF card): base
  google/gemma-4-12B-it; a **Python-coding distill** (Composer-2.5 + Fable-5 CoT); **Gemma Terms** (hobby, as-is); GGUF Q2_K/Q4_K_M/
  Q6_K/Q8_0, **no mmproj (text-only)**, 131K ctx; no benchmarks; **English-only (no JA)**; **NOT safety-aligned, reduced refusals.**
  Downloaded Q6_K (9.79GB) → `/mnt/d/models/gemma4-coder/`. **Live-tested on the WS (2 rounds, product down ~2min each, restored).**
  🔑 **CORRECTION (round 2, founder-prompted): the model DOES have Japanese.** Round-1's "JA empty" was a CONFIG BUG (no
  `--reasoning-format` + tiny max_tokens → this model reasons-first, so the answer went to reasoning / never emitted) — the SAME
  qwopus thinking-empty bug. With **KV-quant q8_0/q4_0 + `--reasoning-format deepseek` + generous max_tokens**: JA keigo business
  email = STRONG (お世話になっております…誠に勝手なお願いで恐縮ですが), grounded JA contract Q&A = PERFECT (「賃料の支払期限は毎月25日です」),
  coding excellent. **JA caveats:** drifts to EN on some JA prompts (1/3); KV-quant HALVED speed (~30 tok/s q8_0/q4_0 vs 67 tok/s f16).
  **A/B as a FAST-LANE alt vs qwopus** (same cited web-synthesis task, both grounded+cited+bilingual, comparable quality): qwopus
  **156 tok/s** vs coder **32 tok/s** → qwopus STAYS the fast-lane (5× faster at equal quality; the fast-lane is about speed).
  **VERDICT (corrected, data-backed): still NOT the product genius** — not for "no JA" (it has JA) but for **(a) no vision/mmproj**
  (the genius reads doc images/scans), **(b) not safety-aligned** (tenant/student drafting), (c) JA language-follow drift + a 12B's
  JA-depth < the 26B-A4B on the hardest enterprise reasoning. **And NOT a fast-lane win** (5× slower than qwopus). **Best home = the
  kaizen/forge DEV-LOOP coder** (EN coding excellent @ 67 tok/s f16) — its real strength. Registered as `coder` in the switcher (config:
  KV q8_0/q4_0 + reasoning-format deepseek). Source: huggingface.co/yuxinlu1/gemma-4-12B-coder-fable5-composer2.5-v1-GGUF.
  - **`ops/ws-llm-switch.sh` generalized 2026-06-16 → a MODEL REGISTRY w/ true mutual exclusion.** Every `switch` STOPS ALL GPU chat
    models first, then starts one (embed :8220 + rerank :8221 always up). Targets: `product` (genius+qwopus, the live default) · `genius`
    · `qwopus` · `north` · `coder` · `status` · `list`; generic `run_gguf()` so a new model = one case. ⚠ switching to an eval model
    (north/coder) takes the PRODUCT DOWN (GPU is full at ~48/49GB) — restore with `ws-llm-switch.sh product`. Bug fixed during the test:
    the qwopus restore required `-x` but ws-qwopus-fastlane.sh is committed 644 → now `-f` + `bash`.
- **microsoft/FastContext-1.0-4B-SFT — evaluated 2026-06-15; NOT a product model; optional kaizen/forge dev-loop accelerator.**
  Founder raised it. Facts (HF card): a CODE-REPOSITORY exploration subagent — parallel read-only READ/GLOB/GREP
  over a source tree → compact file-paths + line-ranges to a main coding agent; base Qwen3-4B-Instruct, 262K ctx,
  **MIT, NON-gated**; in Mini-SWE-Agent +5.5% SWE-bench resolution, −60% main-agent tokens. VERDICT: **no product
  fit** — SHINRAI is a JA+EN workspace, users never explore code; and our retrieval is bbox-anchored DOCUMENT RAG
  (GBrain), not code line-ranges. **Real fit = the internal dev loops** (kaizen reads the repo+logs to propose
  improvements; forge codes backlog tasks) — FastContext is purpose-built for exactly that and could make them
  faster/cheaper; 4B + MIT + non-gated → clean to run WS-side alongside the stack. But that's WORKSTATION dev tooling,
  NOT shipped to client boxes → niche, eval-gated, optional. The transferable PATTERN (cheap explorer subagent →
  compact citations → saves the expensive model's tokens) SHINRAI ALREADY runs (GBrain RAG + qwopus fast-lane +
  shinrai_read tools + C1 query-rewrite), so it validates the architecture more than it adds. Source: huggingface.co/microsoft/FastContext-1.0-4B-SFT.
- **DB ARCHITECTURE — STAY ON SQLITE (deep-research-verified 2026-06-15; do NOT migrate to Postgres).**
  Founder asked whether to move to Postgres+pgvector(+AGE) like the IDEABOX siblings. `/deep-research`
  (109 agents, 26 sources, 25 claims adversarially verified) returned a high-confidence STAY: at SHINRAI's
  scale (~thousands of vectors/ns) SQLite brute-force vector search = EXACT recall (Recall@20 1.0, no ANN
  tuning); file-per-(tenant×product) is the strongest Edu⟂Corp isolation primitive + the simplest restic
  backup unit; embedded/serverless = zero daemon/port for air-gapped per-client boxes (pgvector's OWN
  decision rule cedes "edge/local-first" to embedded SQLite); JA-FTS already solved (Sudachi mode-C +
  FTS5 BM25; sqlite-vaporetto exists as a drop-in). The verifier KILLED the main pro-Postgres claims 0-3
  (in-HNSW tenant filtering without a join; pgvector ANN-flexibility superiority; horizontal-scaling-as-
  decisive-reason; the Qdrant-vs-pgvector QPS figures). The ONE real SQLite limit = single-writer (even in
  WAL) → mitigated by WAL + busy_timeout + short write txns (Core BE already had it; GBrain nsstore now does
  too). OPEN empirical gate: write-contention at ~100 users was not benchmarked → extend ws-load-verify
  before declaring safe at the top of the range. ESCAPE HATCH (per-deployment only, if a client outgrows
  single-writer): consolidated Postgres + pgvector + pg_search(BM25) + PGroonga/Lindera(CJK), **schema-per-ns**
  (NOT row-level tenant_id — refuted), bge-m3 already self-hosted so no re-embed. Full report + findings:
  memory `db-architecture-decision-2026-06-15`. Roadmap: P10·E.
- **hermes-agent web search — re-evaluated 2026-06-15 (latest upstream); pattern-adopted, OURS exceeds core.**
  Founder: "check latest hermes agent updates · how well it does web search · implement all." Upstream =
  `github.com/NousResearch/hermes-agent` (MIT, v0.16.0 2026-06-06; our pin 68a997f is contemporary). FINDING:
  hermes CORE has **no** deep-research / multi-hop / reflection / planning / citation engine — research is
  emergent (web_search→web_extract chaining) or in a 3rd-party plugin (`hermes-web-search-plus`, multi-CLOUD,
  steal patterns only). **Our `web_research` (reflect-loop + genius-synth + bbox/[n] citations + on-prem
  SearXNG + per-turn web gate) EXCEEDS hermes core on depth + TRUST.** ADOPTED (MIT, on-prem-safe): the
  time-budgeted-research / keep-partial-results pattern (shipped: deep_research budget_s=75 + fetch deadline);
  the "call once, present" anti-redundancy nudge (deep tool-result note). DEFERRED (future, low marginal value
  vs what we have): size-tiered extract (we already cap text+bytes), raw-accessibility snapshot, the
  3-chokepoint injection scan + tool-output delimiter markers (we already UNTRUSTED-fence + scan_threats).
  REJECT: all cloud search/extract backends (Tavily/Exa/Firecrawl-cloud/xAI/Brave/DDGS) — invariant #4.
  Hermes real weakness (avoided here): the model browsing instead of searching → hallucinating (we route
  through web_research, gated). Sources: github.com/NousResearch/hermes-agent + /docs/.../web-search.
- **deepagents (langchain-ai) — evaluated 2026-06-12, NOT adopted as harness; pattern reference for P9·2+.**
  Founder raised github.com/langchain-ai/deepagents (MIT, 15k★, actively maintained — license CLEAN).
  It is a LangGraph-based agent RUNTIME (create_deep_agent → CompiledStateGraph) with middleware
  (planning, filesystem, summarization, subagents, skills, MCP). Verdict: replacing our vendored
  hermes runtime mid-P9 would be the highest-blast-radius move available for zero user value — the
  moat integration (contextvar tenant binding, mint-only tools, approval+clarify gateways, the
  BE↔runtime SSE contract, mutation-proven separation) lives IN the runtime we carry (ADR-0001 +
  P4·4 locked). Its feature set maps 1:1 onto what we ship or have queued (agent_plan frames,
  P9·2 delegate, vault lane, chat_summaries, skills toolset) — it validates the architecture.
  STEAL as reference: the middleware hook protocol (before-agent / wrap-model-call / wrap-tool-call)
  as the post-GA seam refactor shape, and its subagent budgeting ergonomics for P9·2 delegate.
  Also: adopting LangGraph wholesale violates OSS=pattern-steal. Sources: github.com/langchain-ai/
  deepagents, deepwiki.com/langchain-ai/deepagents (architecture/middleware pages).
- **OmniParse — evaluated 2026-06-11, NOT adopted; pattern-steal the single-entry ingest (shipped same day).**
  Founder raised github.com/adithya-s-k/omniparse (7.6k★, "one server, every format"). Verified blockers:
  repo is **GPL-3.0** (nothing GPL ships in our tree — the pdftoppm rule); its PDF lane is Marker/Surya
  whose model weights are **cc-by-nc-sa-4.0 with a <$5M revenue waiver** (the exact license-gate class
  that killed MinerU); README admits "non-English languages struggle" (we are JA-first — Sudachi +
  PaddleOCR-jpn det 2880 were chosen FOR dense JP); audio/video = Whisper *Small* (our kotoba-JA +
  large-v3-turbo are stronger); web lane = Selenium browser egress (we have SearXNG + guarded
  web_extract); Surya/Florence GPU lanes would contend with the 26B genius (ASR stays CPU by doctrine).
  Sources: github.com/adithya-s-k/omniparse (+ /blob/main/LICENSE, README).
  The VALID idea: ONE ingest entry point across modalities — implemented natively: BE /agent/ingest
  now routes audio extensions to the ASR sidecar (transcript → GBrain, same ns law); video lane
  queued P9·3+ (ffmpeg demux → same ASR path). Our sidecar already covers pdf/office/images/text-family.
- **DiffusionGemma 26B-A4B — evaluated 2026-06-11, NOT adopted (revisit when upstream matures).**
  Founder raised swapping the genius to `unsloth/diffusiongemma-26B-A4B-it-GGUF`. Verified blockers:
  llama.cpp support = DRAFT PR #24423 (CLI-only `llama-diffusion-cli`, NO llama-server /v1+SSE+tools,
  failing tests + CUDA crash report, awaiting ggerganov); GGUF repo ships NO mmproj (vision path dies);
  Google labels it EXPERIMENTAL with quality BELOW Gemma 4 and recommends Gemma 4 for production;
  Ollama support claim unverified (no library entry; dLLM issue #9474 open); SSE streaming semantics
  for 256-token block diffusion undefined; only OpenAI-compatible server today = vLLM FP8 (no GGUF).
  Re-evaluate when ALL of: PR #24423 merged WITH llama-server support · an mmproj ships ·
  tool-calling verified on a server runtime. Until then it may run as an eval-only side endpoint
  via `ops/ws-llm-switch.sh` (mutual exclusion), never as the product genius.
- **Qwopus3.5-4B-Coder-MTP (Jackrong) — LIVE-TESTED 2026-06-13, strong FAST-LANE candidate; adoption gated on the NO-TIERS decision (founder).**
  Founder raised it as a fast tier. Verified facts: base `Qwen/Qwen3.5-4B` (real, released 2026-03-02,
  multimodal family) · **Apache-2.0** (clean) · ships GGUF quants + a real `mmproj-F32.gguf` (645M) ·
  `ja` in language tags · self-reported "benchlocal" benchmarks = NOT credible (experimental community
  release, not safety-eval'd — ignored, ran our own). **Live-tested on the WS** (Q6_K 3.4G + mmproj on a
  temp llama-server :8004 in spare VRAM, genius untouched on :8003; ggml-org `LLAMACPP_IMAGE`, `--jinja`):
  • speed **90–152 tok/s** (~4–5× the 26B) • **tool-calling excellent** — correct `shinrai_send_email`
  call, valid JSON args, `finish=tool_calls` • `json_object` structured synth WORKS (valid JA triage
  classification) • **JA business email** = clean keigo (お世話になっております…何卒よろしく) • **RAG grounding** =
  correct answer + `[1]` citation in **23 tok / 0.3s** • **vision mmproj** reads real images (receipt line
  items). **Verdict:** legitimately capable, fast, clean-license fast-lane
  model — fits triage pre-pass · title-gen · `/suggest` · summaries · classification · kaizen/scout loops ·
  tool-routing. Does NOT replace the 26B genius for correctness-critical / deep-reasoning JA (grading
  nuance, exam authoring, legal tone) — a 4B's JA depth < 26B.
  **BLOCKER: introducing it = reversing the NO-TIERS sacred invariant (DECISIONS #6)** — that is the
  founder's strategic call, not a build decision. If no-tiers is revisited, wire it as a switchable second
  endpoint (extend `ops/ws-llm-switch.sh`; runs in spare VRAM alongside genius, no downtime) with a
  Core-side "fast-lane" router for the low-stakes surfaces above. GGUF staged at WS `/mnt/d/models/qwopus`.
  - **2026-06-14 FOLLOW-UP (thinking-ON fix + doc→HTML + bbox, founder explored "replace the doc pipeline").**
    🔑 **THINKING-ON RESOLVED — earlier "empty content" was a config bug, NOT a model defect.** Fix:
    launch with `--reasoning-format deepseek --reasoning-budget -1` (+ `--jinja`) and give an adequate
    `max_tokens` budget — the server then splits `<think>` into `reasoning_content` and emits the answer as
    `content`. Re-tested thinking-ON: JA email `finish=stop` reasoning=1417c + real content; RAG `毎月25日です。[1]`;
    KV quantized `-ctk q8_0 -ctv q4_0` like the genius. So thinking STAYS ON in any adoption.
    • **doc→HTML = a real strength**: fed a receipt image → faithful `<table>` with `<thead>/<tbody>`, colspan
      subtotals, correct line-items + totals. Vision+coding genuinely reconstructs document STRUCTURE well.
    • **bbox = FAILS the TRUST bar (upholds the sacred TRUST LAW).** Synthetic known-position IoU test
      (3 words, 800×600): the model emits Qwen-native `bbox_2d` but every box scored **IoU≈0** (coarse
      region only — systematically too low/narrow) under BOTH pixel and 0-1000-normalized interpretations.
      Caveat: raw llama.cpp/mtmd does NOT apply Qwen's processor coordinate-rescale, so this is the
      *deployment-relevant* result on OUR stack (llama.cpp), not a claim about Qwen-VL + HF transformers.
    **DECISION on "replace the entire doc pipeline with this model":** NO for citations — a VLM owning
    bboxes breaks the moat (click→highlight-rectangle TRUST). Deterministic extractors (LiteParse/ODL)
    REMAIN the source of truth for text + bbox. Also a VLM can hallucinate text during transcription,
    unlike deterministic OCR — it can't be the sole text source without a verbatim-fidelity eval. The VALID
    capture of the founder's insight: ADD Qwopus doc→HTML as an OPTIONAL structural-enrichment layer
    (tables-as-HTML in the grounding context to reduce structure hallucination by the genius), with
    citations STILL resolving to the deterministic bboxes — augment, don't replace. Eval-gate any adoption.
  - **2026-06-14 ADOPTED as the FAST-LANE for web-research synthesis (founder DIRECTED — NO-TIERS #6 reversed
    for low-stakes synthesis).** Sacred invariant #6 (one model, NO tiers) is now: ONE genius (26B, the
    correctness-critical brain) + ONE fast-lane (Qwopus 4B) for latency-sensitive, low-stakes synthesis ONLY.
    Wiring: `llm-qwopus` runs CO-RESIDENT on the GPU (:8004, ~4.2GB text-only, KV q8_0/q4_0, restart
    unless-stopped) alongside the genius (~28/49GB total; watch peak vs the 26B's 2×256K). `SHINRAI_FASTLANE_URL`
    (=http://127.0.0.1:8004/v1) is exported to the runtime by ws-product-deploy. The 26B stays the brain for
    grading/exams/legal-JA.
  - **2026-06-14 EXPANDED (founder: "connect the small model, superfast everything; qwopus thinking max for web
    research, no hallucinations") — SHIPPED + live-verified.** TWO surfaces, TWO settings:
    • **BE utility calls** (email triage · rolling summaries · `/suggest`) → fast lane **thinking-OFF** via the new
      `BE/src/lib/llm.ts` (genius lane + qwopus lane, fail-soft fallback to genius). Sub-second (0.3s probe). The
      BE reaches qwopus by the llm-stack-net SERVICE NAME `http://llm-qwopus:8080/v1` (compose var
      `SHINRAI_BE_FASTLANE_URL` — NOT the host export `SHINRAI_FASTLANE_URL`=127.0.0.1:8004, which is the
      RUNTIME's loopback and would be the container's own loopback if it leaked in). Also fixed: core-be wasn't
      reachably on llm-stack-net → its direct genius calls had been silently degrading.
    • **web_research synthesis** → fast lane **thinking-ON / MAX** (`enable_thinking:true`, 32k-token CEILING so
      reasoning is never truncated, top_k 6 sources). 🔑 **The earlier "thinking-ON spirals to empty" was a
      CONFIG bug, now RESOLVED**: the container's `--reasoning-format deepseek` + an adequate `max_tokens` budget
      make it emit reasoning to reasoning_content and the answer to content. PROVEN LIVE (grounded + cited, no
      hallucination): "Kubernetes 1.36.1 … User Namespaces GA [1][4]"; module e2e correctly distinguished a
      nav-menu source from a content source and refused to invent absent features. Qwopus context bumped
      16k→**64k** (`ops/ws-qwopus-fastlane.sh`, the now-as-code launcher; +1.5GB, genius safe) so the thinking
      budget is never clipped. TRADEOFF: web synthesis ~84s (thinking + co-residence contention) vs 11s
      thinking-off — founder chose depth-over-speed for web research; the keepalive holds the SSE; knobs:
      `SHINRAI_FASTLANE_THINKING` (default 1), `SHINRAI_FASTLANE_SYNTH_MAX_TOKENS` (32768), top_k. `_fastlane_synth`
      logs the finish=length truncation case so a non-empty-rate regression is observable.
  - **2026-06-14 GENIUS-SWITCH EVAL (founder asked "switch the genius to Qwopus, test with all docs") → VERDICT: DO
    NOT SWITCH. Keep the Gemma-26B as the genius; Qwopus stays the fast-lane.** Stood Qwopus up in genius-mode
    (128k ctx + mmproj vision + thinking-ON), co-resident with the live 26B (reversible, product never disrupted),
    and ran an 8-probe head-to-head judged by a 17-agent panel (2 judges/probe + synthesis). Result: **Qwopus won 0
    probes outright; the 26B won the 4 JA-depth probes (keigo email, grounded JA contract Q&A ×2, JA summary); the
    rest were TIES** — EN grounded reasoning (10/10), grading correctness, hallucination-guard (both refused to
    invent), tool-routing. **ZERO hallucination from either model on any probe** — the founder's max-thinking+grounding
    thesis HOLDS for grounding/safety/grading/routing, but a 4B's JA depth (keigo register, contract-nuance like
    computing ¥300,000 / the 転貸 conditional) trails the 26B — exactly the JA-enterprise moat. Switching = silent JA
    regression on grading/exams/legal tone (no alarm). So: 26B = brain; Qwopus = additive fast-lane (web research,
    triage, summaries, /suggest) where it ties + is faster. Any future correctness-critical routing to Qwopus is
    gated by a JA-depth eval on the P5/P6 real corpus (parity on keigo + grounded JA doc-QA required first). The
    eval-mode config (128k + vision) was KEPT as the fast-lane default — a real web-research grounding/vision upgrade
    (VRAM 30/49GB co-resident, safe). TRUST invariant unaffected: VLM bbox fails the bar in BOTH models regardless.
  - **2026-06-14 SELF-CORRECTING (reflexion) TIER — EVALUATED, NOT ADOPTED as a default.** Founder idea: a
    "genius self-correcting small model" (draft→self-critique→revise on Qwopus) as the default brain for "all other"
    work, 26B reserved for super-genius/reports. Built `llmSelfCorrect` (BE/src/lib/llm.ts, fail-soft: empty/NO-FIXES
    critique or empty revise → returns the draft) + a 3-way eval (plain vs reflexion vs 26B, 2 judges/probe).
    **Verdict: reflexion does NOT pay off as a live tier** — slower than the 26B (18–87s vs 3–14s), FRAGILE (keigo
    revise spiraled to EMPTY), and no net quality on hard tasks: matched the 26B on doc-QA/summary (where it beat
    plain by adding the ¥300,000 computation), but a NO-OP on grading (critique empty, byte-identical to draft) and
    REGRESSED on keigo (empty) + report-gen (thinner). In 3/5 probes the critique returned 修正不要/empty → the
    "gains" are mostly the draft. **FINAL ROUTING (data-backed, = what's already wired): 26B = reports · grading ·
    exams · free-form JA keigo · legal tone · external/high-stakes drafts · doc→HTML; PLAIN fast Qwopus (thinking-off,
    3–14s) = triage · /suggest · summaries · web-research synth · tool-routing · internal doc-QA. NO reflexion tier
    on any live/user-waiting surface.** `llmSelfCorrect` is kept ONLY for possible offline/background quality passes
    (with a max-token + ~15–20s wall-clock cap so it can never exceed the genius's own latency). Founder's 26B-for-
    deep / small-for-the-rest split is CONFIRMED — just with plain fast Qwopus, not reflexion.
- **OSS = pattern-steal, never code-lift** (auth especially). Internal-RAG adoption: lift Protocols/prompts,
  rebuild adapters on our models; PyMuPDF(AGPL)/MinerU dropped; ODL pinned ==2.4.7 (license gate C1).
- **Hybrid grounding** with explicit ACTION POLICY (prompt changes re-verified on knowledge AND action queries).

## 5. HARD-WON GOTCHAS (the expensive ones — carried forward)
**LLM/genius:** Ollama app injects 256K ctx (use per-model num_ctx Modelfiles); gemma4 QAT thinking control =
`reasoning_effort:none` on /v1 (NOT chat_template_kwargs — poisons); on llama.cpp/jinja `reasoning_effort:none`
does NOT stop thinking — give raw synth calls ≥4k tokens (CoT stays in `reasoning_content`); think_again
deepening = net-harmful on small/capped models; depth does NOT need thinking; restart genius + clear pycache
after model changes; `uv run python -m uvicorn` (stale-shebang trap).
**FE:** Next rewrites are BAKED AT BUILD — proxy targets must be build args (`CORE_API_PROXY_TARGET`);
`docker compose build` may cache-hit stale FE layers — use `--no-cache` for FE source changes; verify deploys
via chrome behavior, never bundle greps; stale `.next` → rm + restart; multer originalname is latin1;
`Number(null)===0` clamps missing localStorage keys; chrome `fill` vs React onChange (native setter + input event);
chrome `upload_file` needs workspace-root paths + may not fire FE file-chooser handlers (use curl -F + session token);
a `/send/i` selector can hit "Approve & Send" — use exact aria-labels.
**Sidecar/Python:** subprocess engines must be DIRECT children with `timeout=` (the ODL JVM hang);
sync parse on the event loop wedges /health → `run_in_threadpool`; paddle needs libgomp1+libgl1+libglib2.0-0
on slim; bake OCR models at build AS the runtime user (zero runtime egress); density-gate OCR (~150 chars/page);
✅ CLOSED (P4·6 step 4): the HIGH pixel-cap finding — `ingest/shinrai_ingest/guards.py check_pixel_budget()` (per-page budget pre-render) + PIL MAX_IMAGE_PIXELS hard ceiling; huge-MediaBox DoS fixture proves rejection.
**Moat/separation:** DB walls ≠ API gates (mutation-prove both directions); pending approvals must be
BE-persisted (FE context dies on reload); approval tokens stored byte-intact, signature = the only authorization.
**Rerank (G4, contract verified live):** `POST http://rerank-baseline:8221/rerank {query, passages[], top_n?}`
→ `{results:[{index,score}]}` (bge-reranker-v2-m3; JA discrimination 0.9994 vs 0.0001).
**OCR (G3, validated):** PaddleOCR-jpn det_limit_side_len=2880 (default 960 near-zeroes dense JP);
paddleocr==2.10.0 + paddlepaddle==3.3.1; pypdfium2 raster (pdftoppm is GPL — never ship);
JP-scan char-bigram recall 0.907 @16s/page; born-digital fast path 0.3s.

## 6. FOUNDER & ENVIRONMENT
- **Founder Shivashish** (kunio.goto@ideabox-it.com) — vision + strategic override; voice-mode prompts
  (read for intent); maximum autonomy; terse action-first reporting; no-ego, ship-everything.
- Mac M5/24GB (thin terminal) · WS `shristyverse-win` RTX 6000 Ada 48GB/128GB/~26TB, WSL2 Ubuntu-24.04 user `dev`,
  SSH BatchMode OK. Corporate SSL bundle `~/.certs/claude-ca-bundle.pem` for HTTPS code.
- Core login: `/login` is EN/JA email+password only. Public signup and the retired shared demo identity stay disabled;
  operator bootstrap credentials are file-backed and version-bound. Scoped sub-only tokens are reserved for explicit
  ops smoke paths and are product-bound (`corporate` or `education`).
- IDEABOX Internal-RAG source: `~/Desktop/IDEABOX/RAG/internal-rag` (survived — pattern source for P5).

## Learned User Preferences

- Dual-agent team: Cursor (Composer) = project manager / WS deploy-verify; Claude Code (Fable 5) = Mac implementation engineer — bounded slices with explicit PM go only; do not dump bulk onboarding or multi-step playbooks in one message.
- When `STATUS.md` and `ROADMAP.md` disagree on phase numbering, follow `STATUS.md`.
- The live product GPU stack co-residents genius (:8003) + qwopus (:8004) + Qwen3.5-9B vision (:8009) via `ops/ws-llm-switch.sh product`; other registry targets (north/coder/ernie/genie) remain mutually exclusive and take the product down — always restore with `ws-llm-switch.sh product`.
- After verified product/deploy work, always commit and push to both remotes without asking; PM has full autonomy for merge, deploy, and MOAT_SECRET auto-provision (founder need not know the secret). Skip only hook-state/cursor cruft and secrets.
- Compulsory workflows (greploop, claude-code-supervisor) run one-by-one in sequence, not batched.
- Mac is a thin dev terminal only — live product, GPU stack, and OAuth run on WS; keep local MCP/Claude Code/Chrome load minimal; verify UI at live product-scoped URLs on `shinrai.shristyverse.com` (`/corporate/*`, `/education/*`, `/factory/*`), not local `npm run dev`/docker.
- UI/FE work is not done until committed, pushed to origin main, WS-deployed, and visible on live product-scoped URLs; sign-off requires live browser verify on product-scoped routes. `docs/DESIGN-LANGUAGE.md` is the binding craft contract — redesign pages one-by-one as agent cockpits (§1: what is mine · what needs me · one-tap genius actions). Factory operator surfaces treat users as professionals: no duplicate RFQ-flow step rails (sidebar + page banners), no onboarding-style workflow banners; Sketch uses a compact single-row toolbar with status inline. Sketch Review/clarify must size dynamically to the work (all holes/features, not a fixed plate+1-hole form), stay in sync with Extracted Spec (prefer labeled dims over collapsed entity sizes), and auto-minimize when status is `ready` (Edit reopens); never leave a silent Generate-design no-op.
- Email and Calendar cockpits should mirror Gmail edge-to-edge layout (toolbar with working prev/next + essential actions only, list/reader split, full-bleed reader; omit redundant page titles when side nav shows context). Inline email AI overview/summarize is OK in reader chrome (same fast-lane AI) but must not duplicate AssistantDock or add a separate agent rail; remove stale, non-working, or non-functional controls (including bulk-select checkboxes until select-all works). Email reader = unified scroll surface (Reply/Forward scroll with body; forward without AI; theme-matched HTML iframe, not a white card).
- Meeting transcriptions, email AI overviews/summaries, calendar event copy, and generated minutes follow the selected UI locale (`ja`/`en`); agent chat responses mirror the query language; AI-drafted email replies follow the source email's language until the user explicitly requests otherwise. Factory RFQ cockpit (locked exhibition design) uses discrete JA/EN UI language selection — chrome follows the locale switch, not mixed-language labels on one screen.
- Workstation-side stack (memory, models, DB, prompts, agents) should be genius-architected: fail-closed, observable, locale-correct, on-prem-only for tenant data. Evolve Factory in-place via Pipeline A strangler (`FACTORY_PIPELINE_MODE=pipeline_a`) — do not full-scrap the RFQ cockpit, moat, FE, or eval harness. FACTORY CAD = deterministic drawing parse → constraint graph → SketchIR → verify → CadQuery/STEP (Qwen3.5-9B topology proposal on every drawing + 26B QA reverify) — not raw model-emitted SCAD; CAD-J-space (primitives→constraints→features→executable CadQuery/STEP) is the target internal workspace, not a magical VLM “see→invent solid” path. Factory tier gates: prefer API eval (`ops/ws-factory-pixelrag-tier-eval.sh`) + small `--limit 3` / 1-doc-per-tier browser smoke over serial 30-doc browser runs (~10–12h); never restart `shinrai-factory` mid-browser-run; clear overlapping factory jobs / hung Unlimited-OCR before gates (GPU contention looks like “Failed to fetch” / endless extracting). Pipeline A runs on ingest OCR before PixelRAG when ready; PixelRAG+Qwen9B page fusion is the main pre-3D time sink — emit/render is fast once IR is good. Order forms and photos continue through Pipeline A and Qwen rather than stopping with no 3D. Customer handwriting/notes/crossed-out corrections should be classified separately from labeled geometry and clarified in the Factory assistant chat for operator verify before IR commits. Factory **Run sample** must load verified `handwritten-sketch` eval corpus fixtures (IR + PNG + SCAD emit pass) via the `/samples` API — never hardcoded fake inline IR. Sketch uploads must never show misleading placeholder 3D CAD when vision/OCR cannot infer geometry — surface honest `needs_review`/`vision_degraded` errors instead. Operator **Generate design** must re-verify on submit (never resubmit a stale failed `verify_report`); best-estimate underfit CAD after confirm is not quote-ready when cutouts/hole patterns are missing.
- Corporate, Education, and FACTORY SKUs must stay separate products with shared chrome patterns and shell/agent UI parity; manufacturing surfaces (Drawings/Sketch/Quotes/Factory Email) belong under FACTORY only, not Corporate/Education, and never surface sibling-product branding (sarkaar, hermes) in the SHINRAI client.
- Never paste credentials or app passwords in chat or git. The Core bootstrap password belongs only in its bounded
  operator secret file; tenant-private IMAP/OAuth secrets remain in validated WS `~/.shinrai/product.env`.

## Learned Workspace Facts

- WS canonical repo checkout: `/home/dev/projects/shinrai-ws` — use for ops scripts and `.env`; avoid relying on `/mnt/d` paths alone in deploy/smoke scripts. Client-site split: `deploy/product` = CPU product plane (core-fe, core-be, GBrain); `deploy/llm-stack` = GPU model plane (LLM, embed, rerank, ASR, ingest) — thin user clients talk only to Core, never model services; see `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`.
- **`ops/ws-llm-switch.sh` = the model REGISTRY** (mutually exclusive eval targets, tracked in `~/.shinrai/active-llm`; every switch STOPS ALL GPU chat models first). Targets: `product` (genius :8003 + qwopus :8004 + qwen9b :8009 = the live default) · `genius` (Gemma 4 26B-A4B QAT+mmproj, the JA-深 brain) · `qwopus` (4B fast-lane) · `qwen9b` (Qwen3.5-9B vision :8009 — doc markdown + Factory SketchIR Worker; `ops/ws-qwen9b-vision.sh`) · `north` (Cohere North-Mini-Code, coding eval) · `coder` (gemma-4-12B-coder Q6_K @ `/mnt/d/models/gemma4-coder/`, DEV/EVAL coding ONLY — English, not safety-aligned, never product) · `status` · `list`. ⚠ switching to north/coder takes the PRODUCT DOWN (GPU full ~48/49GB) — restore with `ws-llm-switch.sh product`. Always-on utilities (not switched): bge-m3 embed :8220, bge-reranker-v2-m3 :8221, kotoba-whisper + faster-whisper-large-v3-turbo ASR :8211.
- P6/P7 live on public domains (`shinrai.shristyverse.com`, `shinrai-api.shristyverse.com`) via containerized cloudflared on `shinrai-net`; FE product-scoped routes `/corporate/*`, `/education/*`, `/factory/*` (legacy flat paths redirect; login → `/{product}/assistant`); Factory nav is Assistant · Email · Cases (RFQ cockpit) · Sketch · Quotes · Files · Brain · Approvals, with `/factory/drawings` redirecting to `/factory/cases` and `/corporate/drawings` + `/education/quotes` redirecting to Factory; `/factory/calendar` redirects to Corporate; federated Spotlight omnisearch (`GET /agent/search`, header pill / ⌘K, portaled overlay); BE `CORS_ORIGIN=https://shinrai.shristyverse.com`; CF Public Hostnames → `http://core-fe:3137` (FE) and `http://core-be:3001` (BE) on `shinrai-net` — not `host.docker.internal`.
- Core production login is email+password via `POST /auth/login`; `POST /auth/signup` is a mutation-free retirement
  response. Boot provisioning requires operator email plus the bounded password file and creates only Corporate and
  Education memberships. Every password JWT carries the current `auth_version`, and `/auth/switch-product` rechecks
  that version plus the target membership before minting. Stale JWTs in `localStorage` (`shinrai.session`) cause
  `/agent/*` 401s, so FE clears expired tokens via `sessionAuth.ts`, routes `/agent/*` through `apiFetch`, and redirects
  on 401. Factory is standalone and is not a Core auth product.
- P10·F1 crash-consistent SQLite backup: `ops/ws-sqlite-consistent-backup.sh` (online `.backup` API) stages clean copies to `~/.shinrai/db-snapshots` for restic; wired into campus-backup.
- Production FE `Dockerfile.fe` bakes `CORE_API_PROXY_TARGET=http://core-be:3001` at build (Next rewrites; loopback breaks in compose). Long-running browser uploads (`/agent/ingest`, meeting audio) must bypass this proxy and hit `NEXT_PUBLIC_SHINRAI_API_BASE` directly via `agentApiBase()` in `coreClient.ts` — the rewrite drops multi-minute OCR ingest with ECONNRESET → opaque 500.
- Moat approval tokens omitted from `approval_draft` SSE; FE approves by `draft_id` only (token persisted in DB). `SHINRAI_MOAT_SECRET` auto-generates in WS `~/.shinrai/product.env` on first deploy; JWT/moat secrets must be ≥32 chars at boot (runtime env, not FE image layers).
- WS `git pull` via Forgejo localhost hangs; deploy via Mac→WS git bundle piped into WSL (`cat bundle | ssh shristyverse-win "wsl.exe ... 'cat > /tmp/shinrai-deploy.bundle'"` — scp to Windows `/tmp` does NOT reach WSL) + `SHINRAI_SKIP_GIT_PULL=1 bash ops/ws-product-deploy.sh`; FE source changes need `docker compose ... build --no-cache core-fe`. Hermes agent runtime gateways must bind **`0.0.0.0`** (`SHINRAI_RUNTIME_BIND_HOST`, default in `mk-home.sh` + `ws-runtime-resync.sh`) so Docker `core-be` reaches `:8801–8805` via `host.docker.internal`/`172.17.0.1`; stale **socat** on `172.17.0.1:8801–8805 causes container **`fetch failed`** / **401 Invalid API key** — clear via `ops/ws-runtime-kill-socat.sh` or bind-all resync (`ops/ws-runtime-bind-all-fix.sh`). Key desync alone → `SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws bash ops/ws-runtime-resync.sh` as user `dev` (not root).
- FACTORY is its own product data plane: core users/memberships stay in core DB, but factory product data uses `SHINRAI_FACTORY_DB_PATH` (default `{core_dir}/factory/shinrai.db`), separate blob storage, separate `gbrain-factory:8210` volume/service, factory-scoped Gmail OAuth/email sync, and `SHINRAI_AGENT_RUNTIME_URL_FACTORY` (runtime `:8805`).
- P8·4 Google OAuth live (four Gmail/Calendar moat executors; inline Connect on Settings/Email/Calendar; callback `https://shinrai-api.shristyverse.com/agent/oauth/google/callback`). App creds live in WS `~/.shinrai/product.env`; mailbox linking requires manual Connect Google in a normal browser — Google blocks automated sign-in. Gotchas: `redirect_uri_mismatch` = GCP Authorized redirect URIs; `invalid_client` = refresh client secret + restart `core-be`.
- Email/meetings pipeline: sandboxed email iframe CSP must allow `https:` passive img/font/style loads (sandbox still blocks scripts); Gmail parser compares `mimeBase()` only so `text/html; charset=UTF-8` matches; email triage/overview cache keys on `output_locale` and re-generates on UI-locale mismatch; BE classify/triage/overview use signature prompts in `prompts.ts` via `buildMessages`; meeting ASR upload passes UI locale and minutes follow session language; empty calendar window opens ad-hoc meeting workspace; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic recording formats (incl. iPhone `.qta`) for HTML5 playback.
- FACTORY sketch CAD pipeline (`projects/shinrai/factory/`; sidecar **`factory:8420`** / host `:8420`): **Pipeline v2 default** `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`). **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen3.5-9B VLM on **every** drawing (no skip-score; `FACTORY_PIPELINE_A_MIN_CONF` / `pipeline_a_confidence` do not exist). **Page triage:** one Qwen look per page (`vision/page_triage.py`, `FACTORY_PAGE_TRIAGE=1`) answers `{kind, parts_drawn, has_dimensions}` so a page whose OCR text cannot classify it is still classified; **upgrade-only** (never demotes a page the text already read as a drawing), fail-soft to `None`, recorded as `page_report.kind_source`. **Doc lane:** PixelRAG (`FACTORY_DOC_LANE=pixelrag`) deferred until Pipeline A ingest-OCR pass fails — then Unlimited-OCR + per-page Qwen9B fusion; complex PDFs cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`. **P5.4 bend kernel shipped:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present. **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE `waitForFactoryJob` poll `1_800_000` ms). **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export. SketchIR **holes live in `features[]`**, not `entities[]`; **26B genius on `:8003`** owns designer brief + QA reverify; **Qwen9B on `:8009`** = doc Worker + VLM fallback (`ops/ws-qwen9b-vision.sh`). `clarify_policy.py` soft vs hard blockers; `needs_clarify`/hard blockers skip SCAD/render; no placeholder plate IR when geometry unknown. Operator edit/Generate must **re-verify** (stale `verify_report` on PATCH → silent 422/`needs_clarify` with empty UI). Prefer larger labeled plate dims over collapsed entity sizes; reject implausible hole Ø (spacing misread as diameter). Panel/plate wording must not force shaft from hole-diameter lists; operator mode = Flat plate / Revolved / Polygon + confirm can soften underfit for best-estimate emit. **Tier eval:** API `ops/ws-factory-pixelrag-tier-eval.sh`; browser serial gate `ops/browser-factory-tier-verify.mjs` (~12–30 min/doc, ~10–12h for 30 docs) — prefer 1-doc-per-tier smoke when GPU is contended. **Manufacturing truth** = SketchIR→deterministic CAD→STEP/DXF/OpenSCAD; mesh preview eval-only. Exhibition target = RFQ cockpit (email→case→GBrain→CAD review→mitsumori→moat→send). Known gaps: eng-parser/OCR still underfit slots/full hole patterns on standard/complex; clarify UX historically felt “same for every doc” when bound to broken plate+1-hole IR; `FactoryToleranceTable` low contrast on dark viewport.
