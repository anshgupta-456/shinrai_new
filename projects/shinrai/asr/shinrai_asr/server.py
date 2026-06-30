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


# Diarization = sherpa-onnx offline pipeline: pyannote-segmentation-3.0 ONNX (MIT) +
# 3D-Speaker ERes2Net embedding ONNX (Apache-2.0). NON-GATED (plain GitHub-release
# tarballs, no HF token), CPU-only (onnxruntime — leaves the GPU for the LLM stack),
# ~35MB. Replaces the HF-gated pyannote.audio community-1 pipeline, which could never
# deploy on-prem without a founder HF token. Language-agnostic (acoustic) → JA+EN.
_DIAR_THRESHOLD = float(os.environ.get("SHINRAI_DIAR_THRESHOLD") or "0.5")
_DIAR_THREADS = int(os.environ.get("SHINRAI_DIAR_THREADS") or "2")


def _get_diarizer():
    """sherpa-onnx offline diarizer if its ONNX models are staged + importable; else
    None (graceful single-speaker degrade). Non-gated, CPU-only, dynamic speaker count."""
    global _diarizer, _diarizer_state
    if _diarizer_state != "unloaded":
        return _diarizer
    base = os.path.join(MODELS_DIR, "sherpa-diarization")
    seg = os.path.join(base, "segmentation.onnx")
    emb = os.path.join(base, "embedding.onnx")
    try:
        if not (os.path.isfile(seg) and os.path.isfile(emb)):
            raise FileNotFoundError(base)
        import sherpa_onnx  # type: ignore

        cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg),
                num_threads=_DIAR_THREADS,
                provider="cpu",
            ),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=emb, num_threads=_DIAR_THREADS, provider="cpu"
            ),
            # num_clusters=-1 → speaker count inferred from the embedding clustering
            # threshold (no fixed cap, unlike Sortformer's 4). Tune via env on real audio.
            clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=_DIAR_THRESHOLD),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        _diarizer = sherpa_onnx.OfflineSpeakerDiarization(cfg)
        _diarizer_state = "ready"
        logger.info("diarizer ready (sherpa-onnx: pyannote-seg-3.0 + 3D-Speaker, CPU)")
    except Exception as err:  # noqa: BLE001 — any failure → honest degrade
        logger.warning("diarization unavailable: %s", err)
        _diarizer = None
        _diarizer_state = "unavailable"
    return _diarizer


def _probe_duration(path: str) -> float:
    """Best-effort duration probe. webm/Matroska from MediaRecorder often carries no
    container/stream duration metadata, so PyAV alone returns 0 and we'd 422 valid
    audio. ffprobe parses the actual packets and computes duration reliably for
    webm. Returns 0.0 only if both paths fail — callers tolerate that (whisper's
    info.duration is the post-transcribe authority)."""
    import subprocess

    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if proc.returncode == 0:
            val = (proc.stdout or "").strip()
            if val and val != "N/A":
                return float(val)
    except Exception:  # noqa: BLE001 — probe is best-effort
        pass

    import av

    with av.open(path) as container:
        if container.duration is not None:
            return float(container.duration) / av.time_base
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream and stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    return 0.0


def _assign_speakers(segments: list[dict], turns: list[tuple[float, float, str]]) -> list[str]:
    """Assign each ASR segment the diarization turn with MAX temporal overlap — robust
    at turn boundaries (vs midpoint, which mislabels a segment straddling a speaker
    change). Falls back to S1 when no turn overlaps (silence/music edges)."""
    speakers: set[str] = set()
    for seg in segments:
        s0, s1 = seg["start"], seg["end"]
        best_label, best_overlap = "S1", 0.0
        for t0, t1, spk in turns:
            overlap = min(s1, t1) - max(s0, t0)
            if overlap > best_overlap:
                best_overlap, best_label = overlap, spk
        seg["speaker"] = best_label
        speakers.add(best_label)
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
                from shinrai_asr.audio_util import prepare_for_whisper

                whisper_path, temp_whisper = prepare_for_whisper(tmp.name, ext)
                try:
                    duration = _probe_duration(whisper_path)
                    # Pre-probe max-duration DoS guard ONLY when we trust the probe
                    # (webm from MediaRecorder often reports 0 — don't 422 valid
                    # audio; whisper's info.duration is the post-transcribe authority).
                    if duration > 0:
                        check_duration(duration)

                    model_name = JA_MODEL if language == "ja" else GENERAL_MODEL
                    with _engine_lock:
                        model = _get_model(model_name)
                        segs, info = model.transcribe(  # type: ignore[attr-defined]
                            whisper_path,
                            language=language,
                            vad_filter=True,
                            beam_size=5,
                        )
                        segments = [
                            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(), "speaker": "S1"}
                            for s in segs
                            if s.text.strip()
                        ]
                    # Authoritative duration when the container lacked metadata.
                    info_dur = float(getattr(info, "duration", 0.0) or 0.0)
                    if duration <= 0 and info_dur > 0:
                        duration = info_dur
                    detected = getattr(info, "language", language) or "auto"

                    # JA detected by the general model → kotoba is the JA specialist;
                    # rerun only when the caller didn't pin a language and audio ≤20min.
                    if language is None and detected == "ja" and duration <= 1200:
                        with _engine_lock:
                            model = _get_model(JA_MODEL)
                            segs, _ = model.transcribe(whisper_path, language="ja", vad_filter=True, beam_size=5)  # type: ignore[attr-defined]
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
                            from faster_whisper.audio import decode_audio

                            samples = decode_audio(whisper_path, sampling_rate=dia.sample_rate)  # type: ignore[attr-defined]
                            result = dia.process(samples).sort_by_start_time()  # type: ignore[attr-defined]
                            turns = [(s.start, s.end, f"S{s.speaker + 1}") for s in result]
                            speakers = _assign_speakers(segments, turns)
                            diarization = "on" if turns else "off"

                    return {
                        "language": detected,
                        "duration_s": round(duration, 1),
                        "model": model_name,
                        "diarization": diarization,
                        "speakers": speakers,
                        "text": " ".join(s["text"] for s in segments),
                        "segments": segments,
                    }
                finally:
                    if temp_whisper:
                        try:
                            os.unlink(temp_whisper)
                        except OSError:
                            pass

        return await run_in_threadpool(work)

    return app


app = build_app()
