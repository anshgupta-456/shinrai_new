"""The ASR sidecar (P9·1). FastAPI :8211.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

POST /transcribe (multipart ``file`` + ``tenant_id`` + ``product`` fail-closed;
optional ``language`` ja|en|auto, ``diarize`` 0|1, ``num_speakers_hint``)
→ {language, duration_s, model, text, diarization, speakers[], segments[
   {start, end, text, speaker}]}

Doctrine (clone of the ingest sidecar): the sidecar NEVER writes the brain,
NEVER egresses (HF_HUB_OFFLINE=1; models mounted read-only from
/mnt/d/models/asr). Model routing: ja → kotoba-whisper-v2.0-faster (JA-tuned),
else faster-whisper-large-v3-turbo-ct2. Diarization "if possible": pyannote
community-1 when its model dir + deps exist, else graceful single-speaker.
Sync engine work runs in a threadpool so /health never wedges.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from shinrai_asr.guards import (
    GuardRejection,
    check_duration,
    check_extension,
    check_upload_size,
    require_ns,
)

logger = logging.getLogger("shinrai-asr")

MODELS_DIR = os.environ.get("SHINRAI_ASR_MODELS", "/models/asr")
DEVICE = os.environ.get("SHINRAI_ASR_DEVICE", "cpu")
COMPUTE = os.environ.get("SHINRAI_ASR_COMPUTE", "int8")
JA_MODEL = "kotoba-whisper-v2.0-faster"
GENERAL_MODEL = "faster-whisper-large-v3-turbo-ct2"

_models: dict[str, object] = {}
_models_lock = threading.Lock()
_diarizer: object | None = None
_diarizer_state = "unloaded"  # unloaded | ready | unavailable
_engine_lock = threading.Lock()  # one transcription at a time (CPU box)


def _get_model(name: str):
    from faster_whisper import WhisperModel

    with _models_lock:
        if name not in _models:
            path = os.path.join(MODELS_DIR, name)
            if not os.path.isdir(path):
                raise GuardRejection(503, f"model {name} not staged", f"モデル {name} が未配置です")
            logger.info("loading %s (%s/%s)", name, DEVICE, COMPUTE)
            _models[name] = WhisperModel(path, device=DEVICE, compute_type=COMPUTE)
        return _models[name]


def _get_diarizer():
    """pyannote community-1 if staged + importable; else None (graceful)."""
    global _diarizer, _diarizer_state
    if _diarizer_state != "unloaded":
        return _diarizer
    path = os.path.join(MODELS_DIR, "pyannote-community-1")
    try:
        if not os.path.isdir(path):
            raise FileNotFoundError(path)
        from pyannote.audio import Pipeline  # type: ignore

        _diarizer = Pipeline.from_pretrained(os.path.join(path, "config.yaml"))
        _diarizer_state = "ready"
        logger.info("diarizer ready (pyannote community-1)")
    except Exception as err:  # noqa: BLE001 — any failure → honest degrade
        logger.warning("diarization unavailable: %s", err)
        _diarizer = None
        _diarizer_state = "unavailable"
    return _diarizer


def _probe_duration(path: str) -> float:
    import av

    with av.open(path) as container:
        if container.duration is not None:
            return float(container.duration) / av.time_base
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream and stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    return 0.0


def _assign_speakers(segments: list[dict], turns: list[tuple[float, float, str]]) -> list[str]:
    """Segment-midpoint → diarization turn (the kotoba v2.2 pipeline shape)."""
    speakers: set[str] = set()
    for seg in segments:
        mid = (seg["start"] + seg["end"]) / 2
        label = "S1"
        for t0, t1, spk in turns:
            if t0 <= mid <= t1:
                label = spk
                break
        seg["speaker"] = label
        speakers.add(label)
    return sorted(speakers)


def build_app() -> FastAPI:
    app = FastAPI(title="shinrai-asr", version="0.1.0")

    @app.exception_handler(GuardRejection)
    async def guard_handler(request: Request, exc: GuardRejection):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"en": exc.detail_en, "ja": exc.detail_ja}},
        )

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "models_staged": [m for m in (JA_MODEL, GENERAL_MODEL) if os.path.isdir(os.path.join(MODELS_DIR, m))],
            "diarization": _diarizer_state,
        }

    @app.post("/transcribe")
    async def transcribe(request: Request):
        form = await request.form()

        def field(name: str):
            vals = form.getlist(name)
            return vals[0] if len(vals) == 1 else (vals or None)

        require_ns(field("tenant_id"), field("product"))
        upload = field("file")
        if upload is None or isinstance(upload, (str, list)):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "audio.bin"
        check_extension(filename)
        data = await upload.read()
        check_upload_size(len(data))

        language = field("language")
        language = language if language in ("ja", "en") else None  # None → auto
        want_diarize = field("diarize") in ("1", "true", "yes")

        def work():
            ext = filename[filename.rfind(".") :].lower()
            with tempfile.NamedTemporaryFile(suffix=ext, delete=True) as tmp:
                tmp.write(data)
                tmp.flush()
                duration = _probe_duration(tmp.name)
                check_duration(duration)

                model_name = JA_MODEL if language == "ja" else GENERAL_MODEL
                with _engine_lock:
                    model = _get_model(model_name)
                    segs, info = model.transcribe(  # type: ignore[attr-defined]
                        tmp.name,
                        language=language,
                        vad_filter=True,
                        beam_size=5,
                    )
                    segments = [
                        {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(), "speaker": "S1"}
                        for s in segs
                        if s.text.strip()
                    ]
                detected = getattr(info, "language", language) or "auto"

                # JA detected by the general model → kotoba is the JA specialist;
                # rerun only when the caller didn't pin a language and audio ≤20min.
                if language is None and detected == "ja" and duration <= 1200:
                    with _engine_lock:
                        model = _get_model(JA_MODEL)
                        segs, _ = model.transcribe(tmp.name, language="ja", vad_filter=True, beam_size=5)  # type: ignore[attr-defined]
                        segments = [
                            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(), "speaker": "S1"}
                            for s in segs
                            if s.text.strip()
                        ]
                    model_name = JA_MODEL

                diarization = "off"
                speakers = ["S1"] if segments else []
                if want_diarize and segments:
                    dia = _get_diarizer()
                    if dia is None:
                        diarization = "unavailable"
                    else:
                        ann = dia(tmp.name)  # type: ignore[operator]
                        turns = [
                            (turn.start, turn.end, f"S{int(label.split('_')[-1]) + 1 if '_' in label else label}")
                            for turn, _, label in ann.itertracks(yield_label=True)  # type: ignore[attr-defined]
                        ]
                        speakers = _assign_speakers(segments, turns)
                        diarization = "on"

                return {
                    "language": detected,
                    "duration_s": round(duration, 1),
                    "model": model_name,
                    "diarization": diarization,
                    "speakers": speakers,
                    "text": " ".join(s["text"] for s in segments),
                    "segments": segments,
                }

        return await run_in_threadpool(work)

    return app


app = build_app()
