# Projects — one folder per project, across mail, files, meetings and chats

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · written 2026-11-23 · Corporate only

> **Status 2026-11-23: built and live** (all six build steps). Code: `BE/src/lib/projects/*`, `BE/src/routes/projects.ts`,
> GBrain `/search` `document_ids`, `frontend/src/app/(shell)/[product]/projects/*`, `components/projects/AddToProject.tsx`.
> Tests: BE unit 11 (`tests/unit/projects.test.mts`), routes smoke 5 (`npm run test:projects-routes`), GBrain 5
> (`tests/test_search_document_ids.py`), FE unit 2; mutants for removal, Corporate-only, item existence and own-address red
> (removal's extra state check is an equivalent mutant — a removal is always written as manual).
> **Measured on the live mailbox** (6,736 threads): the first cut filed 336 items for "Internship applications", ~250 of
> them job alerts. Added: mailings are never filed or suggested on words alone (`looksLikeBulkMail`, the inbox's own
> newsletter signals); a word in more than 25 subjects is generic (0.6 / 0.35) except in mail the user wrote; the model is
> told alerts and marketing do not belong. Result: 98 emails + 4 files filed (own applications, interview invites, their
> attachments), ~376 suggested (mostly the user's own mail mentioning the word in the body; Accept all is on the page).
> Full read of the mailbox: 2.1 s (three queries joined in code — one SQL join took up to 8.9 s); the sweep's 7-day read
> 0.08 s; Find everything ~75 s, run after the create request has answered and giving way between steps.
> **Limits found live:** project ideas include bank-alert topics; the model read "today" in an old mail as today (fixed
> 2026-11-24, below).
> **2026-11-24: the Assistant's own tools are scoped too.** A project turn gets a read scope from Core
> (`lib/projects/readScope.ts`, `rs_` + 32 hex, 20 min, this process only); it rides the run body as `read_scope`, the
> harness gateway sends it back on every read (`x-shinrai-read-scope`), and `/internal/read` answers from the project's
> threads, files (plus its meetings' recordings, transcripts and minutes), meetings and Brain documents only. An unknown,
> expired, malformed or other-namespace scope is refused (403), never read as "no scope". No header = unchanged.
> Live A/B, same question and tool (`email_search`): an ordinary chat listed three HDFC Bank alerts; the project chat
> found none. Tests: Core read-scope smoke 5 (5 of 5 mutants red), gateway 43 (2 new, 2 of 2 mutants red).
> **2026-11-24 (later): four follow-ups from the live checks.** (1) Dates: every `Date:` line in an email excerpt given to
> the model is written in the user's zone with its weekday and how long before today it was sent
> (`lib/relativeDates.ts`), and every turn carries one rule: "today" inside a message means the day it was SENT. Live: the
> tndrr mail of 22 Nov is now "Sunday, 22 November 2026", not "today". (2) The inbox briefing ("476 conversations
> waiting…") is no longer given to a project turn at all, and on ordinary turns its lines no longer end in a bracket the
> model copied into answers. (3) Hermes (the rollback runtime) now carries the scope too: `runtime_hooks.py` binds it per
> run (a malformed one becomes a scope Core will refuse, never "no scope") and `shinrai_read/_read.py` sends it.
> (4) Wording: a project turn's instructions and every scoped tool result say the search covered this project only, so
> "nothing found" is "not in this project", not "not in your inbox". Free-slot finding (`calendar_propose`) asks Core
> for `busy=1`: in a project it still sees the time of every meeting (and nothing else about those outside the project),
> because a slot is free only if no meeting holds it. Found while checking that live: an EMPTY Thursday gave one slot
> (09:00–10:00) and the model said "the calendar only returned one available slot" — both runtimes offered only the
> first hour of each free stretch; now every slot a stretch holds, back to back, up to the number asked for. And the model
> offered to "search your full inbox" from a project chat, which its tools cannot do; the instruction and the tool note
> now say only the Assistant page can. Tests: relative dates 5 + 1, read-scope smoke 5 (busy case added), gateway 46,
> Hermes read tools 28 (3 new); free-slot and busy mutants red in both runtimes.
> **2026-11-24 (evening): a project turn remembers only the project.** Its tools were scoped, but its instructions still
> carried the whole workspace's memory, and the project answer quoted "your workspace memory notes … HDFC Bank". Now
> (`lib/projects/turnMemory.ts`, `memory.ts` `MemoryScope`): durable facts only when learned in one of the project's own
> chats, this one included (a fact records its chat as `source_ref: chat:<id>`; recall asks for 50 candidates and keeps
> the project's 5; the workspace list reads 200 and keeps 6); open actions only on the project's own email threads and
> meetings; no handovers between page assistants. A fact or action that cannot say where it came from is left out. This
> chat's own rolling summary stays. Ordinary turns are unchanged. Live: the project HDFC question used no memory and
> answered from the project; an ordinary chat still used semantic, workspace and handover memory. Tests:
> `projects-turn-memory.smoke.mjs` 3 (in the chain; 7 of 7 mutants red), Core unit 2,890.
> **2026-11-25: the project page's own dock was hidden.** The shell's dock was mounted on top of every page dock, so a
> question typed on a project page went out without `project_id` — everything above applied to API calls only. A page
> dock now registers while mounted and the shell's dock hides behind it (`frontend/src/lib/dockLauncher.ts`,
> `tests/unit/pageDock.test.mts`). Same day: the status note is told today's date and each item's day with how long ago
> it was, and that a past event is never a next step (`summaryPrompt`, `tests/unit/projectSummaryDates.test.mts`) — live,
> the 22 Nov interview moved to Recent activity, though a meeting dated only inside an email's text can still be offered;
> dock history shows what was typed, not the page-context block Core adds for the model (`GET /chats/:id/turns`).
> **2026-11-26:** every date written inside an item now reaches the note with its distance from today ("16th November
> 2026 [= 9 days ago]"); live, "confirm attendance" for the past KorInno meeting is gone, though the model still hedges
> "prepare for or follow up". The dock header names the project ("Projects · Internship applications · 103 items")
> instead of its internal key.

## What it is

A **project** is one folder that holds everything SHINRAI has about one piece of work: the email threads, the
uploaded files and email attachments, the meetings (recording, transcript, minutes) and the Assistant chats. Items
are sorted in automatically, each with a visible reason; the user can add, accept, remove and correct. A project
page shows it all on one timeline and answers questions about it from its own items only.

Nothing here sends, schedules or approves anything. Sorting is filing: it needs no approval, and the approve-then-send
gate is untouched. Everything runs on the laptop and the on-prem server.

## What exists today (surveyed 2026-11-23)

- No Corporate grouping across sources. Factory **Cases** (one thread, many files, an event log) are Factory-only and
  quote-shaped; the **workspace runtime** project tables belong to a 12,000-line agent runtime and cannot hold email
  threads, meetings or chats; the inbox's "N conversations relate to X" groups mail by subject words, unsaved.
- Item identity: `inbox_threads.thread_id`; `files.file_id`; meetings by `meta.meeting_id` on their recording /
  transcript / minutes file rows; `chats.chat_id`. An email attachment's file row names its message
  (`meta.origin_message`), and `inbox_messages` maps that to the thread.
- Brain document ids: `email-thread-<thread_id>` for mail, the file id for files, attachments (`att_…`) and
  transcripts. GBrain can filter a search to a set of documents internally but `/search` only accepts one.

**Decision:** Projects get their own three small tables (the Factory Cases pattern: entity + link table + event log),
not the workspace runtime's.

## Data (Core database, namespaced by tenant and product like every table)

- `projects` — `project_id, name, description, people (emails), keywords, status (active | archived), auto_sort,
  summary_md, summary_at, created_at, updated_at`.
- `project_items` — `project_id, item_kind (email_thread | file | meeting | chat), item_id, state (in | suggested |
  removed), source (manual | follow | rule | brain | model), score, reasons (JSON list), added_at, updated_at`.
  One row per item per project; an item may be in several projects. **`removed` is sticky**: automatic sorting never
  brings a removed item back. A manual add always wins over automatic state.
- `project_events` — append-only audit: created, item added / suggested / accepted / removed, edited, summary.
- `project_sweeps` — per namespace, how far automatic sorting has looked (`last_at`).

## How items are sorted

Each signal gives a score 0..1 and a reason the user can read. Scores combine as `1 − Π(1 − sᵢ)`.

| Signal | Score | Reason shown |
|---|---|---|
| **Follows its parent** — an attachment of a thread in the project; a transcript, recording or minutes is the meeting itself; a file shared in a project meeting | 1.0 / 0.95 | "attachment of ‘…’" · "shared in ‘…’" |
| **Name or keyword** in a subject, file name or meeting title (word match; Japanese by substring) | 0.9 | "mentions ‘Orion’" |
| Name or keyword only in the body / transcript text | 0.6 | "mentions ‘Orion’ in the text" |
| **People** — a participant or attendee listed in the project's people | 0.8 | "from priya@acme.com" |
| A participant who appears in two or more of the project's items (never the user's own address) | 0.5 | "priya@acme.com is in 3 items" |
| … else a participant from an **organisation the user wrote to** in the project's mail (the domain's own name: `hiring@lyzr.ai` and `janani@lyzr.com` are both "lyzr"; never a shared mail service or a no-reply sender) | 0.6 | "from lyzr.com: you wrote to hiring@lyzr.ai in this project" |
| **Brain match** — the project's name, keywords and description searched over the new item's text (reranker score) | ≤ 0.7 | "content matches the project" |
| **Model check** — only for items between 0.45 and 0.75: the fast model on the server answers yes/no and why | 0.85 / 0 | the model's one-line why |

- **≥ 0.80** and the project's auto-sort is on → **added** (source = strongest signal).
- **0.50 – 0.80** → **Suggested**, one click to accept or dismiss (dismiss = removed).
- Below → nothing.
- The model's **no** is kept (an automatic removal, source `model`, event `declined`): not filed, not suggested, not
  asked again. Before 2026-11-26 it left no row, and the next sweep — which re-scores the week's items on the rules
  alone — suggested the item again three minutes later. A person can still add it.
- A run asks the model about at most 12 items. **Suggestions still inside the model band are asked about in later
  runs** with what is left of each run's budget, newest first (yes files the item, no withdraws the suggestion). Found
  2026-11-26: the first Find everything asked about 12 and left 313 as suggestions for good, and a project page's chat
  reads only what is in the project, so asked "which companies rejected me" it saw one rejection of four. Measured on a
  copy of the mailbox: 37 runs cleared the backlog (~10 s each), 311 filed and 5 declined — about five of the 311 were
  course or programme announcements; asked about 31 by hand, the model was right about all 31.

**When it runs:** a sweep every 3 minutes over items new or changed since the last sweep (mail sync, uploads,
transcripts, minutes, chats all land as rows, so one sweep catches every source without hooks in each pipeline), and
at once when a project is created or edited. Fail-soft: the Brain or the model away → those signals are skipped and
retried on the next sweep; nothing else is affected.

**Find everything about X** (on demand): a full scan of all threads, files, meetings and chats with the rules, plus a
namespace-wide Brain search for the project's name, keywords and description; everything that scores is offered as
Suggested (auto-added when ≥ 0.80 and auto-sort is on).

**Suggest projects:** recurring topics across mail subjects, file names and meeting titles (the inbox topic grouping,
extended) are offered as "Create project ‘…’ with these N items".

## Asking about a project

- The project page carries the Assistant dock. A turn sent from it carries `project_id`; Core checks the project
  exists in this namespace, grounds the answer **only in the project's documents** (GBrain `/search` gains
  `document_ids`; more than its cap are searched in batches and merged by reranker score) and adds a fenced overview of
  the project's items (titles, dates, people) as page context. The chat itself joins the project.
- **The newest replies** (2026-11-26): the turn's numbered sources also hold the latest message of each of the
  project's 15 newest threads that someone else wrote (not the user's own mail, not mailings, not a mail server's
  "not delivered"), with who wrote it, when, and its first 400 characters — after the Brain's own excerpts, inside the
  same fence, each its own [n] whose chip opens the thread (`projectReplies` + `withProjectReplies`). Titles alone were
  not enough: asked "which companies rejected my application this month?", the chat called "Update on your
  application – Lyzr AI" a confirmation without a tool call, and the Brain's reranker does not connect "rejected" with
  "we won't be able to take your application forward". First shown as an unnumbered list: the three rejections named
  every time (before: none), but each [n] beside them pointed at an unrelated excerpt and read unsupported, and one run
  called tndrr's assignment round a rejection. As numbered sources, 3 runs: BrowserOps, Lyzr and Snapvibr cited to their
  own replies, supported (run 3: 7 of 7 citations supported). Still wrong: Galoy (a missed meeting) called a rejection
  in 1 of 3 and listed while described as "no rejection" in another; Grow2Grab listed that way once.
- **Email search** in a project turn (and everywhere): `a | b` and `a OR b` are searched as alternatives, each as
  written; a search that finds nothing says that is no evidence there is no such mail, and to read the newest threads
  instead.
- **Summary:** on demand, the genius model writes a short status (where it stands, recent activity, open questions,
  next steps) from the project's most recent items, saying how many it read; stored with the project.

## API (`/agent/projects…`, signed-in session, Corporate only — Education and Factory get 403)

`GET /projects` · `POST /projects` · `GET /projects/:id` (items resolved to titles, dates, links, reasons) ·
`PATCH /projects/:id` (edit, archive, auto-sort) · `DELETE /projects/:id` (the folder only; no mail, file or meeting is
deleted) · `POST /projects/:id/items` · `POST /projects/:id/items/:kind/:item/accept` ·
`DELETE /projects/:id/items/:kind/:item` · `POST /projects/:id/discover` · `POST /projects/:id/summary` ·
`GET /projects/of?kind=&id=` (which projects an item is in) · `GET /projects/suggested` (project ideas).

## Pages

- **Projects** in the Corporate sidebar: project cards (counts per kind, last activity, suggestions waiting) and
  "New project" (name, description, people, keywords).
- **Project page:** header (edit, auto-sort, archive), Overview (summary + one timeline of everything, newest first),
  Emails, Files, Meetings, Chats, **Suggested** (accept / dismiss, with reasons), "Find everything", the Assistant dock
  scoped to the project. Every row shows why it is there and opens the item where it lives.
- **"Add to project"** on an email thread, a file and a meeting; shows the projects it is already in.

## Build order

1. Storage, API, attachment → thread link, unit tests and separation tests.
2. Rules sorting + sweep + Suggested + sticky removal.
3. Brain match (GBrain `document_ids`), model check, Find everything, project ideas.
4. Project-scoped Assistant and summary.
5. Pages and "Add to project" buttons.
6. Live check on the real mailbox data: e.g. "Internship applications" should collect the internship threads, the
   interview meeting and the résumé PDFs, and nothing unrelated; adjust thresholds on what it gets wrong.

## Limits (known, on purpose)

- Corporate only. Education keeps its own surfaces (separation is a sacred invariant).
- Chats are not in the Brain, so they are matched by title and preview only.
- With the Google login expired, new mail does not arrive to be sorted until it is reconnected.
