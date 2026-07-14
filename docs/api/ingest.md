---
title: Ingest API
tags:
  - api
  - ingest
  - reference
---

# Ingest API Reference

Base: `http://ingest:8209` (compose) / `http://127.0.0.1:8209` (dev). All endpoints are
in `projects/shinrai/ingest/shinrai_ingest/server.py`. Errors are structured bilingual
JSON `{"error": {"en": …, "ja": …}}` at the guard's status code; uncaught exceptions →
generic 500 (never an HTML traceback).

## POST /ingest — the contract

Convert an upload into chunks + tables + regions with canonical bboxes.

**Request** (multipart form): `file` (required), `tenant_id` (required),
`product` (required — `corporate|education|factory`).

**Response** `200`:

```json
{
  "source_kind": "born_digital",
  "page_count": 12,
  "ocr_used": false,
  "chunks": [
    {"index": 0, "content": "…", "primary_content": "…",
     "char_start": 0, "char_end": 998, "page_start": 1, "page_end": 1}
  ],
  "tables": [
    {"table_index": 0, "page_number": 3, "bbox": [72.0, 140.2, 520.9, 400.0],
     "markdown": "| … |", "raw_text": "…", "row_count": 4, "column_count": 3}
  ],
  "regions": [], "assets": [], "parser_meta": {"chars_per_page": [], "dpi": 300}
}
```

**Frozen keys** (contract v1, additive-only elsewhere): `source_kind`, `chunks[]`,
`chunks[].{index, content}`. `source_kind` ∈
`born_digital | ocr | office | image | text`.

**Status codes**: `422` missing/unknown ns or unreadable file · `413` >20 MB, zip-bomb,
pixel budget · `415` forbidden extension (svg/eps/ps/ai) or undecodable ·
`503` scan requires OCR but no OCR server (`OcrUnavailable`).

```bash
curl -s -X POST http://localhost:8209/ingest \
  -F "file=@spec.pdf" -F "tenant_id=tenant-corp-0001" -F "product=corporate"
```

## POST /render — page → PNG

Render one page for the FE bbox overlay. **No ns fields.**

**Request** (multipart): `file`, `page` (1-based), `dpi`.

**Response**: `image/png` bytes with headers `X-Page-Width-Pts`, `X-Page-Height-Pts`,
`X-Page-Count` — the point-space dimensions the FE uses to scale citation rectangles.

```bash
curl -s -X POST http://localhost:8209/render \
  -F "file=@spec.pdf" -F "page=3" -F "dpi=144" -o page3.png -D -
```

## POST /preview — original-file structured preview

Office/text → escaped paragraph/table blocks (never raw HTML). **Request** (multipart):
`file`. Per-kind parse failures degrade to `("unsupported", [])` — fail-soft.

## POST /chunk-markdown — VLM markdown → chunks

Pure text lane for the hybrid OCR path: Unlimited-OCR markdown with `<PAGE>` markers →
page-spanned chunks (same chunker as `/ingest`).

**Request** `application/json`: `{"markdown": "<PAGE>\n…<PAGE>…"}`

```bash
curl -s -X POST http://localhost:8209/chunk-markdown \
  -H 'Content-Type: application/json' \
  -d '{"markdown": "<PAGE>\nPage one text…\n<PAGE>\nPage two…"}'
```

## GET /health

Trivial liveness — never awaits parsing (all engine work is threadpooled).

## Companion OCR servers

| Server | Endpoint | Notes |
|---|---|---|
| PaddleOCR (`:8829`) | `POST /ocr` (multipart `file` + `language`, default `en`), `GET /health` | language allowlist (`japan,en`); others → 400 (prevents runtime model download) |
| Unlimited-OCR (`:9010`, host `:9011`) | `POST /v1/parse` (multipart file) → `{"markdown": "<PAGE>…"}`, `GET /health` | GPU VLM; called by the **BE**, not the sidecar |

Details: [Services → OCR](../services/ocr.md).

## Related

- [Ingest pipeline](../pipelines/ingest.md) — the data flow
- [Architecture → Ingest](../architecture/ingest.md) — guards, adapters, coordinate law
- [API → GBrain](gbrain.md) — where the chunks are indexed
