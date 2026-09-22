---
title: Cross-Surface Reference Graph — Email · Calendar · Meetings · Files · RAG
description: One link layer so a document knows every place it was referenced, and retrieval can walk those links. Every code claim verified against source on 2026-09-22.
date: 2026-09-22
last_updated: 2026-09-22
status: plan (v2 — v1 design review folded in, see §11)
---

# Cross-Surface Reference Graph

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> **Authority:** live code under `projects/shinrai/` as of 2026-09-22. Every "today" claim in this document was
> read out of source, not out of a design doc. The verification log is [§13](#13-verification-log).
> **Scope:** Corporate first (email · calendar · meetings · files · chat). Education and Factory inherit the
> same table and the same namespace law; neither gets a second implementation.
> **Status:** v2. A design review of v1 found eleven defects, two of them feature-killing. All are fixed in
> the body below and recorded in [§11](#11-design-review--defects-found-in-v1).

---

## Table of contents

1. [The problem](#1-the-problem)
2. [Current state — verified](#2-current-state--verified)
3. [Design](#3-design)
4. [Detectors](#4-detectors)
5. [Read API](#5-read-api)
6. [RAG integration](#6-rag-integration)
7. [Frontend](#7-frontend)
8. [Agent tools](#8-agent-tools)
9. [Invariants](#9-invariants)
10. [Phases and gates](#10-phases-and-gates)
11. [Design review — defects found in v1](#11-design-review--defects-found-in-v1)
12. [File-by-file change map](#12-file-by-file-change-map)
13. [Verification log](#13-verification-log)
14. [Open decisions](#14-open-decisions)

---

## 1. The problem

### 1.1 What the user asked for

> *"Email, calendar, files should all connect to each other. If a document is referenced somewhere — in a
> meeting, in an email — then from Files I should be able to see that it was referenced there. And RAG should
> use this too."*

Three distinct capabilities are bundled in that sentence, and they have different difficulty:

| # | Capability | Difficulty |
|---|---|---|
| **A** | **Backlinks.** Open a file, see every place it was referenced. | Medium — needs a new table and detectors |
| **B** | **Forward context.** Open an email or a calendar event, see the documents it touches. | Free once A exists — same table, other index |
| **C** | **Retrieval walks the links.** A question answered from an email can pull in the attached spec. | Hard — and blocked on a gap nobody has noticed |

Capability C is blocked by something that turns out not to be a linking problem at all: **email and calendar
are not in the retrieval index.** No amount of link-building makes an un-indexed mailbox retrievable. That is
[§6.1](#61-index-the-surfaces-that-are-currently-invisible), and it is the single highest-value change in this
document.

### 1.2 What SHINRAI can do today

Exactly one pair of surfaces is linked: **meeting ↔ file**. Everything else is an island.

### 1.3 The shape of the answer

One table. Not a graph database, not a new service, not a second plane. `meeting_shared_files` — the one link
that already works — generalised to every pair, with evidence attached to every edge.

---

## 2. Current state — verified

### 2.1 The entity stores

Every surface already lives in the same SQLite plane under the same `(tenant_id, product, id)` primary-key
law, in `projects/shinrai/BE/src/db/shinraiDb.ts`:

| Entity | Table | Line | Handle methods |
|---|---|---|---|
| File | `files` | `shinraiDb.ts:239` | `insertFile` `:1138` · `listFiles` `:1161` · `getFile` `:1185` · `deleteFile` `:1196` |
| Email thread | `inbox_threads` | `:376` | `upsertInboxThread` `:1498` · `getInboxThread` `:1547` · `deleteInboxThread` `:1561` |
| Email message | `inbox_messages` | `:393` | `listThreadMessages` `:1605` · `searchInboxMessages` `:1614` |
| Calendar event | `calendar_events` | `:422` | `upsertCalendarEvent` `:1656` · `listCalendarEvents` `:1688` |
| Meeting transcript | `meeting_transcript_segments` | `:590` | `listTranscriptSegments` `:1112` |
| Meeting event | `meeting_events` | `:636` | `recordMeetingEvent` `:981` |
| Meeting ↔ file | `meeting_shared_files` | `:658` | `linkMeetingFile` `:1017` · `listMeetingSharedFiles` `:1041` · `listMeetingsForFile` `:1052` |
| Chat / turn | `chats` / `chat_turns` | `:215` / `:227` | `listTurns` `:924` |
| Action | `actions` | `:461` | `upsertAction` `:1744` |

**No data migration, no new plane, no cross-database join.** Everything that needs linking is already one
`JOIN` away in the same file. `ensureSchema()` (`:213`) is called for both the Core and Factory planes
(`:2197`), so a table added there exists on both automatically.

### 2.2 The one cross-surface link that already exists

```sql
CREATE TABLE IF NOT EXISTS meeting_shared_files (...)   -- shinraiDb.ts:658
```

`listMeetingsForFile(fileId)` (`:1052`) is *literally* the requested query:

```sql
SELECT * FROM meeting_shared_files
 WHERE tenant_id = ? AND product = ? AND file_id = ?
 ORDER BY shared_at DESC
```

Already shipped, already namespace-gated, already fail-closed — `meetings.ts:411` refuses to create the
relationship when the file is not in the namespace. The table's own comment states the architecture:

> *"The file itself stays in the existing files document system — this table holds ONLY the relationship, so a
> shared file is never duplicated."*

**That sentence is the whole design.** This plan generalises that one table and deletes nothing.

### 2.3 What GBrain already knows

`brain/shinrai_gbrain/nsstore.py` holds `documents` (`:179`) and `chunks` (`:188`). The document ids written
are **deterministic and already surface-derived**:

| Source | `document_id` | Written at |
|---|---|---|
| A file | `<file_id>` — *the identical string* | `BE/src/routes/ingest.ts:352`, `:473`, `:582`, `:898` |
| A meeting transcript | `meeting_transcript_<meeting_id>` | `BE/src/lib/meetingContext.ts:174` |
| Meeting notes | `meeting_notes_<meeting_id>` | same |

A GBrain hit can therefore *already* be mapped back to a Core entity with no new column. The mapping has
simply never been written down as a rule — [§3.1](#31-one-canonical-reference-string) writes it down.

### 2.4 The retrieval plane is more capable than its HTTP API admits

`POST /search` (`server.py:994`) accepts a single `document_id` (`:1000`). But one layer down,
`store.dense_top()` (`nsstore.py:591`) and `store.bm25_top()` (`:551`) both take **`document_ids: list[str]`**,
and `_candidates(picked)` (`server.py:1065`) already calls with a list on the document-first path.

**The multi-document candidate machinery exists and is already exercised in production. Only the HTTP body
does not expose it.** This makes [§6.2](#62-link-expanded-retrieval) one extra call instead of N — see
opportunity **O1** in [§11.3](#113-opportunities-found).

### 2.5 The two graphs already in the tree, and why neither is the answer

**(a) `wr_artifacts` / `wr_relationships`** — `BE/src/lib/workspace/graph.ts`; types at
`workspace/types.ts:99` (`ArtifactKind`), `:115` (`RelationshipType`), `:135` (`GraphNodeKind`). Real, tested,
soft-deleting, idempotent. **Not usable as-is:**

* every edge is `project_id`-scoped — a reference must exist when no project does;
* node kinds are `workspace | project | artifact | agent` only (`types.ts:135`) — an email thread cannot be a node;
* the whole router sits behind `SHINRAI_WORKSPACE_RUNTIME=1` (`workspace/flag.ts`), default off.

→ **We reuse its vocabulary and its shape** (soft delete, idempotent insert, closed enums) so the two can be
merged later without a rename. Mapping:

| `workspace/types.ts:115` | This plan |
|---|---|
| `references` | `mentions` |
| `meeting_output` | `produced` |
| `related_to` | `relates_to` |
| `derived_from` | `produced` (direction normalised — see §3.3) |
| `contains`, `produced_by`, `factory_output` | not used here |

**(b) `brain_nodes` / `brain_edges`** — `nsstore.py:266` / `:275`, bi-temporal, indexed. **DDL only.** A grep
across `brain/shinrai_gbrain/*.py` returns the schema string (`nsstore.py:331` executes it) and nothing else:
no writer, no reader, no endpoint.

→ **Deliberately not used.** Those tables are for *extracted semantic* entities ("Tanaka-san", "SPHC 3.2t").
This plan is about *structural* facts between SHINRAI objects — deterministic, and never model-authored.
Keeping them apart keeps the TRUST law clean. Revisit only after [§6](#6-rag-integration) is measured.

### 2.6 There is a second data plane, and it is easy to miss

`SHINRAI_LOCAL_FIRST` (the desktop appliance) routes through an entirely separate implementation:

| Concern | Server plane | Local-first plane |
|---|---|---|
| Schema | `BE/src/db/shinraiDb.ts:213` `ensureSchema()` | `BE/src/lib/localFirst/catalogDb.ts` |
| Store methods | `ShinraiHandle` (`shinraiDb.ts:721`+) | `localFirst/chats.ts` (`insertFile` `:897`, `searchFiles` `:995`, `searchInboxMessages` `:1221`) |
| Retrieval | GBrain HTTP | `localFirst/search.ts` + `localFirst/indexDb.ts` |
| Chosen by | `isLocalFirst()` | same |

Two facts about it that change the design:

1. **The local catalog has no `tenant_id` / `product` columns.** The *file* is the namespace — `files` there is
   `file_id TEXT PRIMARY KEY` (`catalogDb.ts:111`). The server DDL cannot be copy-pasted across.
2. **The local catalog has no `meeting_shared_files`.** It has `chats`, `turns`, `files`, `inbox_threads`,
   `inbox_messages`, `calendar_cals`, `calendar_events`, `email_ai_cache`, `memory_facts`, `meetings` — and no
   link table at all. Even the *existing* meeting↔file link is server-plane only.

Every route that branches on `isLocalFirst()` (`omnisearch.ts:77`, `brain.ts:33`, `files.ts:539`,
`gbrainClient.ts:312` and `:426`) is a place this feature must be implemented twice or explicitly declared
unsupported. **v1 of this document missed the entire plane — defect B2 in [§11](#11-design-review--defects-found-in-v1).**

### 2.7 The gaps

| # | Gap | Evidence |
|---|---|---|
| **G1** | **Email attachments are never persisted as files.** They are fetched for display only. | `grep "insertFile\|blobStore"` over `routes/inbox.ts`, `lib/google/*`, `lib/imap/*` → **zero hits**. The backfill at `inbox.ts:553–585` mutates the response object and nothing else. |
| **G2** | **Email is never indexed into GBrain.** | No `index(` call and no `gbrainClient` import anywhere in `routes/inbox.ts`, `lib/google/*`, `lib/imap/*`. |
| **G3** | **Calendar is never indexed into GBrain.** | Same grep over `routes/calendar.ts`. |
| **G4** | **No link table beyond meeting ↔ file.** | Only `meeting_shared_files` exists. |
| **G5** | **Omnisearch federates but does not relate.** `GET /agent/search` returns six independent arrays — `chats`, `files`, `knowledge`, `email`, `calendar`, `meetings` — with no edge between them. | `routes/omnisearch.ts:122–146` |
| **G6** | **Retrieval is single-hop.** GBrain expands sections (`server.py:666`) and table neighbours (`server.py:730`), never across documents. | — |
| **G7** | ~~**Deleting a file leaves dangling links.** `deleteFile` deletes only from `files`; the route also clears the blob and un-indexes GBrain, but **nothing touches `meeting_shared_files`.**~~ **FIXED 2026-09-22 — see below.** | was `shinraiDb.ts:1196–1202` |

> #### ✅ G7 is fixed — ahead of this plan, and it grew a second defect on the way
>
> `Handle.deleteFile` now clears `meeting_shared_files` in the same transaction, ns-gated, following the
> `deleteInboxThread` cascade pattern (**O3**). `meeting_events` is deliberately untouched: it is the
> append-only observation, and its payload already captured the file's name, so the audit trail outlives the
> file. Education's `source_file_id` / `rubric_file_id` are provenance stamps on self-standing records and are
> left alone for the same reason.
>
> **The cascade exposed a second, larger defect.** Eight call sites used `deleteFile` + `insertFile` as an
> *update-by-replace* — ingest stage status, enrichment stamps, knowledge-approve, auto-grade / auto-exam
> stamps, recording status, minutes writeback. That idiom is non-atomic (a crash between the two statements
> loses the file row outright) and, with the cascade in place, every metadata write would have silently
> dropped a meeting's shared-file links. All eight now call a new `updateFile(fileId, fields)`
> (`shinraiDb.ts`, plus its local-first twin in `localFirst/chats.ts`), and `deleteFile` has exactly **one**
> remaining caller: the actual delete route.
>
> Gates: BE `npm test` **2188 pass / 0 fail**, `test:local-first` clean, typecheck clean, `git diff --check`
> clean. Six new assertions in `store.smoke.mjs`, mutation-proved three ways (cascade removed → 4 red; ns
> predicate dropped from the cascade → only the separation test red; ns predicate dropped from `updateFile` →
> only its separation test red).

---

## 3. Design

### 3.1 One canonical reference string

Every linkable object gets one string, and only one. New file: **`BE/src/lib/refs.ts`**

```ts
export type RefKind =
  | "file" | "email_thread" | "email_message" | "calendar_event"
  | "meeting" | "chat" | "chat_turn" | "action" | "url";

/** "<kind>:<id>" — e.g. "file:f_abc", "chat_turn:c_1#7", "url:https://x.co/a" */
export type Ref = string;

export function makeRef(kind: RefKind, id: string): Ref;

/**
 * Split on the FIRST colon only. An id may legally contain colons — a url ref
 * is "url:https://…" and a naive split would yield kind="url", id="https".
 */
export function parseRef(ref: string): { kind: RefKind; id: string } | null;

/** URN → the GBrain document_id it was indexed under, per §2.3. The ONLY place
 *  that mapping is written down. Returns null when the kind is not indexable. */
export function brainDocIdFor(ref: Ref): string | null;
//   file:X            -> "X"                        (ingest.ts:352)
//   meeting:X         -> "meeting_transcript_X"     (meetingContext.ts:174)
//   email_thread:X    -> "email_thread_X"           (new, §6.1)
//   calendar_event:X  -> "calendar_event_X"         (new, §6.1)

/** Inverse of brainDocIdFor. Needed by §6.2 to map a hit back to an entity. */
export function refForBrainDocId(documentId: string): Ref | null;
```

Every produced document id must satisfy GBrain's `require_doc_id` (`guards.py:56`): a non-empty string,
≤ `MAX_DOC_ID_LEN` = 256 (`guards.py:12`), no control characters. `email_thread_<gmail_thread_id>` and
`calendar_event_<event_id>` both pass with no guard change (opportunity **O2**).

`brainDocIdFor` and `refForBrainDocId` are pure — no I/O, trivially unit-testable, and the round-trip is the
P0 gate.

### 3.2 The table

Additive block in `BE/src/db/shinraiDb.ts` `ensureSchema()`, placed next to `meeting_shared_files`:

```sql
CREATE TABLE IF NOT EXISTS entity_links (
    tenant_id     TEXT NOT NULL,
    product       TEXT NOT NULL,
    link_id       TEXT NOT NULL,        -- deterministic; see §3.5
    src_kind      TEXT NOT NULL,        -- the CONTEXT doing the referencing
    src_id        TEXT NOT NULL,
    dst_kind      TEXT NOT NULL,        -- the OBJECT being referenced
    dst_id        TEXT NOT NULL,
    rel           TEXT NOT NULL,        -- closed enum, §3.3
    evidence_kind TEXT NOT NULL,        -- closed enum, §3.4
    confidence    REAL NOT NULL DEFAULT 1.0,
    quote         TEXT NOT NULL DEFAULT '',   -- VERBATIM span, or ''
    locator       TEXT NOT NULL DEFAULT '{}', -- JSON: exactly where
    detector      TEXT NOT NULL,        -- which detector wrote this
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,        -- payload refresh without a new row
    removed_at    TEXT,                 -- soft tombstone; never a hard delete
    PRIMARY KEY (tenant_id, product, link_id)
);

-- "WHERE WAS THIS REFERENCED?" — the query this whole document exists for.
CREATE INDEX IF NOT EXISTS entity_links_dst
    ON entity_links (tenant_id, product, dst_kind, dst_id, removed_at);

-- "what does this context point at" — the Email/Calendar/Meeting panels.
CREATE INDEX IF NOT EXISTS entity_links_src
    ON entity_links (tenant_id, product, src_kind, src_id, removed_at);
```

`(tenant_id, product)` in the primary key is not decoration — it is sacred invariant #3. A link cannot be read
from the wrong namespace because the namespace *is* part of the key, exactly as every other table here works.

**Local-first equivalent** (`localFirst/catalogDb.ts`) — same table, **no ns columns**, because the database
file is the namespace:

```sql
CREATE TABLE IF NOT EXISTS entity_links (
    link_id       TEXT PRIMARY KEY,
    src_kind TEXT NOT NULL, src_id TEXT NOT NULL,
    dst_kind TEXT NOT NULL, dst_id TEXT NOT NULL,
    rel TEXT NOT NULL, evidence_kind TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    quote TEXT NOT NULL DEFAULT '', locator TEXT NOT NULL DEFAULT '{}',
    detector TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, removed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_links_dst ON entity_links(dst_kind, dst_id, removed_at);
CREATE INDEX IF NOT EXISTS idx_links_src ON entity_links(src_kind, src_id, removed_at);
```

### 3.3 Direction — one rule, no exceptions

> **`src` is always the context doing the referencing. `dst` is always the object being referenced.**
> *"Where was X referenced?"* is **always** `WHERE dst_kind = … AND dst_id = …`. There is no inverted relation.

```ts
// BE/src/lib/links/types.ts
export const LINK_RELS = [
  "attaches",    // email_message -> file            (the file arrived in this mail)
  "shares",      // meeting       -> file            (explicitly shared in the meeting)
  "discusses",   // meeting       -> file            (named in the transcript)
  "mentions",    // email_message | chat_turn | calendar_event -> file
  "schedules",   // email_thread  -> calendar_event  (the invite for this thread)
  "convenes",    // calendar_event-> meeting         (the event this meeting realised)
  "produced",    // meeting       -> file            (minutes, generated record)
  "replies_to",  // email_message -> email_message   (the older message)
  "relates_to",  // operator-drawn; direction not claimed, written both ways
] as const;
```

Sanity check against the ask: *"file X — where was it referenced?"* → `dst = file:X` returns the attaching
mail (`attaches`), the meeting that shared it (`shares`), the meeting that discussed it (`discusses`), the
chat turn that named it (`mentions`), and the meeting that generated it (`produced`). **One index, one query,
every case.**

> v1 of this document wrote `file --attached_to--> email_message` (src = file) while labelling the `dst` index
> as the backlink query. Those two statements contradict each other and the query would have returned nothing.
> Defect **B1**.

### 3.4 Evidence law

Lifted from what `actions` already does right — `SourceReference` (`lib/actions/types.ts:80`) and
`ActionEvidence` (`:94`, *"Verbatim supporting span, capped"*, *"never a paraphrase"*):

```ts
export const EVIDENCE_KINDS = [
  "attachment",      // a MIME part.  confidence 1.0
  "explicit_share",  // a human clicked share.  1.0
  "ical_uid",        // matching UID / Message-ID.  1.0
  "operator",        // a human drew this edge by hand.  1.0
  "url_match",       // a deep link to the object.  0.95
  "filename_exact",  // full filename incl. extension, verbatim.  0.9
  "filename_stem",   // name without extension.  0.6
  "agent_asserted",  // model proposed it.  ≤0.5, quote REQUIRED
] as const;
```

The five rules:

1. **Every link carries its evidence kind and its locator.** A link with no provenance is not written.
2. **`agent_asserted` requires a non-empty `quote` that verbatim-exists in the cited source.** If the quote
   cannot be found in the source text, the link is **dropped before insert** — the same discipline
   `routes/inbox.ts:502` already applies to conversation summaries (`grounded_on.dropped_uncited`).
3. **A deterministic link always wins.** `EVIDENCE_KINDS` above is ordered by rank. When a detector produces an
   edge that already exists at a higher rank, the existing row is not downgraded.
4. **Confidence is displayed, never hidden.** The UI separates *certain* (attachment, share, UID, operator)
   from *probable* (filename, URL) from *suggested* (agent). A guess is never rendered as a fact.
5. **Fail closed.** A link whose `src` or `dst` does not resolve in this namespace is refused — exactly as
   `meetings.ts:415–423` refuses to share a file the namespace does not hold.

### 3.5 Identity, idempotency and the tombstone rule

```ts
// sha256("<src_kind>:<src_id>|<rel>|<dst_kind>:<dst_id>|<detector>")
export function linkKey(src: Ref, rel: LinkRel, dst: Ref, detector: string): string;
```

Three decisions are load-bearing here, and two of them fix v1 defects:

**(a) `locator` and `quote` are NOT in the key.** They are *payload*. Character offsets shift when a body is
re-parsed — the HTML backfill at `inbox.ts:553–585` is exactly such a re-parse — so keying on them means the
same fact gets a new `link_id` on every re-sync and the table grows without bound. On re-detection the row is
matched by key and its `locator` / `quote` / `confidence` are refreshed, bumping `updated_at`. *(Defect B5.)*

Consequence to accept deliberately: **one link per (context, relation, object, detector).** If a file is named
three times in one email, that is one link carrying the best quote — not three. Storing every occurrence is a
`link_occurrences` child table, and it is not worth it until someone asks for it.

**(b) The key must be serialised canonically.** `JSON.stringify` preserves *insertion* order, so two detectors
building the same descriptor with different key order would hash differently and duplicate the row. The key
above is a fixed-order string precisely to sidestep that; any JSON that does enter a hash must go through a
sorted-key serializer in `lib/links/canonical.ts`. *(Defect B4.)*

> **Do not import the moat's `canonicalJson`** (`moat/hmac/agentApprovals.ts:161`). That function is the
> Python↔Node byte-parity oracle behind sacred invariants #1 and #6 — it must not gain callers outside the
> moat. Write an independent 20-line serializer and unit-test it separately.

**(c) A tombstone is final for detectors.** Writes use *insert-if-absent*, never upsert-by-key:

```sql
INSERT INTO entity_links (...) VALUES (...)
  ON CONFLICT (tenant_id, product, link_id) DO UPDATE SET
      quote = excluded.quote, locator = excluded.locator,
      confidence = MAX(confidence, excluded.confidence),
      updated_at = excluded.updated_at
  WHERE entity_links.removed_at IS NULL;   -- ← a removed link stays removed
```

Without that `WHERE`, a user who deletes a wrong link watches the next mailbox sync bring it straight back.
Only `POST /agent/links` with `evidence_kind: "operator"` may clear `removed_at`. *(Defect B6.)*

### 3.6 Referential integrity

* **Write-time:** `src` and `dst` are resolved in the namespace before insert. Unresolvable → refused (§3.4 rule 5).
* **Read-time:** the API re-resolves each ref's current title from its own table, so a renamed file shows its
  new name and a vanished one renders as `unresolved` rather than a dangling id.
* **Delete-time:** deleting an entity tombstones every link touching it, in the same transaction as the
  delete. G7 is **already done** (2026-09-22): `deleteFile` cascades `meeting_shared_files`, so `entity_links`
  simply joins that existing transaction rather than introducing a new cascade. Note the lesson G7's fix
  taught — `deleteFile` + `insertFile` as an update idiom silently defeats any cascade, so nothing may
  reintroduce it (use `updateFile`).
* **History survives.** A tombstoned link is excluded from reads but kept for audit — see decision 4 in §14.

---

## 4. Detectors

New directory **`BE/src/lib/links/`**:

```
links/
  types.ts          closed enums + row types
  canonical.ts      sorted-key serializer (NOT the moat's — §3.5b)
  store.ts          put / listByDst / listBySrc / remove   (server plane)
  storeLocal.ts     the same surface over localFirst/catalogDb
  detect/
    attachments.ts     D1
    meetingShare.ts    D2   adapter over the existing table
    filenames.ts       D3
    urls.ts            D4
    icalendar.ts       D5 / D6
    agent.ts           D7   quote-verified, last
  run.ts            orchestrator: run detectors for one entity, idempotent
  index.ts
```

| ID | Detector | Produces | Confidence | Blocked on |
|---|---|---|---|---|
| **D1** | **Attachment** | `email_message --attaches--> file` | 1.0 | **G1** |
| **D2** | **Meeting share** | `meeting --shares--> file` from `meeting_shared_files` | 1.0 | nothing — adapter only |
| **D3** | **Filename** | `… --mentions/discusses--> file` | 0.9 / 0.6 | nothing |
| **D4** | **URL** | `… --mentions--> file` from deep links; `link_shared` events (`meetings.ts:446`) | 0.95 | nothing |
| **D5** | **iCalendar** | `email_thread --schedules--> calendar_event` | 1.0 | nothing |
| **D6** | **Meeting ↔ Calendar** | `calendar_event --convenes--> meeting` | 1.0 | nothing |
| **D7** | **Agent** | any `rel`, quote-verified | ≤0.5 | D1–D6 |

### 4.1 D1 — attachments. The prerequisite, not a detail

Today an attached document **is not an object** (G1). Fixing that is the highest-value change in this
document, because *"the spec PDF that came in Tanaka-san's email"* is precisely the case the ask describes,
and right now that PDF cannot be linked, searched, cited or opened from Files.

1. `lib/google/gmail.ts` / `lib/imap/*` already fetch attachment bytes for display — return them.
2. **Deduplicate by content hash** before writing. The same PDF on five emails must be **one** file with five
   `attaches` links, not five files and five ingests. Store `sha256` in `files.meta` and look it up first.
   *(Defect B8.)*
3. Write bytes through `lib/blobStore.ts` — the same store `routes/ingest.ts` uses.
4. `h.insertFile({ …, kind: "doc", folder: "/email", meta: JSON.stringify({ source: "email", sha256, message_id, thread_id }) })`.
5. Hand it to the existing ingest path so it becomes a GBrain document like any other upload.
6. Write the D1 link.

Steps 1, 3, 4 and 5 use only calls that already exist.

### 4.2 D3 — filenames. Where the fabrication risk lives

* Match the **full filename including extension** first (`仕様書_v3.pdf`) → `filename_exact`, 0.9.
* Stem-only (`仕様書_v3`) → `filename_stem`, 0.6, rendered as *probable*, never as a fact.
* **Refuse:** stems under 4 characters, pure-digit stems, and a denylist — `image`, `scan`, `document`,
  `untitled`, `IMG_0001`, `無題`, `スクリーンショット`. A file called `1.pdf` must never link to every email
  containing "1".
* **Japanese needs care.** The text is not space-delimited, so a substring match over-fires. Normalise NFKC +
  casefold; require the match to sit on a non-word boundary *or* be bracketed by JA punctuation
  (`「」`, `【】`, `、`, `。`). Reuse the tokenizer that already exists —
  `brain/shinrai_gbrain/tokenize_ja.py` (Sudachi mode-C) — rather than writing a second one.
  > This mirrors a bug the repo already paid for once: `2x3-φ6` read as a 2×3 plate, and a substring region
  > match binding `60` to `660` (AGENTS.md, 2026-09-05). Substring matching on CJK is the same class of error.
* Always store the **verbatim surrounding span** in `quote`, with char offsets in `locator`. Without it the UI
  cannot explain *why* the link exists, and an unexplainable link is worse than no link.

### 4.3 When detectors run

| Trigger | Detectors | Where |
|---|---|---|
| Mail sync completes for a thread | D1, D3, D4, D5 | `routes/inbox.ts` after upsert |
| Calendar sync completes | D5, D6 | `routes/calendar.ts` |
| A file finishes ingest | D3, D4 (reverse sweep over recent mail/transcripts) | `routes/ingest.ts` |
| A file is shared in a meeting | D2 | `routes/meetings.ts:411` |
| Meeting notes are built | D2, D3, `produced` | `routes/meetings.ts:476` |
| Nightly / on demand | all | `ops/ws-link-backfill.mjs` |

Every detector is **fail-soft**: a throw is logged, that link is skipped, and the host operation (mail sync,
ingest, note build) completes unaffected. This matches the §44 doctrine already applied in
`meetingContext.ts` — *"the transcript is already safe either way."*

---

## 5. Read API

New router **`BE/src/routes/links.ts`**, mounted in `BE/src/app.ts` beside `omnisearchRouter()`.

| Method | Path | Returns |
|---|---|---|
| `GET` | `/agent/links?ref=file:f_123&direction=both&min_confidence=0.6` | `{ backlinks: [...], forward: [...] }` grouped by kind; each row carries `quote`, `locator`, `confidence`, `evidence_kind` |
| `GET` | `/agent/files/:file_id/references` | sugar for the Files panel — **the endpoint the ask names** |
| `GET` | `/agent/inbox/threads/:id/references` | files, events and meetings touching this thread |
| `GET` | `/agent/calendar/events/:id/references` | the brief for a meeting: prior thread, shared files, past minutes |
| `GET` | `/agent/meetings/:id/references` | extend `/meetings/:id/overview` (`meetings.ts:387`) — do not fork it |
| `POST` | `/agent/links` | operator-drawn edge. `evidence_kind: "operator"`, confidence 1.0; may clear a tombstone |
| `DELETE` | `/agent/links/:link_id` | soft tombstone (`removed_at`); never a hard delete |

Every route: `requireAuth`, `productOf` / `tenantOf`, `Cache-Control: no-store` (tenant-private read — the
rule in AGENTS.md §3). **`DELETE` is a new HTTP verb on this path prefix — the CORS allow-list must be
updated**, per the same AGENTS.md rule.

Also add `GET /internal/read/links` to `BE/src/routes/internalRead.ts` — the established pattern at `:83–204`:
service-key gated, `cf-ray` rejected so the public ingress can never reach it, body capped at 4000 chars.

---

## 6. RAG integration

Three changes in increasing order of risk. **Ship 6.1 and 6.2. Build 6.3 and leave it off until measured.**

> This repo has already paid for the alternative once. C1 multi-query RRF was built, deployed, measured
> *negative* (hit@1 0.70 → 0.65 for ~8× latency) and flipped to opt-in — AGENTS.md, 2026-06-15. And per lesson
> **L-018**, a bare score comparison proves nothing: a reader that reads *less* can score *higher*. Compare
> retrieval yield, not scores alone.

### 6.1 Index the surfaces that are currently invisible

Closes **G2** and **G3**. Email and calendar are not in GBrain at all, so no amount of linking makes them
retrievable — this is the precondition for capability **C**.

Use the **existing** seam: `index()` at `BE/src/lib/gbrainClient.ts:512`, modelled on
`BE/src/lib/meetingContext.ts`, whose header states the doctrine plainly — *"a meeting is simply another
document."*

**New `BE/src/lib/emailContext.ts`**

* `document_id: email_thread_<thread_id>`, `source_kind: "email"`.
* One chunk per message; `meta` carries `from`, `sent_at`, `message_id`.
* Fires after thread sync. **Fail-soft:** an index failure logs and never destroys the mail rows.
* Un-index on `deleteInboxThread` — mirroring what `files.ts:529` already does via `deleteDocument`.
* **Corporate only.** Education must not index a corporate mailbox. Enforced by the ns handle and
  mutation-proved in both directions.

**New `BE/src/lib/calendarContext.ts`** — `calendar_event_<event_id>`, `source_kind: "calendar"`; title,
location, description, attendees.

Add `"email"` and `"calendar"` to `META_SOURCE_LANES` at **`BE/src/lib/brainIndexChunk.ts:11`**, or
`sanitizeChunkMeta` silently drops the lane tag (`:65`).

> #### ⚠ 6.1 has a privacy consequence that must ship with it
>
> `POST /brain/search` (`routes/brain.ts:23`) searches the whole namespace with **no source-kind filter**.
> `/search` *returns* `source_kind` per result (`server.py:1117`) but accepts no filter for it. So the moment
> email is indexed, **every mail body becomes browsable in the Brain console UI** — a surface the user never
> asked for and probably does not expect.
>
> **Required, in the same phase:** add an optional `source_kinds: string[]` filter to GBrain `/search`, and
> have the Brain console default to excluding `email`. Grounding keeps full access; human browsing does not.
> *(Defect B10 — v1 shipped 6.1 without noticing this.)*

### 6.2 Link-expanded retrieval

One hop, capped, BE-side. After `groundInBrain()` (`BE/src/lib/brainClient.ts:363`) returns its ranked chunks:

1. For each hit, `document_id` → URN via `refForBrainDocId` (§3.1).
2. Collect links at `confidence ≥ 0.9`, both directions.
3. Map each linked entity to its `brainDocIdFor`, dedupe, drop any already in the result set.
4. **One** additional `/search` call with `document_ids: [...]` — see §2.4 and opportunity **O1**. This needs a
   small GBrain change (expose the list the store layer already accepts) and replaces N round-trips with one.
5. Append, marked `via_link: { rel, from, evidence_kind }`, **after** the primary hits. Never reorder the
   primary set.
6. Hard caps: **≤3 expanded chunks per turn, 1 hop, never recursive.**

This is the same shape as the two expansions GBrain already performs — `_section_expansion`
(`server.py:666`) and `_table_neighbour_expansion` (`:730`) — but it lives in the **BE**, because GBrain must
stay a generic namespace-gated retrieval engine that knows nothing about mailboxes.

The citation chain is preserved: an expanded chunk is a real chunk of a real document, so the bbox TRUST
rectangle and `citationLadder.ts` verification work unchanged. **The VLM never draws a box; a link never
invents a coordinate.** Expanded chunks are appended, so `[n]` numbering of the primary set is stable.

> #### ⚠ 6.2 does not work on the desktop appliance without extra work
>
> Under `isLocalFirst()`, doc-scoping is a **post-filter**, not a query: `gbrainClient.ts:317–321` and
> `:429–431` search the namespace top-k and then `filter(r => r.document_id === opts.documentId)`. For a
> linked document that is *not already* in the top-k — which is the entire point of expansion — that returns
> **empty**. The feature would appear to work and silently do nothing.
>
> **Fix:** add a real `documentIds` filter at the SQL level in `localFirst/search.ts` (its `chunks` table,
> `localFirst/indexDb.ts:40`, has `doc_id`). **Until that lands, gate expansion off when `isLocalFirst()` and
> `log()` that it is off** — a silent cap reads as "covered everything" when it did not.
> *(Defect B3.)*

Flag: `SHINRAI_LINK_EXPANSION=1`, default on only after the P6 gate.

### 6.3 Link-aware boost — build it, measure it, default OFF

When the user is *on* a page (a thread, an event, a file), chunks whose document is linked to that entity get
a small score boost before rerank. Wire it through the existing fusion seam
(`brain/shinrai_gbrain/fusion.py`) as an optional weight the BE passes, default 0.

**Gate:** must beat baseline on `docs/evaluation/corporate-rag-results-2026-07-25.md` on hit@1 **and** hit@4,
at comparable retrieval yield (L-018). If it does not, it stays off and the negative result is written into
this document — the same way C1 was.

### 6.4 Omnisearch gets edges

Closes **G5**. `routes/omnisearch.ts:122` returns six flat arrays. Add one field:

```json
{
  "query": "…",
  "files": [], "email": [], "calendar": [], "meetings": [], "chats": [], "knowledge": [],
  "links": [
    { "src": "email_message:m_9", "rel": "attaches", "dst": "file:f_1", "confidence": 1.0 }
  ]
}
```

Only edges **between objects already in this result set** — no extra fan-out, no extra latency. The Spotlight
overlay can then render "this file — from that email" instead of two unrelated rows. Must be implemented on
**both** branches of the `isLocalFirst()` fork at `omnisearch.ts:77`.

---

## 7. Frontend

One shared component, four surfaces. New: **`frontend/src/components/links/ReferencesPanel.tsx`**

Grouped by kind, sorted by confidence then recency. Each row: icon · title · relation phrase · timestamp · the
verbatim `quote` in a muted block · a deep link. *Certain* / *probable* / *suggested* are visually distinct —
a 0.6 filename guess must never look like a 1.0 attachment.

| Surface | File | Placement |
|---|---|---|
| Files | `frontend/src/components/files/FileViewer.tsx` | "References" section under the preview — **the primary ask** |
| Files list | `frontend/src/components/files/FilesView.tsx` | a small `⇱ 3` badge per row |
| Email reader | `frontend/src/components/email/EmailReaderPane.tsx` | "Files in this thread" strip in reader chrome — **no new agent rail** (Learned Preferences forbid duplicating AssistantDock) |
| Calendar | `frontend/src/components/calendar/EventModal.tsx` | "Related" block: prior thread, shared files, past minutes |
| Meetings | `frontend/src/components/meetings/MeetingsView.tsx` | extend the existing overview; do not fork it |

Locale: labels follow the UI locale (`ja` / `en`) per Learned Preferences. **The `quote` is never translated**
— it is verbatim evidence, and translating evidence destroys it.

---

## 8. Agent tools

New **`agents/shinrai_read/tools/link_tools.py`** — `links_for(ref)`, `find_references(query)`.

**READ class only.** `agents/shinrai_read/__init__.py` states the wall explicitly: this package may speak
loopback HTTP to `/internal/read` and **must never import the moat signer or mint core** — *"reading and
writing are different trust classes and never share a module."* Link reads are reads.

If a future slice wants the agent to *create* a link, that is a write: it goes through the moat as a minted
approval in `agents/shinrai/tools/`, and it is a separate decision with its own ADR — not this plan.

Register in `agents/shinrai_read/toolsets.py`, product-gated like the rest. The wall is enforced by
`agents/shinrai_read/tests/test_read_walls.py` and BE `moat-loop.smoke` Mutant D'.

---

## 9. Invariants

| # | Invariant | How it holds |
|---|---|---|
| 3 | **Edu ⟂ Corp separation** | `(tenant_id, product)` is in the primary key; writes and reads go through `openNs()`. Mutation-prove **both** directions. |
| 4 | **On-prem** | Nothing new leaves the box. D1–D6 are local computation; D7 uses the local fast lane. |
| 5 | **Fail-closed** | Unresolvable `src`/`dst` → refuse. Unverifiable quote → drop. A detector that throws skips its link and never breaks the host operation. |
| 6 | **The frozen oracle is read-only** | `moat/hmac/agentApprovals.ts` gains no caller. §3.5b. |
| — | **TRUST law** | The model never authors a coordinate or a bbox. `locator` is computed by deterministic code from real offsets. |
| — | **No fabrication** | §3.4. A link without evidence does not exist. |
| — | **Feature flag** | `SHINRAI_LINK_GRAPH=1`, default **off**, following `workspace/flag.ts`. Off → table unread, routes absent, zero behaviour change. |
| — | **Both planes or neither** | Every `isLocalFirst()` fork is implemented twice or explicitly declared unsupported with a `log()`. §2.6. |

---

## 10. Phases and gates

| Phase | Ships | Gate |
|---|---|---|
| **P0** | `lib/refs.ts` + `brainDocIdFor` / `refForBrainDocId` + `lib/links/canonical.ts`. Pure functions. | Unit tests: round-trip every `RefKind`; `parseRef("url:https://a:b")` splits on the first colon; canonical serializer is key-order-independent. |
| **P1** | `entity_links` on **both** planes + `store.ts` / `storeLocal.ts` + handle methods. (G7's `deleteFile` cascade is already done — extend that transaction.) | `BE/tests/entity-links.smoke.mjs`. Separation mutant: a corporate link is invisible from education, both directions. Idempotency: same detector twice → one row. **Tombstone mutant: remove a link, re-run the detector, assert it stays removed.** Local-first mutant: same suite against the local plane. |
| **P2** | **D1 attachments** (closes G1, with content-hash dedup) + D2 adapter. | Live: a mail with a PDF → the file appears in Files, is ingested, and the backlink shows the message. The same PDF on two mails → **one** file, two links. |
| **P3** | `routes/links.ts` + `/internal/read/links` + `ReferencesPanel` on Files. CORS allow-list updated for `DELETE`. | **Live browser verify on `shinrai.shristyverse.com/corporate/files`** — FE work is not done until deployed and visible on product-scoped URLs (Learned Preferences). |
| **P4** | **§6.1** email + calendar indexed **+ the `source_kinds` filter and Brain-console exclusion**. | Corporate RAG eval re-run; retrieval yield recorded beside every score (**L-018**). Separation mutant on the new lanes. **Console mutant: an indexed email must not appear in `/brain/search` results by default.** |
| **P5** | D3 filenames + D4 URLs + D5 / D6 iCal. | Precision check on a real mailbox: sample 50 links, **manual false-positive rate < 5 %**. Above that, raise thresholds — do not ship. JA fixture set required, not optional. |
| **P6** | **§6.2** link expansion + `document_ids` in GBrain `/search` + §6.4 omnisearch edges. | Eval must not regress. Latency: expansion adds ≤ 200 ms. **Local-first: either the SQL doc filter lands, or expansion is off there and says so.** |
| **P7** | Panels on Email / Calendar / Meetings + agent tools. | Live browser verify per surface, EN and JA. Read-wall test green. |
| **P8** | **§6.3** boost — measured, then decided. | Ship-or-record. A negative result is written into this document. |

Backfill: one idempotent script, `ops/ws-link-backfill.mjs`, re-runnable by construction (§3.5). Run after P2
and again after P5.

---

## 11. Design review — defects found in v1

v1 of this document was reviewed against source on 2026-09-22. Eleven defects, three corrections, three
opportunities. **B2 and B3 were feature-killing** — the plan would have shipped and silently done nothing on
the desktop appliance.

### 11.1 Design defects

| ID | Severity | Defect | Fix |
|---|---|---|---|
| **B1** | **High** | **Direction convention self-contradictory.** v1 wrote `file --attached_to--> email_message` (src = file) while labelling the `dst` index *"THE backlink query"*. With src = file, the backlink query must use the **src** index. As written, `/agent/files/:id/references` would have returned nothing. | §3.3 — one rule: `src` = context, `dst` = referenced object, no exceptions. Relations renamed to active verbs; `derived_from` replaced by `produced` so no relation is inverted. |
| **B2** | **Critical** | **The local-first plane was missed entirely.** `localFirst/catalogDb.ts` is a second schema; `localFirst/chats.ts` a second store. v1 named neither. The feature would silently no-op on every desktop appliance. | §2.6, §3.2 (ns-free DDL), `storeLocal.ts`, and a "both planes or neither" invariant. |
| **B3** | **Critical** | **§6.2 is broken under local-first.** `localSearch` has no document filter; `gbrainClient.ts:317–321` / `:429–431` post-filter the namespace top-k. Expanding to a linked document *not already in top-k* returns empty — which is every case that matters. | §6.2 warning box: add a SQL-level `documentIds` filter to `localFirst/search.ts`, or gate expansion off there and `log()` it. |
| **B4** | **High** | **`linkKey` was not deterministic.** v1 hashed a `locator` object; `JSON.stringify` preserves insertion order, so the same descriptor built two ways hashes two ways → duplicate rows. | §3.5b — fixed-order key string; a separate sorted-key serializer for any JSON that enters a hash. |
| **B5** | **High** | **`locator` in the key destroys idempotency.** Character offsets shift on re-parse (the `inbox.ts:553–585` HTML backfill is one), so every re-sync created a new `link_id` for the same fact. | §3.5a — `locator` / `quote` are payload, refreshed in place; key is `(src, rel, dst, detector)`. |
| **B6** | **High** | **Tombstone resurrection.** v1 said re-running a detector "merges instead of duplicating" — with a plain upsert, a link the user deleted comes back on the next sync. | §3.5c — `ON CONFLICT … WHERE removed_at IS NULL`; only an operator write may clear a tombstone. |
| **B7** | Medium | **`parseRef` ambiguity unstated.** `url:https://x.co` contains colons; a naive split yields `id = "https"`. | §3.1 — split on the first colon only; P0 test pins it. |
| **B8** | Medium | **No attachment dedup.** The same PDF on five emails → five file rows and five ingests. | §4.1 step 2 — `sha256` in `files.meta`, looked up before insert. |
| **B9** | Medium | **Dangling links on delete — and the bug already existed.** `deleteFile` deleted only from `files`; `files.ts:529` clears the blob and un-indexes GBrain but never touched `meeting_shared_files`. v1 would have reproduced the omission. | **DONE 2026-09-22** — cascade shipped, plus `updateFile` replacing eight `deleteFile`+`insertFile` update sites that would have defeated it. See the G7 box in §2.7. |
| **B10** | **High** | **§6.1 leaks email into the Brain console.** `brain.ts:23` is namespace-wide with no source-kind filter; `/search` returns `source_kind` (`server.py:1117`) but accepts no filter for it. Indexing email makes every mail body browsable in the Brain UI. | §6.1 warning box — `source_kinds` filter on `/search` + console exclusion, shipped **in the same phase** and gated in P4. |
| **B11** | Medium | **Local-first DDL cannot be the server DDL.** The local catalog has no `tenant_id` / `product` columns — the file is the namespace (`catalogDb.ts:111`). | §3.2 — a separate, ns-free `CREATE TABLE` for that plane. |

### 11.2 Factual corrections

| ID | v1 said | Source says |
|---|---|---|
| **C1** | `GraphNodeKind` at `workspace/types.ts:133` | **`:135`** (`:133` is blank) |
| **C2** | `META_SOURCE_LANES` at `brainIndexChunk.ts:14` | declared at **`:11`**; `:14` is the member `"unlimited-ocr"` |
| **C3** | omnisearch response at `omnisearch.ts:114` | **`:122`** (corrected in v1 before publication) |

Everything else verified clean — see [§13](#13-verification-log).

### 11.3 Opportunities found

| ID | Finding | Value |
|---|---|---|
| **O1** | **GBrain already supports multi-document candidates.** `store.dense_top()` (`nsstore.py:591`) and `store.bm25_top()` (`:551`) both accept `document_ids: list[str]`, and `_candidates(picked)` (`server.py:1065`) already passes a list on the document-first path. Only the HTTP body does not expose it. | §6.2 becomes **one** extra `/search` call instead of N. A ~15-line server change unlocks it. |
| **O2** | `require_doc_id` (`guards.py:56`) validates only non-empty, ≤256 chars (`:12`), no control characters. | `email_thread_<id>` and `calendar_event_<id>` are valid with **no guard change**. |
| **O3** | `deleteInboxThread` (`shinraiDb.ts:1561`) already cascades children before the parent. | The exact pattern for fixing G7 and for §3.6 delete-time integrity — no new idiom needed. |

---

## 12. File-by-file change map

### New

| File | Purpose |
|---|---|
| `projects/shinrai/BE/src/lib/refs.ts` | URN ↔ entity ↔ `brain_doc_id`, both directions |
| `projects/shinrai/BE/src/lib/links/types.ts` | closed enums, row types |
| `projects/shinrai/BE/src/lib/links/canonical.ts` | sorted-key serializer (**not** the moat's) |
| `projects/shinrai/BE/src/lib/links/store.ts` | link CRUD, server plane |
| `projects/shinrai/BE/src/lib/links/storeLocal.ts` | link CRUD, local-first plane |
| `projects/shinrai/BE/src/lib/links/detect/attachments.ts` | D1 |
| `projects/shinrai/BE/src/lib/links/detect/meetingShare.ts` | D2 |
| `projects/shinrai/BE/src/lib/links/detect/filenames.ts` | D3 |
| `projects/shinrai/BE/src/lib/links/detect/urls.ts` | D4 |
| `projects/shinrai/BE/src/lib/links/detect/icalendar.ts` | D5 / D6 |
| `projects/shinrai/BE/src/lib/links/detect/agent.ts` | D7 |
| `projects/shinrai/BE/src/lib/links/run.ts` | detector orchestrator, idempotent, fail-soft |
| `projects/shinrai/BE/src/lib/emailContext.ts` | email → GBrain (§6.1) |
| `projects/shinrai/BE/src/lib/calendarContext.ts` | calendar → GBrain (§6.1) |
| `projects/shinrai/BE/src/routes/links.ts` | public read API (§5) |
| `projects/shinrai/frontend/src/components/links/ReferencesPanel.tsx` | shared UI |
| `projects/shinrai/agents/shinrai_read/tools/link_tools.py` | agent read tools |
| `projects/shinrai/BE/tests/entity-links.smoke.mjs` | P1 gate (incl. tombstone + local-first mutants) |
| `projects/shinrai/BE/tests/link-detectors.smoke.mjs` | P2 / P5 gate |
| `ops/ws-link-backfill.mjs` | idempotent backfill |

### Modified

| File | Change |
|---|---|
| `BE/src/db/shinraiDb.ts` | `entity_links` DDL in `ensureSchema()` (near `:658`); handle methods beside `linkMeetingFile` (`:1017`); extend the `deleteFile` cascade (G7 ✅ done 2026-09-22) |
| `BE/src/lib/localFirst/catalogDb.ts` | ns-free `entity_links` DDL (§3.2) |
| `BE/src/lib/localFirst/chats.ts` | link store methods beside `insertFile` (`:897`) |
| `BE/src/lib/localFirst/search.ts` | **`documentIds` SQL filter** — unblocks §6.2 on the appliance (B3) |
| `BE/src/types/shinraiDb.d.ts` | `EntityLinkRow` / `EntityLinkInsert`; extend `ShinraiHandle` |
| `BE/src/app.ts` | mount `linksRouter()` behind `SHINRAI_LINK_GRAPH`; CORS allow-list for `DELETE` |
| `BE/src/routes/inbox.ts` | persist attachments with hash dedup (D1) at the `:553–585` backfill; run detectors after sync; un-index on thread delete |
| `BE/src/lib/google/gmail.ts`, `BE/src/lib/imap/*` | return attachment bytes for persistence |
| `BE/src/routes/meetings.ts` | `:411` share → also write `entity_links`; `:387` overview → include references; `:476` notes → `produced` link |
| `BE/src/routes/calendar.ts` | index events (§6.1); run D5 / D6 |
| `BE/src/routes/files.ts` | `GET /:file_id/references`; `DELETE` (`:529`) tombstones the file's links |
| `BE/src/routes/ingest.ts` | after index, run detectors for the new file |
| `BE/src/routes/omnisearch.ts` | add `links` to the response (`:122`) — **both** branches of the `isLocalFirst()` fork (`:77`) |
| `BE/src/routes/internalRead.ts` | add `/links` (pattern at `:83–204`) |
| `BE/src/routes/brain.ts` | pass a `source_kinds` filter; console excludes `email` by default (B10) |
| `BE/src/lib/brainClient.ts` | link expansion in `groundInBrain` (`:363`), off under local-first until B3 lands |
| `BE/src/lib/gbrainClient.ts` | `documentIds` (plural) in `SearchOpts`; forward to `/search` |
| `BE/src/lib/brainIndexChunk.ts` | `META_SOURCE_LANES` (**`:11`**) += `email`, `calendar` |
| `brain/shinrai_gbrain/server.py` | `/search` accepts `document_ids: list[str]` (**O1** — the store already supports it) and `source_kinds` (**B10**) |
| `frontend/src/components/files/FileViewer.tsx`, `FilesView.tsx` | References section + badge |
| `frontend/src/components/email/EmailReaderPane.tsx` | "Files in this thread" |
| `frontend/src/components/calendar/EventModal.tsx` | "Related" block |
| `frontend/src/components/meetings/MeetingsView.tsx` | references in the overview |
| `agents/shinrai_read/toolsets.py` | register the link tools |
| `docs/RAG-SYSTEM-AS-BUILT.md` | new section once P4 / P6 land |
| `mkdocs.yml` | nav entry for this document |

---

## 13. Verification log

Every code claim in this document was checked against source on 2026-09-22.

**Verified correct (41 references).** All `shinraiDb.ts` table lines (`215`, `227`, `239`, `253`, `269`,
`313`, `348`, `376`, `393`, `411`, `422`, `440`, `461`, `493`, `519`, `546`, `590`, `619`, `636`, `658`,
`672`) and handle-method lines (`924`, `981`, `1017`, `1041`, `1052`, `1112`, `1138`, `1161`, `1185`, `1196`,
`1498`, `1547`, `1561`, `1605`, `1614`, `1656`, `1688`, `1698`, `1744`); `ingest.ts:352`;
`meetingContext.ts:174`; `workspace/types.ts:99` / `:115`; `inbox.ts:502`; `meetings.ts:387` / `:411` / `:446`;
`files.ts:529`; `brainClient.ts:363`; `actions/types.ts:80` / `:94`; `actions/builder.ts:101`;
`gbrainClient.ts:512`; `nsstore.py:179` / `:188` / `:266` / `:275` / `:551` / `:591`; `server.py:666` / `:730`
/ `:994` / `:1065` / `:1117`; `guards.py:12` / `:56`; `catalogDb.ts:111`; `localFirst/chats.ts:897` / `:995` /
`:1221`.

**Corrected.** C1 `workspace/types.ts:133 → :135`. C2 `brainIndexChunk.ts:14 → :11`. C3
`omnisearch.ts:114 → :122`.

**Negative results confirmed by grep** (these are the load-bearing "does not exist" claims):

| Claim | Command | Result |
|---|---|---|
| Email attachments never persisted (G1) | `grep "insertFile\|blobStore"` over `routes/inbox.ts`, `lib/google/*`, `lib/imap/*` | 0 hits |
| Email never indexed (G2) | `grep "index(\|gbrainClient"` over the same | 0 hits |
| Calendar never indexed (G3) | same over `routes/calendar.ts` | 0 hits |
| `brain_nodes`/`brain_edges` unused | `grep "brain_nodes\|brain_edges"` over `brain/shinrai_gbrain/*.py` | schema string + `executescript` at `:331` only |
| No meeting link in local-first | `grep "meeting_shared_files\|linkMeetingFile"` over `lib/localFirst/*.ts` | 0 hits |

**Not verified — must be confirmed before P6.** Whether `localFirst/indexDb.ts`'s `chunks.doc_id` is indexed
well enough for an efficient `documentIds` filter (B3's fix). Read `indexDb.ts:40` and the query in
`localFirst/search.ts` before estimating that work.

---

## 14. Open decisions

1. **Is a mention a link?** D3 at 0.6 will produce many edges. (a) store all, filter in the UI; (b) store only
   ≥ 0.9. **Recommendation: (a)** — storage is cheap, a suppressed link is invisible while a never-written one
   is unrecoverable. The UI defaults to ≥ 0.9.
2. **One link or one per occurrence?** §3.5a chooses one link per (context, relation, object, detector),
   carrying the best quote. A `link_occurrences` child table is the alternative. **Recommendation: one link**
   until someone asks to see all three places a file was named in one email.
3. **Does Education get email links?** Education has files and grading but no mailbox today. **Recommendation:
   shared table and code, product-gated detectors** — no Education-specific fork.
4. **Retention.** Links are soft-deleted, never hard-deleted: when a file is deleted its links tombstone but
   the *history* ("this was referenced in that meeting") survives for audit. **Confirm this is wanted under
   Japanese client data-retention expectations** — it is the one decision here with a legal dimension.
5. **Does the Brain console ever show email?** §6.1 defaults to excluding it. Alternative: show it behind an
   explicit toggle. **Recommendation: excluded, no toggle, until a user asks** — grounding keeps full access
   either way.
6. **Factory.** Factory already links case → drawing → quote in its own plane (`routes/factoryCases.ts`).
   **Recommendation: leave it alone**; adopt `entity_links` only if the case model proves insufficient.
7. **`brain_nodes` / `brain_edges`.** Left DDL-only. If semantic entity extraction is ever built,
   `entity_links` becomes its structural backbone — decide then, not now.

---

## 15. Summary

**Four things make this work:**

1. **One table, one law.** `entity_links` is `meeting_shared_files` generalised. The namespace is in the
   primary key, so separation is structural, not procedural.
2. **One direction rule.** `src` is the context, `dst` is the referenced object. *"Where was this referenced?"*
   is one index and one query, with no exceptions — the thing v1 got wrong.
3. **Evidence or nothing.** Every edge carries a verbatim quote and a locator. An unexplainable link is a bug.
4. **Deterministic first, model last.** Attachments, shares and UIDs are facts. Filenames are probabilities.
   The model enters at ≤ 0.5 with a quote that must verify, or it does not enter at all.

**Three things will bite if forgotten:**

* **There are two data planes.** Everything here ships twice, or says out loud that it did not.
* **Email is not in the index yet.** That, not linking, is what blocks "RAG should use this too".
* **Indexing email makes it browsable.** Ship the console filter in the same phase, or you have quietly built
  a mail-search UI nobody asked for.
