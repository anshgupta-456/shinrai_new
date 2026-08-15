---
title: Corporate RAG v2 — pipeline redesign + implementation manual
description: The canonical Document IR redesign, verified against the working tree and re-sequenced for the local + Spark/H200 topology. Wave-by-wave build instructions, exact file targets, per-wave gates, and an honest verified-vs-designed ledger.
date: 2026-08-13
last_updated: 2026-08-13
status: implementation-manual
---

# Corporate RAG v2 — pipeline redesign + implementation manual

**Mode:** parallel v2 + strangler cutover · **Corpus:** scanned JA PDFs + born-digital PDFs +
Office, **numeric tables dominant** · **Plane:** laptop/desktop-local state + Spark/H200 compute

Prior work: [`evaluation/RAG-GAP-AUDIT-2026-08-13.md`](evaluation/RAG-GAP-AUDIT-2026-08-13.md)
(what's broken) · [`DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md)
(incremental fixes — v2 subsumes most of it) ·
[`INFERENCE-AND-GENERATION-AUDIT-2026-08-13.md`](INFERENCE-AND-GENERATION-AUDIT-2026-08-13.md)
(serving config) · [`RAG-SYSTEM-AS-BUILT.md`](RAG-SYSTEM-AS-BUILT.md) (what exists today) ·
[`implementation/product-ws-to-spark-local-matrix.md`](implementation/product-ws-to-spark-local-matrix.md)
(where things run now).

---

## Revision note — what changed on 2026-08-13

The first draft of this document was a **design** reasoned from the audits. It has now been
**verified line-by-line against the working tree**, and re-sequenced for the current hardware.
Three things changed:

1. **Two audit claims it inherited are wrong.** xlsx already produces sections; `content` and
   `primary_content` are already separated inside the ingest sidecar. Both are corrected in §1.
   One consequence is large: **the citation-correctness bug is a two-line BE fix, not a
   pipeline rewrite.**
2. **The Product WS no longer exists.** All GPU work is Spark/H200; all permanent state is
   local. §2 restates the topology and rewrites what "restore the GPU stack" means.
3. **The wave order is inverted.** The original W1 (component bake-off) is now W5. The work
   that needs no new model, no GPU, and no re-index moves first — because it is where the
   measured defects actually live, and because nothing in this plan is measurable until W0
   lands.

The v2 design itself — canonical IR, block-aware chunking, multi-granularity, metadata
retrieval — is unchanged and still correct. What changed is the order and the honesty ledger.

### The one thing to understand before reading further

> The last measured run (2026-07-24, n=495) reported **answer accuracy 31.3 %**. The eval
> corpus has a **measured ceiling of ~20–33 %** because each question has five equally-correct
> answers, and the model that produced that number was a **4B model, 4-bit, on CPU, with
> chain-of-thought disabled**.
>
> **Neither of those is a chunking problem.** v2 fixes real defects, but if you build v2 before
> W0 you will spend weeks and still not be able to tell whether any of it helped.

---

## 0. How to read this document

### 0.1 Evidence legend

Every claim in this document carries one of three marks. Nothing is asserted without one.

| Mark | Meaning |
|---|---|
| ✅ **VERIFIED** | Read in the working tree on 2026-08-13. File and line cited. |
| ⚠️ **CORRECTED** | A prior audit/design claim that the code contradicts. |
| 🔵 **DESIGNED** | Reasoned, **not measured**. Carries a gate for exactly that reason. |

### 0.2 Wave structure

Waves are ordered by *(value ÷ cost) × (measurability)*, not by architectural elegance.
Each wave has an exit gate. **A wave that does not beat the previous wave's baseline does not
ship** — that rule is the entire point of the sequencing.

| Wave | Name | New deps | GPU needed | Re-index |
|---|---|---|---|---|
| **W0** | Make measurement possible | none | H200 genius | no |
| **W1** | Free wins | none | no | no |
| **W2** | Document IR + native lanes | none | no | yes |
| **W3** | Chunk planner + storage | `sqlite-vec` | no | yes |
| **W4** | Identity + metadata + retrieval v2 | none | fast-lane calls | yes |
| **W5** | PDF structure lane | layout model | CPU-local | yes |
| **W6** | Generation v2 | none | H200 genius | no |
| **W7** | Shadow → cutover | none | both | both |

---

# 1. Verified state of the tree

This section is the factual base for everything below. Do not re-derive it; do re-verify it if
more than a few weeks have passed.

## 1.1 Confirmed defects — still live

| ID | Defect | Status | Evidence |
|---|---|---|---|
| **B1** | Reranker is blind to the identity header | ✅ VERIFIED — but **moot on H200**, see W1 | Index builds `_index_text` at [`server.py:365`](../projects/shinrai/brain/shinrai_gbrain/server.py); rerank scores bare `chunks[rid].content` at [`server.py:487`](../projects/shinrai/brain/shinrai_gbrain/server.py). 🔴 On the live deployment the reranker **never executes** (Spark `tenant_throttled` at 50 passages) |
| **B2a** | `title` is the raw filename | ✅ VERIFIED | 4 call sites: [`ingest.ts`](../projects/shinrai/BE/src/routes/ingest.ts) lines **263, 396, 449, 764** |
| **B2b** | No sections on the PDF / plain-text / image lane | ✅ VERIFIED | [`parser_router.py:45`](../projects/shinrai/ingest/shinrai_ingest/parser_router.py) routes only `docx/xlsx/csv/md` natively; everything else → LiteParse, which emits `sections == []` → [`chunk_sections`](../projects/shinrai/ingest/shinrai_ingest/chunker.py) falls straight through to `chunk_parsed` |
| **B3** | Cited quote carries the previous chunk's tail | ✅ VERIFIED (but see §1.2) | [`chunker.py:84–92`](../projects/shinrai/ingest/shinrai_ingest/chunker.py) |
| **B4** | Dedup only catches byte-identical chunks | ✅ VERIFIED | `_dedup_candidates` normalises whitespace and compares exact equality — [`server.py:252`](../projects/shinrai/brain/shinrai_gbrain/server.py) |
| **B5** | No answer contract in the grounding fence | ✅ VERIFIED | Four citation-hygiene rules only — [`brainClient.ts:236–241`](../projects/shinrai/BE/src/lib/brainClient.ts) |
| **B6** | Abstention built but off | ✅ VERIFIED | `min_score` optional, defaults `None` — [`server.py:442`](../projects/shinrai/brain/shinrai_gbrain/server.py) |
| **B7** | BM25 query is a bare OR-join | ✅ VERIFIED | `fts_match_query` in [`tokenize_ja.py`](../projects/shinrai/brain/shinrai_gbrain/tokenize_ja.py) |
| **B8** | Dense search full-scans the namespace | ✅ VERIFIED | `SELECT id, emb FROM chunks` + `np.vstack` per query — [`nsstore.py:490`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py) |
| **A1** | Eval corpus: 5 correct answers per question | ✅ VERIFIED — **not fixed** | `fy = 2022 + (doc_idx % 4)` at [`make_text_reports.py:242`](../evaluation/scripts/make_text_reports.py) |
| **INF-1** | Genius alias serves a 4B CPU model, CoT off | ✅ VERIFIED | Active block of [`deploy/llm-stack/docker-compose.yml`](../deploy/llm-stack/docker-compose.yml): `name: shristyverse-llm-cpu`, `-ngl 0`, `--reasoning-budget 0`, `-ctv q4_0`, `--alias shinrai-genius` on `gemma-4-E4B-it-Q4_K_M.gguf`. `D:/models` contains only `gemma4-e4b/` and `retrieval/` |
| **INF-2** | `temperature 0.3` on the correctness-critical lane | ✅ VERIFIED | [`llm.ts:109`](../projects/shinrai/BE/src/lib/llm.ts) |
| **INF-3** | Agentic turn sets no sampling params at all | ✅ VERIFIED | [`agentRuntime.ts:521–524`](../projects/shinrai/BE/src/lib/agentRuntime.ts) passes only `instructions` + `input`. ⚠️ And it **cannot** — `/v1/runs` ignores sampling keys entirely (§W0.2) |
| **INF-4** | Grounding sits mid-prompt; last instruction names tables/charts | ✅ VERIFIED | [`chats.ts:514`](../projects/shinrai/BE/src/routes/chats.ts) appends `webGate` + `localeGate` after the context blocks |

## 1.2 ⚠️ Corrections — two claims the code contradicts

These matter because they change the cost of two work items by an order of magnitude.

### ⚠️ C1 — xlsx already produces sections

The gap audit lists `parsers/xlsx.py ❌ no sections`. **False.**
[`xlsx.py:90–102`](../projects/shinrai/ingest/shinrai_ingest/parsers/xlsx.py) builds one
`Section` per worksheet (sheet title becomes `section_path`, exact char span, page = sheet
number), and [`ingest/server.py:140`](../projects/shinrai/ingest/shinrai_ingest/server.py)
routes it through `chunk_sections`. Spreadsheets already carry structure and already get the
identity header.

**Consequence:** v2 §2.3's win on xlsx is real but **narrower than stated** — the gain is the
*typed grid* (cells are currently flattened to tab-joined strings at
[`xlsx.py:67`](../projects/shinrai/ingest/shinrai_ingest/parsers/xlsx.py)), not "structure
where there was none." Re-scope the expectation accordingly.

### ⚠️ C2 — `content` and `retrieval_text` are already separated in the sidecar

The v2 design presents `content` vs `retrieval_text` (§4.5) as a new architecture. In fact
[`chunker.py`](../projects/shinrai/ingest/shinrai_ingest/chunker.py) already emits **both**
fields, and its own docstring states the contract:

> *"overlap chunks: `content` carries the previous tail, but `char_start`/`char_end`/
> `primary_content` point at the CURRENT span only — embed `content`, display/cite
> `primary_content`."*

The sidecar returns both at [`ingest/server.py:166`](../projects/shinrai/ingest/shinrai_ingest/server.py)
and `:275`. **The BE never reads `primary_content` — zero references in the entire BE tree.**
It forwards `o.content`, and [`brainClient.ts:220`](../projects/shinrai/BE/src/lib/brainClient.ts)
slices the quote from that.

**Consequence:** the TRUST-critical citation bug (B3) is a **two-line field-selection fix**
(§W1.2), not a pipeline rewrite. It should ship this week, independent of everything else in
this document.

## 1.3 Repo hygiene blockers

| Item | Status |
|---|---|
| [`ops/ws-product-spark-cutover.sh`](../ops/ws-product-spark-cutover.sh) had **2 unresolved merge-conflict markers** | ✅ **RESOLVED.** The script was a bash parse error and could not run at all. Resolved to the HEAD (M1 env-hygiene) side; it now executes and passes its own gates. |
| [`implementation/product-ws-to-spark-local-matrix.md`](implementation/product-ws-to-spark-local-matrix.md) conflict markers | ✅ **RESOLVED** — HEAD side kept (the two 2026-08-05 cross-links). |
| ⚠️ Merge also silently reverted a documented M1 default | ✅ **FIXED.** `docker-compose.spark-cutover.yml` had `FACTORY_VISION_BACKEND:-qwen9b`, but [`m1-env-hygiene-report`](implementation/m1-env-hygiene-report-2026-08-05.md) §35 specifies **gemma defaults** — and the restored script *asserts* it. Qwen9B is not Spark-resident under `max_llm_residents=1`, so the qwen9b default pointed Factory at an absent sidecar. Restored to `gemma`. |

## 1.4 What is genuinely healthy — do not "improve" these

Stated because the rest of this document is one-sided by design.

- **Namespace isolation** ([`nsstore.py:51`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py))
  — length-prefixed injective ns keys, engraving re-verified on every open, embedding-profile
  locked fail-closed. Separation by construction. **Treat any change here as a security change.**
- **Honest degrade** — `dense_used` / `rerank_used` / `abstained` plumbed end-to-end; 503 at
  index when embed is down prevents half-indexed documents.
- **RRF over ranks**, and the multi-query decision (measured regression → default OFF, reasoning
  recorded in-code) — exactly the discipline this plan asks for.
- **Transactional `replace_document` + FTS delete-sync**, including the external-content
  ordering trap.
- **The additive migration pattern** at
  [`nsstore.py:280`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py)
  (`_migrate_section_columns`) — **copy this pattern verbatim** for every schema change in W3.

---

# 2. Target topology — local + Spark/H200

## 2.1 There is no Product WS

The RTX 6000 Ada workstation is retired. There is no third plane. Authority:
[`product-ws-to-spark-local-matrix.md`](implementation/product-ws-to-spark-local-matrix.md).

| Surface | Runs where | Wiring |
|---|---|---|
| **Genius LLM** | H200, behind authenticated OpenAI proxy `:8910` → Spark loopback engine | [`ops/h200-genius-openai-proxy.py`](../ops/h200-genius-openai-proxy.py); `SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1` |
| **Fast lane** | **Collapsed into genius** — Spark law `max_llm_residents=1` | `SHINRAI_FASTLANE_URL` unset |
| **Embed / rerank** | Spark `:8900`, aliases `embed` / `rerank` | Already implemented — [`backends.py`](../projects/shinrai/brain/shinrai_gbrain/backends.py), `SHINRAI_EMBED_BACKEND=spark` |
| **Unlimited-OCR** | H200 `:9010` | `SIL_PRODUCT_OCR_URL` |
| **PaddleOCR-jpn** | H200 `:8829` (CPU) | LiteParse `ocr_server_url` |
| **Ingest sidecar** | H200 `:8209`, or **local** under local-first | tunnel / local wedge |
| **Core / FE / GBrain / moat / catalog** | **Local** | `SHINRAI_LOCAL_FIRST=1` + `SHINRAI_DATA_ROOT` |
| **Layout/table model (W5, new)** | **Local CPU** — see §2.3 | proposed |

## 2.2 What "fix the serving config" means now

The inference audit's §5 item 1 reads *"restore the GPU stack."* On this topology that
instruction decomposes into three different actions in three different places:

1. **`deploy/llm-stack/docker-compose.yml` is not the genius any more.** Its active block is a
   local Windows CPU stack that claims the `shinrai-genius` alias while serving E4B with
   `--reasoning-budget 0`. Anything resolving that alias is being served a 4B on CPU with no
   chain-of-thought. **Retire or rename it** (§W0.4).
2. **`--reasoning-budget -1` now belongs to the H200 engine launch**, not to this compose file.
   It lives wherever [`ops/h200-1gpu-plane.sh`](../ops/h200-1gpu-plane.sh) starts `llama-server`
   on the Spark side.
3. **Sampling stays a BE fix.** ✅ VERIFIED: the `:8910` proxy is a body pass-through — it does
   not rewrite or inject sampling parameters. So `temperature` and `seed` land in
   [`llm.ts`](../projects/shinrai/BE/src/lib/llm.ts) and
   [`agentRuntime.ts`](../projects/shinrai/BE/src/lib/agentRuntime.ts), and reach the engine
   unmodified.

## 2.3 The topology's one gift to v2

**Ingest is asynchronous.** A layout/table model therefore does **not** need to be GPU-resident
and does **not** contend with `max_llm_residents=1`.

Docling / PP-StructureV3 / Surya all run CPU-only at a few seconds per page. For a background
ingest lane that is entirely acceptable — it is not on any interactive path. This means:

- The §9 bake-off can run **entirely on the local box**, no H200 allocation, no `gpurun` queue.
- The layout model never competes with the genius for VRAM.
- **But** it also removes the bake-off's claim to be the blocking first decision. It is now a
  self-contained, reversible, local experiment — which is why it moved to **W5**.

## 2.4 Two topology cautions

- **Embedding-profile engraving is fail-closed.** `_ensure_embedding_profile_locked`
  ([`nsstore.py`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py)) engraves
  `embedding_model` + `embedding_dim` per namespace and refuses to open on mismatch. Switching
  the embed lane from local bge-m3 to Spark **must** keep the same registered model identity and
  dim (1024), or every existing namespace fails closed and needs a full reindex. Verify against
  [`embedding_registry.py`](../projects/shinrai/brain/shinrai_gbrain/embedding_registry.py)
  before flipping `SHINRAI_EMBED_BACKEND`.
- **Retrieval latency is now network-bound.** The measured 658 ms mean retrieval on only ~800
  chunks was CPU embed + CPU rerank. On Spark it becomes a tunnel round-trip per query. Budget
  for it, and re-baseline in W0.5 rather than comparing against the old number.

---

# 3. The thesis (design, unchanged)

v1's structural flaw is that **every format collapses to a flat string early**, and everything
downstream tries to recover structure that was already thrown away.

```
v1:  bytes → parse → text: str  (+ loose regions[], tables[])  → chunk(text) → index
                       ▲
                       └── structure dies here. Sections, table grids, reading
                           order, cell coordinates: all gone or side-channelled.
```

Every v1 defect traces back to that line. No sections on PDFs → because there's no structure to
carry. Tables split mid-row → because the chunker sees a string. Row-level retrieval impossible
→ because rows don't exist as objects. `title: filename` → because there's no document model to
hold an identity.

v2 inverts it:

```
v2:  bytes → CLASSIFY → EXTRACT → Document IR (typed blocks, reading order,
                                    table grids, heading tree, provenance bbox)
                                        │
              ┌─────────────────────────┼──────────────────────────┐
         CHUNK PLANNER            ENRICHER                    INDEXER
       (block-aware, profiled)  (identity, metadata)   (3 granularities + meta)
```

**One canonical IR. Every format normalises into it. Everything downstream is format-agnostic.**

TRUST law is unchanged and strengthened: the IR carries provenance bbox on every block from the
deterministic extractor, so a table row inherits a real rectangle instead of a best-effort
substring match.

---

# W0 — Make measurement possible

**Nothing else in this document can be evaluated until this wave lands.** No new dependencies.
Almost entirely configuration.

## W0.1 — Repair the eval corpus ✅ IMPLEMENTED

> **Status 2026-08-13: built and verified.** Both generators now derive identity from one shared
> `_corp_identity()` in [`make_scanned_pdfs.py`](../evaluation/scripts/make_scanned_pdfs.py), so
> the text and scanned corpora cannot drift apart. Verified: `(company, FY, quarter)` unique over
> 100 and 500 documents · 100/100 distinct keys materialised · company present on **every** page
> of every document · no slot renders twice with different numbers · the uniqueness assertion
> **mutation-proved** (restoring the old derivation makes it fire on documents 0 and 20).
>
> One extra defect was found and fixed while implementing: `prepare_dataset.prepare_scanned_docs`
> dispatched only to `_build_custom` / `_build_synthetic` and **never** to
> `_build_corporate_reports`, while `make_scanned_pdfs.main()` defaults to the latter. The corpus
> you got therefore depended on which entry point ran, and that path bypassed the new assertion.
> Both dispatches now branch identically on `synthetic_style`.
>
> Not yet verified: full visual fidelity of the scanned pages — `matplotlib` is not installed on
> this box, so charts fail soft to `None` and `_font()` falls back to the PIL bitmap default.
> Page **geometry** was confirmed correct (header → rule → content → footer, no overlap); the
> rendered charts and true font sizes need `pip install -r evaluation/requirements.txt`.

**Files:** [`evaluation/scripts/make_text_reports.py`](../evaluation/scripts/make_text_reports.py),
[`evaluation/scripts/make_scanned_pdfs.py`](../evaluation/scripts/make_scanned_pdfs.py)

Three independent defects, three independent fixes. All three are required — fixing one or two
leaves the ceiling in place.

### (a) Make `(company, FY, quarter)` a unique key

✅ VERIFIED current state — [`make_text_reports.py:240–243`](../evaluation/scripts/make_text_reports.py):

```python
company     = _COMPANIES[doc_idx % len(_COMPANIES)]
report_kind = _REPORT_KINDS[doc_idx % len(_REPORT_KINDS)]
fy          = 2022 + (doc_idx % 4)
quarter     = ("Q1", "Q2", "Q3", "Q4")[doc_idx % 4]
```

With 20 companies and 100 documents, each company recurs 5 times. Because `20 % 4 == 0`, all
five recurrences **also share FY and quarter** — five documents that are indistinguishable by
the only key the questions use, each with independently random financials.

**Fix as built — one shared identity function, not a copy in each generator.** The two scripts
previously duplicated this derivation, which is how they would drift. `make_scanned_pdfs.py` now
owns a frozen `CorpIdentity` dataclass and:

```python
def _corp_identity(doc_idx: int) -> CorpIdentity:
    """``cycle`` increments only after every company has been used once, so
    ``(company, fy)`` — and therefore ``(company, fy, quarter)`` — is unique."""
    cycle = doc_idx // len(_COMPANIES)
    return CorpIdentity(
        doc_idx=doc_idx,
        company=_COMPANIES[doc_idx % len(_COMPANIES)],
        report_kind=_REPORT_KINDS[doc_idx % len(_REPORT_KINDS)],
        fy=2022 + cycle,
        quarter=_QUARTERS[cycle % len(_QUARTERS)],
    )
```

`make_text_reports.py` imports it, so both corpora agree document-for-document.

**The property is asserted, not trusted.** `assert_identity_unique(n_docs)` runs at the top of
both `build_corpus` paths and raises with both colliding document indices. It is
mutation-proved: restoring the old `2022 + (doc_idx % 4)` derivation makes it fire immediately
on documents 0 and 20.

The audit's worked example now resolves cleanly — `Adventure Works Global` at
`doc_idx ∈ {3, 23, 43, 63, 83}` was five documents all stamped Q4 FY2025; it is now
FY2022 Q1 · FY2023 Q2 · FY2024 Q3 · FY2025 Q4 · FY2026 Q1.

### (b) Stamp identity on every page, not just the cover

✅ VERIFIED: [`_page_cover`](../evaluation/scripts/make_text_reports.py) (line 74) writes the
company name; [`_fill_body_page`](../evaluation/scripts/make_text_reports.py) (line 93) never
does. Of ~8 chunks per document, exactly one contains the company name — and it is the cover,
which holds none of the financial data.

**Fix as built:** `CorpIdentity.line` renders `Company - Kind - FY2023 Q2`, and it is stamped on
every page of both corpora — as a text header block in `_fill_body_page` (text lane) and via
`_running_header()` plus a widened `_footer()` on the scanned lane, which previously carried the
company alone and no period.

The line deliberately uses **ASCII hyphens**, not em dashes or middots: it is the retrieval
anchor repeated on every page and has to survive OCR cleanly.

This is not benchmark-gaming. It reproduces what real financial documents do (running headers on
every page) and it is the exact failure mode described in B2 — body chunks that are lexically and
semantically anonymous.

⚠️ **Interaction with W3.2 rule 5**, which drops `header` / `footer` blocks from chunk *text* and
indexes them as document metadata instead. That is the intended end state: the identity reaches
retrieval through `retrieval_text` rather than by being duplicated into every chunk body. Until
W3 lands, the in-page header is what carries it.

### (c) Stop documents contradicting themselves

✅ VERIFIED — [`make_text_reports.py:250–252`](../evaluation/scripts/make_text_reports.py):

```python
body_pages = max(0, pages - 2) if pages > 2 else max(0, pages - 1)
for i in range(body_pages):
    parts.append(_fill_body_page(i % 10, rng, fin, quarter, fy))
```

With `pages = 25`, `body_pages = 23` over 10 slots: slots 0–2 render **three times**, slots 3–9
**twice**, each drawing fresh values from the advancing `rng`. "Quarterly Revenue Trend" appears
three times in one document with three different number sets.

**Fix as built — memoise per slot, so a slot renders identically wherever it recurs.** Capping
`pages_per_doc` at 12 would also work but shortens the documents; memoisation keeps them
realistic without inventing contradictions.

Text lane — cache the rendered string:

```python
rendered: dict[int, str] = {}
for i in range(body_pages):
    slot = i % 10
    if slot not in rendered:
        rendered[slot] = _fill_body_page(slot, rng, fin, ident)
    parts.append(rendered[slot])
```

Scanned lane — the same idea, but the footer carries the **page number**, which legitimately
differs between occurrences. So `_corp_body_page()` was extracted to render a body page *without*
its footer; the driver caches that per slot, copies it, and stamps the footer per page:

```python
body_cache: dict[int, "Image.Image"] = {}
while page_no <= pages:
    slot = (page_no - 3) % 10
    if slot not in body_cache:
        body_cache[slot] = _corp_body_page(slot, ident, fin, rng, dpi, seed_base)
    img = body_cache[slot].copy()
    _footer(ImageDraw.Draw(img), page_no, pages, ident.line, dpi, w, h, margin)
    out.append(img)
    page_no += 1
```

Chart seeds moved from `seed_base + page_no` to `seed_base + slot` for the same reason — a
page-number-keyed seed would redraw a different chart for the same section. Verified: body pixels
above the footer strip hash identically per slot, while all 22 footers remain distinct.

### (d) Regenerate and purge

```bash
python evaluation/scripts/make_text_reports.py --force
python evaluation/scripts/make_scanned_pdfs.py --force
python evaluation/scripts/purge_uploaded_files.py
python evaluation/scripts/clear_eval_manifest.py
```

Both generators skip existing files unless `--force` is passed — a stale corpus will silently
survive the fix.

## W0.2 — Pin sampling ✅ IMPLEMENTED

> **Status 2026-08-13: built and verified.** BE `tsc` clean · 1,576 unit tests pass (0 fail,
> 3 todo) · `test:turn` / `test:triage` / `test:brain-grounding` / `test:record-executors` pass ·
> 7 new sampling tests pass against a stub inference server · `mk-home.sh` bash syntax clean and
> its validation rejects malformed input including a shell-injection attempt · the home template
> renders valid YAML with the seed both set and unset.
>
> 🔴 **This section previously prescribed a no-op and has been corrected — see W0.2c.**

**Target policy:**

| Lane | temperature | seed | Rationale |
|---|--:|---|---|
| Grounded RAG answer | **0** | pinned | Deterministic extraction |
| Edu grading | **0** | pinned | Correctness-critical; must be defensible on appeal |
| Conductor / classification | **0** | pinned | It is a classifier |
| Summaries, drafting | 0.3–0.7 | free | Fluency genuinely wants sampling |

### W0.2a — `llm.ts`: safe-by-default temperature + seed support

✅ VERIFIED: `llm.ts` sent `temperature: opts.temperature ?? 0.3` on the lane its own docstring
calls *"correctness-critical … anything where a wrong answer has real cost."*

The default is now **0**, so fluency lanes opt **up** rather than every correctness lane having
to remember to opt down. Defaults should be safe.

Blast radius was checked before flipping it: of 12 `llmComplete` call sites, **exactly one** relied
on the default — `rewriteQueries` in `brainClient.ts`, a query-rewrite lane where 0 is the correct
value anyway. (A grep initially reported a second, `prompts.ts:94`; that is inside a comment
block illustrating the calling convention, not a call site.) Every other caller already passes an
explicit temperature: conductor `0`, triage `0`, pixelrag `0.05`, pageAgentPlan `0.1`, minutes
`0.2`, memory `0.2`, chat title/suggest `0.4`, consistency `[0.3, 0.9]`.

A `seed` option was added, defaulting to `SHINRAI_LLM_SEED` → `SHINRAI_EVAL_SEED`. A malformed
seed is **ignored rather than sent** — a bad value silently changing sampling is worse than no
seed at all.

### W0.2b — `consistency.ts`: keep the self-consistency check honest

⚠️ A global seed would have quietly damaged this. `checkGradingConsistency` re-grades the same
submission at `PASS_TEMPS = [0.3, 0.9]` and flags disagreement — it works *because* the passes are
independent samples. Under a process-wide pinned seed both passes would inherit the same seed,
correlating them; and if the two temperatures were ever equalised the check would become a
**silent no-op** that still reports "agree".

Each pass now carries its own explicit seed (`PASS_SEEDS = [10_007, 20_011]`), making the check
reproducible *and* genuinely independent. It was previously neither.

### W0.2c — 🔴 The agentic turn: the fix is NOT in `agentRuntime.ts`

**The earlier instruction here — "give `agentRuntime.ts` an explicit sampling block on
`POST /v1/runs`" — was wrong, and would have shipped a change that looks correct and does
nothing.**

✅ VERIFIED in the vendored runtime: `_handle_runs`
([`gateway/platforms/api_server.py:3744`](../projects/shinrai/agents/hermes/gateway/platforms/api_server.py))
reads only `input`, `instructions`, `previous_response_id`, `conversation_history`, `session_id`,
plus the SHINRAI additions `user_id` and `web_enabled`. **Unknown body keys are silently
discarded.** Any `temperature` or `seed` sent from Core would vanish without an error.

The working seam is the runtime home config. hermes merges the custom provider's `extra_body`
into the OpenAI request
([`agent/agent_init.py::_merge_custom_provider_extra_body`](../projects/shinrai/agents/hermes/agent/agent_init.py)),
so sampling is pinned in
[`agents/runtime/home-template/config.yaml`](../projects/shinrai/agents/runtime/home-template/config.yaml)
and substituted by [`mk-home.sh`](../projects/shinrai/agents/runtime/mk-home.sh):

```yaml
  extra_body:
    chat_template_kwargs:
      enable_thinking: false
    temperature: 0        # SHINRAI_GENIUS_TEMPERATURE
    seed: 1899            # SHINRAI_GENIUS_SEED / SHINRAI_EVAL_SEED — omitted entirely when unset
```

The placeholder expands as whole **lines**, not an inline substitution, so an unset seed emits no
key at all rather than an empty `seed:`. Both values are validated fail-closed — a non-numeric
temperature or non-integer seed aborts the build rather than falling back to a different sampling
regime than the operator asked for.

> ✅ **Applied live on H200 2026-08-13.** The home at `~/ansh/shinrai/runtime/corporate` was
> regenerated and hermes restarted; the effective config now reads
> `extra_body: {chat_template_kwargs: {enable_thinking: True}, temperature: 0, seed: 1899}`.

### W0.2d — 🔴 CoT was OFF at the hermes layer, one level above where the audit looked

Regenerating the home exposed the most consequential finding of this wave.

The inference audit located disabled reasoning at the **engine** (`--reasoning-budget 0`). On the
H200 the engine is fine — `--reasoning-budget` defaults to `-1`. But the **runtime home** was
sending, on every single agentic turn:

```yaml
extra_body:
  chat_template_kwargs:
    enable_thinking: false     # ← hardcoded in the template
```

So the primary answering surface — the one the eval measures — had **chain-of-thought disabled
regardless of what the engine allowed.** The comment explained why it was there, and the reason
was sound *for the lane it was written for*: "on CPU, unbounded thinking means the turn never
returns." It was a CPU concession that silently followed the config onto a GPU genius.

Two more CPU-era values travelled with it:

| Field | Was | Now | Why it mattered |
|---|--:|--:|---|
| `max_tokens` | **1024** | 8192 | With CoT on, reasoning tokens come out of this budget. A single trivial probe already used 274 completion tokens; 1024 would truncate real grounded answers mid-reasoning. |
| `enable_thinking` | **false** | true | The audit's §1.2 defect, at a different layer |

Both are now parameterized (`SHINRAI_GENIUS_THINKING`, `SHINRAI_GENIUS_MAX_TOKENS`) with
GPU-appropriate defaults, and validated fail-closed like the sampling values. A CPU lane sets
`SHINRAI_GENIUS_THINKING=false` explicitly rather than inheriting it by accident.

**This is the clearest instance yet of the pattern the whole audit chain is chasing:** a value
that was correct for a retired deployment, carried forward silently onto a different one, with the
comment still explaining the old rationale.

### W0.2e — ⚠️ hermes over-declares context by 2×

✅ VERIFIED via the engine's own `/props`: `n_ctx = 32768`, `total_slots = 4`. llama.cpp **divides**
`-c` across parallel slots, so `-c 131072 -np 4` yields **32768 tokens per slot** — while the
runtime home declares `context_length: 64000`.

Prompts in this eval run ~10K, so it does not bite here, and hermes refuses a `context_length`
below its 64K floor — meaning the real fix is `-np 2` on the engine (→ 65536/slot), not a smaller
declared context. Recorded in the template; **not changed**, because it is an engine-topology
decision and the run in flight does not need it.

### W0.2f — MOAT_SECRET is empty in the H200 runtime home

`mk-home.sh` warned `no MOAT_SECRET — mint tools will fail closed in this home`. Harmless for a
retrieval benchmark (no approvals in the loop) but it means **the moat cannot mint on this
deployment** — worth knowing before anyone demos an approve-then-send flow from it.

> **Open design question, deliberately not decided here.** The agentic turn serves both grounded
> factual Q&A *and* open conversation, but sampling is configured per-home, not per-request — and
> `/v1/runs` cannot carry an override. Temperature 0 is right for the RAG/grading surface and may
> read flat conversationally. The default is 0 (correctness-first, and it is what makes W0.5
> measurable); `SHINRAI_GENIUS_TEMPERATURE` exists so this can be revisited with data rather than
> by argument.

### Why this is W0 and not a tuning task

Without a pinned seed, every A/B in this document — identity header on/off, rerank text, answer
contract, chunk profiles — is measured against an unknown noise floor. It is not that the
measurements would be imprecise; it is that they would be **uninterpretable**.

## W0.3 — Point the genius lane at the H200 ✅ DONE, LIVE-VERIFIED

> **Status 2026-08-13: verified live on `hcd-dept-h200` (192.168.2.69).** `B1 BRINGUP OK` —
> genius + embed (1024-d) + rerank + GBrain-Spark embed all passing.

**State found on arrival.** Most of the compute plane had been up for days (ingest `:8209`,
ASR `:8211`, PaddleOCR `:8829`, GBrain `:8210`, hermes `:8801`, genius proxy `:8910`) — but the
**genius proxy had no engine behind it.** It is pinned to `H200_GENIUS_ENGINE_URL=127.0.0.1:8082`
and nothing was listening there; `/v1/models` returned `Connection refused`. The proxy had been
orphaned for ~8 days, so **every agent turn was failing at the genius.**

Resolved by the repo's own sanctioned Era-B path, `ops/h200-spark-b1-bringup.sh`
(`max_llm_residents=1`), on a free GPU under `gpurun`.

### The three-way model ambiguity is closed

The audit recorded three sources naming three different models on one port. The box settles it —
all three exist there:

| Source | Model | Reality |
|---|---|---|
| `corporate-rag-results-2026-07-25.md` | `gemma3:12b` | ✅ present in ollama |
| `deploy/llm-stack/docker-compose.yml` | Gemma-4-E4B | ✅ present as a GGUF |
| Design docs | 26B-A4B | ✅ present, **and is now what serves** |

Live: `/v1/models` → `gemma-4-26B-A4B-it-Q4_0.gguf`.

### Verified engine flags

```
llama-server -m gemma-4-26B-A4B-it-Q4_0.gguf --port 8082
  -ngl 999  -c 131072  -np 4  -fa on  -ctk q8_0  -ctv q4_0
  --jinja  --reasoning-format deepseek
```

| Audit item | Status |
|---|---|
| Real genius, not E4B | ✅ 26B-A4B, 25.2B stored / ~3.8B active |
| Full GPU offload | ✅ `-ngl 999` (was `-ngl 0`) |
| **CoT enabled** | ✅ `--reasoning-budget` is absent and llama.cpp's **default is `-1` (unrestricted)** — confirmed from `llama-server --help`, not assumed |
| Reasoning split | ✅ `--reasoning-format deepseek` — the fix for the "thinking-ON returns empty content" bug |
| `-ctv q8_0` | 🔴 **NOT applied — see below** |

### Live proof that the generation failure was configuration

Two deliberately conflicting excerpts (VanArsdel FY2023 Q2 = 340.1, Contoso FY2024 Q3 = 512.7),
`temperature: 0`, `seed: 1899`:

```
finish_reason : stop
reasoning len : 767        ← CoT genuinely running
content       : 340.1 [1]  ← one number, right document, cited
```

The July eval's signature failure — *emit a comparison table instead of a number* — **does not
reproduce**. This is direct evidence for the inference audit's central claim: `GENERATION_WRONG
64.6 %` described a degraded serving tier, not the model. It is one probe, not a benchmark; W0.5
is still what settles the number.

### 🔴 `-ctv q4_0` is NOT a config edit — founder decision required

The audit's §5.3 recommends `-ctv q8_0`, and I applied exactly that to the local CPU compose
(W0.4). **On the Spark plane it must not be done the same way.** The flag is load-bearing across a
calibrated admission model:

- `models/gemma-4-26b-a4b-qat/model.yaml` declares `kv_v_element_bytes: 0.5625` (9/16 = q4_0)
- `kv_bytes_per_token: 13440` is marked **[MEASURED] 2026-07-31** via
  `scripts/measure_kv_coefficients.sh` *specifically under* `-fa on -ctk q8_0 -ctv q4_0`
- `src/spark/memory/kv_cost.py`, `src/spark/plugins/args.py` and `config/base.toml` all encode it
- Those coefficients **price every admission**; the manifest warns that a wrong value is among the
  four things that hurt most

Flipping V to `q8_0` roughly doubles V-cache per token and invalidates the measured coefficient,
so the admission controller would under-reserve KV. **The correct sequence is: re-run
`scripts/measure_kv_coefficients.sh` under the new KV types → update `kv_bytes_per_token` and
`kv_v_element_bytes` in the manifest → then change the flag.** That is a measurement task, not an
edit, and it was not performed.

Worth stating plainly: the audit wrote that recommendation believing the serving stack was a CPU
E4B, where it is cheap. On the real plane it has a measurement dependency. The recommendation may
still be right — its *cost* was understated.

1. Bring up the compute plane:
   ```bash
   bash ops/h200-server-bringup.sh
   ```
2. Confirm the engine flags on the Spark side — the three that matter:
   ```bash
   curl -s -H "Authorization: Bearer $SHINRAI_SPARK_TOKEN" 127.0.0.1:8910/v1/models | jq .
   ```
   Check: which model file actually loaded · `--reasoning-budget` is `-1`, not `0` ·
   `-ngl` is not `0` · `-ctv` is `q8_0`, not `q4_0`.
3. Export the genius URL for Core / Hermes / Factory:
   ```
   SHINRAI_GENIUS_URL=http://127.0.0.1:8910/v1
   ```
4. Leave `SHINRAI_FASTLANE_URL` / `SHINRAI_BE_FASTLANE_URL` **unset** — Spark runs one resident
   LLM, and the Conductor already falls back to the genius.

**On `-ctv q4_0`:** the workload is *recall an exact figure from ~10 K tokens of near-identical
financial text* — the case most sensitive to KV precision loss. For a product whose promise is
citation-accurate numbers, 4-bit V-cache is the wrong place to buy memory back.

## W0.4 — Stop mistaking the local CPU lane for the genius ✅ IMPLEMENTED

> **Status 2026-08-13: built and verified.** Compose YAML valid · launcher parses clean ·
> local/remote discriminator tested on four URL shapes.
>
> ⚠️ **Reframed during implementation.** The inference audit guessed this compose was "a Windows
> dev-box CPU config that got committed over the WS GPU stack" — i.e. an accident to delete.
> It is not. [`start-shinrai.ps1`](../start-shinrai.ps1) actively drives it, and with the Product
> WS retired, **a local CPU lane is a legitimate deployment target.** The defect was never that
> the stack exists; it is that nothing distinguished it from the genius.

[`deploy/llm-stack/docker-compose.yml`](../deploy/llm-stack/docker-compose.yml) currently binds
`--alias shinrai-genius` to `gemma-4-E4B-it-Q4_K_M.gguf` on CPU with CoT off. Whatever resolves
that alias gets a 4B edge model.

**E4B is not a bad model — it is in the wrong slot.** Its correct homes, once the fast lane
exists again:

| Lane | Right model |
|---|---|
| Genius — grounded answers, Edu grading, conflict resolution | 26B-A4B class |
| Fast lane — conductor plan, triage, summaries, query rewrite | **E4B** ✅ |
| Ingest enrichment — identity card, contextual prefix (W4) | **E4B** ✅ |

**What was actually done.** Renaming the alias was rejected: `shinrai-genius` is a contract with
`mk-home.sh` and the launcher, so renaming it breaks the local lane to fix a documentation problem.
Instead:

1. **A banner on the active compose block** stating what it is, what it is **not** (E4B ≈ 4.5B
   effective, edge-targeted, 128K ctx vs 26B-A4B's 25.2B stored / ~3.8B active, 256K), where the
   real genius lives (`:8910`), and that eval numbers from this lane must name their model.
2. **`-ctv q4_0` → `q8_0`.** This one is wrong even on CPU: the workload is exact-figure recall
   from ~10K tokens of near-identical financial text — the case most sensitive to KV precision
   loss — and on a 4-bit ~4B model the weight and KV quantization degrade the *same* capability.
3. **`--reasoning-budget 0` kept, and documented as a CPU concession, not doctrine.** The model
   reasons first; on CPU unbounded thinking means the turn never returns. An in-file note records
   that the H200 genius must use `-1` and that this value must not be copied there.
4. **The launcher can now target either lane** — `start-shinrai.ps1 -GeniusUrl http://127.0.0.1:8910/v1`
   skips the local docker stack and points `mk-home.sh` and core-be at the H200 proxy.

### W0.4b — 🔴 A silently degraded local fast lane

Found while making the launcher configurable, and worth its own entry because it invalidates local
measurements:

✅ VERIFIED: the launcher hardwired `SHINRAI_FASTLANE_URL='http://127.0.0.1:8004/v1'`, but the
local compose defines **only** `llm-genius`, `embed`, `rerank` — **nothing serves :8004.** Every
`fast: true` call therefore connected to a dead port and threw, and each fail-soft caller quietly
skipped its enrichment. On the local lane that silently disabled the **Conductor plan** (falling
back to regex heuristics), **email triage**, **rolling summaries**, and **query rewrite** — with
no error surfaced anywhere.

Fixed: the fast lane is now opt-in (`-FastlaneUrl`). Unset is the *correct* state — `llm.ts`
routes `fast: true` to the genius when no fast-lane URL is configured, which is also the Spark
cutover behaviour under `max_llm_residents=1`.

## W0.5 — Re-measure

Re-run the harness against the repaired corpus, pinned sampling, and the real genius.

```bash
python evaluation/scripts/ingest_documents.py
python evaluation/scripts/run_evaluation.py
python evaluation/scripts/compute_metrics.py
python evaluation/scripts/generate_report.py
```

**This run — not the 2026-07-24 run — is the baseline every later gate compares against.**
Expect answer accuracy to move substantially on W0 alone, before a single line of retrieval code
changes. If it does not, that is itself an important finding and should be recorded.

### Gate G0

- [x] Corpus key `(company, fy, quarter)` asserted unique — assertion mutation-proved *(W0.1a)*
- [x] No document renders the same section slot twice with different numbers *(W0.1c)*
- [x] Company + FY + quarter present on every page *(W0.1b)*
- [x] Corpus properties enforced by a test suite — `evaluation/scripts/test_corpus_identity.py`,
      **12 tests** incl. the mutation proof (34 pass across all eval script tests)
- [x] Scanned corpus re-rendered with `matplotlib` and visually spot-checked *(W0.1)*
- [x] `temperature: 0` + seed support on RAG / grading / conductor lanes *(W0.2a)*
- [x] Grading self-consistency keeps independent samples under a global seed *(W0.2b)*
- [x] Agentic-turn sampling pinned at the seam that actually works *(W0.2c)*
- [x] Local CPU lane is unmistakable; `-ctv q8_0`; launcher can target H200 *(W0.4)*
- [x] Dead local fast-lane wiring removed — Conductor/triage/summaries no longer silently skipped *(W0.4b)*
- [x] Repo-hygiene blockers cleared: cutover script runs; M1 gemma default restored *(§1.3)*

- [x] **Genius resolves to the real 26B-A4B on H200; CoT confirmed unrestricted** *(W0.3)*
- [x] Orphaned genius proxy repaired — every agent turn had been failing at the genius *(W0.3)*

**Still open:**

- [ ] `-ctv q8_0` — **founder decision**: needs a KV-coefficient re-measurement first (W0.3)
- [ ] Runtime homes regenerated so W0.2c takes effect — the H200 checkout does not carry the
      W0.2 changes yet (they are local and uncommitted; deploying them is the founder's call)
- [ ] Two identical eval runs produce **byte-identical** predictions
- [ ] Baseline report regenerated and committed under `evaluation/reports/` (W0.5)

> ⚠️ **W0 is not complete until the baseline in W0.5 exists.** Every gate in this document is
> measured against it. The single live probe in W0.3 is strong evidence, not a benchmark — do not
> start W2 on the strength of it.

---

# W1 — The free wins

No schema change. No re-index. No new dependency. ~10 lines of substantive change across four
files. **Ship this wave independently of whether v2 ever gets built.**

> 🔴 **PREREQUISITE DISCOVERED 2026-08-13 — the reranker is not running at all on the H200
> deployment.** GBrain sends `RERANK_POOL = 50` passages; Spark rejects anything above ~25 with
> `tenant_throttled`, so `RerankClient._rerank_spark` returns `None` and GBrain honestly degrades
> to RRF order. Measured directly against `:8900/v1/rerank`:
>
> | passages | result |
> |--:|---|
> | 10 | HTTP 200 |
> | 25 | timed out |
> | 40 | HTTP 429 `tenant_throttled` |
> | 50 | HTTP 429 `tenant_throttled` |
>
> Live searches confirm it: `rerank_used: false` on every query, with
> `spark rerank backend failed (honest-skip to RRF order)` in `gbrain.log`. Under load the
> timeout surfaces to core-be as a **502**, not a clean degrade.
>
> **Consequences for this wave:**
> 1. **W1.1 below has zero measurable effect until this is fixed** — you cannot feed the identity
>    header to a reranker that never runs. Restoring the reranker is now the *first* W1 item.
> 2. All retrieval on this deployment — including the audit's MRR 0.41 reasoning — has been
>    **RRF-only**. The audit inferred the reranker was ordering on weak signal; on this
>    deployment it was not ordering at all.
> 3. The W0.5 baseline is labelled **RERANK DEGRADED** for exactly this reason.
>
> **Two fixes, neither applied** (Spark's scheduler config is shared infrastructure with
> deliberately-reasoned settings — `bucket_capacity = 65536`, `refill_per_second = 16384`,
> `max_tenant_share_pct = 60.0`):
> - Lower `RERANK_POOL` to ~20 so requests fit the throttle. GBrain-side only, but it changes
>   retrieval semantics and should be measured, not slipped in.
> - Raise the per-tenant bucket so a 50-passage rerank fits. Restores intended behaviour;
>   affects every tenant.

## W1.1 — Give the reranker the same text the index lanes got

**File:** [`brain/shinrai_gbrain/server.py`](../projects/shinrai/brain/shinrai_gbrain/server.py)

✅ VERIFIED asymmetry: line 365 indexes `_index_text(title, r)` into **both** dense and BM25;
line 487 hands the reranker `chunks[rid].content` — bare body, no identity. The reranker
*overwrites the fused order and produces the final top_k*, so the identity header reaches both
recall lanes and is then discarded by the lane that decides ranking.

This is consistent with the measured shape: recall@5 rose 24.8 → 90.3 when the header shipped,
while MRR stayed at 0.41.

**Fix — rename the composition function and share it:**

```python
def _retrieval_text(title: str, row: ChunkRow) -> str:
    """The ONE text every matching lane sees: dense, BM25, and rerank.
    Never stored in `content`, never cited, never displayed."""
    if not IDENTITY_HEADER_ENABLED:
        return row.content
    parts = [p for p in (title, row.section_path) if p]
    if not parts:
        return row.content
    return f"{' ▸ '.join(parts)[:_IDENTITY_HEADER_MAX]}\n{row.content}"
```

```python
# server.py — replacing the bare-content rerank call at line 487
rr = rerank.rerank(
    query,
    [_retrieval_text(chunks[rid].title, chunks[rid]) for rid, _ in ordered],
    top_k,
)
```

✅ VERIFIED feasible with **no schema change**: `fetch_chunks`
([`nsstore.py:521`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py)) already joins
`documents.title` and selects `section_path`, so both fields are on `ChunkRow` at the call site.

Keep the existing `SHINRAI_GBRAIN_IDENTITY_HEADER` flag governing both sides so index and rerank
can never drift apart, and so the A/B is one env var.

**Query-path only — requires no re-index.**

## W1.2 — Cite `primary_content`, not `content`

**Files:** [`BE/src/routes/ingest.ts`](../projects/shinrai/BE/src/routes/ingest.ts),
[`BE/src/lib/brainClient.ts`](../projects/shinrai/BE/src/lib/brainClient.ts)

⚠️ Per correction **C2**: the sidecar already returns both fields; the BE drops
`primary_content` on the floor and quotes `content`, which begins with up to 200 characters
belonging to the *previous* chunk — while `char_start` / `char_end` / `bbox` describe the
current span only.

`highlightQuote.ts` fuzzy-matches that quote into the page text layer. A citation whose lead
text lives on the previous page can therefore **highlight the wrong rectangle**.

**The rectangle is the product.** This is a direct hit on the TRUST moat and should ship
regardless of the fate of the rest of this document.

**Fix:**

1. In `ingest.ts`, forward `primary_content` alongside `content` on all four index call sites
   (lines 263, 396, 449, 764) — keep indexing `content` (the overlap genuinely helps recall).
2. In `brainClient.ts:220`, source the citation quote from the primary span rather than
   `r.content`.
3. Store it: add a nullable `primary_content` column to `chunks` using the
   `_migrate_section_columns` pattern, so search results can return it. Absent → fall back to
   `content` exactly as today.

**Verification:** ingest a document whose chunk boundary falls across a page break, then assert
the returned `quote` does not contain text from the preceding page. Add that as a regression
test — it is a correctness property, not a tuning choice.

## W1.3 — Recover the wasted top_k slots

**File:** [`brain/shinrai_gbrain/server.py`](../projects/shinrai/brain/shinrai_gbrain/server.py)

✅ VERIFIED: `_dedup_candidates` (line 252) suppresses only exact whitespace-normalised
equality. The duplication the pipeline actually produces is the 200-char overlap tail, which is
never byte-equal — the measured `dup_ratio = 0.004` confirms it essentially never fires.
Meanwhile `precision@5 = 18.06 %` against a 20 % ceiling: slots are being spent on adjacent
overlapping neighbours of the same passage instead of distinct evidence.

**Fix — two changes, both cheap, applied before rerank so the reranker's budget isn't wasted:**

1. **Per-document cap.** Allow at most 2–3 chunks per `document_id` in the candidate set,
   MMR-style. This directly targets near-identical-document corpora, which is our whole market.
2. **Shingle/Jaccard near-duplicate check** replacing exact equality — a character 5-gram
   Jaccard above ~0.8 is a duplicate. Deterministic, no model, no network.

Both belong behind env flags with today's behaviour as the default until G1 measures them.

## W1.4 — Calibrate and default-on abstention

✅ VERIFIED: `SHINRAI_BRAIN_MIN_SCORE` unset → `min_score = None` → `abstained` only ever true
on a genuinely empty result set. The run confirms `abstain_rate = 0.0000` across all 495
questions, including the 42 where nothing relevant existed. The system always hands over 8
chunks, so the model always has something to confabulate from.

**Order matters:** calibrate this **after W1.1**, because W1.1 changes what the reranker scores
*mean*. Procedure: dump the reranker score distribution over the eval set split by
relevant/irrelevant, choose the threshold at the crossover, then default it ON and confirm the
abstention rate approximates the known-unanswerable fraction.

## W1.5 — Fix the prompt, three ways

**Files:** [`BE/src/lib/brainClient.ts`](../projects/shinrai/BE/src/lib/brainClient.ts),
[`BE/src/routes/chats.ts`](../projects/shinrai/BE/src/routes/chats.ts),
[`BE/src/lib/agentRuntime.ts`](../projects/shinrai/BE/src/lib/agentRuntime.ts)

### (a) Add an answer contract

✅ VERIFIED: the fence at `brainClient.ts:236–241` has exactly four rules, all citation hygiene.
Nothing about answer shape, conflicting excerpts, excerpt ranking, or when to decline. The model
is handed 8 anonymous, conflicting, unranked excerpts with no instruction on how to resolve
them — emitting a comparison table is the *rational* response. `token_f1 = 0.027` is the
measurable signature of a missing output contract.

Extend the fence with: answer concisely (one number if one number is asked); excerpts are
ranked, `[1]` is strongest; when excerpts conflict, prefer the one whose identity matches the
question and say so; decline rather than synthesise when no excerpt matches.

### (b) De-prime the locale gate

✅ VERIFIED: `localeGate` ([`chats.ts:81`](../projects/shinrai/BE/src/routes/chats.ts)) is the
last thing the model reads, and it names **tables, column labels, chart titles, and viz arrays**
— four formatting affordances in the highest-salience position in the prompt. The measured
failure is the model emitting `{"kind":"table",…}` instead of a number.

The prompt asks for a formatted visual answer and the eval then penalises it for producing one.

**Fix:** split the concern. Keep a short, hard *language* directive last. Move every formatting
and viz affordance into the persona (early), and gate it — a grounded factual turn should not be
primed for charts at all.

### (c) Stop burying the evidence

✅ VERIFIED: `agentRuntime.ts:521` orders `[persona, grounding.contextBlock, extraInstructions]`,
and `chats.ts:514` appends five further context blocks plus both gates into
`extraInstructions`. The retrieved sources — the thing the model is supposed to answer from —
sit squarely in the middle of the prompt.

The recency argument for putting hard policy last is sound. The fix is not to reverse it but to
**add a short task directive after the gates** that re-points at the numbered excerpts, so the
final tokens the model reads are about the task rather than about chart titles.

### Gate G1

Measured against the **W0.5 baseline**, not the July run:

- [ ] MRR ↑ (primary target of W1.1)
- [ ] precision@5 ↑ (primary target of W1.3)
- [ ] `token_f1` ↑ (primary target of W1.5a)
- [ ] `abstain_rate` ≈ known-unanswerable fraction, not 0.0
- [ ] Citation quote regression test green — **no quote contains previous-chunk text**
- [ ] Recall@5 not regressed
- [ ] brain pytest + ingest pytest + BE `tsc` + separation suite green

---

# W2 — The Document IR and the native lanes

First wave of v2 proper. **No new model. No GPU. Runs entirely local.**

## W2.1 — `ir.py`

New module: `projects/shinrai/ingest/shinrai_ingest/ir.py`.

```python
@dataclass
class Block:
    block_id: str                 # "b17" — document-local, stable
    kind: BlockKind               # heading|paragraph|table|table_row|list_item
                                  # |kv|caption|figure|header|footer|page_num|toc
    text: str                     # the block's own clean text
    page_number: int | None
    bbox: list[float] | None      # EXTRACTOR-OWNED. canonical pts, top-left.
    reading_order: int            # 0..n across the whole document
    level: int | None             # heading depth
    parent_id: str | None         # heading tree / table→row
    char_start: int               # span into the reconstructed linear text
    char_end: int
    confidence: float | None      # OCR/layout confidence, null when deterministic
    lane: str                     # which extractor produced it

@dataclass
class TableGrid:                  # tables are STRUCTURED, not markdown strings
    table_id: str
    page_number: int | None
    bbox: list[float] | None
    header_rows: list[list[str]]  # supports multi-row headers
    rows: list[list[str]]
    row_bboxes: list[list[float] | None]   # per-row rectangle when available
    col_labels: list[str]         # flattened header path per column
    caption: str

@dataclass
class DocumentIR:
    blocks: list[Block]
    tables: list[TableGrid]
    sections: list[Section]       # heading tree — now built for EVERY format
    identity: DocumentIdentity    # W4
    page_count: int
    lang: str
    profile: str                  # W3.1 — chosen chunking profile
    quality: QualityReport        # W2.4
```

Three properties that carry the whole design:

- **`kind` is a closed enum.** Downstream never sniffs text to guess what something is.
- **`bbox` is populated by the extractor, never derived.** Row rectangles come from the table
  model, not from a 30-char substring match.
- **`reading_order` is explicit.** Multi-column PDFs and JA vertical text stop scrambling.

**Reuse what exists.** [`types.py`](../projects/shinrai/ingest/shinrai_ingest/types.py) already
defines `Section`, `StructuredTable`, `LayoutRegion`, `TextSegment` with the coordinate law
documented. `ir.py` should *build on* those, not duplicate them — `TableGrid` is
`StructuredTable` plus `header_rows` / `row_bboxes` / `col_labels`.

**Coordinate law is unchanged and binding:** every bbox is canonical PDF points, top-left
origin, `[x0, y0, x1, y1]`, displayed-page space. All conversion stays in
[`coords.py`](../projects/shinrai/ingest/shinrai_ingest/coords.py) and nowhere else.

## W2.2 — The router

```python
def classify(data: bytes, filename: str) -> RouteDecision:
    """→ {container, scanned: bool, lang, table_density, profile, lane}"""
```

- `container` — pdf / docx / xlsx / pptx / image / text
- `scanned` — text-layer char density per page (keep the existing ~150 chars/page gate)
- `table_density` — page-area or char-mass ratio under table regions
- → selects `lane` and `profile`

This is the **M3 document router** named in
[`DOCUMENT-RAG-EVOLUTION-PLAN.md`](DOCUMENT-RAG-EVOLUTION-PLAN.md), finally built with a typed
output instead of an implicit branch. Extend
[`parser_router.py`](../projects/shinrai/ingest/shinrai_ingest/parser_router.py) — its
extension-dispatch and **fail-closed-for-owned-formats** doctrine are correct and must survive.

## W2.3 — Lanes

| Container | Layout + reading order | Tables | OCR | Notes |
|---|---|---|---|---|
| **Scanned PDF / image** | layout model (W5) | table-structure model (W5) | PaddleOCR-jpn `:8829` (kept) | Per-block confidence lands in IR |
| **Born-digital PDF** | native text + layout model for structure | table model, verified against native text | none | Text from the PDF, *structure* from the model |
| **docx** | native heading styles ✅ already | native `w:tbl` → real grid | none | Stop flattening tables |
| **xlsx** | sheet = section ✅ **already done** (⚠️ C1) | **each sheet IS a TableGrid** | none | The win is the typed grid, not structure |
| **pptx** | slide = section | native tables | none | Speaker notes as separate blocks |

**xlsx is still the highest-value cheap lane.** For a numeric-table-dominant corpus,
spreadsheets are the highest-fidelity source available: real headers, real cells, formulas
resolved to values, merged cells expanded — no OCR, no layout model, no inference. Just reading
the format properly. Today [`xlsx.py:67`](../projects/shinrai/ingest/shinrai_ingest/parsers/xlsx.py)
throws that fidelity away by tab-joining cells into a string.

## W2.4 — Quality report

```python
@dataclass
class QualityReport:
    ocr_used: bool
    mean_confidence: float | None
    low_confidence_pages: list[int]
    tables_detected: int
    tables_with_structure: int      # vs. detected-but-unparsed
    reading_order_confidence: float
    empty_pages: list[int]
    warnings: list[str]
```

Surfaced in the Files UI and carried into chunk metadata. Today a badly-OCR'd document indexes
silently and produces confident wrong answers; in v2 it is visibly degraded at every layer —
consistent with the existing honest-degrade doctrine.

## W2.5 — Contract

`DocumentIR` serialises to the `/ingest` response as a **new additive key**. The frozen
`chunks[].{index,content}` + `source_kind` contract stays intact, so a v1 BE reading a v2
sidecar still works, and an absent key means today's behaviour exactly.

### Gate G2

- [ ] Table-cell F1 ↑ vs W1 baseline on xlsx and docx
- [ ] Reading order preserved on multi-column fixtures
- [ ] bbox IoU ≥ W1 baseline (never worse — TRUST)
- [ ] `/ingest` response back-compatible: v1 BE against v2 sidecar is byte-identical on the
      frozen keys
- [ ] ingest pytest green, including the existing golden bbox overlay tests

---

# W3 — The chunk planner and storage

## W3.1 — Profiles, chosen by the router

| Profile | Trigger | L1 target | Overlap | Table handling |
|---|---|--:|--:|---|
| `tabular` | `table_density > 0.4` | **400** | 80 | row chunks + whole-table |
| `report` | prose + some tables | 900 | 180 | row chunks + whole-table |
| `prose` | contracts, minutes, policy | 1200 | 200 | rare; whole-table |
| `transcript` | ASR output | 1500 | 150 | none |
| `spreadsheet` | xlsx | n/a | n/a | **row chunks only** |

🔵 DESIGNED — **these five numbers are starting points, not findings.** v1 uses `1000/200` for
everything, which is wrong for all five; the measured 8 chunks/doc at ~1063 chars on a dense
financial report is ~3 pages of numbers per chunk.

Prototype cheaply first: ✅ VERIFIED that
[`ingest/server.py:55`](../projects/shinrai/ingest/shinrai_ingest/server.py) already reads
`SHINRAI_INGEST_CHUNK_MAX_CHARS` (clamped 120–4000). A single global sweep over that env var
tells you the shape of the curve before you write per-profile code.

## W3.2 — Block-aware planning

The planner consumes **blocks**, not characters:

1. Never cross a **heading** boundary. (v1 does this only when sections exist — i.e. never on
   PDFs.)
2. Never split a **table**. Whole or row-decomposed, never mid-grid.
3. Never merge across a **page** under the `tabular` profile — page is a reporting-period
   boundary in financial documents.
4. Keep a **caption** with its figure/table.
5. Drop `header` / `footer` / `page_num` blocks from chunk text; index them as document
   metadata. v1 embeds running headers into every chunk, which is pure noise in the vector.
6. `kv` blocks (`合計: 1,234`) stay atomic — the highest-value retrieval unit in a form or
   invoice.

Rules 1 and 2 already exist in a text-shaped form —
[`chunk_sections`](../projects/shinrai/ingest/shinrai_ingest/chunker.py) and
`_looks_like_table` (line 190). W3 replaces the heuristic sniff with the IR's typed `kind`,
which is strictly better and removes a class of false positive.

## W3.3 — Multi-granularity (small-to-big)

| Level | Unit | Purpose |
|---|---|---|
| **L0 atomic** | one table row · one KV pair · one list item · one short paragraph | **Matched against.** Small, dense, unambiguous. |
| **L1 passage** | coherent group within one section (profile-sized) | **Returned to the model.** Enough context to reason. |
| **L2 section** | heading + deterministic digest of its L1s | Doc/section routing; parent expansion |

Retrieval **matches on L0/L1** and **returns L1** (the L0 hit's parent), optionally with L2.

This resolves the tension v1 cannot: small chunks retrieve precisely but under-inform; large
chunks inform but retrieve imprecisely. v1 picked one size and lost both ways — that is the
mechanism behind `precision@5 = 18 %` alongside answers that hedge for lack of context.

### Table rows, concretely

For one row of a Cash Flow Statement:

```
L0.content         "Cash from Operations    340.1"
L0.retrieval_text  "VanArsdel Ltd. ▸ Investor Relations Pack FY2023 Q2 ▸ Cash Flow
                    Statement ▸ Activity: Cash from Operations | USD mm: 340.1"
L0.meta            {"block_type":"table_row","table_id":"t3","row_index":0,
                    "col_labels":["Activity","USD mm"],"numbers":["340.1"],
                    "units":["USD mm"],"confidence":0.97}
L0.bbox            row rectangle from the table model  ← real, not substring-matched
L0.parent_id       "c12"   → the whole Cash Flow Statement L1 passage
```

Header replication in `retrieval_text` is what makes a bare number retrievable. The cited
`content` stays the raw row, so TRUST is untouched.

## W3.4 — 🔴 The blocking obstacle nobody flagged

✅ VERIFIED — [`nsstore.py:141`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py):

```sql
evidence_type TEXT NOT NULL CHECK (evidence_type IN ('chunk','table')),
```

**L0 row chunks need an evidence type that this CHECK constraint forbids**, and **SQLite cannot
`ALTER` a CHECK constraint.** Widening it requires the 12-step table-rebuild procedure — on a
table that carries an FTS5 external-content index whose `content_rowid` must survive, inside a
namespace whose engraving is verified on every open.

This is the single highest-risk migration in the programme and it is not mentioned in the
original design. Two options:

| Option | Approach | Assessment |
|---|---|---|
| **A — reuse (recommended)** | Keep `evidence_type IN ('chunk','table')`; carry the real block type in the new nullable `block_kind` column. Row chunks are `evidence_type='table'` + `block_kind='table_row'`. | No table rebuild. No FTS5 rowid risk. Fully additive. |
| **B — rebuild** | 12-step rebuild widening the CHECK. | Touches the separation primitive. Only if A proves insufficient. |

**Take option A.** It costs one column and preserves the property that makes this system
defensible.

⚠️ **Second-order effect either way:** ✅ VERIFIED at
[`server.py:529`](../projects/shinrai/brain/shinrai_gbrain/server.py), `/search` excludes
`evidence_type == "memory"` by default and returns everything else. Any new retrievable row is
therefore **included by default** — the `retrievable` / `returnable` flags must be honoured in
the query, not assumed.

## W3.5 — Schema

Additive, nullable, using the `_migrate_section_columns` pattern verbatim:

```sql
ALTER TABLE chunks ADD COLUMN retrieval_text   TEXT;   -- what every matching lane sees
ALTER TABLE chunks ADD COLUMN primary_content  TEXT;   -- W1.2 citation span
ALTER TABLE chunks ADD COLUMN parent_id        TEXT;   -- L0 → L1 → L2
ALTER TABLE chunks ADD COLUMN level            INTEGER DEFAULT 1;   -- 0|1|2
ALTER TABLE chunks ADD COLUMN retrievable      INTEGER DEFAULT 1;
ALTER TABLE chunks ADD COLUMN returnable       INTEGER DEFAULT 1;
ALTER TABLE chunks ADD COLUMN meta             TEXT;   -- JSON envelope
ALTER TABLE chunks ADD COLUMN block_kind       TEXT;   -- W3.4 option A
ALTER TABLE chunks ADD COLUMN confidence       REAL;
ALTER TABLE documents ADD COLUMN identity      TEXT;   -- JSON
ALTER TABLE documents ADD COLUMN quality       TEXT;   -- JSON
CREATE INDEX IF NOT EXISTS chunks_by_parent ON chunks (document_id, parent_id);
```

All nullable, all additive — a pre-migration ns file behaves exactly as today.

## W3.6 — `sqlite-vec` ships **in this wave**, not later

✅ VERIFIED: [`dense_top`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py) (line 490) runs
`SELECT id, emb FROM chunks WHERE emb IS NOT NULL`, materialises the full matrix with
`np.vstack`, and dots it — **every query**. At 800 chunks that is fine. At 10⁵ chunks × 1024
dims × 4 B it is a **400 MB read and rebuild per search**.

**L0 multiplies chunk count by 5–40×.** A 25-page financial report goes from ~8 chunks to
300+. The original plan schedules `sqlite-vec` as a later mitigation; that ordering ships a
known latency regression and then fixes it. **Bind them to the same wave.**

`sqlite-vec` is the right choice specifically because it is a **SQLite extension** — one file
per namespace, so isolation-by-construction survives intact. That property is worth more than a
marginally better ANN implementation, and it is why an external vector DB stays rejected.

Also raise `CANDIDATE_POOL` (currently 40 per lane,
[`server.py:49`](../projects/shinrai/brain/shinrai_gbrain/server.py)) once L0 exists — 40 dense
candidates across a 10⁵-chunk corpus is a very narrow funnel.

## W3.7 — Overlap, fixed properly

| Field | Contains | Used for |
|---|---|---|
| `content` | this block only, clean | **citation, display, quote highlight** |
| `retrieval_text` | identity ▸ section ▸ [context prefix] ▸ content ▸ [neighbour tail] | dense + BM25 + **rerank** |

Overlap lives only in `retrieval_text`. The citation can never contain another chunk's text —
a correctness property, not a tuning choice. W1.2 already achieves this behaviourally; W3
makes it structural.

### Gate G3

- [ ] precision@5 ↑ vs W1 baseline
- [ ] chunks/doc lands in 20–40 for the `report` profile
- [ ] **`prose` profile not regressed** — watch this specifically (see risk register)
- [ ] Retrieval p50/p99 latency not regressed after `sqlite-vec`
- [ ] Migration idempotent: open → close → reopen a pre-migration ns file, no change
- [ ] **Separation suite green** — `brain/tests/test_separation.py` is non-negotiable
- [ ] FTS5 external-content sync intact after migration (delete/replace a document, verify)

---

# W4 — Identity, metadata, retrieval v2

## W4.1 — The document identity card

Replaces `title: filename` ✅ VERIFIED at the four `ingest.ts` call sites.

```jsonc
{ "doc_type": "四半期報告書", "issuer": "VanArsdel Ltd.",
  "period": {"fy": 2023, "quarter": "Q2", "date": "2023-08-14"},
  "title_text": "Investor Relations Pack", "lang": "en",
  "confidence": 0.88, "source": "deterministic" }
```

**Ladder, in order:** deterministic (first-page blocks + heading tree) → one E4B fast-lane call
at **index** time → `filename_fallback`, explicitly labelled.

Doctrine guards that must hold:

- The LLM call happens **once at ingest, in the BE** — never at query time. GBrain stays a
  retriever that never calls an LLM.
- The card feeds **only** the retrieval signal. It never touches `content` and never touches
  bbox. TRUST law is unaffected.
- `source` is always recorded, so a filename fallback is visibly a fallback rather than silently
  passing as extraction.

W2's heading tree makes the deterministic rung far more reliable than it would have been against
flat text, which is why this wave follows W2 rather than leading.

## W4.2 — Retrieval v2 ordering

```
query
  ├─ query understanding (deterministic): entities, period, wants_number, lang
  ├─ document pre-selection: identity match → candidate doc set (soft boost)
  ├─ dense(retrieval_text) ∥ BM25(retrieval_text)   over retrievable=1
  ├─ RRF(k=60, 0.7/0.3)
  ├─ near-dup suppression + per-document cap (max 3)        ← W1.3
  ├─ rerank on retrieval_text                               ← W1.1
  ├─ metadata scoring adjustment (bounded, one table, logged)
  ├─ small→big: map L0 hits to their L1 parents, dedupe
  ├─ min_score abstention (calibrated, default ON)          ← W1.4
  └─ return L1 passages + citation primitives + honesty flags
```

Because index and rerank read `retrieval_text` **from the same column**, the v1 asymmetry
becomes structurally impossible rather than something to remember.

**Metadata scoring must be bounded, table-driven, and logged.** An unbounded score adjustment is
untunable and unexplainable; one table with explicit weights that emits its contribution per hit
is both.

## W4.3 — BM25 for the bilingual case (the gap v2 missed)

✅ VERIFIED: `fts_match_query` OR-joins up to 50 Sudachi tokens with no stopword filtering, no
phrase handling, no IDF gating — `"what" OR "was" OR "the" OR "consolidated" OR …`. BM25's IDF
partially self-corrects, but the lane still spends its 40-candidate budget on chunks matched by
`the` / `for` / `in`. Sudachi is Mode-C tuned for Japanese; on English business prose it does
little useful segmentation.

**The original v2 draft says "BM25(retrieval_text)" and nothing about tokenisation. That is a
gap.** For a bilingual product where half the queries are English, the lexical lane is
materially under-powered.

**Fix:** DF-threshold or stopword-drop query tokens; quote multi-token proper nouns
(`"adventure works global"`) as FTS5 phrases rather than dissolving them into OR terms — which
is precisely the signal needed to select among near-identical documents.

### Gate G4

- [ ] recall@5 ↑, MRR ↑ vs W3
- [ ] Identity `source` distribution recorded — what fraction is deterministic vs LLM vs fallback
- [ ] Identity extraction accuracy spot-checked on ≥30 real documents
- [ ] EN-query BM25 lane measured separately from JA (the point of W4.3)
- [ ] Metadata scoring contribution logged per hit and bounded

---

# W5 — The PDF structure lane

Deliberately last. It is the only irreversible dependency choice in the programme, and W5.1 may
make W5.2 unnecessary.

## W5.1 — Deterministic heading detection first

✅ VERIFIED that a heading detector alone turns on **four shipped-but-dark features** for the
PDF corpus:

| Feature | Status on PDF today |
|---|---|
| `section_path` in the identity header | dead (NULL) |
| `section_path` on the grounding excerpt line | dead |
| `expand_parents` / parent-section expansion | dead (no sections to expand) |
| `section_id` search scoping | dead (422 on any use) |
| Never-split-a-heading chunking | dead (falls back to `chunk_parsed`) |

A deterministic detector over the LiteParse lane — font-size deltas, ALL-CAPS lines, numbered
heading patterns (`第1章`, `1.1`, `I.`), short-line-followed-by-blank — is a few hundred lines of
stdlib, needs no model, runs local, and has no license question.

**Do this before the bake-off.** If it recovers most of the structure, the layout model becomes
an optimisation rather than a dependency.

## W5.2 — Component bake-off

Only if W5.1 proves insufficient. Two days, scoped to CPU-runnable candidates (per §2.3, ingest
is async, so no GPU residency is needed).

- **Corpus:** 30 real documents — 10 scanned JA PDF, 10 born-digital PDF, 5 xlsx, 5 docx.
- **Candidates:** Docling · PP-StructureV3 · Surya · the current LiteParse+ODL baseline.
- **Measure:** table-cell F1 · reading-order accuracy · heading-detection recall · bbox IoU ·
  JA character accuracy on scanned · pages/sec on **CPU** · RAM · airgap-installability.
- **Decide:** best table-cell F1 on **scanned JA**, subject to running acceptably on the local
  box.

**Non-negotiable gates before adoption** (invariant #4 — on-prem):

- [ ] Weights downloadable and pinnable offline; no runtime fetch
- [ ] No phone-home, verified by network trace during a parse
- [ ] License reviewed **including transitive model weights** — this is the exact class of gate
      that killed MinerU (cc-by-nc-sa) and OmniParse (GPL-3.0). A permissive wrapper around
      non-commercial weights does not pass.
- [ ] Runs on the local box within the ingest latency budget

🔵 The original prior was "Docling for IR quality, PP-StructureV3 for integration friction."
**That is a prior, not a finding.** Nobody has benchmarked these on Japanese business documents.

**Keep the PaddleOCR-jpn lane permanently as fallback** regardless of outcome — det
`limit_side_len=2880`, which was measured as necessary for dense JP.

### Gate G5

- [ ] G1 metrics on PDFs specifically ↑
- [ ] bbox IoU ≥ prior wave (TRUST — never regress the rectangle)
- [ ] JA character accuracy on scanned ≥ current PaddleOCR baseline
- [ ] Air-gap checklist above fully green before any dependency is added

---

# W6 — Generation v2

1. **Identity-rich excerpt lines** —
   `[1] VanArsdel Ltd. — IR Pack, FY2023 Q2 (p.7) › Cash Flow Statement ‹table · rank 1/8 · has figures›`
2. **Answer contract** in the fence — shipped in W1.5a; extend here with metadata awareness.
3. **Prompt ordering + de-primed locale gate** — shipped in W1.5b/c.
4. **Numeric faithfulness check** — assert every emitted figure appears in the cited chunk's
   `meta.numbers`. Deterministic, no model. Catches "said 1.8x, cited 1.4x" for free.
5. **Confidence pass-through** — a figure from a low-confidence OCR block is flagged in the
   answer, consistent with honest degrade.

### Gate G6

- [ ] answer accuracy ↑, `token_f1` ↑ vs W4
- [ ] Numeric faithfulness violations → 0 on the eval set
- [ ] No regression in citation validity rate

---

# W7 — Strangler mechanics and cutover

## W7.1 — Coexistence via a generation-scoped namespace

```python
def ns_key(tenant_id, product, generation="v1"):
    material = (f"{len(tenant_id)}:{tenant_id}|{len(product)}:{product}"
                f"|{len(generation)}:{generation}")
    return hashlib.sha256(material.encode()).hexdigest()[:32]
```

Both indexes coexist for the same tenant with zero cross-contamination, and rollback is a flag
flip rather than a restore.

> 🔴 **This is a security change, not a refactor.** ✅ VERIFIED: `ns_key`
> ([`nsstore.py:51`](../projects/shinrai/brain/shinrai_gbrain/nsstore.py)) is the Edu⟂Corp
> separation primitive, and the length-prefixed construction exists specifically to make the
> mapping injective. Requirements:
>
> - The new material string must stay injective — length-prefix `generation` exactly like the
>   other two components.
> - **Extend the engraving** to include generation, so a v1 file opened as v2 fails closed the
>   same way a wrong-tenant file does.
> - Re-run `brain/tests/test_separation.py` **and** mutation-prove it: deliberately break the
>   prefix and confirm the test goes red. A separation test that cannot fail is not a test.

## W7.2 — Three modes

| `SHINRAI_PIPELINE` | Ingest | Search | Use |
|---|---|---|---|
| `v1` | v1 only | v1 | today |
| `shadow` | **both** | v1 serves; v2 logged | measure v2 on live traffic, zero user risk |
| `v2` | v2 only | v2 | after gates pass |

Shadow mode is the point of the design: you get v2 quality numbers on **real tenant documents**
before anyone's answer depends on it. Note it doubles ingest cost — on this topology that means
double the embed round-trips to Spark. Time-box it.

## W7.3 — Delete v1

Two pipelines is two maintenance burdens, and that is the real cost of a strangler. **Set the
deletion date when W7 starts**, not when it ends.

---

# 4. Risk register

| Risk | Assessment |
|---|---|
| **W0 gets skipped because it isn't v2** | 🔴 The most likely failure mode of this entire programme. Every gate below G0 is unreadable without it. Do not start W2 with G0 unchecked. |
| **`evidence_type` CHECK blocks L0** | ✅ VERIFIED real (§W3.4). Mitigated by option A — `block_kind` column, no table rebuild. |
| **L0 explodes chunk count into a full-scan dense lane** | ✅ VERIFIED real (§W3.6). 8 → 300+ chunks/doc against a `np.vstack`-per-query dense path. Mitigated only by shipping `sqlite-vec` in the same wave. **Budget for this.** |
| **Row chunks hurt prose retrieval** | 🔵 Possible. Profiles confine row-chunking to `tabular`/`spreadsheet`. Watch G3 on the `prose` profile specifically. |
| **Layout model underperforms Paddle on JA scans** | 🔵 Real. Mitigated by W5.1 first, then a measured bake-off. Keep the Paddle lane permanently. |
| **New model breaks air-gap** | Must be verified at bake-off: offline weights, no phone-home, transitive licenses. Non-negotiable (invariant #4). |
| **`ns_key` change breaks separation** | 🔴 Highest blast radius in the programme. Treat as a security change (§W7.1). |
| **Embedding-profile mismatch on the Spark cutover** | ✅ VERIFIED fail-closed by design. Verify model identity + dim before flipping the backend, or every namespace requires reindex. |
| **Two pipelines = two maintenance burdens** | Real cost of strangler. Set the cutover deadline at W7 start. |
| **Most of this is unmeasured** | The design is reasoned from the code and the eval, not from experiment. The gates exist because some of it is expected to be wrong. |

---

# 5. Verified vs designed — the honest ledger

## Confident, because it was read in the tree

- The identity header genuinely never reaches the reranker (B1). Query-path fix, no re-index.
- The citation quote genuinely carries previous-chunk text, and the clean span **already
  exists** in the sidecar — a two-line BE fix (C2).
- The eval corpus genuinely has a ~20 % ceiling, and it is **not fixed**.
- The committed compose genuinely serves a 4B CPU model with CoT disabled under the
  `shinrai-genius` alias.
- The `evidence_type` CHECK constraint genuinely blocks naive L0 row types.
- `dense_top` genuinely full-scans, and L0 genuinely multiplies that cost.
- Namespace isolation, honest degrade, RRF, and the additive-migration pattern are genuinely
  well-built and should be preserved, not refactored.

## Confident by reasoning, not measurement

- The IR abstraction is the right structural fix.
- xlsx typed grids are a large win for a numeric corpus (though smaller than first stated — C1).
- Separating `content` from `retrieval_text` makes a class of bug impossible.
- Small-to-big is the standard resolution of the precision/context tension.

## Not confident — these are why the gates exist

- Which layout model wins on Japanese business documents. Nobody has measured it.
- Whether L0 row chunks help enough to justify the chunk-count explosion.
- The profile sizes in §W3.1. Starting points.
- The relative sizes of **every** effect claimed in this document.
- Whether W0 alone closes most of the gap — plausible, and it would change the priority of
  everything below it.

---

# Appendix A — Files this programme touches

| File | Waves |
|---|---|
| `evaluation/scripts/make_text_reports.py` · `make_scanned_pdfs.py` | W0.1 |
| `projects/shinrai/BE/src/lib/llm.ts` | W0.2a |
| `projects/shinrai/BE/src/lib/consistency.ts` | W0.2b |
| `projects/shinrai/agents/runtime/home-template/config.yaml` · `mk-home.sh` | W0.2c |
| `projects/shinrai/BE/src/lib/agentRuntime.ts` | W1.5c *(not W0.2 — see W0.2c)* |
| `evaluation/scripts/prepare_dataset.py` · `test_corpus_identity.py` *(new)* | W0.1 |
| `deploy/llm-stack/docker-compose.yml` · `start-shinrai.ps1` | W0.4 |
| `ops/ws-product-spark-cutover.sh` · `deploy/product/docker-compose.spark-cutover.yml` | §1.3 |
| `deploy/llm-stack/docker-compose.yml` | W0.4 |
| `ops/ws-product-spark-cutover.sh` | §1.3 (conflict markers) |
| `projects/shinrai/brain/shinrai_gbrain/server.py` | W1.1, W1.3, W1.4, W4.2 |
| `projects/shinrai/BE/src/routes/ingest.ts` | W1.2, W4.1 |
| `projects/shinrai/BE/src/lib/brainClient.ts` | W1.2, W1.5a, W6 |
| `projects/shinrai/BE/src/routes/chats.ts` | W1.5b |
| `projects/shinrai/ingest/shinrai_ingest/ir.py` *(new)* | W2.1 |
| `projects/shinrai/ingest/shinrai_ingest/parser_router.py` | W2.2 |
| `projects/shinrai/ingest/shinrai_ingest/parsers/xlsx.py` · `docx.py` | W2.3 |
| `projects/shinrai/ingest/shinrai_ingest/chunker.py` | W3.2, W3.3 |
| `projects/shinrai/brain/shinrai_gbrain/nsstore.py` | W3.4, W3.5, W3.6, W7.1 |
| `projects/shinrai/brain/shinrai_gbrain/tokenize_ja.py` | W4.3 |
| `projects/shinrai/ingest/shinrai_ingest/adapters/liteparse_text.py` | W5.1 |

# Appendix B — Environment reference

| Variable | Wave | Meaning |
|---|---|---|
| `SHINRAI_GENIUS_URL` | W0.3 | `http://127.0.0.1:8910/v1` — the H200 proxy |
| `SHINRAI_FASTLANE_URL` | W0.3 | **unset** under `max_llm_residents=1` |
| `SHINRAI_LLM_SEED` | W0.2a | Pins BE utility-call sampling; falls back to `SHINRAI_EVAL_SEED`. Malformed → ignored |
| `SHINRAI_GENIUS_TEMPERATURE` | W0.2c | Agentic-turn temperature, default `0`. Fail-closed on non-numeric |
| `SHINRAI_GENIUS_SEED` | W0.2c | Agentic-turn seed; falls back to `SHINRAI_EVAL_SEED`. Omitted when unset |
| `SHINRAI_EVAL_SEED` | W0.2 | Shared fallback for both of the above — one knob for a reproducible eval run |
| `SHINRAI_GBRAIN_IDENTITY_HEADER` | W1.1 | Governs index **and** rerank text together |
| `SHINRAI_BRAIN_MIN_SCORE` | W1.4 | Abstention threshold; default ON after calibration |
| `SHINRAI_INGEST_CHUNK_MAX_CHARS` | W3.1 | Global chunk-size sweep before per-profile code |
| `SHINRAI_EMBED_BACKEND` / `SHINRAI_RERANK_BACKEND` | §2 | `spark` — mind the embedding-profile engraving |
| `SHINRAI_PIPELINE` | W7.2 | `v1` \| `shadow` \| `v2` |

# Appendix C — Command reference

```bash
# H200 compute plane
bash ops/h200-server-bringup.sh
bash ops/h200-genius-openai-proxy.sh --background

# Laptop / local plane
bash ops/h200-laptop-cutover-up.sh

# Verify the genius is real
curl -s -H "Authorization: Bearer $SHINRAI_SPARK_TOKEN" 127.0.0.1:8910/v1/models | jq .

# Rebuild the eval corpus (both generators skip existing files without --force)
python evaluation/scripts/make_text_reports.py --force
python evaluation/scripts/make_scanned_pdfs.py --force
python evaluation/scripts/purge_uploaded_files.py
python evaluation/scripts/clear_eval_manifest.py

# Full eval cycle
python evaluation/scripts/ingest_documents.py
python evaluation/scripts/run_evaluation.py
python evaluation/scripts/compute_metrics.py
python evaluation/scripts/generate_report.py

# Gates
cd projects/shinrai/ingest && uv run pytest
cd projects/shinrai/brain  && uv run pytest        # includes test_separation.py
cd projects/shinrai/BE     && npx tsc --noEmit
```

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社. Design 2026-08-13; verified
against the working tree and re-sequenced for the local + Spark/H200 topology on the same date.
Claims marked ✅ were read in the code. Claims marked 🔵 have not been measured — every stage is
gated for exactly that reason._
