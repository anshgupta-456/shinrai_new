---
title: Ingest service — operations
tags:
  - ingest
  - service
  - ops
  - docker
---

# Ingest service — operations

Operational guide for running the `shinrai_ingest` sidecar (`:8209`): local run, Docker/compose
wiring, threadpool discipline, and the guard limits at the edge. For the design rationale see
[architecture/ingest](../architecture/ingest.md); for endpoints see [api/ingest](../api/ingest.md).

## Purpose & responsibilities

A synchronous FastAPI sidecar that converts uploads into bbox-anchored chunks. It is **not** a
background worker — every blocking/native engine call runs in a threadpool so liveness stays crisp.
It embeds nothing, writes no brain, and egresses nowhere except the loopback OCR seam.

## How to run

Runtime: Python `>=3.11,<3.14`, uv-managed in-tree `.venv`. Every direct dep is exact-pinned
`==X.Y.Z` (supply-chain rule; see `pyproject.toml` + `uv.lock`).

```bash
# from projects/shinrai/ingest
uv sync
uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209
```

The module global `app = build_app()` is created at import unless `SHINRAI_INGEST_AUTOBUILD=0`.
`build_app(...)` accepts injected `TextParser`/`LayoutParser` engines (used by tests and for the
extension seams).

!!! tip "Deterministic-only by default"
    With `SHINRAI_OCR_URL` unset the OCR seam is closed: born-digital docs parse fine, but a scanned
    page trips the density gate → `OcrUnavailable` `503`. Point `SHINRAI_OCR_URL` at the PaddleOCR
    server (`:8829`) to enable inline OCR.

## Architecture

```mermaid
graph TD
  subgraph host [host GPU box]
    UOCR[Unlimited-OCR VLM :9010 host 9011]
  end
  subgraph compose [docker-compose.yml]
    subgraph ingest-net [ingest-net · loopback-published]
      ING[ingest sidecar :8209]
      PAD[ocr-server PaddleOCR :8829]
      ING -->|OCR seam| PAD
    end
  end
  subgraph shinrai-net [external shinrai-net]
    BE[core-be 3001]
  end
  ING --- shinrai-net
  BE -->|by service name| ING
  ING -. opt-in SHINRAI_UNLIMITED_OCR_URL .-> UOCR
```

## Docker / compose

`docker-compose.yml` wires **ingest + ocr-server** on `ingest-net` (loopback-published — the OCR
seam is never exposed off-box). The ingest sidecar **also** joins the external `shinrai-net` so the
containerized BE reaches it by service name.

| Service | Port | Image dir | Network(s) |
|---|---|---|---|
| ingest sidecar | 8209 | `./` (root `Dockerfile`) | `ingest-net`, `shinrai-net` |
| PaddleOCR server | 8829 | `ocr-server/` | `ingest-net` |
| Unlimited-OCR VLM | 9010 (host 9011) | `unlimited-ocr/` | **not in compose** — host GPU box |

!!! info "Unlimited-OCR is out-of-compose by design"
    The GPU VLM runs on the host GPU box, not in compose. The sidecar reaches it opt-in via
    `SHINRAI_UNLIMITED_OCR_URL` (default unset → deterministic-only). See [OCR servers](ocr.md).

## Threadpool discipline

FastAPI serves on the async loop, but LiteParse, ODL (JVM subprocess), pypdfium2 rasterization, and
office parsers are all **blocking/native**. Every one is dispatched through `run_in_threadpool` so
the event loop — and therefore `/health` — never wedges.

!!! note "The wedge invariant (C3)"
    `GET /health` is trivial by design and **never awaits parsing**. `test_server_e2e.py` holds this:
    a long parse must not delay a concurrent health probe.

## Guard limits

The fail-closed edge lives in `shinrai_ingest/guards.py` and runs **before** any parsing:

| Guard | Limit | Reject |
|---|---|---|
| Upload size | 100 MB default (`SHINRAI_INGEST_MAX_UPLOAD_MB`, shared with the Core BE) | `413` |
| Zip-bomb (pre-expand) | > 5000 members **or** > 200 MB decompressed | `413` |
| Forbidden extension | `svg`, `eps`, `ps`, `ai` (vector formats) | `415` |
| Page count | > 5000 pages | reject |
| Per-page pixel budget | 50 M px (`PIL.Image.MAX_IMAGE_PIXELS` set to match) | `413` / `422` |
| Max render dpi | 300 | downshift / reject |
| Valid products | `{corporate, education, factory}` | `422` |
| Max tenant length | 256 | `422` |

!!! warning "ZIP sniffing fails open — always inspect"
    ZIP's central directory is **tail-anchored**, so a `startswith(b"PK")` sniff can be defeated.
    `check_zip_bomb` always inspects the archive rather than trusting the magic prefix.

The PDF pixel-budget guard (`_guard_pdf_pixels`) runs **before** native render and either downshifts
dpi or rejects (`413`) — it never lets an adversarial page allocate unbounded pixels.

## Density gate → OcrUnavailable 503

After the text parse, LiteParse checks page density. If average text density is **< 50 chars/page**
and **no OCR server is configured** (`SHINRAI_OCR_URL` unset), the parse raises `OcrUnavailable` →
`503`. This is deliberate **fail-closed** behavior: a scan the platform cannot honestly transcribe
must not silently return near-empty chunks.

```mermaid
graph LR
  P[parsed pages] --> D{avg < 50 chars/page?}
  D -->|no| OK[return chunks]
  D -->|yes| O{SHINRAI_OCR_URL set?}
  O -->|yes| OCR[OCR the scan → chunks]
  O -->|no| E[OcrUnavailable → 503]
```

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

## Failure modes

See the full fail-closed / fail-soft matrix in
[architecture/ingest → Failure modes](../architecture/ingest.md#failure-modes-debugging). In brief:
guards and the density gate reject (`4xx`/`503`); the ODL tables lane and preview degrade to empty;
all uncaught exceptions become a structured `500` with no HTML traceback leak.

## Related

- [Ingest architecture — the bbox TRUST spine](../architecture/ingest.md)
- [OCR servers — PaddleOCR + Unlimited-OCR](ocr.md)
- [API — ingest endpoints](../api/ingest.md)
- [Pipeline — end-to-end ingest data flow](../pipelines/ingest.md)
- [Glossary](../glossary.md)
