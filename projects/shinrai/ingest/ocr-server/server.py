"""SHINRAI OCR server — OCR_API_SPEC.md implemented verbatim (INGEST-PLAN step 7).

ONE server, two consumers: LiteParse per-page OCR (``ocr_server_url``) and,
later, the Education scan path — the contract is the shared seam, nothing
LiteParse-specific.

Engine: PaddleOCR-jpn 2.10.0 with **det_limit_side_len=2880** (G0 B1: the
default 960 downscales dense JP pages to near-zero recall — 0.058 vs 0.883).
CPU-only by design (no GPU/VRAM contention with the 26B). Models are baked
into the image at BUILD time as the runtime user — zero runtime egress (C5).

Run: uvicorn server:app --host 127.0.0.1 --port 8829
"""
from __future__ import annotations

import io
import logging
import os
import threading
from contextlib import asynccontextmanager

import numpy as np
import PIL.Image
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from formatting import format_paddle2_page, normalize_language

logger = logging.getLogger("shinrai-ocr")

DET_LIMIT_SIDE_LEN = int(os.environ.get("SHINRAI_OCR_DET_LIMIT", "2880"))
# Loopback-only hop fed by the sidecar's already-pixel-guarded renders. A
# legitimate 50 MPix page can be a 20–60 MB PNG, so 20 MB starved real scans
# (27/80 NDL pages 400'd → sidecar 500, 2026-06-12). Pixel budget stays the
# memory guard; this cap is transport sanity only.
MAX_IMAGE_BYTES = int(os.environ.get("SHINRAI_OCR_MAX_IMAGE_BYTES", str(64 * 1024 * 1024)))
# mirror of the sidecar's pixel budget — this server renders nothing, but a
# hostile/huge image must not OOM the decoder either
PIL.Image.MAX_IMAGE_PIXELS = 50_000_000

# Zero-egress allowlist (defends C5): only languages whose models are BAKED
# into the image at build time may be requested. Any other code would make
# PaddleOCR download a model at runtime — an egress violation — so it is
# rejected 400 instead. Keep in lockstep with the Dockerfile bake step.
ALLOWED_PADDLE_LANGS = frozenset(
    os.environ.get("SHINRAI_OCR_LANGS", "japan,en").split(",")
)

_engines: dict[str, object] = {}
# PaddleOCR predictors are NOT thread-safe — concurrent .ocr() on one engine
# corrupts/leaks results across requests (cross-tenant). Serialize per engine.
_engine_locks: dict[str, threading.Lock] = {}
_engines_guard = threading.Lock()


def _get_engine(paddle_lang: str):
    with _engines_guard:
        if paddle_lang not in _engines:
            from paddleocr import PaddleOCR  # heavy import deferred to first use

            logger.info(
                "loading PaddleOCR lang=%s det_limit_side_len=%d", paddle_lang, DET_LIMIT_SIDE_LEN
            )
            _engines[paddle_lang] = PaddleOCR(
                lang=paddle_lang,
                use_angle_cls=True,
                det_limit_side_len=DET_LIMIT_SIDE_LEN,
                det_limit_type="max",
                show_log=False,
            )
            _engine_locks[paddle_lang] = threading.Lock()
        return _engines[paddle_lang], _engine_locks[paddle_lang]


def _ocr_locked(paddle_lang: str, array):
    engine, lock = _get_engine(paddle_lang)
    with lock:  # serialize: the predictor holds mutable per-call state
        return engine.ocr(array)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # warm the JA engine at boot so the first request isn't a cold start
    try:
        await run_in_threadpool(_get_engine, "japan")
    except Exception:
        logger.exception("JA engine warmup failed — first request will retry")
    yield


app = FastAPI(lifespan=lifespan)


@app.post("/ocr")
async def ocr_endpoint(file: UploadFile = File(...), language: str = Form(default="en")):
    paddle_lang = normalize_language(language)
    if paddle_lang not in ALLOWED_PADDLE_LANGS:
        # reject rather than let PaddleOCR download a model at runtime (egress)
        raise HTTPException(
            status_code=400,
            detail=f"language not available on-prem (allowed: {sorted(ALLOWED_PADDLE_LANGS)})",
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="image too large")
    try:
        image = PIL.Image.open(io.BytesIO(data))
        if image.mode != "RGB":
            image = image.convert("RGB")
        array = np.array(image)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"invalid image: {e}")

    try:
        raw = await run_in_threadpool(_ocr_locked, paddle_lang, array)
    except Exception:
        logger.exception("OCR failed")
        raise HTTPException(status_code=500, detail="OCR processing failed")

    page = raw[0] if isinstance(raw, list) and raw else raw
    return {"results": format_paddle2_page(page)}


@app.get("/health")
def health():
    return {"status": "healthy"}
