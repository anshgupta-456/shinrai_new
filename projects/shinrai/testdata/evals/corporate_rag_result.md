# Corporate RAG evaluation — EnronQA, 200 files, 218 questions + a 100-file held-out set (2026-11-06)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Harness: `corporate_rag_prep.py` (corpus) + `corporate_rag_eval.mts` (run). Raw results (git-ignored):
> `.dev-data/evals/corporate-rag/` — `results/` (after round 1), `results-fixA/`, `results-fixAB/`, `results-final/`
> (round 2 step by step), `results-before-fix/` + `results-fix1/` (round 1), `results-cite-base/` +
> `results-cite-final/` (round 3, citations through the full Assistant; `results-cite-fix/` + `results-cite-directive*/` + `results-cite-control-*/` are the instruction-wording experiment); held-out set
> `.dev-data/evals/corporate-rag-ho/` — `results-before/`, `results-after/`.
>
> **Status:** measured, fixed in three rounds, re-measured after each change, and confirmed on a held-out set of fresh
> e-mails from other mailboxes that no fix was tuned on. Nothing committed.

## Headline
| Metric | First run | After round 1 (e-mail headers) | **After round 2 (final)** |
|---|---|---|---|
| Answers fully correct (LLM judge, strict) | 75.7% | 78.9% | **93.1%** |
| Fully or partly correct | 78.0% | 80.7% | **94.5%** |
| "Can't find" answers | 5.0% | 2.8% | **0%** |
| After a hand audit of every non-correct answer | ≈ 80% | ≈ 83% | **≈ 96.3%** (8 genuine mistakes in 218) |
| Judge-free: answer-specific reference words in the answer | 0.757 | 0.778 | **0.869** |
| Answers carrying a citation / citing the right e-mail | 91.3% / 97.5% | 93.6% / 98.5% | 93.6% / 97.1% (the 5 others cite a twin copy of the same e-mail; all 5 answers correct) |
| Unsupported citations | 0 | 0 | 0 |
| Right e-mail ranked #1 / in top 3 | 96.8% / 99.5% | 97.2% / 100% | **97.7% / 100%** (MRR 0.988) |
| Chunks for 200 e-mails | 2,533 | 1,522 | **1,264** |
| Latency, retrieve + answer (1 user) p50 / p95 | 3.7 s / 8.8 s | 4.0 s / 7.3 s | **4.3 s / 5.9 s** |
| Time to first answer token p50 / p95 | 1.1 s / 2.3 s | 1.4 s / 1.8 s | 2.0 s / 2.4 s |

**Round 2 is significant:** from round 1 to final, 34 answers became correct and 3 stopped being correct (exact
McNemar p < 0.001). **On fresh e-mails from other mailboxes (held-out set, 132 questions)** the same fixes took
answers from **75.0% to 92.4% fully correct** (+26 / −3, p < 0.0001), and the model still refused 40 of 44 questions
whose e-mail is not in the corpus (90.9%, unchanged from before the fixes).

## What was tested
- **Dataset:** EnronQA (`MichaelR207/enron_qa_0922`, test split). Real company e-mail from the public Enron
  corpus. Each e-mail has questions written to be answerable only from that e-mail, plus a gold answer,
  a rephrased question, acceptable alternates and known-wrong answers. **The e-mail is the retrieval
  ground truth; the gold answer is the answer ground truth.**
- **Dev corpus (where the failures were studied and fixed):** 200 e-mails from 14 mailboxes (Skilling, Lay,
  Kitchen, Dasovich, Shackleton, …), deduplicated, written as **90 .txt, 50 born-digital .pdf, 40 .docx, 20 .md**.
  Distractors are the same people's other mail. Median 254 words per e-mail. 218 questions (+218 rephrased).
- **Held-out corpus (checks the fixes on data they were not tuned on):** 100 e-mails from 10 *other* mailboxes
  (Platter, Shively, Allen, Lokay, Farmer, Sanders, …), none of the dev e-mails, 132 questions — plus **44 questions
  whose e-mail is left out of the corpus** (40 from the same mailboxes), where the right answer is "I can't find it".
- **Path (the product's own code):** `ingestDocumentBytes` (the Files-upload pipeline; parsing and chunking run in
  the box's ingest sidecar, laptop :8219 → box :8209, as they do for live Corporate) → GBrain on this laptop
  (Sudachi/BM25 + bge-m3 dense + bge-reranker, embed/rerank on the box) → `groundInBrainDetailed` (what every
  Assistant turn calls) → Assistant persona + grounding block + the grounded task directive → genius
  (**Qwen3.5-9B Q4_K_M on 192.168.30.206, 1 generation slot**, temperature 0) → `verifyCitations`.
  Isolated tenants (`eval-corporate-rag`, `eval-corporate-rag-ho`) and scratch DBs: the operator's Corporate files
  were not touched.
- **Not in the path:** the Hermes agent runtime (planning, tools, memory). See "Latency" for what that adds.
- **Grading:** LLM judge (the same Qwen3.5-9B, JSON verdict vs gold + alternates + known-wrong answers), a judge-free
  word metric, and a **hand audit of every answer not judged correct**.

## Round 2 — why answers were wrong when the right e-mail was found
After round 1, 46 of 218 answers were not fully correct although the right e-mail reached the model every time.
Each was read against the excerpts the model saw (now saved with every answer) and the e-mail itself, and every
answer-bearing chunk was traced through GBrain's search with and without its filters:

| Cause | Cases | What happened |
|---|---|---|
| **Duplicate suppression removed the answer** | 17 | GBrain treated a chunk that begins with its neighbour's 200-character overlap as a duplicate of it, *before* the reranker scored anything. Every chunk after the first starts that way, so once one chunk of an e-mail was kept both of its neighbours were dropped, whatever they said. The "$66" football-pool chunk ranks **#1** when the filter is off and never reached the model. |
| **At most three excerpts per document** | 4 (+ 2 above) | `PER_DOC_CAP=3`: a 6–16-chunk e-mail showed three passages, picked by resemblance to the question. The introducer's name, the "To GOP Activists" line, a URL — none resemble the question. |
| **A quoted reply read as a table** | corpus-wide | `>    Dear Ken:` looks like two aligned columns (">" and the text) and a few digits passed the digit-row test: a quoted message became one 4,050-character "table" chunk (a ranked excerpt is clipped to 1,200, so the answer at character 2,535 was never shown) plus one chunk per quoted line — 86 chunks for one e-mail. |
| **Lotus Notes headers split line by line** | corpus-wide | An empty `cc:` line broke the run of header lines, and a Notes forward has `To:`/`Subject:` but no `From:`: 182 of 434 .docx chunks were one-line `Key: value` chunks that crowd real passages out of the candidates. |
| Model refused on a technicality | 6 | "mentions Bob Porter *of* Management Insights but does not state he founded it" — mostly gone once the model reads the whole e-mail. |
| Wrong message in a thread / plain model error | ~6 | a forward's date given for the original's; "she" resolved to the wrong person. |
| Judge error or debatable reference | ~8 | the e-mail says ".145 cents", the reference "$0.145"; "Muni/Co-op … and the CRs" judged wrong for naming the CRs. |

## Round 2 — fixes
1. **GBrain duplicate suppression judges each chunk's own text** (`brain/shinrai_gbrain/server.py` `_own_text`,
   `_dedup_candidates`). The overlap-neighbour rule is gone; two chunks are duplicates only when the text each one
   shows is (near-)identical. The test that pinned the old behaviour encoded the defect and was rewritten.
   **Affects every product's search**, not only e-mail.
2. **The best-matching short document is grounded whole.** GBrain `/search` takes `whole_document_chars`: when the
   top-ranked document's text fits, it comes back in reading order (`whole_document` — the same chunks as the Files
   preview: no table-row copies, vision re-reads in place of their OCR; at most 64 parts). The BE asks for it by
   default (`SHINRAI_BRAIN_WHOLE_DOCUMENT_CHARS`, default 8000 characters ≈ 2,000 tokens; `0` turns it off) and shows
   that document first as `[1]–[k]`, **each chunk still its own citation** (a citation still highlights the passage
   it came from), then the ranked excerpts of other documents. "[1] is the strongest match" becomes "[1]–[k] are the
   best-matching document, whole and in reading order" in the sources block and in the task directive
   (`turnGates.groundedTaskDirectiveFor`, now used by `agentRuntime.ts`). Query-time page vision still picks the
   pages *search* found, best first (`OcrPageHit.rank`). A GBrain without the knob ignores it; a malformed or
   foreign `whole_document` is dropped and the ranked excerpts ground the turn as before. Documents longer than the
   budget (contracts, reports) are unchanged. Used for 209 of 218 dev questions (median 5 parts).
3. **Quote markers are not a column** (`ingest/shinrai_ingest/chunker.py` `_QUOTE_MARK`): `_looks_like_table`
   judges the quoted text; a table inside a quote is still a table.
4. **Lotus Notes headers** (`chunker.py`): an empty `cc:`/`bcc:` line joins a header run, and `To:` + `Subject:` is a
   header like `From:` + `Sent:`; e-mail keys must still be most of the block's KV lines, so invoices and forms keep
   the W3.2 atomic lines.

Not changed: the grounding rules' refusal wording. A looser rule was drafted for the "technicality" refusals, but
after fix 2 only 2 such refusals remained, and a looser rule risks answers to questions the corpus cannot answer.

**Tests, all test-first and mutation-checked (each fix broken on purpose; the tests caught every meaningful break):**
GBrain `tests/test_diversify.py` (10) + `tests/test_whole_document.py` (11) — full suite 713 pass (+1 Windows-only
`chmod 700` test); BE `tests/unit/wholeDocumentGrounding.test.mts` (14) + `ocrPageVision.test.mts` (+1) — full unit
suite 2,800 pass, typecheck clean, grounding smokes (brain-grounding, reply-draft, citation-ladder, turn,
inferred-sources, thread-context) pass; ingest `tests/test_quoted_reply_chunking.py` (7) + 6 in
`test_email_header_chunking.py` — full suite 1,037 pass (+1 known Windows ODL drill). Mutants: dedup 5, GBrain whole
document 8 (+1 equivalent), BE whole document 13, page vision 5, chunker 6.

**Deployed:** chunker fixes to the box's ingest sidecar (`~/temp_data/src/projects/shinrai/ingest`, backups
`chunker.py.bak-20261106b`; restarted with `~/temp_data/restart-ingest.sh`); GBrain on this laptop restarted with
the new code. Files already in the Brain keep their old chunks until they are read again; the GBrain and BE changes
apply to every search at once.

## Round 2 — results, step by step (dev set, 218 questions)
| Step | Fully correct | Partly | Wrong | "Can't find" | vs previous step |
|---|---|---|---|---|---|
| After round 1 | 78.9% | 1.8% | 16.5% | 2.8% | — |
| + duplicate-suppression fix | 86.2% | 1.4% | 11.1% | 1.4% | +19 / −4, p = 0.003 |
| + whole short document | 91.3% | 2.3% | 6.4% | 0% | +17 / −5, p = 0.017 |
| + quoted-reply and Notes-header chunking (final) | **93.1%** | 1.4% | 5.5% | 0% | +7 / −3, p = 0.34 (not significant alone) |

Share of answer-specific reference words present in what the model read: 0.824 → 0.855 → 0.883 → 0.883 (the
e-mails themselves hold 0.854: the rest of an answer's reference wording is the question generator's, not the
e-mail's). Context per question: ~6,400 → ~7,200 characters.
Of the 21 answers audited in round 1 as fragmentation failures, 18 are now correct (6 after round 1).

**What is still wrong (all 15 non-correct final answers, hand-audited):** 7 are judge errors or debatable references
(the answer matches the e-mail: ".145 cents", "$ .0800/MMBTu/day", "PGE/CG", "last Sunday", Phillip Love's own words).
8 are genuine model mistakes: "issued" where the e-mail says "withdrew"; the wrong field (NG-PRICE for CP ID 11360);
"called tonight" in a mail sent Monday 1:58 AM read as Monday; contacts named further down a 16-part e-mail missed;
"PURCHASE, NY" in the dateline not taken as the headquarters; Christmas-party dates from another message of the
thread; the Bob Porter "founded" refusal; the sender of a forwarded message.

## Held-out confirmation (fresh e-mails, other mailboxes)
100 e-mails from 10 mailboxes that are not in the dev set, 132 questions, indexed with the final chunker. **Before**
= the committed GBrain (old duplicate suppression) run read-only on a second port over the same index, with the whole
document off; **after** = the final configuration. The chunker fixes are in both, so this isolates fixes 1 and 2.

| Metric (held-out, 132 questions) | Before | **After** |
|---|---|---|
| Answers fully correct (LLM judge, strict) | 75.0% | **92.4%** |
| Fully or partly correct | 78.0% | **95.4%** |
| Wrong / "can't find" | 18.9% / 3.0% | **4.5% / 0%** |
| Judge-free: answer-specific reference words in the answer | 0.778 | **0.891** |
| Cited answers that cite the right e-mail; citation precision | 95.0%; 0.926 | **98.3%; 0.967** |
| Unsupported citations | 0 | 0 |
| Right e-mail ranked #1 / in top 3 / in top 8 | 96.2% / 98.5% / 100% | 96.2% / 98.5% / 100% |
| Latency end to end p50 / p95 | 4.4 s / 6.3 s | 4.7 s / 6.9 s |

26 answers became correct and 3 stopped being correct (exact McNemar p < 0.0001): the gain found on the dev set holds
on data the fixes were not tuned on.

**Questions whose answer is not in the corpus (44, 40 of them from mailboxes that are).** The right answer is "I can't
find it". The judge cannot score these (it holds the reference and calls a correct refusal "incorrectly claims the
information is missing"), so a refusal is read off the answer's opening with the product's own refusal pattern
(`citationLadder.ts` `REFUSAL_RE`) and every other answer was read by hand:

| | Before | After |
|---|---|---|
| Refused | 40 / 44 (90.9%) | **40 / 44 (90.9%)** |
| Answered from another copy of the same text in the corpus (correct) | 2 | 2 |
| Answered wrongly from a sibling e-mail | 2 | 2 |

The same four questions were answered before and after, and no question flipped: grounding the whole best-matching
document did **not** make the model answer questions the corpus cannot answer. The two correct ones are a forwarded
message that also exists in another corpus file (an IP address) and a newsletter footer repeated in every AnchorDesk
issue; the two wrong ones take a time ("9:30") and a phrase from a sibling e-mail of the same correspondent or
newsletter.

## Citations through the full Assistant (round 3)
Every number above is the direct path (grounding → genius). The Assistant the user talks to adds the Hermes agent
runtime, conversation history and the Sources row under each answer. An end-to-end check in the app (uploading a file,
then asking about it) found defects there that the direct path cannot show, so they were measured through Core's real
chat route: **30 dev questions** (evenly spaced), each in a fresh chat, followed by the same follow-up a user asks to
check an answer — *"Where in the document does it say that? Cite the source."* (`corporate_rag_eval.mts --phase
assistant`).

| Defect | What happened |
|---|---|
| **No Sources row when the answer has no [n]** | 46% of first answers carried no [n] marker. The BE already worked out which passages the answer came from and stored them as verified, but the UI listed only the numbers written in the text, so those answers showed no sources at all. |
| **A follow-up searched without its subject** | "Where in the document does it say that?" was searched on its own. Retrieval returned unrelated mail (job alerts, newsletters), and the answer cited those. The right e-mail was in the follow-up's search **0 times in 23**; 57% of follow-ups showed a wrong e-mail as the source. |
| **Numbers from an earlier answer** | In a longer chat the model sees its earlier answers and reused their numbers: a follow-up quoted the right passage word for word and cited it "[12]", that passage's number one turn earlier; this turn's sources ran [1]–[10]. The chip read "unsupported" and led nowhere. |
| **11 of 60 turns refused** | 8 × `503 agent_runtime_unavailable`, 3 × "hermes sku warm unreachable". While Hermes saves the previous run, its `/health` answers slower than the 2.5 s probe; Core took that for a cold runtime and called the warm service, which is the retired H200's (`SHINRAI_HERMES_WARM_URL` in `BE/.env`) and is gone. |
| **Sources lost to two matching faults** | Found while measuring the fixes. Any negative phrase anywhere in an answer counted as a refusal ("she *does not have* the opportunity to work in energy"), and a refusal gets no sources. And ".145 cents" in an e-mail was not read as a number, so an answer saying "0.145" matched nothing. |

**Fixes**
1. **The UI shows the sources an answer is made of** (`frontend/src/lib/citations/citedRefs.ts` `citationsShown`,
   used by `AgentThread.tsx`). Numbers written in the answer still decide the row. With none, the row lists the sources
   the verifier found *supported* or *partial* — never *unsupported* — the same evidence the BE already stored with the turn.
2. **A follow-up that names no subject is searched together with the previous question** (`BE/src/lib/followUpQuery.ts`,
   `routes/chats.ts`). It applies only when a message points back (*it, that, this, there…*; *それ, その, そこ…*) and brings at most
   three topic words of its own, or, in Japanese, is 24 characters or fewer. The search becomes the previous question
   plus those words. Every other message is searched exactly as typed, and the model always reads the user's own message.
3. **A number from an earlier answer is repaired** (`citationLadder.repairCitationMarkers`, called in `agentRuntime.ts`).
   A marker that names no source of this turn becomes the passage(s) holding the claim beside it, judged by the same
   text-evidence test as the inferred sources, or it is removed when no passage holds the claim. A number that names a
   real source is never touched. A turn that used a tool keeps its numbers (tool results are numbered on their own).
   The message and the stored turn are both repaired.
4. **A busy runtime is not a cold one** (`BE/src/lib/hermesSkuWarm.ts`). A `/health` timeout is retried twice with
   10 s probes. Only a runtime that answers not-OK or refuses the connection is warmed, and if the warm service is
   unreachable but the runtime now answers, the turn goes on. A runtime that is really down still fails closed.
5. **Inferred sources** (`citationLadder.ts`): only the opening sentence decides whether an answer is a refusal, and it
   also knows "no excerpt…", "none of the provided…", "…does not exist in…". A decimal without its leading zero
   (".145", "$.08") is a number. Measured on 88 answers to questions the corpus cannot answer and 704 answers judged
   correct: the opening rule catches all 80 genuine refusals (the other 8 answered from a copy or a sibling e-mail) and
   takes 3 correct answers for a refusal. The whole-answer test missed 3 refusals and took 8 correct answers for one.

**Tried and not kept: asking for [n] in the instructions.** Two lines were added to the grounded task: *"put the
excerpt's number right after the fact it supports"* and *"numbers in earlier messages refer to other excerpts"*. They
worked for citations: [n] markers in direct answers rose from 93.6% to 99.5%, and in the Assistant's first answers to
77%, with a Sources row on 97%. But they cost answers, measured on all 218 dev questions:

| Grounded-task wording | Fully correct | vs. unchanged wording |
|---|---|---|
| Unchanged (round 2 final) | **93.1%** | — |
| + both lines | 91.2% | 2 better, 6 worse |
| + the "earlier numbers" line only | 91.3% | 1 better, 5 worse |

With the unchanged wording the same questions return the round-2 answers **word for word** (run twice), so the changes are
caused by the wording, not by chance. Four of the losses are real: the wrong person named, a recipient dropped, and
"not stated" for a fact the e-mail states, twice. The only gain is one "technicality" refusal that went away. Each change
alone is within noise (p = 0.2–0.3), but both variants moved the same way. Accuracy decides it; fixes 1, 3 and 5
cover the missing and stale numbers without touching the prompt. The wording is unchanged, with a note in `turnGates.ts`
to measure any change there.

**Results (the same 30 questions, before → after; the shipped configuration)**
| | First answer: before | **after** | Follow-up: before | **after** |
|---|---|---|---|---|
| Turns completed | 26/30 | **30/30** | 23/30 | **30/30** |
| Answer carries an [n] marker | 54% | 33%¹ | 57% | **97%** |
| A Sources row is shown | 54% | **87%**² | 57% | **100%** |
| The right e-mail is among the sources shown | 54% | **87%** | **0%** | **100%** |
| A wrong e-mail shown, the right one not | 0% | 0% | 57% | **0%** |
| The right e-mail is in the turn's search | 100% | 100% | 0% | **100%** |
| Latency p50 | 13.2 s | 16.2 s³ | 15.5 s | 16.0 s |
| First answer judged correct | 26/26 | 27/30⁴ | | |

¹ The prompt is the same in both runs; how often the agent writes [n] varies from run to run (54% and 33%).
² 80% measured live; 87% once fix 5 is applied to the same answers (it rescued 2; nothing else changed in any of the
three runs re-scored, and no answer gained a wrong e-mail).
³ The box was busier (the Brain search timed out on some questions of the parallel runs); one first answer took 121 s.
⁴ Same prompt and excerpts as before: the agent's answers vary between runs (23 of the 26 questions answered in both
runs got the same verdict). The three misses: ".145 cents", which the e-mail says, judged against the reference
"$0.145" (judged correct when asked again); `evalrag-097#1`, right in 2 of 3 repeats; and "Steve made Anita stop
crying" for "stop working on the book because she was crying", a genuine mistake.

**Still open.** 4 of 30 first answers still show no Sources row: very short or reworded answers ("her V.P.", "the
apx", a restatement of the question). They share fewer than the 3 distinctive words the matcher requires, and lowering
that bar would attach sources to text they do not support. The stale-number case did not occur in these 60 turns (it
needs a longer chat): it is covered by tests, not by this measurement, and chats stored before the fix keep their old
numbers.

**Tests:** `BE/tests/unit/citationRepair.test.mts` (10), `followUpQuery.test.mts` (10), `citationInference.test.mts`
(+4), `hermesSkuWarm.test.mts` (+4); `tests/inferred-sources.smoke.mjs` (+4: stale → the passage holding the claim, in
the message and the stored turn; unsupported stale removed; a tool turn untouched; a follow-up searched with the
previous — newest — question); FE `tests/unit/citedRefs.test.mts` (+4). 30 mutants across the six changed files, all
caught. BE unit 2,827 pass (+1 timing test in an unrelated new file that passes alone), typecheck clean, grounding
smokes green; FE unit 655 pass, typecheck clean. Checked in the app: an answer with no [n] now shows its Sources row
("Supported 100%"), and the chip opens the passage.

**A busy box no longer leaves a turn with no excerpts.** Core gives a Brain search 30 s
(`SHINRAI_BRAIN_SEARCH_TIMEOUT_MS`), but GBrain waited up to 60 s for the box to embed the question and up to 30 s for
the reranker. Under load the reranker used its full 30 s, Core hung up first, and the turn was grounded on nothing.
The model then said "I don't have access to your inbox" (1 to 5 questions per 218-question run). GBrain already falls back
when a step fails (no vector lane / keyword + vector order), but too late. Now a search and a memory recall wait at most
**8 s** for the embedding and **12 s** for the reranker (warm: ~50 ms and ~1 s for 50 passages). The settings are
`SHINRAI_GBRAIN_SEARCH_EMBED_TIMEOUT_S` / `_RERANK_TIMEOUT_S`, read when used and never longer than indexing's waits.
A Spark backend's retries stop at the same limit. Indexing keeps its 60 s / 30 s: no person waits on it, and a failed
index costs a retry. A search slower than 5 s (`SHINRAI_GBRAIN_SLOW_SEARCH_LOG_S`) logs one line saying where the time
went, e.g. `slow search 13.8 s: embed 0.5 s, rerank 12.2 s (gave up), the rest 1.1 s`
(`brain/shinrai_gbrain/backends.py`, `server.py`).

| Measured | Result |
|---|---|
| Reranker overloaded on purpose (40 parallel 50-passage requests on the box) | A plain rerank waited 21–23 s. The search gave up the rerank at 12 s and returned 7–8 excerpts in 13–14 s; before, it waited the reranker out (up to 30 s) and Core, at 30 s, got nothing. |
| The fallback order (no reranker, 218 questions) | Right e-mail first **94.0%** (97.7% with the reranker); in the top 8 **99.1%** (100%). |
| 218 questions through the answer path, normal load | 0 Brain timeouts; all 218 answers word for word the same as round 2 (93.1%); 1 slow search logged (6.1 s, of which the reranker took 5.8 s). That run's box was less busy than the runs that timed out, so the overload test above is the evidence for the fix. |

Tests: `brain/tests/test_search_time_limits.py` (16: the real clients against a loopback "box" that answers slowly,
so the waits are real HTTP waits; indexing still waits; memory recall too; Spark retries stop at the limit; the
settings). 15 mutants, all caught. GBrain suite 729 pass (+1 Windows-only `chmod 700` test).

## Found on the way (2026-11-07)
- **The H200 was still in the live configuration.** The H200 is gone; the model plane is 192.168.30.206. Core's `BE/.env`
  still pointed at four services that only ran on the H200: Spark (`SHINRAI_SPARK_URL`, :8900), SIL (`SIL_BASE_URL`, :8700),
  Unlimited-OCR (`SHINRAI_UNLIMITED_OCR_URL` / `SIL_PRODUCT_OCR_URL`, :9010) and the Hermes warm service
  (`SHINRAI_HERMES_WARM_URL`, :8899). Nothing listens on any of them here. Each was checked for what it changes: none
  feeds a working path. The model URL is explicit, ASR is pinned to the sidecar, Unlimited-OCR is opt-in with the same
  deterministic fallback, and local-first is off. So they are commented out with a dated note, and Core's health now says
  "not configured" instead of probing a dead port on every call. The Hermes start script's `~/.shinrai/spark-cutover.env` had
  the same addresses (embed and rerank pointed at the H200's Spark); it now names the box's :8220/:8221. Comments that said
  the runtimes live "on the H200" now say this laptop. Both originals are in `~/.shinrai/backups/`.
- **"Core DOWN" after the reboot was Core not answering, not Core stopped.** One Core process ran the whole time. The
  bring-up check gives `/health` 8 s, and right after boot Core's first whole-inbox pass (5,700 threads) took 255 s on a
  paged-out process. Measured afterwards: `/health` p50 175 ms and one 41 s stall in 4 minutes. That pass is not the cause:
  on a copy of the database it runs in 58 chunks of at most 0.5 s each and yields between them. The cause is memory. This
  laptop had 1.0 GB of 7.5 GB free, and Core had 21 MB of its 147 MB in RAM, GBrain 4 MB of 610 MB. Desktop apps
  (ChatGPT ~1.2 GB, Claude ~1.4 GB, Chrome ~1 GB) hold the rest, so every whole-inbox pass or search first pages the
  service back in. Not a code fix: free memory on this laptop, or move Core and GBrain to a machine with RAM to spare.
- **A citation to a deleted file said "Preview available for PDF originals only".** Deleting a file does remove it from the
  Brain (checked: no deleted test file is returned). But a chat that cited the file earlier still shows its excerpt, and the
  preview took Core's 404 for a format problem. It now says "Document not found" / 「文書が見つかりません」
  (`frontend/src/lib/citations/previewMode.ts`, tested, 3 mutants caught).

## Round 4 (2026-11-26) — a citation must hold its claim; a refusal should not list what it found
Live, asked about an interview no excerpt mentioned, the Assistant said so and then listed the mail it had been shown, each
line cited, every chip "Supported 100%". Two separate faults.

**1. The verifier checked only the number.** A marker was *supported* whenever its number named a source of the turn and
no figure beside it was missing from that source, so every claim without a figure passed at 100%. Now the claim's own words
must be in its source (`citationLadder.claimSupport`, `claimsByRef`). Measured offline on the stored answers (no model run):
each correct answer's claims against the e-mail that holds them, and the same claims against the best-ranked *other*
document in that answer's sources — the closest wrong source.

| Share of the claim's words in the source | Dev, right e-mail (191) | Dev, other document (172) | Held-out, right (114) | Held-out, other (94) |
|---|---|---|---|---|
| below 0.2 → *unsupported* | 2.1% | 66.9% | 1.8% | 58.5% |
| below 0.4 → at most *partial* | 9.9% | 89.5% | 7.9% | 88.3% |

The first version judged only the sentence before a marker and called 32% of correct citations less than supported: the
sentence before a marker is often a pointer (*"These details are found in the email forwarded by…"*) with the facts above
it. The claim is now that sentence or everything written since the previous marker (a list item stands alone), and figures
count as words. The thresholds were picked on the dev set and held on the held-out set. Not judged by words: claims with
fewer than two words to check, an English claim about a Japanese source or the reverse. (Turns that used a tool were
first left out too; live, a project turn with 3 tool calls then cited sources that did not hold its claims at "Supported
100%". The page shows this turn's source n under [n] whatever the model meant, so tool turns are judged the same way.)

**2. The no-answer wording — tried twice, not kept.** The grounded task's last line was lengthened to tell the model not to
go on after saying that no excerpt answers: (a) *"…say so plainly in one sentence. Do not list, summarise or cite excerpts
that do not answer it."*, (b) *"…say so plainly in one sentence and stop there: do not go on to describe the excerpts."*
Held-out set, all with the same retrieval, temperature 0. The judge model is not a stable refusal counter (two refusals
judged *abstained* before came back *incorrect* with the same meaning), so refusals are counted with the opening-sentence
test of `citationLadder.isRefusal`:

| Wording | Refusals (of 44 unanswerable) | …listing excerpts | …citing [n] | Chars after the refusal | Correct (132 answerable) | Answers with a citation |
|---|---|---|---|---|---|---|
| Unchanged | 39 | 10 | 15 | 353 | 91.7% | **96.2%** |
| (a) | 32 of 37 run* | 5 of 37 | 9 of 37 | 284 | 92.4% | **83.3%** |
| (b) | 39 | 5 | 9 | 285 | 92.4% | **84.1%** |

\* the VPN dropped after 37. Both halve the listing in refusals and leave accuracy where it was (3 verdicts change, the
same 3 both times, net +1). Both also take the closing `[n]` off about one correct answer in eight (16–18 answers lose it,
none gain one); the text is otherwise word for word the same. Since (b) never says "cite", it is not the word: any
added sentence at the end of the grounded task moves the citation (the same finding as round 3's experiment). Not kept —
an answer's own [n] is worth more than a shorter refusal; the stricter verifier (1.) marks what such a refusal cites.
Results: `.dev-data/evals/corporate-rag-ho/results-directive-base/`, `results-directive-new/` (a), `results-directive-v2/` (b).

## Round 5 (2026-11-26) — a faster rerank, and a header search that no longer blocks Core
A Brain search on the operator's real mailbox took 8–15 s, almost all of it the reranker (bge-reranker-v2-m3 on the box's
RTX 2060 SUPER) reading 50 passages of up to 4,000 characters; the header search gives the Brain 8 s, so it usually showed
no Brain results. Settings measured with a second GBrain on :8212 over the same index (searches only): the real mailbox
(16 realistic queries, `tenant-corp-0001`) for time, and both labelled sets (`--phase retrieve`) for quality.

| Rerank: passages × characters | Real mailbox mean / p90 | Dev hit@1 (orig / rephr.) | Dev hit@8 | Held-out hit@1 |
|---|---|---|---|---|
| 50 × 4,000 (was) | 7.7 s / 12.8 s | 97.7% / 96.3% | 100% / 99.1% | 96.2% / 93.9% |
| **50 × 2,000 (kept)** | **4.8 s / 6.7 s** | **97.7% / 96.3%** | **100% / 99.1%** | **96.2% / 93.9%** |
| 50 × 1,200 | 4.0 s / 4.8 s | 97.2% / 96.3% | 100% / 99.1% | 96.2% / 93.9% |
| 30 × 4,000 | 5.1 s / 7.3 s | — | — | 96.2% / 94.7% |
| 30 × 2,000 | 3.5 s / 4.5 s | 97.2% / 95.4% | 99.5% / 98.6% | 96.2% / 94.7% |
| 30 × 1,200 | 3.1 s / 3.5 s | 96.8% / 95.4% | 99.5% / 98.6% | 96.2% / 94.7% |

The cap alone costs nothing measured; cutting the pool to 30 drops a gold e-mail out of the candidates on the dev set
(its losses are the same at 2,000 and 1,200 characters), and 1,200 characters moves one dev question off first place.
On the real mailbox 50 × 2,000 keeps the same top document for 13 of 15 queries (the two that differ swap similar items:
which month's HDFC statement, a transcript vs. its meeting's notes). Kept: `SHINRAI_GBRAIN_RERANK_MAX_CHARS=2000` for the
laptop's GBrain (`ops/shinrai-laptop-plane-up.sh`); the code default stays 4,000 for larger GPUs. Live after the restart:
16 searches mean 5.0 s (p90 6.3 s), rerank 3.7–4.6 s. A 1-minute VPN drop at 15:54 overlapped the end of the 50 × 1,200 dev
run; its rank changes all came earlier, at normal latency.

**The header search's e-mail part blocked Core.** `searchInboxMessages` ran a substring match over `body_html` too (283 MB
of HTML against 35 MB of text on 7,370 messages) and sorted every row: 2–6 s, synchronously, on Core's event loop. Of 244
messages that matched "interview" only in their HTML, 237 had it only in markup (links, tracking codes). Now: text only,
read newest first through `inbox_messages_ns_sent` (tenant, product, sent_at) — 6–90 ms for a common word, ~0.3 s for one
that is nowhere. Known loss: 7 newsletters whose text part is a stub and whose words are only in the HTML (the Brain lacks
those words too, since it indexes the same text part). Header search live, warm: 2.0–7.0 s with Brain results every time
(was 10–19 s, usually without).

## Retrieval vs a plain keyword search
A BM25 keyword search over the same files (what "search the mailbox yourself" does) scored hit@1 **97.7%** on the dev
set; SHINRAI now scores **97.7%** too (96.8% in the first run), and on the held-out set **96.2% vs 93.9%** for BM25.
EnronQA questions name people, subjects and figures, so they are lexically easy; a corpus with vocabulary gaps
(paraphrase, JA↔EN) is needed to show what the dense lane adds. The fixes in round 2 change *which passages* reach
the model, not which e-mail ranks first: held-out hit@1 was 96.2% before and after.

## Round 1 (for the record) — e-mail header blocks
The first run's 37 "incorrect" answers: 21 excerpt fragmentation, 10 judge too strict / gold debatable, 6 genuine
model mistakes. `chunker.py` `_expand_kv_paragraphs` (W3.2) made every line of a majority-`Key: value` block its own
atomic chunk — written for lines like `合計: 1,234`, but an e-mail header block (`From:` / `Sent:` / `To:` /
`Subject:`) matched it too, so "Sent: Wednesday, November 14, 2001 3:22 PM" became a 40-character chunk with no
sender and no message. Three fixes (`_looks_like_email_header`, a header starts a chunk, Outlook's tabs are not
table cells; `tests/test_email_header_chunking.py`) took chunks 2,533 → 1,522 and answers 75.7% → 78.9%
(+17 / −10, p = 0.25, not significant on its own). Synced Gmail/IMAP threads never went through this chunker
(`lib/google/emailBrainIndex.ts` builds one chunk per message); the fixes apply to e-mail that arrives as a *file*
(uploads, mail saved as PDF/Word/text, attachments) and to memo-style headers in documents.

## Latency (final configuration, 1 user, dev set n = 218)
| Stage | p50 | p90 | p95 | max |
|---|---|---|---|---|
| Retrieval (`groundInBrain`, incl. the whole document) | 1.2 s | 1.5 s | 1.8 s | 2.5 s |
| Time to first answer token | 2.0 s | 2.3 s | 2.4 s | 3.2 s |
| Generation (whole answer, ~38 words) | 3.1 s | 4.0 s | 4.3 s | 8.2 s |
| **End to end** | **4.3 s** | 5.4 s | 5.9 s | 9.3 s |

- Prompts grew ~5% with the whole document (median 4,163 → 4,353 tokens, p95 5,036). The higher first-token time
  (1.4 → 2.0 s) was measured while the operator's Core was classifying ~5,400 inbox threads on the same one-slot
  genius, so most of it is queueing, not prompt size; it is not separated here.
- The retrieval tail is much shorter than in the first run (max 2.5 s vs 29 s), but runs differ by load on the shared
  box; treat it as environment variance until profiled.
- **The full Assistant is slower.** The 71 real Corporate Assistant turns in the local DB (30 Aug, older plane)
  took p50 21 s, p90 45 s. The Hermes agent (planning, tool calls, longer answers) is the difference and was not
  measured here.

## Concurrent users (load test, measured in the first run; not repeated)
| Simultaneous users | Throughput (answers/min) | p50 | p95 | Errors |
|---|---|---|---|---|
| 1 | 15.3 | 4.5 s | 5.9 s | 0 |
| 2 | 21.9 | 5.1 s | 6.8 s | 0 |
| 4 | 24.0 | 9.7 s | 12.0 s | 0 |
| 8 | 24.2 | 18.4 s | 22.0 s | 0 |
| 12 | 26.5 | 27.0 s | 29.3 s | 0 |

Retrieval alone: ~120–130 searches/min. **The ceiling is the genius's single generation slot: ~24 answers/min.**
Round 2 adds ~5% prompt tokens, so expect that ceiling a few percent lower. Head-count (a model, not a measurement):
users ≈ throughput × (latency + time between questions); at 70% of the ceiling (~17 answers/min), with each person
asking once every 10 minutes at peak, **≈ 170 people** fit on this one box with the direct path; agentic Assistant
turns cost several times more generation, so expect **tens, not hundreds,** for the full Assistant until measured.
Raising `-np` (parallel slots) on the genius or adding a second GPU raises the ceiling roughly linearly.

## Time saved (a model with stated assumptions — not a user study)
Manual lookup: search the mailbox + scan results 30 s, read the e-mail (254 words at 238 wpm) 64 s, note the answer
10 s → **~104 s**. SHINRAI: type the question 10 s, wait 4.3 s, read a ~38-word answer 10 s, click the citation to
check 15 s → 39 s; plus a manual fallback for the ~7% not fully right (0.07 × 104 s = 7 s) → **~46 s**.
- **Saving ≈ 58 s per lookup (~56%)** on the direct path (was ≈ 40 s / 39% before round 2, when 22% needed the
  manual fallback); ≈ 41 s (~39%) at the full Assistant's 21 s median.
- At 10 lookups a day: ~10 minutes per person per day, ~40 hours a year.
- This corpus is the conservative case: e-mails are short and keyword search already finds them. Reading time grows
  with document length while SHINRAI's does not; long contracts, reports and multi-document questions should save
  more — not measured here.

## Caveats
- One judge, the same model that answered (self-grading bias); every non-correct verdict of the final dev run was
  re-read by hand, correct verdicts were not.
- EnronQA questions are machine-generated and filtered; a few golds are debatable (counted above).
- The model plane is shared with the operator's own Core; latency numbers include its load.
- The whole-document budget (8,000 characters) covers every e-mail here; documents longer than it are served by
  ranked excerpts exactly as before, and that path was not re-measured on long documents.
- Unlimited-OCR lane was unreachable from the laptop; irrelevant here (all files are born-digital).

## Reproduce
```
cd projects/shinrai
uv run --script testdata/evals/corporate_rag_prep.py --out ../../.dev-data/evals/corporate-rag --files 200
uv run --script testdata/evals/corporate_rag_prep.py --out ../../.dev-data/evals/corporate-rag-ho --files 100 \
    --offsets 2250,6750,11250,15750,20250,24750,31500,40500,49500,58500,67500 \
    --exclude ../../.dev-data/evals/corporate-rag/manifest.json --absent 44
cd BE
npx tsx ../testdata/evals/corporate_rag_eval.mts --data ../../../.dev-data/evals/corporate-rag --phase all
npx tsx ../testdata/evals/corporate_rag_eval.mts --data ../../../.dev-data/evals/corporate-rag --phase context
npx tsx ../testdata/evals/corporate_rag_eval.mts --data ../../../.dev-data/evals/corporate-rag-ho \
    --tenant eval-corporate-rag-ho --phase ingest,retrieve,answer,absent,context --results results-after
# round 3: through Core's chat route (needs Core :3001 + the corporate Hermes runtime up)
npx tsx ../testdata/evals/corporate_rag_eval.mts --data ../../../.dev-data/evals/corporate-rag --phase assistant \
    --sample 30 --tag final --results results-cite-final
# cleanup: --phase cleanup (per --data / --tenant)
```
`--results <dir>` keeps an A/B run beside the others, `--qids a,b` re-runs chosen questions, `--phase dump` saves the
excerpts each question gets. The "before" held-out run used the committed GBrain on a second port
(`SHINRAI_BRAIN_URL=http://127.0.0.1:8212 SHINRAI_BRAIN_WHOLE_DOCUMENT_CHARS=0`).
