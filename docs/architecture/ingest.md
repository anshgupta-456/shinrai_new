---
title: Ingest — the bbox TRUST spine
tags:
  - ingest
  - architecture
  - trust
  - ocr
---

# Ingest — the bbox TRUST spine

The **doc-ingest sidecar** (`shinrai_ingest`) turns an uploaded file into page-spanned,
char-offset-tracked **chunks + tables + regions + assets**, each carrying a **canonical bbox**
so the frontend can draw a citation rectangle on the exact spot of the original page
(`events/protocol.ts` `AnswerCitation.bbox`). It is the ingest half of SHINRAI's TRUST
guarantee: every retrieved span is traceable to a highlighted rectangle on the source.

## Purpose & responsibilities

The sidecar produces bbox-anchored content and nothing else. Its doctrine is defined by omission
as much as by function:

!!! warning "Hard doctrine — the sidecar NEVER"
    - **Never embeds.** The BE owns `bge-m3` embedding.
    - **Never writes the brain.** Namespace-gated GBrain writes are the BE's job.
    - **Never egresses.** Its *only* allowed outbound call is `SHINRAI_OCR_URL` (loopback/compose),
      and that call is made by LiteParse's Rust core — not Python — enforced by
      `tests/test_banned_deps.py` (AST no-egress gate).

- **DATA/READ class.** The sidecar mints no approval kinds; the frozen 10-member approval union
  never widens through this service.
- **Namespace is defense-in-depth only.** `tenant_id`/`product` on the sidecar do not own the
  namespace (Node does), but they are still **default-DENY / fail-closed** — a missing or unknown
  value is a `422` before any parsing runs.
- **Stateless.** Persists nothing — no DB, no disk store. Only ephemeral
  `tempfile.TemporaryDirectory` scratch during parsing.

## Architecture

Three separate services / images. The sidecar orchestrates; the two OCR servers are seams behind it.

```mermaid
graph LR
  BE[core-be 3001] -->|multipart /ingest, /render| SIDE[ingest sidecar :8209]
  subgraph ingest-net [ingest-net · loopback-published]
    SIDE -->|LiteParse Rust core, OCR seam| PAD[PaddleOCR server :8829]
  end
  SIDE -. opt-in SHINRAI_UNLIMITED_OCR_URL .-> UOCR[Unlimited-OCR VLM :9010 host 9011]
  SIDE -->|chunks + canonical bboxes| BE
  BE -->|bge-m3 embed + namespace write| GB[(GBrain 8210 / 8212)]
  classDef ext fill:#eee,stroke:#999;
  class UOCR ext;
```

- **ingest sidecar `:8209`** — FastAPI, `shinrai_ingest/server.py`. Orchestrates guards → parse →
  tables → chunk. Joins `ingest-net` (loopback) and the external `shinrai-net` so the containerized
  BE reaches it by name.
- **PaddleOCR server `:8829`** — CPU, `ocr-server/`. LiteParse's OCR seam (`OCR_API_SPEC`).
- **Unlimited-OCR VLM `:9010`** (host `9011`) — GPU long-doc parser, `unlimited-ocr/`. NOT in
  compose; runs on the host GPU box, opt-in via `SHINRAI_UNLIMITED_OCR_URL` (default unset →
  deterministic-only).

See [Ingest service](../services/ingest.md) and [OCR servers](../services/ocr.md) for operations.

## The coordinate law

Every bbox in the tree obeys one convention, and exactly one module converts:

!!! info "Canonical bbox"
    **PDF points** (1/72"), **TOP-LEFT origin**, `[x0, y0, x1, y1]`, in displayed-page space
    (rotation/cropbox applied) — matching `protocol.ts` `AnswerCitation.bbox`.

`shinrai_ingest/coords.py` is the *single* conversion module; nothing else in the tree converts
coordinates:

| Function | Role |
|---|---|
| `validate_bbox` | 4 finite non-negative floats, `x0<x1`, `y0<y1` |
| `odl_to_canonical(bbox, page_height_pt)` | ODL `[left,bottom,right,top]` bottom-left → top-left flip (**the one flip**) |
| `pixels_to_points` / `points_to_pixels` | scale by `72/dpi` |
| `clamp_to_page` | clamp a bbox to page extents |

LiteParse `TextItem`s are already canonical → **validated only**, never re-flipped.

## Public API

Full detail in [API — ingest](../api/ingest.md).

| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest` | The frozen contract: file → chunks + tables + regions + assets |
| POST | `/render` | One page → PNG + `X-Page-*` headers for the overlay |
| POST | `/preview` | Original-file structured block preview |
| POST | `/chunk-markdown` | Unlimited-OCR markdown → page-spanned chunks (pure text) |
| GET | `/health` | Trivial liveness; never awaits parsing |

## Adapters

The lanes are `Protocol`-injected engines under `shinrai_ingest/adapters/`:

- **`liteparse_text.py`** — `LiteParseTextParser` (implements `interfaces.TextParser`). Text +
  bbox + screenshot via `liteparse==2.0.7`. Routes by extension (plain text, image→1-page-PDF→OCR,
  pptx direct, pdf/office funnel). Configured `ocr_enabled=True`, `ocr_language="ja"`, `dpi=300`,
  `max_pages=5000` — but only when `SHINRAI_OCR_URL` is set; otherwise `ocr_enabled=False`
  (the bundled Tesseract is never engaged). Emits per-page `TextSegment(kind="page")` + a
  `LayoutRegion` per `TextItem`.
- **`odl_tables.py`** — `OdlTableParser` (implements `interfaces.LayoutParser`). PDFs only. Runs the
  bundled ODL JAR (`opendataloader-pdf-cli.jar`) as a **direct** `subprocess.run` child with
  `timeout=120s`, `-Xmx1024m`, capped by `Semaphore(SHINRAI_ODL_CONCURRENCY=2)`. Every bbox flipped
  via `coords.odl_to_canonical`. **Fail-soft: any error → `[]`.** Default OFF.
- **`unlimited_ocr.py`** — `markdown_to_page_segments(md)`: pure stdlib, splits VLM markdown on
  `<PAGE>` into `TextSegment(kind="page")`. **No network** (the HTTP call lives in the BE).

## Internal flow

```mermaid
sequenceDiagram
  participant BE
  participant S as sidecar :8209
  participant TP as LiteParse (threadpool)
  participant OCR as PaddleOCR :8829
  participant ODL as ODL JAR
  BE->>S: POST /ingest (file, tenant_id, product)
  S->>S: require_ns → size → forbidden-ext → zip-bomb
  S->>TP: text_parser.parse(data, filename)
  TP-->>OCR: OCR seam (scan pages only)
  OCR-->>TP: OCR_API_SPEC items
  TP-->>S: ParsedDocument (segments, regions)
  opt .pdf & SHINRAI_LAYOUT_MODE=odl
    S->>ODL: extract_tables(data)
    ODL-->>S: StructuredTable[] (or [] on any error)
  end
  S->>S: append_table_sections → chunk_parsed
  S-->>BE: {source_kind, chunks[], tables[], regions[], assets[], parser_meta}
```

All blocking/native engine work is pushed into `run_in_threadpool` so `/health` never wedges.

## Data structures

Dataclasses in `shinrai_ingest/types.py` (ported from IDEABOX internal-rag `@8b90cc7`):

| Type | Notes |
|---|---|
| `TextSegment{kind,index,char_start,char_end}` | `kind=="page"` (0-based) gives chunks their page spans |
| `StructuredTable{table_index,page_number,bbox,rows,...,markdown,raw_text}` | `to_dict` emits `cells` (= rows) |
| `LayoutRegion{region_index,element_type,page_number,bbox,content}` | one per `TextItem` |
| `DocumentAsset{asset_index,asset_type,page_number,bbox,caption,mime_type,image_bytes}` | `image_bytes` **never** serialized — caller crops on demand via bbox |
| `ParsedDocument{text,segments,source_kind,page_count,ocr_used,tables,layout_regions,assets,parser_meta}` | the parse result |
| `Chunk{index,content,char_start,char_end,primary_content,page_start,page_end}` | `token_count` property is actually a **char** count (internal-rag misnomer kept for fidelity) |

Chunker (`chunker.py`, lifted verbatim — do not diverge): paragraph → sentence → hard-window ladder;
JA sentence split `(?<=[。．!?！?])\s*`; `max_chars=1000`, `overlap=200`. Overlap chunks carry the
previous tail in `content` but `char_start/char_end/primary_content` point at the **current span
only** → embed `content`, display/cite `primary_content`.

## Configuration

| Env var | Default | Effect |
|---|---|---|
| `SHINRAI_OCR_URL` | (unset) | LiteParse OCR seam; unset + scan → `OcrUnavailable` 503 |
| `SHINRAI_LAYOUT_MODE` | `off` | `odl` enables the ODL tables lane |
| `SHINRAI_INGEST_DPI` | `300` | LiteParse render dpi (JA OCR recall-critical) |
| `SHINRAI_INGEST_AUTOBUILD` | `1` | build `app` at import |
| `SHINRAI_UNLIMITED_OCR_URL` | (unset) | BE-side hybrid VLM lane (compose passthrough) |
| `SHINRAI_TESSERACT_FALLBACK` | `0` | opt-in local Tesseract lanes (dev/appliance) |
| `SHINRAI_ODL_CONCURRENCY` | `2` | max concurrent ODL JVMs |
| `SHINRAI_ODL_XMX` | `1024m` | ODL JVM heap cap |

Full guard constants and the OCR-server envs are in [Ingest service](../services/ingest.md) and
[OCR servers](../services/ocr.md).

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/ingest/shinrai_ingest/server.py` | FastAPI app, all endpoints, engine injection |
| `projects/shinrai/ingest/shinrai_ingest/guards.py` | fail-closed edge (ns, size, zip-bomb, page-count, pixel budget) |
| `projects/shinrai/ingest/shinrai_ingest/coords.py` | the single coordinate-conversion module |
| `projects/shinrai/ingest/shinrai_ingest/chunker.py` | verbatim internal-rag chunker |
| `projects/shinrai/ingest/shinrai_ingest/types.py` | dataclasses + response models |
| `projects/shinrai/ingest/shinrai_ingest/interfaces.py` | `Protocol` seams + NoOp defaults |
| `projects/shinrai/ingest/shinrai_ingest/render.py` | page → PNG for the overlay |
| `projects/shinrai/ingest/shinrai_ingest/office_preview.py` | `/preview` structured blocks |
| `projects/shinrai/ingest/shinrai_ingest/adapters/liteparse_text.py` | text + bbox lane |
| `projects/shinrai/ingest/shinrai_ingest/adapters/odl_tables.py` | ODL table lane (fail-soft) |
| `projects/shinrai/ingest/shinrai_ingest/adapters/unlimited_ocr.py` | VLM markdown → segments |

## Extension points

The seams are `Protocol`s in `interfaces.py` (`TextParser`, `LayoutParser`, `OcrProvider`) with NoOp
defaults (`NoLayout → []`, `NoOpOcr`). `server._layout_parser_from_env()` selects `OdlTableParser`
when `SHINRAI_LAYOUT_MODE=odl`, else `NoLayout` (unknown mode → fail-closed to `NoLayout`, logged).

- Inject a custom `TextParser`/`LayoutParser` into `build_app(...)` (tests do this).
- Add an `OcrProvider` — the `Protocol` exists for a future Education direct-scan path.
- New response data = **new additive keys only**, never reshape the frozen ones.
- New Paddle languages: extend the allowlist **and** bake the models in the Dockerfile in lockstep.

## Failure modes & debugging

| Class | Trigger | Result |
|---|---|---|
| Fail-CLOSED | ns/product invalid | `422` |
| Fail-CLOSED | oversize / zip-bomb / pixel-budget | `413` (or `422`) |
| Fail-CLOSED | forbidden vector format (svg/eps/ps/ai) | `415` |
| Fail-CLOSED | scan needs OCR but no OCR server | `OcrUnavailable` `503` |
| Fail-CLOSED | unreadable image/PDF, OCR hop failed | `422` |
| Fail-CLOSED | undecodable unsupported format | `415` |
| Fail-SOFT | ODL tables lane error | `→ []` (keep text) |
| Fail-SOFT | degenerate `TextItem` bbox | skipped |
| Fail-SOFT | `/preview` per-kind parse error | `("unsupported", [])` |
| Fail-SOFT | pptx direct extraction fails | LO funnel fallback |

!!! warning "Inverting either direction is a bug"
    Turning a fail-closed reject into a soft degrade (or vice-versa) is caught by the mutant tests
    (`Mutants A/E`). `GuardRejection` → structured bilingual `{error:{en,ja}}` at its status; any
    other exception → logged + generic `500` (never leaks an HTML traceback), via
    `logging.getLogger("shinrai-ingest")`. `parser_meta` carries `chars_per_page`,
    `low_density_pages`, `dpi`, image px, and slide counts for debugging.

## Future improvements / known gaps

!!! warning "TODO – requires architectural clarification"
    - **`assets[]` unpopulated.** `DocumentAsset` types + `to_dict` exist, but no adapter populates
      `assets` in the read code (image enumeration descoped for v1). `regions`/`assets` in `/ingest`
      come only from `parsed.layout_regions`/`parsed.assets`, which the text lane leaves mostly empty
      (pptx sets placeholder regions `[0,0,1000,1000]`). Is asset enumeration deferred permanently or
      scheduled?
    - **`image_ocr`/`pdf_ocr` contract drift.** The Tesseract fallback emits `source_kind` values
      (`image_ocr`, `pdf_ocr`) that are **not** in the frozen `contract_v1.json` set. Only reachable
      under `SHINRAI_TESSERACT_FALLBACK=1` (normally unreachable). Is this latent drift intentional?
    - **`OcrProvider` has no production implementation** in-tree yet (reserved for the future
      Education direct-scan path); production OCR rides inside LiteParse.
    - **`find_phrase_boxes`** is defined in `liteparse_text.py` but not called from `server.py`;
      likely used by the BE/tests — not confirmed here.

## Related

- [Ingest service — how to run](../services/ingest.md)
- [OCR servers — PaddleOCR + Unlimited-OCR](../services/ocr.md)
- [API — ingest endpoints](../api/ingest.md)
- [Pipeline — end-to-end ingest data flow](../pipelines/ingest.md)
- Sibling modules: [backend](./backend.md), [gbrain](./gbrain.md)
- [Glossary](../glossary.md)
