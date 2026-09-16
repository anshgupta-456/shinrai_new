"""SHINRAI Unlimited-OCR MCP — the on-prem doc-processing service for ALL products.

Wraps baidu/Unlimited-OCR (3B MoE R-SWA long-document parser, MIT) behind the
`/v1/parse` contract the BE ingest lane already speaks (routes/ingest.ts →
SHINRAI_UNLIMITED_OCR_URL). One image or a multi-page PDF → structured Markdown
with `<PAGE>` markers between pages; the BE re-chunks it via the sidecar's pure
`/chunk-markdown` endpoint and indexes per (tenant, product) into that product's
own GBrain. Corporate, Education, and Factory all share THIS service through the
one shared ingest sidecar — separation stays at the namespace layer, never here.

Contract:
  POST /v1/parse   (multipart `file`; pdf/png/jpg/webp/tiff)
                   ->  {"markdown": "<PAGE>\n...\n<PAGE>\n..."}
  POST /v1/parse?grounding=true
                   ->  {"markdown": "...", "items": [{text, bbox, label, page, coord_space}]}
                   bbox is page-pixel xyxy (top-left). Default response is unchanged —
                   Corporate / Education ingest never see `items`.
  GET  /health     ->  {"status": "healthy", "model_loaded": bool, "grounding": true}

On-prem law: no egress at runtime (weights baked/mounted), the query/document
never leaves the box. The model runs on eager/SDPA attention (mha_eager R-SWA) —
no flash-attn dependency, so it runs on the RTX 6000 Ada (sm_89).
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from grounding import GROUNDING_PROMPT, PROMPT, parse_response

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("shinrai-unlimited-ocr")

MODEL_DIR = os.environ.get("UOCR_MODEL_DIR", "/models/unlimited-ocr")
MAX_LENGTH = int(os.environ.get("UOCR_MAX_LENGTH", "32768"))
PDF_DPI = int(os.environ.get("UOCR_PDF_DPI", "200"))
IMAGE_SIZE = int(os.environ.get("UOCR_IMAGE_SIZE", "1024"))  # multi-page = base mode (1024)
NGRAM_SIZE = int(os.environ.get("UOCR_NGRAM_SIZE", "35"))
NGRAM_WINDOW = int(os.environ.get("UOCR_NGRAM_WINDOW", "1024"))
MAX_UPLOAD_BYTES = int(os.environ.get("UOCR_MAX_UPLOAD_BYTES", str(64 * 1024 * 1024)))
MAX_PAGES = int(os.environ.get("UOCR_MAX_PAGES", "60"))
EAGER_LOAD = os.environ.get("UOCR_EAGER_LOAD", "1").strip().lower() not in {
    "0",
    "off",
    "false",
}

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}

# The model + tokenizer are heavy; load once and serialize inference (a single
# GPU context, one generate at a time — same discipline as the PaddleOCR server).
_model = None
_tokenizer = None
_load_lock = threading.Lock()
_infer_lock = threading.Lock()


def _load():
    global _model, _tokenizer
    if _model is not None:
        return
    with _load_lock:
        if _model is not None:
            return
        import torch
        from transformers import AutoModel, AutoTokenizer

        logger.info("loading Unlimited-OCR from %s (bf16, trust_remote_code)…", MODEL_DIR)
        tok = AutoTokenizer.from_pretrained(MODEL_DIR, trust_remote_code=True)
        model = AutoModel.from_pretrained(
            MODEL_DIR,
            trust_remote_code=True,
            use_safetensors=True,
            torch_dtype=torch.bfloat16,
        )
        _model = model.eval().cuda()
        _tokenizer = tok
        logger.info("Unlimited-OCR ready")


def _pdf_to_images(pdf_bytes: bytes) -> list[str]:
    import fitz  # PyMuPDF

    tmp_dir = tempfile.mkdtemp(prefix="uocr_pdf_")
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        n = min(doc.page_count, MAX_PAGES)
        mat = fitz.Matrix(PDF_DPI / 72, PDF_DPI / 72)
        paths = []
        for i in range(n):
            out = os.path.join(tmp_dir, f"page_{i + 1:04d}.png")
            doc.load_page(i).get_pixmap(matrix=mat).save(out)
            paths.append(out)
        return paths
    finally:
        doc.close()


def _image_to_path(data: bytes, ext: str) -> list[str]:
    tmp_dir = tempfile.mkdtemp(prefix="uocr_img_")
    out = os.path.join(tmp_dir, f"page_0001{ext or '.png'}")
    with open(out, "wb") as f:
        f.write(data)
    return [out]


def _to_images(data: bytes, filename: str) -> list[str]:
    lower = (filename or "").lower()
    ext = os.path.splitext(lower)[1]
    by_ext = {image_ext: (lambda e=image_ext: _image_to_path(data, e)) for image_ext in _IMAGE_EXTS}
    by_ext[".pdf"] = lambda: _pdf_to_images(data)
    try:
        return by_ext.get(ext, lambda: _pdf_to_images(data))()
    except Exception:
        return _image_to_path(data, ".png")


def _page_sizes(image_files: list[str]) -> tuple[tuple[int, int], ...]:
    from PIL import Image

    sizes = []
    for path in image_files:
        with Image.open(path) as image:
            sizes.append(image.size)
    return tuple(sizes)


def _infer(image_files: list[str], prompt: str) -> str:
    out_dir = tempfile.mkdtemp(prefix="uocr_out_")
    with _infer_lock:
        outputs, _tokens = _model.infer_multi(
            _tokenizer,
            prompt=prompt,
            image_files=image_files,
            output_path=out_dir,
            image_size=IMAGE_SIZE,
            max_length=MAX_LENGTH,
            no_repeat_ngram_size=NGRAM_SIZE,
            ngram_window=NGRAM_WINDOW,
            temperature=0.0,
            save_results=False,
        )
    return outputs or ""


def _parse(data: bytes, filename: str, grounding: bool = False) -> dict:
    _load()
    image_files = _to_images(data, filename)
    prompts = {False: PROMPT, True: GROUNDING_PROMPT}
    raw = _infer(image_files, prompts[bool(grounding)]) if image_files else ""
    sizes = _page_sizes(image_files) if image_files else ()
    return parse_response(raw, sizes, grounding=grounding)


app = FastAPI(title="shinrai-unlimited-ocr", version="0.1.0")


@app.on_event("startup")
def _eager_load() -> None:
    """Bring-up must leave model_loaded=true — do not wait for the first /v1/parse."""
    if not EAGER_LOAD:
        return
    try:
        _load()
    except Exception:  # noqa: BLE001 — surface in logs; /health stays honest
        logger.exception("eager Unlimited-OCR load failed")


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "model_loaded": _model is not None,
        "grounding": True,
    }


@app.post("/v1/parse")
async def parse(
    file: UploadFile = File(...),
    grounding: bool = Query(False),
):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large")
    try:
        body = await run_in_threadpool(
            _parse, data, file.filename or "upload.bin", grounding
        )
    except Exception as e:  # noqa: BLE001 — surface as 500, BE fails soft to deterministic
        logger.exception("parse failed")
        raise HTTPException(status_code=500, detail=f"parse failed: {e}")
    return body
