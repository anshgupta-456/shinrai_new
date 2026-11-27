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
    G1 --> G2[guards: size cap (default 100MB, SHINRAI_INGEST_MAX_UPLOAD_MB)/413 · forbidden ext svg,eps,ps,ai/415 · zip-bomb/413]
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

## Is everything read? (2026-10-11)

Measured, not assumed: a 25-page brochure was compared word by word with what a reader can SEE on each page (text layer + a
full-page OCR) — 93.3% of the visible words reached the index, and the missing 7% was all in pictures. After the work below:
95.1% against a reference that itself contains OCR noise; the certificate, the poster's abstract/program/venue/dates, the
hackathon banner and the logo are in the index. What reads what:

| Format | Text | Pictures | Also read |
|---|---|---|---|
| **PDF** | text layer via LiteParse | LiteParse OCRs a page only when its OWN text is sparse, so the sidecar reads every **picture** (`adapters/image_text.py`): found in the PDF, cropped at 600 dpi (pixel-capped), read through the same OCR lane, junk from photographs dropped (≥2 lines at ≥0.85 confidence, or one long one; items ≥0.75), what the text layer already says dropped, boxes returned in PAGE points so a citation highlights the picture | a page the first pass left almost empty is **rescued** (read again alone); concurrency is 2, not "all cores" |
| **PPTX** | text frames, tables, **groups** (any depth), **charts** (title, categories, series, values), **SmartArt**, **speaker notes** | pictures, in place | |
| **DOCX** | paragraphs, tables, **content controls**, **text boxes** (once, not twice), **headers/footers** (once), **footnotes/endnotes** | pictures, right after their paragraph | |
| **XLSX** | cells | pictures pasted on a sheet | **cell comments** (with the cell), **chart titles** |
| Images (PNG/JPG/TIFF/…) | OCR | — | |

Switches/bounds (env, read per process): `SHINRAI_INGEST_OCR_WORKERS` (1 — pages in flight per document; keep workers × documents in flight ≤ the OCR processes), `SHINRAI_INGEST_OCR_RESCUE_PAGES` (12) /
`…_RESCUE_BUDGET_S` (240), `SHINRAI_INGEST_IMAGE_OCR_MAX_IMAGES` (150; 0 = off) / `…_BUDGET_S` (420) / `…_DPI` (600). Largest
pictures are read first; a document cut short says `image_ocr_truncated`. An OCR server that goes away mid-pass sets
`ocr_unavailable`: the document is stored searchable, flagged `ocr_pending`, and read again by the retry sweep when OCR is back.
**Known limits:** the embedded images of a PDF are often low-resolution (this brochure's poster is 539 px wide — its fine print
is ~7 px per letter and no OCR can read it); legacy `.doc/.ppt/.xls` need LibreOffice (absent on this laptop); OCR joins some
neighbouring tokens ("133Students47%"); a PDF whose text layer is letter-spaced ("A c a d emi c") keeps its spacing.
Time grows with pictures: this brochure takes ~4–6 min (was ~70 s, with 3 pages silently lost).

**Long books (2026-11-08).** A PDF of at least 200 pages (`SHINRAI_INGEST_TEXT_LAYER_PAGES`) whose own text layer holds 200+
characters on at least 95% of its pages is read with LiteParse's page OCR OFF (`parser_meta.page_ocr: "skipped_text_layer"`);
its pictures still go through the picture pass and its nearly empty pages through the rescue, both bounded as above. Measured on
a 1,373-page textbook: with page OCR on, LiteParse spent ~2 s on every born-digital page (20 pages: 40 s, 9 OCR requests, none
kept; off: 0.2 s), so the book needed hours and every one of twelve attempts ran out Core's 20-minute budget ("the document
parser could not be reached"). Shorter documents and partly scanned ones are read exactly as before.

**How much of a document reaches the Brain (2026-11-08).** Up to **5,000 chunks** — GBrain's own limit
(`brain/shinrai_gbrain/guards.py MAX_CHUNKS_PER_DOC`; `BE/src/lib/brainIndexLimit.ts`, a test reads one from the other). Core used
to keep the first **400** of every document and drop the rest silently: "Data Mining: The Textbook" (746 pages) and a 27-page
terms document made of tables were marked done with exactly 400 chunks. A document longer than 5,000 is indexed up to the limit
and its row says so (`index_partial: {indexed, total}` and a `reason` shown on the Files badge). The index wait grows with the
document (60 ms a chunk, 2 min minimum, 290 s maximum — fetch abandons a response at 300 s); the box embeds ~30 chunks/s.

**How large a file may be (2026-10-12).** One setting, `SHINRAI_INGEST_MAX_UPLOAD_MB` (default **100**), read when used by BOTH the
Core BE (`lib/uploadLimit.ts`) and the sidecar (`guards.max_upload_bytes`). It was a fixed 25 MB in the BE and 20 MB in the
sidecar, so a 22 MB, 78-page lecture deck passed the first and was refused by the second ("ingest 413"), none of it read, and a
file over the BE's own limit came back as a bare `500 internal_error` (the global handler turned every error into a 500). Now the
BE answers body-parser's client errors as client errors (`lib/bodyErrors.ts`: 413 `payload_too_large` with `limit_bytes`, 400,
415), the Files view says "This file is larger than the 100 MB upload limit" (EN/JA), and a document that FAILED with its
original stored shows "Could not be read" with **Read again**. The public domain sits behind Cloudflare, which has its own
~100 MB request cap. Page, pixel and decompression budgets in the sidecar still bound what a large file costs.

**Is the reading any good? (2026-10-12).** Reading every page is not the same as reading it well. A handwritten 78-page lecture
deck was read in full and came back as "Heuard" for "Reward". The OCR reports a confidence per item; the adapter now passes the
per-page mean on (`parser_meta.ocr_page_confidence`, None where OCR read nothing) and the card keeps the positions
(`mean_confidence`, `low_confidence_pages`, `low_ocr_confidence`). **Measured through the real engine: printed pages OCR read
0.957–0.971, handwriting 0.755–0.806**, so the line is **0.85** (`quality.LOW_OCR`; it was 0.6, which handwriting never reached,
and the adapter never supplied the number at all — the check was dead code). A document is flagged when the OCR'd pages average
below the line OR a quarter of them are below it. The same line governs the chunk cue the Assistant sees ("low-confidence OCR" →
"say the figure may be misread", `brainClient.ts`) and the Files chip ("Low-confidence OCR — the text may contain errors"). The
flag is a statement; the FIX for handwriting is the weak-page vision lane (K-038). The box's vision model reads a handwritten
page cleanly in ~6 s (PaddleOCR: "k.tempealure 9q'e IHEN Fever"; vision: "Rule 1: If temperature > 99°C THEN fever"), so
`lib/weakPageVision.ts` renders exactly the pages in `quality.low_confidence_pages` (sidecar `/render`), reads them one at a time
with the vision model, and ADDS the text as page-numbered chunks (`source_lane: qwen9b`, character spans after the last
deterministic one). Nothing is replaced — the deterministic chunks keep their boxes, and a vision chunk takes the page's overall
box from the existing region matching (the model supplies words, never coordinates). A page it cannot read adds nothing; a model
that is down ends the pass at the first failure and never fails the document; `quality.vision_read_pages` lists only pages read
AND under the Brain's chunk cap (5,000 since 2026-11-08; it was 400); the Files chip then reads "Low-confidence OCR pages re-read by the vision model (N pages)".
**Off unless `SHINRAI_WEAK_PAGE_VISION_URL` is set** (an OpenAI-compatible vision endpoint; on the laptop plane
`http://127.0.0.1:8910/v1`); `SHINRAI_WEAK_PAGE_VISION_MAX_PAGES` (120), `…_BUDGET_S` (900), `…_MODEL` (pin; default = what the
endpoint serves). It is deliberately NOT `SHINRAI_QWEN9B_DOC_URL`: that switches on the PixelRAG lane (`pixelragDoc.ts`), which
REPLACES the whole index with its reading — it now refuses a partial one (more pages than `SHINRAI_PIXELRAG_MAX_PAGES`) and exits
before rendering when no vision model or OCR service is there to read. Cost: ~12 s a weak page on the single-slot model plane the
Assistant shares (a 78-page handwritten deck ≈ 23 min end to end: OCR ~8, vision ~15). **Live result:** that deck → all 76 weak pages re-read,
365 chunks, and the Assistant answers from the handwriting with a `supported` citation. Vision chunks are capped at 1500 characters and the
model's own code fence / "# Page N" title are stripped; the Files "Extracted" tab shows the vision reading in place of the garbled OCR of a
re-read page (page order; the index keeps both). **The embedder's real limit:** the box's bge-m3 has a 512-TOKEN physical batch — one chunk
over it is `HTTP 500 "too large to process"` and used to fail the whole document's index (503). GBrain now halves a text the engine calls too
large, embeds the halves and pools them length-weighted (`backends.py`, `EmbedClient._embed_text_adaptive`). A Brain refusal after a parse
sends the row to `failed — retrying automatically` and each retry re-runs OCR AND vision (the vision reading is not cached). Re-reading never helps a low-confidence page by itself (same pixels) —
the vision lane is what changes the reading.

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
| oversize → 413 (the Core BE answers its own 413 `payload_too_large` with the limit) · zip-bomb → 413 | degenerate bbox skipped |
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
whose entry is missing or behind, newest first, 100 per pass, and stops at the first refusal. A pass
that took a full batch is followed by another at once (a backlog drains at the Brain's speed, at most
50 passes a run), and the poller starts it without waiting for it, so indexing never holds a mailbox's
next mail sync. Both sync paths call it after a sync, and the poller calls it every tick, so threads
synced during an outage are indexed when the Brain is back. A thread that has not changed is never indexed again — unless the form
of its text has: `email_brain_index.text_format` records it, and a thread indexed in an older form than
`EMAIL_BRAIN_TEXT_FORMAT` (`db/shinraiDb.ts`) is pending again, after the new mail. Raise that number
whenever the text built for a thread changes. (2026-11-26: a "plain text" part that is really an HTML
page was being read as HTML, but only for mail indexed after that fix; 1,532 of 6,916 threads still
held `<!DOCTYPE html PUBLIC …` and a screen of blank lines as their Brain text, and the Assistant showed
them that way. The column's arrival marked those threads once. At 25 per ~3-minute tick, waited for by
the tick, that was ~3 hours; with the passes above the last 490 took 3 minutes, up to 236 threads a
minute, and the Gmail sync in those minutes ran as usual.) An attachment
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
| Reply in the language of the email answered, not the UI's | share of Japanese characters vs Latin letters (`replyLanguage`); ONE prompt per language (`replyDraftSig(language)` — an English prompt holds no Japanese to imitate), the language named in the request, and the drafter checks the answer's language and asks once more; still wrong → no draft (503), nothing stored |
| Never to an automated mailbox | `isMachineSender(to)` → 422 `automated_sender`; an old stored draft for such a thread is not offered |
| A fact taken from a source carries its `[n]` | `replyDraftSig`; markers are renumbered to the sources actually cited, verified against each cited excerpt (`partial` when a cited figure is not in it) and removed from the compose text |
| A fact nobody wrote down is never guessed | the drafter writes `【要確認：…】` / `[TBD: …]`; the form will not prepare the reply while one is left (`frontend/src/lib/replyDraftView.ts`, pinned to the BE pattern by a test) |
| A requested quantity, price or date is not accepted unless a source confirms it | prompt rule 4 (live 2026-10-07: an early draft answered a quote request with 承知いたしました about the requested delivery date) |
| Every figure is checked | a figure found in neither the thread nor any retrieved source is shown as "No source states these figures" |
| A promise no source states is shown | `unsupportedCommitments()`: a sentence in which the company commits to goods, money, terms, a deadline or an acceptance (send / ship / deliver / refund / waive / extend / offer a discount / guarantee / "we confirm your order" / "we will prepare X by Friday"; 発送・納品・値引き・延長・交換・返金・保証・負担・確保 …いたします, 承ります) with no `[n]` and no placeholder is returned as `unsupported_commitments` and listed in the compose form while it is still in the text. A vocabulary, not a judge, tested on a corpus of 73 commitments and 65 harmless sentences (a batch written before the second round of fixes caught 27/30 and 28/30 clean). Left alone on purpose: promises to communicate ("I will confirm", "we will get back to you"), hedges ("we will try to"), questions / "whether", refusals, and requests of the other side. A promise phrased outside its vocabulary is not caught; it reports, never removes |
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

**A meeting's transcript is a document in Files (2026-11-27).** Before every index (first transcription, catch-up,
speaker rename) `lib/transcriptDocument.ts` writes the SAME row's Markdown original `<id>.md` (beside its TranscriptIR
`<id>.json`): a header (when — the calendar event's start when the meeting was scheduled —, how long, who spoke, the
language) and one paragraph per turn, `**[m:ss] Speaker:** words`, with the names the person gave. The row is renamed
`<meeting> — transcript (<day>).md` (`文字起こし（…）` for Japanese) after its calendar event, else the recording, and
Files lists it in its Transcripts folder (`frontend/src/lib/filesShown.ts`; badge from `meta.brain`). One row: the Brain
copy and its citations are unchanged — a second document would have put every passage in the Brain twice. Rewritten only
when the text changes (`doc_hash`); a transcript set aside for a fuller one gets none. Transcripts from before this got
theirs from the catch-up (`listTranscriptRowsWithoutDocument`), and so does every transcript written under an older
`doc_version` (`TRANSCRIPT_DOC_VERSION`, raised whenever what a document says about its meeting changes) — the Brain copy
of one the Brain holds is indexed again, because its title comes from the same place: `Meeting transcript: <meeting>`,
the meeting as the document names it (it said "recording-1793339589309" beside a document called "meeting test"). A Meet
recording that matched no calendar event is "Google Meet <code>" (`readableMeetingTitle`), not its file name
`meet-<code>-<day>`.

**Next meeting → calendar draft (2026-11-27).** `lib/meetingFollowUp.ts`, Corporate, once per transcript text, transcripts
under a week old: the transcript lines that name a day or a time (± one line) go to the fast model with a printed
two-week calendar; it answers whether a next meeting was AGREED, with a date, a time and the exact words. Code judges:
the quote (its "[0:09] S1:" label taken off; spaces and punctuation ignored) must be in the transcript, a weekday it
names must be the date's, "tomorrow" the day after the meeting, a clock time it names the time, the time in the future
and under 120 days out. What passes is a `calendar_create_event` DRAFT signed by Core (as email suggestions are), named
`<meeting> — follow-up` / `<meeting>（次回）`, nobody invited, notes quoting the transcript, valid until the proposed start
(≥ 1 h, ≤ 14 days), plus a note in the calendar chat; nothing reaches the calendar until it is approved. The outcome is
kept on the row (`follow_up`); a transcript with none (indexed before the look existed, or the fast model was away —
nothing is stored then) is looked at by the transcript catch-up, every 5 min, until it has one or is a week old
(`followUpDue`, `listTranscriptRowsWithoutFollowUp`). Live on the fast model, a database copy, 2 runs × 4 transcripts: "next Tuesday at 3 pm" and
「来週の火曜日の15時」 → Tuesday 1 Dec 15:00 IST; a vague "sometime next week" → nothing; a Friday deadline beside "next
meeting Monday at 10 am" → Monday 10:00. `SHINRAI_MEETING_FOLLOW_UP=0` turns it off.

## The Brain holds what Files calls indexed (2026-11-27)

`lib/brainReconcile.ts`, from the retry sweep (2 min after start, then every 30 min): each `done` document that had
text is asked about (`gbrainClient.documentInBrain`, which — unlike `documentText` — never falls back to the row's own
copy), and one the Brain does not hold is read again from its stored original through the normal reading job, at most 8
a pass. "Cannot tell" (Brain away) stops the pass; a document found is not asked about again for a day; an attachment
taken out as spam is not read back in — its row now says so instead of "done". Found 2026-11-27: 26 of the operator's
documents (résumé, job descriptions, reports — uploads from August, indexed into an earlier deployment's Brain) were in
no index, and Files still previewed their text. After the first pass: 153 of 153 in the Brain. The first pass sent 24 at
once and overloaded the box's OCR (their image pages went to `ocr_pending` and are read again) — hence 8 a pass.

**OCR under load (2026-11-27).** Pages that wait too long behind others on the box's OCR processes make LiteParse's own
request give up (`[ocr] failed for page N: error sending request for url (…/ocr)` in the box's `ingest.log`); the
document is then read without those image pages and `ocr_pending` reads them again later. LiteParse 2.0.7 has no timeout
setting, so the remedy is fewer pages in flight. Separately, the balancer's `/health` no longer reports a busy replica as
down (`ingest/ocr-server/balancer.py`: a replica holding pages, or one that answered a page in the last 120 s, is
`busy`), the replica's `/health` is `async`, and the box bring-up never starts a second copy of a service whose port is
already listening (`ops/shinrai-box-plane-up.sh` `listening`).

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
mailbox. The IMAP *wire protocol* is checked by `BE/tests/email-imap-wire.verify.mjs` (2026-10-10), which runs
the real `imapflow` and the real sync loop against `hoodiecrow-imap`, a strict IMAP4rev1 test server, over implicit
TLS and STARTTLS: bootstrap, an RFC 2047/base64 Japanese message, HTML under `multipart/mixed`, the `UID n:*`
re-delivery rule (confirmed: a real server does return the newest message again), mail delivered over the wire, a
UIDVALIDITY reset, a wrong password, a dead server, and — for IMAP and SMTP — that a server offering no STARTTLS never
receives the password. It needs a dev-only package, so it is not in `npm test`:
`npm i --no-save hoodiecrow-imap && node --experimental-strip-types tests/email-imap-wire.verify.mjs`
(6 mutants red). `tests/unit/imapClientOptions.test.mts` keeps the TLS option itself from regressing in the chain.
Still not covered: a real provider's quirks, a CA-signed certificate chain, OAuth2 login, IDLE push.
**It found a real security bug:** the IMAP client passed `requireTLS: true`, which is nodemailer's option — `imapflow`
ignores it — so a server that did not offer STARTTLS (or a man in the middle stripping the offer) was sent the login in
the clear. The correct option is `doSTARTTLS: true`; a mailbox on port 143 whose server has no STARTTLS now fails to
connect with "Server does not support STARTTLS" instead of authenticating unencrypted.

## After a restart

**Long recordings (2026-10-10).** The transcriber answers only when the whole recording is transcribed, which on
CPU takes minutes. Node's global `fetch` gives up after 300 s without response headers (`HeadersTimeoutError`,
surfaced as "fetch failed") whatever `AbortSignal.timeout` says, so every recording over five minutes of waiting
failed. `lib/asrTranscribe.ts` now sends with `node:http`; the caller's budget (30 min) is the only deadline. A
unit test guards that the client never calls global `fetch`. **Not covered:** a recording that fails on a transport
error was not retried by the sweep (only documents were) — **now it is** (below), and the CPU transcriber now uses half
the cores instead of CTranslate2's default of 4 threads (`SHINRAI_ASR_CPU_THREADS`; a 14 s clip, warm: 63 s → 27 s,
identical text). It is still about twice as slow as real time on CPU. The final transcript decodes with beam 5;
`SHINRAI_ASR_BEAM_SIZE=1` (greedy) is the operator's speed-for-accuracy lever — the default is unchanged because it was
only measured on two synthetic clips (one ran 2× faster with a near-identical transcript, the other no faster), which
says nothing about real meetings. `/health` reports the value in force.

**Recordings are retried (2026-10-10).** A recording — a meeting's or an audio file in Files — whose transcription failed
because the transcriber was down, busy or timed out (a refused or reset connection, a timeout, HTTP 408/425/429/5xx) is
marked `retryable` with a `retry_at`, with the same schedule as documents (5 minutes, doubling to 6 hours, 12 tries;
`lib/jobRetry.ts`). The retry sweep runs the SAME job again from the stored original — a meeting recording with its meeting
id and the language that was asked for — one recording at a time, since the transcriber takes one. A file the transcriber read
and refused (any other 4xx) is final. The Files list shows a waiting recording as "Will retry". Verified by
`BE/tests/recording-retry.smoke.mjs`.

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
