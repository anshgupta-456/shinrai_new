"""SHINRAI Unlimited-OCR MCP — the on-prem doc-processing service for ALL products.

Wraps baidu/Unlimited-OCR (3B MoE R-SWA long-document parser, MIT) behind the
`/v1/parse` contract the BE ingest lane already speaks (routes/ingest.ts →
SHINRAI_UNLIMITED_OCR_URL). One image or a multi-page PDF → structured Markdown
with `<PAGE>` markers between pages; the BE re-chunks it via the sidecar's pure
`/chunk-markdown` endpoint and indexes per (tenant, product) into that product's
own GBrain. Corporate, Education, and Factory all share THIS service through the
one shared ingest sidecar — separation stays at the namespace layer, never here.

Contract:
  POST /v1/parse   (multipart `file`; pdf/png/jpg/webp/tiff)  ->  {"markdown": "<PAGE>\n...\n<PAGE>\n..."}
  GET  /health     ->  {"status": "healthy", "model_loaded": bool}

On-prem law: no egress at runtime (weights baked/mounted), the query/document
never leaves the box. The model runs on eager/SDPA attention (mha_eager R-SWA) —
no flash-attn dependency, so it runs on the RTX 6000 Ada (sm_89).
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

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
PROMPT = "<image>Multi page parsing."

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


# The model emits grounding tags inline — <|ref|>label<|/ref|><|det|>[box]<|/det|>
# and bare <|det|>label [box]<|/det|> prefixes. infer_multi only strips these in
# its save_results branch (which we don't use — it also writes cropped images to
# disk). Reproduce the strip here so /v1/parse returns clean Markdown/text: drop
# the tag spans (keep the surrounding content), then the model's LaTeX fixups.
_REF_DET = re.compile(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", re.DOTALL)
_DET = re.compile(r"<\|det\|>.*?<\|/det\|>", re.DOTALL)


def _clean_markdown(md: str) -> str:
    if not md:
        return md
    md = _REF_DET.sub("", md)
    md = _DET.sub("", md)
    md = md.replace("\\coloneqq", ":=").replace("\\eqqcolon", "=:")
    md = re.sub(r"\[Non-Text\]", "", md, flags=re.IGNORECASE)
    # collapse the blank lines the tag removal can leave behind, per page block
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def _parse(data: bytes, filename: str) -> str:
    _load()
    lower = (filename or "").lower()
    ext = os.path.splitext(lower)[1]
    if lower.endswith(".pdf"):
        image_files = _pdf_to_images(data)
    elif ext in _IMAGE_EXTS:
        image_files = _image_to_path(data, ext)
    else:
        # Let PyMuPDF try (it opens many formats); else treat as a single image.
        try:
            image_files = _pdf_to_images(data)
        except Exception:
            image_files = _image_to_path(data, ".png")
    if not image_files:
        return ""

    out_dir = tempfile.mkdtemp(prefix="uocr_out_")
    with _infer_lock:  # one generate at a time on the single GPU context
        outputs, _tokens = _model.infer_multi(
            _tokenizer,
            prompt=PROMPT,
            image_files=image_files,
            output_path=out_dir,
            image_size=IMAGE_SIZE,
            max_length=MAX_LENGTH,
            no_repeat_ngram_size=NGRAM_SIZE,
            ngram_window=NGRAM_WINDOW,
            temperature=0.0,
            save_results=False,
        )
    md = outputs or ""
    # Strip grounding tags per page so downstream chunking sees clean text (the
    # BE adapter splits on <PAGE>, so clean each page block and rejoin).
    if "<PAGE>" in md:
        pages = [p for p in md.split("<PAGE>")]
        cleaned = [_clean_markdown(p) for p in pages]
        md = "<PAGE>\n" + "\n<PAGE>\n".join(c for c in cleaned if c)
    else:
        md = _clean_markdown(md)
        if md:
            md = "<PAGE>\n" + md
    return md


app = FastAPI(title="shinrai-unlimited-ocr", version="0.1.0")


@app.on_event("startup")
def _eager_load() -> None:
    """Bring-up must leave model_loaded=true — do not wait for the first /v1/parse."""
    try:
        _load()
    except Exception:  # noqa: BLE001 — surface in logs; /health stays honest
        logger.exception("eager Unlimited-OCR load failed")


@app.get("/health")
def health():
    return {"status": "healthy", "model_loaded": _model is not None}


@app.post("/v1/parse")
async def parse(file: UploadFile = File(...)):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large")
    try:
        md = await run_in_threadpool(_parse, data, file.filename or "upload.bin")
    except Exception as e:  # noqa: BLE001 — surface as 500, BE fails soft to deterministic
        logger.exception("parse failed")
        raise HTTPException(status_code=500, detail=f"parse failed: {e}")
    return {"markdown": md}
