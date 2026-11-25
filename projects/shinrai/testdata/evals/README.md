# EVALS — the P9·3 gates (real data, measured, recorded)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Doctrine: smoke tests prove wiring; EVALS prove quality. Baselines get recorded
> here (and in docs/EVALS.md at GA); regressions block merges.

## Gates + current state
| gate | corpus | metric | baseline | status |
|---|---|---|---|---|
| ingest format pass-rate | doc-corpus + synth (19 formats) | PASS/format | **18 PASS + 1 by-design** (ingest/eval/format-sweep-20260611.md) | ✅ recorded |
| Brain JA retrieval | **JDocQA** (30 OCR'd docs, 60 JA questions, real chain) | doc-level hit@k via GBrain /search | **hit@1 0.85 · hit@4 0.933 · hit@8 0.967** (2026-06-12, evals/jdocqa_trust_eval.py) | ✅ recorded |
| TRUST bbox accuracy | JDocQA originals | IoU vs cited bbox | **BLOCKED on data**: bbox rects never published; source-PDF zip dead (403) → official form request (founder item). Page-anchored citations verified live via PageEvidence | ⏸ founder-gated |
| OCR scanned-JA (stress) | **NDL pdmocrdataset-part1** (PDM, 1870–1940 vertical print) | order-insensitive char-bigram R/P/F1 (CER ill-defined: no reading order in boxes) | **80/80 pages, R 0.095 · P 0.090 · F1 0.088** — honest stress floor; PaddleOCR-jpn is modern-print-tuned. Modern-doc recall baseline stays ingest/eval (s104 0.858) | ✅ recorded |
| JA ASR CER | in-house recording (zero license risk) | CER vs reference | char-perfect on the P9·1 sample | ✅ spot baseline |
| grading self-consistency | JMMLU CC-BY-SA subset (verify first) | N-pass score agreement | — (live finding 2026-06-12: children grade leniently — watanabe 3/3, truth 1/3) | ▶ THE motivating case |
| email triage precision | **SpamAssassin** (CC0, labeled) + in-house bilingual urgency set | spam P/R/F1 · urgency accuracy | **spam P 0.929 · R 0.975 · F1 0.951 (40+40) · urgency 91.7% (24 JA+EN, adjacent-class misses only)** (2026-06-12, evals/triage_precision_eval.py) | ✅ recorded |
| semantic memory recall (M-A) | 10 seeded JA+EN tenant facts, paraphrased questions (surface-token gap) | recall@k via GBrain /memory/recall (real Sudachi-FTS5 + bge-m3 RRF → reranker) + cross-ns isolation | **bar: recall@4 ≥ 0.9 + isolation** — wired + unit-proven (brain pytest 62/62); headline number pending WS run (needs bge-m3 + reranker) | ▶ awaiting WS bge-m3 run (memory_recall_eval.py) |
| embedding candidate switch | same M-A memory corpus first; then JDocQA before any default flip | compare active `SHINRAI_EMBED_MODEL` profiles via GBrain `/embedding/registry`; record recall@k, latency, lanes, and isolation | **default remains bge-m3**. LFM2.5/Qwen candidates are eval-only until they beat the recorded bge-m3 baseline without breaking latency/VRAM/client-on-prem constraints | ▶ registry wired; run per candidate |
| **C1 multi-query recall lift** (P10·C1) | **JDocQA** (same 30-doc/60-q ground truth, real GBrain chain) | hit@k: single-query vs qwopus-rewrite multi-query + RRF | **NO LIFT — regressed.** baseline hit@1 0.70/@4 0.70/@8 0.75 → multi-query 0.65/0.667/0.733 (Δ −0.05/−0.033/−0.017); ≈neutral within noise even w/ original×3 weighted RRF; **~8× latency** (169s vs 22s/60q). (2026-06-15, evals/c1_recall_eval.py; 25/30 docs indexed this run → both modes depressed equally, delta valid) | ❌ default OFF (opt-in `SHINRAI_MULTIQUERY=1`) |
| **Corporate RAG end to end** (EN) | **EnronQA** (200 real e-mails as .txt/.pdf/.docx/.md, 14 mailboxes, 218 questions + rephrasings) through the product's own ingest → `groundInBrain` → Assistant persona → genius (Qwen3.5-9B) | doc hit@k, answer accuracy (LLM judge + hand audit), citation precision, latency, concurrent-user throughput | **after round 2 (GBrain duplicate suppression on own text, short top document grounded whole, quoted-reply + Notes-header chunking): answers 93.1% fully correct (75.7% first run, 78.9% after round 1; +34/−3, p<0.001), ≈96% after hand audit · held-out set (100 fresh e-mails, 10 other mailboxes): 75.0% → 92.4% (p<0.0001), refusals on 44 unanswerable questions unchanged at 90.9% · hit@1 0.977 · cited the right e-mail 97.1% (dev) / 98.3% (held-out) · p50 4.3 s, p95 5.9 s end to end · ceiling ≈24 answers/min (1 genius slot) · full Assistant, round 3 (30 questions + a "where does it say that?" follow-up each): answers showing a Sources row 54% → 87%, follow-ups citing the right e-mail 0% → 100%, turns refused 11/60 → 0/60; asking for [n] in the prompt was measured at −2 points of accuracy and not kept; an overloaded reranker no longer leaves a turn with no excerpts (GBrain search waits ≤ 8 s embed / 12 s rerank, then falls back: right e-mail first 94.0% vs 97.7%)**. Keyword BM25 matches retrieval on the dev set (2026-11-06, `corporate_rag_result.md`) | ✅ recorded |
| **document-first no-regression** (doc-RAG evolution Stages 1–6) | **JDocQA** (same 30-doc/60-q ground truth, real chain) | doc-level hit@k of the DEFAULT `/search` after native parsers + section tree + structure-aware chunking + sections table + section-aware retrieval | **bar: ≥ baseline hit@1 0.85 · hit@4 0.933 · hit@8 0.967** (JDocQA is PDF-only → LiteParse fallback → `chunk_parsed` verbatim → chunks byte-identical; default `/search` unchanged, so recall MUST hold). Harness written (evals/docfirst_regression_eval.py); headline number pending a WS run. **This gate must be GREEN before `SHINRAI_BRAIN_MIN_SCORE` / `SHINRAI_BRAIN_PARENT_EXPANSION` default ON.** | ▶ awaiting WS run |

## Eval-REJECTED enhancements (measured, not opinions)
- **C1 multi-query expansion as a default (2026-06-15)**: `groundInBrain` expands the query
  into ≤3 qwopus variants (paraphrase / synonym / cross-lingual JA↔EN) → per-variant
  ns-scoped GBrain /search → RRF-merge. REJECTED as default-on: on JDocQA it did NOT lift
  recall — it slightly REGRESSED it (Δ hit@1 −0.05 plain RRF; ≈neutral even with the
  original query weighted ×3 in RRF) for ~8× the latency. Root cause: on a monolingual-JA,
  bge-reranker-strong corpus the reranker already does the semantic matching, so equal-weight
  RRF discards its ordering and the noisier paraphrase/cross-lingual variants dilute the
  strong original signal (the cross-lingual variant is pure noise here). Code KEPT (fail-soft,
  rrfMerge unit-tested) but DEFAULT OFF. RE-EVALUATE only on a corpus that genuinely exercises
  cross-lingual / lexical-gap recall, AND after a cheaper rewrite + a variant-tail-only
  augmentation (append variant-unique docs after the original's reranked order — recall-only,
  cannot regress hit@1) replaces equal-weight RRF. Harness: c1_recall_eval.py (C1_ORIG_WEIGHT knob).

- **26B vision-assist OCR correction (2026-06-12)**: paired NDL gate (image + OCR text →
  genius corrects text-only, coords untouched). REJECTED on the current stack: verbatim
  transcription of dense scans triggers unbounded CoT — `finish_reason: length` with ALL
  8192 completion tokens in `reasoning_content`, content empty, on 41/41 paired pages
  (with AND without response_format json_object; the json_object recipe fixes short
  structured synth, not long transcription). The genius runs `--reasoning-budget -1` by
  design and llama.cpp+gemma4 has no working per-request thinking off-switch (recorded
  gotchas). RE-EVALUATE when: upstream ships a per-request reasoning budget that works on
  /v1+jinja, OR a region-crop variant (short outputs per crop) is built — crops bound the
  output length and may dodge the CoT spiral. Harness: ndl_ocr_eval.py --vision-assist.

## Run ledger
- 2026-07-10 (document-first RAG evolution, Stages 1–6): native document router
  (docx/xlsx/csv/md → native parsers, PDF/images → LiteParse fallback) · deterministic
  section tree + structure-aware chunking (never cross a heading / split a table;
  fallback = `chunk_parsed` verbatim) · GBrain `sections` table + nullable
  `chunks.section_id` (additive migration) · section-aware retrieval (section scope,
  parent expansion, dedup, min_score threshold, honest abstention — all opt-in on top
  of the unchanged RRF→rerank) · `groundInBrain` section-path context + optional parent
  expansion (AnswerCitation UNTOUCHED). **Local gates GREEN:** ingest pytest **542**,
  brain pytest **585** (+ separation 6/6), BE `tsc` clean + brainClient unit 59/59 + new
  sectionGrounding 8/8 + brain-grounding smoke 6/6 (Windows-only sqlite EBUSY / `/bin/sleep`
  / `mode==0o700` excepted — pass on the Linux WS). **NO-REGRESSION recall gate written**
  (docfirst_regression_eval.py) — the empirical JDocQA number is a WS run (needs sidecar +
  GBrain + embed/rerank/OCR); the default retrieval path is byte-safe by construction, so the
  gate is expected GREEN. Detailed record: docs/DOCUMENT-RAG-EVOLUTION-PLAN.md.
- 2026-06-15 (P10·C1 deploy + recall-eval): C1 multi-query expansion deployed live
  (core-be @ 44348f9, qwopus fast lane), then measured against the JDocQA ground truth.
  **Verdict: NO recall lift — slight regression + ~8× latency** → flipped to DEFAULT OFF
  (opt-in `SHINRAI_MULTIQUERY=1`). baseline hit@1 0.70/@4 0.70/@8 0.75 vs multi-query
  0.65/0.667/0.733 (plain RRF); original×3 weighted RRF only reached ≈neutral. 25/30 docs
  indexed (one PDF 422'd the sidecar mid-ingest; both modes scored on the same ns so the
  delta holds). Result: WS `~/.shinrai/c1-recall-eval{,-w3}.json`. Harness: evals/c1_recall_eval.py.
- 2026-06-13 (M-A memory v2): semantic-memory recall lane built in GBrain
  (`mem_facts` table + `/memory/{remember,recall,list,forget}`), recalled Core-side
  and injected UNTRUSTED alongside brain grounding. Unit-proven: brain pytest
  **62/62** (incl. ns-isolation RED-on-key-swap + memory-never-pollutes-doc-search),
  BE suite ALL GREEN incl. new `memory-recall.smoke`. Quality eval
  `memory_recall_eval.py` (10 JA+EN facts, paraphrased questions, recall@4 ≥ 0.9 bar
  + cross-ns isolation) **awaits a WS run** for the headline number (needs bge-m3 +
  reranker; Mac is a thin terminal). Result will land at WS `~/.shinrai/memory-recall-eval.json`.
- 2026-06-12 (P9·4 gate): triage precision — the EXACT BE classify shape vs labeled data.
  Spam F1 0.951, urgency 91.7% (misses: 1 urgent→normal, 1 normal→low — never urgent→low).
  EnronSent retired from the plan (unlabeled = no ground truth); SpamAssassin CC0 replaces it.
  Results: WS ~/.shinrai/triage-precision-eval.json.
- 2026-06-12 (audit loop): **NDL OCR eval 80/80** (after 2 real product fixes the eval itself
  surfaced: wrapped images now rasterize at NATIVE dpi — the 300dpi re-render 413'd every
  image > ~2.9MP; OCR transport cap env-tunable 64MB — 20MB starved legit 50MPix renders).
  **JDocQA retrieval 60q/30docs: hit@1 0.85 · hit@4 0.933 · hit@8 0.967** through sidecar OCR
  → GBrain (Sudachi FTS5 + bge-m3 RRF → rerank). Results: WS ~/.shinrai/{ndl-ocr,jdocqa-trust}-eval.json.
- 2026-06-11: format sweep — 12 native PASS → 3 format bugs fixed → 18/19 (svg refused by design).
- 2026-06-12: delegate grading batch exposed the lenient-grading failure mode (the human
  approval gate caught it). Self-consistency (N temperature-varied passes → agreement →
  「要確認」flag) is the planned fix — implement Core-side, never re-vendor MoA.
- 2026-06-15 (P10·B1): **citation bbox-accuracy IoU on DocLayNet-v1.2** (CDLA-Permissive,
  the commercial-clean alternative to the 403'd JDocQA zip). `doclaynet_bbox_eval.py`:
  each page's original PDF → OUR /ingest → regions[] (points) → text-anchored to the
  page's `pdf_cells` (GT) → IoU. 40 pages / 3731 matched regions. Coordinate space
  AUTO-CALIBRATED (coco_scaled median 0.157 vs identity 0.0 — proves our points alignment).
  **miss@0 (IoU==0) = 0.037** → 96.3% of bboxes land on the correct region (the TRUST signal).
  hit@0.9 0.36 · hit@0.5 0.465 · p90 1.0 · **median 0.157**. The depressed median is a
  region-vs-cell GRANULARITY artifact (our extraction is finer — 55 regions/pg vs 32 GT
  cells — so sub-cell regions score IoU<1 against the bigger GT cell; the eval penalizes
  being MORE precise). Follow-up to tighten: containment metric / cell-level GT slice.
  Result: WS ~/.shinrai/... + repo doclaynet_bbox_result.json. EN-only; XFUND-JA spot-check
  is research-only (CC-BY-NC), never shipped.
- 2026-06-15 (P10·D1): **diarization LIVE** — speaker labels now in transcripts. Switched
  from HF-gated pyannote.audio community-1 (un-deployable on-prem w/o a token) to NON-gated
  sherpa-onnx (pyannote-seg-3.0 ONNX MIT + 3D-Speaker ERes2Net Apache, CPU). Verified: a
  synthetic 2-speaker test → diarization=on, speakers=[S1,S2], each utterance correctly
  attributed. Formal CER/DER baseline on a real JA meeting corpus = D7 (pending).
