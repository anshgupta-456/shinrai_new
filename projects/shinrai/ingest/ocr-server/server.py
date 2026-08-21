"""SHINRAI OCR server — OCR_API_SPEC.md implemented verbatim (INGEST-PLAN step 7).

ONE server, two consumers: LiteParse per-page OCR (``ocr_server_url``) and,
later, the Education scan path — the contract is the shared seam, nothing
LiteParse-specific.

Engine: PaddleOCR-jpn 2.10.0 with **det_limit_side_len=2880** (G0 B1: the
default 960 downscales dense JP pages to near-zero recall — 0.058 vs 0.883)
and a **1440px upscale floor** (see imageprep.fit_for_detector).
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

from formatting import (
    format_paddle2_page,
    normalize_language,
    pick_latin_result,
    prefers_latin_engine,
)
from imageprep import fit_for_detector, rescale_items

logger = logging.getLogger("shinrai-ocr")

DET_LIMIT_SIDE_LEN = int(os.environ.get("SHINRAI_OCR_DET_LIMIT", "2880"))
# Optional FLOOR for that cap — det_limit_side_len only ever downscales, so an
# under-resolved page reaches the detector at native size.
# DEFAULT OFF (0): raising OCR text recall 53%->83% on the synthetic corpus
# bought the PIPELINE nothing — A/B at 72 drawings, floor 1440 vs off:
#   dims recall 0.820 vs 0.818 (+0.002) · dims fp 132 vs 85 (+47!)
#   hole_count 75.0% vs 77.8% · macro_f1 81.8% vs 84.5% · geometry_ok 26 vs 26
# i.e. ZERO extra correct dimensions, 47 extra false ones, the same 26 correct
# drawings. The pipeline does not source dims from raw OCR text; the extra reads
# only add duplicate dimensions[] records. It is also a no-op on real inputs (a
# 300dpi A4 is 2480x3508, already above any sane floor), so it would only ever
# fire on the mis-rendered 960x720 synthetic corpus. Kept as a knob for a real
# low-resolution corpus; enable only with an end-to-end A/B, never on a text-
# recall number alone. Rationale: imageprep.fit_for_detector, report §19.
MIN_SIDE_LEN = int(os.environ.get("SHINRAI_OCR_MIN_SIDE", "0"))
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
# language="auto": OCR with the primary engine, then re-read with the Latin
# engine when the page came back with no Japanese script (PaddleOCR-japan
# transliterates Latin glyphs into kana/kanji lookalikes at high confidence —
# formatting.prefers_latin_engine). Degrades to the primary engine alone when
# the Latin model is not in the allowlist, so a JA-only deployment is
# byte-identical to before.
AUTO_PRIMARY_LANG = os.environ.get("SHINRAI_OCR_PRIMARY_LANG", "japan").strip().lower()
AUTO_LATIN_LANG = os.environ.get("SHINRAI_OCR_LATIN_LANG", "en").strip().lower()

_engines: dict[str, object] = {}
# Engines whose models are absent (an offline box that never downloaded the
# Latin pack): remember the failure so an auto page does not pay the load
# timeout again on every request.
_engines_unavailable: set[str] = set()
# PaddleOCR predictors are NOT thread-safe — concurrent .ocr() on one engine
# corrupts/leaks results across requests (cross-tenant). Serialize per engine.
_engine_locks: dict[str, threading.Lock] = {}
_engines_guard = threading.Lock()


# Angle classifier is optional quality. On some CPU/OneDNN Paddle builds it
# hard-crashes mid-request with ``RuntimeError: could not execute a primitive``
# (H200 2026-08-11) — LiteParse then surfaces "error decoding response body"
# and single-page image ingest fails closed 422. Default OFF; opt in via env.
USE_ANGLE_CLS = os.environ.get("SHINRAI_OCR_USE_ANGLE_CLS", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)


def _get_engine(paddle_lang: str):
    with _engines_guard:
        if paddle_lang not in _engines:
            from paddleocr import PaddleOCR  # heavy import deferred to first use

            logger.info(
                "loading PaddleOCR lang=%s det_limit_side_len=%d use_angle_cls=%s",
                paddle_lang,
                DET_LIMIT_SIDE_LEN,
                USE_ANGLE_CLS,
            )
            _engines[paddle_lang] = PaddleOCR(
                lang=paddle_lang,
                use_angle_cls=USE_ANGLE_CLS,
                det_limit_side_len=DET_LIMIT_SIDE_LEN,
                det_limit_type="max",
                show_log=False,
            )
            _engine_locks[paddle_lang] = threading.Lock()
        return _engines[paddle_lang], _engine_locks[paddle_lang]


def _ocr_locked(paddle_lang: str, array):
    engine, lock = _get_engine(paddle_lang)
    with lock:  # serialize: the predictor holds mutable per-call state
        # cls=False when angle model is disabled — avoids the classifier path
        # that OneDNN can crash on even if the engine was built with cls=True.
        return engine.ocr(array, cls=USE_ANGLE_CLS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # warm one engine at boot so the first request isn't a cold start
    warmup = os.environ.get("SHINRAI_OCR_WARMUP", "japan").strip().lower()
    if warmup and warmup not in ("0", "off", "none"):
        try:
            await run_in_threadpool(_get_engine, warmup)
        except Exception:
            logger.exception("OCR engine warmup failed (%s) — first request will retry", warmup)
    yield


app = FastAPI(lifespan=lifespan)


@app.post("/ocr")
async def ocr_endpoint(file: UploadFile = File(...), language: str = Form(default="en")):
    paddle_lang = normalize_language(language)
    auto = paddle_lang == "auto"
    if auto:
        paddle_lang = AUTO_PRIMARY_LANG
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
        fitted, scale = fit_for_detector(
            image, min_side=MIN_SIDE_LEN, max_side=DET_LIMIT_SIDE_LEN
        )
        array = np.array(fitted)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"invalid image: {e}")

    try:
        raw = await run_in_threadpool(_ocr_locked, paddle_lang, array)
    except Exception:
        logger.exception("OCR failed")
        raise HTTPException(status_code=500, detail="OCR processing failed")

    page = raw[0] if isinstance(raw, list) and raw else raw
    items = format_paddle2_page(page)

    if (
        auto
        and AUTO_LATIN_LANG in ALLOWED_PADDLE_LANGS
        and AUTO_LATIN_LANG not in _engines_unavailable
        and prefers_latin_engine(items)
    ):
        try:
            latin_raw = await run_in_threadpool(_ocr_locked, AUTO_LATIN_LANG, array)
            latin_page = latin_raw[0] if isinstance(latin_raw, list) and latin_raw else latin_raw
            items, used_latin = pick_latin_result(items, format_paddle2_page(latin_page))
            logger.info(
                "auto language: page has no JA script — %s engine %s",
                AUTO_LATIN_LANG,
                "kept" if used_latin else "discarded (poor coverage)",
            )
        except Exception:
            # a missing/failed Latin model must never fail the page
            _engines_unavailable.add(AUTO_LATIN_LANG)
            logger.exception("auto language: %s pass failed — keeping %s",
                             AUTO_LATIN_LANG, paddle_lang)

    # back to the CALLER's pixel space — Paddle reported in detector space
    return {"results": rescale_items(items, scale)}


@app.get("/health")
def health():
    return {"status": "healthy"}
