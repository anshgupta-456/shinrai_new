---
title: Ingest Pipeline
tags:
  - ingest
  - pipeline
  - ocr
  - bbox
---

# Ingest Pipeline

!!! tip "Full reference"
    For the complete Files → Ingest → RAG → TRUST stack (OCR, VLM lanes, GBrain, citations),
    see **[Files, Ingest & RAG Pipeline](files-rag.md)**.

The data flow that turns an uploaded file into **page-spanned, char-offset chunks with
canonical bboxes** — the raw material of every citation. The sidecar is stateless and
never embeds, never writes the brain, never egresses; the BE owns persistence.

## The flow

```mermaid
graph TD
    UP[multipart upload<br/>file + tenant_id + product] --> G1[require_ns — fail-closed 422]
    G1 --> G2[guards: size 20MB/413 · forbidden ext svg,eps,ps,ai/415 · zip-bomb/413]
    G2 --> TP[LiteParse text parse<br/>adapters/liteparse_text.py · threadpooled]
    TP -->|route by extension| LANES{lane}
    LANES -->|txt/md/json/…| PT[plain-text lane]
    LANES -->|png/jpg/…| IMGL[image → 1pt=1px PDF → OCR lane]
    LANES -->|pptx| PPTX[python-pptx direct]
    LANES -->|pdf/office| LP[LiteParse engine · dpi 300<br/>OCR via SHINRAI_OCR_URL PaddleOCR :8829]
    LP --> DG{avg < 50 chars/page<br/>and no OCR server?}
    DG -->|yes| OCRU[OcrUnavailable → 503 fail-closed]
    DG -->|no| TBL["optional ODL tables lane<br/>(pdf + SHINRAI_LAYOUT_MODE=odl) — fail-soft → []"]
    PT --> TBL
    IMGL --> TBL
    PPTX --> TBL
    TBL --> CH["chunk_parsed — max_chars 1000 · overlap 200 · JA sentence split"]
    CH --> OUT["JSON: source_kind · page_count · ocr_used ·<br/>chunks[] · tables[] · regions[] · parser_meta"]
    OUT --> BE[BE embeds bge-m3 → GBrain /index]
```

## The two OCR modes

| Mode | Path | Bboxes from |
|---|---|---|
| **Deterministic (inline)** | LiteParse drives PaddleOCR (`:8829`) during `/ingest` | LiteParse TextItems (already canonical) |
| **Hybrid VLM** | BE calls Unlimited-OCR MCP (`/v1/parse` → `<PAGE>` markdown) then posts to `/chunk-markdown` | still from the deterministic `/ingest` run — the VLM lane supplies *text*, not geometry |

The doc lane is selected by `SHINRAI_DOC_LANE` / `FACTORY_DOC_LANE`
(`pixelrag` default = Unlimited-OCR baseline + per-page Qwen9B fusion), and every VLM
lane is **fail-soft** back to the deterministic chunks — a down MCP never breaks ingest.

## The chunker (lifted verbatim — do not diverge)

`shinrai_ingest/chunker.py`: paragraph → sentence → hard-window ladder; JA sentence split
`(?<=[。．!?！?])\s*`; `max_chars=1000`, `overlap=200`. Overlap chunks carry the previous
tail in `content` but `char_start/char_end/primary_content` point at the current span
only — **embed `content`, display/cite `primary_content`**. Page spans come from
`kind=="page"` segments (1-based).

## The coordinate law

One module converts coordinates — `shinrai_ingest/coords.py`. Canonical bbox everywhere:
**PDF points (1/72"), top-left origin, `[x0,y0,x1,y1]`, displayed-page space** (matches
`events/protocol.ts::AnswerCitation.bbox`). The ODL bottom-left→top-left flip happens
only in `odl_to_canonical`. Nothing else in the tree converts.

## The frozen contract

`POST /ingest` response keys frozen by `tests/contract_v1.json`:

- top-level `source_kind` + `chunks[]`
- `chunks[].{index, content}`

Everything else is **additive only**. `source_kind` frozen set:
`born_digital · ocr · office · image · text`.

!!! warning "TODO – requires architectural clarification"
    The opt-in Tesseract fallback lanes emit `image_ocr` / `pdf_ocr`, which are **not**
    in the frozen set (only reachable with `SHINRAI_TESSERACT_FALLBACK=1`). Latent
    contract drift — confirm intent before enabling the fallback in production.

## Failure matrix

| Fail-**closed** (reject) | Fail-**soft** (degrade) |
|---|---|
| ns/product invalid → 422 | ODL tables error → `[]` |
| oversize → 413 · zip-bomb → 413 | degenerate bbox skipped |
| forbidden vector ext → 415 | `/preview` per-kind error → `("unsupported", [])` |
| scan needs OCR, no OCR server → 503 | pptx direct → LO funnel fallback |
| pixel budget exceeded → 413/422 | |

Inverting either direction is a bug (guarded by the mutant tests).

## Example

```bash
curl -s -X POST http://localhost:8209/ingest \
  -F "file=@contract.pdf" -F "tenant_id=tenant-corp-0001" -F "product=corporate"
# → {"source_kind":"born_digital","page_count":12,"ocr_used":false,
#    "chunks":[{"index":0,"content":"…","char_start":0,"char_end":998,
#               "page_start":1,"page_end":1,"primary_content":"…"}],
#    "tables":[…], "regions":[…], "parser_meta":{…}}
```

## Email → Brain (automatic, Corporate)

Synced mail is indexed without anyone uploading anything, so the Assistant can retrieve and
cite it exactly like a file. Two lanes, both hooked into the mail sync itself (Gmail poller
`lib/google/sync.ts`, IMAP `lib/imap/imapClient.ts`) and both **fire-and-forget, fail-soft**:
a Brain outage or a bad attachment never breaks sync.

| Lane | What is indexed | Document id | Citation opens |
|---|---|---|---|
| **Message bodies** (`lib/google/emailBrainIndex.ts`) | **Every message of the thread** as chunked text, `source_kind: "email"` | `email-thread-<thread_id>` (stable — a new reply **replaces** the entry with the whole thread again) | The thread in the Inbox (`/<product>/email?thread=<id>`) |
| **Attachments** (`lib/google/emailAttachmentIngest.ts`) | Each document attachment through the **same pipeline as a Files upload** (OCR, bbox chunks, GBrain) via `ingestDocumentBytes()` in `routes/ingest.ts` | `att_<sha1(message_id\|filename\|size)>` | The real document viewer, with page-and-region highlights |

Every indexed chunk is stamped `[Email thread_id: … | Subject: …]`. The id matters: the
Assistant's `email_send_reply_draft` tool needs a `thread_id`, and without the stamp the model
cannot see one, so it asks questions instead of drafting.

**Which attachments are read.** Up to 20 per message (an RFQ often carries a dozen drawings), of every
type the Files pipeline reads: PDF, Word, Excel, PowerPoint, CSV, text, HTML, JSON/XML/YAML, and images
including TIFF (a fax: every page is read), GIF and BMP. Skipped: inline/related parts (pictures embedded in
the body), images under 8 KB (icons, tracking pixels), and pictures named like Outlook's signature images
(`image001.png`…) under 30 KB. Those arrive as ordinary attachments once a reply is forwarded as plain text. A
small screenshot is read. **A forwarded message attached as a file** (`.eml`, `message/rfc822`, Outlook's
"forward as attachment") becomes a document of its own, named after its subject, holding its sender,
recipients, date and body. On the IMAP lane its own attachments are read too, one level down; Gmail
already lists them as parts of the message, so they come through the normal path. The file-type gate runs
**before** any Gmail download (each is a 5-unit API call) and the id is checked for "already ingested"
first; the id is derived from message + filename + size because Gmail attachment ids are not stable.
Attachments land in the Files folder `/Email attachments`.

**Nothing is lost to an outage.** The Brain refuses to index while its embedder is unreachable (503,
nothing stored), and the model tunnel drops. A thread is therefore indexed by a **catch-up**, not a
one-shot call. The store records which version of each thread the Brain holds (`email_brain_index`:
the thread's `last_message_at` when it was indexed). `catchUpEmailBrainIndex()` indexes every thread
whose entry is missing or behind, newest first, 25 per pass, and stops at the first refusal. Both sync
paths call it after a sync, and the poller calls it every tick, so threads synced during an outage are
indexed when the Brain is back. A thread that has not changed is never indexed again. An attachment
that met a down service is retried the same way (see [After a restart](#after-a-restart)).

**What one thread's entry holds.** One Brain document per thread, and GBrain *replaces* a document
on every re-index, so the indexer is always given every message of the thread, never just the new
one (indexing only the reply would erase the message it answers). A thread longer than 40 chunks
(about 120 KB) keeps its **newest** messages. The text is plain text: an HTML-only message, or an
HTML body wrapped in `multipart/mixed`/`related` (an HTML body plus an attachment), is converted
with `lib/htmlText.ts` rather than indexed as markup. A thread id the Brain would refuse (an IMAP id
is derived from the subject, so a long subject can exceed its 256-character limit, and a control
character is also refused) is indexed under `email-thread-h-<sha1>` instead; such a citation has no
Inbox link, because the thread id cannot be recovered from a hash.

**When it runs.** From the mail sync: the poller (`SHINRAI_SYNC_ENABLED=1`, every ~180 s; the
Compose file and `.env.example` default it on, and the code defaults it **off**, so a hand-run Core
needs it set). **Gmail has no connect-time sync and no manual trigger: only the poller calls
`syncInboxOnce`, so with the poller off a connected Gmail mailbox is never ingested** (a thread you
open in the Inbox is still indexed, without its attachments). IMAP also syncs once when the mailbox
is connected, and on the manual `POST /agent/imap/sync`. An IMAP tick asks for "everything after my cursor"; per RFC 3501 that
always returns the newest message even when nothing is new, so the loop skips anything at or below
its cursor, and resets the cursor when the server's `UIDVALIDITY` changes (a reset mailbox
renumbers from 1).

**Scope:** Corporate only. `SHINRAI_EMAIL_INGEST=0` disables both lanes. Factory is excluded
because it has its own drawing-intake flow for attachments. Deleting an attachment from Files
removes it from the index; a later re-sync of the same thread can ingest it again.

**Known limits (so nobody finds them by surprise):**

- **Coverage at connect is bounded.** The first Gmail sync lists 25 threads but fetches full
  bodies for the newest 5 (later ticks fetch up to 10 changed threads each); the first IMAP sync
  takes the newest 40 messages. Older mail is not backfilled.
- **Nothing is un-indexed.** Disconnecting a mailbox removes its stored credentials only; mail
  deleted at the source, or synced mail after a disconnect, stays in the inbox store and the Brain.
- Mail synced while `SHINRAI_EMAIL_INGEST=0` IS indexed once the switch is lifted (the catch-up finds
  it); attachments synced while it was off are not fetched again.
- A forwarded message nested inside a forwarded message is read as text; its attachments are not opened.
- IMAP threads are grouped by normalised subject (the Inbox's own threading), so two unrelated
  mails with the same subject share one thread and one Brain entry.

**Replies stay behind the moat:** asking the Assistant to reply mints an
`email_send_reply_draft` held **pending** — nothing is sent until a person approves it. The reply
follows the source email's language unless told otherwise.

### AI reply drafts in the Email reader (2026-10-07)

The reader's **Draft reply with AI** writes a reply from the thread **and the Brain** — the same
ns-gated knowledge the Assistant cites: Files uploads, synced mail and its attachments, meeting and
audio transcripts (`lib/google/replyDraft.ts`, `POST /agent/inbox/threads/:id/draft-reply`;
`GET` returns a draft already prepared). The compose form opens with the draft and lists what it is
grounded on, each source with its verification and an **Open** link. Sending is unchanged: the
form mints `email_send_reply_draft` and a person approves it.

| Rule | How it is enforced |
|---|---|
| Reply in the language of the email answered, not the UI's | share of Japanese characters vs Latin letters (`replyLanguage`) |
| A fact taken from a source carries its `[n]` | `REPLY_DRAFT_SIG`; markers are renumbered to the sources actually cited, verified against each cited excerpt (`partial` when a cited figure is not in it) and removed from the compose text |
| A fact nobody wrote down is never guessed | the drafter writes `【要確認：…】` / `[TBD: …]`; the form will not prepare the reply while one is left (`frontend/src/lib/replyDraftView.ts`, pinned to the BE pattern by a test) |
| A requested quantity, price or date is not accepted unless a source confirms it | prompt rule 4 (live 2026-10-07: an early draft answered a quote request with 承知いたしました about the requested delivery date) |
| Every figure is checked | a figure found in neither the thread nor any retrieved source is shown as "No source states these figures" |
| The thread's own Brain entry is not a source | the drafter's thread block already carries it |
| A Brain that failed is not "no related documents" | `groundInBrainDetailed()` reports a failed search (unreachable, timeout, non-200) separately |

**Background drafts.** Each poller tick drafts at most one reply, for the newest thread the smart inbox
puts in **Needs Reply** that has no draft for its newest message (younger than 14 days, older than 3
minutes, not spam). It waits while an email attachment is still being read and does not keep a draft
written while the Brain is down. The reader then shows "AI reply draft ready". Drafts are stored per
message answered (`email_reply_drafts`), so a newer message leaves the old draft unused.
`SHINRAI_AUTO_REPLY_DRAFTS=0` turns background drafting off; Corporate and Education only.

**Also fixed for IMAP mailboxes the same day:** the mailbox owner was read from the Google account
only, so on an IMAP mailbox Waiting On never fired, the action extractor returned nothing and
`/inbox/triage` answered 502 (`lib/google/mailbox.ts`). Japanese requests in keigo
(〜をお願いいたします, いただけますでしょうか, ？) were not recognised as asks, which put a customer's
quote request in FYI. And triage now runs from the store on every tick, not only after a sync that
succeeded. Verified by `BE/tests/reply-draft.smoke.mjs` and the unit tests `replyDraft`,
`smart_inbox`, `mailbox_owner`, `mailbox_tick`.

## Transcripts → Brain (meeting recordings and audio files)

A meeting recording's transcript (`transcript_<id>`, `source_kind: "meeting_transcript"`, titled after
the recording's file name) and an audio file uploaded to Files (`source_kind: "audio_transcript"`,
under the file's own id) are indexed from the **stored** transcript by `lib/transcriptBrainIndex.ts`,
as lines `[Speaker m:ss] words` with the names the operator gave the speakers. The row records what
the Brain holds in `meta.brain` (`pending` / `indexed`). Before 2026-10-07 a transcript was indexed
once, when transcription finished: a Brain outage at that moment lost it for good, and an audio file
was marked `done` before the attempt. Now a refused index is retried (5 min, doubling to 6 h), a
catch-up runs 30 s after Core starts and every 5 minutes (`SHINRAI_TRANSCRIPT_BRAIN_CATCHUP=0` turns
it off), renaming speakers re-indexes the meeting with the new names, and an audio file's whole
transcript is stored as a TranscriptIR blob (deleted with the file). Transcripts made before this
existed are indexed once. In the Assistant a transcript citation reads "Transcript · 0:04 · Speaker"
and opens the recording at that moment (audio files) or the Meetings page. Verified by
`BE/tests/transcript-brain.smoke.mjs`.

**Verification:** `BE/tests/email-brain-catchup.smoke.mjs` drives the catch-up against a Brain that can be
taken down (outage then recovery, no re-index of an unchanged thread, newest-first batches, Gmail's
metadata-only rows, the kill switch). And two smokes drive the sync paths. All three run against fakes
on loopback and all are in the `npm test` chain.
`BE/tests/email-ingest.smoke.mjs` (`npm run test:email-ingest`) drives the real Gmail sync path —
thread bodies, attachment download, the ingest job — and covers the bounds, dedupe, scope, kill
switch and fail-soft rules above. `BE/tests/email-ingest-imap.smoke.mjs`
(`npm run test:email-ingest-imap`) runs the real IMAP loop and the real `mailparser` against an
in-memory mailbox standing in for `imapflow` (`tests/_imapflow-stub.mjs`), with a fake Brain that
enforces GBrain's replace-on-reindex and document-id rules. Neither has been run against a real
mailbox, and the IMAP *wire protocol* (TLS, STARTTLS, LOGIN) is `imapflow`'s and is stubbed.

## After a restart

Parsing a document and transcribing a recording run as in-memory jobs **after** the upload has
answered, and the file row says `processing` / `parsing` / `embedding` / `transcribing` until the
job writes `done` or `failed`. A Core restart (a reboot, a crash, a redeploy) ends the job but not
the status. Before 2026-10-06 such a row spun for good and the document never reached the Brain.
That day a reboot left a recording `transcribing` with nothing running.

Now Core looks for those rows a few seconds after it starts (`lib/interruptedJobs.ts`, hooked in
`server.ts`) and runs each one again **from its stored original**, through the same job an upload
gets: documents go back into the ingest queue, and recordings go to the transcriber **one at a time**.

| Row | What happens |
|---|---|
| Created before this Core process started | run again; `resume_count` goes into its meta |
| Created after it started | left alone: its job is running in this process |
| No stored original (`blob_ext` missing, or the blob is gone) | `failed`: "interrupted by a restart; … upload it again" |
| Already resumed twice | `failed`: a job that takes Core down with it must not do so on every start |
| On the wrong plane (a Factory row in the Core database, or the reverse) | never picked up |

Before running a lane it waits up to 15 minutes for the service that job calls first (the ingest
sidecar, the transcriber) to answer `/health`, because at logon Core can be up before them. After
that the jobs run anyway and fail the way an upload would, with the real error. A transcription
also waits out a **busy** transcriber (`lib/asrTranscribe.ts`: a 503 is retried every 5 s for up
to 20 min). After a Core-only restart the transcriber may still be finishing the request the
dead process sent. The same wait now spares a recording uploaded while another one is
transcribing.

Core logs one line on every start: `[resume] no interrupted jobs`, or `[resume] N interrupted
job(s): …` giving the counts. Not covered: local-first Corporate/Education rows, which live in the
workspace catalog. Verification: `BE/tests/interrupted-jobs.smoke.mjs` (`npm run
test:interrupted-jobs`, in the `npm test` chain) runs the real ingest and meetings jobs against a fake
parser, Brain and transcriber; `BE/tests/unit/interruptedJobs.test.mts` pins the per-row decision.

**A service that was down is not a verdict on the document.** When the parser cannot be reached or
answers 502/503/504, or the document parsed but the Brain refused to index it, the row is `failed`
with `retryable: true`, a reason ending "retrying automatically", and a `retry_at`. Before
2026-10-06 the first two failed for good, and the third was marked **`done` with nothing in the
Brain**. Every 5 minutes a retry sweep (`retryFailedJobs`, same module) re-runs each due row from its
stored original. The wait doubles from 5 minutes up to 6 hours, and after 12 attempts (about two days)
the row stays failed with a reason that says it gave up. A file the parser could not read (any other
4xx) is never retried, and its reason now carries the parser's own words, e.g. `ingest 422: OCR could
not process this document's pages`. Verified by `BE/tests/document-retry.smoke.mjs`.
`SHINRAI_RESUME_INTERRUPTED=0` turns off both the resume and the retries.

**The parser and a down OCR server.** OCR runs on the GPU box, behind the tunnel. LiteParse asks OCR
to look at sparse pages too, and it reported an unreachable server as "OCR failed", which the parser
turned into a 422, so even born-digital PDFs failed whenever the box was away. Now an unreachable OCR
server (refused, timed out) makes the parser read the text layer without OCR
(`parser_meta.ocr_unavailable`). A file with no text layer (a scan, an image) is a **503** the BE
retries. An OCR server that answered and refused a page is still a 422. Verified by
`ingest/tests/test_ocr_outage.py`, which also covers GIFs (now read through the image lane instead of
ImageMagick) and multi-page TIFFs (one page per frame).

## Related

- [Architecture → Ingest](../architecture/ingest.md) — adapters, guards, coordinate law
- [Services → OCR](../services/ocr.md) — the two OCR servers
- [RAG pipeline](rag.md) — what happens after the chunks leave the sidecar
- [API → Ingest](../api/ingest.md)
