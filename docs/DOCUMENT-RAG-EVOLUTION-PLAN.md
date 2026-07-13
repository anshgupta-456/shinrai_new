# DOCUMENT-RAG-EVOLUTION-PLAN.md — gap analysis + staged plan (document-first RAG)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Author: lead-architect pass, 2026-07-10. Status: **ALL STAGES ✅ — Stage 1 (native router) · Stage 2 (section tree) · Stage 3 (structure-aware chunking) · Stage 4 (GBrain schema + index) · Stage 5 (section-aware retrieval) · Stage 6 (groundInBrain enrichment) · Stage 7 (docs + eval). Remaining: the WS recall no-regression run before defaulting the Stage-5/6 flags ON.**
> Scope authority: the "evolve DOCUMENT RAG, preserve everything else" brief. Binding source docs:
> `docs/INGEST-PLAN.md`, `docs/GBRAIN-PLAN.md`, `projects/shinrai/ingest/tests/contract_v1.json`.

This is an **evolution, not a rewrite**. The goal is a document-first (section-tree) ingest + retrieval path
that keeps every existing SHINRAI guarantee. Where a proposal is already met, we say so and leave it alone.

---

## 0. Baseline note (read first)

The working tree was reset to `origin/main` (`7b5c89c`) at the start of this pass. An earlier, **uncommitted**
"Stage 1" attempt (a `parser_router.py` + a flat `parsers/` package + `STAGE1_*.md` notes) was discarded by that
reset and is **not** the baseline. It is not part of the analysis below except as a lesson (see §7). The true
baseline is the committed `origin/main` code, whose parser lane is the single `LiteParseTextParser`.

Independent verification done during this pass (not trusting prior notes):
- `git reflog` confirms `clone @ d8784bd → reset → origin/main @ 7b5c89c`; tree now clean.
- The frozen contract is real: [`tests/contract_v1.json`](../projects/shinrai/ingest/tests/contract_v1.json) —
  `frozen_top_level_keys=[source_kind, chunks]`, `frozen_chunk_keys=[index, content]`,
  `source_kinds=[born_digital, ocr, office, image, text]`, **superset-only (may ADD keys forever)**.
- Toolchain present locally: Python 3.13.14 + uv 0.11.27 (so the ingest gate can actually be RUN, unlike the
  discarded attempt which was never executed — `pyproject.toml` even scopes `testpaths=["tests"]`, so a sibling
  `tests_parsers/` dir would never have been collected).

---

## 1. Current DOCUMENT-RAG architecture (as-built, with refs)

### 1.1 Ingest sidecar — `projects/shinrai/ingest/shinrai_ingest/`
- **`server.py`** — FastAPI :8209. `/ingest` (fail-closed ns → guards → `text_parser.parse` → optional ODL
  tables on `.pdf` → `chunk_parsed` → additive response), `/render`, `/preview`, `/chunk-markdown`, `/health`.
  One injected `TextParser` ([`server.py:56`](../projects/shinrai/ingest/shinrai_ingest/server.py)).
- **`adapters/liteparse_text.py` — the single parser lane today.** `LiteParseTextParser.parse()` routes by
  extension ([`:357`](../projects/shinrai/ingest/shinrai_ingest/adapters/liteparse_text.py)):
  - text family `{txt,md,json,yaml,yml,xml,log,ini,conf,toml}` → `_parse_plain_text` (flat, `source_kind="text"`)
  - images `{png,jpg,jpeg,webp,bmp,tif,tiff}` → `_parse_image_via_ocr` (on-prem OCR server) — **the image lane**
  - `.pptx` → `_parse_pptx` (**already native** via python-pptx; slide = page; `source_kind="office"`) — but FLAT
  - `.pdf` + `.docx` + `.xlsx` + `.csv` + everything else → LiteParse engine (office rides the LibreOffice→PDF funnel)
- **`chunker.py`** — flat paragraph→sentence→hard-window chunker with exact char-offset + page-span tracking and
  overlap. Lifted verbatim from internal-rag. `content` carries the prev-tail; `char_*`/`primary_content` point at
  the current span. **This is the "existing chunker" the brief wants kept as fallback.**
- **`types.py`** — `ParsedDocument{text, segments[TextSegment(kind text|page)], source_kind, page_count,
  ocr_used, tables[], layout_regions[], assets[], parser_meta}`. bbox = canonical top-left PDF points.
- **`guards.py`** — fail-closed edge (ns, size, zip-bomb, pixel budget, forbidden ext, NUL scrub). Reusable
  helpers: `GuardRejection`, `scrub_nul`, `check_*`.
- **`office_preview.py`** — native docx/xlsx/csv/pptx/text → structured preview blocks (already uses
  python-docx + openpyxl). Proves the deps are present and gives a house pattern (`doc.iter_inner_content()`,
  `wb.worksheets`, caps).
- **Deps already pinned** ([`pyproject.toml`](../projects/shinrai/ingest/pyproject.toml)): `python-docx==1.2.0`,
  `openpyxl==3.1.5`, `python-pptx==1.0.0` — **no new dependency is needed for native routing.**

### 1.2 GBrain — `projects/shinrai/brain/shinrai_gbrain/`
- **`nsstore.py`** — one SQLite per (tenant×product), injective ns filename + engraving re-verify (file-swap
  defense). Tables: `meta`, `documents(document_id,title,source_kind,chunk_count,indexed_at)`,
  `chunks(chunk_id,document_id,chunk_index,evidence_type CHECK('chunk','table'),table_index,content,wakati,
  char_start,char_end,page_start,page_end,bbox,emb)`, `chunks_fts` (FTS5 external-content over `wakati`),
  `mem_facts`(+fts), graph DDL (env-gated OFF). `replace_document` = transactional idempotent re-index.
- **`server.py`** — `/index` (embed-first, then transactional replace — never a half-indexed doc), `/search`
  (dense brute-force + Sudachi-FTS5 BM25 → `rrf_fuse` → bge-reranker → top_k; **`document_id` filter already
  exists** = doc-scoped retrieval), `/document/text`, `/documents/delete`, memory lanes.
- **`fusion.py`** — RRF k=60, 0.7 dense / 0.3 BM25.
- **Doctrine (kept):** zero LLM at query time, local embed/rerank only, honest-skip, ns isolation.

### 1.3 Backend — `projects/shinrai/BE/`
- **`routes/ingest.ts`** — upload → sidecar `/ingest` → map chunks → `gbrainClient.index`. Computes the bbox
  TRUST rectangle by matching chunk text to deterministic `regions[]` (union → page-level fallback). Threads
  `char_start/end` + `page_start/end`. **Does not thread any section metadata today.**
- **`lib/gbrainClient.ts`** — the single BE→GBrain HTTP seam. `search()` sends `{tenant_id, product, query,
  top_k}`. `index()` forwards `{document_id, title, source_kind?, chunks, tables?}`. Fail-soft everywhere.
- **`lib/brainClient.ts`** — `groundInBrain()` → `AnswerCitation[]` + an UNTRUSTED-fenced `contextBlock` of
  numbered excerpts. Has a currently-OFF multi-query `rrfMerge` (measured net-negative on the JA corpus).
- **`events/protocol.ts:64` `AnswerCitation`** — the frozen citation shape. **Must not change.**

---

## 2. Non-negotiable invariants (and where they live — so we can prove we kept them)

| Invariant | Lives in | How the plan preserves it |
|---|---|---|
| 100% on-prem, zero cloud, zero runtime egress | sidecar D1; `test_banned_deps.py` | No new deps, no network calls added; section-path is deterministic (no LLM) |
| Namespace isolation, one SQLite per ns | `nsstore.ns_key` + engraving | `sections` table + `section_id` live IN the ns file; no cross-ns statement introduced |
| Citation trust model + deterministic bbox | `coords.py`, ingest regions, `AnswerCitation` | bbox stays extractor-owned; `AnswerCitation` shape untouched; sections carry NO coordinates of their own |
| Existing approval moat / security model | `moat/`, guards | Document RAG is DATA/READ class; mints nothing; guards only extended fail-closed |
| Existing AnswerCitation protocol | `events/protocol.ts:64` | **Zero changes.** Section context flows through the prompt `contextBlock`, not the citation |
| Existing GBrain service (retrieval-only, zero LLM) | `brain/` | Retrieval stays zero-LLM; new features are ranking/expansion over local data |
| Existing API contracts + frontend + image/OCR/table pipelines | sidecar + BE + FE | All additive: new response keys, new optional request fields; old readers keep working |
| Additive-only ingest contract | `contract_v1.json` (Mutant F) | `section_id`/`section_path`/`sections[]` are NEW keys; `source_kind`/`chunks[].{index,content}` unchanged |

---

## 3. Proposal → classification mapping table (Step 2 deliverable)

Legend: **DONE** = already implemented · **BETTER** = improves on current · **COMPAT** = compatible add ·
**MIGRATE** = needs additive schema/data migration · **KEEP** = must remain unchanged.

| # | Proposal (from brief) | Current state | Classification | Notes |
|---|---|---|---|---|
| 1a | PDF → LiteParse | LiteParse | **DONE / KEEP** | unchanged |
| 1b | DOCX → python-docx | LiteParse→LO→PDF funnel | **BETTER** | native, no LO round-trip, exposes heading styles for §2 tree |
| 1c | PPTX → python-pptx | already python-pptx (flat) | **DONE, COMPAT-extend** | add title/slide structure, keep output shape |
| 1d | XLSX → openpyxl | LiteParse→LO→PDF funnel | **BETTER** | native; sheet = section |
| 1e | Markdown → native | flat plain-text | **COMPAT** | parse `#`/`##` headings into the tree; text output byte-preserved for citation |
| 1f | CSV → native | LO funnel | **BETTER** | native csv; encoding-aware (JA) |
| 1g | Do not touch image ingestion | OCR image lane | **KEEP** | image/OCR path frozen |
| 2 | Section tree (Doc→Section→Subsection→Paragraph→Chunk) | none | **MIGRATE (new)** | additive; built by parsers deterministically |
| 3 | `sections` table + `section_id` on chunks | none | **MIGRATE (additive)** | new table + nullable column in ns file; old docs still work (NULL) |
| 4 | Structure-aware chunking (never split headings/tables; fallback to current) | flat chunker only | **COMPAT** | new wrapper; current chunker = fallback verbatim |
| 5 | Deterministic `section_path` (no LLM) | none | **COMPAT (new)** | title › heading trail › page; pure metadata |
| 6a | Dense + BM25 → RRF → Reranker | implemented | **DONE / KEEP** | unchanged |
| 6b | Duplicate suppression | none | **COMPAT** | dedup near-identical chunk content post-rerank |
| 6c | Parent section expansion | none | **COMPAT** | expand cited chunk with its section neighbors for context |
| 6d | Section-aware retrieval | none | **COMPAT** | optional section boost / grouping |
| 6e | Document-scoped retrieval | `document_id` filter exists | **DONE / KEEP** | already in `/search` |
| 6f | Configurable score threshold | none | **COMPAT** | optional `min_score`, default OFF (no behavior change) |
| 6g | Abstention on insufficient evidence | none | **COMPAT** | flag-gated; groundInBrain returns null when below floor |
| 7 | Preserve GBrain principles | holds | **KEEP** | no LLM at query time, local only, honest-skip, ns |
| 8 | Preserve backend; enrich groundInBrain context | groundInBrain solid | **COMPAT** | enrich `contextBlock` with section path + parent text; AnswerCitation untouched |
| 9 | Image architecture unchanged | OCR lane | **KEEP** | frozen |
| 10 | Backward compatibility | — | **KEEP** | additive migration, no API/FE/AnswerCitation break |

**Rejected / not-done (with reason):** none proposed here weakens the architecture. The only guardrails: sections
carry **no bbox** (coordinates stay extractor-owned — TRUST law); `section_path` is **deterministic**, never
LLM-derived; threshold/abstention/expansion are **flag-gated OFF by default** so existing behavior is bit-stable
until explicitly enabled and eval-blessed.

---

## 4. How sections fit WITHOUT breaking anything (the compatibility spine)

1. **Sidecar response** gains additive keys only: each `chunks[i]` may carry `section_id` + `section_path`;
   a new top-level `sections[]` array describes the tree. `source_kind` + `chunks[].{index,content}` are byte-stable
   (Mutant F snapshot still green). Old BE readers ignore unknown keys.
2. **GBrain `/index`** accepts optional `sections[]` and optional `section_id` per chunk. Storage: a new
   `sections` table + a nullable `chunks.section_id` column, both created with `CREATE TABLE/COLUMN IF NOT EXISTS`
   inside the ns file. **No re-embed, no reindex of existing docs** — a doc indexed before the migration simply has
   `section_id = NULL` and behaves exactly as today.
3. **GBrain `/search`** result rows gain optional `section_path` (+ optional parent-expansion field). New flags
   (`min_score`, `expand_parent`, `dedup`) default to today's behavior. `AnswerCitation` is **not** widened.
4. **groundInBrain** weaves `section_path` and (when enabled) parent-section text into the UNTRUSTED `contextBlock`
   header lines. The `AnswerCitation[]` it emits is unchanged shape-wise, so the FE, the citation ladder, and the
   bbox overlay keep working untouched.

---

## 5. Staged implementation plan (each stage: why → files → compat → tests → gate; never advance on red)

**Stage 0 — Safety net (no behavior change).** Run the existing ingest + brain pytest suites to capture a green
baseline; add a contract-snapshot assertion if missing. *Gate:* `uv run pytest` green in `ingest/` and `brain/`.

**Stage 1 — Native document router (routing only, output shape identical). ✅ DONE 2026-07-10.** Added a
`ParserRouter` (implements `interfaces.TextParser`) that dispatches DOCX→python-docx, XLSX→openpyxl, CSV→native,
MD/markdown→native, and **PDF/images/pptx/plain-text/unknown → LiteParse (fallback verbatim)**. Fail-closed on
malformed office (`GuardRejection(422)`) — never a silent fallback that masks a bad upload / re-runs the LO funnel.
`source_kind` = `office` (docx/xlsx) / `text` (csv/md) per contract. Page-segment `index` is the real 0-based page
(→ 1-based page), NOT a running counter (the discarded attempt's bug). `build_app(text_parser=...)` signature kept
(the router IS a TextParser) so the DI/wedge test is unbroken. *Files added:* `parsers/{__init__,docx,xlsx,csv,
markdown}.py`, `parser_router.py`, `tests/test_parsers_native.py`, `tests/test_parser_router.py`. *Files changed:*
`server.py` (default → `ParserRouter()`, dropped now-unused import), `pyproject.toml` (register `parsers` package).
Tests live in the already-collected `tests/` dir (not a sibling dir outside `testpaths`). *Compat:* response shape
unchanged (frozen contract snapshot still green); only DOCX/XLSX/CSV text quality improves; `.md` output is
byte-identical to the plain-text lane. **Gate result:** `uv run pytest` → **518 passed** (was 492; +26 new), 1
pre-existing Windows-only ODL `/bin/sleep` failure (out of scope, unrelated).

**Stage 2 — Section tree in the parsers (still additive). ✅ DONE 2026-07-10.** Parsers emit a deterministic
`Section` tree and each chunk is tagged with its `section_id` + `section_path` (heading trail joined `" › "`).
*Deterministic, no LLM.* New `sections.py`: `build_sections(markers, total_len, page_segments)` → nested `Section`
list (parent links, nested char ranges, page spans); `section_for_span` → the deepest section a span STARTS in;
`assign_sections(chunks, sections)` tags chunks in place (no-op when structure-absent). Heading extraction per
parser: **DOCX** = paragraph styles (`Heading 1..9`, `Title`) with position-tracked markers; **Markdown** = ATX
`#`..`######` regex on the final text; **XLSX** = one flat top-level section per sheet (exact span + sheet page).
**CSV / heading-less DOCX/MD → empty `sections`** (honest, additive). *Files added:* `sections.py`,
`tests/test_sections.py`. *Files changed:* `types.py` (`Section` dataclass — **no bbox**, a section is prose scoping
not a rectangle, TRUST law; + `ParsedDocument.sections`), `chunker.py` (`Chunk.section_id/section_path`, default
None), each structured parser, `server.py` (`assign_sections` after chunking; additive response keys `section_id`/
`section_path` per chunk + top-level `sections[]`). *Compat:* the LiteParse fallback lane (PDF / PPTX / plain-text /
unknown) returns `sections=[]` and null chunk tags — the additive keys are always present; frozen contract snapshot
still green (superset-only). **PPTX section extraction is deferred** (it rides the fallback lane; no native parser
yet — future work alongside PDF heading detection). Chunk tagging is by where a chunk STARTS, so the current flat
chunker can absorb a short heading into the prior section's chunk — **Stage 3 makes the boundary exact**. **Gate
result:** `tests/test_sections.py` **11 passed**; full `uv run pytest` → **529 passed** (was 518; +11 new), same 1
pre-existing Windows-only ODL `/bin/sleep` subprocess failure (env-only; passes on the Linux WS; untouched here).

**Stage 3 — Structure-aware chunking. ✅ DONE 2026-07-10.** New `chunk_sections` layered ON TOP of an untouched
`chunk_parsed`: cuts the text at every heading start into contiguous slices and chunks each slice on its own, so a
chunk **never crosses a heading** and its overlap tail **never bleeds across one** (overlap resets per slice); a
table block is **kept whole** (`_looks_like_table` — deterministic tab/pipe sniff matching our own parsers' output).
When `parsed.sections` is empty it **delegates to `chunk_parsed` verbatim** → the PDF/OCR/CSV/plain-text lanes are
byte-for-byte unchanged. Absolute char offsets, page spans (`_spans_to_pages`), and `content`/`primary_content`/
overlap semantics all match `chunk_parsed`. *No import cycle:* chunker.py never imports sections.py — tagging stays
in `sections.assign_sections` (called by the server) and is now **exact** because no chunk straddles a heading (the
Stage-2 "tag-by-start" subset limitation is closed). *Files:* `chunker.py` (`chunk_sections`, `_emit_with_overlap`,
`_looks_like_table`; `_build_pieces` gained an optional `keep_whole` predicate defaulting to None = original
behavior). *Changed:* `server.py` `/ingest` (`chunk_parsed` → `chunk_sections`; `assign_sections` retained). *Tests
added:* `tests/test_structure_chunking.py` — fallback-equivalence (6 params, byte-identical), never-cross-heading,
overlap-doesn't-bleed, never-split-table, prose-still-hard-splits, page-span survival, e2e **exact** docx tagging
(both sections). **Gate result:** `tests/test_structure_chunking.py` **13 passed**; every existing `test_chunker*.py`
still green (proves `chunk_parsed` byte-identity); full `uv run pytest` → **542 passed** (was 529; +13), same 1
pre-existing Windows-only ODL `/bin/sleep` subprocess failure (env-only; passes on the Linux WS; untouched here).

**Stage 4 — GBrain schema + index (additive migration). ✅ DONE 2026-07-10.** Added a `sections` table (PK
`(document_id, section_id)`, `ON DELETE CASCADE`) + nullable `chunks.section_id`/`section_path` to the ns store.
`/index` now accepts a top-level `sections[]` (the ingest heading tree) + per-chunk `section_id`/`section_path`,
stores them in the SAME atomic `replace_document` transaction, and returns `sections_indexed`; `/search` returns
`section_id`/`section_path` on every hit. **Additive migration:** a pre-Stage-4 ns file already has a `chunks`
table, so `_migrate_section_columns` ALTER-adds the two columns (idempotent, PRAGMA-checked) on open — and creates
the `(document_id, section_id)` index THERE, *after* the column is guaranteed present (a self-caught ordering bug:
putting that `CREATE INDEX` in the base schema would crash opening an old file on `no such column: section_id`).
*Files:* `nsstore.py` (`SectionRow`; schema + migration; `replace_document(sections=None)`; `_delete_doc_rows`
clears sections; `fetch_chunks` returns the tags; new `sections_for_document` reader), `server.py`
(`_section_rows_from_payload` — **fail-soft**: a producer sending no/garbage sections still indexes; per-chunk tag
parse; `/index` + `/search` wiring). *Compat:* pre-migration docs read as NULL sections = identical behavior; the
frozen `/search` citation keys stay a superset (`test_citation_fields_complete` green); **separation preserved** —
sections live in the ns-engraved file, so a foreign tenant/product still gets `[]`. *GBrain principle intact:*
retrieval-only, zero LLM at query time, local embed/rerank, honest skip, ns isolation — the RRF→rerank flow is
untouched; sections are additive metadata. *Tests added:* `tests/test_sections_index.py` — store+return, backward-
compat NULL tags, **the old-file migration**, sections reader, delete-clears-sections, reindex-replaces, in-namespace
containment, malformed-fail-soft. **Gate result:** `tests/test_sections_index.py` **8 passed**; full `uv run pytest`
in `brain/` → **574 passed** (was 566; +8), 1 skipped, 1 xfailed, and 1 pre-existing Windows-only
`mode==0o700` dir-permission failure (env-only; `makedirs` line unchanged; passes on the Linux WS).

**Stage 5 — Section-aware retrieval. ✅ DONE 2026-07-10.** Six additions **layered on** the existing
dense+BM25→RRF→rerank flow (never replacing it): **(1) document-scoped** — already existed, kept; **(2) section-
scoped** — opt-in `section_id` (+ required `document_id`) resolves the section's NESTED char span and filters both
lanes to prose chunks in `[lo,hi)`, so a parent scope covers its subsections; an unknown section → empty range
`(1,0)` that matches nothing (honest, not a silent whole-doc search); **(3) duplicate suppression** — default ON
(opt-out `suppress_duplicates:false`), conservative whitespace-normalized EXACT match only (never suppresses distinct
prose, so overlap chunks are all kept), applied to the fused pool before rerank; **(4) configurable threshold** —
opt-in `min_score` post-filter on the returned score; **(5) abstention** — an always-present `abstained` flag (zero
surviving evidence ⇒ the grounding layer should decline, not guess); **(6) parent expansion** — opt-in
`expand_parents` adds a top-level `sections[]` with each hit-section's reconstructed text (its prose chunks +
subsections, bounded at 8000 chars), leaving per-hit results + citations untouched. *Files:* `nsstore.py`
(`dense_top`/`bm25_top` gained a `char_range` filter; new `fetch_section` + `chunks_in_range`), `server.py`
(`_require_section_scope`, `_optional_min_score`, `_dedup_candidates`, `_section_expansion`; `/search` rewired).
*Compat:* every knob is opt-in except dedup (which is a safe no-op on distinct corpora); a plain query behaves as
before plus the additive `abstained` key; the frozen citation keys stay a superset. *GBrain principle intact:*
retrieval-only, zero LLM at query time, local embed/rerank, honest skip, ns isolation — the hybrid flow is untouched.
*Tests added:* `tests/test_section_retrieval.py` — section scope (incl. parent subtree + requires-doc-id + unknown-
section-abstains), document-scope isolation, parent expansion (+ not-unless-requested), threshold + abstention (+
type-guard + empty-corpus), duplicate suppression on/off, abstained-false-on-hit. **Gate result:**
`tests/test_section_retrieval.py` **11 passed**; `tests/test_separation.py` **6 passed** (invariant intact); full
`uv run pytest` in `brain/` → **585 passed** (was 574; +11), 1 skipped, 1 xfailed, same 1 pre-existing Windows-only
`mode==0o700` dir-permission failure (env-only; passes on the Linux WS).

**Stage 6 — groundInBrain context enrichment. ✅ DONE 2026-07-10.** The BE grounding seam now feeds the model
section-aware context while leaving `AnswerCitation` and the default request byte-for-byte unchanged. *gbrainClient.ts:*
`BrainResult` gained optional `section_id`/`section_path` (a pre-section GBrain omits them; `validResult` unchanged);
new `SectionExpansion` + `GroundedSearch` types; new **`searchGrounded()`** — same strict validation + exact `[brain] …`
warn strings as `search`, but returns rows **+** parent-section expansions **+** the brain's `abstained` flag, and
forwards the opt-in `document_id`/`section_id`/`min_score`/`expand_parents` (absent → request identical to the old
`{tenant_id,product,query,top_k}`). *brainClient.ts:* each excerpt line appends ` › {section_path}` **when present**
(no-op → byte-identical line otherwise); `groundingKnobs()` reads two flags per call — `SHINRAI_BRAIN_MIN_SCORE`
(→ `min_score`; nothing clears it ⇒ empty ⇒ **honest null grounding**) and `SHINRAI_BRAIN_PARENT_EXPANSION=1`
(→ `expand_parents`; appends a SECOND fenced `SHINRAI_SECTION_CONTEXT — UNTRUSTED DATA` block, ≤1600 chars/section);
`retrieveMerged` returns the rich shape (single-query via `searchGrounded`; the opt-in C1 multi-query path stays
rows-only + RRF, `sections=[]`). **AnswerCitation UNTOUCHED** — section metadata rides the context block only (a
`deepEqual` test locks the exact 11-key citation). *Compat:* default prompt + request are bit-stable (both extras
default OFF); the UNTRUSTED fence, `[1]`-numbering, excerpt/quote clips, and `[brain] …` warns are all preserved.
**Gate result:** `tsc --noEmit` → **0 errors**; existing `brainClient.test.mts` **59/59** + new `sectionGrounding.test.mts`
**8/8**; full `tests/unit/*.test.mts` → **1351 pass, 1 fail** (the fail = a Windows-only `EBUSY: unlink shinrai.db`
in the untouched `shinraiDb` DB-singleton test — better-sqlite3 file-lock; passes on the Linux WS); hermetic
`brain-grounding.smoke.mjs` → **6/6 checks ✓** (grounded turn + fence, verified ns, honest-skip ×2, empty→ungrounded,
grounding-off; only the Windows `rmSync` teardown throws EBUSY). *(Ran via `tsx` — Node 20 here lacks
`--experimental-strip-types`; the WS runs Node 22.)*

**Stage 7 — Docs + eval. ✅ DONE 2026-07-10.** The living docs now record the evolution and the recall guardrail is
codified. *Docs:* `INGEST-PLAN.md` (Stages 1–3 note), `GBRAIN-PLAN.md` (Stages 4–6 note), `STATUS.md` (a dated
document-first workstream block), `testdata/evals/README.md` (a new gate row + run-ledger entry). *Eval:* new
`testdata/evals/docfirst_regression_eval.py` — reuses the JDocQA helpers to measure the DEFAULT `/search` doc-level
hit@k and **fails (exit 1) if recall drops below the recorded baseline** (hit@1 0.85 · hit@4 0.933 · hit@8 0.967);
syntax-verified locally. The no-regression argument is byte-safe by construction (JDocQA is PDF-only → LiteParse
fallback → `chunk_parsed` verbatim → identical chunks; default `/search` unchanged; exact-match dedup no-ops on
distinct chunks), so the gate is expected GREEN — but the **empirical number is a WS run** (needs sidecar :8209 +
GBrain :8210 + embed/rerank/OCR + the `/mnt/e/ai/datasets/jdocqa` corpus; this Mac is a thin terminal). **GUARDRAIL:**
`SHINRAI_BRAIN_MIN_SCORE` and `SHINRAI_BRAIN_PARENT_EXPANSION` stay DEFAULT OFF until that gate is GREEN on the WS
(same discipline that left C1 multi-query opt-in after it measured net-negative). *WS command:*
`uv run testdata/evals/docfirst_regression_eval.py --skip-ingest`.

---

## 6. Quality-gate answers (Step 7 — asked of every stage)

- **Why better?** Native office parsing preserves structure LO-funnel destroys; section trees give long-document
  retrieval a parent-context and heading signal; dedup/threshold/abstention cut noise and false-grounding.
- **Preserves guarantees?** Yes — every change is additive; invariants table §2 is the checklist.
- **Reduces hallucination?** Yes — abstention + threshold stop grounding on weak evidence; section context reduces
  mis-attribution; parent expansion gives the model the surrounding heading so it cites the right thing.
- **Improves long-document retrieval?** Yes — that is the core aim (section scoping + parent expansion).
- **Preserves citations?** Yes — `AnswerCitation` unchanged; bbox stays extractor-owned; char/page spans preserved.
- **Fully local + deterministic?** Yes — no new egress, `section_path` is pure deterministic metadata (no LLM).

---

## 7. Risks / lessons / open decisions

- **Lesson from the discarded attempt:** it (a) mis-routed `.md` (registered under key `"markdown"` but `.md`
  yields ext `"md"` → never reached), (b) set page-segment `index` to a running counter instead of the page number
  (breaks `_spans_to_pages`), and (c) was **never executed** (tests sat outside `testpaths`). This plan fixes all
  three by construction: route on real extensions, keep page semantics, and wire the tests into the gate + RUN them.
- **TRUST law:** sections must never mint coordinates. bbox continues to come only from LiteParse/ODL/OCR via
  `coords.py`. A `section` is prose scoping, not a rectangle.
- **Default-OFF discipline:** threshold/abstention/expansion ship OFF; turning them ON is an eval-gated decision
  (mirrors the C1 multi-query decision that measured net-negative and was left opt-in).
- **Open (surface at checkpoint):** whether Stage 5 flags should default ON after eval, and whether PPTX/DOCX
  header/footer/textbox text (currently dropped) is in-scope — recommend deferring both to a follow-up eval.
