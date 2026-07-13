---
title: ASR Voice→Text Sidecar
tags:
  - asr
  - service
  - voice
  - fail-closed
---

# ASR Voice→Text Sidecar

The voice → text sidecar for SHINRAI (`shinrai-asr` v0.1.0, tag **P9·1**). It transcribes audio for voice-meetings and push-to-talk dictation, with optional speaker diarization. It is a fail-closed clone of the ingest sidecar doctrine: it **NEVER writes brain** and **NEVER egresses** (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`), with models mounted read-only. Runs on **port 8211**. The frontend never calls it directly — it reaches ASR indirectly through core-be (`/agent/transcribe`, `/agent/meetings/:id/audio`).

## Purpose & responsibilities

- Transcribe meeting audio and dictation clips to text, in Japanese or general/EN.
- Optionally diarize speakers on CPU when models are staged, degrading silently to single-speaker otherwise.
- Guard every request fail-closed: namespace required, size/duration/extension bounded.
- Stay zero-egress and read-only: no network model pulls, no writes to the brain store.

## Architecture

FastAPI app (`shinrai_asr.server:app`) served by uvicorn. Whisper-family models load from a read-only mount; a global lock serializes transcription because this is a CPU box.

```mermaid
graph TD
  BE["core-be :3001 (/agent/transcribe, meetings audio)"] --> APP["FastAPI shinrai_asr.server:app :8211"]
  APP --> Guards["guards.py — ns · size · duration · ext (fail-closed)"]
  Guards --> Prep["audio_util.prepare_for_whisper — .qta → 16kHz mono WAV"]
  Prep --> Route{"language?"}
  Route -->|ja| Kotoba["kotoba-whisper-v2.0-faster"]
  Route -->|else / auto| General["faster-whisper-large-v3-turbo-ct2"]
  General -->|detected ja + unpinned + ≤1200s| Kotoba
  Kotoba --> Diar["optional sherpa-onnx diarization (CPU)"]
  General --> Diar
  Models[("/models/asr :ro")] -.-> Kotoba
  Models -.-> General
  Models -.-> Diar
```

### Models (Whisper family — not gemma)

| Route | Model | Use |
| --- | --- | --- |
| `language == ja` | `kotoba-whisper-v2.0-faster` | JA-tuned specialist |
| else / `auto` / EN | `faster-whisper-large-v3-turbo-ct2` | General, runs first on auto |

**Auto JA rerun.** On auto-detect the general model runs first; if it detects `ja`, the caller did **not** pin `language`, and duration ≤ 1200s (20 min), the audio is rerun on the kotoba JA specialist.

**Diarization.** Optional `[diarize]` extra: `sherpa-onnx` (Apache-2.0) running pyannote-segmentation-3.0 (MIT) + 3D-Speaker ERes2Net embedding ONNX on CPU via `onnxruntime` — non-gated (no HF token), replacing HF-gated pyannote.audio/torch. Models at `/models/asr/sherpa-diarization/{segmentation.onnx, embedding.onnx}`; dynamic speaker count (`num_clusters=-1`). Absent models → graceful single-speaker degrade (`diarization: unavailable`).

## Public API

Defined in `shinrai_asr/server.py` (`build_app()`). Loopback-only in compose (`127.0.0.1:8211`).

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | `{status, models_staged[], diarization: unloaded\|ready\|unavailable}` |
| `POST` | `/transcribe` | multipart transcription (+ optional diarization) |

**`POST /transcribe` — multipart form fields**

| Field | Required | Notes |
| --- | --- | --- |
| `file` | yes | Audio/video upload |
| `tenant_id` | yes | Namespace; fail-closed |
| `product` | yes | `corporate \| education \| factory` |
| `language` | no | `ja \| en \| auto` (`auto` → `None`) |
| `diarize` | no | `0/1/true/yes` |
| `num_speakers_hint` | no | Documented in docstring — see known gaps |

**Response**

```json
{
  "language": "ja",
  "duration_s": 92.4,
  "model": "kotoba-whisper-v2.0-faster",
  "diarization": "on",
  "speakers": ["S1", "S2"],
  "text": "…",
  "segments": [{ "start": 0.0, "end": 3.1, "text": "…", "speaker": "S1" }]
}
```

!!! example "curl"
    ```bash
    curl -s http://127.0.0.1:8211/transcribe \
      -F file=@meeting.m4a \
      -F tenant_id=tenant-corp-0001 \
      -F product=corporate \
      -F language=ja \
      -F diarize=1
    ```

## Internal flow

1. **Guards** (`guards.py`) — `require_ns` (tenant_id + product), `check_extension`, `check_upload_size` run before any work.
2. **Stage** — write to a temp file; `prepare_for_whisper` transcodes only `.qta` (Apple QuickTime Audio / iPhone 16 Pro+ voice memos) to 16kHz mono `pcm_s16le` WAV via ffmpeg (`-map 0:a:0 -vn -ac 1 -ar 16000`); everything else passes through.
3. **Probe** — `_probe_duration` (ffprobe, then PyAV). webm from MediaRecorder often reports `0`, so the pre-guard is skipped and whisper's `info.duration` is authoritative.
4. **Transcribe** — `model.transcribe(vad_filter=True, beam_size=5)` under the global `_engine_lock` (one transcription at a time), inside `run_in_threadpool` so `/health` never wedges.
5. **JA rerun** — optional, per the auto-detect rule above.
6. **Diarize** — optional; `_assign_speakers` uses max temporal overlap, falling back to `S1`.

## Configuration

| Env var | Default | Purpose |
| --- | --- | --- |
| `SHINRAI_ASR_MODELS` | `/models/asr` | Model root (read-only mount) |
| `SHINRAI_ASR_DEVICE` | `cpu` | `cuda` for GPU transcription |
| `SHINRAI_ASR_COMPUTE` | `int8` | `float16` on GPU |
| `SHINRAI_DIAR_THRESHOLD` | `0.5` | Diarization clustering threshold |
| `SHINRAI_DIAR_THREADS` | `2` | onnxruntime threads |
| `HF_HUB_OFFLINE` | `1` | Zero egress |
| `TRANSFORMERS_OFFLINE` | `1` | Zero egress |

**Guards** (`shinrai_asr/guards.py`, fail-closed, bilingual EN/JA): `MAX_UPLOAD_BYTES = 250 MiB`, `MAX_DURATION_S = 3h`, `tenant_id` required str ≤128 chars with no control chars, `product ∈ {corporate, education, factory}`, ~28-extension audio/video allowlist (`.m4a .mp3 .wav .webm .ogg .aac .mp4 .flac .opus .qta .caf .aiff .amr .3gp .wma .mov .mkv …`). Duplicate multipart fields (lists) are rejected as a smuggling defense. `GuardRejection(status, en, ja)` → `{error:{en,ja}}`.

## Running

```bash
uvicorn shinrai_asr.server:app --host 0.0.0.0 --port 8211
```

**Docker.** `python:3.12-slim-bookworm`, installs ffmpeg + `.[diarize]` (falls back to base if the extra fails), `CMD uvicorn shinrai_asr.server:app --host 0.0.0.0 --port 8211`. **docker-compose** publishes loopback-only `127.0.0.1:8211:8211` on the external `shinrai-net` network (core-be reach), mounts `/mnt/d/models/asr:/models/asr:ro`, `restart: unless-stopped`.

## Key files

| Path | Role |
| --- | --- |
| `projects/shinrai/asr/shinrai_asr/server.py` | FastAPI app, model routing, transcribe/health |
| `projects/shinrai/asr/shinrai_asr/guards.py` | Fail-closed ns/size/duration/extension guards |
| `projects/shinrai/asr/shinrai_asr/audio_util.py` | `.qta` → 16kHz mono WAV transcode |
| `projects/shinrai/asr/Dockerfile` | Image build (ffmpeg + `[diarize]`) |
| `projects/shinrai/asr/docker-compose.yml` | Loopback service + read-only model mount |
| `projects/shinrai/asr/tests/test_guards.py` | Guard + TestClient integration tests |

## Extension points

- **Add model / routing** — `JA_MODEL`/`GENERAL_MODEL` constants + `_get_model` (dir under `MODELS_DIR`).
- **Enable diarization** — stage `sherpa-diarization/{segmentation,embedding}.onnx`; tune `SHINRAI_DIAR_THRESHOLD`/`THREADS`.
- **New formats** — add to `ALLOWED_EXTENSIONS` (plus FE `meetingAudio.ts` + BE `audioFormats.ts`) and a QTA-style transcode if needed.
- **GPU** — `SHINRAI_ASR_DEVICE=cuda`, `SHINRAI_ASR_COMPUTE=float16`; diarization stays on CPU/onnxruntime to leave the GPU for the LLM stack.

## Failure modes & debugging

- **Model dir missing** → `503 "model X not staged"` (bilingual).
- **Diarization deps/models missing** → silent single-speaker degrade (`diarization: unavailable`).
- **webm without container duration** → duration `0`, pre-guard skipped, whisper post-transcribe duration used.
- **CPU serialization** → global `_engine_lock` allows one transcription at a time (throughput bottleneck by design).
- **QTA ffmpeg extract failure** → `RuntimeError` (500) with ffmpeg stderr tail.
- No `TODO`/`FIXME` markers observed in ASR source.

## Future improvements / known gaps

!!! warning "TODO – requires architectural clarification"
    `num_speakers_hint` is documented in the `/transcribe` docstring but is **not wired into the request work body** (accepted-but-unused). Open question: is it consumed downstream, or should it be removed / connected to `sherpa-onnx` clustering?

!!! warning "TODO – requires architectural clarification"
    core-be (`/agent/transcribe`, `/agent/meetings/:id/audio`) lives in a separate backend project outside the ASR tree — only its contract (as consumed by the FE) is known here. See [backend](../architecture/backend.md).

!!! note "Out of tree"
    `ops/ws-asr-stage.sh` (referenced in a Dockerfile comment for host-side model staging) was not inspected — it lives outside the ASR root.

## Related

- [Chat & voice pipeline](../pipelines/chat.md)
- [Frontend shell](../architecture/frontend.md)
- [Backend service (core-be)](../architecture/backend.md)
- [Glossary](../glossary.md)
