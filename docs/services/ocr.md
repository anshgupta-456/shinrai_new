---
title: OCR servers — PaddleOCR & Unlimited-OCR
tags:
  - ocr
  - service
  - ingest
  - gpu
---

# OCR servers — PaddleOCR & Unlimited-OCR

SHINRAI runs **two** OCR services behind the ingest sidecar, on two deliberately isolated lanes:

1. **PaddleOCR CPU server** (`ocr-server/`, `:8829`) — the **deterministic** inline lane. LiteParse's
   OCR seam during `/ingest`.
2. **Unlimited-OCR GPU VLM** (`unlimited-ocr/`, `:9010` host `9011`) — the **hybrid** long-document
   lane. A VLM parser the BE calls out-of-band, feeding `/chunk-markdown`.

For how the sidecar uses them see [architecture/ingest](../architecture/ingest.md) and the
[ingest pipeline](../pipelines/ingest.md).

## Two lanes, one reason

```mermaid
graph TD
  subgraph det [Deterministic lane · inline during /ingest]
    LP[LiteParse Rust core] -->|OCR seam| PAD[PaddleOCR :8829 · CPU]
    PAD -->|OCR_API_SPEC items + bbox| LP
  end
  subgraph hyb [Hybrid lane · out-of-band, BE-driven]
    BE[core-be 3001] -->|/v1/parse| UOCR[Unlimited-OCR :9010 · GPU VLM]
    UOCR -->|markdown| BE
    BE -->|/chunk-markdown| SIDE[ingest sidecar :8209]
  end
  SIDE -. bboxes always from the deterministic run .-> hyb
```

!!! info "Deterministic vs hybrid — and where bboxes come from"
    The **deterministic** lane produces per-item bboxes (canonical points, top-left) inline and is
    the *only* source of citation coordinates. The **hybrid** VLM lane produces high-quality reading
    markdown for long/complex documents, but its output is text-only — so even in hybrid mode the
    **bboxes still come from the deterministic `/ingest` run**. The two are reconciled by the BE.

## PaddleOCR CPU server — `ocr-server/` (`:8829`)

The inline OCR seam. CPU-only (`paddleocr==2.10.0` + `paddlepaddle==3.3.1`), implements
`OCR_API_SPEC.md`.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/ocr` | multipart `file` (image) + `language` form field (default `en`) → OCR items |
| GET | `/health` | liveness |

`format_paddle2_page` (`formatting.py`) maps Paddle `[[poly(4x2),(text,score)],...]` → `OCR_API_SPEC`
items: `{text, bbox:[x1,y1,x2,y2] px top-left, confidence, polygon TL→TR→BR→BL}`.

### Key config

| Env var | Default | Effect |
|---|---|---|
| `SHINRAI_OCR_DET_LIMIT` | `2880` | `det_limit_side_len` (`det_limit_type="max"`) |
| `SHINRAI_OCR_LANGS` | `japan,en` | language allowlist (`ALLOWED_PADDLE_LANGS`) |
| `SHINRAI_OCR_MAX_IMAGE_BYTES` | 64 MB | transport cap (`MAX_IMAGE_BYTES`) |

!!! warning "det_limit_side_len is JA-recall critical"
    The Paddle default `960` **near-zeroes** dense Japanese recall (0.058 vs **0.883** at 2880,
    finding B1). `use_angle_cls=True`. Do not lower `SHINRAI_OCR_DET_LIMIT` without re-running the
    JA eval gate.

!!! warning "Language allowlist prevents egress"
    A language outside `ALLOWED_PADDLE_LANGS` returns `400` — because an unknown language would
    trigger a **runtime model download**, which is egress (finding C5). `normalize_language`
    (`formatting.py`) maps `ja/jpn→japan`, `en/eng→en`, `zh→ch`, `ko→korean`.

### Concurrency & models

- Engines are **lazy-loaded + cached per language**; JA is warmed at lifespan boot. Each engine has
  a `threading.Lock` — PaddleOCR predictors are **not thread-safe**, and the lock is also a
  cross-tenant leak guard.
- `PIL.Image.MAX_IMAGE_PIXELS = 50M`.
- **Dockerfile**: `python:3.12-slim-bookworm` + `libgomp1 libgl1 libglib2.0-0`. The JA
  det/rec/cls models are **baked at BUILD time** as the runtime user → **zero runtime egress**.

## Unlimited-OCR GPU VLM — `unlimited-ocr/` (`:9010` host `9011`)

A long-document vision-language parser. Model: **`baidu/Unlimited-OCR`** — a 3B MoE R-SWA long-doc
VLM (MIT), loaded via `transformers` `AutoModel.from_pretrained(trust_remote_code=True, bf16)` on
CUDA.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/parse` | multipart `file` (pdf/png/jpg/webp/tiff) → `{"markdown":"<PAGE>\n...<PAGE>..."}` |
| GET | `/health` | `{status, model_loaded}` |

Inference: prompt `"<image>Multi page parsing."`; `infer_multi(temperature=0.0,
no_repeat_ngram_size=35, ngram_window=1024, image_size=1024, max_length=32768, save_results=False)`.
A single `_infer_lock` serializes inference. `_clean_markdown` strips grounding tags
`<|ref|>...<|det|>[box]<|/det|>`.

### Config

| Env var | Default | Effect |
|---|---|---|
| `UOCR_MODEL_DIR` | `/models/unlimited-ocr` | mounted weights dir |
| `UOCR_PDF_DPI` | `200` | PDF → image raster dpi |
| `UOCR_MAX_PAGES` | `60` | page cap |
| `UOCR_IMAGE_SIZE` | `1024` | inference image size |
| `UOCR_MAX_LENGTH` | `32768` | max generated tokens |

### Offline / read-only posture

- Weights are **mounted read-only** at `/models/unlimited-ocr`.
- `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` — no hub reachout at runtime.
- Base `nvidia/cuda:12.9.0-cudnn-runtime-ubuntu24.04`; `torch 2.10.0` / `torchvision 0.25.0` from
  the cu129 index; eager/SDPA attention (**no flash-attn** — RTX 6000 Ada, sm_89).

### The deliberate AGPL PyMuPDF isolation

!!! warning "Why AGPL PyMuPDF is allowed here — and nowhere else"
    Unlimited-OCR rasterizes PDF → images with **PyMuPDF (`fitz`)** at `UOCR_PDF_DPI=200`
    (`requirements.txt` pins `pymupdf==1.27.2.2`). PyMuPDF is **AGPL**. This is permitted **only**
    because Unlimited-OCR is a **separate service image**, outside the banned-deps-gated
    `shinrai_ingest` runtime tree. The sidecar itself bans PyMuPDF/poppler/ghostscript and uses
    `pypdfium2==5.9.0` as its *only* rasterizer/cropper — enforced by `tests/test_banned_deps.py`.
    Keep the two trees separate: never let `fitz` cross into `shinrai_ingest`.

## Failure modes

- PaddleOCR: unknown language → `400` (prevents download-egress); oversize transport → cap at
  `MAX_IMAGE_BYTES`. The sidecar's density gate turns a missing/failed OCR hop into
  `OcrUnavailable` `503` / `422`.
- Unlimited-OCR: bounded by `UOCR_MAX_PAGES`; serialized by `_infer_lock`. Runs offline, so a
  missing mounted weights dir fails at boot, not silently.

## Related

- [Ingest architecture — the bbox TRUST spine](../architecture/ingest.md)
- [Ingest service — how to run](ingest.md)
- [API — ingest endpoints (`/chunk-markdown`)](../api/ingest.md)
- [Pipeline — end-to-end ingest data flow](../pipelines/ingest.md)
- [Glossary](../glossary.md)
