---
title: Ingest Pipeline
tags:
  - ingest
  - pipeline
  - ocr
  - bbox
---

# Ingest Pipeline

!!! tip "Full reference"
    For the complete Files → Ingest → RAG → TRUST stack (OCR, VLM lanes, GBrain, citations),
    see **[Files, Ingest & RAG Pipeline](files-rag.md)** or the standalone copy at
    `docs/FILES-RAG-PIPELINE.md`.

The data flow that turns an uploaded file into **page-spanned, char-offset chunks with
canonical bboxes** — the raw material of every citation. The sidecar is stateless and
never embeds, never writes the brain, never egresses; the BE owns persistence.

## The flow

```mermaid
graph TD
    UP[multipart upload<br/>file + tenant_id + product] --> G1[require_ns — fail-closed 422]
    G1 --> G2[guards: size 20MB/413 · forbidden ext svg,eps,ps,ai/415 · zip-bomb/413]
    G2 --> TP[LiteParse text parse<br/>adapters/liteparse_text.py · threadpooled]
    TP -->|route by extension| LANES{lane}
    LANES -->|txt/md/json/…| PT[plain-text lane]
    LANES -->|png/jpg/…| IMGL[image → 1pt=1px PDF → OCR lane]
    LANES -->|pptx| PPTX[python-pptx direct]
    LANES -->|pdf/office| LP[LiteParse engine · dpi 300<br/>OCR via SHINRAI_OCR_URL PaddleOCR :8829]
    LP --> DG{avg < 50 chars/page<br/>and no OCR server?}
    DG -->|yes| OCRU[OcrUnavailable → 503 fail-closed]
    DG -->|no| TBL["optional ODL tables lane<br/>(pdf + SHINRAI_LAYOUT_MODE=odl) — fail-soft → []"]
    PT --> TBL
    IMGL --> TBL
    PPTX --> TBL
    TBL --> CH["chunk_parsed — max_chars 1000 · overlap 200 · JA sentence split"]
    CH --> OUT["JSON: source_kind · page_count · ocr_used ·<br/>chunks[] · tables[] · regions[] · parser_meta"]
    OUT --> BE[BE embeds bge-m3 → GBrain /index]
```

## The two OCR modes

| Mode | Path | Bboxes from |
|---|---|---|
| **Deterministic (inline)** | LiteParse drives PaddleOCR (`:8829`) during `/ingest` | LiteParse TextItems (already canonical) |
| **Hybrid VLM** | BE calls Unlimited-OCR MCP (`/v1/parse` → `<PAGE>` markdown) then posts to `/chunk-markdown` | still from the deterministic `/ingest` run — the VLM lane supplies *text*, not geometry |

The doc lane is selected by `SHINRAI_DOC_LANE` / `FACTORY_DOC_LANE`
(`pixelrag` default = Unlimited-OCR baseline + per-page Qwen9B fusion), and every VLM
lane is **fail-soft** back to the deterministic chunks — a down MCP never breaks ingest.

## The chunker (lifted verbatim — do not diverge)

`shinrai_ingest/chunker.py`: paragraph → sentence → hard-window ladder; JA sentence split
`(?<=[。．!?！?])\s*`; `max_chars=1000`, `overlap=200`. Overlap chunks carry the previous
tail in `content` but `char_start/char_end/primary_content` point at the current span
only — **embed `content`, display/cite `primary_content`**. Page spans come from
`kind=="page"` segments (1-based).

## The coordinate law

One module converts coordinates — `shinrai_ingest/coords.py`. Canonical bbox everywhere:
**PDF points (1/72"), top-left origin, `[x0,y0,x1,y1]`, displayed-page space** (matches
`events/protocol.ts::AnswerCitation.bbox`). The ODL bottom-left→top-left flip happens
only in `odl_to_canonical`. Nothing else in the tree converts.

## The frozen contract

`POST /ingest` response keys frozen by `tests/contract_v1.json`:

- top-level `source_kind` + `chunks[]`
- `chunks[].{index, content}`

Everything else is **additive only**. `source_kind` frozen set:
`born_digital · ocr · office · image · text`.

!!! warning "TODO – requires architectural clarification"
    The opt-in Tesseract fallback lanes emit `image_ocr` / `pdf_ocr`, which are **not**
    in the frozen set (only reachable with `SHINRAI_TESSERACT_FALLBACK=1`). Latent
    contract drift — confirm intent before enabling the fallback in production.

## Failure matrix

| Fail-**closed** (reject) | Fail-**soft** (degrade) |
|---|---|
| ns/product invalid → 422 | ODL tables error → `[]` |
| oversize → 413 · zip-bomb → 413 | degenerate bbox skipped |
| forbidden vector ext → 415 | `/preview` per-kind error → `("unsupported", [])` |
| scan needs OCR, no OCR server → 503 | pptx direct → LO funnel fallback |
| pixel budget exceeded → 413/422 | |

Inverting either direction is a bug (guarded by the mutant tests).

## Example

```bash
curl -s -X POST http://localhost:8209/ingest \
  -F "file=@contract.pdf" -F "tenant_id=tenant-corp-0001" -F "product=corporate"
# → {"source_kind":"born_digital","page_count":12,"ocr_used":false,
#    "chunks":[{"index":0,"content":"…","char_start":0,"char_end":998,
#               "page_start":1,"page_end":1,"primary_content":"…"}],
#    "tables":[…], "regions":[…], "parser_meta":{…}}
```

## Related

- [Architecture → Ingest](../architecture/ingest.md) — adapters, guards, coordinate law
- [Services → OCR](../services/ocr.md) — the two OCR servers
- [RAG pipeline](rag.md) — what happens after the chunks leave the sidecar
- [API → Ingest](../api/ingest.md)
