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

Two engine-free modules keep the contract testable without paddle/numpy (the ingest suite imports
them by path — `tests/test_ocr_server_contract.py`):

| Module | Owns |
|---|---|
| `formatting.py` | the **output** map: Paddle `[[poly(4x2),(text,score)],...]` → `OCR_API_SPEC` items `{text, bbox:[x1,y1,x2,y2] px top-left, confidence, polygon TL→TR→BR→BL}` |
| `imageprep.py` | the **input** resolution contract (`fit_for_detector`) + the coordinate map back (`rescale_items`) |

### Key config

| Env var | Default | Effect |
|---|---|---|
| `SHINRAI_OCR_DET_LIMIT` | `2880` | `det_limit_side_len` (`det_limit_type="max"`) — the downscale **cap** |
| `SHINRAI_OCR_MIN_SIDE` | `0` (off) | optional upscale **floor**; `1440` is the measured knee. Off by default — see below |
| `SHINRAI_OCR_LANGS` | `japan,en` | language allowlist (`ALLOWED_PADDLE_LANGS`) |
| `SHINRAI_OCR_MAX_IMAGE_BYTES` | 64 MB | transport cap (`MAX_IMAGE_BYTES`) |

### The resolution contract — a cap *and* a floor

!!! warning "det_limit_side_len is JA-recall critical"
    The Paddle default `960` **near-zeroes** dense Japanese recall (0.058 vs **0.883** at 2880,
    finding B1). `use_angle_cls=True`. Do not lower `SHINRAI_OCR_DET_LIMIT` without re-running the
    JA eval gate.

!!! info "…the cap only ever downscales — which is why the floor exists at all"
    PaddleOCR's `DetResizeForTest` with `limit_type="max"` computes `ratio = 1.0` whenever
    `max(h,w) <= limit`, so an **under-resolved** page reaches the detector at native size. A
    960×720 CAD drawing puts a `Ø120` callout at ~12 px and the reads corrupt characteristically
    (`Ø120` → `"20 mm"` / `"1 2D mm"`). `fit_for_detector` upscales the long side to
    `SHINRAI_OCR_MIN_SIDE` first. Measured on 24 drawings / 77 golden numbers — verbatim number
    recall by resulting long side:

    | 960 px (native) | **1440 px** | 1920 px | 2400 px | 2880 px |
    |---|---|---|---|---|
    | 53 % | **83 %** | 78 % | 81 % | 83 % |

    The curve saturates at 1440 — the knee, not the maximum. 3× costs 4× the pixels for the same
    recall and *regresses* thin-line drawings (LANCZOS rings on hairline geometry).

!!! danger "But it is OFF by default — that 53 %→83 % does not survive the pipeline"
    **A component-boundary win is not a pipeline win.** A/B on 72 drawings, floor `1440` vs off:

    | | floor off | floor 1440 |
    |---|---|---|
    | `dims` recall | 0.818 | **0.820** (+0.002 — *zero* extra correct dimensions) |
    | `dims` false positives | 85 | **132** (+47 extra *false* ones) |
    | `hole_count` | 77.8 % | 75.0 % |
    | macro-F1 | 84.5 % | 81.8 % |
    | **`geometry_ok`** | **26/71** | **26/72** — *the same 26 correct drawings* |

    The pipeline does not source dimensions from raw OCR text — the EUD/VLM does. Extra reads only
    add duplicate `dimensions[]` records, which the scorer counts as false positives (see
    [metrics](../evaluation/metrics.md#dims-double-counting)). The floor is also a **no-op on real
    inputs** — a 300 dpi A4 is 2480×3508, already far above 1440 — so it would only ever fire on the
    mis-rendered 960×720 synthetic corpus ([datasets](../evaluation/datasets.md)).

    Kept as a knob for a genuinely low-resolution corpus. **Enable only on an end-to-end A/B, never
    on a text-recall number alone.** Full account: `docs/factory_eval_results.md` §19.

!!! danger "Upscaling owes a coordinate debt — `rescale_items` pays it"
    Paddle reports coordinates in the space of the array it was handed; `OCR_API_SPEC` bboxes are in
    the space of the image the **caller** sent. Upscaling without inverting inflates every bbox by
    the scale factor, and the citation rectangle lands off the source — **silently corrupting the
    bbox TRUST spine**. This shipped once and cost the pipeline accuracy while *improving* OCR text
    recall (a 720 px-tall page returned a box at `y=948`). `fit_for_detector` therefore returns
    `(image, scale)` — a tuple so the debt cannot be forgotten — and the route ends with
    `rescale_items(format_paddle2_page(page), scale)`. Three regression tests pin it, including a
    round-trip property. **Any change to what this server returns needs a render-verified bbox
    overlay, not just a text-recall number.**

!!! info "The floor is not a substitute for render dpi"
    `fit_for_detector` keys on the **long side**, a proxy for glyph height (a bare PNG carries no
    physical size). A 150 dpi A4 raster is 1240×1754 — it clears the floor untouched while its 9 pt
    text still lands at ~19 px. That lane is governed by the sidecar's **render dpi** instead
    (dpi 150→300 lifted `s104` recall 0.293→0.858). Two dials, two lanes: the floor covers images
    arriving under-resolved, render dpi covers PDFs rasterised under-resolved.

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
