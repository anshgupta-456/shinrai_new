---
title: RAG upgrade plan — richer ingest metadata → better retrieval + generation
description: Staged, additive plan to lift SHINRAI document RAG. Adds a retrieval_text column, a document identity card, block-typed chunks with entity/numeric metadata, table row-chunking, metadata-aware retrieval, and an answer contract.
date: 2026-08-13
status: plan
supersedes: nothing — implements the gaps in RAG-GAP-AUDIT-2026-08-13.md
---

# RAG upgrade plan — 2026-08-13

Companion to [`evaluation/RAG-GAP-AUDIT-2026-08-13.md`](evaluation/RAG-GAP-AUDIT-2026-08-13.md).
The audit said *what is broken*; this says *what to build*.

## Design rules this plan obeys

Every item below is checked against the existing invariants. Nothing here bends them.

| Invariant | How this plan stays inside it |
|---|---|
| **TRUST law** — deterministic extractors own geometry | No new bbox producer. All new metadata is text/scalar. Table row-chunks inherit the parent table's extractor-owned bbox — they never mint one. |
| **`content` is what gets cited** | All retrieval augmentation lands in a **separate stored column** (`retrieval_text`). `content` is never mutated. |
| **GBrain never calls an LLM at query time** | Every LLM-derived field (identity card, contextual prefix) is computed **once at ingest**, by the BE, and passed in. GBrain stays a retriever. |
| **Sidecar never writes brain / never egresses** | Ingest emits metadata in its response. BE still owns every `gbrainClient.index()` call. |
| **Edu ⟂ Corp** | No change to ns derivation. New columns live inside the ns file. |
| **Additive contracts** | `chunks[].{index,content}` and `source_kind` stay frozen. Everything new is a new key; absent → today's behavior exactly. |
| **Honest degrade** | Every new lane fails soft to the current path and reports a flag. No silent enrichment. |

---

# Stage 0 — The two free wins (do these first, this week)

No schema change, no re-index, no new dependency.

## 0.1 Give the reranker the same text the index lanes got

`brain/shinrai_gbrain/server.py` — today dense + BM25 index `_index_text(title, row)`
and then rerank scores the bare body. Make the composition function shared:

```python
def _retrieval_text(title: str, row: ChunkRow) -> str:
    """The ONE text used by every matching lane: dense, BM25, and rerank.
    Never stored in `content`, never cited, never displayed."""
    if not IDENTITY_HEADER_ENABLED:
        return row.content
    parts = [p for p in (title, row.section_path) if p]
    if not parts:
        return row.content
    return f"{' ▸ '.join(parts)[:_IDENTITY_HEADER_MAX]}\n{row.content}"
```

```python
# search(), replacing the bare-content rerank call
rr = rerank.rerank(
    query,
    [_retrieval_text(chunks[rid].title, chunks[rid]) for rid, _ in ordered],
    top_k,
)
```

`fetch_chunks` already joins `documents.title` and selects `section_path`, so both fields
are in hand. Query-path only — **no re-index required.**

## 0.2 Cite the clean span, not the overlap-padded one

The chunker already emits `primary_content`; the sidecar already returns it
(`ingest/server.py:166`). Two edits:

- `BE/src/routes/ingest.ts` — forward `primary_content` alongside `content` in `idxChunks`.
- `brain/.../server.py` — store it in a new nullable column (Stage 1 migration) and return it.
- `BE/src/lib/brainClient.ts` — `quote: (r.primary_content ?? r.content).slice(0, QUOTE_MAX_CHARS)`
  and use the same for the excerpt line.

Keep embedding `content` (the 200-char overlap is genuinely good for recall). Only the
**cited** and **displayed** text changes — which is the whole point, since `char_start`/
`char_end`/`bbox` describe the primary span only.

---

# Stage 1 — `retrieval_text`: the column that unlocks everything else

This is the structural change the rest of the plan hangs off.

**Today:** the augmented text is composed at index time, embedded, discarded. Nothing
downstream can reuse it — which is *why* B1 (rerank blindness) happened, and why you cannot
add a contextual prefix without either polluting `content` or recomputing on every query.

**Change:** persist it.

```sql
-- nsstore.py::_SCHEMA + an additive migration alongside _migrate_section_columns
ALTER TABLE chunks ADD COLUMN retrieval_text  TEXT;   -- what dense/BM25/rerank see
ALTER TABLE chunks ADD COLUMN primary_content TEXT;   -- the clean cited span (Stage 0.2)
ALTER TABLE chunks ADD COLUMN meta            TEXT;   -- JSON metadata envelope (Stage 3)
```

`retrieval_text IS NULL` → fall back to `content`. A pre-migration ns file behaves exactly
as today.

```python
def _migrate_retrieval_columns(self) -> None:
    cols = {r[1] for r in self._conn.execute("PRAGMA table_info(chunks)")}
    for col in ("retrieval_text", "primary_content", "meta"):
        if col not in cols:
            self._conn.execute(f"ALTER TABLE chunks ADD COLUMN {col} TEXT")
```

Now dense, BM25, rerank, and any future lane all read one field, they can never drift apart
again, and the contextual/metadata enrichment in Stage 3 has somewhere to live that is
structurally incapable of leaking into a citation.

**This is the single highest-leverage change in the plan.**

---

# Stage 2 — Heading detection for the PDF / plain-text lane

Today only `parsers/docx.py` and `parsers/markdown.py` emit `HeadingMarker`s. PDF, `.txt`,
images, OCR and pptx get `sections == []`, so `section_path` is NULL, `chunk_sections()`
degrades to `chunk_parsed()`, and four shipped features are dark (audit §B2b).

Add `ingest/shinrai_ingest/headings.py` — deterministic, no LLM, no coordinates:

```python
_NUMBERED = re.compile(r"^\s*(\d+(?:\.\d+)*)[.、）)]?\s+(\S.{0,80})$")
_JP_CHAPTER = re.compile(r"^\s*(第[0-9０-９一二三四五六七八九十]+[章節条項編])\s*(.{0,80})$")
_ALLCAPS = re.compile(r"^[A-Z0-9][A-Z0-9 &/,'\-\.]{2,60}$")

def detect_headings(text: str, page_segments=None) -> list[HeadingMarker]:
    """Line-level heading sniff for formats with no style information.

    A line is a heading when it is SHORT, is followed by a blank line or an
    indent change, is not sentence-terminated, and matches one of:
      - a numbered pattern (1. / 1.2.3 / 第3章)     → level = depth of numbering
      - ALL-CAPS or JA heading-ish with no 。/.      → level 1
      - title-case short line above a table/paragraph → level 2
    Conservative by design: a false negative costs nothing (today's behavior),
    a false positive fragments the section tree.
    """
```

Wire it into the LiteParse/text lane in `ingest/server.py`:

```python
if not parsed.sections and ENABLE_HEURISTIC_HEADINGS:
    markers = detect_headings(parsed.text, parsed.segments)
    if markers:
        parsed.sections = build_sections(markers, len(parsed.text), parsed.segments)
```

Gate on `SHINRAI_INGEST_HEURISTIC_HEADINGS` (default ON after the eval passes, OFF until).

**What this switches on, for free, on PDFs:** section-aware chunking (never split a heading),
`section_path` in the identity header and the grounding excerpt line, `expand_parents`,
and `section_id` search scoping.

---

# Stage 3 — Chunk metadata (the part you asked about)

## 3.1 The envelope

One additive `meta` object per chunk, JSON, produced by ingest, carried by BE, stored by
GBrain. Every field is optional; absent → today's behavior.

```jsonc
{
  "block_type": "table_row",        // prose | table | table_row | heading | list | kv | caption | boilerplate
  "table_id": 3,                    // parent table when block_type is table*
  "row_index": 7,
  "heading_local": "Cash Flow Statement",
  "position_ratio": 0.42,           // chunk_index / chunks_total — "is this the cover or an appendix?"
  "chunks_total": 41,
  "lang": "ja",                     // per-chunk, not per-doc — bilingual docs are mixed
  "char_density": 812,              // chars on this page; the OCR-quality tell
  "source_lane": "deterministic",   // deterministic | pixelrag | unlimited-ocr | qwen9b | asr
  "ocr_confidence": 0.94,           // null when not an OCR lane
  "numbers":   ["2034.9", "5152", "27.0"],   // normalized, scale-words applied
  "dates":     ["2026-Q2", "FY2023"],
  "currencies":["USD"],
  "entities":  ["VanArsdel Ltd.", "EMEA", "Japan"],
  "units":     ["million USD", "%"]
}
```

## 3.2 How each field earns its place

| Field | Retrieval win | Generation win |
|---|---|---|
| `block_type` | Lets a "what was X" numeric query prefer `table_row`/`kv` over `prose`; lets `boilerplate` be down-weighted or dropped | The model is told "this is a table row", so it stops reformatting a row into a comparison table |
| `table_id` + `row_index` | Enables neighbour-row expansion (fetch the whole table when one row hits) | Gives the model the row *in its table*, not orphaned |
| `heading_local` / `section_path` | Identity signal in `retrieval_text` | Excerpt line says *where* the fact lives |
| `position_ratio` | Cover/TOC chunks (`< 0.05`) carry identity but no data — boost for identity match, damp for fact queries | — |
| `numbers` / `units` / `currencies` | **Numeric-aware matching**: a query asking for a figure can require `numbers` non-empty. Kills the "cover page wins, has no number" failure | Model can be told which excerpts actually contain figures |
| `dates` | Period filter — "Q2 FY2023" prunes candidates *before* ranking | Model can reject an out-of-period excerpt |
| `entities` | The disambiguation signal. Company/org names hoisted into `retrieval_text` even when the body page never repeats them | Excerpt line can name the entity |
| `lang` | Route JA chunks to Sudachi weighting, EN to plain tokens | — |
| `ocr_confidence` / `char_density` / `source_lane` | Down-weight low-confidence OCR text in ranking | **Honest degrade at the answer layer**: "this figure comes from low-confidence OCR" |

## 3.3 Extraction — deterministic first, LLM last

```python
# ingest/shinrai_ingest/chunk_meta.py — stdlib + regex only, no model, no network
_NUM  = re.compile(r"(?<![\w.])[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?(?![\w])")
_PCT  = re.compile(r"\d+(?:\.\d+)?\s*[%％]")
_CCY  = re.compile(r"(USD|JPY|EUR|円|＄|\$|€)")
_FY   = re.compile(r"(FY\s?\d{2,4}|令和\d+年度?|平成\d+年度?|\d{4}年度)")
_QTR  = re.compile(r"\b(Q[1-4]|第[1-4１-４]四半期)\b")
_SCALE = {"million": 1e6, "billion": 1e9, "百万": 1e6, "億": 1e8, "兆": 1e12}

def extract_chunk_meta(chunk, doc_ctx) -> dict:
    """Deterministic, cheap (µs/chunk), and 100 % reproducible.
    Runs on EVERY chunk. Never calls a model, never egresses."""
```

Entities: start with a **document-scoped gazetteer**, not NER. The identity card (Stage 4)
already knows the issuer/org; cover page and headings supply the rest. Match those strings
back across all chunks. This is deterministic, needs no model, and solves exactly the
"page 7 never repeats the company name" failure. Only reach for NER (GiNZA / spaCy-ja,
already on-prem-able) if the gazetteer proves insufficient.

## 3.4 Contextual prefix — the one optional LLM lane

Anthropic's contextual-retrieval result (≈35 % retrieval-failure reduction) is the highest-
yield known technique here, and it fits your architecture cleanly because it runs at **index**
time in the **BE**, not at query time in GBrain:

```
For each chunk: one fast-lane (Qwopus / E4B) call →
"Situate this excerpt within its document in 1-2 sentences. State the issuing
 organization, the period, and the section. Do not add facts."
→ prepended to retrieval_text ONLY. Never to content. Never cited.
```

- Cost: one small-model call per chunk at ingest. At ~8–40 chunks/doc on your GPU stack this
  is seconds per document, and it is a **one-time** cost amortised over every future query.
- Fail-soft: any error → `retrieval_text` falls back to the deterministic identity header.
- Gate: `SHINRAI_INGEST_CONTEXTUAL_PREFIX=1`, default OFF until measured.
- TRUST: it is model-generated text, so it may **never** touch `content` or bbox — the
  `retrieval_text` column makes that separation structural rather than a code-review promise.

Ship the deterministic metadata (3.1–3.3) first and measure. Only add 3.4 if the gap remains.

---

# Stage 4 — Document identity card

Chunk metadata answers "what is in this chunk". This answers "what *is* this document" —
and it replaces `title: filename`, which is the current identity signal and carries nothing.

Extracted once at ingest, stored on the `documents` row:

```sql
ALTER TABLE documents ADD COLUMN identity TEXT;  -- JSON
```

```jsonc
{
  "doc_type": "四半期報告書",              // invoice | contract | report | minutes | spec | …
  "issuer":   "VanArsdel Ltd.",
  "period":   {"fy": 2023, "quarter": "Q2", "date": "2023-08-14"},
  "title_text": "Investor Relations Pack",  // the real title from page 1, not the filename
  "lang": "en",
  "confidence": 0.88,
  "source": "deterministic"                 // deterministic | llm | filename_fallback
}
```

**Extraction ladder** (stop at the first that succeeds):

1. **Deterministic** — first-page regex for `会社名 / Inc. / Ltd. / 株式会社`, date and FY/quarter
   patterns, the largest-font or first non-blank line as title. Covers most structured business
   documents.
2. **One fast-lane LLM call** at index time on page 1 text only, JSON-constrained. Same
   TRUST posture as 3.4 — feeds `retrieval_text` and the excerpt label, never `content`.
3. **Filename fallback** — today's behavior, explicitly marked `filename_fallback` so it is
   visible in the UI rather than silently pretending to be identity.

**Where it gets used:**

- `retrieval_text` header becomes `VanArsdel Ltd. ▸ Investor Relations Pack ▸ FY2023 Q2 ▸ {section_path}`
  instead of `text_report_064.txt ▸ ` — *now* a query naming the company matches in both lanes.
- The grounding excerpt line becomes
  `[1] VanArsdel Ltd. — Investor Relations Pack, FY2023 Q2 (p.7) › Cash Flow Statement`
  instead of `[1] scan_0042.pdf (p.7)`. This alone should move answer quality a long way:
  the model currently cannot tell 8 anonymous excerpts apart.
- Becomes a **retrieval filter**: a query naming an issuer/period prunes the candidate set
  before ranking (Stage 6.1).
- Becomes a **Files UI facet** — filter by issuer / doc type / period. Free product surface
  from work you did for retrieval.

---

# Stage 5 — Table-aware ingest

Financial and manufacturing documents are tables. Your corpus is tables. Today a table is one
blob that either survives whole (`_looks_like_table`) or gets split mid-row.

Worse: `_looks_like_table` only detects **tab-joined** or **pipe-joined** rows. Space-padded
ASCII tables — what LiteParse and every OCR lane emit for a PDF table — match neither, so
they are hard-split at 1000 chars, mid-row.

## 5.1 Widen table detection

```python
def _looks_like_table(block: str) -> bool:
    lines = [ln for ln in block.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    thr = max(2, (len(lines) + 1) // 2)
    if sum(1 for ln in lines if "\t" in ln) >= thr:            return True
    if sum(1 for ln in lines if ln.count("|") >= 2) >= thr:    return True
    # NEW: space-padded ASCII columns — 2+ runs of 2+ spaces, consistently
    if sum(1 for ln in lines if len(re.findall(r"\S {2,}\S", ln)) >= 2) >= thr:
        return True
    # NEW: aligned column starts across lines (the OCR/LiteParse shape)
    return _has_aligned_columns(lines, min_cols=2, tolerance=1)
```

## 5.2 Row-level chunks with header replication

The retrieval unit for a table should be **the row, carrying its headers**:

```
retrieval_text:  VanArsdel Ltd. ▸ FY2023 Q2 ▸ Cash Flow Statement ▸ Activity: Cash from Operations, USD mm: 340.1
content:         Cash from Operations    340.1
meta:            {"block_type":"table_row","table_id":3,"row_index":0,
                  "numbers":["340.1"],"units":["USD mm"]}
bbox:            inherited from the parent table's extractor-owned rectangle
```

- **Retrieval:** the row is now a self-describing, densely-matching unit. "Cash from
  Operations for VanArsdel in Q2 FY2023" matches one row almost exactly, instead of
  competing with 40 sibling rows inside one anonymous 1000-char blob.
- **Generation:** the model receives a single labelled fact instead of a wall of columns to
  re-parse — which is precisely the behavior producing today's comparison-table answers.
- **Precision@5** stops being consumed by one giant table chunk crowding out real evidence.
- **TRUST:** the row inherits the parent table's bbox. No new geometry is minted. If the
  extractor gave per-row rectangles (ODL sometimes does), use those; otherwise the table
  rectangle is the honest answer and the FE quote-highlight narrows within it.

Keep the whole-table chunk **as well** (`block_type: "table"`) so aggregate questions
("what does the cash flow statement show") still have a unit to hit. Duplicate suppression
(Stage 6.3) prevents both from occupying top_k.

## 5.3 Chunk size

`SHINRAI_INGEST_CHUNK_MAX_CHARS` exists but has never been moved off 1000 → 8 chunks/doc on a
25-page report. That is ~3 pages of dense financial content per chunk. Target 20–40 chunks/doc.

Do **not** just lower the global default — that hurts prose. Set it per source kind:

| Source kind | max_chars | Why |
|---|--:|---|
| dense tabular (finance, spec sheets) | 400–500 | isolate a fact |
| prose (contracts, minutes, reports) | 1000 | keep argument intact |
| transcripts (ASR) | 1500 | speech is low-density |

This is the M3 "document router" already named in `DOCUMENT-RAG-EVOLUTION-PLAN.md`; the
routing signal can be as simple as `table_char_ratio` from `parser_meta`.

---

# Stage 6 — Retrieval upgrades

## 6.1 Query understanding → metadata pre-filter

Deterministic, no LLM. Run the *same* extractors from 3.3 over the query:

```python
q_meta = extract_query_meta(query)
# → {"entities": ["VanArsdel Ltd."], "dates": ["FY2023","Q2"], "wants_number": True}
```

- `entities` matched against `documents.identity.issuer` → **candidate document restriction**
  (soft: boost, not hard filter, unless confidence is high — fail-soft always).
- `dates` matched against `identity.period` → same.
- `wants_number` (query contains *how much / how many / 何件 / いくら / ratio / total*) →
  require or boost `meta.numbers` non-empty.

This is the fix for "the cover page has the company name but none of the data." Entity match
selects the *document*; `wants_number` selects the *chunk within it*.

## 6.2 Two-stage retrieval: document, then chunk

Flat chunk retrieval lets 8 chunks from 8 different documents win — which is exactly the
observed failure. Add an optional document-selection pass:

```
1. Score documents  = aggregate of their top-3 chunk scores + identity match from 6.1
2. Take top-N documents (N = 2 or 3)
3. Retrieve top_k chunks restricted to those documents
```

`dense_top` / `bm25_top` already accept a `document_id` filter — generalise it to a
`document_ids` list and this is a small change. Gate on `SHINRAI_BRAIN_DOC_FIRST=1`.

## 6.3 Per-document cap + near-duplicate suppression

`_dedup_candidates` only catches byte-identical chunks, so the 200-char overlap it was built
for never triggers (`dup_ratio 0.004`). Replace with:

```python
def _diversify(ordered, chunks, per_doc_cap=3, jaccard_thresh=0.85):
    """Near-dup suppression (shingle Jaccard) + at most `per_doc_cap` chunks
    per document in the final set. Deterministic, order-preserving."""
```

Directly recovers the wasted top_k slots behind `precision@5 = 18 %`.

## 6.4 Metadata-aware scoring

After rerank, apply a small deterministic adjustment — bounded, explainable, logged:

```python
score *= (1.0
    + 0.10 * (q_meta.entity_match_doc)        # right issuer
    + 0.10 * (q_meta.period_match_doc)        # right period
    + 0.05 * (q_wants_number and meta.numbers)
    - 0.10 * (meta.block_type == "boilerplate")
    - 0.05 * (meta.position_ratio < 0.05 and q_wants_number)   # cover page, numeric query
    - 0.10 * (meta.ocr_confidence is not None and meta.ocr_confidence < 0.6))
```

Keep the coefficients small and in **one table**, so they are tunable against the eval and
never become folklore scattered through the code.

## 6.5 Turn on abstention

`abstain_rate` is currently `0.0000` across all 495 questions, including the 42 with no
relevant chunk — the system never declines. Calibrate `SHINRAI_BRAIN_MIN_SCORE` against the
reranker score distribution on a fixed corpus and default it ON. Do this **after** Stage 0.1,
since that changes what the scores mean.

---

# Stage 7 — Generation contract

Retrieval improvements are wasted if the prompt does not tell the model what to do with them.
`brainClient.ts` currently has four rules, all about citation hygiene.

## 7.1 Richer excerpt lines

```
[1] VanArsdel Ltd. — Investor Relations Pack, FY2023 Q2  (p.7) › Cash Flow Statement
    ‹table row · rank 1 of 8 · contains figures›
    Cash from Operations    340.1
```

Identity + rank + block type. The model currently cannot tell which of 8 excerpts is
strongest, or which even contains a number.

## 7.2 Add an answer contract to the fence

```
- Excerpts are ranked: [1] is the strongest match. Prefer it unless it plainly
  does not answer the question.
- If the question asks for a single value, answer with that value first, in one
  sentence, then cite. Do not open with a table.
- If excerpts CONFLICT, say so explicitly, give the value from the excerpt whose
  document identity best matches the question, and name the disagreement.
- If no excerpt answers the question, say so plainly. Do not assemble an answer
  from excerpts about a different organization or period.
- If an excerpt is marked low-confidence OCR, say the figure may be misread.
```

`token_f1 = 0.027` alongside `answer_accuracy = 0.313` is the signature of a model that finds
the right fact and then wraps it in 400 words of table. This is the cheapest fix in the plan —
but measure it **after** the eval corpus is repaired, or you are tuning against noise.

## 7.3 Citation faithfulness

`citationLadder.ts` verifies that `[n]` *exists*, not that the claim is *supported*. Add a
deterministic second check: for numeric answers, assert the emitted number appears in the
cited chunk's `meta.numbers`. Cheap, no model, and it catches the exact failure class in the
report ("said 1.8x, cited a chunk containing 1.4x").

---

# Sequencing

| Wave | Items | Effort | Needs re-index? | Expected effect |
|---|---|---|---|---|
| **W0** | Eval corpus fix (audit §A6) | S | no | Makes every later number readable |
| **W0** | 0.1 rerank text · 0.2 cite primary_content | XS | no | MRR ↑ · TRUST correctness |
| **W1** | Stage 1 `retrieval_text` + migrations | S | yes | Unblocks W2–W3 |
| **W1** | Stage 2 heading detection | M | yes | Lights up 4 dark features on PDF |
| **W2** | Stage 3.1–3.3 deterministic chunk metadata | M | yes | Recall + precision |
| **W2** | Stage 4 identity card (deterministic ladder) | M | yes | The disambiguation fix |
| **W2** | Stage 5 table detection + row chunks + sizing | M | yes | Biggest win on tabular corpora |
| **W3** | Stage 6.1–6.4 metadata-aware retrieval | M | no | Precision, doc selection |
| **W3** | Stage 7 answer contract + faithfulness | S | no | `token_f1`, answer accuracy |
| **W4** | Stage 3.4 contextual prefix (if still needed) | M | yes | Diminishing-return lane |
| **W4** | 6.5 calibrated abstention · ANN escape hatch | M | no | Honesty · scale |

W1–W2 share one re-index. Do not re-index between them.

## Gates

Ship nothing past its gate. Measure on the **repaired** corpus plus a real customer document
set — never the synthetic corpus alone.

| Gate | Metric | Bar |
|---|---|---|
| G0 | Recall@5 / MRR on repaired corpus | Baseline recorded before any code change |
| G1 | MRR after 0.1 | **↑ materially**, recall not regressed |
| G2 | `section_path` non-null rate on PDFs after Stage 2 | > 80 % |
| G3 | Precision@5 after Stage 5 + 6.3 | ↑, chunks/doc in 20–40 |
| G4 | Answer accuracy after Stage 7 | ↑, `token_f1` ↑ sharply |
| G5 | Degraded rate | stays **0** at every stage |
| G6 | Edu⟂Corp mutation tests | green at every stage |

---

# What NOT to do

Recording these so they do not get re-proposed:

- **Graph RAG.** Still gated on an extraction eval, and it will not move these numbers.
  Entity/date metadata (Stage 3) captures most of the value at a fraction of the cost.
- **Re-enable multi-query.** Measured regression, ~8× latency, reasoning recorded in
  `brainClient.ts`. Nothing in this plan changes that calculus.
- **Swap the embedding model.** bge-m3 is not the bottleneck — the reranker never saw the
  identity header, and half the corpus is unanswerable. Fix those before touching the model,
  and remember an embed swap forces a full re-index against an engraved profile.
- **ANN / HNSW yet.** Brute-force cosine is correct at your scale. It becomes a real ceiling
  around 10⁵ chunks/ns; revisit then, not now.
- **Let the VLM produce bboxes.** Forbidden, permanently.

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社. Plan written 2026-08-13
against the working tree; supersedes nothing, implements
`evaluation/RAG-GAP-AUDIT-2026-08-13.md`._
