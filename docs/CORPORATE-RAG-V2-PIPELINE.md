---
title: Corporate RAG v2 — pipeline redesign
description: Parallel v2 ingest/retrieval pipeline built on a canonical Document IR, block-aware multi-granularity chunking, and metadata-driven retrieval. Strangler cutover, per-stage eval gates.
date: 2026-08-13
status: design
---

# Corporate RAG v2 — pipeline redesign

**Mode:** parallel v2 + strangler cutover · **Deps:** current stack + on-prem OSS models ·
**Corpus:** scanned JA PDFs + born-digital PDFs + Office, **numeric tables dominant**

Prior work: [`evaluation/RAG-GAP-AUDIT-2026-08-13.md`](evaluation/RAG-GAP-AUDIT-2026-08-13.md)
(what's broken) · [`DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md)
(incremental fixes — v2 subsumes most of it) ·
[`INFERENCE-AND-GENERATION-AUDIT-2026-08-13.md`](INFERENCE-AND-GENERATION-AUDIT-2026-08-13.md)
(serving config — **fix that first, it is four config edits**).

---

## 0. The thesis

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

TRUST law is unchanged and actually strengthened: the IR carries provenance bbox on every block
from the deterministic extractor, so a table row inherits a real rectangle instead of the current
best-effort substring match in `bboxFor()`.

---

## 1. The Document IR

The single new abstraction. `ingest/shinrai_ingest/ir.py`:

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
    identity: DocumentIdentity    # §3
    page_count: int
    lang: str
    profile: str                  # §4.1 — chosen chunking profile
    quality: QualityReport        # §2.4
```

Three properties that matter:

- **`kind` is a closed enum.** Downstream never sniffs text to guess what something is.
- **`bbox` is populated by the extractor, never derived.** Row-level rectangles come from the
  table model, not from `bboxFor()`'s 30-char substring match.
- **`reading_order` is explicit.** Multi-column PDFs and JA vertical text stop scrambling.

`DocumentIR` serialises to the `/ingest` response as a new additive key. The frozen
`chunks[].{index,content}` + `source_kind` contract stays intact, so a v1 BE reading a v2 sidecar
still works.

---

## 2. Extraction — per-lane, into one IR

### 2.1 Router

Classification runs first and drives everything after it:

```python
def classify(data: bytes, filename: str) -> RouteDecision:
    """→ {container, scanned: bool, lang, table_density, profile, lane}"""
```

- `container` — pdf / docx / xlsx / pptx / image / text
- `scanned` — text-layer char density per page (your existing ~150 chars/page gate, kept)
- `table_density` — ratio of page area or char mass under table regions
- → picks `lane` and `profile` (§4.1)

This is the **M3 document router** already named in `DOCUMENT-RAG-EVOLUTION-PLAN.md`, finally
built, and now it has a typed output instead of an implicit branch.

### 2.2 Lanes

| Container | Layout + reading order | Tables | OCR | Notes |
|---|---|---|---|---|
| **Scanned PDF / image** | layout model | table-structure model | **PaddleOCR-jpn** `:8829` (kept) | Per-block confidence lands in IR |
| **Born-digital PDF** | native text + layout model for structure | table model, verified against native text | none | Text from the PDF, *structure* from the model |
| **docx** | native heading styles ✅ | native `w:tbl` → real grid | none | Already partly done; stop flattening tables |
| **xlsx** | sheet = section | **each sheet IS a TableGrid** | none | 🔴 v1 flattens these. Biggest cheap win for a numeric corpus |
| **pptx** | slide = section | native tables | none | Speaker notes as separate blocks |

**On the layout/table model:** the strongest candidates are **Docling** (IBM, permissive, bundles
layout + TableFormer + reading order + provenance bbox, pluggable OCR backend), **PP-StructureV3**
(same Paddle family you already run — least integration friction), and **Surya** (strong
multilingual layout + table rec).

I have **not** benchmarked any of them on Japanese business documents and I would not pick one on
reputation. Run a bake-off before committing — §9.

### 2.3 xlsx deserves calling out

For a numeric-table-dominant corpus, spreadsheets are the highest-fidelity source you have and v1
throws the fidelity away. In v2 a sheet becomes a `TableGrid` directly: real headers, real cells,
real coordinates, formulas resolved to values, merged cells expanded. No OCR, no layout model, no
inference — just reading the format properly. **Near-perfect table retrieval for zero model cost.**

### 2.4 Quality report — extraction honesty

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
silently and produces confident wrong answers. In v2 it is visibly degraded at every layer,
consistent with your existing honest-degrade doctrine.

---

## 3. Document identity

Unchanged in design from [`DOCUMENT-RAG-UPGRADE-PLAN`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md) §4,
but v2 gives it a proper home on the IR and a much better extraction surface — with a heading tree
and a first page as typed blocks, the deterministic ladder gets far more reliable.

```jsonc
{ "doc_type": "四半期報告書", "issuer": "VanArsdel Ltd.",
  "period": {"fy": 2023, "quarter": "Q2", "date": "2023-08-14"},
  "title_text": "Investor Relations Pack", "lang": "en",
  "confidence": 0.88, "source": "deterministic" }
```

Ladder: deterministic (first-page blocks + heading tree) → one E4B fast-lane call at **index**
time → `filename_fallback`, explicitly labelled. Replaces `title: filename` everywhere.

---

## 4. Chunking v2

The part you asked about specifically. Three changes: **profiles**, **block-awareness**, and
**multi-granularity**.

### 4.1 Profiles, chosen by the router

| Profile | Trigger | L1 target | Overlap | Table handling |
|---|---|--:|--:|---|
| `tabular` | `table_density > 0.4` | **400** | 80 | row chunks + whole-table |
| `report` | prose + some tables | 900 | 180 | row chunks + whole-table |
| `prose` | contracts, minutes, policy | 1200 | 200 | rare; whole-table |
| `transcript` | ASR output | 1500 | 150 | none |
| `spreadsheet` | xlsx | n/a | n/a | **row chunks only** |

v1 uses `1000/200` for everything, which is wrong for all five. Your measured 8 chunks/doc at
~1063 chars on a dense financial report is ~3 pages of numbers per chunk.

### 4.2 Block-aware planning

The planner consumes **blocks**, not characters:

1. Never cross a **heading** boundary (v1 does this only when sections exist — i.e. never on PDFs).
2. Never split a **table**. A table is either whole or row-decomposed — never mid-grid.
3. Never merge across a **page** when the profile is `tabular` (page = reporting-period boundary
   in financial documents).
4. Keep a **caption** with its figure/table.
5. Drop `header` / `footer` / `page_num` blocks from chunk text — index them as document metadata
   instead. v1 embeds running headers into every chunk, which is pure noise in the vector.
6. `kv` blocks (`合計: 1,234`) stay atomic — they are the highest-value retrieval unit in a form
   or invoice.

### 4.3 Multi-granularity — small-to-big

The core retrieval-quality change. Index at three levels:

| Level | Unit | Purpose |
|---|---|---|
| **L0 atomic** | one table row · one KV pair · one list item · one short paragraph | **Matched against.** Small, dense, unambiguous. |
| **L1 passage** | coherent group within one section (profile-sized) | **Returned to the model.** Enough context to reason. |
| **L2 section** | heading + deterministic digest of its L1s | Doc/section-level routing; parent expansion |

Retrieval **matches on L0/L1** and **returns L1** (the L0 hit's parent), optionally with L2.

This resolves the tension v1 cannot: small chunks retrieve precisely but under-inform the model;
big chunks inform but retrieve imprecisely. v1 picked one size and lost both ways — that is the
mechanism behind `precision@5 = 18 %` alongside answers that hedge for lack of context.

Storage: `parent_id` on the chunk row. L0 rows carry `retrievable=1, returnable=0`.

### 4.4 Table rows, concretely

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

### 4.5 Overlap, fixed

v1 prepends the previous chunk's 200 chars to `content` — the field that gets **cited** — while
`char_start`/`bbox` describe only the current span. v2 separates them properly:

| Field | Contains | Used for |
|---|---|---|
| `content` | this block only, clean | **citation, display, quote highlight** |
| `retrieval_text` | identity ▸ section ▸ [context prefix] ▸ content ▸ [neighbour tail] | dense + BM25 + **rerank** |

Overlap lives only in `retrieval_text`. The citation can never contain another chunk's text —
which is a correctness property, not a tuning choice.

---

## 5. Storage

Staying on per-ns SQLite. Isolation-by-construction is your strongest security property and I
would not trade it for ANN convenience at this corpus size.

```sql
ALTER TABLE chunks ADD COLUMN retrieval_text TEXT;   -- what every matching lane sees
ALTER TABLE chunks ADD COLUMN parent_id      TEXT;   -- L0 → L1 → L2
ALTER TABLE chunks ADD COLUMN level          INTEGER DEFAULT 1;   -- 0|1|2
ALTER TABLE chunks ADD COLUMN retrievable    INTEGER DEFAULT 1;
ALTER TABLE chunks ADD COLUMN returnable     INTEGER DEFAULT 1;
ALTER TABLE chunks ADD COLUMN meta           TEXT;   -- JSON envelope
ALTER TABLE chunks ADD COLUMN block_kind     TEXT;
ALTER TABLE chunks ADD COLUMN confidence     REAL;
ALTER TABLE documents ADD COLUMN identity    TEXT;   -- JSON
ALTER TABLE documents ADD COLUMN quality     TEXT;   -- JSON
CREATE INDEX chunks_by_parent ON chunks (document_id, parent_id);
```

All nullable, all additive — a pre-migration ns file behaves exactly as today.

**When brute-force cosine stops working** (~10⁵ chunks/ns; v2's L0 level will get you there
faster), add **`sqlite-vec`** rather than an external vector DB. It is a SQLite extension, so one
file per namespace — and therefore ns-isolation-by-construction — survives intact. That property
is worth more than a marginally better ANN implementation.

---

## 6. Retrieval v2

Detail in [`DOCUMENT-RAG-UPGRADE-PLAN`](DOCUMENT-RAG-UPGRADE-PLAN-2026-08-13.md) §6; v2 ordering:

```
query
  ├─ query understanding (deterministic): entities, period, wants_number, lang
  ├─ document pre-selection: identity match → candidate doc set (soft boost)
  ├─ dense(retrieval_text) ∥ BM25(retrieval_text)   over retrievable=1
  ├─ RRF(k=60, 0.7/0.3)
  ├─ near-dup suppression + per-document cap (max 3)
  ├─ rerank on retrieval_text          ← the v1 bug, fixed structurally
  ├─ metadata scoring adjustment (bounded, one table, logged)
  ├─ small→big: map L0 hits to their L1 parents, dedupe
  ├─ min_score abstention (calibrated, default ON)
  └─ return L1 passages + citation primitives + honesty flags
```

Because both index and rerank read `retrieval_text` **from the same column**, the v1 asymmetry
becomes structurally impossible rather than a thing to remember.

---

## 7. Generation v2

1. **Identity-rich excerpt lines** — `[1] VanArsdel Ltd. — IR Pack, FY2023 Q2 (p.7) › Cash Flow
   Statement ‹table · rank 1/8 · has figures›`
2. **Answer contract** in the fence — answer shape, conflict resolution, ranking, when to decline
   (upgrade plan §7.2)
3. **Move grounding to the end** of the instruction stack, and **de-prime `localeGate`** — strip
   "tables / column labels / chart titles" out of the last thing the model reads
   (inference audit §3.2)
4. **Numeric faithfulness check** — assert every emitted figure appears in the cited chunk's
   `meta.numbers`. Deterministic, no model.
5. **Confidence pass-through** — a figure from a low-confidence OCR block is flagged in the answer.

---

## 8. Strangler mechanics

### 8.1 Coexistence

Add a pipeline generation to the ns key material:

```python
def ns_key(tenant_id, product, generation="v1"):
    material = f"{len(tenant_id)}:{tenant_id}|{len(product)}:{product}|{len(generation)}:{generation}"
    return hashlib.sha256(material.encode()).hexdigest()[:32]
```

`ns-<hash>.db` (v1) and `ns-<hash>.db` (v2) are distinct files. Engraving extends to include
generation. **Both indexes coexist for the same tenant with zero cross-contamination**, and
rollback is a flag flip, not a restore.

### 8.2 Three modes

| `SHINRAI_PIPELINE` | Ingest | Search | Use |
|---|---|---|---|
| `v1` | v1 only | v1 | today |
| `shadow` | **both** | v1 serves; v2 logged | measure v2 on live traffic, zero user risk |
| `v2` | v2 only | v2 | after gates pass |

Shadow mode is the point of this design: you get v2 quality numbers on **real tenant documents**
before anyone's answer depends on it.

### 8.3 Per-stage cutover

Do not flip the whole pipeline at once. Each stage is independently gated:

```
IR extraction → chunk planning → metadata → identity → retrieval → generation
     G1              G2             G3         G4         G5          G6
```

Run each against the (repaired) eval corpus **and** a real customer document set. A stage that
does not beat v1 does not ship.

---

## 9. Component bake-off — do this before writing IR code

The layout/table model is the one irreversible dependency choice. Two days, before anything else:

- **Corpus:** 30 real documents — 10 scanned JA PDF, 10 born-digital PDF, 5 xlsx, 5 docx.
- **Candidates:** Docling · PP-StructureV3 · Surya · current LiteParse+ODL baseline.
- **Measure:** table-cell F1 · reading-order accuracy · heading-detection recall · bbox IoU ·
  JA character accuracy on scanned · pages/sec · vRAM · airgap-installability.
- **Decide:** best table-cell F1 on **scanned JA**, subject to fitting alongside the genius.

My prior is Docling for IR quality and PP-StructureV3 for integration friction — but that is a
prior, not a finding, and this choice is expensive to reverse.

---

## 10. Sequencing

| Wave | Work | Gate |
|---|---|---|
| **W0** | Serving config (inference audit §5.1–3, §5.6) · eval corpus repair · pin temp/seed | Reproducible harness exists |
| **W1** | Component bake-off (§9) | Model chosen on measured JA table F1 |
| **W2** | `ir.py` + router + **xlsx/docx native lanes** (no new model needed) | G1: table-cell F1 ↑ vs v1 |
| **W3** | PDF lanes into IR (scanned + born-digital) | G1 on PDFs; bbox IoU ≥ v1 |
| **W4** | Chunk planner: profiles, block-aware, L0/L1/L2 | G2: precision@5 ↑, chunks/doc 20–40 |
| **W5** | Metadata + identity card | G3/G4: recall@5 ↑, MRR ↑ |
| **W6** | Retrieval v2 + storage migration | G5: MRR ↑, abstention calibrated |
| **W7** | Generation v2 | G6: answer accuracy ↑, token_f1 ↑ |
| **W8** | Shadow on live traffic → cutover | v2 ≥ v1 on every gate |

**W0 is not optional and is not part of v2.** Until the serving config is fixed and the harness is
reproducible, no gate in this table can be evaluated — you would be reading sampling noise off a
4B CPU model with CoT disabled.

---

## 11. Honest risk register

| Risk | Assessment |
|---|---|
| **Layout model on JA scans underperforms Paddle** | Real. Mitigated by §9 running *before* commitment. Keep the Paddle lane as fallback permanently. |
| **L0 explodes chunk count** | A 25-page financial report could go 8 → 300+ chunks. Brute-force cosine scans everything. Mitigate: `retrievable` flag scoping, then `sqlite-vec`. **Budget for this.** |
| **Row chunks hurt prose retrieval** | Possible. Profiles confine row-chunking to `tabular`/`spreadsheet`. Watch G2 on the `prose` profile specifically. |
| **New model breaks air-gap** | Must be verified at bake-off: offline weights, no phone-home, license reviewed. Non-negotiable (invariant #4). |
| **Two pipelines = two maintenance burdens** | Real cost of strangler. Time-box it — set a cutover deadline at W8 and delete v1. |
| **I have not measured any of this** | The design is reasoned from your code and your eval, not from experiment. The gates exist because I expect some of it to be wrong. |

### What I am confident vs not

- **Confident:** the IR abstraction is the right structural fix; xlsx native tables are a large
  cheap win; separating `content` from `retrieval_text` is correct and makes a class of bug
  impossible; small-to-big is the standard resolution of your precision/context tension.
- **Not confident:** which layout model wins on JA; whether L0 row chunks help enough to justify
  the chunk-count explosion; the profile sizes in §4.1 (starting points, not findings); the
  relative sizes of every effect claimed here.

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社. Design 2026-08-13. Nothing in this
document has been measured — every stage is gated for that reason._
