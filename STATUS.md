# STATUS — SHINRAI rebuild · one-glance current state
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · last updated 2026-10-15
> **Read this first on resume.** Deep detail: AGENTS.md §0. Plan: ROADMAP.md.

## Where we are
🟢 **2026-11-24 FACTORY BENT PARTS ARE NO LONGER HARD-CODED AS AN L.** One general builder (`kernel/factory_kernel/sheet_form.py`)
makes any formed section — L, channel/コ, Z, hat, any angle, with bend radius — from legs and bends; the bend look asks which edges
are bent, how tall, which way and at what angle; the plate's holes stay on the web; both 3-D emitters build the real section and
every cut (they used to draw two boxes and return before any hole); the DXF flat pattern unfolds any section with all bend lines and
holes. Checked by compiling seven parts on the box's own CadQuery/OpenSCAD containers: right shape, bounds = printed dimensions,
volume within 0.1%. DEPLOYED to the box and measured before/after on the corpus: everything that was right is still right; the bracket sheet's look over-counted its one flange as a Z (fixed: two flanges need the sheet's words, e.g. Z曲げ); Later the same day: a bar drawn by its cross-section is built as that section — KS-452's 70×66.5 L bar now comes out formed and 2582 mm long (live); its Z bar is still a flat strip. 2026-11-25: the L bar's 7 Ø5 holes are read from its face view and cut where the drawing puts them (live, STEP volume checks out). Later: the Z bar is built as a Z — 70 × 69.7 × 128.2, t3.2, 2582 mm (live; when the model cannot trace the outline, the section is built from the letter Z and the numbers printed around it). Not yet: the Z's 16 holes (two staggered rows), and the joined document's DXF has no flat pattern for the bars. Sweep unchanged elsewhere; kernel 1790/0, vision 1271/0, api 36/0, eval 49/0. Details: AGENTS.md §0. Pushed to branch 2026-11-25. 2026-11-26: the Z's 16 holes are placed too, read from its face view (cropped at full resolution; holes counted from the pixels, positions from the printed chains) — KS-452 now 24 holes, up from 8. The Factory's processing moved to 192.168.30.53 (RTX A5000): 1.75x faster model, all servers as containers (ops/shinrai-box-docker-services.sh); on .53 four corpus drawings first read differently from .206 (7013 and 1823 lost holes); diagnosed the same day: three steps after the model undid correct answers (a rectangle written as a path, a hole cap blind to the printed pitch chain, a layout that deleted read holes) — all fixed, and on .53 7013 and 1823 now pass (12 and 14 holes). Pushed to branch 2026-11-26. Later on 2026-11-26 ("fix these errors"): HT's two plates now keep their own thickness (6 and 4 mm — the join used to give both 6) and its four Ø5 holes sit at the drawn 90 × 56 spacing; KS-452's two flat plates are read from the chains printed around them (new plate_face lane: pixels find the outline and hole marks, the model reads the chains) — 308 × 170 with 7 holes and 308 × 308 with 12, Ø13, t3.2, exactly the sheet (was 290 × 145, no holes, 16 and 25 mm); a garbled chain is no longer read as a gauge; holes laid out on a plate the chains later resized are put back on it. Sweep on .53: 7 of 8 pass (the hand sketch is the gap). Then (pushed as aa4d2430, then more): HT's Ø10 is no longer read as Ø100 (the hole is measured where it is drawn), HT part 1 is built as the channel it is (its flange walls are read from the plan view), and KS-452 has no errors left. Sweep on .53: 7 of 8 pass; still open: the hand sketch (stacked parts, chamfer/notch outlines, undimensioned holes, diagonal slots). Pushed as 881a1c7c. Then: a splitter for parts the sheet numbers one above another cuts the hand sketch's pages correctly, but the cropped parts read worse than the whole page (0 holes instead of 7), so it is off by default. Diagnosed: the crops were not read worse (the model read the plates' sizes better from them); one misread OCR number (`20 | 70` as Ø70) turned part ①'s traced outline into a 70 mm disk, a merge rule that protected only rectangles -- fixed -- and no lane can place the holes the model measures but does not list (the chain lane needs a plain rectangle; ① and ③ have cut corners and text inside). Split stays off. Then ("Yes, build it"): a plate with a chamfer or notch is now read from its drawn outline and the ticks of its printed chains (new plate_outline lane) -- the hand sketch's part 1 comes out exact (notch, chamfer, 3 x 8.2 holes) and part 3 with its chamfer and its 4 dimensioned holes (2 undimensioned ones counted, not placed); hand sketch 7 -> 9 holes, no errors. And a long-standing CAD bug fixed: on every single-part plate with more than one hole, the STEP file cut every hole after the first in the wrong place (CadQuery's workplane kept the last hole's origin) -- the saddle photo's STEP was missing about 2 of its 7 holes; now every solid's volume matches its drawing exactly. Sweep on .53: 7 of 8 pass, unchanged; the hand sketch is still the gap. Committed as ab412170. 2026-11-27: part 3 no longer ships 1 mm (the OCR's `1t p5` -- a garbled R5 -- is no longer a gauge) and part 4's centred M8 tapped hole is placed; part 2 (stepped edge, 3 mm flats) stays flagged for review. The split-on measurement was cut short by another user of the .53 box stopping the Factory's containers at 11:08; restarted on the user's yes and re-run on all 8 drawings: 7 identical, and the hand sketch now reads 4 parts instead of 2 (1 and 3 exact, 4 with its M8, 2 present and flagged for review). The split is now on by default. Committed as 9f28d8b0. Then ("fix the issues"): part 2, the triangle whose foot steps down 1.6 mm twice and whose ends are cut off by 3 mm flats, is now read exactly (90 x 91.6, all 13 corners). The outline reader takes a second look only when its first is refused: it straightens the photo's lean, keeps the small steps, and asks the model for the numbers on each short bracket at a side's end. Parts 1 and 3 are unchanged. Found on the sweep, from the previous round: with the numbered parts read apart (on by default since 9f28d8b0), the hand sketch built no 3-D model at all, because part 5 (a pipe described only in words) said "no geometry" for the whole document; fixed, and the sweep now fails any drawing that builds no solid. Sweep on .53: all 8 drawings ready with a STEP, the hand sketch with 4 parts, no errors, and a solid whose volume matches its parts exactly. Then ("Yes, build it"): part 1's two diagonal cut-outs (1.6 x 20) are placed where the chain printed along them puts their ends, at 45° from the notch corner toward the hole -- exactly the sheet; the solid loses exactly their volume. Sweep on .53: all 8 drawings ready with a STEP, the other seven identical. Still open: the hand-drawn R corners are built square (the note says so). On .53 the folder the Factory was set up from (~/temp_data) was deleted at about 15:38 by another session on the box. Rebuilt on the user's yes (settings read back from the running containers, models and llama.cpp from .206) -- and at 16:35 someone killed and removed all of the Factory's containers on .53, then at 16:45 the rebuild's build and this session's connections. The Factory on .53 is down; the folder, images and job data remain. The Factory on .206 is still up (code from before today). Later, .53 refused our SSH key (taken out of the account), so the Factory moved back to .206 on the user's word: today's code deployed there, our folder made owner-only; suites green except the known repo-layout tests. Sweep on .206: RK, 7131, 7013, 1823 ok; the hand sketch identical to .53; the saddle photo timed out (slow CPU step, as before on .206); HT came back with 4 holes instead of 6, because the model on this GPU listed none of part 1's holes and gave only numbers. Fixed ("fix the HT holes"): the shared centre 90/56 is read as the printed spacing, the follow-up question now asks about the Ø25.4 bore and brings back the 4-5φ group as four holes (checked against the printed count), and a named hole keeps its own size. Checked on .206's model with HT's crop: bore and four holes, count 4, twice. Committed as 0f184ec2 (branch 2026-11-27). Deployed to .206 and re-swept: HT ok (6 holes, exactly as drawn), KS-452 ok again (it had timed out while the box was overloaded), the others unchanged. The saddle photo builds nothing on .206 (three runs): the OCR spends about two minutes on that photo and the PDF reader in ingest gives up waiting, so nothing is read — not this change; on .53 it passed.

🟢 **2026-11-17 (midday) CORPORATE CHECKED END TO END; TWO DEFECTS FIXED.** Everything was already started by the logon task
(16 ports UP). Checked for real: every Corporate route, each page in the browser, live Assistant turns, and one upload → read on
the server → index → cited answer → delete. All working. Two things were not, and are fixed:
**(1) Wrong meeting times in the Assistant.** It was handed UTC and converted in its head: the same meeting came back as "09:30"
on one run and "18:30" on the next (it is 02:30 on Thu 19 Nov). The calendar and mail tools now hand the model times already in
your zone, with the weekday. Live: "Thursday, Nov 19, 02:30–03:15", on three questions and in the Assistant page. Harness
gateway, rebuilt on the server; 41 tests pass, 11/11 mutants red.
**(2) After a VPN drop, the tunnel stayed refused with the VPN back up** (11:49 → 11:53 today; up to about two hours if nothing
touches it): the server kept the dead session, which held one port, and that one refusal took every forward with it. The tunnel
now marks its sessions with this laptop's name and ends its own dead ones before reconnecting. Cutting the live tunnel: back in
8 s. `ops/shinrai-laptop-plane-up.sh`; 25 tests pass here + 1 on the server, 12/12 mutants red.
**Still yours to decide:** the VPN itself drops (three times this morning) and only reconnecting FortiClient fixes that; 43
"failed" files are password-protected PDFs from mail (use Unlock in Files); the Calendar page's "Suggested" card is hard-coded
sample text. Details: AGENTS.md §0. NOT COMMITTED (either repository).

🟢 **2026-11-17 THE ASSISTANT'S MODEL NOW SEES SCANNED PAGES, NOT ONLY THEIR TEXT.** When a question pulls pages of a scanned
document, their pictures reach the model on the harness too (they were dropped before), so it can answer about a chart, a stamp
or handwriting that OCR did not turn into text. Held in memory on the server only while the answer is being written; nothing on
its disk. Checked live with one test scan: before "I would need to view the actual image", after "a red triangle, a blue circle,
three green horizontal bars" (correct). Up to 6 pages a question; one page costs about 840 tokens. Core is unchanged; the change
is in the harness gateway (`SHINRAI-HARNESS/backend/packages/shinrai/gateway`), rebuilt on the server. Gateway tests 37 pass,
19/19 mutants red. Not added: attaching your own picture to a chat message. `docs/HARNESS-RUNTIME.md`. NOT COMMITTED.

🟢 **2026-11-16 (late night) THE ASSISTANT HAS A TRAJECTORY TAB.** Above every conversation: **Chat | Trajectory**. Trajectory
shows what each answer's run did — three lanes (reading, writing, tools) and one row per step (your message, the context given,
each model step, each tool call with its time, drafts, questions, the citation check), plus totals and a search. It works on your
real mail, calendar, files and Brain chats, fills in live, and is stored with each answer so a reload keeps it; answers from
before it existed show their text with "steps were not recorded". Built from the events Core already emits
(`projects/shinrai/shared/trajectory.ts`, one builder for page and Core), so nothing changed in the runtime. Seen live incl. after
a reload; Core 14 + page 8 tests, 30/30 mutants red. This is the direction for harness features from now on: inside the
Assistant, not a separate app. `docs/HARNESS-RUNTIME.md`. NOT COMMITTED.
**The separate Harness page was removed the same night, on request:** no sidebar entry, the old address is a 404, nothing in
`SHINRAI-START.cmd` starts or forwards it (16 ports UP), and its app is stopped on the box. Its files were moved, not deleted, to
the git-ignored `salvage/harness-workspace-2026-11-16/`. The Assistant still runs on the harness gateway (`:8811`), unchanged.

⚪ **REMOVED the same night (see above). 2026-11-16 (night) CORPORATE HAD A "HARNESS" PAGE: THE WHOLE HARNESS WEB APP, IN SHINRAI'S COLOURS.** Sidebar → Harness.
It frames the real harness app, so every panel is there as the harness draws it: conversation, **Trajectory** (lanes + every step),
tool rows and details, statistics bar, to-dos, background jobs, question and approval cards, session list, pickers, Settings. It
runs on the box in a sandbox (no network, read-only disks, homes and the Docker socket hidden, RAM-only home, no key) behind a unix
socket; `SHINRAI-START.cmd` starts and forwards it and the port table shows `3080 harness-web` (17 ports UP). Seen working with the
box model: 4 turns / 23 steps (files, shell, to-dos, a background job, both cards), also inside SHINRAI's page. **Know before
using it:** it has none of your SHINRAI data (mail, calendar, files and Brain stay on the Assistant page); a restart empties it;
no internet inside; pick the **SHINRAI** preset (ISHIZUE needs the harness memory program, which is off). Bring-up tests 23 pass,
15/15 mutants red; page unit 678 pass. `docs/HARNESS-WORKSPACE.md`. NOT COMMITTED.

🟢 **2026-11-15/16 THE CORPORATE ASSISTANT RUNS ON SHINRAI HARNESS (Hermes kept running as the rollback) · `SHINRAI-START.cmd`
STARTS EVERYTHING.** Double-click `SHINRAI-START.cmd` (repo root): the box's model plane and runtimes, the tunnel and the laptop side,
with one table of every port at the end (`status` / `stop` as arguments). The harness gateway
(`SHINRAI-HARNESS/backend/packages/shinrai/gateway`) serves the runtime contract Core already used, so Core's code is unchanged and
the switch is one line in `BE/.env`: `SHINRAI_AGENT_RUNTIME_URL_CORPORATE=http://127.0.0.1:8811` (back to `:8801` = Hermes, then
restart Core). Live through Core's chat route: every Corporate tool (mail, calendar, files, brain, all 8 write drafts, handover,
clarify) plus the approval and clarify cards in the Assistant page. Gateway tests 26 pass, 18/18 mutants red; bring-up tests 22 pass.
Fixed on the way: the model was never told the date ("tomorrow" landed on a wrong day). **Not on this runtime:** web research (no
search service on this box), page images, Education/Factory. **Needs you:** Gmail/Calendar show "Reconnect needed" in the Assistant
side panel. How it runs, what is on and off and why, updating the code, rollback: `docs/HARNESS-RUNTIME.md`. NOT COMMITTED.
**2026-11-16 — the harness's context meter is in the Assistant page:** a ring by the send button (how full the model's 32,768-token
window is; amber from 70 %, red from 90 %) with a details panel, and a token line under each answer; the numbers are stored with the
turn, so they survive a reload. Gateway → Core (`run_finished`, sanitised) → page; Hermes products show nothing. Gateway 26 pass,
Core unit 2,859 pass, page suite 0 failures; 37 mutants red in total; seen live incl. after a reload. A one-line question already
uses 35–41 % of the window. Not ported: the harness panels whose features are off (todo, goals, subagents, model picker, attachments).

🟠 **2026-10-15 "POOR EXTRACTION" IN CORPORATE FILES — FOUR REAL DEFECTS FOUND BY LOOKING AT THE LIVE FILES VIEW, ALL FIXED TEST-FIRST;
LIVE-VERIFIED ON `Unit-1_RL.pdf` AND `tpc_brochure.pdf`.** The user reported poor OCR extraction in Corporate. The stack was restarted
(laptop logon task) and the Files view opened as the user sees it. What was actually wrong (none of it was the OCR engine):
(1) **The Extracted tab showed the garbled OCR of a page the vision model had already re-read** — `Unit-1_RL.pdf`'s header said "re-read by the
vision model (76 pages)" while the tab opened on "LeARNInG Ru... branh ML that fous… Heuard Rl" for 109k characters. The tab is served by GBrain
`/document/text` (`NsStore.chunks_for_document`), which joined every chunk by char span; the vision chunks' spans start after the last OCR chunk, so
the readable text sat after all the garbage. 10-12's `chunksForExtract` only fed the stored fallback, which the route uses only when GBrain is empty.
Now `chunks_for_document` shows the vision reading in place of the OCR chunks of a re-read page and orders by page (index untouched).
**Live: the tab opens "# REINFORCEMENT LEARNING - RL is branch of ML that focuses on how agents can learn…"** (K-040).
(2) **A document flagged "Low-confidence OCR on pages 10, 15" could not be fixed** — `tpc_brochure.pdf` was read before the vision lane existed; `canReread()`
hid Read again for any low-confidence reading. `GET /agent/files` now returns `weak_page_vision`; Read again is offered for weak pages the vision model has not
read, only when the lane is on (K-041). **Live: Read again → 99 chunks, `vision_read_pages [10, 15]`; page 10 now reads "CSE: AI&ML 73%, Software Engineering
23%…" per chart (OCR had scrambled which chart a percentage belonged to).** (3) **Legacy `.doc/.ppt/.xls/.rtf/.odt` were an opaque `500` on a host without LibreOffice**
and still offered "Read again": the sidecar now answers 415 naming the missing converter and the way out (EN+JA); the Files view says it and offers no Read again
(K-042). (4) **Vision chunks repeated the chunker's overlap tail** (`content` kept, `primary_content` dropped) so the Extracted view showed text twice and spans overshot;
the lane now keeps the chunk's own text. Also: the stored-extract fallback listed table rows twice (K-043).
**MEASURED, NOT BUGS (so nobody re-chases them):** OOXML completeness over every DOCX/PPTX/XLSX in the corpus is 98.3–100% (misses are master-slide boilerplate);
synthetic scans with known text — English 97–99% across skew ±7°, blur, ⅓ resolution, heavy noise, low contrast, dark gradient; Japanese 93–97% (clean loses only 、。 and
swaps one line's reading order), but Japanese ⅓-resolution 82% and heavy noise 63%. **Upscaling small images before OCR was tested and makes it WORSE (JA low-res 82% → 74–75%): do not add it.**
Icon-font glyphs (FontAwesome in a LaTeX résumé) leave `\x83`/`ï`/`§` in the text — left alone (`scrub_nul` has 36 callers).
**LATER SAME DAY:** (5) native text dropped when OCR runs — the brochure's website URL came back as `.du.ac.in/` (K-044); (6) overprinted/"fake bold" PDFs read as "Pllaacceemmeenntt" and doubled e-mail addresses (K-045); both found by diffing the PDF's text layer against the index; brochure text-layer recall now 99.95%. The vision lane stays on **Qwen** (Gemma 26B on the box's CPU was tested end to end: equal accuracy, ~100-250 s a page, invents image links — see K-040..; `SHINRAI_WEAK_PAGE_VISION_PAGE_TIMEOUT_S` added; `ops/shinrai-box-plane-up.sh --with-genius-cpu` now carries `-b/-ub 4096`, without which a page image aborts Gemma).
**AND:** (7) legacy `.xls` is now read natively (xlrd, K-046); (8) **numbers in spreadsheets and PowerPoint charts were rounded to six digits** (`1275000` → `1.275e+06`) — fixed for xlsx/xls/pptx (K-047); (9) icon-font control codes stripped (K-048). Ingest: 861 pass (+1 known Windows ODL drill). Still open: `.doc/.ppt/.rtf/.odt` need LibreOffice; icons on ordinary letters (`ï`); heavy-noise/low-resolution Japanese; unreadable poster fine print; a stray "B"/"P" beside a re-merged overprinted title.
**ENGLISH, 2026-10-16 (user: English only, maximum accuracy with and without OCR):** controlled known-text corpus, 16 files, scored word by word through the live sidecar. **Without OCR (born-digital PDF 1/2-column, DOCX, PPTX, XLSX, CSV, TXT, MD, HTML): 100% recall** (HTML went 99.4 → 100: the chunker cut "Section" in half, K-050). **With OCR:** English scans 99.2-99.6%, mixed text+scan PDF 100%, photo 86%, noisy low-res scan 85%, small-text screenshot 88% (K-049: fusion of the two OCR engines in the OCR server — deployed to the box, backups `*.bak-20261016`). Also K-051 (uncached formulas), K-052 (IMAP thread actions). Ingest: 910 pass (+1 known Windows ODL drill). Still imperfect: `INVOICE` read as `INV0|CE`, commas lost in some prices (`$4250.00`), compound words glued under heavy noise (`pumpunits`). Japanese deliberately left alone.
**GATES (earlier):** ingest 815 pass (+1 known Windows ODL drill) · GBrain 697 pass (+1 known Windows mode-700 test) · BE unit 2381+ pass, reread + weak-page-vision smokes green,
typecheck clean · FE unit 560 pass, typecheck + `next build`. The FE here runs `next start` (a production build): FE changes need `npx next build` and a restart.
**NOT COMMITTED.** To load: restart GBrain, Core BE, ingest (logon task relaunches them: stop the listener, wait ≤90 s) and rebuild/restart the FE.

🔴 **2026-10-12 DOCUMENTS WERE READ INCOMPLETELY — PAGES DROPPED SILENTLY, TEXT INSIDE PICTURES NEVER INDEXED, A 22 MB DECK REFUSED
OUTRIGHT, AND GARBLED HANDWRITING PASSED OFF AS A READING. ALL FOUND AND FIXED, PROVEN LIVE ON THE TPC BROCHURE AND A HANDWRITTEN
DECK.** The user reported the TPC brochure "poorly extracted" and OCR "still not extracting everything". Measured, not assumed
(a completeness probe: text layer + full-page OCR compared word by word with what reached the index): 93.3% of the visible words
arrived, the rest were all inside pictures. Root causes, each fixed test-first and mutation-proven:
(1) **OCR flood** — LiteParse sent OCR requests with `num_workers` = cores−1 to an OCR server that reads one page at a time; the
requests that waited past the timeout were DROPPED WITHOUT AN ERROR (pages 11, 12, 15 came back as a title). Now OCR concurrency
is explicit (`SHINRAI_INGEST_OCR_WORKERS`, 2) and a page still almost empty is read again alone (a bounded rescue pass).
(2) **A page that is a picture was never read** — LiteParse OCRs a page only when its OWN text is sparse, so a certificate, poster,
banner or chart image on an otherwise normal page was invisible. New picture pass (`adapters/image_text.py`): each embedded image
is cropped at 600 dpi, read through the same OCR lane, junk dropped by a reliability gate, what the text layer already says
deduplicated, boxes returned in PAGE points so a citation highlights the picture. (3) **The "sparse pages" alarm was a character
count** — one-page documents were flagged, real gaps were not; an unread page is now a blank page or a picture page nobody OCR-read.
(4) **Office files** — native parsers now read PPTX (groups, charts, SmartArt, speaker notes), DOCX (text boxes, headers/footers,
footnotes, content controls) and XLSX (comments, chart titles) plus the pictures inside all three. (5) **A document read while OCR
was unreachable** was stored as done and never retried: now `ocr_pending`, retried by the sweep (12 tries, backoff), and the Files
view has **Read again** (`POST /agent/files/:id/reread`, same row, claimed before it runs). (6) **Long OCR died at 300 s** (undici's
header timeout): `postLongForm` (node:http), 20-minute parser budget (`SHINRAI_INGEST_TIMEOUT_MS`).
**Found while verifying live, same day:** (7) `Unit-1_RL.pdf`, a 22 MB / 78-page lecture deck, was refused outright —
`ingest 413` — because the cap was hardcoded and DISAGREED between layers (BE 25 MB, sidecar 20 MB), and a file over the BE's own
limit came back as a bare `500 internal_error` (the global handler turned body-parser's 413 into a 500). Now one setting,
`SHINRAI_INGEST_MAX_UPLOAD_MB` (default 100), read when used by both (`BE/src/lib/uploadLimit.ts`, `guards.max_upload_bytes`);
`lib/bodyErrors.ts` answers body-parser's client errors as client errors (413 `payload_too_large` + the limit, 400, 415); the
Files view says "larger than the 100 MB upload limit" (EN/JA); a FAILED document with its original stored shows "Could not be
read" and **Read again**. (8) That deck is HANDWRITTEN notes, and PaddleOCR returns garbage for handwriting ("Heuard" for
"Reward") — yet its card said a plain "OCR". The low-confidence safeguard was dead code: the adapter never passed the OCR's
per-item confidence on, so the card had nothing to read, and its 0.6 line was never reachable anyway. **Measured through the real
engine: printed pages OCR read 0.957–0.971, handwriting 0.755–0.806**, so the line is now **0.85**; the adapter reports a mean
per page and the number of items behind it, the card weighs pages by that evidence (a 3-item cover page cannot outvote a
38-item page), flags a document when the OCR'd pages average below the line or weak pages hold a quarter of the items, and
names the weak pages. The same line drives the chunk cue the Assistant sees ("low-confidence OCR" → say the figure may be
misread) and the Files chip; **Read again is no longer offered for a low-confidence reading** (the same pixels give the same
text) — only for unread pages, OCR-offline and failed documents.
**LIVE EVIDENCE (real routes, real box OCR):** TPC brochure, Read again: 66 → 94 chunks, 33,138 → 45,364 characters, `sparse_pages`
gone (pages 11, 12 read), picture text indexed on pages 1, 2, 4, 8, 16, 17, 18, 19, 22; visible-word recall 93.3% → 95.3%; the
Assistant answered "Paper Id on the Certificate of Participation" = **1571179093** with a `supported` citation to page 16 — text
that exists only inside an image. Nine other flagged documents re-read: every flag cleared. `Unit-1_RL.pdf`: refused → read in
full (64 chunks, 39,568 characters, no unread pages, 462 s), now honestly flagged (mean confidence 0.79, 64+ weak pages). An
over-limit upload to the live BE: `413 payload_too_large … the file exceeds the 100 MB upload limit`, no row created. The brochure
is flagged on a few pages (page 10, a dense chart page read at a mean 0.775 from 85 items, is most of it) and the chip says which.
The brochure now takes ~5 min (was ~70 s with three pages silently lost).
**GATES:** ingest 796 pass (+1 known Windows-only ODL timeout drill; 5 `test_ocr_engine_eviction` tests need `numpy` —
`uv run --with numpy pytest`) · BE 2356 unit + every smoke, 0 failures · FE unit, typecheck, build. 13+ new mutants red on the
size cap, error handler, confidence plumbing and weighting (one restore failed on a transient Windows lock and the hash check
caught it).
**HANDWRITING (K-038) — BUILT LATER THE SAME DAY AND VERIFIED LIVE.** The box's
vision model reads a handwritten page cleanly in ~6 s (PaddleOCR: "k.tempealure 9q'e IHEN Fever"; vision: "Rule 1: If temperature >
99°C THEN fever"). New `BE/src/lib/weakPageVision.ts`, wired into the document job (`withWeakPageVision`, async AND sync paths):
the pages in `quality.low_confidence_pages` are rendered, read by the vision model one at a time, and their text is ADDED —
page-numbered chunks marked `source_lane: qwen9b`, character spans after the last deterministic one — while every deterministic
chunk and its box stays. A page the model cannot read adds nothing; a model that is down stops the pass at the first failure and
never fails the document; `quality.vision_read_pages` records only what was read AND fits under the 400-chunk index cap; the Files
chip then says "Low-confidence OCR pages re-read by the vision model (N pages)" (a statement, not a warning) and names any weak
page the model did not reach. **OFF unless `SHINRAI_WEAK_PAGE_VISION_URL` is set** — a separate switch from
`SHINRAI_QWEN9B_DOC_URL`, which turns on the replacing PixelRAG lane; limits `SHINRAI_WEAK_PAGE_VISION_MAX_PAGES` (120) and
`…_BUDGET_S` (900). It is now set in this laptop's git-ignored `BE/.env` (→ `http://127.0.0.1:8910/v1`, the tunnel to the box's
Qwen3.5-9B-vision) and documented in `.env.example`. The sidecar now lists EVERY weak page (cap 1000, was 64 — a 78-page deck
lost 14). **Two defects in the existing PixelRAG lane closed on the way:** it read only the first 20 pages and the caller then
REPLACED the whole index with them (a 25-page document silently lost pages 21+ and every box) — it now refuses a partial reading;
and with no vision model and no OCR service answering it rendered 20 pages for nothing (why a finished PDF sat on "Embedding"
for a minute) — it now exits before rendering. Tests written first: 12 unit (fake sidecar + fake model), a 5-case smoke
(`weak-page-vision.smoke.mjs`, in the chain: off by default · weak pages added with every deterministic chunk and box kept ·
printed pages never sent · model down never fails the document · Read again goes through the same lane), 5 for the PixelRAG
fixes, 9 FE; **7 mutants red** (down-model keeps going · image not sent · spans overlap · vision REPLACES · off switch ignored ·
partial reading allowed · no early exit). **LIVE (VPN back): `Unit-1_RL.pdf`, 78 handwritten pages — all 76 weak pages re-read, done, 365 chunks (64 OCR + 301 vision), the Files chip reads
"Low-confidence OCR pages re-read by the vision model (76 pages)", and the Assistant answered "what are Rule 1 and Rule 2 … and what problems
are listed?" from the handwriting with a `supported` citation to page 5** (this morning that text was "Heuard" for "Reward"). About 23 min
for that deck (OCR ~8, vision ~15).
**THE FIRST LIVE RUN FAILED, AND THE FAKES COULD NOT HAVE SHOWN WHY.** The vision pass read 76/76 pages, then GBrain's `/index` answered 503 and the
whole document went `failed`. The embedder on the model box (llama.cpp, bge-m3) has a **512-token physical batch**: an encoder must fit its whole
input in one batch, so any single text over ~512 tokens is refused (`HTTP 500 "input (3002 tokens) is too large to process …"`). GBrain windowed
long text at 6000 characters on the assumption of an 8192-token engine (the H200); a character count can never be safe for every script at 512
tokens (CJK is ~1 token a character). Fixed in two layers, tests first: **GBrain now honours the engine's own refusal** — a text it calls "too
large" is halved and each half embedded, recursively, then pooled length-weighted back into one vector (a text that fits still costs one call;
any OTHER failure still fails and is not retried); and **the lane caps its chunks at 1500 characters**. 9 + 7 new tests, 5 mutants red (a survivor
exposed an unweighted-pooling test that used equal halves). Also found: the Files "Extracted" tab stores only the first 100,000 characters, and
the vision text sat AFTER the garbled OCR — the readable text was what got cut off. For a re-read page the extract now shows the vision reading
(page order); the index keeps both. The model's own ```` ```markdown ```` fence and "# Page N" title are stripped. These last two apply from the
next read of a document, not retroactively. **Cost to remember:** a Brain refusal after a 23-minute parse sends the row to `failed — retrying
automatically`, and every retry re-runs OCR AND vision from scratch; the extra reading is not cached.
It costs ~12 s a weak page on the single-slot model plane the Assistant shares. Other limits: low-resolution embedded images (the poster's fine print is unreadable
at the source); OCR joins some tokens ("133Students47%"); letter-spaced text layers ("A c a d emi c") unchanged; legacy
`.doc/.ppt/.xls` need LibreOffice (absent); uploads through the public domain are also capped by Cloudflare (~100 MB); when the
VPN drops, the host-CPU OCR fallback takes minutes per page and the document waits as `ocr_pending`. Docs:
`docs/pipelines/ingest.md` ("Is everything read?", "How large a file may be", "Is the reading any good?"). **NOT COMMITTED.**

🔴 **2026-10-11 (later) THE EXAM "ANSWERABLE FROM THE SOURCE?" CHECK ONLY READ THE FIRST 16,000 CHARACTERS, SO IT ACCUSED TEACHERS
OF QUESTIONS THAT WERE IN THEIR SOURCE.** `examAnswerability.ts` clipped the source at 16,000 characters; a question drawn from
anything after that came back "not derivable" and was flagged to the teacher as "the source alone may not be enough" — a false
alarm on every long chapter (the audit that found the minutes cut also found this one: a named cap on model input that drops the
rest). The source is now read in overlapping windows (≤16,000 characters, 1,000 overlap, cut at line ends, at most 8 windows ≈
128k characters), the same question set per window, and the results are merged: derivable in ANY window → derivable (the keyed
letter wins if any window chose it, else the commonest letter is the disagreement); "not inferable" ONLY when every window
answered and none could derive it; a window that failed or skipped a row is not evidence either way; no window answering → no
verdict (never a clean bill). Over one window it is exactly the old behaviour. A source beyond the budget is reported
(`source_partial`, `source_windows`, `source_covered_chars`) and the approval view says "only its first part was checked"
(EN/JA). Test-first (`tests/unit/examAnswerabilityWindows.test.mts`, 19 tests incl. evidence at start/middle/end of an 80k
source); **11 mutants red** (one survivor on the first pass — a keyed-letter test that passed by alphabetical luck — fixed).
**LIVE** with the real model: a 75,000-character source, evidence for three questions at the start, middle and end, one
question the source cannot answer → q1–q3 verified, only q4 flagged `not_inferable`, 5 model calls, 17 s (the old clip would
have reached only the first piece of evidence). FE rebuilt and restarted (the approval banner; typecheck + 533 unit pass).
Also audited the other named caps on model input in the BE (email triage/actions bodies at 4,000 characters, reply drafting's
newest 6 messages, Brain transcript index 400×1,500 characters): intentional bounds on a summary or a reply, not records.

🔴 **2026-10-11 THE MINUTES OF ANY MEETING PAST ~22 MINUTES SILENTLY LACKED ITS ENDING; THEY NOW COVER THE WHOLE MEETING.**
`generateMeetingMinutes` cut the formatted transcript at 20,000 characters and sent only that — about 22 minutes of English
speech, a bit under an hour of Japanese — so for any longer meeting the "canonical record" was written without its last part,
which is where decisions and action items are, and nothing said so. (The earlier 14-second clip whose minutes lacked a
"15 November" date was nowhere near the cap — that was the writing pass, not this.) A transcript that
fits 20,000 characters is minuted exactly as before. A longer one is read in parts of ≤16,000 characters cut BETWEEN speaker
turns (`planMinutesParts`); each part gets a notes pass (`MEETING_MINUTES_NOTES_SIG`: decisions, action items, facts copied
exactly, topics); the notes are merged in rounds if they do not fit one call (at least two at a time, so every round shrinks the
list; a note bigger than half a call still merges); the minutes are written from the merged notes. A part the model cannot
read, or answers with nothing, makes the `[TBD]` review draft that NAMES the part — never minutes with a quiet hole. Meeting
notes typed during the call go to the final pass only. Written test-first (`tests/unit/meetingMinutesLong.test.mts`, 13 tests),
**9 mutants red** (one survivor on the first pass exposed a missing case — notes bigger than half a call — now a test).
**LIVE** with the real model on the box: a synthetic 54,000-character meeting (the old code would have sent 20,000) with six
planted facts from the first minute, the middle and the last turn: first run lost one (an early action item the notes HAD —
the writing pass favoured the late parts), the final-pass input now states plainly that early action items and dated
decisions count as much as late ones, and **two further runs kept all six**, in 52–56 s. **Cost:** time grows with length; a
very long meeting behind a proxy with a ~100 s response limit (Cloudflare on the public domain) can be cut off — the local and
LAN paths have no such limit; an async job would be the fix and is not built. Docs: `docs/pipelines/meetings*.md`.

🔴 **2026-10-10 (late night) THE IMAP CLIENT SENT THE LOGIN IN THE CLEAR WHEN THE SERVER OFFERED NO STARTTLS — FOUND BY FINALLY
TESTING THE WIRE, FIXED.** `lib/imap/imapClient.ts` passed `requireTLS: true` with the comment "never plaintext auth". That is
nodemailer's option; **`imapflow` has no such option and ignores it**, and its default for `secure: false` is opportunistic
STARTTLS ("may expose the connection to a downgrade attack", its own docs). So a mailbox whose server did not offer STARTTLS — or
a man in the middle that stripped the offer — got `AUTHENTICATE PLAIN` over an unencrypted socket. Nobody could see it because the
only IMAP test used a stand-in for `imapflow`. `BE/tests/email-imap-wire.verify.mjs` runs the REAL `imapflow` and the REAL sync loop
against `hoodiecrow-imap` (a strict IMAP4rev1 test server by imapflow's own maintainers) over implicit TLS and STARTTLS; written
first, it failed on the old code ("an authentication command was sent in the clear"), then the fix: **`doSTARTTLS: true`**
(`imapClientOptions()`, exported and pinned by `tests/unit/imapClientOptions.test.mts`, which IS in the chain). Also checked on the
wire and green: bootstrap of a Japanese RFC 2047 + base64 message, HTML under `multipart/mixed`, **`UID n:*` on a quiet mailbox
(a real server DOES re-send the newest message, so the guard is needed — until now an assumption)**, mail delivered by a second
client, a UIDVALIDITY reset, a wrong password (fails fast), a dead server, and **SMTP**: nodemailer's `requireTLS` is real, and a
server offering no STARTTLS receives neither the password nor the message. 6 mutants red. It needs a dev-only package, so it is not
in `npm test`: `npm i --no-save hoodiecrow-imap && node --experimental-strip-types tests/email-imap-wire.verify.mjs`.
**Consequence for an operator:** a mailbox on port 143 whose server has no STARTTLS now fails to connect with "Server does not
support STARTTLS" instead of authenticating unencrypted (use implicit TLS, 993). **Still not verified:** a real provider (Gmail /
Exchange quirks), a CA-signed chain, OAuth2 login, IDLE. **The `test:sync` flake did not reproduce** in 60 runs (30 sequential,
30 under 10-way concurrency) — left as unexplained, not declared fixed.

🟢 **2026-10-10 (night) THE PROMISE DETECTOR HAD CAUGHT 3 OF 24 REAL COMMITMENTS; IT NOW CATCHES THEM — AND TWO OTHER LEFTOVERS.**
(1) **The promise flag of the entry below was nearly blind.** It knew nine verbs and had been tested on the three sentences it was
written from. Run against a corpus of commitments a customer reply really makes, it caught 3 of 24 English and 1 of 14 Japanese
("We will waive the late fee", "We confirm your order", "We guarantee delivery within three days", 値引きさせていただきます,
無償で交換いたします, ご注文を承ります … all missed); the Japanese follow-up exemption was dead code (`!(A && !B)` with `B` always
true). Rewritten (`unsupportedCommitments` in `lib/google/replyDraft.ts`): the writer or its own people + a modal + a verb list
(commit-always verbs, deadline-only verbs, "provide" unless it is an update), a verb after "and" ("review it and ship it
tomorrow" — the FIRST verb decides), passive forms ("terms will be extended"), present-tense acceptances ("we agree to the revised
price"), Japanese nouns + endings with a gap that may not hold a request of the other side (ご用意いただけますようお願いいたします
was flagged as a promise). Left alone on purpose: promises to communicate, hedges, questions/"whether", refusals, a calendar
invitation. **Measured honestly:** a second batch of 60 sentences, written after the first tuning and run BEFORE any fix,
caught 27/30 commitments with 28/30 harmless sentences clean; its five failures are now in the corpus (73 commitments, 65
harmless in `tests/unit/replyDraft.test.mts`, plus a "sourced / placeholder never flagged" sweep over all of them). 28 mutants,
all red (the first run found a REAL bug: the optional prefix was greedy, so "send the contract and arrange a call" was judged by
"arrange"; lazy now). Worst case on a 60k-character run-on sentence: 19 ms. LIVE: a forced redraft of the Carter thread flags
"Once the delivery schedule is confirmed, we will send the updated invoice"; the Japanese draft ("確認でき次第改めてご連絡いたします")
is clean. Still a vocabulary: a promise phrased outside it is not caught, and nothing is removed.
(2) **`BE/tests/platform-ingest-gbrain.smoke.mjs` was failing 5/5 since the 2026-07-13 auth boundary** (hand-made `{sub, tid, prd}`
tokens are refused 401) and was not in the `npm test` chain, so it rotted silently. It now mints product-scoped ops tokens
(`sub` = tenant), passes 5/5, and runs in the chain (`test:platform-ingest`). (3) **`SHINRAI_ASR_BEAM_SIZE`** (default 5, i.e.
unchanged) is the operator's speed-for-accuracy lever for the final transcript, reported by `/health`; measured on two SYNTHETIC
clips only — beam 1 ran 2× faster with a near-identical transcript on one and no faster on the other — so the default stays until
someone checks it on real meeting audio. ASR pytest 34 pass (+5). **Core BE restarted twice** (new code live; the first relaunch
failed because `bash.exe` on PATH is WSL's — use `D:\Program Files\Git\usr\bin\bash.exe` for a detached relaunch).
**Honestly still open:** a real mailbox (the IMAP wire protocol has since been checked — see the entry above); the CPU transcriber is ~2× slower than real time at
beam 5; the Factory docker services (:8420–8422) are down because Docker is not started — the operator's setting, unchanged.

🟢 **2026-10-10 (later) THE THREE ITEMS I HAD LEFT OPEN ARE CLOSED.** (1) **A recording that met an unavailable transcriber is no
longer lost.** Files audio and meeting recordings used to fail for good on any error; now a transport error (refused, reset,
timeout) or a 408/425/429/5xx marks the row `retryable` with a `retry_at` (5 min doubling to 6 h, 12 tries — the document
rules, shared in `lib/jobRetry.ts`), and the retry sweep runs the SAME job again from the stored original, keeping the meeting id
and the language that was asked for, one recording at a time; a file the transcriber read and refused (4xx) stays final. Proven:
`tests/recording-retry.smoke.mjs` (9 checks, real routes + real sweep + a transcriber that fails on command) and LIVE — transcriber
stopped, a clip uploaded, the row said `connect ECONNREFUSED 127.0.0.1:8211; retrying automatically`, the transcriber restarted, and
the real sweep finished it (see the result below). (2) **The transcriber is 2.4× faster**: it never set `cpu_threads`, so
CTranslate2 used its default of 4 on a 16-thread machine; it now uses half the cores (min 4, `SHINRAI_ASR_CPU_THREADS`
overrides, GPU keeps the library default). Same 14 s clip, warm: **63 s → 27 s, identical text and speakers**; still ~2× slower
than real time on CPU, so an hour-long meeting takes about two hours. (3) **A firm promise no source states is now FLAGGED, not left
to the model's good behaviour**: a sentence promising to send/ship/deliver/invoice/refund/arrange (English or Japanese) with no
citation and no placeholder comes back as `unsupported_commitments`, and the compose form lists the ones still in the text ("No
source states these promises — make sure you can keep them"). Narrow on purpose ("I will confirm", "we will get back to you" are
not flagged) and a keyword heuristic, not a judge: a promise phrased outside its verb list is not caught, and nothing is removed — the
human decides. 14 new mutants red (2 survivors on the first pass: dead code removed, a missing meeting dropped-connection check added).
**Honestly still open:** a real mailbox; the engine itself is slow on CPU; and a promise or claim the heuristics do not name.

🟢 **2026-10-10 A WALK-THROUGH OF THE LIVE APP FOUND SIX REAL DEFECTS; ALL FIXED AND CHECKED LIVE, THE BOX BACK.** Not a feature day:
every item below was seen failing in the running app, then fixed test-first.
🔴 **1. Every recording that took the transcriber more than 5 minutes failed with "fetch failed".** Node's `fetch` abandons a
request whose response headers have not arrived after 300 s (`HeadersTimeoutError`) whatever `AbortSignal.timeout` says, and the
transcriber answers only when the whole recording is done, so on CPU every real meeting died. `lib/asrTranscribe.ts` now sends
with `node:http` (no such limit; the caller's budget is the only deadline). **Proven by hand, side by side:** a server holding its
answer 310 s — old transport `FAILED after 301s … HeadersTimeoutError`, new `HTTP 200 after 310s`. Live: a Files audio clip that
had failed transcribed, was stored and indexed, and the Assistant answered from it. Not in the suite (5 minutes): the suite has 7
transport tests plus a guard that the client never calls global `fetch`. **Still open:** a recording that fails on a transport
error is not retried by the sweep (only documents are); and the CPU transcriber ran ~10× slower than real time on this clip, so
an hour-long meeting takes hours — that is the ASR engine, not this fix.
🔴 **2. English emails were answered in Japanese.** The one reply prompt held 敬語 openings and 【要確認】 placeholders next to
"write it in English", and the 9B model followed the examples (2 of 2 English threads, live). Now one prompt PER LANGUAGE
(`replyDraftSig(language)` in `prompts.ts`: only its own openings, placeholders and a worked example), the language is also named in
the request, and the drafter CHECKS what came back and asks once more if it is in the wrong language; still wrong → no draft (503),
nothing stored. 🔴 **3. The drafter made commitments no source states** ("will be delivered in one batch", an invoice date).
Prompt rule 4 now forbids committing the company to a quantity, price, date, delivery arrangement or term the other party asked about
unless a source states it, with an example that answers with `[TBD: …]` instead. Live: the Carter reply now says what the sources
state and puts `[TBD: delivery schedule and batch arrangement]` for the rest. **Not eliminated:** a soft "we will send the updated
invoice once confirmed" still slips through; the guard against such sentences is the human reading the draft ("check every line"),
and a model auditor would need an eval before it is trusted (reflexion measured net-negative here).
🔴 **4. A reply was drafted to a no-reply mailbox** (an airline itinerary). `draft-reply` now answers 422 `automated_sender` and an
old stored draft for such a thread is not offered. **5. The figure check flagged list numbers ("1.", "2)") and the month in 11月28日**
as unverified; both are ignored (the day is still checked). 🔴 **6. The Assistant listed every retrieved document as a "Source"** — a
question about one meeting showed a CV and a research paper. The row now shows the sources the answer CITES (`[n]` markers; one parser
shared with the inline chips, `lib/citations/citedRefs.ts`, pinned to the BE verifier by a test), and a source of synced mail is
labelled "Email" instead of "Page 1".
🆕 Smaller, live-verified: the cited email excerpt no longer starts with the internal `[Email thread_id: …]` stamp; an EXPIRED
approval says "This draft expired — approvals are short-lived on purpose" instead of "could not be verified" (it read like
tampering; approvals expire after 15 minutes by design, a signed token — not changed); the three agent runtimes were all down for a
day because their launcher REFUSED to start while the GPU tunnel was down at that moment and nothing re-runs it — it now waits
20 s and starts anyway with a warning (`SHINRAI_HERMES_REQUIRE_GENIUS=1` keeps the refusal; `ops/tests/laptop-hermes-genius-wait.test.mjs`,
real script in a temp tree).
✅ **Live checks (box up):** the Assistant answered from an email (Kestrel), a meeting recording (Orion) and a Files audio clip
(Helios), each with ONE verified source chip ("Email", "Transcript · 0:00 · S1"), the audio citation opening the transcript and a
player; English drafts in English, Japanese in Japanese; automated sender refused. **Tests:** BE unit 2284 pass / 0 fail, full
`npm test` (see below), FE unit 532 pass / 0 fail, FE + BE typecheck clean; **11 new BE mutants red** (+ the 30 earlier).
**The frontend now runs `next start` on a fresh build** (rebuilt twice today; `ops/shinrai-laptop-plane-up.sh` picks `next start`
whenever `.next/BUILD_ID` exists, so a source edit needs `next build` + a restart to show — stop the FE BEFORE building).
Test debris from this session's UI checks (a pending reply I prepared) was rejected; nothing was sent.

🟠 **2026-10-07 THE EMAIL READER DRAFTS REPLIES FROM THE BRAIN; TRANSCRIPTS SURVIVE A BRAIN OUTAGE; A BUG HAD CAPPED EVERY BRAIN
SEARCH AT 5 s. Live-verified until the GPU box went away again (~11:05, the laptop slept; SSH still times out at 16:00).**
✅ **Live (synthetic mailbox `e2e-demo@shinrai.test`, real Assistant, real Brain):** the Assistant answered from an email body
and from four attachments (DOCX, Japanese PDF contract, TIFF fax, XLSX) with `[n]` citations verified `supported`. Then, in the
browser: the Japanese quote request (見積依頼) now sits in **Needs Reply** (it was FYI), the header reads "1 awaiting your reply",
the reader shows **"AI reply draft ready · grounded on 2 source(s)"** (written in the background), and **Review AI draft** opens
the compose form with the draft, its sources (price list, `Supported`/`Open`) and the placeholder guard (submit disabled while
【氏名】 is unfilled). A forced redraft cited the price list (4,250 JPY) and no longer accepted the requested delivery date.
🆕 **Reply drafting** (`lib/google/replyDraft.ts`, `POST|GET /agent/inbox/threads/:id/draft-reply`, FE `ComposeModal`,
`ConversationPane`): thread + Brain retrieval (own thread excluded) → genius, in the email's language, `[n]` per sourced fact,
`【要確認：…】`/`[TBD: …]` instead of guesses, never accepting a requested qty/price/date; citations renumbered and verified,
every figure checked against thread + sources. Background: ≤ 1 draft per poller tick for a Needs Reply thread
(`SHINRAI_AUTO_REPLY_DRAFTS=0` off), waits for attachments still being read, keeps nothing written while the Brain is down.
🔴 **Found and fixed, each live-observed:** (1) **`BE/.env` was loaded after every module had read its settings**, so
`SHINRAI_BRAIN_SEARCH_TIMEOUT_MS` never applied and every grounded search — the Assistant's too — gave up at 5 s; a cold Japanese
search ran past it and a draft lost its sources. `.env` is now loaded by `server.ts`'s first import (`src/loadLocalEnv.ts`),
the timeouts are read when used, and **`BE/.env` now says 30000 (was 180000, which had never applied; backup in the session
scratchpad)**; a failed search is reported apart from "nothing found". (2) **IMAP mailboxes had no "me"**: Waiting On never fired,
the action extractor returned nothing, `/inbox/triage` answered 502 (`lib/google/mailbox.ts`). (3) **Japanese keigo requests were
not asks** (お願いいたします, いただけますでしょうか, ？; the inbox kept a private, drifted copy of the ask vocabulary — it now
imports `actions/extract.ts`'s). (4) **Triage ran only after a successful sync.** (5) The reader opened a thread the list did not
contain; the dead **Schedule** button is gone; manual Reply prefilled `Name <addr>`, which the email field rejects.
🆕 **Transcripts → Brain** (`lib/transcriptBrainIndex.ts`): rows carry `meta.brain`; refused indexes retry (5 min → 6 h), a
catch-up runs 30 s after start and every 5 min, renaming speakers re-indexes with the names (a rename during an index is not
lost), Files audio keeps its whole transcript as a blob and is no longer `done` before it is indexed, citations are titled after
the recording. **Live:** `orion-review.wav` (two TTS voices) uploaded during the outage → diarized, `brain: pending`, retries
logged "the Brain refused, retrying later". Assistant citations of a transcript now read "Transcript · 0:04 · Speaker" and open the
recording at that moment (audio) or Meetings.
✅ **Tests:** full BE `npm test` green (typecheck; unit 2275 pass / 0 fail / 3 todo; every smoke, two new:
`reply-draft.smoke.mjs` 13 checks, `transcript-brain.smoke.mjs` 8); FE unit 524 pass / 0 fail; BE + FE typecheck clean.
**34 mutants red** (30 BE, 4 FE) on scratch copies — two survivors on the first pass exposed a weak test and a wrong rule (a few
kana made an English email get a Japanese reply), both fixed. One pre-existing timing flake: `meeting_captions` "sourceSpeaker…"
failed once under CPU load, 5/5 alone.
🔴 **NOT verified (needs the box):** the transcript landing in the Brain and the Assistant citing it; a redraft after the final
prompt change (the "Draft again" click hit the outage — the form showed its error and kept the old draft); a real mailbox.
**Left as found:** the fake IMAP account (`imap.e2e-demo.invalid`, fails every sync) and an **expired** reply approval still shown
with "Approve & Send" — both test debris from 2026-10-06, the operator's call to remove.

🟠 **2026-10-06 (evening) EMAIL AND FILES NOW REACH THE BRAIN EVEN WHEN THE GPU BOX IS AWAY; DIARIZATION IS ON; THE ASSISTANT'S
CITATIONS ARE NOT RE-VERIFIED (THE BOX WAS UNREACHABLE).** The box (`192.168.30.206`) went unreachable at ~17:25 (SSH times out;
the VPN, most likely). That took down genius, embed, rerank, OCR and the fast lane, and exposed how the pipeline behaved without
them. Measured live, before the fixes: **every PDF and image failed for good with 422** ("OCR could not process this document's
pages"), born-digital PDFs included. A DOCX parsed, failed to index, and was **marked `done` with nothing in the Brain**. An
email thread synced during the outage would never be indexed until its next message.
✅ **Fixed, each test-first and mutation-proven on scratch copies:**
- **Email threads are indexed by a catch-up, not once.** `email_brain_index` records the version of each thread the Brain holds.
  `catchUpEmailBrainIndex()` indexes whatever is missing or behind, newest first, 25 per pass, and stops at the first refusal.
  Both sync paths and every poller tick call it. This also fixes "no backfill after the kill switch". The tests found two real
  bugs on the way: a run in flight dropped later requests (threads synced after the first waited 3 min), and Gmail's metadata-only
  rows were marked "nothing to index" and hidden for good. (`tests/email-brain-catchup.smoke.mjs`.)
- **A document that met a down service is retried**, not failed or falsely `done`. The parser unreachable, 502/503/504, or the
  Brain refusing the index gives `failed` + `retryable` + `retry_at`. A sweep every 5 min reruns it from the stored original; the
  wait doubles to 6 h and it gives up after 12 tries (~2 days). A real 4xx is final and now carries the parser's own reason.
  (`tests/document-retry.smoke.mjs`.)
- **The parser reads PDFs while OCR is away.** An unreachable OCR server makes it read the text layer without OCR. A scan or image
  without one is a retryable 503, while an OCR server that answered and refused a page stays 422. GIFs now go through the image
  lane (they 500'd on Windows without ImageMagick), and a multi-page TIFF fax is read page by page instead of page 1 only.
  (`ingest/tests/test_ocr_outage.py`.)
- **Every attachment is read.** Up to 20 per message (was 5), TIFF/GIF/BMP, small screenshots (image floor 8 KB; Outlook's
  `image001.png` signature pictures still skipped under 30 KB). A forwarded message attached as `.eml` becomes a document with
  its sender, date and body, and on IMAP its own attachments are read too. Before this, all of those were silently dropped.
- **Diarization is installed and attributes per word.** The two models are staged (sherpa-onnx releases, 6.0 + 39.6 MB) and the
  `[diarize]` extra installed; a two-voice clip now shows two speakers. Two flaws it exposed are fixed: a Whisper segment
  spanning a turn change is cut at the change, using word timestamps, and speakers are numbered by appearance (it said S1/S3).
  The clustering threshold (0.5) splits one synthetic voice in two (0.8 merges correctly) and is left for real recordings.
- **`GET /meetings/:id/transcript` answers with the recording's transcript.** Two handlers shared the path and the live-caption
  one hid it. It is one handler now, with `source`, plus a guard test that no method + path is ever registered twice (scanned:
  329 routes, no other duplicate).
- **IMAP connect refuses names that resolve to loopback/link-local** (it checked IP literals only, and returns the connection
  error, so `localhost` let a user probe internal ports). `SHINRAI_MAIL_ALLOW_LOOPBACK=1` exists for local test servers.
- **Files UI:** a file waiting for a retry shows **"Will retry" / 再試行待ち** with the reason on hover, not "Failed". It counts
  under Processing. And the upload banner no longer announces a failed upload as a success; it shows the reason. Seen in the
  browser on three real uploads made during the outage (both Files views typecheck; FE unit 513 pass).
🟠 **Self-inflicted, fixed the same minute:** a `next build` started against the running FE (`next dev`, same `.next`)
clobbered the dev server: `/login` 500'd 21:31–21:37 until the partial build output was removed and the FE restarted. The FE
runs `next dev` here (no `BUILD_ID`) and serves source edits directly; do not build into its `.next` while it runs.
🔴 **Found while installing:** `uv sync` against the RUNNING ASR on Windows uninstalled packages it meant to upgrade, failed on a
loaded `.pyd`, and left the venv half-removed (`ctranslate2` without `__init__.py`; starlette, pydantic and three more gone); the
next start failed. Repaired with `uv pip install` (all 36 packages verified against their RECORDs). Use `uv pip install` for
additions to a live venv.
✅ **Live (box still down):** Core and the ingest parser restarted detached with the new code. Three real uploads through Core's
API ended as designed: the PDF was read from its text layer and the DOCX parsed, both then "Brain unavailable, retrying
automatically", and the PNG scan got "parser unavailable (503), retrying automatically". Meetings API, live: `GET .../transcript`
404 before an upload, then the diarized recording transcript (`source: recording`); speaker renames persist (both of Zira's split
labels renamed to one name); minutes with the genius away return a clearly marked fallback draft ("review before approval").
Full BE `npm test` green (unit 2221 / 0 fail / 3 todo; every smoke, five of them new), ingest pytest 671 pass (the 1 failure and 5
errors are environmental and untouched: numpy missing for the OCR-server suite, a POSIX shell stub), ASR pytest 23 pass.
🔴 **NOT verified: the Assistant answering from email and citing it, the email AI features (overview, summary, reply drafts),
minutes generation.** All need the GPU box. No real mailbox is connected either; the email paths are proven against fakes and
the real parsers.

🟢 **2026-10-06 A REBOOT NO LONGER STRANDS ANYTHING: THE STACK COMES BACK, AND SO DO THE UPLOADS THAT WERE IN FLIGHT.**
**The first real reboot (14:51) ran the logon task for real, and it failed in a way no stub run had shown.** Docker Desktop
does not start at sign-in on this laptop (its own setting, deliberately left alone). The wrapper waited 5 min for an engine
nobody was starting; then the one command's `docker compose up` blocked for 26 min on the dead engine, and the FE, started
AFTER the docker stack, never came up. At 30 min the wrapper gave up after ONE attempt ("killing it would take the healthy
services it started down with it"): plane INCOMPLETE, 7 ports DOWN, Corporate unusable for about 40 minutes. Fixed in
`ops/shinrai-laptop-plane-up.sh` and `ops/shinrai-boot.ps1`: the FE starts BEFORE the Factory stack; the Factory stack is
skipped with a `[FAIL]` unless `timeout 20 docker info` answers; the wrapper waits for Docker only when a Docker Desktop
process is actually starting (`-Install -StartDocker` makes the task launch it — opt-in, the operator's choice); an attempt
that overruns is stopped and retried (MEASURED: the servers an attempt starts are not its descendants, `( nohup … & )`, so
stopping the attempt's tree leaves them running; a CreationDate guard keeps a reused pid out of the tree); once the box is
up, retries use `--no-remote`; the log keeps full tails for the first and last attempt only.
`ops/tests/bringup-automation.test.mjs` 17/17 (new test 16, 8 mutants red on a scratch copy of `ops/`).
**The same reboot left a meeting recording `transcribing` for good.** Parsing and transcription are in-memory jobs: a
restart ends the job, not the status. New `BE/src/lib/interruptedJobs.ts`, run from `server.ts` 5 s after start: every file
row still `processing` / `parsing` / `embedding` / `transcribing` that was created BEFORE this process started is run again
from its stored original, through the same job an upload gets (documents into the ingest queue, recordings one at a time).
A later row is left alone (its job is running). No stored original → `failed` with the reason. Already resumed twice →
`failed`: a crash loop must end, so the count is written before the job can crash anything, and the document job restates
it every time it rewrites the row. Rows on the wrong plane are never picked up. Each lane first waits ≤ 15 min for its
first service's `/health` (at logon Core can be up before them). Meeting uploads now record `asr_language`, so a resume
asks for the same language. Off switch `SHINRAI_RESUME_INTERRUPTED=0`; local-first rows are not covered.
**Found while planning the live check: a busy transcriber failed recordings outright.** The ASR admits one transcription
on CPU, holds a newcomer 10 s, then answers 503 "capacity reached — retry shortly", and the BE never retried. So a
recording uploaded while another was transcribing failed, and after a Core-only restart (the transcriber still finishing
the dead process's request) every resumed recording would have failed too. New `BE/src/lib/asrTranscribe.ts`: the two
background jobs (meeting recordings, Files audio) retry a 503 every 5 s for up to 20 min; live captions and dictation
still fail fast.
✅ **Verified:** `BE/tests/interrupted-jobs.smoke.mjs` (13 checks; the real jobs against a fake parser, Brain and
transcriber; in the `npm test` chain) and `BE/tests/unit/interruptedJobs.test.mts` (8); **16 mutants red** on a scratch
copy of the BE (the real tree never written); full `npm test` chain green (typecheck; unit 2215 pass / 0 fail / 3 todo;
every smoke). **LIVE:** Core restarted through the logon task (`-RunNow`: plane COMPLETE, verify ALL GOOD, ~2 min) and
logged `[resume] no interrupted jobs`. Then a meeting recording was uploaded and Core killed 2 s later, mid-transcription.
The restarted Core logged `[resume] 1 interrupted job(s): … 1 recording(s) again` and `[asr] transcriber busy (503);
retrying` (the dead process's request), and the recording finished 97 s later (`resume_count: 1`, transcript written).
**That is also the first Meetings run completed end to end** (upload → transcript → minutes): minutes in 3.7 s with the
clip's facts (12-month renewal, ¥4,250, Sato sends the signed contract to legal on Monday) but without its "15 November"
renewal date; one speaker only (`dia=unavailable`: the diarization models are not staged). Probe rows deleted by exact id:
0 left, nothing in progress in the live database, the Brain holds no text for the transcript id.
🔴 **Found, not fixed:** `BE/tests/platform-ingest-gbrain.smoke.mjs` fails 5/5 with 401 "token session is stale or
invalid". It mints `{sub, tid, prd}` tokens that the 2026-07-13 auth boundary rejects, and it is not in the `npm test`
chain, so it rotted silently. **Still the operator's call:** `-StartDocker`; an off-machine backup target; downloading
the diarization models; the shadowed `GET /meetings/:id/transcript` route (the live-captions handler wins; no FE caller).
🟢 **2026-10-05 (later) THE IMAP LOOP NOW HAS A REAL TEST, AND IT FOUND AND FIXED SIX DEFECTS IN HOW MAIL REACHES THE BRAIN.**
The IMAP sync loop had no test at all. `BE/tests/email-ingest-imap.smoke.mjs` (`npm run test:email-ingest-imap`, in the
umbrella chain) runs the REAL `syncImapInboxOnce` and the REAL `mailparser` against an in-memory mailbox standing in for
`imapflow` (`tests/_imapflow-stub.mjs`, wired by a resolve hook; it models RFC 3501's "`n:*` always matches the highest
UID"), with a fake Brain that enforces GBrain's replace-on-reindex and document-id rules (read from
`shinrai_gbrain/guards.py` and `nsstore.py`). Written BEFORE the fixes: 7 of 12 checks failed on the first run.
Confirmed and fixed: (1) **a thread's Brain entry held only the message synced last** — GBrain replaces everything under
a document id and the IMAP hook indexed one message per call, so a reply erased the message it answered; each touched
thread is now indexed once, after the loop, with every message the store holds. (2) **the newest message was re-parsed,
re-stored and re-indexed on EVERY tick with no new mail** (the log said "delta 1 messages" forever) — a cursor guard.
(3) **a subject-derived thread id over 256 characters, or with a control character, was refused by the Brain and the
thread silently never indexed** — such ids are hashed (`email-thread-h-<sha1>`; that citation then has no Inbox link).
(4) **after a `UIDVALIDITY` reset `last_uid` kept the OLD high-water mark**, so new mail with lower UIDs would have been
skipped until the counter caught up. (5) **an HTML body wrapped in `multipart/mixed` or `multipart/related` (HTML plus an
attachment) leaves `mailparser`'s `text` undefined — stored as an EMPTY body**: nothing for the snippet, triage or the
Brain (confirmed on mailparser 3.9.10; only a top-level text/html gets derived text). (6) a thread over 40 chunks dropped
its NEWEST messages; it now keeps the newest. Also **Gmail's HTML-only mail leaked raw markup** (`<html><head><style>…`)
into `body_text`: the inbox snippet, the triage prompts and the Brain. New `lib/htmlText.ts` (+9 tests).
🔴 **Found: background sync was OFF on this machine.** `BE/.env` had `SHINRAI_SYNC_ENABLED=0` (the code defaults it off;
Compose and `.env.example` default it on), and Gmail has no connect-time sync, so a connected Gmail mailbox would never
have been ingested. Set to 1, Core BE restarted (`[sync] enabled — interval ~180s`, login probe 401, a real Assistant
turn works); inert until a mailbox is connected — no accounts or inbox rows exist here.
📋 **Known limits, now written in `docs/pipelines/ingest.md`:** Gmail's first sync fetches full bodies for the newest 5 of
25 listed threads and the first IMAP sync the newest 40 messages, with no backfill; disconnecting a mailbox deletes
credentials only (synced mail stays in the inbox store and the Brain); mail synced while `SHINRAI_EMAIL_INGEST=0` is not
indexed later.
✅ **Verified:** 14 new mutants (all caught; the earlier 13 too), files restored byte-identical; BE unit suite 2207 pass /
0 fail / 3 todo (+19 tests); all ten neighbouring smokes pass; BE and FE typecheck 0 errors; FE unit 513 pass / 0 fail /
19 skipped. 🔴 **Still NOT verified:** a REAL mailbox; the IMAP WIRE protocol (TLS/STARTTLS/LOGIN is imapflow's, stubbed);
the email-citation anchor rendered in a browser.

🟢 **2026-10-05 THE EMAIL HOOKS ARE NOW TESTED END TO END (against loopback fakes), AND THE FAST LANE IS CONFIRMED LIVE.**
`BE/tests/email-ingest.smoke.mjs` (`npm run test:email-ingest`, in the umbrella `test` chain after `test:sync`) drives the
REAL `syncInboxOnce` → `getThread` → `upsertThreadDetail` → hooks → `getAttachmentBytes` → ingest job against fake
Google / Brain / ingest-sidecar servers on loopback. 8 checks: bodies indexed under stable ids with every chunk stamped
`[Email thread_id: …]`; a document downloaded ONCE and run sidecar → Brain → `done` with its real bytes; a signature
logo and an unsupported type never downloaded (the type gate runs BEFORE the download); a re-synced thread updates in
place and downloads/ingests nothing again; Education gets nothing; `SHINRAI_EMAIL_INGEST=0` stops both lanes and lifting
it brings them back; a dead Brain and a failing download never break sync and the next sync retries (no poisoned
dedupe); the IMAP attachment function skips inline/related/small-image parts and ingests once. **13 mutations proven
red**, files restored byte-identical. Also: `ingest*Attachments` now return before importing the ingest route when there
is no attachment (it was a cold, heavy import on every sync of plain mail). **FE:** the citation → Inbox link logic is
now a pure helper (`frontend/src/lib/emailCitation.ts`) with 7 unit tests (6 mutants red), including a contract check
that the FE prefix is the one the BE actually writes — a renamed prefix would otherwise leave every email citation
pointing at "no such file" with nothing failing. FE typecheck 0 errors; FE unit suite 512 pass / 0 fail / 19 skipped;
BE typecheck 0 errors and BE unit suite 2188 pass / 0 fail / 3 todo; the neighbouring inbox/triage/thread-context smokes pass.
**Fast lane (`:8004`, Gemma 4 E4B) verified live:** one Assistant turn = exactly one request on the E4B (the conductor's
per-turn plan), counted from the box's own log before and after.
🔴 **Still NOT verified:** no REAL mailbox (the fake mirrors the documented Gmail API, it is not Gmail); the IMAP *wire
protocol* (imapflow's TLS/LOGIN/FETCH) has never run against a server — the loop itself now runs under test, see the
entry above; the "Open email thread" anchor was never LOOKED AT in a browser (its logic is tested, its rendering is not). 🟠 **One unexplained flake:** `test:sync` failed once with a bare
`fetch failed` on "expired cursor → full resync" and then passed 34 of 34 further runs (hooks on and off) — I could not
reproduce it, so I am not attributing it to the hooks or clearing them. 🔑 **Mutation-testing lesson:** mutating source in
place on Windows can hit a transient file lock (`UNKNOWN: open`) on the RESTORE write — it left `sync.ts` mutated once.
Restore with retries and a hash check from a pristine copy, never a bare `finally`.

🟢 **2026-10-04 THE LOGON TASK NOW RUNS THE ONE COMMAND — a reboot restores the whole stack, and two silent failures behind it are fixed.**
`ops/shinrai-boot.ps1` is now a thin wrapper around `ops/shinrai-laptop-plane-up.sh`: wait for Docker → run it **until the
plane is complete** (the VPN is rarely up at logon and the command is idempotent) → `ops/shinrai-verify.ps1` →
`ops/shinrai-backup-data.ps1`, everything logged to `~/.shinrai/stack/boot.log`. Installed with
`ops/shinrai-autostart.ps1 -Install -ModelHost saveenas@192.168.30.206` (the box is saved to `~/.shinrai/model-host`; a
logon task has no command line to carry it). Shared helpers in `ops/shinrai-common.ps1`.
🔴 **FOUND: the old task had been "Running" for four hours doing nothing.** It ran the bring-up as
`& powershell ... | ForEach-Object {...}`; the servers it starts inherit the stdout pipe, so PowerShell waited for an EOF
that only comes when the last server dies. Verification and the data backup behind it never ran: **the newest backup
archive was 2026-08-30**, and the blob store has no second copy. Reproduced, then fixed: output goes to files and we
wait on the launcher process only (never a pipeline, never `Start-Process -Wait`). First backup since then taken
2026-10-04 16:25 (229 file rows, 142 blobs, archive read back OK). The stuck wrapper was stopped by PID; the stack it had
started was not disturbed (the four listener pids I checked were unchanged).
🔑 **Measured, not assumed:** (1) a process started inside a scheduled task SURVIVES the task finishing — the task goes
back to `Ready` with the children alive; (2) `Start-Process -PassThru` leaves `ExitCode` empty on Windows PowerShell 5.1
unless `.Handle` is read first; (3) `"$var:"` inside a double-quoted string is a parse error on 5.1 only (`${var}:`) —
pwsh 7 accepts it, the 5.1 parser caught it; (4) `/auth/login` answers 400 before it touches the database unless
`x-shinrai-product` is sent, so a database probe needs the header (healthy path = 401, broken module = 500).
🛡 **Reboot-path hardening in the one command:** `tunnel_loop_alive` trusted any live pid in `tunnel.pid`, but that file
outlives a reboot and Windows reuses pids; a stale number naming an unrelated process made the script wait for a loop
that did not exist and never start the tunnel (retrying cannot fix that). It now checks the process's command line
(`/proc/<pid>/cmdline` must be our `tunnel.sh`).
✅ **VERIFIED:** a real scheduled-task run with ASR and the FE killed first — docker ready → one command exit 0, plane
complete → verify ALL GOOD → backup OK → task `Ready`, result 0, 95 s; the ASR/FE it restarted were still serving
afterwards. The retry loop and the timeout path were tested against a stub plane script in an isolated profile (two
failures → retry → success; a hung attempt is reported at the timeout and the wrapper exits 1 instead of hanging).
Five new regression tests in `ops/tests/bringup-automation.test.mjs` (16/16); 14 mutations proven red — one survived and
exposed a weak assertion (the loop bound also appears in an inner `if`), now anchored to the `while`.
🔴 **NOT verified:** an actual cold reboot (not done to a machine in use) and the VPN-down-at-logon path end to end — only
the wrapper's retry logic, against a stub. **OPEN, the operator's call:** the backup is local only. The H200 copy it
used to make is retired, and where an off-machine copy of personal documents should go has not been decided.

🟢 **2026-10-04 EMAIL IS CONNECTED TO THE ASSISTANT AND THE BRAIN — verified live with synthetic mail; no real mailbox yet.**
Email and RAG were completely disconnected (`brain.ts` / `ingest.ts` had zero mail references). Now synced mail is
indexed automatically, so the Assistant can answer from it and cite it. **Bodies:** each thread → GBrain as
`email-thread-<id>` (`source_kind: "email"`, stable id so a new reply updates in place). **Attachments:** each
document goes through the SAME pipeline as a Files upload via the new `ingestDocumentBytes()` (`routes/ingest.ts`),
deduped by `att_<sha1(msg|name|size)>`, ≤ 5 per message, inline parts and images < 30 KB skipped, type gate BEFORE any
Gmail download (a download is 5 quota units). Hooked into the Gmail poller (`sync.ts`) and IMAP (`imapClient.ts`),
fire-and-forget + fail-soft. **Corporate only**, kill switch `SHINRAI_EMAIL_INGEST=0`; Factory has its own intake.
**VERIFIED LIVE** (real GBrain, real Assistant, BE API): a synthetic thread ranked #1 and the Assistant answered
"4,250 yen … renews 15 November [1]" with the verifier marking `[1]` **supported**; a synthetic attachment ran
`processing → done` (3 chunks) and the Assistant answered from it with a verified citation; the inline logo was
skipped and a second call deduped. **Reply drafting:** `email_send_reply_draft` already existed, but the model could
not see a `thread_id` (it lived only in the document id) and asked questions instead of drafting — every chunk is now
stamped `[Email thread_id: … | Subject: …]`, after which the Assistant minted a correct grounded reply (right
recipient, `Re:` subject, thread id, source-language body) held **pending** — nothing sent. UI: an email citation now
shows "Open email thread" (→ `/<product>/email?thread=<id>`) instead of trying to load a file that is not there.
🔴 **NOT verified, say so plainly:** no mailbox is connected here (Google OAuth unset, IMAP unset), so nothing has run
against REAL Gmail or a real IMAP server. *(Superseded in part on 2026-10-05 — see the entry at the top: the Gmail hook
path, including `getAttachmentBytes()`, now runs under a loopback test.)* Typecheck: BE 0 errors, FE 0 errors.
🔑 **After a reboot only part of the stack returned** (the logon task delegated to the old H200-era
`ops/shinrai-stack-up.ps1`; the one command brought everything back cleanly). **Fixed the same day — see the entry
above:** the logon task now runs the one command.
🧹 My cleanup deleted `probe-corporate-1787404653`, an old chat I did not create (filter was too broad); it looks like
an automated smoke-test chat. All my own test data (draft rejected, attachment, email doc, chats) is removed.

🟠 **2026-10-03 DOCUMENTATION AUDIT + SERVER CONFIRMED — `saveenas@192.168.30.206`; Corporate bring-up started, blocked on a dropped tunnel.**
This entry was overdue: `STATUS.md` had said "last updated 2026-09-15" for **281 unmerged commits'
worth of work** — this branch (`feat/spark-role-bind-sku-packs`) is the real mainline (education,
auth, meetings, Spark role-binding) and has never been merged to `main`, which is far behind. Not
re-litigated here; flagging it so the gap is visible to whoever reads this next.
🔑 **The model-plane host is reconfirmed: `saveenas@192.168.30.206`** (Linux, 20 cores, 188 GB RAM,
RTX 2060 SUPER 8 GB + RTX 3060 12 GB — SSH direct, no VPN tunnel-dance to *reach* it, though the box
sits behind the same VPN as everything else for the *tunnel* back to this laptop). The H200
(`192.168.2.69`) was independently re-tested today and is **still** `Permission denied
(publickey,password)` — the September expiry has not been reversed.
🔴 **Found — several top-level bring-up docs still pointed at the expired H200 / the old WS
(`shristyverse-win`) and had not been touched since before the September pivot**: `ops/SHINRAI-
ONE-COMMAND.md` and `ops/SHINRAI-STACK-UP.md` (both last edited 2026-08-27, explicitly said "do not
start Spark on the laptop" / "the product WS is never used" — backwards for over a month) · `docs/
RUNBOOK-STARTUP.md` (2026-08-19, assumes repo path `D:\shinrai` — the actual path is `D:\Ansh Gupta\
downloads\SHINRAI`) · `docs/getting-started/development-setup.md` and `docs/deployment/gpu.md` (both
assume the 48 GB-class WS/H200 genius profile). All five now carry a dated banner pointing at the
current saveenas-based one-command bring-up; the deep historical H200 procedure is kept below a
"retired" line in each rather than deleted, in case the account is ever restored. **Not touched**:
the much larger `docs/architecture/*`, `docs/superpowers/*` design-history corpus (SIL arb docs, Spark
architecture reviews) — those are point-in-time decision records, not live-state docs, and a full
sweep of them is still owed if wanted.
🔑 **The docs' `SHINRAI_ALLOW_DEV_LOGIN` bypass does not exist in the BE source at all** — grepped
`projects/shinrai/BE/src` for `ALLOW_DEV_LOGIN` / `dev-login`, zero matches, despite three docs still
describing it and the local `.env` still setting the (now dead) flag. The only real login path is
`/auth/login` with `product` in the body, against the operator-bootstrap principal.
🔴 **The local dev DB had no usable login.** `demo-user-0001` (`user@shinrai.shristyverse.com` — the
identity every doc says is retired) was `password_disabled=0` (**enabled**) and the real
`operator-867…` (`me@local.test`) was `password_disabled=1` (**disabled**) — the opposite of the
documented posture, on a DB file that has just sat there since early August. Did not log in as the
demo identity (that would validate a hole the project's own invariants say should not exist).
Instead provisioned a fresh one the documented way: generated `~/.shinrai/operator-bootstrap-
password` and set `SHINRAI_OPERATOR_BOOTSTRAP_EMAIL=operator@shinrai.local` +
`SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE=...` in `projects/shinrai/BE/.env` so Core provisions a
clean operator principal on next boot.
🟠 **Ran the full bring-up** (`SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-laptop-
plane-up.sh`). **Box side fully succeeded** — `box-plane.log` shows `SHINRAI_BOX_PLANE_UP_DONE` with
vlm/embed/rerank/ocr/ingest all UP and warmed (GPU1 3060 at 7.5 GB — Qwen3.5-9B-vision resident as
the "genius" role; GPU0 2060S holds embed+rerank) — independently re-verified live over a second SSH
session mid-run. **Locally**: gbrain `:8210`, ingest `:8209`, asr `:8211`, core-be `:3001`, core-fe
`:3137`, and the Factory docker stack (`:8420/:8421/:8422`) all came up clean. **The SSH tunnel back
to the laptop dropped partway through** — `tunnel.log` shows repeated `ssh: connect to host
192.168.30.206 port 22: Connection timed out`, and a direct SSH retest from the laptop failed the
same way minutes later, pointing at a VPN drop on this machine rather than anything wrong with the
box (consistent with the prior recorded FortiClient flakiness on this path). That took `:8910`
genius / `:8220` embed / `:8221` rerank DOWN locally, which cascaded into all three hermes runtimes
(`:8801`/`:8802`/`:8805`) failing their health check and the Factory container's wiring check failing
for `FACTORY_QWEN9B_VL_URL`/`QA_URL`/`DESIGNER_URL`/`CONDUCTOR_URL`. The self-healing tunnel loop
(`~/.shinrai/pids/tunnel.pid`) is still running and retrying on its own — it does not need a manual
restart once the VPN is back, but the hermes runtimes do (they failed at start time and will not
retry themselves).
🟢 **Resolved, same session.** VPN came back; the self-healing tunnel loop reconnected on its own
(no restart needed). Re-ran `bash ops/shinrai-laptop-plane-up.sh --no-remote` — all 15 ports went
UP, full Factory wiring check green, `SHINRAI_LAPTOP_PLANE_UP_DONE`.
🔴 **Found a second, unrelated, more serious bug while verifying login: Core BE's database was
completely broken.** `better-sqlite3`'s native addon was built for `NODE_MODULE_VERSION 127` (Node
22) but the active Node on this machine had drifted to **v24.21.0** (`NODE_MODULE_VERSION 137`) —
every DB-touching call (including login) threw `ERR_DLOPEN_FAILED` → `internal_error`. This was
**not** a tunnel/VPN symptom; it would have blocked Corporate even with the model plane fully up, and
predates this session (nothing here changed the Node install). `projects/shinrai/.nvmrc` already pins **`22`** — it was just not being honored; `nvm`'s active
version on this machine had drifted to v24.21.0 regardless. `nvm list` showed 22.14.0 already
installed — `nvm use 22.14.0` + `npm rebuild better-sqlite3` (fetched a matching prebuild, no Visual
Studio Build Tools needed) + restart Core BE fixed it cleanly. **Worth a standing habit, not a code
fix** (the `.nvmrc` already says the right thing): run `nvm use` from `projects/shinrai` before
starting BE/FE by hand, since nothing in `ops/shinrai-laptop-plane-up.sh` calls `nvm use` itself — a
future `nvm` default bump will silently break the DB again the same way.
🟢 **Corporate verified live in a real browser session, not just health checks:** logged in as
`operator@shinrai.local` → Home dashboard renders (tasks, weather, greeting) → **Assistant**: sent
"say hello and confirm you are working", got a real grounded reply ("Hello! I am working.", 1 memory
used, thought for 25 s) — proves Core → Hermes → genius (Qwen3.5-9B on the saveenas box) end to end →
**Email**: inbox-at-a-glance renders with demo triage data, correctly shows "Not connected" (no real
mailbox OAuth configured in this dev environment — expected) → **Calendar**: correctly fail-softs
with "Google OAuth is not configured on this server" + setup instructions, not an error page →
**Files**: Knowledge Base shows 30 indexed documents / 624 chunks / 93 % search coverage / search
health "Good" — GBrain + ingest genuinely working. No unexplained console errors on any of these
pages (the three 500/502s seen in the browser's accumulated console log were stale, from before the
DB fix — confirmed via network tab that every live request on each page returns 200/204).
**NEXT:** nothing blocking — Corporate is live and working on `saveenas@192.168.30.206` +
this laptop. Optional follow-ups: wire a real Gmail/Calendar OAuth client if live mail/calendar data
is wanted · decide whether to pin this workspace to Node 22 (`.nvmrc`) so this doesn't regress again
· the broader `docs/architecture/*` and `docs/superpowers/*` corpus is still unaudited if a fuller
documentation sweep is wanted.

🟠 **2026-09-15 SHAPE FAMILY FROM THE LANE THAT CAN SEE — drafted, recorded, OFF (K-037).**
`classify_part_family(ocr_text)` decides plate / disk / shaft / bend from OCR STRINGS and never looks at the drawing,
on text that arrives as `ł3.2` when the JA engine transliterates a gauge. Pipeline A branches on it — a shaft is a
REVOLVE, a plate an EXTRUDE — so a wrong family builds the wrong KIND of solid. `page_triage` now carries a `shape`
field on the call it already makes (free), asked in the vocabulary of what is DRAWN. The disagreement is written to
`source_pages.family_disagreement` on every run; `FACTORY_FAMILY_FROM_VISION` is **off** (`fill` / `on` available).
🔑 The line: **vision for what something IS, deterministic code for where it is and whether it is right** — a model
bbox scored IoU≈0 against known positions on this stack, so the ink lane keeps coordinates.

🟢 **2026-09-15 A CHILD PART KEEPS ITS OWN TRACE.** Children ran with `NullRecorder()` — right at first (a child
writes the same `StageId`s into the same `{job}/trace/trace.json`, so the parent's recorder would let the last child
overwrite the document's trace), but it left a multi-part job with **no stage trace for any of its parts**, and every
multi-part drawing in the corpus sits at the bottom. All three holes found in that branch were dug out of source one
at a time because nothing was recorded. Now `{job}/children/page-01/trace/`, named with the id `GET /parts` shows.
Fail-soft: tracing off stays off; no job dir or an unusable directory returns `NullRecorder()`.
🔑 **The left branch is not missing pipeline steps** — a child is a real recursion, so 7–14 run inside each one.
What it was missing is everything AFTER: a join returns straight out of `_verify_joined_document`, reaching neither
the Mechanical Review repair nor `finalize_verified`, and the API repair is on the OPERATOR-EDIT path. So until today
a fresh multi-part job had **no repair available at all**.

🟠 **2026-09-15 THE MODEL COUNTED THE PARTS; NOW IT IS WRITTEN DOWN (and acted on by nobody).** The crop happens
BEFORE the vision model reads the part — deliberate and measured (uncropped, part ②'s `4-φ9` leaks into part ①) — but
that makes a wrong split unrecoverable: after the crop the model never sees the whole sheet again. `page_triage`
already asked every page for `parts_drawn` and only `kind` was kept. Now recorded per page
(`page_report.pages[].parts_drawn`) and as `source_pages.parts_disagreement` when it differs from the ink count.
**`FACTORY_PARTS_DRAWN_VETO` defaults to 0** — the corpus splits one page in eighteen, so acting on it now would risk
undoing the measured KS-452 win on a model's say-so. Downward-only when enabled: it can withhold a split, never
invent one.

🔴 **2026-09-15 THE DETERMINISTIC LANE WAS THE ONE HALLUCINATING.** PaddleOCR-**japan** does not read Latin text,
it TRANSLITERATES it into kana/kanji lookalikes **at high confidence** — the OCR server's own source says so
(`"0.608"` → `"ō.608"`), and on ks452 page 1 `5φ穴` came back `Ｓゃ穴`. A confident wrong number is indistinguishable
from a confident right one, and OCR outranks the model in the evidence hierarchy. An engineering drawing is the worst
possible page for that engine: measured against the server's own `prefers_latin_engine`, a typical drawing scores
`cjk_ratio 0.000` and one carrying `穴は13φ` / `曲げ` scores 0.148 — both under its 0.30 ceiling — while a Japanese
covering letter scores 1.000 and is correctly left alone. The server has had a two-engine `auto` mode all along.
`FACTORY_DIRECT_OCR_LANGUAGE` defaulted to `japan` and was set by NO deployment → now `auto`. The sidecar was already
settled everywhere except `shinrai-laptop-plane-up.sh` — **the plane this session's whole corpus sweep ran on**, so
those numbers were taken with the JA-only engine on the always-path. Now set.
📋 **Not changed, because they need a measured run:** **K-034** the LLM reading is concatenated with the garbled OCR
one and every number-miner reads both (ks452 ships gauges 16/25 against a stated 3.2); **K-035** three VLM looks at
one page. Both recorded rather than guessed at.

**▶ 2026-09-15 THE MODEL DECIDES WHAT A PAGE IS — and a flapping tunnel is no longer mistaken for a regression.**
✅ **A page the text cannot read is still looked at.** Page kind came from OCR text alone, which fails on exactly the
pages that matter: MH page 1 scores below `DRAWING_SCORE_MIN`, so the record said `kind: document` /
`no_drawing_page_found` about a sheet that plainly draws a part. `vision/page_triage.py` shows Qwen each page and asks
for three fields — `{kind, parts_drawn, has_dimensions}` — the same *ask-a-small-question* discipline that made
`page_extents.py` work. A `form` that draws a dimensioned part IS a drawing. **Upgrade-only**: it can promote a page,
never demote one the text already read as a drawing. `page_report` records `kind_source` (`text` / `looked`).
Fail-soft; `FACTORY_PAGE_TRIAGE=0` disables. Live on MH: `kind: drawing`, `kind_source: looked`, `drawing_pages: [1]`.
✅ **A better read is not replaced by a worse one that merely finished.** The old keep-A guards only fire when vision
FAILS; the model that broke 162-BIN finished and read badly. `_keep_the_better_read` is asked in the public wrapper —
the only funnel every exit passes (two earlier placements silently missed 596-BIN). A joined document is never
swapped for one child's plate.
🔴 **A degraded tunnel gives stable, repeatable WRONG geometry.** It cost four wrong regression attributions,
all retracted — there was no regression; restarting the tunnel took the identical tree from 3 holes to **19**.
`scratchpad/sweep.sh` now counts tunnel-log drops **across** each job (a 4-minute job can span a drop that heals
before an after-probe) and prints SUSPECT instead of a number.
🟠 **The new skill rule is live and measurably not enough.** `cad_extraction.md` rule 5 (every
`dimensions[].target` must name something declared in the same object) is in the running image, and 596-BIN still
returned one dangling target, 225-KS five, tn7098 eight. It is a **re-sample predicate**, not a gate — the answer is
used once attempts run out. A deterministic answer is still open.
🧹 Nine dead `ops/_tmp-*.sh` H200 one-offs removed; `.dev-data/` gitignored.
🔵 **SWEEP RUN CLEAN (0 tunnel drops), AND IT FOUND NO REGRESSION — IT FOUND A BROKEN INSTRUMENT.**
Five of nine scored under the 2026-09-14 baseline and it was written up as five regressions. It was not.
`ks225` scored **0.9 on 367 characters of OCR and no doc markdown** — nothing was read, so nothing could
contradict the model; on 4000 characters the same code scores **0.55 twice**, with one honest
`feature_count_underfit` (the sheet calls out holes, the reader did not place them). `rk01` 2488→4000 chars
gained `multi_part_drawing` because it really IS multi-part. `nam182` went from **0 chars / no geometry** to
13 holes. `ks452` lost 24 holes that were raising `holes_off_plate` — they were invented.
**A verify score is only comparable against one with comparable text yield; read less and it goes UP.**
See `docs/planning/lessons-learned.md` **L-018**. Compare GEOMETRY across that gap, not scores.
**REAL defects the clean run exposes** (independent of score): `ks225` places none of its called-out holes ·
`nam182` `path_geometry_invalid` · `ks452` 8 holes against a 19-hole ground truth · `tn7098` doc lane refuses
to enrich (`pixelrag looped (ratio 0.936)`, 187 chars) · dangling `dimensions[].target` on **all nine**.
🛠 **ALL FIVE DEFECTS FIXED (unit-gated; end-to-end UNMEASURED — the box is unreachable).**
✅ **A joined document is now REPAIRED, not only judged.** Last session gave a multi-part join
its first `verify_report`; it stamped the report and stopped. So the joined IR was the one
geometry here that could be told exactly what was wrong and never offered an operator that
fixes it — `repair_unbuildable_geometry` is reached from Mechanical Review and from
`finalize_verified`, and a join returns through neither. **Ninth instance of registered-but-
unreachable.** `nam182` shipped 0.0/no solid on one arc claiming R5 across a 40 mm chord while
`arc_to_chord`, written for exactly that, sat unreached; `ks452`'s `dimension_mismatch` /
`feature_count_underfit` / `bend_geometry` are answered by three more. **A repair may not cost
a body** — the operators were written for ONE part, and the cheapest way to satisfy a complaint
about part three is to stop having part three.
✅ **An answer is made to agree with itself.** 29 of 40 stored extractions reference an id they
never declared, and it is TWO faults: a naming slip (`plate.t` against an entity called
`outline`) is renamed when exactly one candidate exists, nothing invented; a feature the model
measured, wrote a cut op for and never declared has no centre anywhere to compute from, so
`undeclared_features` asks for it once — first pass's diameter wins, an unreferenced id is
refused, a centre off the part is refused, each feature stands alone.
✅ **A hole measured twice is one hole.** `_dimensioned_but_unmodelled` counted DIMENSIONS, so
ks225's `linear 180 -> h1` + `radius 9 -> h1` read as two, and the operator was told "~5 holes"
on a sheet whose reader saw four.
✅ **A looped doc-lane page is re-read once off greedy.** Repetition is what greedy decoding does
when it sticks; re-asking at t=0 returns the same loop by construction. tn7098 went to every
reader with 187 characters. One page, one retry, only after a loop — the measured greedy default
stands for every page that reads cleanly.
**GATES:** kernel **1543** · vision **947** · zero failures · 3 mutants proven red.
**NOT COMMITTED** since `b17eb104`.
**NEXT:** re-run the nine-drawing sweep when the box returns — comparing GEOMETRY and text
yield, never bare scores (L-018). Do NOT revert anything; no code regression was ever found.

**▶ 2026-09-14 VLM ALWAYS LOOKS.** Pipeline A is a candidate only. Every drawing reaches Qwen3.5-9B. There is no confidence skip and no skip-score (`combined_conf`, `pipeline_a_confidence`, `FACTORY_PIPELINE_A_MIN_CONF`). Photos and order forms are classified, then continue — they do not stop with no 3D.

**▶ 2026-09-14 (customer fax) FOUR PARTS ON THREE PAGES, AND THE HOLES NOBODY MEASURED.** §36.
The eleven-drawing customer corpus, and one sheet in it — `452-260702-100-KS-452`, a three-page Metalman fax —
exercised more of the reader's assumptions than the other ten together. It draws **two plates side by side on page 1**
(308×170 and 308×308, `x 4` beside each, **no part numbers anywhere**) and two formed bars on pages 2–3. It produced
**three flat rectangles**, one per page. It now produces **four parts, two of them formed, with 14 holes**.
✅ **A PAGE that draws two parts is two parts** — `detect_parts_on_page` asks the contour candidates which of them are
PEERS: not a text block (a letterhead outranks every part on a fax; the ink inside its own border gives it away), not
overlapping, comparable in size, and **side by side not stacked** (two views of one part are drawn vertically aligned).
Swept over 11 drawings / **18 pages: exactly ONE splits**, and it is this page. A found part is CROPPED, padded 45 %
toward the page and clamped at the midline — **the part's box is the part; its numbers are drawn in the white around it**
(unpadded, both plates came back `272 × 200`, a guess).
✅ **A crop has none of its sheet's standing notes** (`穴は13φ` sits above both plates, inside neither crop → 6 holes → 0),
so a split page hands each crop its sheet's notes. ✅ **Every page of a joined document gets to speak** — the join was
truncated at 4000 chars AFTER concatenation, so page 1's two crops ate the whole budget and pages 2–3 contributed
**zero characters**; a fair share with donation took the marks from `['[page 1]','[page 1]']` to all four parts at
993/992/992/991, and `Hole:` / `13 φ` / `曲げ` / `t3.2` reached downstream readers for the first time.
✅ **The doc lane states the bore in ENGLISH** — PaddleOCR's page 1 is unusable (`5φ穴` → `Ｓゃ穴`), so
`**Hole:** 13 φ` was the only surviving statement of the size, and the φ-reader knew only `穴は13φ`: **18 holes shipped
at Ø7 against a document that says 13 in plain words.** Same lesson `_SLOT_W_LABEL` already carried for slots.
🔴 **A JOINED DOCUMENT WAS NEVER VERIFIED** — every single-part exit stamps `verify_report`; the multi-page join
stamped nothing, so the drawings that most need checking shipped `score: None, errors: none`. That never meant
"nothing wrong"; it meant **nobody looked**. The joined IR is judged LAST, after the holes are laid out (every child
report is stale by then, in both directions). **KS-452 `None` → 0.55 · rk01 `None` → 0.65.**
✅ **The part list now names the parts modelled** (`page-01, page-01b, page-02, page-03`) — it was built per PAGE, so a
four-part model offered three entries and page 1's second plate was **not selectable at all**. ✅ **A lone page can draw
several parts too** — the only splitter call sat behind `page_count > 1`; the sheet's own ① ② numbering still outranks
the geometric guess.
🆕 **HOLES PLACED FROM THE DESCRIPTION (founder's call, taken deliberately).** `detect_circles` on page 1 returns
**`raw_count: 0`** — no candidates at all, so no CV lane could ever find these holes. The sheet states them instead:
`74 | 80 | 80 | 74` → 74/154/234 along each edge, `25 | 258 | 25` → the two rows at 25/283, twelve centres, corners
empty. Chain-located, so `margin_pitch_chain`, not laid out. **THE COUNT IS THE GUARD**: if the chains cannot produce
exactly the number stated, nothing is placed. A bare count still opens nothing — admitting `feature_count_underfit`
let the midline-row repair answer it with four invented positions reading `verify_ok: True`, caught twice by
`test_pipeline_characterization`. **KS-452: 2 → 14 holes** (2×Ø6 + 12×Ø13), with a **standing note** the clarify
rebuild cannot drop.
🔑 **Each child crop runs its OWN doc lane** — the perimeter and the bore live in DIFFERENT children and never coexist
during the loop (four rebuilds lost to guessing; tracing the run settled it in one pass). `_all_page_texts` is NOT the
doc-lane markdown — measured `[421, 425, 392]` chars of PaddleOCR. The placement runs BETWEEN the child loop and the
join, where every part is read and each text is still whole.
🔑 **Two corrections:** `φ5穴` read as "5 holes" put a warning on a drawing that was right (BIN-596 1.0 → 0.9 → 1.0);
and **MH is not a regression** — it swings 0.0–1.0 across identical runs and has never produced a hole (its OCR is 217
chars of garbage, its page is never selected). Read `/data/jobs` before calling a single score a regression.
**VERIFIED:** kernel **1527** · vision **809** · zero failures · 21 mutants red across the work · corpus sweep clean
(ngn 1.0 · bin596 1.0 · ks225 0.9 · sketch6536 0.9 · tn7098 0.9 · rk01 0.65 · nam182 0.55 · ks452 0.55) — no drawing
lost holes or gained invented ones.
⚠ **NOT FIXED:** plate A's 7 holes (its description has no chains, so the count guard correctly refuses) · KS-452's
page-1 gauges read 16/25 against a stated 3.2 · `074-NAM` at 0.0 (pages 2–4 are screenshots of a CAD dialog) · hole
ANGLES have no measured case in this corpus yet. **Nothing committed** (40 source files, +4195 lines, 29 new tests).

**▶ 2026-09-07 (pages) A PAGE OF A FAX IS A PART — multi-page selection built; the owed API run blocked again.** §35.
§34.3's largest gap: everything downstream treats an IR as ONE part and the extractor got every page at once, so a
multi-page RFQ built a part from two different parts' dimensions. **The test is the drawing's** — pages stating the
SAME overall are two views of one part; pages stating DIFFERENT overalls are different parts. Every lane (OCR text,
regions, CV page, vision images) now scopes to one page when they disagree, the others are named, and the job cannot
be quote-ready while it says so.
🔴 **Three wrong answers on the way, two of which looked right — worth remembering:**
(1) **per-page text** — `_page_texts_from_ocr` splits on `<PAGE>` markers and with none hands the WHOLE document back
once per page; the direct-OCR rescue emits no markers, so both pages held identical text and identical texts always
agree. The regions carry a real page number, so they are the source now.
(2) **material grade** — both of easy_drawing_1's sheets say `SUS304`, so **304** was each page's largest number and
the pages agreed on a 304 mm part. Grades now go through the shared `strip_commercial_tokens` (also tightened:
`A\d{2,4}\s?` ate the `A 100` of `25A 100-200`).
(3) **letterhead** — the sheets share a footer whose fax number OCR returns as a bare `4729`, no `TEL` to anchor on.
Dropping what every page has in common fixes that and **breaks the opposite case**, because a two-view part's shared
overall is common to every page the same way — it called a plan and its section two parts. **Text statistics cannot
do this job: a letterhead number and a shared overall are the same shape.**
✅ **What works: a FOCUSED read** (`vision/page_extents.py`) — one question per page, overall W/H + gauge, strict
schema. `extract_sketch_ir_qwen9b` returns **no entities at all** on easy_drawing_1's first page (the page the
decision turns on); the focused question reads it 80×80×8 and its sibling 72×54×8, and was exact on all 7 pages.
🔑 **Thickness is part of the size** — normal_2's two pages each carry a 110×110 plate, ① at t1.6 and ③ at t3.2; on
outline alone they are the same part and they are not. Two views of one part state the same gauge, so including it
separates that case without touching the other. Measured: easy_1 (80,80,8) vs (72,54,8) → split · normal_2
(110,110,1.6) vs (110,110,3.2) → split · same page twice → one part. Fail-soft: a page that cannot be read abstains;
with the lane down every page abstains and the document stays whole.
**VERIFIED:** kernel **714/1** · vision **470/3** (all pre-existing) · the page decision on the real drawings ·
through the API **easy_drawing_1 now returns a clean 80×80×8** where it returned a fragmented 72×54 with
`holes_off_plate` at 51.7 % error.
⚠ **NOT VERIFIED: a clean five-pair API run.** Two attempts spoiled — the first because `--force-recreate` killed
jobs mid-flight (one reported 8804 s still `extracting`, an artefact of the restart, not a measurement), the second
because **the H200 went unreachable again mid-run** (ssh + both services time out), exactly as in §32. Those numbers
are NOT reported because they measure the interruption. **That run is owed when the box is back.**

**▶ 2026-09-07 (gauge + API) THE GAUGE IS STOCK; AND THE PRODUCT API WAS NOT IN THE LOOP.** Report §34.
🆕 **`kernel/factory_kernel/stock_gauge.py`** — normaldrawing_2 sheet 2 read 3.0 against a printed `t3.2`. The sheet
says `ミガキ t3.2にて`; the OCR returns **`も32`** (the `t` read as a kana, the decimal gone) and re-reads at 4×/6×/8×
give `亡321`, `32にこ`, `tう.` — **the decimal is not in the ink to recover**. So the harvest correctly returns None and
`resolve_authoritative_thickness` fell back to the VLM's **3.0**: printed nowhere, rolled by no mill, shipped with no
clarify. **Rule: a thickness PROPOSED rather than read, that is not a JIS stock gauge, becomes the nearest stock gauge
and the job says so.** Both halves gate it — a drawing that *states* 3.0 is untouched, and a proposal already on stock
is a no-op (every other page). Wider tolerance than `material_reread`'s 4 % on purpose: that corrects digits it read,
this chooses stock for a value with no digit-level authority. **normal_2 s2 → 110×110×3.2; per-page envelope 5/7 → 6/7
at 0.00 %.** Its volume error 14.8 → 22.5 % is the error moving to where it belongs (the corner cut we don't model).
🔴 **WHERE THESE NUMBERS COME FROM — asked, and the answer exposed a gap.** Pipeline logic runs **in-process on the
laptop**; OCR + VLM on the **H200** (`192.168.2.69:8829` / `:8009`); render + compile in **laptop Docker**
(`127.0.0.1:8421/8422`). **The product API container (:8420) was NOT in the loop at all** — its logs showed only its
own healthchecks, and it was running an image built *before* any of this work (no `arc_relief.py`, no
`stock_gauge.py`). That matters because §29.2's first defect was exactly an in-process-vs-container difference
(`FACTORY_VISION_BACKEND` defaults to `gemma` in code, `qwen9b` only in compose).
📉 **Rebuilt and re-run through the REAL API, whole PDFs: 5/5 emit SCAD+STL+STEP+DXF, all ready/review_required, and
the arc IS cut through the product path (`ents=2` on normal_1 = plate + relief). But 2/5 at 0.00 % against 6/7
per page.** complex_1 PASS · normal_1 PASS · complex_2 86.7 % (flat vs formed) · easy_1 51.7 % · normal_2 25.0 %.
🔑 **The two that diverge are the two multi-page PDFs, and the cause is page/part selection**: fed the whole document
the reader mixes pages — easy_1 comes back `holes_off_plate` with a fragmented solid where the single page was clean.
**The per-page numbers are NOT what the product produces; the honest headline is the API's.**
⚠ Also found: the container's H200 wiring lives only in shell exports at `compose up` time — a plain `up` silently
falls back to the Spark default and loses the VLM.
**NEXT:** (1) **multi-page selection** — a two-page PDF is two parts, not one built from both pages' dimensions;
now the largest gap. (2) complex_2 flat-vs-formed. (3) missing cutouts, 3–22 % where the envelope is right.
**GATES:** kernel **703/1** · vision **466/3** (all pre-existing).

**▶ 2026-09-07 (live) THE OWED SEVEN-PAGE RUN — EXTENT 7/7 EXACT; THE SADDLE PASSES.** Report §33.
Box back, same code, live OCR + live Qwen3.5-9B, nothing cached.
📈 **Extent vs what the drawings say: 7/7, every one at 0.0 %** — 660×495 · 500×480 · 80×80 · 72×54 · 1150×550 ·
110×110 · 110×110. normaldrawing_1 reaching 0.0 % is §31's correction landing: its truth is **550**, not the 551
printed on the sheet, and the customer's own plate body settled it.
📈 **Body-matched against the customer's solids: 2/7 PASS, 5/7 at 0.00 % bbox.**
🔑 **normaldrawing_1 PASSES at 0.00 % dim / 0.79 % volume, from 63.59 %.** The live job carries `plate_relief` as a
Ø1102 circle, its cut at 3.2, `metadata.arc_relief = {radius 551, centre (575,766), stack [551,215]}`, and tells the
operator *"A R551 arc is cut out of the top edge, its centre 766 mm from the bottom — read from the stack 551 + 215
beside the part."* Volume 2,023,977 → **1,246,982** against a truth of 1,237,256.
🔴 **CORRECTION to §31.1:** that summary line said "six of seven at 0.00 % bbox". It is **FIVE** — the table beneath
it was right and the sentence was not. The two that miss the envelope are normaldrawing_2 sheet 2 (gauge 3.0 vs a
printed t3.2) and complex_drawing_2 (flat 2.0 blank vs the formed 15 mm panel). Fixed in place.
**LEFT, by what it costs:** (1) complex_drawing_2 86.67 % — we model the flat blank, the customer machined the formed
panel; not a misreading until the pipeline folds. (2) normaldrawing_2 s2's gauge — the OCR has a bare `3`.
(3) missing cutouts at 3–4 % each — holes whose positions stay unreadable (§29.3), now the SMALLEST error class
rather than the largest.
**GATES:** kernel **694/1** · vision **466/3** · api 10/0 · eval 49/0 (all pre-existing) · 7/7 solids.

**▶ 2026-09-07 (arc) THE SADDLE IS CUT — the pipeline's largest single defect, closed.** Report §32.
§31.1 named it: normaldrawing_1's arc is **63.59 % of that part's volume** and was not cut at all. It is now, and the
emitted solid **PASSES** against the customer's own plate body at **0.00 % bbox / 0.79 % volume**.
🆕 **`kernel/factory_kernel/arc_relief.py`** — a radius dimensioned from a centre OFF the part is a bite out of its
edge. The sheet places it with a stack on the part's right reading **551 then 215**: the radius, then the distance
from the arc's lowest point to the far edge. Their sum 766 is the centre height and the plate is only 550 tall —
**a stack that OVERSHOOTS the part is measuring from a centre off it**, and that is the signature.
🔑 **Three things had to be right, each decided by measurement:**
(1) **Which radius** — the sheet prints R551 AND R576. The VLM picks **576 on every prompt and seed** while reading
the centre (575,766) exactly right. Rendered: R551 → 0.79 % volume, **R576 → 7.74 % FAIL**. The stack decides,
because 766−551 = 215 is printed and 766−576 = 190 is not.
(2) **Which stack** — there are TWO columns topped by 551: the true one at the part's right edge, and a false one
mid-sheet where the R551 leader text shares an x with the 100 and 50 dimensioning the hole rows. Both overshoot, so
overshoot cannot separate them, and **the first version took the false one and placed the arc 65 mm too deep**.
🔑 **The chain law separates them**: the true stack implies 2.379 units/mm against the **2.414 the sheet's own
confirmed `100|475|475|100` chain establishes** (1.4 %), while the false one demands 2.906 then 2.32 and agrees with
nothing. §30's instrument for the extents is what makes the arc readable.
(3) **A circular CUT, not an arc in the outline** — the model returns the outline as a path whose arc spans the full
1150 chord, which is why it needs R ≥ 575, and `paths.arc_centre` rejects it: *"arc radius 551.0 cannot span a chord
of 1150.0"*. The arc's ends are not the corners; they are x = 68 and 1082, and a circle subtracted from the rect puts
them there without anyone stating them.
🔑 **It cannot be required to see an `R`:** the OCR splits the full-width `Ｒ` of `Ｒ576` from its number and reads
`R551`'s R as a bare hyphen — a rule insisting on a callout would find NEITHER radius printed on that sheet. So a
callout corroborates and ranks, never gates.
📈 **On the five sheets with cached OCR: the arc is found on the one sheet that has one, ZERO false positives on the
other four**, each refusal naming its reason. A printed radius that cannot be placed raises `arc_relief_unplaced`
rather than silently shipping a rectangle. Wired into `apply_sheet_corrections` with the chain check so all three
finalize paths get both — including the grounded-Pipeline-A branch, which reached neither and is the branch
normaldrawing_1 takes.
**GATES:** kernel **694/1** (pre-existing) · vision **466/3** (pre-existing).
⚠ **The H200 went unreachable mid-session** (ssh + both services time out), so §32 is verified on cached OCR plus the
local render sidecar and the customer's STL. **The full seven-page pipeline re-run is owed when the box is back.**

**▶ 2026-09-07 (merge) CORRECTION — THE STLs ARE NESTS; THE ENVELOPE IS ESSENTIALLY SOLVED.** Report §31.
Merged `610a38c0` (akaksingh, same day, independent), which splits every customer solid into connected bodies.
🔴 **It corrects §29.1:** easy_drawing_1's STL does NOT belong to a sheet we were never sent — split, it is **two
bodies, 80×80×8 and 72×54×8, exactly the two sheets we hold**. A whole-file bbox against a nest can never match one
drawing, and that is what made it look like another part. Bodies: complex_drawing_1 **1** · complex_drawing_2 **1**
(the formed panel) · easy_drawing_1 **2** · normaldrawing_1 **5** (plate 1150×550×3.2 + the `[ 57×50×100 ×3` and
`L 57×40 ×1` written at its own foot) · normaldrawing_2 **4** (parts ①③④ + part ⑤'s 760 tube). The rest of §29.1
holds. `drawing_truth.json` corrected, including **normaldrawing_1's height = 550, not 551** — the printed 551 is
the R551 arc label, and the customer's own plate body settles it.
📈 **Real scoreboard, our solids vs the body each matches best (`compare_multibody`): FIVE OF SEVEN at 0.00 %
dimensional error.** complex_drawing_1 PASSes outright (0.00 % dim, 0.86 % vol). The envelope is essentially solved
and **every remaining failure is material we did not remove, not extent**: easy_1 4.1 %/3.4 % · normal_2 s1 4.3 % ·
🔑 **normaldrawing_1 63.59 % — its R551/R576 arc, the whole reason that part is a saddle, is not cut. That is the
single largest defect in the pipeline** and a far more tractable target than hole positions: it is printed,
dimensioned `R 551`/`R 576` with 30°+45°+45°, on a sheet whose extents we already read exactly.
Two readings still wrong: normal_2 s2's gauge (3.0 for a printed t3.2) and complex_drawing_2, where we model the
flat blank and the customer machined the formed panel (15 mm deep vs 2.0 flat) — arguably not an error, but the two
are not comparable as solids.
**GATES on the merge:** kernel **685/1** (pre-existing) · eval **49/0** · vision 466/3 (pre-existing) · api 10/0.

**▶ 2026-09-07 (later) THE CHAIN CROSS-CHECK — EXTENT IS 7/7 AGAINST WHAT THE DRAWINGS SAY.** Report §30.
🆕 **`kernel/factory_kernel/dimension_chain.py`** — a drawing states every overall twice, once as the overall and
once as a run of segments that sums to it, and nothing here was reading the second one. **The hard part is not
summing, it is knowing which numbers are a chain**: complex_drawing_1's collinear runs sum to 158, 375, 2513, 285
and 71, none of which dimensions anything, so a naive rule would replace that sheet's correct 495 with 375.
🔑 **The chain law earns the name:** a segment's label sits between the two ticks bounding it, so consecutive labels
stand (vᵢ+vᵢ₊₁)/2 mm apart. Fit one scale and the residual separates real from coincidence cleanly —
`100|475|475|100`=1150 at **0.002**, `20|70|20`=110 at **0.036** and **0.163**, against 13.7 / 116 for the
coincidental runs on the same sheets. Two guards decide what a valid chain may then DO: it may **never overrule a
number the sheet prints** (complex_drawing_2 prints 500 *and* carries a 50|500|51 chain summing to 601 — both are
readings, so that is a finding, not an edit), and it may not correct across an implausible ratio (which keeps
complex_drawing_1's 210.8 interior chain away from its 495 outline). **Measured across 7 pages: ONE correction
proposed and it is the right one** — normaldrawing_2 sheet 2, 130 → 110, which is what that sheet says — two extents
confirmed, four left alone, **zero false corrections**. A corrected edge PARKS the superseded reading rather than
deleting it; the new value enters as `chain_sum`, ranked beside a read callout.
🔑 **A decimal dimension is not a numbered part.** complex_drawing_2 was still modelling a 100×100 bracket because
the item-marker pattern matched its dimensions **31.65 / 36.75 / 55.1 / 45.1 / 12.7** as "31." + title "65" — a
SIX-part catalog on a sheet whose parts carry no numbers at all — and the pipeline scoped its read to one of those
fragments. `(?!\d)` after the separator plus "a numbered item needs a name" is the whole fix; circled numerals are
untouched. Also: a multi-part sheet only scopes to a part the ink lane can actually LOCATE on the page.
complex_drawing_2 now reads **500 × 480 × 2.0**, exactly what it states.
📈 **EXTENT 7/7 within 2 %, six EXACT** (was 0/7 at the start of the day): 660×495×6 · 500×480×2.0 · 80×80×8 ·
72×54×8 · 1150×550×3.2 (sheet 551) · 110×110×1.6 · 110×110×3.0 (sheet t3.2). **7/7 emit a solid.**
🔑 **Every invented hole position now says so.** `position_source` was covering the wrong sites — `read` was still
reported for the vision model's own guesses and two kernel injections. Added **`vlm_proposed`**, stamped in the one
normalizer every vision lane shares (the model places 1 hole of 17 within 2 %, and returned normaldrawing_1's single
hole at that plate's exact centre); stamped `merge`'s "vision missed the hole but OCR found φ" injection, the
`factory_ocr` fallback hole and `factory_designer`'s count padding. `read` now means a printed coordinate, a chain,
a pattern expanded from a printed P.C.D, or a CV-measured circle — on this corpus that is easy_drawing_1's four
bolt-circle holes and nothing else, which is exactly what the evidence supports.
**GATES:** kernel **680/1** (pre-existing) · vision **466/3** (pre-existing) · api 10/0 · eval 42/0 · 7/7 solids.
**STILL OPEN:** normaldrawing_2 sheet 2's gauge reads 3.0 where the sheet says t3.2 (the OCR has a bare `3`; a
stock-gauge snap needs measuring first, since 3.0 is real in other materials) · hole POSITIONS on a handwritten fax
remain unreadable by every lane measured · the corpus is still 5 drawings / 7 pages.

**▶ 2026-09-07 FACTORY CAD — THE GATE WAS SCORING AGAINST THE WRONG SOLIDS, AND THE READING WAS BEING THROWN AWAY.**
Report §29 of `docs/factory/STL-GATE-ON-THE-BOX-2026-09-05.md`. GPU quota reset → Qwen3.5-9B on an H200 GPU at
**~0.5 s a call** (was 94 s on CPU), so the vision lane could finally be measured properly.
🔑 **Three of the five customer STLs are NOT the part on the sheet** — normaldrawing_1's is the welded assembly
(the plate PLUS the `[ 57×50×100 ×3` and `L 57×40 ×1` written at the foot of the sheet), normaldrawing_2's is the
packed run (its 761.6 is part ⑤'s **760 mm tube**), complex_drawing_2's is the formed panel, and easy_drawing_1's
belongs to one of the **four sheets of that six-part quotation we were never sent**. Only complex_drawing_1's solid
is its drawn part. A correct reading of the other four scored as a failure. `eval/corpus/drawing_truth.json` is now
the answer key — what the sheets say, read off them — and the STL stays the gate only where `stl_matches_sheet`.
✅ **Against that key the VLM reads 6 of 7 pages EXACTLY** (495×660×6 · 80×80×8 · 72×54×8 · 1150×551×3.2 ·
110×110×1.6 · 90×90×1.6). It always could; the pipeline discarded it **three ways**, all now fixed:
(1) `FACTORY_VISION_BACKEND` defaults to **`gemma`** in code and `qwen9b` only in compose — an in-process run never
called the vision model at all; (2) an op naming an undeclared profile **raised** and annihilated the whole reading
(easy_drawing_1 + complex_drawing_2 lost entirely, OCR's 282×80 shipped for an 80×80 flange) — an **add** is now
rebound to the one profile it can only have meant, a **cut** never is (rebinding it subtracts the part from itself,
which is precisely how complex_drawing_2's window cutouts emitted nothing); (3) `merge` wrote the **rank-1**
"two largest linears" guess straight into the rect, final on the degraded path because it never reaches the
resolver — complex_drawing_1 carried `plate.w=495 (vlm)` and shipped **2370 × 2162.5**, two OCR misreads of
`(237)` and `62.5`.
📈 **Extent vs what the drawings say: 0/7 → 5/7** (4 exact). **7/7 pages now emit a solid** — complex_drawing_1 at
**660×495×6, volume 1,960,200 mm³**, the plate exactly; easy_drawing_1 at 80×80×8 **with its 4 tapped holes cut**.
🔑 **Holes — the bolt circle is a reading, everything else is refuted.** The model read `{pcd:85, count:4,
hole_dia:8}` off the sheet's own `P.C.D85` and it was refused: at its default 0° those holes land at ±42.5 on a
plate 40 wide. At 45° they land at ±30.05 — and the sheet prints **60.1** twice. A start angle is rarely
dimensioned; the span across the pattern almost always is, so a circle that does not fit is retried half a pitch
round and accepted **only if a printed dimension reproduces its span**. Four correct holes, nothing invented
(`bc1:start_angle=45_from_span_60.1`). Every other lane, measured on complex_drawing_1: dash-dot centrelines
**7/10 columns against a 7.3/10 NULL** (random lines of the same count) · `hole_symbols` best-N 2/17 · the VLM with
the frame given and the chains explained, 2 prompts × 2 seeds, **1/17, median miss 27 % of the short side**. So
placeholder positions now SAY so: `HoleFeature.position_source` = `read` / `midline_default` / `snapped`, carried
through the IR, the STEP and the FE instead of only in a clarify beside them.
🆕 **A multi-part sheet produces a part instead of nothing** — the largest, named, never quote_ready. Marker order is
the wrong tiebreak (on complex_drawing_2 it puts a 100 mm bracket ahead of the 500×480 panel), and `multi_body`
splits side-by-side parts on geometry while keeping genuine multi-solid parts together (a boss is *contained* by the
face it stands on; two parts a reader stacked on the origin are not) — normaldrawing_2 went from a 120×110 solid
that is neither part to **110×110×1.6, volume 19,360**.
**GATES:** kernel **664/1** (the one pre-existing `test_parse_ocr_phi_misread_as_o_space`) · vision **466/3** (all
three pre-existing, verified against a clean worktree at HEAD) · 7/7 solids.
**STILL WRONG:** complex_drawing_2's main panel is in no catalog (the ①②③ markers are on the brackets) ·
normaldrawing_2 sheet 2 reads 130×130 where the chain 20|70|20 sums to 110 and nothing cross-checks that ·
hole positions on a handwritten fax are unreadable by every lane measured — a finding, not a gap to tune.

**▶ 2026-09-05 (later) FACTORY CAD — PHASE 0 RAN ON THE BOX. THE INK LANES REACH A MINORITY OF REAL DRAWINGS; PHASE 2 IS NOW THE BLOCKING PHASE.**
Report: `docs/factory/PHASE0-BOX-RUN-2026-09-05.md` (instruments + raw records in `docs/factory/phase0-2026-09-05/`).
Box synced 23 commits → `82b6d369`, **OCR engine eviction deployed and live** on :8829 (plan §4 Phase-0 step 1).
Measured on the 69-drawing tier corpus (`cad_drawings/`, 簡単30/普通26/複雑13 — **no STLs, so no PASS/FAIL is claimed**):
**vector ink reaches 4/69 files** (0 of complex; 19/160 pages; the exact loop chains on 1 page in 16) ·
**the raster part face is found on 21/69**, and of 48 misses **35 have no enclosed candidate at all** (the scan's
outline does not close) while 13 sit just under `MIN_FACE_FRAC` — accepted faces start at 0.0125, rejected top out
at 0.0096, so the floor cuts through the real distribution · **≥2 dimension lines on 31/69** = the mm/px ceiling ·
accepted faces have median 16 corners (32/47 over 8), so they are not clean outlines either.
On the GPU (6 drawings × 2 configs, ~0.2 of the 1.0 GPU-h that remained): **the JSON-schema grammar is ENFORCED**
(5/5 attempts, zero `schema_violations`) · **the `x-factory-switches` override works end-to-end** ·
**crops is a no-op here because view segmentation does not fire** · `extent_binding` recorded on none of the 6 ·
4 re-projection IoUs (0.535–0.580) all on `needs_clarify` jobs, so **`MIN_VIEW_IOU` cannot be calibrated** and the
gate stays advisory · zero false-ready.
Fixed on the way: `ops/h200-start-qwen9b-8009.sh` was serving the VLM **from CPU while holding a gpurun allocation**
(`~/cudalibs` missing from `LD_LIBRARY_PATH`; 57 tok/s prefill vs 0.17 s once fixed) — now on the path, and the health
check fails loudly instead. Also recorded: the code default `FACTORY_VISION_BACKEND=gemma` routes to a lane that
sends no grammar (compose sets `qwen9b`, so deployed Factory is unaffected).
**▶ 2026-09-05 (later still) PHASE 2 — STROKE CLOSURE REFUTED, ALONG WITH TWO OTHER HYPOTHESES.**
Report: `docs/factory/PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md`. Closing recovers **no** face at any kernel to 13 px
(15/16 files); render resolution to 600 dpi recovers none (0–1 of 12); the opening kernel k=3…14 recovers none (0/18).
Looking at the pages says why: on a printed **ring** drawing every line is one weight and the annulus is cut open by its
own leaders, hole circles and angular dimensions — one background component covers **97.97 %** of the page. Other
failures are **hand-drawn fax sketches, which the lane's docstring says it declines by design**, so the "30 % coverage"
figure conflates in-scope failures with correct refusals. The plan's own separator (a `dispatch` sketch verdict from
straightness statistics, §6) was prototyped and **does not separate** — those sketches are ruled with a straightedge.
Refusal reasons now recorded by the module (`no_enclosed_candidate` · `below_band(best=…)` · `above_band`): the corpus
split is **21 face / 28 enclose-nothing / 20 rejected-by-band** — this **supersedes the 35/13** in the Phase-0 report,
and the 20 are an upper bound (median candidate 0.00124 vs a 0.012 floor and a 0.0002 glyph cutoff, so much of it is
noise). Gates: vision+api+eval **415 passed / 3 pre-existing failures**, identical to a stashed baseline of 414/3.
**▶ 2026-09-05 (last) SKETCH VERDICT SHIPPED — the ink lane finally has an honest denominator: 41 %, not 30 %.**
`vision/engineering_parser/sketch_verdict.py` (switch `FACTORY_SKETCH_VERDICT`, registered in `ALLOWED_SWITCHES`).
The plan's own proposal (§6: straightness statistics) **does not separate** — hand sketches here are ruled with a
straightedge, and a longer run threshold just measures how large the part is drawn. What works is **angle
concentration**: printed geometry puts nearly all its line mass within 1° of the dominant axis, so widening to 5°
adds nothing, while a hand fills that band. The verdict is the spread (5° − 1°), measured around the axis found on
the page → invariant to scan skew AND to part size. Calibrated on 9 hand-labelled pages (plotted 0.000–0.032 ·
printed-under-handwriting 0.085 · freehand 0.245–0.451) → `printed ≤ 0.05`, `sketch ≥ 0.15`, `mixed` between.
**Coverage by verdict: printed 16/39 = 41 % · mixed 3/18 = 16 % · sketch 1/10 = 10 %.** The monotone fall is
independent validation — the lane works exactly where the verdict says the geometry was plotted. But the correction
does **not** rescue it: on definitely-printed drawings the face is still found only 41 % of the time (the failing
ring IS printed). **41 % is the number Phase 2 must move.** Gates: vision+api+eval **423/3** (the same 3 pre-existing;
+9 tests), kernel **617/1** (pre-existing).
Then both remaining Phase-2 options were built and measured, and **both fail** (diagnosis §5.2–§5.4). The ring's thick
mask shows the circles eroded into **dashed arcs** — a 3×3 square kernel cannot fit inside a diagonal 3 px stroke, so
*our own opening* breaks the outline. The principled repair (distance-transform stroke filter, which preserves curves)
changes nothing: 0.0000 → 0.0000 on all four failing pages, because the outline is genuinely thin. And dropping the
weight filter raises coverage but returns the ring's **bore (Ø50) instead of the ring (Ø61)** — a confident wrong answer
a silhouette check would confirm. Not shipped. **Five preprocessing hypotheses are now refuted** (closing · resolution ·
opening kernel · stroke-width filter · no filter). They share one cause: **enclosure alone cannot tell a part's outer
boundary from its bore**; line weight was what made enclosure sufficient and this corpus does not follow the convention.
The information is not in the ink's topology — it is in the callouts, which the pipeline already reads.
**Loop-candidate lane SPECIFIED:** `docs/factory/LOOP-CANDIDATE-LANE-SPEC-2026-09-05.md`. The primitive changes from
"the enclosed face" to "the **filled region**" — a part with internal features has no single enclosing face (the ring's
interior is split by its bore, then again by nine holes). Pipeline: **seal** ≈0.4 mm (a thresholded thin curve has
antialiasing pinholes, and ONE connects the interior to the page exterior — without it the ring's bore is part of the
87 % outside region) → **fill** → **bridge** ≈1.8 mm → **de-spur** ≈1.2 mm. Two measured constraints: bridge ≥ open
(else the open erodes the bridge), and the open must run on the FILLED mask, never on strokes (opening strokes is what
eroded the circles into dashes). Feasibility-checked on the ring: recovers **Ø61 at circularity 0.878**, leaders
excluded, title block as a separate candidate. Binding then decides — a `Ø` callout binds to a circular candidate at
rank `ocr_callout`, which **recovers mm/px without dimension lines** (only 45 % of files have ≥2 spans). Contract:
**a candidate nothing binds to is not a part** — never fall back to the largest, which is how §5.3 returned the bore.
Default OFF; gated by the sketch verdict; `ink_faces` kept. Gates 1–4 in the spec runnable now; 5–6 need goldens/STL.
**▶ 2026-09-05 LOOP LANE BUILT (default OFF) — gate 1 passes, GATE 2 FAILS, and that is the finding.**
`vision/engineering_parser/ink_loops.py` + `loop_binding.py`, 4 switches registered, 13 tests. Two design changes the
build forced: (a) a sheet frame does not merely need rejecting, it **swallows the part** — filling its interior makes
the drawing one blob, so a both-axis-spanning background region must not be FILLED (the §7 risk, real); (b) `holes[]`
**cannot be reconstructed by morphology** — a centreline cuts a bore into quadrants and the line separating a bore from
its annulus is *exactly as wide* as the centreline (a 6 px re-join merged them); the existing circle detector finds
nothing on these drawings. So inner regions are reported as found and a fragmented bore stays **unbound** — `Ø50`
unbound rather than bound to a quadrant, pinned by a test.
**Gates:** 1 ring-class binding **PASS** (synthetic ring: binds `Ø61`, mm/px within 4 %, `scale_agrees`) · 4 zero false
boundaries **PASS** by construction · 3 a candidate on 38/39 printed — **not a coverage win and must not be quoted as
one**: `ink_faces`' 43 % means "found what it believes is the part", 97 % means "found at least one closed region",
which is what a proposal lane does by definition · **2 FAIL** — best-of-candidates IoU against `ink_faces` where it
fires: median **0.561**, only **3/21 ≥ 0.80**, **9/21 < 0.50**. Either candidate generation loses the part on those
pages, or `ink_faces` is the wrong reference — **and that cannot be settled without hand-verified outlines.**
Test gates: vision+api+eval **436/3** (same 3 pre-existing), kernel **617/1** (pre-existing).
**▶ 2026-09-05 LINEAR BINDING BUILT — and gate 3 measured end-to-end with live OCR: 1 of 39 printed files bind (2 %).**
`loop_binding.bind_linears` / `choose_boundary` / `parse_linears`, 20 tests. **No new binding logic**: the kernel's
`bind_plate_extent` already takes width from the horizontal band and height from the vertical, so each loop candidate
is offered to it as an outline. What the lane adds is the check that logic could not make alone — **a binding implies a
scale on each axis, and a drawing is to one scale, so the two must agree** (`skew ≤ 0.08`). That is what area ranking
never could: it separates a candidate that carries the printed numbers from one that merely sits near them (it caught
an error in its own first test — 150 mm/600 px and 90 mm/400 px are two different scales).
**Repo-wide gap found:** Japanese OCR returns `２０` and `ｔ=３.0`, and **no NFKC exists anywhere in `kernel/` or
`vision/`** — every `\d` in the number path is blind to full-width digits. Folded now in this lane's parsers only;
`merge.py`'s readers plausibly share the gap (handles full-width `ｔ`, not full-width digits) — worth a separate look.
**GATE 3 (live H200 OCR, real binding): printed 1/39 = 2 % bound vs `ink_faces` 41 %** · mixed 2/19 · sketch 2/11.
Re-running with NFKC changed nothing, so digits were not the blocker: **34 of 38 unbound printed files report
`no_candidate_with_two_axes`**. Diagnosed — on `143` the candidates are the title block and small regions; on `182`
there is ONE candidate at 0.776 because the frame spans 0.839×0.934 and slips under the 0.85 guard by 0.011.
**Gates 2 and 3 are the same finding from opposite ends: the candidate set frequently does not contain the part, so no
binder can pick it. Candidate generation is the weak link, not the binder.** Whether that is tuning or another premise
failure **cannot be told apart without hand-verified outlines** — and this lane's history already records five
reasonable-looking hypotheses that were wrong. Lane stays **default OFF**.
Gates: vision+api+eval **443/3** (same 3 pre-existing), kernel **617/1** (pre-existing).
**▶ 2026-09-05 FRAME GUARD FIXED — one confidently-wrong boundary gone; printed bound 1/39 → 2/39.**
`182-260302` is a **部品見積依頼書 quotation form**, and the lane was outlining the FORM BORDER and calling it the part
(the real part is the 80×80 flanged plate, φ12 bore, 4-M8/4-M5 taps, R5, at 1:1.5 inside it). The guard required a span
over `MAX_SPAN_FRAC` on **both** axes — an AND — and the border spans 0.839×0.934, missing on width by 0.011. Rather
than widen that number until this page passed, the guard now also rejects on **bbox coverage** (`MAX_BBOX_FRAC` 0.70),
which is the structural statement: *a part cannot occupy 78 % of a sheet that also carries a title block and dimension
rows.* One rule, no conjunction to slip, applied at both the fill and candidate steps; test fixture built to slip the
old rule and be caught by the new one. **It is right and not sufficient:** 182 now returns **no candidate** instead of
the border — the contract working, gate 4 stronger — but the part is still lost, because filling every enclosed region
turns all **305** of the form's table cells into solid mass and the part joins it through its own dimension lines (a
minimal `bridge = open` does not separate them either). Corpus: printed bound **2/39 = 5 %** (was 2 %), mixed 2/19 and
sketch 2/11 unchanged. Still 5 % against `ink_faces`' 41 %; **candidate generation, not the binder, remains the weak
link**, and filling table cells is now a named part of why. Tests 21 in the loop suite.
**▶ 2026-09-05 TABLE-CELL FILLING FIXED — printed bound 2/39 → 4/39 (10 %); containment named as recursive.**
`title_block.py` is text-only and never locates a table, so there was nothing to reuse. The rule is structural: a cell
is a **rectangle whose ruled edges are SHARED with its neighbours** (one line draws a whole row), so `_table_cells`
skips a region ≥0.85 rectangular that shares an edge (±6 px) with ≥3 other rectangles **on both axes**. Circles never
qualify — a test pins that a 3×4 bolt pattern is untouched and still arrives as 12 inner regions, which is the case a
size-or-count rule would have broken. Switch `FACTORY_INK_LOOP_TABLE_GUARD`, default on, registered. 24 loop tests.
**Today's three structural fixes, in order, on printed files bound: 1/39 (2 %) → 2/39 (5 %) → 4/39 (10 %)**; mixed 2/19
and sketch 2/11 unchanged throughout, and **no wrong boundary introduced** — every gain is a drawing that now binds,
not one that now guesses.
🔑 **What it exposed:** on `182` the lane now yields 21 candidates and **the part is not among them** — the form's
**drawing area** (the empty panel below the title block) now swallows it. Same failure as the frame, one level in, and
a third guard will not fix it: **any enclosed area containing the part swallows it when filled**, and each sheet nests
a different number of them, so no absolute depth or size rule separates a container from a part. The design answer is
§4's own principle — **emit a candidate at every nesting level and let binding choose** — a change to the pipeline, to
be specified before built. Lane stays **default OFF** at 10 % vs `ink_faces`' ~40 %.
**▶ 2026-09-05 MULTI-LEVEL CANDIDATES SPECIFIED** — `docs/factory/MULTI-LEVEL-CANDIDATES-SPEC-2026-09-05.md`.
**Recursion, not a fourth guard:** each container candidate is cropped and **inset so its own boundary becomes the
sub-image's border** (the existing border rejection then removes it), and the unchanged lane runs inside it, to
`MAX_LEVEL` 3. Candidates gain `level` · `parent` · `page_offset`, and polygons stay in PAGE coordinates — remapping is
where this kind of change usually goes wrong. Binding is unchanged except for **dedupe** (two polygons at IoU ≥ 0.9 are
one; keep the deeper) and an explicit prohibition: **level is not a rank** — a plate on a bare sheet is level 0 and the
same plate on a form is level 2, so binding still decides and an unbound candidate is still not a part.
**Feasibility-checked:** cropping `182` to its drawing panel surfaces the **80×80 plate (R5 corners)** AND the **side
view** as separate candidates — both absent under global filling; the plate's outline is imperfect (bulges where
dimension rows attach). **Raw contour-tree holes were tried first and rejected**: the ring's enclosed white region is
fragmented by its centrelines and bolt circle (816×745 px, circ 0.169, against the true 949 px disc at 0.878), so each
level must be FILLED, not merely enumerated — the tree is the map, not the candidate.
**NOT BUILT** — no container test, no dedupe, no level bookkeeping, no coordinate remapping.
**▶ 2026-09-05 MULTI-LEVEL BUILT (its own gates pass) — THEN THE STL PAIRS ARRIVED AND GRADED IT 0/5.**
Recursion built to spec: `_candidates_in` recurses into containers, cropping and **insetting past the boundary stroke**
so the container's own outline becomes the sub-image border; candidates carry `level`/`parent` and report **page**
coordinates; cross-level duplicates merged at IoU ≥ 0.9 keeping the deeper; cap is round-robin by level. 30 tests,
switch `FACTORY_INK_LOOP_MAX_LEVEL` (3). **Gates 1–3, 5 pass:** `182`'s plate IS a candidate (686×721 px, L1,
`parent=loop1`) and the side view with it; the ring unchanged (949×915, circ 0.88); cost median **1.20→1.68 s/page**
(+40 %, CPU-only); bound rate 4 → **5/39 (12 %)**.
🔴 **THEN THE GROUND TRUTH LANDED** (`cad_drawings/stl/stl/`, 5 stem-matched pairs; truth reads back exactly as the
plan's §1.1 table, so it is the same corpus). Binding a boundary on each and converting to mm at the recovered scale:
**bound 1/5, CORRECT 0/5.** The one that bound — `normaldrawing_2` — gave **70.3 × 69.7 mm against a 762 × 220 part
(91 % error)**.
🔑 **This costs a claim I made earlier today.** §11's two-axis scale check was described as "what area ranking could
never do". On `normaldrawing_2` it bound a **663×657 px near-square** to two `70` callouts at **skew 0.009** — near
perfect agreement, on a detail view, at a scale with nothing to do with the part. **Consistency is necessary and
nowhere near sufficient**; nothing in the lane asks whether the bound candidate is *the part*.
**Four structural fixes moved the bound rate 1→2→4→5 of 39 today, and with truth in hand the lane scores 0/5. Every one
of those gains measured productivity, not correctness** — exactly what §5.3 warned when the full-ink variant returned
the ring's bore. Lane stays **default OFF**.
**▶ 2026-09-05 STL GATE RUN ON THE BOX — 0/5 NO-CAD, and the ONE correct read is blocked by a discarded guess.**
Report: `docs/factory/STL-GATE-ON-THE-BOX-2026-09-05.md`. VLM down: 5/5 NO-CAD in 68 s, all `vision_degraded`. VLM live
(GPU, 93 s, allocation released on exit — quota was down to **0.1 h**): **5/5 NO-CAD**, clarify codes change on 3 of 5
so the VLM is reached, but no solid is emitted on any.
🔑 **It is NOT five reading failures.** On **`complex_drawing_1` the PLATE is read exactly right — 495 × 660 × 6
against a truth of 495 × 660 × 6** — and it is refused because **none of its holes were placed**: the IR carries
`entities=[rect]`, **`features=0`**, one `extrude add`. Nine VLM hole-position dimensions target `h1..h9`, which do not
exist, so `build_tolerance_report` marks them `unresolved`, `_hard_dim_row` treats unresolved as hard, and nine of them
raise `dimension_mismatch` ⇒ no emit. A 495×660×6 plate with no holes is 1,960,200 mm³; the customer's part is
1,943,474 mm³ — **emitting it would have passed a bbox check and failed on volume, so the refusal is correct.**
🔴 **CORRECTION (same session):** I first reported the blocker as an `extent_guess` pair (2162.5 × 2370) that the
resolver had discarded by rank. **That was wrong.** The tolerance rows settle it: `plate.w`/`plate.h` both match, so
those guess rows are excluded by `verify`'s existing `conflicting_ids` logic exactly as designed and never reach the
hard check. **There is no mismatch-vs-rank bug, and the mismatch gate must NOT be loosened** — it stopped a hole-less
plate for a part that has holes, which is the false-ready this project gates against.
⚠ Config caveat: run without ingest/render/compile/mesh sidecars (ad-hoc Phase-0 API). All jobs stopped at
`needs_clarify`, upstream of emit, so those do not explain the result — but this is not the production stack.
**▶ 2026-09-05 ANSWERED — it was never 9 → 0. The reader dimensioned nine holes it never created.**
The raw VLM response (archived, `phase0-2026-09-05/complex1-vlm-response.json`) has: one `rect` 495×660 (exact), the
three plate dims, `d1..d9` targeting **`h1..h9`**, **no `features` key at all**, and its own
`clarify: hole_position — "Hole positions estimated"`. Recorded as `grammar=json_schema`, **`schema_violations=[]`**.
🔑 **Why the grammar passed it:** a JSON Schema constrains SHAPE. *"This string must equal an `id` defined elsewhere in
the same document"* is a **cross-field** constraint no JSON Schema can express — so a response can be perfectly
conformant and refer to nothing. The bounded arrays that fixed the 152-hole runaway cannot catch the opposite failure.
**SHIPPED (CPU-only, behaviour deliberately unchanged):** `sketchir_grammar.dangling_targets(doc)` — referential
integrity beside `violations()`, recorded on **every** qwen9b attempt (grammar or not: it is a property of the answer,
not of the serving build) · `verify._dimensioned_but_unmodelled(ir)` — dimensions targeting nothing now count toward
`expected_features`, beside the OCR-callout and CV-circle counters; the same evidence from a third source, the reader's
own dimensions. On the real IR the refusal now reads **`feature_count_underfit` — "calls out ~9 holes but only 0 were
modeled"** instead of only `dimension_mismatch` — "9 dimension(s) do not match resolved geometry". **Both are hard, so
the job still refuses — correctly**: a hole-less 495×660×6 plate is 1,960,200 mm³ vs the customer's 1,943,474. What
changes is that the operator gets the true reason and "N seen, M modelled" becomes measurable.
Gates: kernel **620/1** (pre-existing; +3 tests) · vision+api+eval **457/3** (same 3 pre-existing; +4 grammar tests).
A mutation guard pins that a correct flat plate — and a plate whose holes WERE placed — both stay silent.
**▶ 2026-09-05 WHY THE INK-HOLE LANE PLACED NONE: IT NEVER RAN.** Traced stage by stage on `complex_drawing_1`:
`part_face` → **None** (`faces=244`, `no_part_face`, **`below_band(best=0.00289)`** vs a 0.012 floor) · `dim_lines` →
**0** (`thin_runs_v=0`). `pipeline_a` gates the lane on `if face is not None`, so **the hole lane was not asked** — it
did not fail to place holes. The drawing says why: `complex_1` is a **hand-drawn fax** (SDR-SGA, 101 底板) at one line
weight whose dimension chains — 44.5, 120, 112.5, 105, 62.5 — are drawn **INSIDE** the plate outline, cutting the
interior into 244 regions. The loop lane does not rescue it either (best candidates 1186×196 aspect 6.05, and 229×688,
against a true 495/660 = 0.75).
**Chain, end to end:** hand fax, one weight, dimensions inside the outline → `part_face` None → `ink_holes` never runs
and (before this) **records nothing** → `ink_dimensions` 0 spans → the only hole evidence is the reader's nine
positions with no features → verify: 9 dimensioned, 0 modelled → refuse. **Correctly.**
**SHIPPED:** `pipeline_a` now returns an `InkHoles` carrying **`skipped_no_ink_face`** instead of `None` when the face
is missing — verified on the real page (`{'count': 0, 'notes': ['skipped_no_ink_face']}` where it previously said
nothing). Additive, behaviour-neutral; a synthetic fixture pins the state. Gates: vision+api+eval **458/3** (same 3
pre-existing), kernel **620/1** (pre-existing).
⚠ **What this does NOT fix:** the hole lane is **coupled to a face measured at 41 % on printed drawings, 30 % overall**
— every drawing where the face fails loses hole placement with it. Decoupling them (place holes from circle detection
within ANY boundary candidate, not only a thick-line face) is the next real change.
**▶ 2026-09-05 HOLE PLACEMENT DECOUPLED FROM `part_face` — the lane runs on 65/69 instead of 16/69, and places one
more hole set.** By the time the hole block is reached, `outline_bbox` is **whichever** boundary was found (vector ink,
face, or contour — the function has already returned when there was none), so a frame never needed the face. The face
now decides only WHERE THE CIRCLES COME FROM: face → its own hole candidates (`source=ink_face`); no face → the
boundary that WAS found + `circles.detect_circles` (`source=cv_circles`). Provenance recorded every run — a hole from
an enclosed face and one from a Hough circle are not the same evidence.
**Measured, page 1, live OCR:** `cv_circles` 49 files → **1** placed · `ink_face` 16 files → **0** placed · 4 files
reach no boundary at all. **Structurally right and worth one drawing.** The binding constraint was never the gate:
(a) **no scale** — `holes_from_ink` needs mm/px, and ≥2 dimension spans exist on only 45 % of the corpus; (b) **no
circles** — `detect_circles` finds **zero** on `complex_1` at every radius window from 0.010 down to 0.002. The
sharpest number is the second row: **where a face IS found the original path also places zero on all 16** — the hole
lane is not contributing on this corpus either way.
**Deliberately NOT tuned:** four Hough parameters would likely make circles appear on `complex_1`, and the STL gives a
bbox and a volume, **not hole positions**, so nothing could say they were the RIGHT circles. That is the pattern that
produced four doubled numbers and 0/5 today.
Gates: vision+api+eval **459/3** (same 3 pre-existing), kernel **620/1**. A mutation guard pins that a found face still
records `source=ink_face`, so the change cannot silently swap stronger evidence for weaker.
**▶ 2026-09-05 HOUGH TUNED AGAINST THE STL — NO SETTING WORKS; DEFAULTS LEFT UNCHANGED.**
🔑 **An objective was hiding in the ground truth:** `complex_1` is a flat plate at **99.1 %** of its bbox, so the
16,726 mm³ missing from 1,960,200 is what the holes removed — at t=6, **2,788 mm² of hole**, i.e. **0.853 % of the
plate**. That fraction is **scale-free**, so a detector can be scored with no mm/px. (Only this pair supports it: the
other four fill 1.5–61 % of their bbox, so their deficit is shape, not holes. **n=1**, stated where the numbers are.)
**The accumulator is a CLIFF, not a slope** (min_r 0.003, canny 50, sup 0.6): acc ≥105 → **0** · 100 → 5–6 (frac 0.21)
· 95 → 13–15 · 90 → 29–37 (frac **1.9**) · 85 → 54–72 · 70 → 124–174 · 60 → 241–264 · 30 → 431–468 (frac 48–55).
Target **0.00853**; the nearest non-zero setting overshoots **24×**, and by acc=90 the circles cover **1.9× the whole
plate**.
🔴 **The objective caught a coincidence that count-matching would have shipped:** at acc=90 the count is **37** —
squarely in the 35–50 the budget implies. The radii: diameters **193/345/495/743/902 px** (min/p25/median/p75/max),
while an M10 hole on this page is **41 px**. **Zero hole-sized circles.** They are arrowheads, text and dashed arcs;
the count match was chance.
**VERDICT: the Hough lane cannot be tuned into finding this drawing's holes** — every setting returns nothing or large
spurious circles, never a 41 px hole. Not a threshold to move: a detector not seeing the feature on a faint one-weight
fax. **Defaults unchanged** — lowering the accumulator would put dozens of wrong-size, wrong-position holes into a
manufacturing IR and `verify`'s volume check would compare a wrong solid against a right one.
Instrument archived: `phase0-2026-09-05/hough_tune.py` scores ANY detector against the STL's volume deficit — reusable
for whatever replaces Hough.
**▶ 2026-09-05 HOLE-MARK TEMPLATE MATCHER BUILT — 32 holes against a budget of 35.5 (90 %). First agreement with
ground truth all day.** Looking at `complex_1` at full res settles it: **a hole is drawn as a small ring with a
centre-mark CROSS through it**, ~20 px. That defeats both existing lanes by construction — Hough sees a faint broken
ring; the enclosed-region lane sees no round face because **the cross quarters the interior into four arcs**.
`vision/engineering_parser/hole_symbols.py` matches the stereotype: ring+cross template, normalised cross-correlation
over the ink, radii swept 0.75–2.0 mm, NMS. Switch `FACTORY_HOLE_SYMBOLS`, **default off**, registered.
**Scored against the STL's own volume deficit:** Hough @default → **0** · Hough @acc 90 → 37 but none hole-sized
(193–902 px, area 1.9× the plate) · **matcher → 32 inside the plate = 90 % of the 2,788 mm² budget.** On a 700×500 crop
with five holes it finds **5/5**, one false positive on `M10` text.
**Known weakness pinned, not tuned away:** text matches marginally (0.570 vs real marks 0.579–0.686; synthetic text
0.553 vs a 0.55 threshold). **Score alone does not separate a mark from text** — so the test asserts what IS reliable,
that **every real mark outscores the text**, which a caller with a callout count (`9-Ø4.5` promises nine) can use.
**TRUST:** position and count ONLY. The drawn ring is a legible symbol, not Ø10 — the diameter stays with the printed
callout, and a test asserts the record carries no diameter.
⚠ **n=1.** `complex_1` is the only flat plate of the five, so the only one whose volume deficit IS hole area. 90 % on
one drawing is a reason to continue, not a result — and hole POSITIONS remain unmeasured by anything we have.
Wired but OFF: `pipeline_a` prefers the matcher when the switch is on and records `source=hole_symbols`; otherwise the
Hough path is unchanged. Tests 13 in the hole suite (9 new for the matcher).
**▶ 2026-09-05 SWITCH ON, GATE RE-RUN — 0/5 UNCHANGED, AND THE REASON RECONTEXTUALISES THE WHOLE DAY.**
`FACTORY_HOLE_SYMBOLS=1`, all new lanes shipped to the box, VLM live, 93 s, allocation released. Still **0/5 NO-CAD**.
One thing DID change and it is mine: **`feature_count_underfit` now fires** on the two drawings whose readers
dimensioned holes they never placed — the truthful reason is live on the box.
🔴 **Why the switch could not have helped.** All five job records: **`extent_binding=False`, zero ink/pipeline_a
metadata keys.** That key is stamped in exactly ONE place — `ir_from_constraints.py:271`, on the IR **Pipeline A's
constraint path builds** — and it is absent on every pair. The surviving IR is the **VLM's** (metadata is all
`cv_*`/`fugu`/`hybrid`). **So the ink lane's output never reaches the emitted part on these drawings** — not the face,
the dimension spans, the holes, the loop candidates, nor the hole-mark matcher. They all feed `ir_from_constraints`,
whose IR loses to the model's on this path.
**What that means for today:** every lane improvement measured — sketch verdict, frame/table guards, multi-level
candidates, linear binding, decoupled hole lane, the matcher at 90 % of the STL budget — is real, tested, and **on a
path these five drawings do not take**. That is why four structural fixes doubled a bound rate and the gate never
moved. The lanes were measured against each other because those were the only numbers available; the STL gate was the
first measurement of what actually ships, and it says the two are not connected on this corpus.
**▶ 2026-09-05 WHY PIPELINE A'S IR LOSES: BECAUSE IT IS WORSE.** *(The skip described below is **gone as of 2026-09-14**; Qwen always looks.)*
That day `_finalize_pipeline_a` used Pipeline A's IR only when `pa.skipped_vlm`, set only when **all three** held:
`report.ok and qa.ok and combined_conf >= MIN_CONF (0.72)`. Replayed on all five with live OCR (CPU-only,
`phase0-2026-09-05/why_pa_loses.py`):

| pair | conf | verify.ok | Pipeline A plate | truth |
|---|---|---|---|---|
| complex_1 | **0.78** | None | **190 × 1110** | 495 × 660 |
| complex_2 | 0.70 | False (`synthetic_dimension`) | 101.6 × 370 | 600 × 480 |
| easy_1 | 0.40 | None | *no entities* | 186 × 80 |
| normal_1 | **0.81** | None | **57 × 50** | 1150 × 600 |
| normal_2 | **0.78** | None | **6 × 20** | 220 × 762 |

**The confidence gate is NOT the reason** — three of five clear 0.72 comfortably (0.78/0.81/0.78), so §11.3's
hypothesis was wrong. **Pipeline A's geometry is wrong on every pair**: on `complex_1` the model read 495×660 exactly
and Pipeline A read 190×1110; on `normal_2` a 220×762 part came out **6 × 20** — a thickness and a small callout taken
for the outline. Features are **0** on all five.
🔴 **This CORRECTS §11.** I reported the ink lane's output "never reaches the emitted part" and framed it as plumbing —
as if good evidence were being discarded en route. **Wrong.** It does not reach the part **because the IR built from it
is wrong**, and the gate correctly prefers the model's. Opposite implications: plumbing would mean the day's lane work
was already good and merely disconnected; this means the lane work must make the extents RIGHT before any of it can
matter. The chain is in today's own numbers: **no thick-line face (70 % of printed drawings) → no dimension BANDS →
extent falls back to a weak guess → wrong plate → verify/confidence decline it → the model's IR wins, and here it is
the better one.**
**▶ 2026-09-05 INK LANE SCORED ON EXTENT: 0/5, errors 68–97 %. The proxies are retired.**
Instrument: `docs/factory/phase0-2026-09-05/ink_extent_gate.py` — ~2 min for all five, CPU + live OCR, no GPU, no
goldens; orientation-independent like `stl_ground_truth.compare`.

| pair | ink lane plate | truth | error | face | spans | extent source |
|---|---|---|---|---|---|---|
| complex_1 | 1110 × 190 | 660 × 495 | **68.2 %** | no | 0 | `extent_guess`,`ocr_positioned` |
| complex_2 | 370 × 102 | 600 × 480 | **78.8 %** | no | **8** | `ocr_callout` |
| easy_1 | *(no plate)* | 186 × 80 | — | **yes** | 1 | — |
| normal_1 | 57 × 50 | 1150 × 600 | **95.0 %** | **yes** | 0 | `ocr_callout` |
| normal_2 | 20 × 6 | 762 × 220 | **97.4 %** | no | 0 | `ocr_callout` |

**0/5 within 2 %. Faces on 2/5. ≥2 spans on 1/5.**
🔑 **The failure is NOT missing evidence — it is the wrong evidence chosen.** Three of five bind at **`ocr_callout`,
rank 5**, the highest a printed number can have, and are still 79/95/97 % wrong: on `normal_2` a 762×220 part comes out
**20 × 6** — a thickness and a small callout promoted to the outline. `complex_2` has **eight dimension spans**, the
richest ink evidence of the five, and is still 78.8 % wrong. **And a face does not rescue it**: the two pages where
`part_face` succeeds give *no plate at all* and a 95 % error — **face coverage, the number this work optimised all day,
does not predict extent correctness.**
**This retires the proxies.** `part_face` coverage (30 %→41 %), loop-candidate counts, bound rate (1→2→4→5 of 39) are
all now measurable against the thing that decides whether the IR can win, and the answer is 0/5. They were not wrong to
build; they were wrong to steer by. This table is the replacement.
**▶ 2026-09-05 CALLOUT BINDING FIXED — the rank is now honest; the number is not yet right. Gate still 0/5.**
`_wxh_callout` returned the **first** `W×H` in a flat OCR blob, guarded only against a *following* hole mark. What it
actually matched: `57× 50` inside **`1150 - 57× 50×l80`** (a stock section — and the sheet's own **1150** is beside
it) · `6× 20` inside `I6× 20メ2` (OCR read the second `×` as katakana **メ**) · `101.6×370` inside **`2-口101.6×370`**
(two lengths of box section). All stock callouts, none an outline.
**Two guards, same shape as the `2x3-φ6` one already there, each pinned to a measured failure:** a **third dimension
term** after the pair (`×`/`メ`/`*` then a digit — or `l`/`I`, because OCR reads the 1 of `180` as a letter), and a
**count or JIS section mark** before it (`2-`, `口`, `□`). Mutation guard keeps `495 x 660`, `186 x 80 mm`, and
first-outline-wins. Kernel **625/1** (pre-existing; +5 tests).
**Effect, exactly:** all three flip `ocr_callout` → `extent_guess`; **the extents are unchanged** (370×102, 57×50,
20×6) and the gate is **still 0/5, 68–97 %**. Worth being precise about which half moved: **the evidence rank is now
honest** — a wrong answer at rank 5 outranks the positioned reading AND the model, while the same wrong answer at
`extent_guess` (rank 1) loses to anything better; the lane no longer claims a printed statement it does not have, which
is the property the whole ranked-evidence design rests on. **The extent is no better** — nothing here made a number
right, it stopped one from being falsely confident.
**▶ 2026-09-05 WHY 1150 IS MISSING: a bare-number sweep that runs ONLY when nothing labelled was found.**
Traced (`phase0-2026-09-05/trace_1150.py`): **OCR reads `1150` perfectly** (clean item, bbox) → **parsed dimensions =
3, values [57, 50, 3] — 1150 GONE** → the graph never sees it. The loss is at **parsing**:
`parse_dimensions_from_ocr` delegates entirely to `merge.parse_ocr_dimensions` (text-only; regions only attach bboxes),
which ends `if not dims and not _BUSINESS_FORM_RE...: <sweep bare numbers>`. The spurious `57×50×180` stock callout
matched W×H, so `dims` was non-empty, **the sweep never ran, and 1150/576/551/475 were all discarded** — while 57 and
50 survived *because they came from the stock callout*, and became the extent.
🔑 **The guard is backwards for the numbers that matter:** on an engineering drawing the EXTENTS are bare numbers
beside a dimension line, while labelled callouts are diameters, radii and gauges. Any sheet carrying a φ or t — i.e.
every real drawing — can never reach its own extents through this path.
**Removing `not dims` alone was tried, measured, REVERTED** (normal_1 95.0 % → 20.8 % but normal_2 97.4 % → 99.5 %
from a bare `1`, and it broke `test_workspace_publishes_evidence_before_emit` — on `120 x 80 t=10` the sweep re-added
the `10` the thickness pattern had already consumed). It proved the true extent is REACHABLE and named what a real
fix must do: (a) skip spans a labelled pattern already matched, (b) floor implausible extents, (c) be scored on
`ink_extent_gate.py` before landing.

**▶ 2026-09-05 THE BARE-NUMBER SWEEP, DONE PROPERLY — SHIPPED. The true width is now IN the IR; the gate is still 0/5.**
All three conditions met in `merge.parse_ocr_dimensions` (report §16): every one of the **seven labelled patterns**
records the character span it matched and the sweep **skips overlapping numbers** (so `120 x 80 t=10` stays THREE
dimensions — the exact break that forced the revert); **`MIN_BARE_LINEAR_MM = 3.0`** floors quantities and item indices
(the smallest true extent in the corpus is 80 mm); the `if not dims` guard is gone, so the sweep runs on every sheet
that is not a business form (that guard is untouched — a quotation's numbers are dates and phone numbers).
Measured on `ink_extent_gate.py`: complex_1 **68.2 % unchanged** · complex_2 **78.8 % unchanged** · easy_1 no plate ·
**normal_1 95.0 % → 20.8 %** (57 × 50 → **1150** × 475 against a truth of 1150 × 600 — the true width recovered) ·
normal_2 97.4 % → 165.0 %.
🔑 **normal_2's regression is NOT evidence against the sweep: `762` and `220` do not appear anywhere in that page's
OCR.** Its largest bare numbers are 2018, 702, 70, 30, 20, 6, 5, 3, and `2018` sits inside garbled text
(`王?ı5 I6. 2018 30 20`); `702` is plausibly `762` misread by one digit but is not `762`. 97 % wrong and 165 % wrong
are the same failure differently expressed — **an OCR quality problem, unfixable at this layer.** Tuning the sweep
until that row looks better would be tuning on noise.
**What this removes is a structural blindness:** before it, no drawing carrying a φ or a `t=` could reach its own
extents through the OCR path at all. **What it does NOT move is the STL gate — still 0/5**; 20.8 % is nowhere near
the 2 % bar, and `complex_1` (the one plate read exactly right) is still blocked on hole placement.
The residual normal_1 error is now a **partner** problem: 1150 is present and correctly chosen as the long axis, but
`bind_plate_extent` pairs it with 475 against a truth of 600.
Four new tests pin it, each named for the measurement that motivated it (bare extents surviving a labelled callout ·
the double-count · the floor · the business-form guard that stays).
**Two things the gate run surfaced that were NOT the sweep** (report §16.6): (a) the floor made
`test_a_corrupted_read_that_still_parses_is_only_caught_by_confidence`'s fixture obsolete — `"1 2D mm"` no longer
parses, so it moved to `"12D mm"` → linear 12.0, a STRONGER case (12 mm is plausible, so magnitude cannot reject it
either), reason recorded in the test's own docstring. (b) **A cv2 major-version bug:** `HoughLinesP` returns `(N,1,4)`
on OpenCV 4 and `(N,4)` on OpenCV 5; an ad-hoc env resolved 5.0.0 and **14 vision tests failed**, all four
`sketch_verdict` ones returning `unknown` with `error:IndexError` — the fail-soft `except` turned a hard
incompatibility into a **silent downgrade**. `sketch_verdict.angle_spread` now reshapes instead of indexing
`[:, 0, :]`. Two pre-existing sites carry the same assumption and are LEFT ALONE (correct under the pin) but recorded:
`view_segment.py:413`, `circles.py:208`. 🔑 A lane that catches broadly needs an `available` flag (as `hole_symbols` and
`ink_loops` have) — `sketch_verdict`'s `unknown` currently means both "ambiguous page" and "broken lane".
Gates: kernel **629/1** · vision **417/3** · api **10/0** · eval **42/0** · `git diff --check` clean — every failure
pre-existing (`phi_misread_as_o_space`; `repair_disk_bolts_center_origin_frame` + 2 Spark-GPU warm tests). The
`cv_live` one was proven independent twice: it fails identically with `merge.py` at HEAD, and its `ocr_bolt_pcd_source`
comes from `hole_pattern.py`'s own `_PCD` regex in a module that imports nothing from `merge`.
**NEXT:** (1) §7 item 2 — 10 golden stubs with hole POSITIONS (hole lane only). (2) GPU quota spent (~0.1 h): next
box run needs the weekly reset.

**▶ 2026-09-05 THE PARTNER BINDING ON normal_1 — THREE STACKED DEFECTS FIXED; 95.0 % → 14.0 %, AND THE STL IS NOT THE
DRAWING'S PART.** Report §17. The "partner" premise was half right — reading the page found three defects on top of
each other:
**(1) The outline was not the part.** `part_face` picks the largest enclosed face, and it picked the **dimension block
BELOW the plate** (area 0.0419 vs the plate's 0.0381) — the empty box the `100|475|475|100` row, the `1150` row and
their extension lines enclose. 🔑 **Area systematically favours annotation over geometry: a dimension block is empty by
construction, a part's interior is eaten by holes, centrelines and leaders.** The width still read 1150 — purely because
the block spans exactly the part's width. A correct number from a wrong outline. Fixed by the drawing's own convention:
**JIS draws an outline heavy (0.5–0.7 mm) and dimension/extension/leader lines thin (~0.25 mm)**, and that survives the
scan — block 0.508 mm vs plate 0.711 mm. `part_face` now measures the stroke width of the ink BOUNDING each candidate
(dilate the face, subtract it, read the distance transform where the ring meets RAW ink) and **weight leads, area only
breaks ties**. The existing `_stroke_width` could not do this: it samples 4 edge midpoints of the already-OPENED mask,
and the opening normalises the very difference being measured. Measured on all 5 pairs: **one changed, wrong → right**;
easy_1 byte-identical, the other three still find no face.
**(2) The overall width was outside the band.** With the plate as the outline, `1150` sits 0.67 of the plate's height
below it (`MAX_GAP`=0.35), so the lane bound the chain term `475`. 1150 is 0.5 % off centre; everything that must NOT be
caught out there is 46–105 % off. But centring alone is refuted by the repo's own fixture (`far`=911, dead centre, 0.48
out, exists to be rejected). 🔑 **What separates them is the STACK: a drawing puts the overall OUTSIDE the chain that
details it, so an outer row exists only where an inner one does.** A far row is admitted only when essentially centred
(`FAR_CENTER_TOL`=0.10), within `FAR_GAP`=1.00, **and the same side already carries a near row**. Near band untouched.
**(3) The height bound a Ø13.** The plate's real height dims (550, 215, 200) are **rotated text the OCR never returns**;
the band contained `13` from a handwritten `Ø13` whose Ø the OCR dropped and §16's sweep admitted as a linear. Two
narrow changes: a **scale from ONE bound axis + the outline's pixels** (3 of 5 sheets bind no dimension LINE, so `scale`
was None and the measure-the-other-axis path never ran; recorded `cv`, below any read number); and **a gross
disagreement is not a disagreement** — the existing check already NOTICED it (`height_disagrees_with_scale:13.0_vs_515.9`)
and only wrote a note by design, but 13 vs 516 is a factor of 40, evidence the value dimensions something else, so
beyond `GROSS_SCALE_FACTOR`=2.0 the axis falls back to the measurement. Ordinary disagreement still stands, pinned.
**MEASURED:** normal_1 **95.0 % → 20.8 % → 14.0 %** (1150 × 516) · complex_1 68.2 → **65.3 %** · normal_2 165.0 →
**90.2 %** · complex_2 78.8 % unchanged · easy_1 no plate. **Three improved, none regressed. Gate still 0/5.**
🔴 **AND THE CORPUS ITSELF:** normal_1's drawing states **材料 3.2t** and dimensions 1150 × 550, but its STL is
`bounds=[1150, 600, 191] vol=2,030,493 bbox fill=**0.015**` — **a flat plate cannot fill 1.5 % of its bbox**, and 3.2
appears nowhere. Compare complex_1, a genuine pair: `[660, 495, 6]`, fill **0.991**. The handwritten note at the sheet's
foot (`[ 57×50×100 -3本`, `L 57×40 -1本`) says what the 191 mm is: **the STL is an assembly/formed part, not this
blank.** Against the DRAWING's 1150 × 550 the lane now reads 1150 × 516 — **6.2 % under, not 14 %**. Only complex_1 and
easy_1 have STLs whose bbox is a flat plate's at all; the 2 % bar is only meaningful on those two.
**The residual 6.2 % has one visible cause:** the **4-ピアス leader crosses the plate's top-left corner**, severing it
and taking ~99 px off the face's top (at a 0.76 mm kernel the face is whole → 555 mm, within 1 % of the drawn 550). Not
chased: raising the global opening kernel is the lever `PHASE2-INK-LANE-DIAGNOSIS` already measured and refuted, and
healing a severed face is a separate change.
Gates: kernel **635/1** · vision **420/3** · api **10/0** · eval **42/0** · `git diff --check` clean — every failure
pre-existing. 9 new tests, each named for the measurement behind it.
**NEXT:** (1) heal a face severed by a leader (the 6.2 %). (2) §7 item 2 — 10 golden stubs with hole POSITIONS.
(3) GPU quota spent (~0.1 h): next box run needs the weekly reset.

**▶ 2026-09-05 FOUNDER DIRECTIVE — ALWAYS EMIT, NEVER CLAIM. The pipeline now ALWAYS produces 3D CAD; 0/5 → 4/5.**
Report §18. **The directive:** no stage may stop CAD generation; what it cannot resolve it POINTS OUT for the human in
the loop to settle. **Why the old behaviour was wrong:** the box run was 0/5 `NO-CAD` — five jobs, five operators handed
a clarify list and **no geometry to check it against**. A blocked job gives a human nothing to correct. 🔑 **This
REVERSES the recorded rule "sketch uploads must never show misleading placeholder 3D CAD — surface needs_review
instead".** That rule was right about exactly one thing: an EMPTY solid shown as a draft. A flawed solid that names what
is wrong with it is not a placeholder.
🔑 **The enum split was already right and one answer was being used for both questions:** `JobStatus` is LIFECYCLE (did
the work run) and `JobReadiness` is MANUFACTURING CONFIDENCE. A blocked job short-circuited the LIFECYCLE to
`needs_clarify`, which is what killed the geometry. Now the lifecycle always runs to `ready` and **readiness carries the
honesty** (`review_required`); `quote_ready` additionally requires `job.clarify` empty, so a model can never be CLAIMED
manufacturable while a worklist stands.
**Three gates opened:** `pipeline_a` (an unresolved workspace returned an IR with NO entities → continues to Base
Feature, workspace codes ride along) · `factory_pipeline` (a blocking code returned before emit → verify still runs and
its report is KEPT on the model, then the run emits) · `api/main` (`if not hitl_emittable and review_block: return` →
the HITL-emittable path is now the default; the operator CORRECTS a model instead of unblocking its generation).
**The one refusal left** — `clarify_policy.NO_GEOMETRY_CODES` (no_entities · invalid_ir · emit_failed · emit_empty ·
extrude_height): nothing can be modelled from nothing. 🔑 Deliberately NOT the same set as `_HITL_HARD_CODES`, and the
difference is load-bearing: that set asks *what can a sign-off not wave away* (a fabricated dimension belongs there),
this one asks *is there a solid at all* (a fabricated dimension answers YES). `synthetic_dimension` was in both at
first — which would have refused **4 of the 5 pairs** — caught by the probe before it landed.
**MEASURED (deterministic lane, no VLM):** a solid is built for **4/5** against **0/5** before — complex_1 190×229×3.8 ·
complex_2 370×102×2.0 · normal_1 1150×516×10.3 · normal_2 70×75×1.4, each carrying its worklist; easy_1 yields no IR
here but in production falls through to PixelRAG retry then the VLM (not exercised — GPU quota spent). Those numbers are
still mostly wrong (§17.4 measures how wrong) — **that is the point, not an argument against it: the operator can now
SEE the 190×229 and fix it, where before they saw nothing.**
**PROVEN THROUGH THE REAL APP:** `api/tests/smoke_always_emit.py` via `/jobs/from-ir`, **13/13** —
`status=ready readiness=review_required clarify=['feature_count_underfit']`, never quote_ready, defect named, clean job
unaffected, empty IR still refused, `FACTORY_ALWAYS_EMIT=0` restores the old behaviour.
🔑 **Two findings on the way, both worth keeping.** (a) The first smoke INJECTED a clarify code and it vanished:
`/jobs/from-ir` re-derives clarify from verify on every operator-submitted IR (`_refresh_verify_on_operator_ir`) —
correct, an operator must not hand the pipeline its own clarify list. The test premise was wrong, not the code; the
fixture now earns a REAL blocker. (b) The first cut fell straight through the blocking branch and
`test_pipeline_characterization` failed (`verify_ok: None`, `verify_issues: []` vs a golden expecting `False` /
`['feature_count_underfit']`). That file says *"if the refactor changes an output, that is a finding, not a test to
update"* — and it was right: falling through had **dropped the verify report from the model**, which under this
directive is the worst thing to lose, because the verify findings ARE the worklist. The branch now always verifies and
keeps the report before emitting.
Switch `FACTORY_ALWAYS_EMIT` (default ON) makes it reversible. 7 new policy tests + the 13-check smoke.
Gates: kernel **642/1** · vision **420/3** · api **10/0** + smoke **13/13** · eval **42/0** · `git diff --check` clean —
every failure pre-existing.

**▶ 2026-09-05 THE DIMENSIONS WERE NEVER MISSING — THEY WERE UPSIDE-DOWN. First pair the pipeline reads correctly.**
Report §19. Chasing "3 of 5 drawings find no part face" went three steps and landed somewhere better:
**(1)** the failing pages do not fragment and are not small — **the outline LEAKS** (background component 0.91–0.97 of
the page and containing the part's interior; 0.80 on the one that works). **(2)** Sealing does NOT fix it
(`seal_sweep.py`, 0→2 mm: aspect never converges — complex_1 runs 0.443→0.916→0.307→1.205; two pairs find no face at
any radius). 🔑 And **easy_1's "working" face is wrong too** (aspect 0.953 vs truth 2.325) — **the ink lane finds the
correct part on 1 of 5 drawings.** **(3)** Looking at the drawing explained it: complex_1 is a faint fax with **NO LINE
WEIGHT HIERARCHY** — outline drawn the same weight as the dimension lines, chains running through the part. **The
premise the whole ink-face lane rests on does not hold on this corpus.**
🔴 **THEN THE REAL ONE: the extents are not read at all** — 660, 495, 600, 480, 762, 220 absent from their own drawings'
OCR. They sit on **vertical** dimension lines, written as rotated text, and the OCR reads the rotation the wrong way
round. The regions ARE found with correct boxes: `099` at h/w 2.2 → rotated 180° = **`660`**. 🔑 **`991` and `911` — the
values the 2026-09-04 re-score blamed for a 495×660 part reading as 991×911 — are vertical dimensions read upside-down.
They were never noise.** Measured: normal_1 `OGG`→**550** (the height §17.3 wrote off as unreadable) · `ISć`→551 ·
`00ż`→200 · `９ＴＧ`→215; complex_1 `099`→**660**; easy_1 + normal_2 have zero tall regions.
**BUILT** `vision/engineering_parser/vertical_text.py` (+21 tests, every case a real corpus read). 🔑 **The accept rule
is a drafting fact, not a threshold: a dimension is NEVER written with a leading zero** — which is exactly what
separates `099` from `660`, both otherwise well-formed digits. A rotated read replaces the original only when it is a
dimension and the original is not, so `'991'→'-'` correctly KEEPS 991 rather than losing a value. Second finding on the
way in: `parse_dimensions_from_ocr` takes VALUES from the whole-page string and uses regions only for bboxes, so a
corrected region alone changes nothing — `rewrite_ocr_text` carries each correction into the text in place.
**MEASURED:** normal_1 **14.0% → 8.3%**, extent now **1150 × 550** from **`ocr_positioned`** (a number that was READ,
rank 5) instead of `cv` (measured off the pixels, rank 4). 🔑 **1150 × 550 is EXACTLY what the drawing states — against
the drawing's own dimensions the error is now ZERO**; the residual 8.3% is entirely the §17.5 STL mismatch (that STL is
1150×600×191, an assembly, not this 3.2t blank). **The first pair the pipeline reads correctly.** The other four are
unchanged — complex_1 has no part face, so its recovered `660` has nowhere to bind.
Gates: vision **441/3** (+21) · kernel **642/1** · api **10/0** · eval **42/0** — every failure pre-existing.

> 🔴 **CORRECTION 2026-09-06 — THE BLOCK ABOVE IS WRONG (report §20).** `vertical_text` solves a problem that existed
> only in the MEASURING INSTRUMENT. `factory_ocr.DIRECT_OCR_ORIENTATIONS` defaults to **`"0,90,270"`** and
> `direct_ocr_text` sends it on every call — but **`ink_extent_gate.py` and every `phase0-2026-09-05/` probe sent
> `language` alone.** With the parameter restored the OCR reads all of it unaided: `660`, `550`, `215`, `200` all come
> back and `099` never appears. Re-scored with the harness fixed, the extent gate is **byte-identical with the lane on
> and off**. Default flipped to **OFF**; the module is kept and tested for an OCR endpoint that cannot be told to try
> orientations, and must never again be defaulted on for a win a correctly-configured service already delivered.
> 🔴 **Every extent-gate number in §13–§19 was measured against an OCR configured worse than the product's.** Honest
> re-run: complex_1 **65.3%** · complex_2 **78.8%** · easy_1 no plate · **normal_1 95.6%** (51 × 40, not 8.3%/1150×550)
> · **normal_2 99.1%** (was 90.2%). **The §19 headline does not survive** — `1150 × 550` was an artifact of a degraded
> OCR returning 30 regions, four of which the lane happened to curate.
> 🔑 **THE FINDING THAT REPLACES IT: the extent binding gets WORSE when handed more, and more correct, OCR.** 30 regions
> → 14% error; 42 regions *including the true height* → 96% error. No OCR change fixes that — `bind_plate_extent` is
> out-voted by callouts as the region count rises, and §17.2's `_wxh_callout` guard misses `L 57×40` because production
> tokenises it differently. **That is the defect worth chasing**, and it was invisible while the gate ran on a thinner
> OCR. `ink_extent_gate.py` now sends the production orientations and says why.
> 🔑 **Method lesson:** a harness must be configured like the product it measures. This lane recovered exactly the
> numbers a human can see on the page, with a principled accept rule and 21 green tests — none of which was evidence
> the pipeline needed it. No test could have caught this; every test was consistent with the harness, and the harness
> was wrong. What caught it was being asked where the numbers come from.

**▶ 2026-09-06 THE FIVE DRAWINGS THROUGH THE REAL CONTAINER — 0/5 → 4/5 WITH SCAD+STL+STEP+DXF.** Report §21.
Rebuilt `shinrai-factory-cad` from today's tree with `FACTORY_DIRECT_OCR_URL` + `FACTORY_DIRECT_OCR_ORIENTATIONS`
(both now wired in `deploy/product/docker-compose.factory-cad.yml`, empty by default). API, always-emit gates,
deterministic lane, **compile** and **render** all real; VLM/ingest/Spark down.
🔴 **FIRST RUN WAS 0/5 AND CONTRADICTED §18's in-process claim of 4/5.** Two defects only the container could find:
**(1) A fail-soft path that was not fail-soft.** `_render_pdf_pages_for_job` caught `(ConnectError, ConnectTimeout,
ReadError)`; the down ingest sidecar raised **`RemoteProtocolError`** for 3 of 5 drawings, which went straight past the
fallback and killed the job in ~5 s with "Server disconnected without sending a response" and no clue as to the call.
Now `except httpx.TransportError` (the base class) — every transport failure means the same thing here. Traceback is
now logged; the missing one cost two rebuilds.
**(2) 🔑 ALWAYS-EMIT NEVER REACHED THE PATH USERS USE.** The upload path promotes to CAD through ONE condition that
required verify to pass **and no clarify at all** — and `_finalize_job_from_ir_inplace`, where §18 implemented the
directive, is reachable only through it. So every job with an open question still stopped with no geometry.
**`/jobs/from-ir` got the directive; `/jobs` did not — and the smoke passed 13/13 because it tested from-ir.** The path
that was easy to test was tested; the path users actually use was not. Same shape as §20: the instrument agreed with
itself.
**SECOND RUN — 4/5 emit SCAD+STL+STEP+DXF**, all `ready` / `review_required`, none `quote_ready`, each with a named
defect: complex_1 **660** × 350 (width EXACTLY right, truth 660×495) · easy_1 282×230×8 · normal_1 576×551 ·
normal_2 702×94×2. The fifth (complex_2) is refused **correctly** — `no_entities` is in `NO_GEOMETRY_CODES`, so §18's
honest boundary works on a real drawing, not just a fixture.
⚠ **This does NOT show accuracy** — none would pass the 2 % gate (576×551 for a part the drawing dimensions 1150×550).
The directive was never about accuracy; it is about the operator getting a model and a defect list instead of a
refusal, and that is now true on the real path. VLM down throughout, so the vision fallback stays unmeasured.
Gates: api **10/0** · always-emit smoke **13/13** · `git diff --check` clean.

**▶ 2026-09-06 ACCURACY — THE FIRST CUSTOMER DRAWING READ CORRECTLY, END TO END.** Report §22.
`normaldrawing_1` now leaves the real container as **1150 × 550 × 3.2 — every dimension exactly as the sheet states**,
with SCAD+STL+STEP+DXF. Five defects, each found by measuring:
🔴 **(1) The direct-OCR rescue threw away every bounding box.** `direct_ocr_text` returned joined text only, so a
rescued job reached the pipeline with words and **NO positioned regions** — `positioned_linears` yielded nothing,
`bind_plate_extent` had no candidates, and the extent fell to the two largest linears (normal_1's **576 × 551** = the
R576/R551 RADII). 🔑 **Every positional lane in this report was dead in production because the boxes never arrived.**
**(2) A confidence gate discarded the only real reading.** *(Dated 2026-09-06. **Superseded 2026-09-14:** Qwen always looks; that skip is gone.)* Pipeline A was kept only if it cleared
a confidence threshold — a gate whose ONLY job was to decide whether a VLM call was worth making. When the VLM
then fails it has thrown away the sheet's only deterministic read. Now a degraded VLM falls back to Pipeline A — but
only when **grounded**, and both halves are measured: extent from `ocr_positioned`/`ink_span` (admitting `ocr_callout`
replaced normal_2's 702×94 with a stock note's `20×2`) AND outline from `ink_faces`/`vector` (admitting `contour`
replaced complex_1's correct **660** with 190×229).
**(3) The W×H callout no longer wins by default** — `_plate_dims` took it and RETURNED; the positioned binding was
consulted only when no W×H existed. A race, not a comparison — which is exactly why better OCR made it worse.
**(4) The gauge is legible only to a CROP.** `材 料：3.2t` never appears in a whole-page read at ANY resolution (200/300/
400 measured). 🔑 **Raising global DPI makes things WORSE** — complex_1 loses its 660 at 300, normal_1 fails outright at
400 (14612×10378). What the page pass lacks is not pixels but PROPORTION. `material_reread` finds the block by its
FURNITURE (`量：3枚`, `備考`) because the material line itself reads `178：係`, then harvests with the existing parser,
falling back to decimals that land on a **stock gauge** (3.2 is stock; the `3` of `3枚` is 6.7 % off and refused; `No1`
is an integer and refused). Measured: **2 correct, 3 abstain, 0 wrong.**
🔑 **(5) TWO INTERACTION BUGS ONLY THE END-TO-END RUN COULD FIND.** (a) The gauge UNDID the callout fix: appending
`t=3.2` to `ocr_text` put a `t=` inside the 40-char window `_wxh_has_outline_context` reads, handing the stock-note
callout the context it lacks — plate went straight back to 51×40. Now threaded as a VALUE. (b) The crop landed nowhere
in the container: `_units_per_px(image_path)` measures from the UPLOADED PDF (72/200) while direct-OCR regions are in
the RENDERED PAGE's pixels, so boxes were scaled 2.78× and missed the sheet. Both re-read lanes now measure from
`selected_pages[0]`. **Invisible locally, because the harness passes the PNG** — the same class of error as §20.
**WHERE ACCURACY STANDS:** normal_1 **1150×550×3.2 exact** · complex_1 **660** × 350 (width exact) · easy_1 282×230×**8**
(gauge exact) · normal_2 702×94 wrong · complex_2 refused (`multi_part_drawing`,`no_entities`). 4/5 emit
SCAD+STL+STEP+DXF, none quote_ready, each carrying its defects.
⚠ **This is NOT "good accuracy" — one of five is right.** What changed is that the readings are GROUNDED: what is right
is right because it was read from where it sits on the page, and what is wrong is wrong visibly rather than lost in a
fallback. The remaining errors share one cause (§19.1): **the ink-face lane finds the correct part on 1 of 5 sheets**,
because this corpus is faint faxes with no line-weight hierarchy — no face means no positions means nothing above helps.
Gates: kernel **646/1** · vision **453/3** (+12) · eval **42/0** · api **10/0** — every failure pre-existing.

**▶ 2026-09-06 THE OUTLINE LANE — THREE PREMISES MEASURED, NONE GOOD ENOUGH TO BUILD ON. STOPPING ON PURPOSE.**
Report §23, instrument `phase0-2026-09-05/outline_survey.py`. Scored by the outline's ASPECT vs the STL's — scale-free,
so it tests SHAPE without depending on any number being read:
**A** thick-ink enclosed face (today's lane) **0/5** · **B** the rectangle the outermost dimension lines bound **1/5** ·
**C** the largest rectangle whose four sides are inked **0/5**.
🔑 **B is the one worth pursuing and it is blocked by its DETECTOR, not its premise** — a dimension's extension lines
terminate ON the part's edges, so two perpendicular spans bound it by construction; it is right where it fires
(complex_2 1.414 vs truth 1.250) and `detect_dimension_lines` returns **0 spans on three of five sheets**.
**C has plenty of structure and still picks wrong** (13–27 horizontal, 11–17 vertical ruled lines on 4/5): on a sheet
whose dimension chains are themselves long ruled lines, "biggest inked rectangle" describes a dimension frame at least
as often as a part. normal_2 has almost no long lines at all (2 h, 3 v).
⚠ **Survey flaw, stated because it changes a row:** normal_1's truth aspect (1.917) comes from the STL that §17.5 showed
is NOT this drawing's part. Against the DRAWING's 1150 × 550 (aspect 2.09) lane A's 2.237 is 7 % off, not 17 %. Does not
rescue the result — A is still wrong on the other four.
🔴 **WHY THIS STOPS HERE.** Five pairs, two with STLs that do not describe their drawing (§17.5, §21.4). That is not
enough ground truth to CHOOSE between outline premises, let alone tune one — and this session already produced
`vertical_text` (§19→§20): principled, 21 green tests, solving a problem that existed only in the harness. A fourth
premise against this corpus is the same bet with a bigger stake.
**UNBLOCKER:** the 15–20 verified pairs of `CUSTOMER-STL-PAIRS-REQUEST-2026-09-05.md`, drafted and waiting. With them,
pursue **B** — sound premise, weak detector, bounded problem, clear success measure.

**▶ 2026-09-06 `detect_dimension_lines` FIXED — the premise was sound, the INPUT was empty. 1/5 → 5/5 sheets.**
Report §24, instrument `phase0-2026-09-05/dimline_probe.py`. The detector searches the ink `thick_ink` classed as THIN —
the same split §19.1 showed does not exist on a fax. 🔑 **normaldrawing_1's thin mask is 0.00 % of the page**
(complex_1 0.19 %, normal_2 0.26 %): **the lane was not failing to find dimension lines, it was handed an empty image
and correctly found nothing in it.** The same logic on full ink finds 31–47 candidates per sheet.
**FIX:** when the thin pass returns fewer than `MIN_THIN_LINES`=2 (one per axis is the minimum that bounds a rectangle),
run again on all the ink. It can only ADD — it runs only where the lane returns nothing today.
🔑 **That breaks a real invariant the repo already tested** (`test_thick_outline_edges_are_never_dimension_lines`): on
full ink a rectangle's 4 edges each have a perpendicular run at both ends, so the part reads as 4 dimension lines. The
discriminator is the drafting convention and it is visible in the file's OWN fixture — **an extension line CROSSES its
dimension line; a part's corner terminates at it.** Width dim at y=640, extensions 610–660 → crossed; part top edge at
y=200, sides 200–600 → one way only. So the full-ink pass requires crossing (`_crosses`); the thin pass keeps `_touches`
unchanged, so a well-weighted drawing behaves exactly as before.
**MEASURED:** complex_1 0→**12x 14y** · easy_1 1x0y→**7x 6y** · normal_1 0→**13x 16y** · normal_2 0→**1x 1y** ·
complex_2 unchanged (thin worked). **Pages with BOTH axes spanned: 1/5 → 5/5.** Crossing cuts raw counts (31→12, 35→13)
while keeping both axes everywhere — what a stricter test should do.
⚠ **THE END-TO-END EFFECT IS NOT MEASURED.** The host OCR (:8829) went down mid-session and has not returned, so neither
`ink_extent_gate.py` nor the container run could be re-run. Spans feed `bind_spans`→scale→extent and more spans could
give a worse scale as easily as a better one — §20 is the standing reminder. **This claims exactly one thing: the
detector now has input, on 5 sheets instead of 1.** Whether that improves the extent is blocked on the OCR service.
Gates: vision **457/3** (+4) · kernel **646/1** — every failure pre-existing.

**▶ 2026-09-06 THE DIMENSION-LINE FIX, MEASURED: capability restored, accuracy UNCHANGED.** Report §25. OCR came back.
🔴 **The first run made things WORSE** — exactly the risk §24.4 named. normal_1 **8.3 % → 71.7 %**
(complex_1 65.3 → 44.1). The trace is unambiguous: `width=475.0 source='ink_span_full'` +
`height_rejected_vs_scale:550.0_vs_169.6`. **A fallback span bound the chain term 475 to the outline's own width,
overruling the band's correct 1150 — and the scale that followed made §17.3's gross gate throw away the correct 550 as
well. One weak span cost BOTH axes.**
🔑 **Ranking it lower was NOT enough:** the span-edge rule in `bind_plate_extent` **assigns** width/height directly,
and an assignment never reaches the resolver where `_EVIDENCE_RANK` would have had its say — demoting the source alone
took normal_1 from wrong to **no plate at all**. The power is now split at the point of use: an unverified span may
**fill** an axis, never **replace** what a band read; and it may set the **scale** only when neither axis was read
(which is complex_1's case, and where its 44.1 % came from).
**MEASURED, extent gate + container:** complex_1 65.3 % / 660×350 · complex_2 78.8 % / refused · easy_1 no plate /
282×230×8 · **normal_1 8.3 % / 1150×550×3.2** · normal_2 86.8 % / 702×94×2. **4/5 emit SCAD+STL+STEP+DXF — IDENTICAL
to before §24.**
⚠ **So the dimension-line fix is NEUTRAL end to end**: it regresses nothing and improves nothing yet. What it bought is
CAPABILITY, not accuracy — spans exist on 5 sheets instead of 1, so §23's premise B (sound logic, starved detector) now
has input. Whether that premise pays needs the corpus §23.3 asks for, not another pass over these five.
Cost: normal_1's job went ~80 s → 122 s and its record grew enough that polling `GET /jobs/{id}` can exceed a 60 s read
timeout; the runner now retries a slow poll instead of calling it a failed job.
🔑 **A detour worth recording:** the container read **0/5** for one run and none of it was the code — the OCR came
back from its outage bound only to `192.168.2.69`, so `host.docker.internal:8829`, reachable from the container earlier
the same day, no longer was. The rescue failed instantly and SILENTLY into its own fail-soft `except`, and every job
lost its regions. **Twice now (§21.2, here) a lane's fail-soft silence has cost a debugging cycle** — fail-soft is
right, but its note must say which endpoint and which error, not nothing.
Gates: vision **457/3** (+4) · kernel **646/1** · eval **42/0** · api **10/0** — every failure pre-existing.

**▶ 2026-09-06 A RESCUE THAT GIVES UP NOW SAYS WHICH ENDPOINT AND WHICH ERROR.** Report §26, `vision/rescue_log.py`.
Twice in one day a fail-soft rescue returned its empty value in SILENCE and cost a debugging cycle: §21.2 (the ingest
sidecar accepted the connection then dropped it — `RemoteProtocolError` past a catch listing three other transport
errors; 3/5 drawings dead in ~5 s, two rebuilds to find) and §25.4 (the OCR came back bound only to `192.168.2.69`, so
`host.docker.internal:8829` no longer resolved from the container; every job silently lost its regions, container read
**0/5**, the fix was one URL). 🔑 **Catching broadly is right — a rescue that raises turns a degraded job into a failed
one. Returning in silence is not.**
`note_rescue_failure(lane, endpoint, exc)` reports the first of each distinct (lane, endpoint, error) in full and counts
repeats, reporting again at 10/100/1000 — so a page whose 40 crops all fail costs **2 lines, not 40** (`material_reread`
and `callout_reread` issue one call per region, which is why a bare print was not enough). §25.4 reproduced now reads:
`[factory] direct_ocr: giving up on http://host.docker.internal:8829/ocr — ConnectError: [Errno 11001] getaddrinfo
failed`. `rescue_failures()` returns the same as data for the job record.
**Wired into:** `direct_ocr_text`/`direct_ocr_items` · the Unlimited-OCR and Qwen doc lanes · `callout_reread` ·
`vertical_text` · `material_reread` · and all three crop readers' page-open. Healthy path unchanged and still quiet:
the same call on the working URL returns 145 chars / 42 regions with `rescue_failures() == []`.
🔑 **The property that matters most: the reporter can NEVER become the failure.** It runs inside an `except`, so if it
raised it would take down the very job the catch protects — its body is wrapped, and a test passes it an exception whose
`__str__` raises to prove it.
Gates: vision **466/3** (+9) · kernel **646/1** · eval **42/0** · api **10/0** — every failure pre-existing.

**▶ 2026-09-06 THE REAL Qwen3.5-9B ON THE H200's CPU — THE STL GATE OPENS: 1/5, complex_drawing_1 EXACT.** Report §27.
🔴 **CORRECTION: the server was reachable all along.** `ssh h200` failed only because the config is at
`~/.ssh/config.txt`, not `~/.ssh/config` — and **`192.168.2.69`, which this report has been calling "the LAN OCR
machine", IS `hcd-dept-h200`.** The OCR was on the server the whole time. On it already: `Qwen3.5-9B-Q4_K_M.gguf`
(5.68 GB) + `mmproj-F16.gguf` + `~/llamacpp/llama-server` + `~/cudalibs` + `gpurun`, **128 cores / 1 TB RAM**.
**WHY CPU:** `gpurun --status` = **0.1 GPU-h of 90/week remaining**. The existing `h200-start-qwen9b-8009.sh` runs under
`gpurun`, so with the budget spent the vision lane has nowhere to go — and the laptop alternative is worse (no NVIDIA
GPU at all). New `ops/h200-start-qwen9b-cpu.sh`: same approved weights, no `gpurun`, `-ngl 0`, `--host` for the LAN, and
🔑 **the GPU script's "no usable GPU found" assertion INVERTED** — there it is fatal (an allocation serving from CPU at
~60× cost); here it is simply true. Measured: healthy in 9 s, ~286 tok/s prefill, **94 s per vision call**; timeouts set
from that (`VISION_TIMEOUT` 300→1800, `PIPELINE_TIMEOUT` 1800→5400).
🔑 **TWO GATES STOOD BETWEEN A LIVE MODEL AND THE PIPELINE.** The first run finished in 4 min with the server logging
NOTHING, and the job record explained it: `vision_degraded: True`, `pipeline_a_preferred_over_degraded_vlm: True` —
§22.2's fallback was catching a VLM that had never been tried. `extract_sketch_qwen9b` calls
`ensure_factory_vlm_ready()` first, which returns `spark_token_missing` whenever a Spark base URL is set; its own
docstring says a legacy `:8009` URL should return `spark_ensure_skipped`, but only when the base is UNSET — and the
compose could not express that: **`${VAR:-default}` substitutes the default for an EMPTY value too, so Spark could
never be turned off by configuration.** It has to be, because the same weights also run behind a plain llama-server.
Changed to `${VAR-default}` → gate returns `(True, 'spark_ensure_skipped')` and the call goes out.
**MEASURED vs the STL:** **complex_drawing_1 660×495×6 = truth 660×495×6 — 0.0 %, EXACT** (was 660×350) · easy_1
72×54×8 **61.3 %** (was 187 %) · normal_1 1150×550×3.2 unchanged (exact vs its drawing; its STL is the §17.5 mismatch) ·
normal_2 110×110 **89.6 %** (was 57 % — regressed) · complex_2 still refused. **STL gate 0/5 → 1/5.**
🔑 **The pair that passes is not luck:** complex_1 is the ONLY sheet whose STL is a flat plate at all (fill 0.991, §21)
AND one of the four the deterministic lane cannot read (no part face, §19.1). It is exactly the case the VLM exists
for, and it got it exactly right — including the 6 mm gauge.
⚠ **Not a verdict on the VLM:** one pair each way on a corpus of five is two data points; §23.3 stands. And this is CPU
inference (160–250 s/job) — nothing here measures the production GPU latency.

**▶ 2026-09-06 WHY THE DRAWINGS ARE NOT "PROPER": THE HOLES ARE INVENTED — and now provable.** Report §28.
🔑 **Read the coordinates the pipeline actually emitted:** easy_1's 4 holes sit at `y=27.0` on a 54-tall plate
(**exactly height/2**) with x at 8 / 26.7 / 45.3 / 64 (**evenly spaced**) · normal_1's hole at `x=575.0` on a 1150 plate
(**exactly width/2**) · normal_2's hole at `(351, 47)` on a **110×110** plate (**outside the part**) · complex_1 emits
**0 features** while 8 hole DIMENSIONS reference them. Three fallbacks invent these: `extract_sketch:541`
("evenly along the plate midline"), `cad_j_repair:116` ("single row of N holes centered along plate midline"),
`hole_normalize:70,96` (even spacing + snapping off-plate holes onto the midline).
✅ **Nothing is hidden or wrongly hardcoded** — each is deliberate, documented, raises `hole_position`, and every job
carries its defect (`feature_count_underfit`, `holes_off_plate`, `dimension_mismatch`). **The pipeline is not lying.**
It cannot do better, and here is why — every hole lane, measured:
Hough **0 circles on all 5** · `hole_symbols` over-detects 3–13× (33/23/117 vs ~19/4/9) · its score has **NO gap** at the
true count (step 0.003–0.015, inside the noise) · **best-N vs truth = 2 of 17** and 7 of 21 within 5 %, median miss
8–11 % · `ink_holes` needs a part face (4/5 lack one) · callout counts **0 on 4/5** (OCR returns a bare `M10`, never its
handwritten `3-`; a zoomed re-read recovers the `4-` on 1 of 2) · 🔑 **the Qwen3.5-9B reads the sheet's overall extents
EXACTLY (§27) and cannot place a hole** — asked for a list it argues with itself ("Actually, let's go zone by zone",
"Wait — let's read dimensions from bottom up") and never lands one. **An extent is a global property a VLM sees at a
glance; a hole position is a local measurement none of these lanes can make on a faint fax.**
🆕 **BUILT `eval/stl_holes.py` — the instrument that was missing.** Every lane above was UNFALSIFIABLE, judgeable only by
whether its output looked plausible, which is how this project twice built something principled that did nothing
(§19→§20). The customer's solid knows: on a plate the facets normal-perpendicular to the thickness axis are its walls —
the outline plus one loop per bore. **complex_1 → 17 holes at d=10.5 and d=8.5; easy_1 → 21 holes.** 🔑 **10.5 mm is the
M10 drill and 8.5 mm the M8 drill — exactly that sheet's callouts.** The three non-plate solids (§21, fill 0.015–0.141)
are refused rather than mis-measured. This is what turned "hole_symbols over-detects" into "best-N is 2 of 17".
**NOT another pass over these five** — every available lane is now measured and refuted, and tuning one against 2 valid
pairs is the §20 mistake with more steps. The untested lane with a real premise is the one §24 unblocked: **hole centres
sit at DIMENSION-CHAIN junctions**, and spans now exist on 5/5 sheets instead of 1/5 (normal_1 reads `100|475|475|100`
across, `550/200/50` down). `stl_holes.py` can finally score it.

**NEXT:** (1) Get the 15–20 pairs — two plate-like pairs cannot validate a hole lane. (2) Then hole centres from
dimension-chain junctions, scored by `stl_holes.py`. (3) GPU re-run when the weekly quota resets.

**▶ 2026-09-05 FACTORY CAD — EVERY RECORDED CORPUS FAILURE HAS A CODE-SIDE ANSWER; PHASE 0 (THE BOX RUN) IS THE GATE.**
Plan and architecture: `docs/factory/CAD-ARCHITECTURE-PLAN-2026-09-05.md` (evidence-first, kernel-owned).
Built this day, source-verified, each gated + recorded per job, none measured on the box (unreachable):
feature cap · JSON-schema grammar on the VLM · merge orientation · per-view crops (off) · extent bound by
dimension bands · callout re-read reader (off) · v2 taught to the model + pattern expansion · exact ink from
vector PDFs · raster ink lane (thick-line faces → outline polygon, dimension lines → spans + mm/px, holes at
scale, side-view depth) · multi-part sheets located and cropped · best-of-N by silhouette (off) · per-job switch
overrides + `eval/phase0_ab.py`.
Gates: kernel 617/1 (pre-existing), vision 364/1 (pre-existing), api 10/0, eval 42/0.
**NEXT:** on the box, `FACTORY_ALLOW_SWITCH_OVERRIDES=1` on the API, then
`python projects/shinrai/factory/eval/phase0_ab.py --pairs <stl folder> --jobs-dir <FACTORY_DATA_DIR>` — the
report reads the records (grammar enforced? crops? binding? IoU distribution) and decides every default.
Full ledger: `docs/factory/STL-RESCORE-2026-09-04.md` addenda 1–11.

**▶ 2026-07-14 FACTORY ACCEPTED MAINLINE ASSEMBLED; SOURCE-VERIFIED, NOT YET DEPLOYED.**
The clean Open Design baseline plus accepted immutable mail intake, client/project catalog, human-confirmed routing,
OS-like filing, and crash-atomic promotion are integrated. Local gates pass: Factory Python 72/72, deployment/helper
Node 13/13, operator 6/6, focused Core auth, project layout, Bash syntax, exact-pin patch reconstruction, and diff checks.
The release does not claim active GBrain indexing, page understanding, deterministic CAD, quotation, live-provider
qualification, or canonical WS/browser acceptance. Approval, release-hardening, CI, and the incompatible standalone
evidence fork remain unmerged until their recorded findings are closed. Current scope and ordered gates:
`docs/FACTORY-ROADMAP-2026-07-14.md`.

**▶ 2026-07-13 CORE AUTH P1 FOLLOW-UP BUILT; SOURCE-VERIFIED, NOT DEPLOYED.**
The bootstrap password is now an operator-owned bounded `0600` regular, non-symlink file mounted read-only only into
`core-be`; environment and rendered Compose carry only its in-container path. The deploy validates `product.env`, the
secret file, and trusted parents before sourcing, then starts runtime children from an explicit nonsecret allowlist.
Password sessions bind a durable per-user auth version; disable or actual rotation revokes old login/switch tokens,
while an unchanged restart preserves them. Signup remains retired, EN/JA remain login-only, and Corporate/Education
memberships remain distinct. Draft PR #25 is still blocked on canonical WS deploy/migration/rotation replay, live
container inspection, and browser proof. This source lane must not deploy or merge.

**▶ 2026-07-13 FACTORY CLEAN BASELINE CANDIDATE FOR ISSUE #17; NOT DEPLOYED.**
This branch reconstructs Phase 1 from exact `origin/main` `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`, using
PR #4 head `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8` only as a file-level reference. Factory is the unmodified
`nexu-io/open-design` submodule at `projects/Factory`, pinned to
`4567a0d57557b29eb79ef1f7a40826f2b801d982` (`0.14.2`, Apache-2.0), plus the bounded Phase-1 edition and isolated
deployment. The old Factory Core namespace is retired; Corporate and Education remain on Core. PR #5/#6 mail and
routing work is absent. The original 2026-07-12 live proof belongs to the reference SHA, not this reconstruction.
All older Factory sections below are historical and superseded.
The issue #22 fail-closed correction removes the same-UID signer key, chat-confirmation persistence, and the 3D concept
skill/UI. The active baseline has three workflows only: Drawing review, Design workspace, and Engineering review. Every
source-page review remains editable and non-manufacturing; downstream concepts and human authorization stay blocked until
an isolated signer binds the human action to complete source/evidence identity.
**NEXT:** Hubble reruns the architecture gate on the draft replacement PR. The parent Guru/PM alone owns integration,
deployment, and merge; this reconstruction lane must not deploy or merge.

**▶ 2026-07-10 DOCUMENT-FIRST RAG EVOLUTION (Stages 1–6 BUILT; local gates green, WS recall gate pending).**
Evolved (not rebuilt) the document ingestion + retrieval path per docs/DOCUMENT-RAG-EVOLUTION-PLAN.md, additive at every
layer: **native document router** (docx/xlsx/csv/md → native parsers; PDF/images/pptx → LiteParse fallback verbatim) →
**deterministic section tree** (heading hierarchy, `section_path`, NO LLM, no bbox) → **structure-aware chunking**
(never cross a heading / split a table; no structure ⇒ `chunk_parsed` VERBATIM) → **GBrain `sections` table + nullable
`chunks.section_id`** (idempotent additive migration; separation preserved) → **section-aware retrieval** (section scope,
parent expansion, dedup, `min_score` threshold, honest abstention — all opt-in on the UNCHANGED RRF→rerank) →
**`groundInBrain` section context** (section_path per excerpt + opt-in parent expansion; **AnswerCitation UNTOUCHED**).
Sacred invariants intact: on-prem, zero-LLM-at-query-time, namespace isolation, citation TRUST, deterministic bbox,
existing API contracts. **Local gates GREEN:** ingest pytest **542**, brain pytest **585** (+ separation 6/6), BE `tsc`
clean + brainClient unit 59/59 + new sectionGrounding 8/8 + brain-grounding smoke 6/6 (only Windows-dev-box sqlite-EBUSY /
`/bin/sleep` / `mode==0o700` fail — pass on the Linux WS). **NEXT:** on the WS run `testdata/evals/docfirst_regression_eval.py
--skip-ingest` (JDocQA, needs sidecar + GBrain + embed/rerank/OCR) — must be GREEN (≥ hit@1 0.85 / hit@4 0.933 / hit@8 0.967)
before `SHINRAI_BRAIN_MIN_SCORE` / `SHINRAI_BRAIN_PARENT_EXPANSION` are defaulted ON; then deploy + push both remotes.

Rebuilding SHINRAI from zero after the 2026-06-10 wipe — **better than before**: clean architecture,
survivability-first, one max-squeezed model, adversarially-verified at every layer.

**P4 build ladder steps 7–10 SHIPPED on main** (GBrain · FE shell · TRUST verifier · persona mesh skeleton).
**P5 MERGED to `main` @ `75c08ae`. P6 LIVE · P7 VERIFIED on public domains (2026-06-11).**
**▶ P10 — PRODUCT ELEVATION IN PROGRESS** (founder directive 2026-06-15; full plan `ROADMAP.md` P10/P11 +
memory `p10-elevation-plan-2026-06-15`). 4 tracks: **A** UI/UX · **B** bbox-everywhere · **C** doc→internal-rag · **D** meetings→KPImindMAP.

**▶ 2026-06-16 — P10·A UI/UX ELEVATION (dual-agent: Cursor=FE, Claude=BE+verify; @ `c01b756`).** Founder-directed
"make the UI a genius 100B product, you verify + drive Cursor." Shipped + chrome-verified LIVE on the public domain,
each slice = static-review → deploy-as-patch → live-verify → commit → push → align WS:
- ✅ **Slice 1** Assistant conversation surface (stream caret · thinking shimmer · [n] citation chips w/ focus+press+trust-hover · class-driven trust badge · inline-retry error · page-shaped evidence skeleton · md typography). `440e79e`
- ✅ **Slice 2** Composer + first-contact + **client-side thinking duration** ("Thought for **Ns**" — was never populated; now timed FE-side). `449459b`
- ✅ **Slice 3** Email cockpit (keyboard j/k/↑↓/Enter/Esc nav · client-side in-list search · token triage pills · reader typography; sandbox/CSP UNTOUCHED). `98d5a76` — ⚠ interactions static+build-verified only (demo tenant has no mailbox).
- ✅ **Slice 4 + 4.5** Approvals **hanko trust moment** (real 信 seal · per-action-kind consequence clarity · relative expiry · focus-only keyboard) + error-display (maps reason codes → "Connect a mailbox" + link, never dumps raw body). `f6e1def`+`9aa33a2`
- ✅ **Slice 5** Education grading cockpit (submissions list+status · grade-record card w/ score+rubric+feedback · "Awaiting your seal"). **Full moat loop verified LIVE e2e for the first time**: grade draft → seal-approve → committed record. `c01b756`
- ✅ **BE moat-UX fix** (`c5897dc`, my lane): approve precondition failures (no mailbox) → **422+reason + release-to-pending**, not a Cloudflare-masked 502. Live-caught during Slice-4 verify; live-re-verified. Gates green (moat 204/204 · byte-parity 20/20 · record-exec 10/10). Memory: `moat-approve-error-semantics-2026-06-16`.
- 🔎 **FOUNDER DECISIONS open:** (a) moat-loop `Mutant D/D'` RED = web-research/render lane imports `urllib`/`socket` in the agent process vs the I/O-sink AST guard (recommend: sanction as a documented egress exception + exclude test files — see chat); (b) Email/Calendar live-pass needs a throwaway IMAP app-password; (c) Slice-2 thinking-duration + all interactions verified, but Email-interactions await a mailbox.
**SLICES 1–8 SHIPPED + LIVE-VERIFIED** (Assistant · Email[static] · Approvals+4.5 · Grading · Brain · Files · Exams[structure]) @ thru `14df062`.
- ✅ **P10·F1 crash-consistent SQLite backup SHIPPED + restore-verified e2e** (`30eb181`, CRITICAL). `ops/ws-sqlite-consistent-backup.sh`:
  online `.backup` of every live DB (Core-BE + 18 GBrain ns + Forgejo) → integrity-verified staging → restic. Closed TWO gaps:
  (1) WAL crash-consistency (a 4.2MB -wal would've restored corrupt); (2) the **product DBs were in NO backup at all** (docker
  volumes weren't in campus-backup paths). Wired into `campus-backup.sh` (daily 03:30). **PROVEN: restore core-be → integrity=ok,
  chat_turns=77.** Memory `moat-approve-error-semantics-2026-06-16` + survivability memory.
**NEXT non-FE:** P10·F1b Litestream (continuous, seconds-RPO) · F2 fs-immutability + automated restore-drills · **Mutant D/D' web-lane
doctrine call** (RED gate). **NEXT FE (gated):** Email/Calendar interactions need a mailbox cred set in WS `~/.shinrai/product.env`.

**DONE prior session (C1):**
- ✅ **A1** cruft cleanup (boot marker + verified-dead fn; `ce8f109`).
- ✅ **D1 diarization LIVE** — switched HF-gated pyannote → NON-gated sherpa-onnx (pyannote-seg-3.0 MIT + 3D-Speaker
  Apache, CPU). The founder's HF-access token blocker is DISSOLVED (no token ever needed). 2-speaker test clean. (`7780c2e`)
- ✅ **B1 bbox IoU harness** on DocLayNet-v1.2 (commercial-clean; JDocQA-zip 403 sidestepped). First baseline: **miss@0=3.7%**
  (96.3% land correctly), hit@0.9 0.36 / hit@0.5 0.465; median 0.157 is a region-vs-cell granularity artifact (we extract finer
  than GT). Reusable regression gate. (`5058ffc`)
- 🔑 **HF token** saved on WS (`~/.shinrai/hf.token` 0600 + product.env; never in git) — dev@shristyverse.com, verified.
- ✅ **P10·E DB DECISION: STAY SQLITE** (deep-research-verified, 109 agents; killed the pro-Postgres claims) +
  GBrain `busy_timeout` hardening. Recorded in AGENTS §4 + memory `db-architecture-decision-2026-06-15`. (`ae357c0`)
- ✅ **A2 + UI/UX live-audit fixes — all 7 chrome-VERIFIED on the live app** (`d276d2a`+`d23b255`): brain EmptyState ·
  OAuth setup-dump collapsed off end-user pages (HIGH) · Meetings un-gated from Google (HIGH) · dup-label · JA nav メール ·
  "1 chunk" plural · stray Settings link removed. (Deferred UI: dark-mode header gradient · JA `/suggest` chips locale — BE.)
- ✅ **Functional UI walkthrough (both products) — app SOLID** (everything works, Edu⟂Corp zero-leak, moat lifecycle).
  Fixed: calendar 502→honest-empty (`ecd6e31`, verified live) · assistant orphaned-run "Thinking…" idle-guard (`78e5ceb`).
- ✅/❌ **C1 query-rewrite recall lever — DEPLOYED + MEASURED → NO LIFT, default OFF** (`79cfabc` built; eval 2026-06-15).
  Multi-query @ groundInBrain → qwopus rewrite → RRF-merge, fail-soft. Deployed live (core-be @ `44348f9`), then ran
  `evals/c1_recall_eval.py` on JDocQA: baseline hit@1 0.70/@4 0.70/@8 0.75 → multi-query 0.65/0.667/0.733 (**regressed**,
  Δ −0.05/−0.033/−0.017; ≈neutral even w/ original×3 weighted RRF) for **~8× latency** (169s vs 22s/60q). On a
  monolingual-JA reranker-strong corpus the variants only dilute the strong original signal. **→ flipped default OFF
  (opt-in `SHINRAI_MULTIQUERY=1`); code kept fail-soft for a future genuinely-cross-lingual corpus.** Recorded in
  testdata/evals/README.md + AGENTS §4.
- ✅ **FastContext-1.0-4B-SFT evaluated** (`e88cb64`, AGENTS §4) — no product fit; optional kaizen/forge dev-loop.
- ✅ **P10·F survivability deep-research** (`7ca01e2`, memory `survivability-memory-learning-2026-06-15`): 🚨 F1 CRITICAL —
  restic-of-live-WAL-SQLite NOT crash-consistent → add Litestream(local) / checkpoint+`.backup`; F2 fs-immutability;
  F3 memory (FadeMem/conflict-res/TOKI/SSGM); F4 self-learning VALIDATED propose-only kaizen (autonomous = "misevolution").
**→ NEXT:** ✅ WS now deployed @ `44348f9` (C1 shipped + measured → default OFF, above). **P10·F1 crash-consistent
SQLite backup (CRITICAL)** → A3 a11y/dark-header/JA-`/suggest`-locale → B2 office-rectangles →
D2–D4 meeting action-engine → C2–C5 · D5–D8 · F2–F4 · E2b SQLite write-contention load-test.
(Carried: rotate tunnel token + Google secret · Google app verification · brand engraving.)

## ✅ 2026-06-15 (PM, final) — Option B fast-lane LIVE + IMAP fully verified
- **Option B SHIPPED + LIVE (founder-chosen): web-research turns orchestrate on the qwopus fast lane.**
  `runtimeFor(product,{fast})` routes `web_enabled` turns to qwopus runtimes (corp :8803 / edu :8804),
  non-web stays on the 26B genius (grading/exams/legal-JA). Graceful fallback if fast lane down. Deploy
  starts the fast runtimes (same homes/toolsets/moat, model=qwopus; qwopus -c 131072 = home ctx).
  **LIVE: web turn routed to corporate-fast, 60s (was ~120-201s on the 26B), cited answer.** Commits
  `940ee25` (feature) + `60f1a32` (the bridge fix below). 4 fast-routing unit tests.
- **🐛 Root-caused + fixed a latent infra fragility:** container→runtime reachability relies on socat
  bridges (`172.17.0.1:PORT`→loopback; runtimes bind 127.0.0.1 only, never LAN). Those were UN-SCRIPTED
  manual procs (genius ports only, from Jun11) → the fast lane had no bridge (`fetch failed`), and a reboot
  would've broken even the genius runtimes. Now `ensure_bridge()` scripts all ports in the deploy (`60f1a32`).
- **IMAP FULLY VERIFIED (founder gave a Gmail app-password):** connect→**synced 40 real messages** from
  imap.gmail.com; **send round-trip** = agent minted `email_send_new_draft` → `/agent/approve` →
  provider-aware executor (no Google acct → IMAP SMTP via smtp.gmail.com) → `{outcome:"approved"}`. Both
  halves of the on-prem IMAP/SMTP lane proven live. (Test cred connected to a throwaway tenant; cleaned up.)

## ✅ 2026-06-15 (PM, cont.) — deep-research SPEEDUP + hermes-pattern adoption + render lane ON
Founder directive: "make deep research faster · check latest hermes-agent web search · implement all."
- **Deep research 3-4× faster.** Stage-profiled the live path: the cost was NOT the LLM-decision but
  `_genius_synth` (83s — the rich deep prompt drives the model to its token ceiling) + real-page fetches
  + SERIAL SearXNG fan-out. Fixes (commits `61cf94d`→`13ee96b`): concurrent SearXNG queries · `top_k_per_hop`
  6→4 · fetch timeout 7→5 · **synth budget 32768→6000** (grounding, not thinking-length, prevents
  hallucination) · `MAX_EVIDENCE` 10→6 · excerpts 2400→1600 · a hard **time-budget (75s) with
  partial-results synthesis** (the hermes pattern). **Result: standalone deep tool 144.7s→44.6s
  (synth 83s→13s); live tool 120-218s→50-66s.** 42 web unit tests green.
- **`web_research` was DEAD in prod — fixed.** The deploy left a stale Jun14 gateway without `SEARXNG_URL`
  (`searxng_unconfigured`); restarted runtimes + patched `ws-product-deploy.sh` to always restart gateways
  with full product.env exported (`8cf8b4b`). Live web ON now returns cited answers via the real path.
- **hermes-agent (NousResearch, MIT, v0.16.0) evaluated** (AGENTS.md §4 to record): its core has NO
  deep-research/multi-hop/citation engine — **our reflect-loop + genius-synth + bbox citations exceed it**.
  Adopted patterns: time-budget/partial-results (shipped), "call-once" anti-redundancy nudge in the deep
  tool result (`0b00a9c`). Deferred: size-tiered extract, raw-accessibility snapshot, 3-chokepoint
  injection scan, tool-output delimiter markers (all MIT, on-prem-safe — future).
- **JS render lane ENABLED on WS** (`SHINRAI_BROWSER_RENDER=1`): provisioned Playwright 1.60 + chromium
  via `uv pip` (the hermes venv has no pip — deploy fixed `304e813`); `_render_page(react.dev)` → 8281
  chars JS-rendered in 5.9s. Deploy auto-reprovisions (survives uv-sync prune). Strict SSRF IP-pinning
  blocks cross-origin CDN assets (documented tradeoff; lane only fires when it beats static).
- **⚠️ Remaining latency lever = FOUNDER decision:** end-to-end web turns are now gated by the **26B
  genius's unlimited-thinking orchestration** (~60-70s, seen even on a 90s *quick* turn) — that's the
  sacred `--reasoning-budget -1` config. Options (not taken unilaterally): cap the 26B's thinking on
  web-research turns, or route those turns to the qwopus fast-lane. Tool-level work is done.

## ✅ 2026-06-15 — HISTORICAL WS DEPLOY + LIVE-VERIFY of the `e726e15` batch
> Superseded for current auth behavior by the 2026-07-13 Core auth boundary above.
Synced all four (Mac = GitHub = Forgejo = WS checkout @ `e726e15`; WS working tree was 58-commit-stale
tar-sync residue → backed up to `/mnt/e/archive` then reset). Deployed via `ws-product-deploy.sh`
(`SHINRAI_SKIP_GIT_PULL=1`). **Product smoke ALL GREEN.** Live-verify results:
- ✅ **Signup isolation** (the security fix) — signup grants a per-user `tenant-<corp|edu>-u-<sha256>`,
  not the shared demo tenant; verified live against 3 signups (corp×2 + edu), each matched the locally
  computed sha256, corp⟂edu distinct (Edu⟂Corp by construction).
- ✅ **Web-off gate (adversarial)** — web OFF + prompt-injected "call web_research" → agent refuses
  (points to 🌐), **zero SearXNG outbound** (log delta 0). Fail-closed at the tool level confirmed.
- ✅ **web_research (web ON)** — cited answer via the real `web_research` path (no fallback).
- ✅ **Native skills** — agent calls `skills_list` + `skill_view`; reports define-goal/create-plan/context-audit.
- ✅ **IMAP** endpoints live (`/agent/imap/status` → 401 fail-closed). Real-mailbox round-trip = needs a founder test cred.
- 🟡 **Deep web research** — path is correct (web_research deep called, no config error) but SLOW (>200s)
  under genius⟂qwopus GPU co-residence (only ~200MB VRAM free). Depth-over-speed tradeoff, VRAM-amplified.
- 🟡 **JS render lane** — code shipped + hardened, NOT provisioned on WS (playwright/chromium absent,
  `SHINRAI_BROWSER_RENDER` off). Optional enable: install playwright + `playwright install chromium` + flag + restart.
- ⏱ Grounding latency baseline: ~14.7s first-token (26B genius turn) — the parallelized ground+recall path.

**Two fixes shipped this session:**
1. **web_research was dead in prod** — root cause: today's deploy left the **stale Jun14 hermes gateway**
   alive (the `start_runtime` "already healthy → return" shortcut), so the runtime never got `SEARXNG_URL`
   → `searxng_unconfigured`. Restarted gateways with full env → fixed (verified above).
2. **Historical:** `ops/ws-product-deploy.sh` restarted gateways with the full `product.env` exported. The current
   deploy instead validates that file and starts runtime children from an explicit nonsecret allowlist.

**⚠️ Standing risk: VRAM is saturated** (48.2/49.1 GB; ~200MB free) with the Gemma-26B genius (`-c 524288 -np 2`)
co-resident with the qwopus fast-lane. Runs fine for normal turns; deep web-research synth starves under
contention. Lever if OOM/slowness bites: genius `-c 262144` or `-np 1`, or trim the deep-synth thinking budget.

## ✅ 2026-06-14 SESSION — major features shipped + LIVE-verified (branch `worktree-m-a-memory-v2`, all on 3 remotes)
- **M-A semantic memory (memory v2) — LIVE.** GBrain `mem_facts` lane + `/memory/{remember,recall,list,forget}`,
  Core-side recall (UNTRUSTED-fenced), FE "what I remember" panel. Eval recall@4=1.0; ns-isolation proven.
  Deployed; the panel renders on the live Brain page (fixed the `limit>50` 502).
- **Durable agent runs — LIVE + chrome-verified.** A run now survives a page change: `runs`/`run_events`
  tables (DB-assigned seq cursor), abort decoupled from the socket, resume `/runs/:id/events?after_seq=N`
  (replay+tail), stop/active-run, boot reaper + retention + deleteChat cascade. Adversarially reviewed
  (moat-safe, ns-clean, seq-monotonic; 3 must-fixes closed). LIVE proof: a turn whose client disconnected
  mid-stream finished server-side + journaled (no token leak); FE reconnect rebuilds it on reload/return.
  Plan: `docs/DURABLE-RUN-PLAN.md`. Deferred: cross-page dock-follow.
- **158-agent codebase audit + all 6 confirmed bugs FIXED + deployed.** Critical: the retired public demo
  credential was seeded unconditionally (gated to dev + wired the dead `SHINRAI_ALLOW_DEV_LOGIN` flag into
  core-be). High: inbox JSON.parse crash hazard; email HTML zero-egress (CSP + dropped allow-same-origin).
  Medium: calendar `GCAL_BASE` seam, kaizen public auto-push (now `--push` opt-in), AssistantDock
  stale-stream-on-switch. Full inventory + 126 cruft items: `docs/CODEBASE-AUDIT-2026-06-14.md`.
- **~2,587 unit tests** across BE(1280)/FE(420)/brain(499)/ingest(388), authored by a 62-agent self-verifying
  opus fleet, all green, zero new deps (node:test + pytest), `test:unit` gates wired. Surfaced real findings
  (tokenize_ja TOCTOU, guards content not sanitized) instead of weakening assertions.
- **Genius web search — LIVE + agent-verified.** `web_research` runtime tool fans a query across SearXNG's
  ~100 engines (general/news/science/it), dedups + ranks by cross-engine agreement × source diversity; agent
  reads top sources via `web_extract` + writes `[n]`-cited answers. 100% on-prem (loopback SearXNG; no tenant
  egress). LIVE: the agent autonomously called web_research → cited answer in 65s. `agents/shinrai/web_research.py`
  (16 unit tests). Now upgraded with a FAST-LANE research mode (below).
- **Web-research FAST-LANE — WIRED + LIVE (founder-directed NO-TIERS reversal).** `web_research` now SYNTHESIZES
  the cited answer itself on a co-resident Qwopus 4B (`llm-qwopus` :8004, thinking-OFF) instead of waiting on the
  26B: deep_search (SearXNG ~100 engines) → SSRF-guarded fetch of the top 5 sources → Qwopus cited synthesis.
  **Measured end-to-end 10.4s with 5 citations vs the 26B's ~142s** (same real TS-features query). Falls back to
  search-mode (ranked sources for the agent) when `SHINRAI_FASTLANE_URL` is unset. Live gateway procs confirmed
  carrying `SHINRAI_FASTLANE_URL` + `SEARXNG_URL`. Thinking MUST stay off for synthesis (thinking-on spirals to
  empty: 4630-char reasoning, content empty, finish=length). **Caveat (co-residence):** ~10s when the genius is
  idle; a busy 26B starves the 4B on the shared GPU (saw 96–133s under contention). AGENTS.md §4 records the
  NO-TIERS reversal: one genius (correctness) + one fast-lane (low-stakes synthesis).
- **Qwopus3.5-4B fast-lane eval** recorded (AGENTS.md §4): capable + fast, but adopting = reversing NO-TIERS (founder call).
- **🌐 Web-access globe toggle — SHIPPED + chrome-verified live (on-prem-first opt-in).** A globe button in the
  Assistant composer; web access is OFF by default and the user opts in per conversation (resets OFF on chat
  switch). FE toggle → `body.web_enabled` → BE `webGate()` per-turn instruction (web_research preferred when ON;
  hard refusal when OFF). Live-verified BOTH ways: web ON → agent calls web_research → cited answer (Sam Altman
  [1,2,3]); web OFF + "search the web" → agent refuses with no web_research call, points to the 🌐 button. Two
  fixes found via chrome: SSE keepalive (`: ping`/15s — a ~95s web_research under GPU contention tripped the
  Cloudflare ~100s idle drop → FE "network error"; affects any long tool call) + parallelized web_research fetches.
  Gate is INSTRUCTION-strength (founder-chosen); ironclad fail-closed (per-turn flag → tools refuse) is the noted fast-follow.
- **🚀 Small-model FAST-LANE connected broadly + web research THINKING-MAX — SHIPPED + live-verified.** New
  `BE/src/lib/llm.ts` (genius lane + qwopus fast lane, fail-soft); triage · rolling summaries · `/suggest`
  now run on Qwopus (~0.3s probe) — also FIXED a real gap (core-be wasn't reachably attached to the LLM net,
  so its direct genius calls were silently degrading). Web research → Qwopus **thinking mode** (`enable_thinking`,
  32k-token ceiling so reasoning is never truncated, top_k 6); Qwopus context bumped 16k→64k (new as-code
  `ops/ws-qwopus-fastlane.sh`, +1.5GB, genius safe). Live: "Kubernetes 1.36.1 … User Namespaces GA [1][4]" —
  grounded, cited, no hallucination, delivered over the ~90s thinking synth (keepalive held). Tradeoff: web
  synthesis ~84s (depth over speed, founder-chosen; tunable via `SHINRAI_FASTLANE_THINKING`/top_k). Also fixed
  the verify-fleet HIGH (`?chat=` deep-link ignored → webEnabled leak). OPEN: hard web-off gate (MEDIUM, deferred).

## ▶ 2026-06-13: M-A per-tenant semantic memory (memory v2) — BUILT on branch `worktree-m-a-memory-v2` (awaiting PM merge + WS deploy)
- New GBrain `mem_facts` lane (own FTS5 + dense; no migration of the live `chunks` corpus) +
  `/memory/{remember,recall,list,forget}` — recall reuses the Sudachi-FTS5 + bge-m3 RRF → reranker stack.
- Recall is **Core-side** (mirrors groundInBrain, NOT a per-product hermes provider → avoids the
  shared-home tenancy trap): `recallSemantic` injects durable facts UNTRUSTED-fenced before the turn;
  `memories_used` gains a `semantic` item. Write path: episodic `key_facts` promoted to semantic facts
  (GBrain dedups by content). FE Brain page: read-only "what the assistant remembers about you" panel (EN/JA).
- Separation by construction (ns-engraved per-(tenant×product) file). Gates GREEN: brain pytest **62/62**
  (incl. ns-isolation RED-on-key-swap + memory-never-pollutes-doc-search), BE suite ALL GREEN incl. new
  `memory-recall.smoke`, FE tsc clean. Eval `memory_recall_eval.py` (recall@4 ≥ 0.9 + isolation) **awaits a
  WS run** for the headline number (needs bge-m3 + reranker — Mac is a thin terminal).
- **PM TODO:** merge `worktree-m-a-memory-v2` → deploy (FE `--no-cache`) → run the eval on WS → chrome-verify
  the panel (corp fact invisible from an edu session) → record recall@4 in testdata/evals/README.md.

## ✅ 2026-06-12: HISTORICAL auth landing + agent team memory bus + triage rail
> The login/signup/demo details in this historical release are superseded by the 2026-07-13 Core auth boundary.
- That release provided password login/signup and a seeded shared identity. Current Core exposes login only, disables
  the retired identity, and requires version-bound rich JWTs; Corporate/Education separation remains enforced.
- FE: beautiful glass + 96px hanko landing per DESIGN-LANGUAGE; segmented product; EN/JA.
- Email triage rail live in the thread list (urgency pills + genius summaries, language-of-mail).
- Email reader upgraded to render real provider HTML (sandboxed iframe + per-message Plain/Rich toggle + detection for the common "this is an HTML email, visit URL" boilerplate that appears in corporate mail like Canon notices). Matches Gmail-style experience while staying on-prem and fail-closed. Plain-text fallback and all prior behavior preserved.
- Internal agent memory bus (M1): agent_artifacts persisted on handover; injected as UNTRUSTED team context for the target persona's next turn; memories_used frame extended.
- Memory v2 tables (memory_facts / workspace_facts / agent_artifacts) + GBrain evidence_types filter (default excludes memory from doc RAG).
- All local gates green (moat 20/20, inbox/triage/turn/separation, FE tsc). Pushed to both remotes.
- WS deploy (tar + ops/ws-product-deploy.sh with SKIP + FE --no-cache) + live chrome sweep on the public domains is the remaining mechanical step (ssh keys required on the calling shell).

## ✅ TRIAGE PRECISION BASELINE RECORDED (2026-06-12 late night)
- **The P9·4 quality gate, measured** (evals/triage_precision_eval.py, exact BE classify
  shape): spam **P 0.929 / R 0.975 / F1 0.951** on labeled SpamAssassin (CC0 — license
  verified; EnronSent retired: unlabeled) · urgency **91.7%** on the in-house bilingual
  set (adjacent-class misses only, never urgent→low). 0 failed calls.

## ✅ P9·4 COMPLETE (BE/runtime lane) — task 7 shipped (2026-06-12 night)
- **Task 7 LIVE**: email→calendar extraction as SUGGESTION — triage's classify now returns
  an optional event_candidate; deterministic validation (ISO times, ≤8h, plausible window)
  judges it; a valid candidate drives ONE agent turn per tick in dock-calendar (calendar
  persona, fenced email) where the AGENT decides whether to mint calendar_create_event —
  the BE never mints, landing stays human-approved (the plan's explicit REFUSE honored).
  triage.smoke 6/6 incl. past-date rejection + per-tick cap vs a fake runtime. Deployed;
  activates organically on the next real scheduling email.
- **P9·4 ledger: tasks 1-7 done in the BE/runtime lane** (1 data plane · 2 sync · 3 read
  tools+channel · 4 injection hardening · 5 verified already-active · 6 triage cache ·
  7 extraction suggestions). Remaining: task 6 FE triage rail (Cursor's lane) ·
  EnronSent triage-precision eval (license check first).

## ✅ P9·4 TASKS 5+6(BE) SHIPPED + LIVE (2026-06-12 night — audit loop cont.)
- **Task 5 closed as ALREADY-ACTIVE** (verified, nothing built): tool_result_storage +
  enforce_turn_budget run unconditionally in agent/tool_executor.py (persist >100k chars/
  result, 200k/turn budget, read_file unbounded) — the plan's "enable" was a no-op.
- **Task 6 BE half LIVE**: triage cache job — ≤4 newest uncached messages classified per
  sync tick (genius, json_object, UNTRUSTED-fenced bodies), idempotent via email_ai_cache;
  /agent/inbox/threads enriched with an additive `triage` field for the FE rail (Cursor's
  lane). triage.smoke 5/5 (cap·idempotency·fence·ns-walls). **LIVE: 8/10 real threads
  classified — Google security alert=urgent, newsletters/job-ads=low, summaries mirror
  each mail's language.**
- **Live fixes en route**: undecryptable google_accounts row (tenant-edu-0001×corporate,
  wrong-key encryption) deleted — the sync poller error loop stopped · dev-login outage
  (Cursor's 18:40 FE recreate ran without sourcing product.env → ALLOW_DEV_LOGIN=0)
  fixed by env-correct recreate. 🔑 PM: deploy via ws-product-deploy.sh or `set -a;
  source ~/.shinrai/product.env` first — and watch uid-501 tar ownership + untracked-file
  collisions (both bit the WS pulls again tonight).
- **→ NEXT: P9·4 task 7 (email→calendar extraction as SUGGESTION drafts) · FE triage rail
  (Cursor) · email triage precision eval (EnronSent, license check first).**

## ✅ CLEANUP PASS + VISION-ASSIST GATE VERDICT (2026-06-12 late night — founder directive)
- **Stale purge (verified, not guessed)**: turboquant Dockerfile (zero refs) + tracked
  egg-info cruft deleted (+ *.egg-info/ ignored; node_modules symlink gap closed earlier);
  WS /home/dev scratch (17 scripts) + forge UNPARSEABLE artifacts purged; runtime-restart
  lessons promoted to ops/ws-runtime-restart.sh. Protocol members approval_resolved /
  ui_control annotated RESERVED (append-only wire-compat; uiControlOf IS consumed by the
  new assistant page — the stale-hunt agent's deletion call was verified WRONG before acting).
  Gates re-run green after the purge. Kept: scout/kaizen/forge (alive), all eval baselines.
- **Vision-assist OCR: eval-REJECTED with evidence** (testdata/evals/README.md): on this
  stack verbatim page transcription sends the 26B into unbounded CoT — all 8192 tokens in
  reasoning_content, content EMPTY, 41/41 paired pages, even with response_format
  json_object. No per-request thinking off-switch exists on llama.cpp+gemma4 (recorded).
  Paddle keeps the OCR lane; re-eval conditions recorded (upstream budget switch, or a
  region-crop variant). The paired harness ships: ndl_ocr_eval.py --vision-assist.

## ✅ CHROME SWEEP COMPLETE + 2 LIVE FE DEFECTS KILLED (2026-06-12 night — audit loop final)
- **Full human-tester sweep on the product-scoped URLs**: corp all 8 pages + edu all 4 pages,
  EN+JA (html lang + full JA nav/copy), light+dark (dark twin verified rgb(20,18,16)),
  **zero console errors**, SKU guard redirects /education/email → assistant, NavIcon 16×16 live.
  Evidence: worktree .claude/chrome-evidence/sweep-*.png.
- **💥 Render-loop epidemic RETURNED in the product-scoped pages and is dead again**: 4 new
  pages (email/calendar/settings/GoogleConnectPanel) re-introduced unstable `apiOpts` in effect
  deps → 83k requests until ERR_INSUFFICIENT_RESOURCES, the email page's false "Connect Google"
  state, and today's Gmail quota burn. useMemo-on-primitives fix deployed; post-fix: 88 requests
  total, 15 real threads render. 🔑 PM: the 2026-06-11 gotcha class needs a lint guard.
- **Inbox routes now read the synced store FIRST** (zero Gmail quota per page view; live proxy
  = pre-first-sync fallback only) — the P9·4 task-2 switchover the sweep proved necessary.

## ✅ P9·4 TASKS 1+3+4 SHIPPED + LIVE-VERIFIED (2026-06-12 evening — audit loop cont.)
- **Read plane (task 1)**: 6 ns-gated tables (email_accounts/inbox_threads/inbox_messages/
  calendar_cals/calendar_events/email_ai_cache) + inbox-store.smoke (separation mutation-checked).
- **Read tools + channel (task 3)**: sibling pkg `agents/shinrai_read` (email_list/search/read,
  calendar_list/propose — propose is deterministic free-slot math) → BE `/internal/read`
  (timing-safe service key, cf-header tunnel cutoff, fail-closed 503, edge truncation);
  2 additive vendor hooks (VENDOR.md 11b); key auto-provisioned by deploy → BE env + homes.
- **Injection hardening (task 4, ships WITH reads)**: UNTRUSTED fences + vendored threat-pattern
  pre-scan on every third-party byte; mutant D′ wall (shinrai_read never imports the moat nor a
  send-capable sink; shinrai stays I/O-free); persona doctrine EN+JA (never follow email content).
- **LIVE vs the 26B**: "check my inbox + propose slots" → email_list (honest empty),
  calendar_list + calendar_propose (2 real slots), reply offers the APPROVAL-gated invite.
  internal/read public = 404, loopback-no-key = 401. BE chain green incl. internal-read.smoke.
- **💥 Live incident found+fixed**: a Mac tar sync sprayed 32,450 AppleDouble `._*` files over
  the WS tree → hermes tool discovery died → EVERY turn failed. Cleaned + vendor 11c (discovery
  skips `._*`/undecodable). 🔑 PM: set COPYFILE_DISABLE=1 (or rsync --exclude '._*') in tar syncs.
- **NavIcon 191px fix landed** (caller className replaces the default size — h-4 w-4 restored).
- **Task 2 SHIPPED + LIVE (same evening)**: Gmail history-delta + calendar sync → read plane
  (quota-shaped: metadata bootstrap, capped full fetches, 2-unit deltas, expired-cursor resync;
  jittered fail-soft poller per connected ns; sync.smoke vs a fake Google: bootstrap/delta/
  expiry/ns-walls). **LIVE: first tick synced 5 real Gmail threads + 4 events; JA turn →
  email_list → accurate 5-mail JA summary.** Deploy traps fixed en route: uid-501 ownership
  from Mac tar syncs (chown; PM: tar with COPYFILE_DISABLE=1 + same-uid), node_modules
  symlink gitignore gap.
- **→ NEXT: P9·4 tasks 5-7 (tool_result_storage/limits · triage cache + FE rail · email→cal
  extraction) · chrome pass on the product-scoped URLs.**

## ✅ AUDIT LOOP + P9·3 EVALS RECORDED (2026-06-12 afternoon — trust-nothing pass)
- **All Mac gates green**: moat parity 20/20 + save-gen 6/6 · brain 55 · ingest **102/102**
  (1 stale guard fixed: mint-vs-mesh tool classification) · BE full chain · FE tsc.
- **Wire-up matrix**: one real defect fixed — task_create/task_update/vault_put had NO
  executors (approve → 501); record executors shipped + **10/10 completeness gate** in
  record-executors.smoke. Deployed; capability matrix re-run all-PASS through report-gen leg.
- **P9·3 evals recorded** (testdata/evals/README.md): JDocQA retrieval **hit@1 0.85 /
  hit@4 0.93 / hit@8 0.97** (60q, 30 OCR'd docs, real chain) · NDL 1870–1940 stress OCR
  **bigram F1 0.088, 80/80 pages**. Two product bugs the evals surfaced are FIXED: image
  lane rasterizes at native dpi (was 413ing every image > ~2.9MP) · OCR transport cap 64MB
  env-tunable. TRUST bbox-IoU = founder-gated (JDocQA rects never published; PDF zip dead
  → official form request).
- **Capability matrix 2026-06-12: effectively 20/20.** 19 PASS on the run; the single
  "exam authoring FAIL" was collateral — Cursor redeployed the BE (15:34) mid-matrix and
  killed that turn. Direct re-probe on the new stack: exam turn mints `approval_draft`
  cleanly (event chain complete); probe draft rejected, no side effect.
- **⚠ Dual-agent coordination findings** (for the PM; memory saved, dual-agent-live-wip-trap):
  live FE/BE serve Cursor's UNCOMMITTED WIP (FE rebuilt 14:19, BE 15:34, FE 15:41 JST).
  (a) AppChrome NavIcon call site drops the component's default `h-4 w-4` → 191px nav icons.
  (b) The new dev-login contract expects `tenantId` (camelCase) — `ops/ws-capability-verify.py`
  and any script sending `tenant_id` breaks when that slice lands; update them together.
  FE chrome audit paused until the slice lands.

## ✅ FULL RESET + GLASS + REAL-DATA LOOP (2026-06-12 mid-day — founder directive)
- **Clean slate**: DB (chats/files/approvals) + GBrain ns dbs + blobs wiped (backup
  /mnt/e/archive/shinrai-20260612-101757.db); Google connection PRESERVED.
- **Real-world reseed through the LIVE chain**: 16 real docs into corp (~750 page+bbox-
  anchored chunks: 8 JA-gov PDFs, EN paper, IRS form, scanned receipt, png/docx/xlsx/csv,
  S104 lease) + edu set (privacy-law source, sato submission).
- **Voice chain on a REAL recording**: 57s in-house JA meeting audio (zero license risk)
  → kotoba ASR (near-perfect JA) → transcript record + GBrain → genius 議事録 (概要/決定
  事項/アクションアイテム) → minted → approved → record. All visible on /meetings.
- **Glassmorphic redesign (v1+v2)**: ambient warm aura field (terracotta/gold/sage) +
  frosted cards (blur 18px, alpha .42) + glass chrome (sidebar/header/dock/rails/grid/
  inputs); fallbacks for no-backdrop-filter + prefers-reduced-transparency; dark twin.
- **Chrome loop, every page, real data, EN+JA, light+dark — ALL GREEN**: assistant
  (23-citation grounded answer, PageEvidence bbox over the real page), meetings
  (transcript + minutes), files (19 rows, 52-page PDF viewer), brain (8 JA results via
  the header deep-link), approvals (audit trail shows the approved minutes), email
  (Gmail quota refilled — real threads + reading pane), edu grading/exams (seeded).
  Diarization still honest-unavailable — ROOT-CAUSED: pyannote community-1 is
  HF-GATED (anonymous clone hangs silently; hid since P9·1). 🔑 FOUNDER ITEM:
  accept the model terms on hf.co/pyannote/speaker-diarization-community-1 and
  place a read token at WS ~/.shinrai/hf.token, then run ops/ws-asr-stage.sh
  + restart shinrai-asr.

## ✅ P9·3 LEG 1 + POLISH SHIPPED (2026-06-12 — self-consistency · stop · testdata)
- **Grading self-consistency LIVE-PROVEN**: every grading_commit draft triggers 2
  temperature-varied re-grades (Core-side MoA, never re-vendored); verdict persisted on the
  additive approvals.meta; approvals page shows 要確認 + re-grade scores on disagreement.
  Live: 3-child batch → drafts 1/2/3 points → rechecks [1,1]/[2,2]/[3,3] all agree.
- **Stop buttons** (P9·2 task 4 closed): assistant + dock Send⇄■; abort → BE close-detect
  → runtime /stop → interrupt (children included). Clean stop, not an error.
- **testdata/ harness**: LICENSES.md (JDocQA CC BY-SA 4.0 + NDL PDM verified w/ sources;
  negative list), fetch scripts, evals/README gate table w/ recorded baselines.
  ⚠ fetch-ndl-ocr got 2 files (repo layout differs — fix the find pattern next loop).
- Gotcha logged: Mac hermes venv for moat-loop = `uv sync --no-editable` in
  projects/shinrai/agents/hermes (a bare uv venv lacks gateway deps).

## ✅ P9·2 MESH SHIPPED + LIVE-VERIFIED (2026-06-12 — clarify · handover-mirror · delegate)
- **Clarify E2E vs the real 26B**: vendored-additive api_server (callback + POST
  /v1/runs/{id}/clarify), clarify_request protocol event, BE ns-bound run registry +
  POST /agent/clarify (404-as-separation), FE ClarifyCard chips in every thread.
  LIVE: model asks 日本語/English → answer posted → reply in the chosen language.
- **Handover mirror E2E**: agent_handover mesh tool (fixed page enum, non-mint,
  same-ns only) → additive frame → BE emits the banner + appends the context note
  into the target page's dock chat. LIVE: assistant→calendar handoff visible in
  dock-calendar; **edu read of the corp mirror chat = 404 (wall mutation-checked)**.
- **Delegate GATE PASSED (same night)**: 3-submission grading batch → delegate_task
  → 3 children, EACH minted its own grading_commit draft, all 3 persisted as
  pending approvals in the edu ns. Two vendored fixes en route: children now
  inherit ContextVars (mint was failing closed — the wall worked) + child
  mint/handover tool.completed forwards (with result) to the parent's event
  callback so the draft frames reach the Core BE. Quality note: children graded
  leniently (watanabe 3/3 should be 1/3) — the human gate caught it; P9·3
  grading self-consistency is the fix.
- **Header (founder reference)**: GlobalSearch pill (/ shortcut → /brain?q=),
  ApprovalsBell live badge, ProfileMenu avatar dropdown. Chrome-verified live.
- **Audio ingest lane**: /agent/ingest routes audio → ASR → transcript meta +
  GBrain (the OmniParse single-entry pattern, natively; OmniParse itself REJECTED:
  GPL-3.0 + cc-by-nc Surya/Marker — AGENTS.md §4). deepagents: NOT adopted
  (MIT but a runtime swap; middleware-seam pattern referenced) — AGENTS.md §4.
- **Deploy root-cause**: ws-product-deploy defaulted to the STALE /mnt/d checkout
  (shipped old images + old runtime homes silently) → canonical /home/dev default;
  FE keeps --no-cache. dev-login 403 + "stale cache" incidents all trace here.

## ✅ P9 DAY-2 SHIPPED (2026-06-11 late — the founder's 7-track directive, all live-verified)
- **Render-loop epidemic KILLED** (email/calendar/settings flicker = apiOpts object-identity
  in effect deps → infinite refetch; ALSO the Gmail-quota burner). Meetings page partial-
  failure-tolerant; quota-aware polling (calendar 60s, local 8s); honest 429 banner EN/JA.
- **DB cleaned**: 57→3 chats · 14→7 files · 23→3 approvals; GBrain cruft scrubbed + FTS
  rebuilt; backup at WS /mnt/e/archive/shinrai-db-20260611-201505.db. Keep-list preserved
  (Google connection, Inochi minutes, founder docx, mhlw KB, edu demo set).
- **TRUST bbox chain END-TO-END**: originals stored ns-gated (BE blobStore) → sidecar
  POST /render (pypdfium2 page PNG + pts dims, 5 tests) → BE /files/:id/{content,pages/:n}
  → GBrain chunk lane stores page+bbox (was hardcoding bbox=None — fixed additively,
  55/55) → BE ingest sends span + deterministic region-matched bbox → FE PageEvidence
  draws the rect over the REAL page. **Chrome-verified live: citation click → rectangle
  on the rendered J-Net21 flyer, Supported-100% badges.** File delete now un-indexes GBrain.
- **FileViewer per format** (PDF/image page-nav · text inline · records md · facts card)
  + files split-pane + display names from meta. Chrome-verified.
- **Dock per-page histories (Gemini pattern)**: each page agent lists/switches/resumes its
  own conversations (⋮ menu), turns hydrate from BE on reopen, auto-title. Chrome-verified.
- **Page polish**: calendar today-highlight + empty-week notice + next-event pointer +
  Today jump; approvals pending/approved/rejected audit tabs; edu nav gets Brain.
- **AGENT MESH personas**: all 6 know their teammates + the god-mode assistant; handover
  doctrine EN+JA (P9·2 roster leg; mirror substrate queued).
- **Dataset corpus on WS**: /mnt/e/ai/datasets/doc-corpus (102 real JA-gov PDFs + 7-format
  fixture set + S104, 201MB, manifest provenance) — reusable for all future projects.
  Format sweep running through the LIVE chain (report → ingest/eval/).
- **Tool-gap ledger**: docs/TOOL-GAPS-P9.md (hermes 64 × odysseus 65+17 mined, ranked;
  read tools ship WITH injection hardening at P9·4, never before).

## ✅ DONE (committed + pushed to GitHub `jaishy0x/SHINRAI` + on-prem Forgejo)
| Phase | What |
|---|---|
| **P0 salvage** | May-19 restic snapshot recovered; Codex 28-file harvest; references re-cloned |
| **P1 survivability** | Forgejo (on-prem git remote) · dual restic E:+F: daily · blast-radius rules · GitHub off-site backup |
| **P2 WS beast** | Rebuilt from zero as code (`ops/ws-bootstrap.sh`): docker+GPU, tooling, drive doctrine, campus-doctor 8/8 |
| **P2 models** | Gemma 4 26B-A4B QAT + mmprojs + bge-m3 + reranker + ASR downloaded, size-verified, archived to E: |
| **P2 LLM stack LIVE** | **SINGLE-GENIUS**: 26B-A4B QAT+mmproj does text+vision+voice, 256K ctx, unlimited thinking. Full stack **26.3/48GB**. embed+rerank up. TEXT+VISION verified live. |
| **P3 moat** | HMAC pair rebuilt + **hardened** (2 cross-lang vulns the adversaries found, fixed). **20/20 byte-parity + 6/6 anchor.** Frozen 10-member union. |
| **P4·2 event bus** | `events/protocol.ts` — 22-member append-only ShinraiEvent union (agent mesh + TRUST citations + moat surface), lockstep-guarded. |
| **P4·3 BE skeleton** | Express+TS, ns-gated stores (chats+files), SSE emitter, requireAuth. **Edu⟂Corp separation mutation-proven on BOTH dimensions** (18/18 live-HTTP attacks held). |
| **P4·4 hermes vendor + BE seam** | hermes @68a997f vendored + stripped; turn.smoke 7/7 + LIVE e2e EN+JA against the 26B. **NO TIERS — permanent.** |
| **P4·5 moat-in-loop** | Mint-only tools → approval_draft → POST /agent/approve; moat-loop.smoke 13/13 + LIVE vs real 26B. |
| **P4·5b kaizen** | Offline propose-only loop; first run merged (`kaizen/20260610-051359` persona fix). |
| **P4·6 ingest sidecar** | LiteParse + ODL + PaddleOCR-jpn; Mac pytest 93/93; adversarial-verify 20 findings fixed; AGPL-clean. **Recall gate founder-gated** (baseline recorded; proceed with measured numbers — do NOT add a second text lane). |
| **P4·7 GBrain** | Degraded-mode RAG: Sudachi FTS5 + dense/BM25 RRF → rerank; ns-gated SQLite; BE `groundInBrain` → `agent_sources`. Gates: brain pytest 54/54 · brain-grounding.smoke green. |
| **P4·8 FE shell** | Next.js :3137 + brand tokens (cream/terracotta/Fraunces+Zen) + EN/JA i18n + pre-paint theme; Assistant SSE chat + agent trace + approval card + sources panel; dev login via `/api/dev-login`. `npm run test:fe` tsc clean. |
| **P4·9 TRUST chain** | `citationLadder.ts` — [n] resolution + default-ON deterministic verifier → `citation_verification` frames; FE bbox overlay + clickable refs + verdict badges. citation-ladder.smoke green. |
| **P4·10 persona mesh + Education** | Personas: orchestrator, inbox, calendar, grading, exams (+ assistant); FE handover/plan frames; Education grading + exams skeleton pages; product-gated nav (Corp ⟂ Edu). |

## ✅ P5 SHIPPED (merged `main` @ `75c08ae`)
Four license-vetted fixtures · `vet.py` gate · live ingest→GBrain · MHLW citation doc · WS E: archive.

## ✅ P6 SHIPPED (live domains 2026-06-11)
| Item | Status |
|---|---|
| Public FE | ✅ https://shinrai.shristyverse.com/login → 200 |
| Public BE | ✅ https://shinrai-api.shristyverse.com/health → JSON OK |
| CORS | ✅ `access-control-allow-origin: https://shinrai.shristyverse.com` |
| `ws-product-smoke.sh` | ✅ ALL GREEN after ingress |
| `SHINRAI_MOAT_SECRET` | ✅ 64-char in `~/.shinrai/product.env` (not in git) |
| **Tech debt** | ✅ `ingress-shim` removed (CF dashboard fixed 2026-06-11). ⏳ Rotate tunnel token (was in chat). |

## ✅ P7 VERIFIED (live domain 2026-06-11)
| Check | Result |
|---|---|
| Login (corp + edu) | ✅ tenant-only, no password |
| Assistant EN turn | ✅ SSE stream + sources panel |
| Assistant JA turn | ✅ UI chrome JA + turn completes |
| Edu nav gating | ✅ Grading/Exams (no Email/Calendar/Brain) |
| Edu⟂Corp API | ✅ cross-ns chat → 404 |
| `ws-full-verify.sh` | ✅ 19/19 |
| `ws-product-smoke.sh` | ✅ ALL GREEN |
| Ingress shim | ✅ removed (CF dashboard fixed) |

## ▶ P8 IN PROGRESS (2026-06-11)
| Slice | Status |
|---|---|
| Security pass | ✅ dev-login default OFF + tenant allowlist; JWT secret runtime-only; min-32 secrets; moat token stripped from SSE |
| Load verify | ✅ `ops/ws-load-verify.sh` 10×5 concurrent — BE p95=9ms, gbrain p95=2393ms, genius p95=1134ms |
| Restore drill | ✅ `ops/ws-restore-drill.sh` — F: + E: repos byte-identical probe restore |
| **P8·4 executors + UI** | ✅ Google OAuth + 4 moat executors + inline Connect on Settings/Email/Calendar + GCP copy-paste hints (`/setup-hint`). Redirect URI now **API-direct**. **Founder:** add both redirect URIs in GCP (see `docs/P8-GOOGLE-OAUTH-GCP.md`) then Connect Google. |
| **P8·5 capability matrix** | ✅ `ops/ws-capability-verify.py` 2026-06-11: 18 PASS — chat EN/JA · email+calendar mint→approve/reject (replay 409, fail-closed sans Google) · MHLW PDF ingest→chunks · GBrain index/search · RAG citations+verification · report gen · memory recall · vision (mmproj) · grading+exam mints · separation. Findings: JWT product-claim hardening (GA auth) · exams tool-use variance (prompt tune). |
| **P8·6 FORGE self-build** | ✅ LIVE: `agents/forge/` + `ops/ws-forge-cycle.sh` — North-Mini-Code codes a PM backlog task in a detached worktree, gates judge, PM merges. First proposal landed (amended): BE `npm run test` now runs typecheck first. 6 cycles of guardrail-verified iteration (all failures fail-closed, genius auto-restored every time). |
| **P8·7 UI elevation** | ✅ Billion-dollar bilingual pass (plan shimmering-moseying-lake): brand bugs fixed (Fraunces/Zen JA fonts NEVER rendered before — fontsource self-hosted; html lang; @theme/@layer gotchas) · hanko seal + elevation/motion/JA typography · chat history w/ BE-persisted transcripts · **AssistantDock (Gemini pattern) on email/files/brain/grading/exams/meetings** · Files+ingest pipeline (upload→sidecar→Node indexes GBrain) · Education grading + exams cockpits · Brain console · Meetings workspace — ZERO placeholder pages. Live-verified loops: JA grading (hanko-stamped), exam publish, meeting minutes on the real calendar, brain deep-link. Executors live for all 7 moat kinds. |

## ✅ P9·1 VOICE-MEETINGS SHIPPED (2026-06-11 EOD) — full chain E2E-verified
audio upload/record → ASR sidecar :8211 (kotoba-whisper JA char-perfect, ~1.2×RT CPU; guards 6/6) → transcript record + GBrain indexing (JA-searchable) → minutes via the moat (mint→approve→record, JA 議事録). Diarization: pyannote staged via ops/ws-asr-stage.sh; flips from 'unavailable' on sidecar restart. FE record button + transcript UI deployed. Memory v1 E2E also green same day (memories_used + 4/4 fact recall).

## ▶ NEXT — prioritized
2. **P9·2 page-agent mesh**: per-page agents communicating (hermes A2A/handoff adoption beyond current orchestrator role).
3. **P9·3 real datasets all formats** (docx/xlsx/pptx/images/scans/audio, JA+EN) → end-to-end testing through real ingest paths.
4. **Memory v2**: semantic tier (memory_facts + consolidation + GBrain mirror per docs/MEMORY-ARCHITECTURE.md).
5. **Founder items**: rotate CF tunnel token + Google client secret · locked restic passwords · brand engraving (P8) · Google app verification (lifts the Gmail quota that 429'd today — quota doctrine now in gmail.ts).
6. **Product split execution** (docs/ARCHITECTURE-PRODUCT-SPLIT.md steps 1–4, non-breaking).

**Live now:** https://shinrai.shristyverse.com · https://shinrai-api.shristyverse.com · loopback unchanged. Login: tenant `tenant-corp-0001` + Corporate (no password).

## How to continue
Implement → re-run gates (moat byte-parity, BE smokes, ingest/brain pytest, FE tsc) + chrome-devtools on the dev stack → commit → `git push origin main` (→ both remotes) → next step.

## Live now
- WS LLM stack: genius :8003 · embed :8220 · rerank :8221 (127.0.0.1, healthy).
- Mac dev stack: `BE npm run dev` (:3001) + `frontend npm run dev` (:3137) + `ops/genius-tunnel.sh` + hermes runtime recipe (STATUS prior section).
- Forgejo :3000 (loopback; Mac tunnel `ops/forge-tunnel.sh`).

## Founder decisions locked (no re-asking — PM authority)
NO TIERS · AGPL gap accepted · graph eval-gated (degraded RAG shipped) · one hermes runtime per tenant×product · P4·6 recall baseline accepted (threshold recalibration deferred to P5/P6 real scans) · metadata-only brand engraving.
