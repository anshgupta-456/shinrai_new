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
from orientation import (
    merge_orientation_reads,
    parse_orientations,
    rotate_ccw,
    unrotate_items,
)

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

# How many INDEPENDENT predictors may exist per language. One engine still serves one
# call at a time -- the lock above is not weakened, because it guards a real
# cross-request corruption -- but a second caller can be given a second predictor
# instead of queueing behind the first.
#
# DEFAULT 1, and that default is byte-identical to no pool at all: no replica is ever
# built, so every caller gets the same cached engine behind the same lock as before.
# Only a deployment that knows its callers are concurrent raises it.
#
# MEASURED 2026-09-20 on the Factory drawing lane: one page of a customer PDF cost 359
# OCR calls at ~3.75 s each, with the server pinned at ~105 % CPU -- one core of
# sixteen, while the client (region_refiner.WORKERS = 4) was asking for four at once.
# Sizing this to the caller's real concurrency is the whole point; more replicas than
# the caller has threads buys nothing and costs a predictor's memory each.
_POOL_SIZE_RAW = (os.environ.get("SHINRAI_OCR_ENGINE_POOL") or "").strip()
try:
    POOL_SIZE = max(1, int(_POOL_SIZE_RAW or 1))
except ValueError:
    POOL_SIZE = 1
#: Replica slots 1..POOL_SIZE-1 per language. Slot 0 stays in `_engines` /
#: `_engine_locks` above, untouched, so eviction and every existing test still see the
#: single cached engine they were written against.
_replicas: dict[str, list[tuple[object, threading.Lock]]] = {}


# Angle classifier is optional quality. On some CPU/OneDNN Paddle builds it
# hard-crashes mid-request with ``RuntimeError: could not execute a primitive``
# (H200 2026-08-11) — LiteParse then surfaces "error decoding response body"
# and single-page image ingest fails closed 422. Default OFF; opt in via env.
# Extra DETECTION passes on quarter-turned copies of the page, folded back into one
# item list (orientation.py). Engineering drawings dimension their vertical extents
# with vertical text and rotated callouts read at 14% (7/50) on the real crop val set
# — CADIMPROVEMENTPLAN §3.2. This is the deterministic alternative to the angle
# classifier below: it fixes DETECTION (the callout the detector never found) rather
# than classifying a line that was already found, and it cannot hit the OneDNN crash.
#
# DEFAULT OFF, and off is a real default, not a shrug: each extra angle is another
# full detector pass over the page, so a 3-angle sweep triples OCR wall-clock for
# every consumer of this one server — including the ones (Education scans, corporate
# ingest) whose text is upright and who would pay the whole cost for nothing. The
# Factory drawing lane asks for the sweep per request instead.
ORIENTATIONS = parse_orientations(os.environ.get("SHINRAI_OCR_ORIENTATIONS", "0"))
USE_ANGLE_CLS = os.environ.get("SHINRAI_OCR_USE_ANGLE_CLS", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

#: Paddle IR (graph) optimisation. ON by default so the Linux/Docker lane is exactly
#: what it was. MEASURED 2026-09-10 on a Windows host with paddlepaddle 3.3.1: the IR
#: passes fuse conv into `fused_conv2d`, which then throws on EVERY /ocr
#:   NotFoundError: OneDnnContext does not have the input Filter ... <fused_conv2d>
#: while /health stays 200 — the same silent shape as the missing-setuptools outage.
#: Two things do NOT fix it: FLAGS_use_mkldnn=0 (PaddleOCR builds the predictor itself)
#: and enable_mkldnn (already False by default — oneDNN was never the trigger, the
#: fusion was). PaddleOCR then hardcodes `config.switch_ir_optim(True)` and ignores its
#: own --ir_optim arg, so the only seam is the Config class. Set SHINRAI_OCR_IR_OPTIM=0
#: to run this server on a Windows host.
IR_OPTIM = os.environ.get("SHINRAI_OCR_IR_OPTIM", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)


def _pin_ir_optim_off() -> None:
    """Force switch_ir_optim(False) for every predictor PaddleOCR builds.

    Loud on failure: a rescue that quietly does not apply would leave the lane
    returning 500 on every page with /health still green, which is the exact
    failure this guard exists to end.
    """
    from paddle import inference

    cfg = inference.Config
    if getattr(cfg, "_shinrai_ir_pinned", False):
        return
    original = cfg.switch_ir_optim

    def pinned(self, *_args, **_kwargs):
        return original(self, False)

    cfg.switch_ir_optim = pinned
    cfg._shinrai_ir_pinned = True
    logger.info("paddle IR optimisation pinned OFF (SHINRAI_OCR_IR_OPTIM=0)")


def _get_engine(paddle_lang: str):
    with _engines_guard:
        if paddle_lang not in _engines:
            _engines[paddle_lang] = _build_engine(paddle_lang)
            _engine_locks[paddle_lang] = threading.Lock()
        primary = (_engines[paddle_lang], _engine_locks[paddle_lang])
    return _idle_slot(paddle_lang, primary)


def _build_engine(paddle_lang: str):
    if not IR_OPTIM:
        _pin_ir_optim_off()
    from paddleocr import PaddleOCR  # heavy import deferred to first use

    gpu = _use_gpu()
    logger.info(
        "loading PaddleOCR lang=%s det_limit_side_len=%d use_angle_cls=%s use_gpu=%s",
        paddle_lang,
        DET_LIMIT_SIDE_LEN,
        USE_ANGLE_CLS,
        gpu,
    )
    return PaddleOCR(
        lang=paddle_lang,
        use_angle_cls=USE_ANGLE_CLS,
        det_limit_side_len=DET_LIMIT_SIDE_LEN,
        det_limit_type="max",
        use_gpu=gpu,
        show_log=False,
    )


def _use_gpu() -> bool:
    """Ask the installed Paddle, do not assume the image.

    `auto` (the default) means the CPU image stays CPU with no setting anywhere, and the
    CUDA image uses the card the moment it is deployed. Forcing it on with a CPU build
    would raise at predictor construction, which is a worse failure than being slow, so
    an explicit 1 is still checked against the build.
    """
    stated = (os.environ.get("SHINRAI_OCR_USE_GPU") or "auto").strip().lower()
    if stated in ("0", "false", "no", "off"):
        return False
    try:
        import paddle

        compiled = bool(paddle.is_compiled_with_cuda())
    except Exception:  # paddle absent or too old to ask — behave as the CPU build
        compiled = False
    if stated in ("1", "true", "yes", "on") and not compiled:
        logger.warning("SHINRAI_OCR_USE_GPU=%s but this Paddle has no CUDA — staying on CPU", stated)
    return compiled


def _idle_slot(paddle_lang: str, primary):
    """The cached engine when it is free, else a replica that is — never a shared one.

    Best effort on purpose. `locked()` can go stale between the test and the caller's
    `with lock`, and the only cost of losing that race is waiting on a busy engine,
    which is exactly what every caller did before this existed. What it must never do
    is hand the SAME predictor to two threads, and it cannot: each slot keeps its own
    lock and `_ocr_locked` still takes it.
    """
    if POOL_SIZE == 1 or not primary[1].locked():
        return primary
    with _engines_guard:
        slots = _replicas.setdefault(paddle_lang, [])
        for slot in slots:
            if not slot[1].locked():
                return slot
        if len(slots) + 1 >= POOL_SIZE:  # +1: the cached engine is a slot too
            return primary
        logger.info(
            "PaddleOCR lang=%s busy — building replica %d of %d",
            paddle_lang, len(slots) + 2, POOL_SIZE,
        )
        slots.append((_build_engine(paddle_lang), threading.Lock()))
        return slots[-1]


#: The OneDNN failure that poisons a predictor. Measured on H200 (2026-09-04): the
#: `japan` engine threw this once at 19:13 the previous evening, after a run of 200s,
#: and then failed 12 of its next 21 requests — page-dependent, deterministic per
#: page, while the separately cached `en` engine stayed healthy. The process had been
#: up since 18:12; nothing about the pages had changed. A predictor that has thrown
#: this is not trusted again: it is evicted and rebuilt.
_POISON_MARKER = "could not execute a primitive"


def _evict_engine(paddle_lang: str) -> None:
    with _engines_guard:
        _engines.pop(paddle_lang, None)
        _engine_locks.pop(paddle_lang, None)
        # Replicas go too. The poisoned predictor may BE one of them -- the caller only
        # knows the language -- and a rebuilt slot 0 would not save a request that is
        # later handed the replica that is still poisoned. Over-eviction costs a lazy
        # rebuild; under-eviction costs wrong readings, which is the fault this whole
        # path exists to stop.
        _replicas.pop(paddle_lang, None)


def _ocr_locked(paddle_lang: str, array):
    """One OCR call on the cached engine — rebuilt and retried ONCE if it is poisoned.

    A single retry, not a loop: if a freshly built engine fails the same way on the
    same page, the page (or the build) is the problem and the caller gets the error.
    """
    engine, lock = _get_engine(paddle_lang)
    try:
        with lock:  # serialize: the predictor holds mutable per-call state
            # cls=False when angle model is disabled — avoids the classifier path
            # that OneDNN can crash on even if the engine was built with cls=True.
            return engine.ocr(array, cls=USE_ANGLE_CLS)
    except RuntimeError as exc:
        if _POISON_MARKER not in str(exc):
            raise
        logger.warning(
            "PaddleOCR lang=%s threw %r — evicting the engine and retrying once on a fresh one",
            paddle_lang, _POISON_MARKER,
        )
        _evict_engine(paddle_lang)
        engine, lock = _get_engine(paddle_lang)
        with lock:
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
async def ocr_endpoint(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    orientations: str = Form(default=""),
):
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

    # Per-request sweep wins over the server default, so the Factory drawing lane can
    # pay for rotated detection without charging every other consumer for it.
    angles = parse_orientations(orientations) if orientations.strip() else ORIENTATIONS

    try:
        raw = await run_in_threadpool(_ocr_locked, paddle_lang, array)
    except Exception:
        logger.exception("OCR failed")
        raise HTTPException(status_code=500, detail="OCR processing failed")

    page = raw[0] if isinstance(raw, list) and raw else raw
    items = format_paddle2_page(page)

    if len(angles) > 1:
        # The rotated passes are additive and individually fail-soft: one angle that
        # errors must not lose the upright read we already have. Coordinates come back
        # in DETECTOR space (fitted), which is what unrotate_items is given and what
        # rescale_items below still expects — the two mappings compose in that order.
        sweeps = [items]
        for angle in angles[1:]:
            try:
                turned = np.array(rotate_ccw(fitted, angle))
                turned_raw = await run_in_threadpool(_ocr_locked, paddle_lang, turned)
                turned_page = turned_raw[0] if isinstance(turned_raw, list) and turned_raw else turned_raw
                sweeps.append(
                    unrotate_items(
                        format_paddle2_page(turned_page),
                        angle,
                        width=fitted.width,
                        height=fitted.height,
                    )
                )
            except Exception:
                logger.exception("orientation %d pass failed — keeping the others", angle)
        items = merge_orientation_reads(sweeps)
        logger.info("orientation sweep %s -> %d items", angles, len(items))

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
