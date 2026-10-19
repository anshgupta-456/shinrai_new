# OCR concurrency and accuracy test — 2026-10-18

All OCR work ran on the model box (`192.168.30.206`), in isolated folders and on test ports; the live OCR on `:8829` was only touched to deploy and restart it. Nothing is committed.

## 1. What was asked

Three different files read at the same time (three users), one OCR engine per file, check the accuracy, fix bugs, report.

## 2. Concurrency: what works

Nine small pages read at once on the box:

| Setup | Wall time | Speed-up |
|---|---|---|
| 1 engine (the original) | 15.5 s | 1.0x |
| 3 engines inside one process | 16.4 s | none (they run together but each is 3x slower) |
| 3 uvicorn workers | 12.8 s | 1.33x (connections are handed out unevenly) |
| **3 separate processes + least-busy balancer** | **6.8 s** | **2.3x** |

Three files at once through the live balancer: 3.0 s against about 7.5 s one by one (2.5x).
Deployed: 3 OCR processes on `:8830-8832` behind `ocr-server/balancer.py` on `:8829` (`SHINRAI_OCR_REPLICAS`, default 3; `1` restores the old single server). Results were identical alone and together; no page was mixed with another.

## 3. Three real English documents, all at once (the real test)

RL notes (35 pages, charts, code, a handwritten page), TPC brochure (25 pages, image-heavy), YEIDA brochure (20 pages, fully scanned). 80 pages.

| Setting | Wall time | Result |
|---|---|---|
| Box's old ingest (`:8209`) | 124 s | two files refused with HTTP 422 (old code, no OCR cap) |
| Current code, 2 OCR pages per document | 929 s | 33 of 45 pages of two files failed on the first pass; the TPC brochure lost 30 chunks and its 3 chart pages (`ocr_unavailable`) |
| **Current code, 1 OCR page per document** | **423 s** | **no failed page; every file whole** |

Per document with 1 worker: RL notes 273 s (218 chunks), TPC 305 s (94 chunks), YEIDA 424 s (295 chunks). The TPC brochure read alone took 207 s (94 chunks), the same as in the 1-worker run, so the loss was caused by load, not the file.

**Cause:** each document sent 2 pages at once; 3 documents queued 6 pages on 3 processes and the surplus waited until LiteParse gave up ("error sending request"), losing the page. **Fix applied:** `SHINRAI_INGEST_OCR_WORKERS` default 2 to 1 in `liteparse_text.py` (rule: workers x documents in flight <= OCR processes). A single document alone now reads on one process, so it is slower than before.

## 4. Accuracy

**Real English pages, read by eye from the page image against the reading (1-worker run):**

| Page | Exact facts found |
|---|---|
| YEIDA p6 (printed scan: percentages, dates, order number) | 16 / 16 |
| RL notes p6 (code and output) | 8 / 8 |
| TPC p11 (chart labels) | 10 / 10 numbers correct (the `\|` separator in "133 Students \| 47%" is dropped) |

Mean OCR confidence: RL 0.96, YEIDA 0.92, TPC 0.90. Flagged low-confidence pages: RL p29, TPC p10 and p15, YEIDA p15 and p16. YEIDA p19 is genuinely blank. Small defects seen: missing spaces ("toAllottees"), a logo reading as noise, chart axis labels partly missed (RL p4: "30" and "25" missing, "Y Values" read as "vynes").

**Exact-truth test scans** (pages drawn from known text, `ingest/eval/make_exact_fixtures.py`):

| File | Recall | Precision | Exact facts |
|---|---|---|---|
| English contract (2 pages) | 99.6% | 99.6% | 11 / 11 |
| Japanese invoice | 89.4% | 92.3% | 5 / 14 |
| Mixed JA/EN minutes, scan-look | 66.9% | 90.3% | 9 / 14 |

Japanese was set aside as asked, but the invoice shows real weaknesses to return to: `¥` read as `7` or dropped (`7360,000`), `@` read as `a`, `〒` as `F`, `INV` as `NV`, and a stray `C` before a phone number.

## 5. Problems found

1. **Memory (not fixed).** OCR processes grow with real pages: about 12-15 GB each after ~15 English pages, up to 30-37 GB each (about 97 GB total) after about 200 pages of mixed documents. The English engine is the main cause (about 10 GB after two pages; the Japanese engine about 3 GB). My earlier estimate of about 4.5 GB total came from tiny synthetic pages and was wrong. Memory settings tried (malloc arenas, allocator strategy, eager delete, thread count) made no difference. I restarted the replicas twice to free memory. Options: restart a replica when it passes a memory limit, or lower the detector size (accuracy trade-off); needs a decision.
2. **Box ingest is an old copy.** The box's own ingest (`:8209`) lacks `image_text.py`, `text_hygiene.py` and newer chunker/quality code, and its venv lacks `xlrd` (needed by the new `.xls` parser). Not deployed.
3. **Eval artifact (fixed in the tool).** A table arrives as a parent chunk plus one chunk per row, so counting both halves precision (invoice 58% became 92% once de-duplicated). This is not a pipeline bug.
4. **Shared box.** Another process's memory pressure killed one of my test servers during the run; the box is shared.

## 5b. Memory limit (added after the report above; deployed and verified)

Each OCR process now restarts itself when it passes a memory ceiling (`SHINRAI_OCR_MAX_RSS_MB`, default 16384; replicas 2 and 3 get 15% and 30% more so they do not restart together). A process over its ceiling takes no new pages, finishes the page in progress, exits, and `ocr-server/run_replica.sh` starts a fresh one (about 0.5 GB again). The balancer sends refused pages to another replica and, if every replica is restarting at once, holds the page up to 90 s (`SHINRAI_OCR_BALANCER_WAIT_S`) instead of failing it.

Tested on the box with a deliberately tiny ceiling (3 to 3.9 GB, so replicas restarted constantly) under 3 pages at a time of real documents:

| Run | Pages read | Failed | Restarts |
|---|---|---|---|
| First (no waiting, same ceilings for all) | 4 / 18 | 14 | all 3 at once, so no replica was left to serve |
| After waiting + staggered ceilings | 17 / 18 | 1 (HTTP 500) | |
| After fixing the balancer (it did not handle a connection dropped by a restarted replica; now it retries on another replica and opens a fresh connection per page) | **36 / 36** | **0** | 21 more restarts, no balancer error |

Deployed on the live OCR: 3 supervised replicas, ceiling 16 GB (verified: `SHINRAI_OCR_MAX_RSS_MB=16384` on replica 1, 3 `run_replica.sh` loops, 3 pages through the tunnel in 2.8 s). Box memory fell from 77 GB to 41 GB after the restart.

**What this does and does not do:** it caps the worst case (previously 30 to 37 GB per process) at about 16 to 21 GB, but typical use still sits at 12 to 15 GB per process because of the English model, so three replicas still cost about 40 GB. Lowering the typical figure needs a smaller runtime for the same models (ONNX Runtime is the next thing to measure) or fewer replicas.

Backups on the box: `server.py.bak-20261018b`, `balancer.py.bak-20261018b` (and `server.py.bak-20261018`) in the ocr-server folder.

## 5c. Fixes for the defects in section 4, and a crash found on the way

**A crash that was found while testing the fixes (fixed).** Three real PDFs sent to the ingest sidecar at the same moment crashed it with a segmentation fault (twice in four runs), killing every document in flight. The native trace showed `pypdfium2 get_page` crashing while two other threads were inside `liteparse.parse`: PDFium is shared by both libraries and is not thread-safe, and the sidecar parsed documents in threads. Documents are now parsed in separate worker processes (`shinrai_ingest/parse_pool.py`, `SHINRAI_INGEST_PARSE_WORKERS`, default 3; `0` restores threads). A worker that crashes loses only its own document (the caller gets a retryable 503) and is replaced; page rendering is serialized. Verified: the same three real documents at once ran to the end with no crash (417 s, 3 files whole, 218 / 94 / 281 chunks).

| Defect | Fix | Result on the three real documents |
|---|---|---|
| E-mails and decimals split by spaces | put back from the PDF's own text (`repair_spaced_tokens`) | TPC p25: 4 addresses whole, 0 split (was 4 split); p9 decimals split 3 to 0 |
| `ICICI` read as `IClCl` | corrected only against the document's own spelling, 2+ sightings (`fix_capital_il`) | YEIDA: correct `ICICI` 14 to 27 |
| Logo noise at the top of every page | dropped when low confidence (below 0.70), 10 characters or fewer, no digit, top 18% of a well-read page (`is_logo_noise`); thresholds measured on the YEIDA logo | 15 junk items dropped; one `Authorit` fragment remains (p10) |
| Glued words (`toAllottees`, `letter.and`) | narrow rule on OCR text only (`fix_missing_spaces`) | 4 occurrences to 1 |
| Items the page text lost | OCR items missing from the page text are added back (`lost_items`) | restored 8 on YEIDA and 2 on TPC |
| Dropped commas in number lists (`43,44,45` read as `4445`) | **not fixed** | needs a better OCR reading; no safe rule exists |
| RL notes p4 chart tick labels (30, 25, 10, 5) | **not fixed** | they are in the page's boxes (citations still highlight them) but not in the chunk text; the merge that drops them varied between runs, and the safeguard above does not catch them because the same numbers appear elsewhere on the page |

All of these are in the working tree only and need a restart of the ingest sidecar to take effect. Ingest tests: 974 pass (1 known Windows ODL failure).

## 5d. 2026-10-19: the 206 box after its reboot, number fixes, text-only throughput

**The box rebooted** (up since 17:47 on 2026-10-19). Files and environments survived; every service was down and RAM showed 128 GB instead of 188 GB. The bring-up script started the models, the 3 OCR processes + balancer and the ingest (3 parse workers). Your laptop's logon task ran the same script at the same moment as a manual run, which left two keep-alive loops per OCR process; `ops/shinrai-box-plane-up.sh` now takes a lock (a second run exits at once) and the duplicates were removed.

**Number fixes, live on the box (three real documents at once, 456 s, no crash):**

| Check | Before | After |
|---|---|---|
| TPC p25 e-mail addresses whole | 0 of 4 | 4 of 4 |
| TPC p9 decimals split by a space | 3 | 0 |
| YEIDA `ICICI` read correctly | 14 | 27 (1 misread left) |
| YEIDA p10 row 7 `43,44,45,47,48,65,66,67` | `43,4445,47.48.65,66,67` | exact (OCR close-up re-read) |
| RL p4 chart ticks 30 / 25 / 10 on their own lines | 0 of 3 | 3 of 3 (the chunker dropped lone numbers as page numbers) |
| Glued words (`toAllottees`, `ifApplicable`) | 4 | 1 |

Two of my own first attempts were wrong and corrected the same day: the "lost items" safeguard appended pieces of numbers (`13 .7% 12 .7%`) because it counted the boxes of `13.7%` as missing, and the close-up re-read first rejected a crop that caught the `o.` of `No.` in front of the number. Remaining: `Shop No.1,569` still reads `1569` (a number with no separator at all cannot be told from a real 1569), and the replicas still sit at 12 to 15 GB each after real pages.

**Text-only PDFs (no OCR), 24 eight-page text brochures, 4 sent at a time (the backend never runs more than 4):**

| Parse workers | Wall time | Documents per minute |
|---|---|---|
| 1 | 168 s | 9 |
| 3 (default) | 79 s | 18 |
| 6 | 71 s | 20 (limited by the 4 clients, not the workers) |

A one-page text PDF takes about 0.06 s (hundreds to thousands per minute); an 8-page one about 3 s of parsing each once 3 workers share the load. The backend's own cap of 4 documents at a time is the real ceiling.

**Parsing now runs on the box.** The laptop backend's `SHINRAI_INGEST_URL` points at `http://127.0.0.1:8219`, a tunnel to the box ingest (`:8209`); the backend was restarted and its health check reaches the box (verified in the box ingest log). The laptop's own ingest on `:8209` stays for the Factory container, limited to 1 parse worker.

## 5e. 2026-10-19 (later): OCR memory fixed, Gmail reviewed and hardened

**OCR memory, measured on the box.** The English engine was the heavy one (10.0 GB after four real pages). Tested on the same four pages:

| Setting | RSS after 4 pages | Time per page | Text vs baseline |
|---|---|---|---|
| baseline (6 text lines per batch) | 10.0 GB | 6.4 / 12.9 / 10.8 / 4.5 s | reference |
| **1 text line per batch** | **5.8 GB** | 6.6 / 12.4 / 12.8 / 5.5 s | 99.6 to 100% identical |
| 4 threads | no change | no change | |
| smaller detector size (1920 / 1440) | more (11.8 / 11.2 GB) | | |
| Paddle IR optimisation off | 8.5 GB | 4x slower | |
| line widths rounded to fewer shapes | no change | no change | |

`SHINRAI_OCR_REC_BATCH=1` is now the default in `ops/shinrai-box-plane-up.sh` (`SHINRAI_OCR_CPU_THREADS` is also a knob). Live, three real documents at once (80 pages): the OCR processes ended at **6.2 / 8.4 / 8.2 GB instead of 12.9 / 15.1 / 13.0 GB** (about 23 GB in total instead of 41 GB). The run took 503 s instead of 458 s (about 10% slower) and the text matched the earlier run (similarity about 1.000). The 16 GB restart ceiling stays as the safety net.

**The box's load average of 19 to 28 was not ours.** Our services were idle; `vmstat` showed 22 to 25 processes blocked on disk (35% I/O wait) from other users' jobs on the shared disk. It fell to 1.3 later.

**Gmail: reviewed, and hardened for "connected for ever".** A set of fixes by another editor was already in the tree and I reviewed and tested them: history paging (a mailbox with more than 100 changes lost the rest), a queue for changed threads beyond the 10 per tick cap (they were silently dropped), the cursor read before the listing (mail arriving in between was skipped for good), a deleted thread (404) no longer stops the sync, one unreadable IMAP message no longer wedges a mailbox, and reply drafts are no longer held back for ever by an attachment stuck in "processing". All mail smoke tests pass. I added:

- **Access tokens are cached** until 2 minutes before they expire, and concurrent callers share one refresh. Before, every sync tick, attachment and inbox request asked Google's token endpoint for a new one.
- **An expired or revoked Google login (`invalid_grant`)** is now a clear state: it logs once, answers `google_not_connected` so the UI offers Connect Google, and is not retried for 30 minutes (cleared the moment the user reconnects or disconnects). Before, it failed with a generic error every 3 minutes for ever. A Google app in "Testing" status makes refresh tokens last 7 days, so this will happen; the real cure is in the Google Cloud console (check the app's publishing status).
- **The token request has a 20 s timeout**, so a token endpoint that never answers cannot hold a poller slot.
- **A deadline per mailbox** (`SHINRAI_SYNC_MAILBOX_DEADLINE_S`, 600): a mailbox that hangs is let go and not started a second time until it finishes.
- **At most 2 mailboxes use the model at once** for triage and reply drafts (`SHINRAI_SYNC_MODEL_PARALLEL`), so many connected mailboxes queue fairly instead of all hitting the one model.
- **A tick that throws no longer stops the loop for good** (the next tick is always scheduled).

Backend: 2,417 unit tests pass (10 new for the above), typecheck is clean, and the sync, reply-draft, IMAP, email-indexing, grounding and route smoke tests are green. Not tested: a real Google account being revoked, and many mailboxes at once.

## 6. Changes in the working tree (uncommitted)

- `ingest/ocr-server/server.py` — engine pool, default 1 (kept, but measured useless in one process)
- `ingest/ocr-server/balancer.py` — new least-busy balancer (waits for replicas, retries dropped connections)
- `ingest/ocr-server/run_replica.sh` — keeps a replica alive; `server.py` also gained the memory ceiling and drain-then-exit
- `ingest/tests/test_ocr_memory_limit.py` — new
- `ops/shinrai-box-plane-up.sh` — 3 replicas + balancer
- `ingest/shinrai_ingest/adapters/liteparse_text.py` — OCR workers default 1
- `ingest/eval/concurrent_eval.py`, `make_exact_fixtures.py` — new test tools
- Tests: `test_ocr_balancer.py`, `test_ocr_engine_pool.py` (new), `test_ocr_rescue.py`, `test_ocr_engine_eviction.py` (updated); ingest suite 938 pass, 1 known Windows ODL failure
- Deployed on the box: `server.py`, `balancer.py`, the bring-up script (3 replicas running). The new worker default is only in your laptop working tree; restart the local ingest to pick it up.

Test files left on the box: `~/temp_data/pooltest` (copies of the three PDFs, fixtures, logs).
