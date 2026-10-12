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

import contextlib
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


def _env_int(name: str, fallback: int) -> int:
    try:
        val = int(os.environ.get(name) or fallback)
    except ValueError:
        return fallback
    return val if val > 0 else fallback


# CONCURRENCY (realtime captions). The old design held ONE process-global lock, so
# every meeting queued behind every other — fine for batch upload, fatal for live
# captions across simultaneous meetings.
#
# The replacement is Option A of the ASR design: ONE resident model per name, with
# bounded concurrent requests against it. CTranslate2 (faster-whisper's runtime) is
# thread-safe and parallelises internally via `num_workers`, so N concurrent calls
# share ONE set of weights — we never duplicate a model into VRAM just because
# requests are concurrent. `_models_lock` still guards LOADING so two first-hits
# cannot load the same weights twice.
#
#   SHINRAI_ASR_MAX_CONCURRENCY  in-flight transcriptions (default 1 CPU / 4 CUDA)
#   SHINRAI_ASR_NUM_WORKERS      CTranslate2 intra-model workers (default = max conc.)
#
# The semaphore is BOUNDED and non-blocking-with-timeout: at saturation a caller is
# refused with 503 rather than queued forever, so a live meeting degrades honestly
# instead of accumulating unbounded latency.
_DEFAULT_CONCURRENCY = 4 if DEVICE.startswith("cuda") else 1
MAX_CONCURRENCY = _env_int("SHINRAI_ASR_MAX_CONCURRENCY", _DEFAULT_CONCURRENCY)
NUM_WORKERS = _env_int("SHINRAI_ASR_NUM_WORKERS", MAX_CONCURRENCY)


def _default_cpu_threads() -> int:
    """Threads CTranslate2 may use on the CPU.

    Its own default is 4 whatever the machine has: on a 16-thread laptop a 14 s clip took 63 s (4.4x slower than real
    time) with three quarters of the cores idle. Half the logical cores, never fewer than 4 (the same machine runs Core,
    the Brain and the frontend). On a GPU 0 leaves the library default, as the GPU does the work.
    """
    if DEVICE.startswith("cuda"):
        return 0
    return max(4, (os.cpu_count() or 8) // 2)


#   SHINRAI_ASR_CPU_THREADS      CTranslate2 CPU threads per model (default half the cores, min 4)
CPU_THREADS = _env_int("SHINRAI_ASR_CPU_THREADS", _default_cpu_threads())
ADMIT_TIMEOUT_S = float(os.environ.get("SHINRAI_ASR_ADMIT_TIMEOUT_S") or "10")
# Live-caption windows decode greedily: on a 2-5s window beam search costs real
# milliseconds and changes almost nothing, and a partial caption is provisional
# by definition. The final transcript still uses the full beam.
WINDOW_BEAM = _env_int("SHINRAI_ASR_WINDOW_BEAM", 1)
# The FINAL transcript uses beam search (5 by default: the verbatim record behind minutes and citations). On a CPU-only
# box this is the lever that trades accuracy for speed (1 = greedy); the default is unchanged because that trade should
# be made against the operator's own audio, not guessed.
BEAM_SIZE = _env_int("SHINRAI_ASR_BEAM_SIZE", 5)

# VAD (§17). Every threshold is env-driven and lives HERE, not scattered through
# the caption logic, so an appliance can be tuned for a noisy room without a code
# change. Defaults are Silero's, which behave well on conference speech.
VAD_THRESHOLD = float(os.environ.get("SHINRAI_VAD_THRESHOLD") or "0.5")
VAD_MIN_SPEECH_MS = _env_int("SHINRAI_VAD_MIN_SPEECH_MS", 250)
VAD_MIN_SILENCE_MS = _env_int("SHINRAI_VAD_MIN_SILENCE_MS", 700)
VAD_MAX_SPEECH_S = float(os.environ.get("SHINRAI_VAD_MAX_SPEECH_S") or "30")

_models: dict[str, object] = {}
_models_lock = threading.Lock()
_diarizer: object | None = None
_diarizer_state = "unloaded"  # unloaded | ready | unavailable
_engine_sem = threading.BoundedSemaphore(MAX_CONCURRENCY)
_inflight = 0
_inflight_lock = threading.Lock()


class _Admission:
    """Bounded admission to the engine. Refuses (503) instead of queueing forever."""

    def __enter__(self):
        global _inflight
        if not _engine_sem.acquire(timeout=ADMIT_TIMEOUT_S):
            raise GuardRejection(
                503,
                "transcription capacity reached — retry shortly",
                "文字起こしの処理能力が上限に達しました。しばらくしてから再試行してください。",
            )
        with _inflight_lock:
            _inflight += 1
        return self

    def __exit__(self, *_exc) -> None:
        global _inflight
        with _inflight_lock:
            _inflight -= 1
        _engine_sem.release()


def _get_model(name: str):
    from faster_whisper import WhisperModel

    with _models_lock:
        if name not in _models:
            path = os.path.join(MODELS_DIR, name)
            if not os.path.isdir(path):
                raise GuardRejection(503, f"model {name} not staged", f"モデル {name} が未配置です")
            logger.info(
                "loading %s (%s/%s, num_workers=%d, cpu_threads=%d, max_concurrency=%d)",
                name, DEVICE, COMPUTE, NUM_WORKERS, CPU_THREADS, MAX_CONCURRENCY,
            )
            _models[name] = WhisperModel(
                path, device=DEVICE, compute_type=COMPUTE, num_workers=NUM_WORKERS, cpu_threads=CPU_THREADS
            )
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


@contextlib.contextmanager
def _upload_tempfile(data: bytes, ext: str):
    """Yield the path of a CLOSED temp file holding ``data``.

    ``NamedTemporaryFile`` cannot be used here. On POSIX a second open() of the same
    path is fine, so the container lane never noticed; on Windows the handle is
    exclusive, so PyAV/ffmpeg and faster-whisper's decoder both fail to open it and
    EVERY /transcribe returns 500 with
        av.error.PermissionError: [Errno 13] Permission denied
    A directory has no such platform difference and is cleaned up identically.
    """
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "upload" + (ext or ".bin"))
        with open(path, "wb") as handle:
            handle.write(data)
        yield path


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


def _turn_for(t0: float, t1: float, turns: list[tuple[float, float, str]]) -> str:
    """The diarization turn overlapping [t0, t1] the most (robust at a boundary, where a
    midpoint rule mislabels a span straddling the change); with no overlap — a word in
    the pause between turns — the turn closest in time."""
    best, best_overlap, best_gap = "S1", 0.0, float("inf")
    for a, b, spk in turns:
        overlap = min(t1, b) - max(t0, a)
        if overlap > best_overlap:
            best, best_overlap = spk, overlap
        elif best_overlap == 0.0:
            gap = max(a - t1, t0 - b, 0.0)
            if gap < best_gap:
                best, best_gap = spk, gap
    return best


def _attribute_speakers(
    segments: list[dict],
    words: list[list[dict]],
    turns: list[tuple[float, float, str]],
) -> tuple[list[dict], list[str]]:
    """Speakers for the ASR segments, from the diarizer's turns.

    Whisper segments by sentence and pause, not by speaker, so one segment can hold the
    end of one turn and the start of the next (measured: "Monday. Great. The decision…"
    across a 1.1 s pause). With word timestamps (`words[i]` for `segments[i]`) each word
    takes its own turn and the segment is cut where the speaker changes; a segment
    without word times takes the turn it overlaps most, uncut. Speakers are then
    numbered in order of first appearance — the diarizer's cluster ids are not a
    numbering (the same clip came back as S1 and S3). Returns new segment dicts with
    exactly {start, end, text, speaker} and the speaker list in order of appearance."""
    if not turns:
        return [{**s, "speaker": "S1"} for s in segments], (["S1"] if segments else [])
    pieces: list[dict] = []
    for seg, ws in zip(segments, words):
        labels = [_turn_for(w["start"], w["end"], turns) for w in ws]
        if not ws or len(set(labels)) == 1:
            # one speaker throughout: keep Whisper's own text and times
            spk = labels[0] if ws else _turn_for(seg["start"], seg["end"], turns)
            pieces.append({"start": seg["start"], "end": seg["end"], "text": seg["text"], "speaker": spk})
            continue
        runs: list[tuple[str, list[dict]]] = []
        for w, spk in zip(ws, labels):
            if runs and runs[-1][0] == spk:
                runs[-1][1].append(w)
            else:
                runs.append((spk, [w]))
        for i, (spk, run) in enumerate(runs):
            text = "".join(w["word"] for w in run).strip()
            if not text:
                continue
            pieces.append({
                # the outer edges stay Whisper's; the cuts fall on word times
                "start": seg["start"] if i == 0 else round(run[0]["start"], 2),
                "end": seg["end"] if i == len(runs) - 1 else round(run[-1]["end"], 2),
                "text": text,
                "speaker": spk,
            })
    names: dict[str, str] = {}
    for p in pieces:
        if p["speaker"] not in names:
            names[p["speaker"]] = f"S{len(names) + 1}"
        p["speaker"] = names[p["speaker"]]
    return pieces, list(names.values())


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
            # Concurrency posture is observable so an operator can size an appliance
            # from the live service rather than from the compose file.
            "device": DEVICE,
            "compute": COMPUTE,
            "max_concurrency": MAX_CONCURRENCY,
            "num_workers": NUM_WORKERS,
            "cpu_threads": CPU_THREADS,
            "beam_size": BEAM_SIZE,
            "inflight": _inflight,
            "models_resident": sorted(_models.keys()),
        }

    @app.post("/vad")
    async def vad(request: Request):
        """Speech-boundary detection for the live caption loop.

        Uses the Silero VAD that faster-whisper already ships — no extra model, no
        extra download, no second inference service. Cheap enough (CPU, ~ms) that
        the caller can run it every tick to decide whether an ASR call is worth
        making at all: silence must not consume the GPU (§17).

        Returns speech spans plus `trailing_silence_s`, which is what the caller
        uses to decide a segment has ENDED — a real end-of-speech signal instead of
        a wall-clock guess.
        """
        form = await request.form()

        def field(name: str):
            vals = form.getlist(name)
            return vals[0] if len(vals) == 1 else (vals or None)

        require_ns(field("tenant_id"), field("product"))
        upload = field("file")
        if upload is None or isinstance(upload, (str, list)):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "window.wav"
        check_extension(filename)
        data = await upload.read()
        check_upload_size(len(data))

        def work():
            ext = filename[filename.rfind(".") :].lower()
            with _upload_tempfile(data, ext) as tmp_path:
                from faster_whisper.audio import decode_audio
                from faster_whisper.vad import VadOptions, get_speech_timestamps

                samples = decode_audio(tmp_path, sampling_rate=16000)
                total_s = len(samples) / 16000.0
                opts = VadOptions(
                    threshold=VAD_THRESHOLD,
                    min_speech_duration_ms=VAD_MIN_SPEECH_MS,
                    min_silence_duration_ms=VAD_MIN_SILENCE_MS,
                    max_speech_duration_s=VAD_MAX_SPEECH_S,
                )
                spans = get_speech_timestamps(samples, opts)
                segments = [
                    {"start": round(s["start"] / 16000.0, 3), "end": round(s["end"] / 16000.0, 3)}
                    for s in spans
                ]
                speech_s = sum(s["end"] - s["start"] for s in segments)
                # Silence AFTER the last speech — the end-of-utterance signal.
                trailing = total_s - segments[-1]["end"] if segments else total_s
                return {
                    "has_speech": bool(segments),
                    "duration_s": round(total_s, 3),
                    "speech_s": round(speech_s, 3),
                    "speech_ratio": round(speech_s / total_s, 3) if total_s > 0 else 0.0,
                    "trailing_silence_s": round(max(0.0, trailing), 3),
                    "segments": segments,
                }

        return await run_in_threadpool(work)

    @app.post("/transcribe/window")
    async def transcribe_window(request: Request):
        """Rolling-window transcription for live captions.

        Deliberately STATELESS, like every other SHINRAI sidecar: the caller owns
        the session, the rolling buffer and the partial/final decision, so this
        endpoint never has to know which meeting it is serving. It answers one
        question — "what does this audio say" — and returns segments whose times
        are absolute within the meeting (offset by ``window_start_s``).

        Differences from /transcribe, all for latency:
          * greedy decode by default (SHINRAI_ASR_WINDOW_BEAM=1) — beam search
            costs more than it buys on a 2-5s window;
          * no diarization — speaker attribution happens once on the final
            transcript, where a whole-meeting view makes it far more accurate;
          * no JA re-run pass — a caption is allowed to be provisional, and the
            second pass would double the latency of every window.
        """
        form = await request.form()

        def field(name: str):
            vals = form.getlist(name)
            return vals[0] if len(vals) == 1 else (vals or None)

        require_ns(field("tenant_id"), field("product"))
        upload = field("file")
        if upload is None or isinstance(upload, (str, list)):
            raise GuardRejection(422, "file is required", "file は必須です")
        filename = upload.filename or "window.wav"
        check_extension(filename)
        data = await upload.read()
        check_upload_size(len(data))

        language = field("language")
        language = language if language in ("ja", "en") else None
        try:
            window_start = float(field("window_start_s") or 0.0)
        except (TypeError, ValueError):
            window_start = 0.0
        if window_start < 0:
            window_start = 0.0

        def work():
            ext = filename[filename.rfind(".") :].lower()
            with _upload_tempfile(data, ext) as tmp_path:
                from shinrai_asr.audio_util import prepare_for_whisper

                whisper_path, temp_whisper = prepare_for_whisper(tmp_path, ext)
                try:
                    model_name = JA_MODEL if language == "ja" else GENERAL_MODEL
                    with _Admission():
                        model = _get_model(model_name)
                        segs, info = model.transcribe(  # type: ignore[attr-defined]
                            whisper_path,
                            language=language,
                            vad_filter=True,
                            beam_size=WINDOW_BEAM,
                        )
                        segments = [
                            {
                                # Absolute meeting time — the caller stitches windows
                                # together and must not have to re-derive offsets.
                                "start": round(s.start + window_start, 2),
                                "end": round(s.end + window_start, 2),
                                "text": s.text.strip(),
                            }
                            for s in segs
                            if s.text.strip()
                        ]
                    return {
                        "language": getattr(info, "language", language) or "auto",
                        "model": model_name,
                        "window_start_s": round(window_start, 2),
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
            with _upload_tempfile(data, ext) as tmp_path:
                from shinrai_asr.audio_util import prepare_for_whisper

                whisper_path, temp_whisper = prepare_for_whisper(tmp_path, ext)
                try:
                    duration = _probe_duration(whisper_path)
                    # Pre-probe max-duration DoS guard ONLY when we trust the probe
                    # (webm from MediaRecorder often reports 0 — don't 422 valid
                    # audio; whisper's info.duration is the post-transcribe authority).
                    if duration > 0:
                        check_duration(duration)

                    # Word times only when a diarized transcript will need them: they let a
                    # segment that spans a speaker change be cut at the change.
                    def collect(segs) -> tuple[list[dict], list[list[dict]]]:
                        out, out_words = [], []
                        for s in segs:
                            if not s.text.strip():
                                continue
                            out.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(), "speaker": "S1"})
                            out_words.append(
                                [{"start": w.start, "end": w.end, "word": w.word} for w in (s.words or [])]
                                if want_diarize
                                else []
                            )
                        return out, out_words

                    model_name = JA_MODEL if language == "ja" else GENERAL_MODEL
                    with _Admission():
                        model = _get_model(model_name)
                        segs, info = model.transcribe(  # type: ignore[attr-defined]
                            whisper_path,
                            language=language,
                            vad_filter=True,
                            beam_size=BEAM_SIZE,
                            word_timestamps=want_diarize,
                        )
                        segments, seg_words = collect(segs)
                    # Authoritative duration when the container lacked metadata.
                    info_dur = float(getattr(info, "duration", 0.0) or 0.0)
                    if duration <= 0 and info_dur > 0:
                        duration = info_dur
                    detected = getattr(info, "language", language) or "auto"

                    # JA detected by the general model → kotoba is the JA specialist;
                    # rerun only when the caller didn't pin a language and audio ≤20min.
                    if language is None and detected == "ja" and duration <= 1200:
                        with _Admission():
                            model = _get_model(JA_MODEL)
                            segs, _ = model.transcribe(  # type: ignore[attr-defined]
                                whisper_path, language="ja", vad_filter=True, beam_size=BEAM_SIZE, word_timestamps=want_diarize
                            )
                            segments, seg_words = collect(segs)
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
                            segments, speakers = _attribute_speakers(segments, seg_words, turns)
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
