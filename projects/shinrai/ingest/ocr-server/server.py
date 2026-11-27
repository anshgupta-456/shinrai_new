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
import itertools
import logging
import os
import threading
from contextlib import asynccontextmanager

import numpy as np
import PIL.Image
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from formatting import (
    format_paddle2_page,
    fuse_spacing,
    normalize_language,
    pick_latin_result,
    prefers_latin_engine,
    repair_currency,
    respace_punctuation,
)
import numreread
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


# Engines per language IN THIS PROCESS. One PaddleOCR predictor is not thread-safe, so each engine takes one page at a time.
# DEFAULT 1, and more does not help: MEASURED on the model box (2026-10-18) 3 engines in one process read 9 pages in 16.4 s against
# 15.5 s for one engine — they ran at the same time but each got 3x slower, so nothing was gained. 3 separate PROCESSES read the same
# work 2.3x faster. For parallel pages run several processes behind balancer.py (SHINRAI_OCR_REPLICAS in ops/shinrai-box-plane-up.sh).
# Slot 0 is keyed by the bare language ("japan"), further slots "japan#1", "japan#2".
ENGINE_POOL = max(1, int(os.environ.get("SHINRAI_OCR_ENGINES", "1") or "1"))
_slot_turn = itertools.count()


def _slot_keys(paddle_lang: str) -> list[str]:
    return [paddle_lang] + [f"{paddle_lang}#{i}" for i in range(1, ENGINE_POOL)]


# Memory/speed knobs of the PaddleOCR predictor, set only when the environment names them (unset = PaddleOCR's own default).
# SHINRAI_OCR_REC_BATCH: text lines recognised per batch (PaddleOCR's default is 6); SHINRAI_OCR_CPU_THREADS: threads per predictor (default 10).
# MEASURED on the model box (2026-10-19, English engine, four real pages): batch 1 holds the process at 5.8 GB instead of 10.0 GB, reads the
# same text (99.6-100% identical) and is 0-20% slower on dense pages. Not helpful: threads (no change), IR optimisation off (-1.7 GB but 4x slower),
# a smaller detector size (more memory), rounding line widths to fewer shapes (no change). The bring-up script sets batch 1.
_TUNING: dict = {
    key: int(os.environ[env])
    for key, env in (("rec_batch_num", "SHINRAI_OCR_REC_BATCH"), ("cpu_threads", "SHINRAI_OCR_CPU_THREADS"))
    if os.environ.get(env, "").strip().isdigit()
}


def _get_engine(slot: str):
    paddle_lang = slot.split("#", 1)[0]
    with _engines_guard:
        if slot not in _engines:
            if not IR_OPTIM:
                _pin_ir_optim_off()
            from paddleocr import PaddleOCR  # heavy import deferred to first use


            logger.info(
                "loading PaddleOCR slot=%s lang=%s det_limit_side_len=%d use_angle_cls=%s",
                slot,
                paddle_lang,
                DET_LIMIT_SIDE_LEN,
                USE_ANGLE_CLS,
            )
            _engines[slot] = PaddleOCR(
                lang=paddle_lang,
                use_angle_cls=USE_ANGLE_CLS,
                det_limit_side_len=DET_LIMIT_SIDE_LEN,
                det_limit_type="max",
                show_log=False,
                **_TUNING,
            )
            _engine_locks[slot] = threading.Lock()
        return _engines[slot], _engine_locks[slot]


def _checkout(paddle_lang: str):
    """A free engine of this language with its lock HELD → (slot, engine, lock).

    A free built slot first; else the first slot not built yet; else wait on slots in turn (all busy, all built).
    """
    keys = _slot_keys(paddle_lang)
    unbuilt = None
    for key in keys:
        with _engines_guard:
            engine = _engines.get(key)
            lock = _engine_locks.get(key)
        if engine is None:
            unbuilt = unbuilt or key
        elif lock.acquire(blocking=False):
            return key, engine, lock
    key = unbuilt or keys[next(_slot_turn) % len(keys)]
    engine, lock = _get_engine(key)
    lock.acquire()
    return key, engine, lock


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


def _ocr_locked(paddle_lang: str, array):
    """One OCR call on the cached engine — rebuilt and retried ONCE if it is poisoned.

    A single retry, not a loop: if a freshly built engine fails the same way on the
    same page, the page (or the build) is the problem and the caller gets the error.
    """
    slot, engine, lock = _checkout(paddle_lang)
    try:
        try:
            # one caller per engine: the predictor holds mutable per-call state.
            # cls=False when angle model is disabled — avoids the classifier path
            # that OneDNN can crash on even if the engine was built with cls=True.
            return engine.ocr(array, cls=USE_ANGLE_CLS)
        finally:
            lock.release()
    except RuntimeError as exc:
        if _POISON_MARKER not in str(exc):
            raise
        logger.warning(
            "PaddleOCR slot=%s threw %r — evicting the engine and retrying once on a fresh one",
            slot, _POISON_MARKER,
        )
        _evict_engine(slot)
        engine, lock = _get_engine(slot)
        with lock:
            return engine.ocr(array, cls=USE_ANGLE_CLS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # warm one engine at boot so the first request isn't a cold start
    warmup = os.environ.get("SHINRAI_OCR_WARMUP", "japan").strip().lower()
    if warmup and warmup not in ("0", "off", "none"):
        try:
            for slot in _slot_keys(warmup):
                await run_in_threadpool(_get_engine, slot)
        except Exception:
            logger.exception("OCR engine warmup failed (%s) — first request will retry", warmup)
    yield


app = FastAPI(lifespan=lifespan)

# ── memory ceiling ───────────────────────────────────────────────────────────────────────────────────────────────────────
# MEASURED on the model box (2026-10-18): a process grows to 12-15 GB after a few real English pages and to 30-37 GB after ~100 mixed
# pages (the English engine is the heavy one; malloc/allocator settings did not change it). Past SHINRAI_OCR_MAX_RSS_MB (0 = off) the
# process stops taking pages (503 + X-OCR-Draining, which balancer.py sends to another replica), finishes what it has, and exits;
# run_replica.sh starts a fresh one. A page is never cut off: the exit waits for the last in-flight page. Linux only (/proc).
MAX_RSS_MB = int(os.environ.get("SHINRAI_OCR_MAX_RSS_MB", "16384") or "0")
# A number whose commas the page-wide read lost is read again as a close-up (numreread.py). At most this many numbers per page.
NUMBER_REREAD = os.environ.get("SHINRAI_OCR_NUMBER_REREAD", "1").strip().lower() not in ("0", "false", "no", "off")
NUMBER_REREAD_MAX = int(os.environ.get("SHINRAI_OCR_NUMBER_REREAD_MAX", "10") or "10")
_gate = threading.Lock()
_inflight = 0
_draining = False


def _rss_mb() -> int | None:
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def _exit_now() -> None:
    os._exit(0)


def _admit() -> bool:
    """Take one page, unless this process is draining."""
    global _inflight
    with _gate:
        if _draining:
            return False
        _inflight += 1
        return True


def _finished() -> None:
    """A page is done: past the memory ceiling the process starts draining, and exits once nothing is in flight."""
    global _inflight, _draining
    with _gate:
        _inflight -= 1
        if not _draining and MAX_RSS_MB > 0:
            rss = _rss_mb()
            if rss is not None and rss > MAX_RSS_MB:
                _draining = True
                logger.warning("OCR process at %d MB (limit %d MB): draining, then restarting", rss, MAX_RSS_MB)
        if _draining and _inflight == 0:
            timer = threading.Timer(1.0, _exit_now)  # a second for the last response to leave
            timer.daemon = True
            timer.start()


@app.post("/ocr")
async def ocr_endpoint(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    orientations: str = Form(default=""),
):
    if not _admit():
        return JSONResponse({"detail": "OCR replica is restarting (memory limit)"}, status_code=503, headers={"X-OCR-Draining": "1"})
    try:
        return await _ocr_page(file, language, orientations)
    finally:
        _finished()


async def _ocr_page(file: UploadFile, language: str, orientations: str):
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

    read_lang = paddle_lang  # the engine whose text the items hold (the Latin engine when its read was kept)
    if (
        auto
        and AUTO_LATIN_LANG in ALLOWED_PADDLE_LANGS
        and AUTO_LATIN_LANG not in _engines_unavailable
        and prefers_latin_engine(items)
    ):
        try:
            latin_raw = await run_in_threadpool(_ocr_locked, AUTO_LATIN_LANG, array)
            latin_page = latin_raw[0] if isinstance(latin_raw, list) and latin_raw else latin_raw
            primary_items = items
            items, used_latin = pick_latin_result(primary_items, format_paddle2_page(latin_page))
            if used_latin:
                read_lang = AUTO_LATIN_LANG
                # the Latin read's characters, the primary read's word spacing (formatting.fuse_spacing)
                items = fuse_spacing(items, primary_items)
            items = [{**i, "text": repair_currency(respace_punctuation(str(i.get("text", ""))))} for i in items]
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

    if NUMBER_REREAD:
        try:
            items = await _reread_numbers(items, fitted, read_lang)
        except Exception:
            logger.exception("number re-read failed — keeping the page as read")

    # back to the CALLER's pixel space — Paddle reported in detector space
    return {"results": rescale_items(items, scale)}


def _close_up_text(image, lang: str) -> str:
    raw = _ocr_locked(lang, np.array(image))
    page = raw[0] if isinstance(raw, list) and raw else raw
    return " ".join(str(i.get("text", "")) for i in format_paddle2_page(page))


async def _reread_numbers(items: list[dict], fitted, lang: str) -> list[dict]:
    """Numbers that lost their commas in the page-wide read are read again as close-ups (numreread.py explains the measurement)."""
    budget = NUMBER_REREAD_MAX
    out: list[dict] = []
    for item in items:
        text = str(item.get("text", ""))
        new = text
        for m in numreread.RUN.finditer(text):
            token = m.group(0)
            if budget <= 0 or not numreread.suspicious(token) or not item.get("bbox"):
                continue
            budget -= 1
            box = numreread.crop_box(list(item["bbox"]), text, m.span(), fitted.size)
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                continue
            crop = fitted.crop(box)
            readings = []
            for factor in (1, 4):
                f = min(factor, max(1, DET_LIMIT_SIDE_LEN // max(crop.size)))
                view = crop if f == 1 else crop.resize((crop.width * f, crop.height * f), PIL.Image.LANCZOS)
                try:
                    readings.append(await run_in_threadpool(_close_up_text, view, lang))
                except Exception:
                    logger.exception("close-up read failed")
            better = numreread.best_candidate(token, readings)
            if better:
                logger.info("number re-read: %r -> %r", token, better)
                new = new.replace(token, better, 1)
            else:
                logger.info("number re-read: no better reading of %r (close-ups: %r)", token, readings)
        out.append({**item, "text": new} if new != text else item)
    return out


@app.get("/health")
async def health():
    # async: answered on the event loop, never queued for a worker thread behind pages waiting for the engine lock.
    return {"status": "healthy"}
