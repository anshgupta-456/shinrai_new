# Factory RAG — Architecture Notes (+ full session log)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: 2026-07-13 · Status: **built + locally verified against the H200 `gemma3:12b` + Ollama `bge-m3`**

This document captures **everything done in this working session** — first the EUD
drawing-understanding + CAD pipeline work, then the **Factory RAG** we built on top of
it. It is the running architecture note for the retrieval layer.

---

## Part A — What we did before the RAG (session log)

Context: a new **EUD (Engineering Understanding Document)** stage sits *before* SketchIR
— the model UNDERSTANDS the drawing, emits an EUD, and a deterministic converter turns
that into strict SketchIR → CAD. All of the following was verified this session against
`gemma3:12b` served on an H200 (Ollama, SSH-tunnelled to `127.0.0.1:11500`).

1. **Fixed a real EUD bug.** A VLM `"title_block": null` collapsed the entire EUD into a
   5-field salvage stub (a non-nullable field with only a `default_factory`). Added a
   `@model_validator(mode="before")` that tolerates `null` for any defaulted field.
   Full understanding now survives. (`vision/eud.py`)
2. **Wired EUD into the pipeline**, gated `FACTORY_EUD=1` (default OFF). New
   `extract_sketch_ir_via_eud` returns the same `ValidationResult` as the legacy path.
   (`vision/extract_eud.py`, `vision/factory_pipeline.py`)
3. **Tests:** `vision/tests/test_eud.py` — 10 new, full vision suite **45/45 green**.
4. **CAD generation — real artifacts, end-to-end:** SketchIR → OpenSCAD → **STL + 3D
   preview**; SketchIR → CadQuery → **STEP** (20 KB B-Rep, AP214); SketchIR → **DXF**.
   Built + ran the `render` (:8421) and `compile` (:8422) Docker sidecars.
5. **OCR lane:** built the `ingest` (:8209) + PaddleOCR (:8829) sidecars. Reads clean
   callouts perfectly (`Ø10 · t=15`); on the real `trocr-engineering` Zenodo corpus
   recall is **7/50 = 14%** (reproduces the documented baseline; rotated/noisy crops are
   the known weak spot).
6. **Accuracy harness** (`eval/eud_accuracy.py`): 14-drawing facet scoring — units 100%,
   dims 83%, shape-kind 71%, overall **65.8%** image-only. hole_count/thickness are the
   OCR/number facets; the full pipeline correctly **fail-closes to clarify** rather than
   emit wrong CAD.

Details of Part A live in `docs/EUD-PIPELINE.md` (§6.1 = the full server verification).

---

## Part B — The Factory RAG

### B.1 What it is and why

A **retrieval layer over PAST factory jobs**. Each past job = a drawing's understanding
(part family, material, dimensions, process) plus its **outcome** (the quote/estimate).
For a NEW drawing we retrieve the most similar past jobs and use them two ways:

- **Ground the understanding** — inject the matches as `gbrain_context` into the EUD:
  *"we've made a part like this before; here's the family, the typical process, and what
  it cost."*
- **Draft an estimate** (roadmap **UC②**) — a similarity-weighted price from the nearest
  priced past jobs, as a *suggestion* for the RFQ cockpit.

This is the piece the roadmap listed as unbuilt: **P10.1 "Similar-job retrieval over past
quotes/orders"** and **UC② "Past quote RAG → draft estimate."**

### B.2 The one rule — TRUST

Retrieved past jobs are **REFERENCE ONLY**. They **never** become measurements on the new
drawing. OCR still owns numbers; the EUD marks `gbrain_context` explicitly untrusted; the
`gbrain_context` block itself is prefixed *"do NOT use these numbers as measurements for
the current drawing."* The RAG **suggests**; the drawing + OCR **decide**. And the moat is
unchanged — a drafted estimate is a suggestion, never an auto-quote; human approve-then-send
still gates any send.

### B.3 Design

```
 past jobs (JSON / DB)                         NEW drawing
        │                                            │  OCR text / part text
        ▼  index_job                                 ▼  build_gbrain_context(query)
 ┌──────────────────┐   bge-m3 embed (1024-d)  ┌──────────────────┐
 │ FactoryRagStore  │◀────────────────────────▶│  retrieve(top_k) │  cosine over
 │  SQLite per ns   │   Ollama /api/embed       │  (dense cosine)  │  normalized vecs
 │  (tenant×product)│   (prod: gbrain embed)    └──────────────────┘
 └──────────────────┘                                  │
                                                        ├─▶ gbrain_context ─▶ EUD (extract_eud)
                                                        └─▶ draft_estimate ─▶ RFQ cockpit (UC②)
```

- **Embeddings:** `bge-m3` (1024-d) — the **same model production `gbrain-factory` uses**.
  Locally via Ollama's native `/api/embed`; set `FACTORY_RAG_EMBED_KIND=openai` +
  `FACTORY_RAG_EMBED_URL=<gbrain embed>` to use the production `/v1/embeddings` server.
- **Store:** one **SQLite file per (tenant, product)** —
  `{FACTORY_RAG_DIR}/rag/{product}/{tenant}/factory_rag.db`. Same isolation primitive as
  `gbrain-factory`; a different tenant sees zero rows (verified). Vectors stored as BLOBs;
  retrieval is **exact cosine** over an in-memory matrix (brute-force = exact recall at
  factory scale — the same rationale as GBrain's SQLite dense lane; no ANN to tune).
- **Fail-soft:** embed backend down → `build_gbrain_context` returns `""` (honest degrade,
  no fabricated context); the pipeline treats the RAG as advisory and never blocks on it.

### B.4 Public surface (`vision/factory_rag.py`)

| Function | Purpose |
|---|---|
| `FactoryRagStore(tenant, product).index_job(FactoryJob)` | embed + upsert a past job |
| `.retrieve(query, top_k)` | best-first `JobHit(job, score)` by cosine |
| `build_gbrain_context(query, tenant_id, product, top_k)` | retrieval → labelled REFERENCE-ONLY context for the EUD |
| `draft_estimate(query, tenant_id, quantity, top_k)` | UC② similarity-weighted price suggestion |
| `factory_rag_enabled()` | the `FACTORY_RAG=1` gate |

CLI: `python factory_rag.py {index|query|estimate|count} --tenant … [--jobs …] [--q …]`.

### B.5 Pipeline wiring

`factory_pipeline.py` (EUD branch): when **`FACTORY_RAG=1`** *and* `FACTORY_EUD=1`, the
pipeline builds `gbrain_context` from the OCR text (the natural retrieval key, available
before the vision call) using the run's `tenant_id`/`product`, and passes it into
`extract_sketch_ir_via_eud(..., gbrain_context=…)`. Default OFF; advisory (a RAG error
never blocks the pipeline).

### B.6 Verification (2026-07-13, local + H200)

Seed corpus: `datasets/rag-seed-jobs.json` — 8 past jobs (plates, disks, bracket, tray;
JPY quotes). Indexed with bge-m3 via Ollama.

**Retrieval — semantically correct, right part family + nearest dims:**

| New-drawing query | Top match | Score |
|---|---|---|
| plate 120×80, 10 mm hole, t=15 | `J-2025-0141` (plate SS304 120×80 t15 Ø10) | 0.69 |
| round aluminium disk Ø30 | `J-2025-0301` (disk A5052 Ø30) | 0.68 |
| L bracket, 90° bend, 2 holes | `J-2025-0355` (bracket, bend, 2 holes) | 0.75 |

**Draft estimate** (plate query, qty 50): `JPY 736.72/pc → 36,836 total`, basis
`[J-2025-0141, J-2025-0233, J-2025-0207]`, transparent rationale (similarity-weighted mean;
nearest match 0.69).

**Namespace isolation:** a different tenant → `count = 0` (separate store).

**Pipeline wiring:** `FACTORY_RAG=1` → 657-char `gbrain_context` built → reaches the EUD
model call (`sources_used.gbrain_chars = 657`). Wiring proven end-to-end.

### B.7 Known gaps / eval-pending

- **Does grounding help EUD accuracy?** Wiring is proven, but whether injecting past-job
  context *improves* the understanding is **eval-pending** — one live run on the 12B
  stand-in returned a thin EUD, i.e. extra context may distract a small model. Gate any
  "on by default" on an accuracy eval against the real **Gemma 4 26B** genius (same bar as
  the other roadmap RAG features marked "wired, eval pending").
- **Estimate model is naive** — similarity-weighted mean of per-piece price. It ignores
  quantity breaks, material cost deltas, and process cost; a cheap outlier drags it. Good
  as a *draft* anchor, not a quote. Next: weight by dimensional/material closeness, add a
  material $/kg + process cost model.
- **Index source is seed data.** Real value needs the actual past-quote/order history
  indexed (the `ai-test-data`/quote records), plus **auto-indexing**: on every finalized
  job, write a `FactoryJob` back to the store (roadmap P9.1 email-ingest → gbrain-factory).
- **Production embed swap.** Local uses Ollama `/api/embed`; production should point at the
  `gbrain-factory` embed server (`FACTORY_RAG_EMBED_KIND=openai`) so index-time and
  query-time embeddings match the rest of SHINRAI. (No rerank lane yet — cosine only; add
  bge-reranker for a second-stage sort when the store grows.)
- **No BM25/lexical lane yet.** Dense-only. GBrain fuses dense+BM25+rerank; the factory RAG
  can adopt the same fusion if pure-semantic recall proves insufficient on real data.

### B.8 How to run

```bash
# 1) embeddings: Ollama with bge-m3 on :11434 (local), or the gbrain embed server
# 2) index past jobs
FACTORY_RAG_DIR=<store> python vision/factory_rag.py index --tenant <t> \
    --jobs datasets/rag-seed-jobs.json
# 3) retrieve / estimate
FACTORY_RAG_DIR=<store> python vision/factory_rag.py query    --tenant <t> --q "<drawing text>"
FACTORY_RAG_DIR=<store> python vision/factory_rag.py estimate --tenant <t> --q "<drawing text>" --qty 50
# 4) in the pipeline: FACTORY_EUD=1 FACTORY_RAG=1 FACTORY_RAG_DIR=<store>
```

Files: `vision/factory_rag.py` (module + CLI) · `datasets/rag-seed-jobs.json` (seed) ·
`factory_pipeline.py` (gated wiring) · this doc.
