---
title: Corporate RAG — retrieval + eval-trust fixes — 2026-07-24
tags:
  - corporate
  - evaluation
  - rag
  - gbrain
  - retrieval
date: 2026-07-24
last_updated: 2026-07-25
---

# Corporate RAG — retrieval + eval-trust fixes — 2026-07-24

A dated record of the changes shipped on branch `fix/rag-eval-and-doc-identity`
in response to the `n=515` corporate RAG evaluation (`scanned_docs` +
`text_reports`). Two problems were separated and fixed: **the evaluation was not
measuring correctly**, and **retrieval could not distinguish near-identical
documents**. Related: [RAG pipeline](../pipelines/rag.md) ·
[Evaluation metrics](metrics.md) · [GBRAIN plan](../GBRAIN-PLAN.md) ·
[Ingest plan](../INGEST-PLAN.md) ·
[Document-RAG evolution](../DOCUMENT-RAG-EVOLUTION-PLAN.md) ·
[Corporate RAG eval runbook](corporate-rag-eval.md).

!!! abstract "One-line summary"
    The report's headline **answer accuracy 0.0000** was largely a *scoring
    artifact*; the genuine defect was **retrieval — chunks from near-identical
    documents embed alike**. Fixes shipped 2026-07-24; **re-measured 2026-07-25**:
    Recall@5 **90.3 %**, answer accuracy **31.3 %** — see
    [Corporate RAG results — 2026-07-25](corporate-rag-results-2026-07-25.md).

---

## 1. Baseline (the `n=515` run)

| Metric | Overall | `scanned_docs` | `text_reports` |
|---|--:|--:|--:|
| Answer accuracy (F1≥0.5) | **0.0000** | 0.0000 | 0.0000 |
| token-F1 | 0.0335 | 0.1015 | 0.0315 |
| Recall@5 | 0.2583 | 0.600 | 0.248 |
| Recall@10 | 0.3029 | 0.733 | 0.290 |
| MRR | 0.1368 | 0.622 | 0.122 |
| Citation accuracy | 0.3029 | 0.733 | 0.290 |

Failure split (515/515 flagged): **No relevant chunk retrieved 69.7 %** · Wrong
answer 25.8 % · Wrong retrieval 4.5 %. Chunking: ~1010 char avg, **0 % overlap**,
~8 chunks/doc.

!!! tip "The diagnostic tell"
    Same pipeline, two corpora: **distinct documents** (`scanned_docs`) scored
    Recall@5 **0.60** / citation **0.73**; the **100 near-identical financial
    reports** (`text_reports`) scored **0.248 / 0.29**. The delta is document
    ambiguity + chunking, not a broken retriever.

---

## 2. Root-cause split

### Genuine RAG defect
Confirmed by code audit of [`brain/shinrai_gbrain/nsstore.py`](../services/gbrain.md)
and `server.py`: at index time only the chunk **`content`** was embedded and put
in the Sudachi BM25 shadow — the document **`title`** (and heading trail) never
reached either lane. So a chunk reading *"employees: 610"* from one report is
embedding-indistinguishable from *"employees: 2,805"* from another, and a generic
query cannot select the right document → the 69.7 % "no relevant chunk" bucket.

### Measurement artifacts (not the RAG)
- **Answer accuracy 0.0000** — numeric gold (`2,998.3 million USD`, `610
  employees`, `27.0%`, `four`) scored with string token-F1; a correct number
  buried in prose scores ~0.
- **UI-locale leak** — the injected `----- UI LOCALE: EN (English) -----` banner
  ([`BE/src/routes/chats.ts:66`](../services/backend.md)) was being echoed into
  answers, polluting string-F1 and the failure tables.
- **Benchmark ambiguity** — generated questions like *"How many employees did the
  company have?"* have no correct single answer across 100 unnamed reports; the
  model's *"which report do you mean?"* was scored as failure.

---

## 3. What changed

Three commits on `fix/rag-eval-and-doc-identity` (pushed to `shinrai_new`):

| Commit | Area | Files |
|---|---|---|
| `e55ef4e` | Eval scoring trustworthiness | `evaluation/scripts/{utils,compute_metrics,analysis,generate_report}.py`, `test_scoring.py`, `config*.yaml` |
| `a23a544` | GBrain document-identity header | `brain/shinrai_gbrain/server.py`, `tests/{conftest,test_identity_header}.py` |
| `c1e4c1e` | Self-identifying question generation | `evaluation/scripts/generate_questions.py` |
| `ee61052` | Env-tunable chunk size + overlap-metric fix | `ingest/shinrai_ingest/server.py`, `ingest/tests/test_chunk_config.py`, `evaluation/scripts/{analysis,test_analysis}.py` |

### 3.1 Numeric-tolerant scoring + locale strip (`e55ef4e`)

- `utils.extract_scaled_numbers` / `numeric_match` + `compute_metrics.score_answer`
  (the single scoring authority, shared with failure classification): a numeric
  gold is scored by **value match within tolerance** (thousands separators /
  currency / `%` stripped, million/billion scale words applied), not string
  overlap. Non-numeric gold still uses token-F1. Reported separately as
  **`numeric_accuracy`** so the artifact-vs-real gap is legible.
- `clean_prediction` strips the leaked UI-LOCALE banner before scoring.
- **Degraded-mode visibility**: the already-captured `dense_used` / `rerank_used`
  / `abstained` flags are aggregated into rates + a report section + a
  recommendation, so a silent FTS-only / no-rerank run is no longer invisible.
- Config knobs: `evaluation.answer.numeric_tolerant` / `numeric_rel_tol` (0.01) /
  `numeric_abs_tol` (0.5).

### 3.2 Document-identity header (`a23a544`)

`/index` now prepends a compact **`title ▸ section-trail`** header to the text
that is **embedded and BM25-indexed**, restoring per-document distinctiveness in
both lanes.

!!! danger "TRUST law preserved"
    The header is a **retrieval signal only**. The stored / returned / **cited**
    `content` is untouched, so the header can never leak into an answer excerpt or
    a citation. Deterministic extractors still own text and rectangles.

Guarded by `SHINRAI_GBRAIN_IDENTITY_HEADER` (default **on**; `=0` → exact
pre-change behavior for A/B and rollback). **Requires a re-index** to take effect;
old and new vectors stay comparable (same bge-m3).

### 3.3 Self-identifying question generation (`c1e4c1e`)

The generator's "self-contained" rule only forbade anaphora ("this document"), so
it still produced corpus-ambiguous questions. The prompt now requires every
question to **uniquely identify its source document** by anchoring to a
distinguishing detail (organization/company name **+** reporting period, unique
title, or proper noun). Takes effect on the next `generate_questions.py` run.

!!! note "Two independent levers"
    The header lets **retrieval carry** per-document identity; self-identifying
    questions supply the **query-side signal** to exploit it. Both are needed for
    this benchmark; the header alone also helps any real query that names a
    company/period.

### 3.4 Env-tunable chunk size + overlap-metric fix (`ee61052`)

**Finding:** the report's **0 % overlap** was a *measurement artifact*, not
missing overlap. The ingest chunker already prepends the previous chunk's tail to
`content` (which the BE indexes — `routes/ingest.ts` forwards `o.content`) and
already keeps tables whole; but the eval measured char-span **adjacency**, and
spans track the clean `primary_content`, so it always read ~0.

- `ingest/shinrai_ingest/server.py`: chunk `MAX_CHARS` / `OVERLAP` are now
  env-configurable (`SHINRAI_INGEST_CHUNK_MAX_CHARS` /
  `SHINRAI_INGEST_CHUNK_OVERLAP`), clamped; **defaults unchanged** (1000/200 → no
  silent shift). The real un-tuned lever is **size**: dense tabular corpora
  retrieve better with smaller chunks (chunks/doc ~8 → the 20–40 target). A
  deployment sets the size and re-ingests.
- `evaluation/scripts/analysis.py`: `avg_chunk_overlap_chars` now measures
  content-overlap (`content_length − primary span`), recovering the real overlap
  (~the configured `OVERLAP` on interior chunks) instead of the artifact 0.

!!! note "Overlap + table-preservation were already built"
    The M1 "chunker rework" is largely pre-existing (`chunk_sections`,
    `_looks_like_table`, `overlap=200`); only chunk-**size** tuning and the metric
    fix remained.

---

## 4. Verification (local)

All local, on the Windows dev box — no LLM/GPU stack required:

- `evaluation/scripts/test_scoring.py` — **7/7 pass** over the report's *actual*
  failing cases (correct-number-in-prose now scores accurate; wrong-report number
  stays a failure; leaked banner removed).
- `compute()` integration smoke: `answer_accuracy` 0.5 on a right/wrong pair (was
  ~0), `numeric_accuracy` surfaced, `degraded_rate` correctly flags a rerank
  fallback.
- Brain suite (`brain/.venv` pytest): **591 passed** + **8 new**
  `test_identity_header.py` tests. The single failure —
  `test_base_dir_created_with_mode_700` — is a **pre-existing Windows/NTFS
  `chmod 0o700` artifact**, unrelated to this change.

!!! warning "Local tests ≠ the verdict"
    These prove the code is correct, not that recall improved. The real verdict is
    the **re-measured eval on the WS**, against the quality gates.

---

## 5. WS runbook — to realize the gains

The dev box is a thin terminal; the LLM / embed / GBrain stack lives on the WS.
In order:

1. **Deploy** the branch to the WS.
2. **Re-generate questions** — `python evaluation/scripts/generate_questions.py
   --force` → self-identifying question set (needs the genius LLM).
3. **Re-ingest the corpus** — so chunks are embedded/indexed *with* the identity
   header (`SHINRAI_GBRAIN_IDENTITY_HEADER` default on).
4. **Re-run the eval** — `run_evaluation.py` → `compute_metrics.py` →
   `generate_report.py`. Expect answer accuracy off the `0.0000` floor, recall
   up, and — new — degraded-mode incidence visible if the stack was not fully
   healthy during the run.

Rollback / A/B: set `SHINRAI_GBRAIN_IDENTITY_HEADER=0` and re-index to compare
against the header-off baseline.

---

## 6. Expectations & follow-ups

- **Not a Tier-2 problem.** This failure is chunk-identity + eval-scoring; the
  knowledge-graph / multimodal / OCR-ensemble work will *not* move these numbers.
  Do not advance past the retrieval fix until recall re-measures materially higher.
- **Chunking**: overlap + never-split-tables already work (the "0 % overlap" was
  a metric artifact, now fixed); chunk **size** is now env-tunable but still needs
  a WS re-ingest at a smaller size to reach chunks/doc 20–40. Content-aware
  per-corpus sizing is the M3 document-router's job — see
  [Document-RAG evolution](../DOCUMENT-RAG-EVOLUTION-PLAN.md).
- **Durable fix for the locale leak** is server-side (stop the model echoing the
  banner in `BE/src/routes/chats.ts` / personas); the harness strip is a
  measurement guard, not the cure.

---

## 7. Post-fix re-measurement (2026-07-25)

Full numbers: **[Corporate RAG results — 2026-07-25](corporate-rag-results-2026-07-25.md)**.

| Metric | Pre-fix `text_reports` | Post-fix (2026-07-25) |
|---|--:|--:|
| Answer accuracy | 0.00 % | **31.31 %** |
| Recall@5 | 24.80 % | **90.30 %** |
| Citation accuracy | 29.00 % | **91.52 %** |
| “No relevant chunk” share | 69.7 % (515-q baseline) | **11.5 %** of flagged failures |

Retrieval is materially fixed; the remaining work is **answer formatting** (model emits
multi-report tables despite self-identifying questions and successful `hit@5`).

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社. Branch
`fix/rag-eval-and-doc-identity` — commits `e55ef4e`, `a23a544`, `c1e4c1e`,
`ee61052`._
