---
title: ASR sidecar — operations
tags:
  - asr
  - service
  - voice
  - sidecar
---

# ASR sidecar — operations

`shinrai-asr` v0.1.0 (`projects/shinrai/asr`, port **8211**, P9·1) is the voice→text sidecar for
SHINRAI voice meetings and push-to-talk composer dictation: Whisper-family transcription plus
optional speaker diarization. It is a fail-closed clone of the ingest-sidecar doctrine — it
**never writes the brain** and **never egresses** (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`;
models mounted read-only). The frontend never calls it directly: core-be proxies via
`POST /agent/transcribe` and `POST /agent/meetings/:id/audio` (see [api/backend](../api/backend.md)).

## Purpose & responsibilities

- Transcribe uploaded audio/video for two lanes: meeting recordings (async, BE-persisted) and
  dictation (synchronous, never persisted).
- Route JA audio to a JA-specialist model automatically.
- Optional CPU diarization with graceful single-speaker degrade.
- Enforce namespace, size, duration, and extension guards **at the edge**, bilingually (EN/JA),
  before any model touches bytes.

Stack: Python `>=3.12`, FastAPI `0.136.3` + uvicorn `0.49.0` + python-multipart,
`faster-whisper 1.2.1` (CTranslate2 runtime), PyAV `15.1.0` + ffmpeg/ffprobe CLI, optional
`[diarize]` extra `sherpa-onnx >=1.10.0` on onnxruntime CPU. Build: hatchling; tests: pytest
`8.4.2` + httpx.

## Models

Whisper family (not gemma):

| Lane | Model dir under `SHINRAI_ASR_MODELS` | When |
|---|---|---|
| Japanese | `kotoba-whisper-v2.0-faster` | `language=ja`, or auto-rerun (below) |
| General / EN / auto | `faster-whisper-large-v3-turbo-ct2` | everything else, and first pass on auto |
| Diarization segmentation | `sherpa-diarization/segmentation.onnx` (pyannote-segmentation-3.0) | `diarize=1` |
| Diarization embedding | `sherpa-diarization/embedding.onnx` (3D-Speaker ERes2Net) | `diarize=1` |

Auto-JA rerun (`server.py`): the general model runs first; if it detects `ja`, the caller did
**not** pin `language`, and duration ≤ 1200 s (20 min), the file is rerun on kotoba. Diarization
is non-gated (no HF token; sherpa-onnx replaces HF-gated pyannote.audio/torch), dynamic speaker
count (`num_clusters=-1`), and degrades silently to single-speaker when models/deps are absent
(`diarization: unavailable`).

**Speaker attribution** (`_attribute_speakers`). Whisper segments by sentence and pause, not by speaker, so one
segment can hold the end of one turn and the start of the next. A diarized request therefore asks Whisper for word
timestamps: each word takes the diarization turn it overlaps most (or the nearest one, for a word in a pause), and a
segment is cut where the speaker changes. Speakers are then numbered in order of first appearance. The diarizer's
cluster ids are not a numbering: a two-voice clip once came back as `S1`/`S3`. A segment without word times keeps
segment-level attribution. Covered by `tests/test_speaker_attribution.py`.

**Staging the diarization models.** Two files under `$SHINRAI_ASR_MODELS/sherpa-diarization/`: `segmentation.onnx`
(the `model.onnx` from `sherpa-onnx-pyannote-segmentation-3-0.tar.bz2`, MIT) and `embedding.onnx`
(`3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`, Apache-2.0), both from the k2-fsa/sherpa-onnx GitHub
releases (URLs in `ops/ws-asr-stage.sh`), plus the `[diarize]` extra (`sherpa-onnx`) in the venv. On this laptop the
directory is `%USERPROFILE%\.shinrai\models\asr` (staged 2026-10-06). Restart the sidecar afterwards: a failed load
is remembered as `unavailable` until restart. **Install the extra with `uv pip install`, not `uv sync`, while the
sidecar runs:** `uv sync` uninstalls every package whose version differs from the lock before reinstalling, and on
Windows a loaded `.pyd` cannot be removed. On 2026-10-06 that left the venv half-uninstalled (`ctranslate2` without
its `__init__.py`; `starlette`, `pydantic` and three more gone), and the next start failed.

**Clustering threshold** (`SHINRAI_DIAR_THRESHOLD`, default 0.5; larger means fewer speakers). On a synthetic
two-voice clip, 0.5–0.7 split one voice into two clusters and 0.8–1.0 gave exactly two speakers. The default is
unchanged until real recordings are measured. Over-splitting is the recoverable error: renaming two labels to the
same person merges them in the transcript and the minutes, while two people merged into one label cannot be split.

## How to run

```bash
# local (from projects/shinrai/asr)
uvicorn shinrai_asr.server:app --host 0.0.0.0 --port 8211
```

Docker: `python:3.12-slim-bookworm`, installs ffmpeg + `.[diarize]` (falls back to base install),
`CMD uvicorn shinrai_asr.server:app --host 0.0.0.0 --port 8211`. Compose: service `asr`,
published **loopback-only** `127.0.0.1:8211:8211`, external network `shinrai-net` (core-be
reach), mounts `/mnt/d/models/asr:/models/asr:ro`, `restart: unless-stopped`.

## Architecture

```mermaid
graph LR
  FE["core-fe :3137<br/>push-to-talk + meeting upload"] --> BE["core-be<br/>/agent/transcribe · /agent/meetings/:id/audio"]
  BE -->|"multipart file+tenant_id+product"| ASR["shinrai-asr :8211<br/>loopback + shinrai-net only"]
  subgraph ASR_int ["shinrai_asr"]
    G["guards.py<br/>ns · 250 MiB · 3 h · ext allowlist"] --> AU["audio_util.py<br/>QTA → ffmpeg 16 kHz mono WAV"]
    AU --> W["faster-whisper under _engine_lock<br/>kotoba (JA) / large-v3-turbo (general)"]
    W --> D["sherpa-onnx diarization (CPU, optional)"]
  end
  ASR --> ASR_int
  M[("/models/asr (read-only)<br/>HF_HUB_OFFLINE=1")] --- ASR
```

## Public API

Endpoints (`shinrai_asr/server.py`, `build_app()`); the BE-facing proxy contract lives in
[api/backend](../api/backend.md).

| Method + path | Purpose |
|---|---|
| `GET /health` | `{status, models_staged[], diarization: unloaded\|ready\|unavailable}` |
| `POST /transcribe` | multipart transcription (fields below) |

`POST /transcribe` multipart form fields:

| Field | Required | Notes |
|---|---|---|
| `file` | yes | audio/video upload |
| `tenant_id` | yes | ≤128 chars, no control chars; missing → 422 fail-closed |
| `product` | yes | `corporate \| education \| factory`; anything else → 422 |
| `language` | no | `ja` \| `en` \| `auto` (→ `None`) |
| `diarize` | no | `0/1/true/yes` |
| `num_speakers_hint` | no | documented in the endpoint docstring — see gap below |

Response:

```json
{
  "language": "ja",
  "duration_s": 512.3,
  "model": "kotoba-whisper-v2.0-faster",
  "diarization": "on",
  "speakers": ["S1", "S2"],
  "text": "...",
  "segments": [{ "start": 0.0, "end": 4.2, "text": "...", "speaker": "S1" }]
}
```

`diarization` is `on | off | unavailable`.

## Internal flow

```mermaid
sequenceDiagram
  participant BE as core-be
  participant S as server.py /transcribe
  participant U as audio_util.py
  participant W as faster-whisper
  participant DZ as sherpa-onnx
  BE->>S: multipart file + tenant_id + product (+ language, diarize)
  S->>S: guards: require_ns → check_extension → check_upload_size
  S->>U: prepare_for_whisper (only .qta → ffmpeg 16kHz mono pcm_s16le WAV)
  S->>S: _probe_duration (ffprobe, then PyAV) → check_duration ≤ 3 h
  Note over S: MediaRecorder webm often reports 0 →<br/>pre-guard skipped, whisper info.duration is authority
  S->>W: model.transcribe(vad_filter=True, beam_size=5) under global _engine_lock
  alt detected ja ∧ language unpinned ∧ duration ≤ 1200 s
    S->>W: rerun on kotoba-whisper-v2.0-faster
  end
  opt diarize=1 and models staged
    S->>DZ: segment + embed + cluster (num_clusters=-1)
    S->>S: _assign_speakers — max temporal overlap, fallback S1
  end
  S-->>BE: {language, duration_s, model, diarization, speakers, text, segments}
```

The whole body runs in `run_in_threadpool`, so `GET /health` never wedges behind a transcription.
The global `_engine_lock` serializes to **one transcription at a time** — a deliberate throughput
bottleneck for the CPU box.

## Guards (`shinrai_asr/guards.py`)

Fail-closed, bilingual errors: `GuardRejection(status, en, ja)` → JSON `{error: {en, ja}}`.

| Guard | Limit | Failure |
|---|---|---|
| `require_ns` | `tenant_id` required, ≤128 chars, no control chars; `product` ∈ {corporate, education, factory}; duplicate multipart fields (lists) rejected as smuggling defense | 422 |
| `check_extension` | allowlist of ~28 audio/video exts: `.m4a .mp3 .wav .webm .ogg .aac .mp4 .flac .opus .qta .caf .aiff .amr .3gp .wma .mov .mkv` … (case-insensitive) | 415 |
| `check_upload_size` | > 0 and ≤ 250 MiB (`MAX_UPLOAD_BYTES`) | 4xx fail-closed |
| `check_duration` | > 0 and ≤ 3 h (`MAX_DURATION_S`) | 4xx fail-closed |

!!! info "QTA transcode"
    `audio_util.prepare_for_whisper` transcodes **only** `.qta` (Apple QuickTime Audio — iPhone
    16 Pro+ voice memos): first audio stream → 16 kHz mono `pcm_s16le` WAV via
    `ffmpeg -map 0:a:0 -vn -ac 1 -ar 16000`. Everything else passes through untouched. A failed
    extract raises `RuntimeError` (500) carrying the ffmpeg stderr tail.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `SHINRAI_ASR_MODELS` | `/models/asr` | model root (mounted `:ro` in compose) |
| `SHINRAI_ASR_DEVICE` | `cpu` | `cuda` for GPU whisper |
| `SHINRAI_ASR_COMPUTE` | `int8` | `float16` recommended with cuda |
| `SHINRAI_DIAR_THRESHOLD` | `0.5` | diarization clustering threshold |
| `SHINRAI_DIAR_THREADS` | `2` | onnxruntime threads |
| `HF_HUB_OFFLINE` / `TRANSFORMERS_OFFLINE` | `1` | zero-egress enforcement |

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/asr/shinrai_asr/server.py` | `build_app()`, `/health`, `/transcribe`, model routing, the bounded admission semaphore (`_Admission`), JA rerun, `_attribute_speakers` / `_turn_for` |
| `projects/shinrai/asr/shinrai_asr/guards.py` | ns/size/duration/extension guards, `GuardRejection` |
| `projects/shinrai/asr/shinrai_asr/audio_util.py` | `prepare_for_whisper` (QTA → WAV) |
| `projects/shinrai/asr/tests/test_guards.py` | guard units + TestClient integration (no model download needed) |
| `projects/shinrai/asr/Dockerfile` / `docker-compose.yml` | image + loopback publish + model mount |
| `projects/shinrai/asr/THIRD-PARTY-LICENSES.md` + `uv.lock` | license + lock inventory |

## Extension points

- **Model/routing**: `JA_MODEL` / `GENERAL_MODEL` constants + `_get_model` (directory under
  `MODELS_DIR`).
- **Enable diarization**: stage `sherpa-diarization/{segmentation,embedding}.onnx`; tune
  `SHINRAI_DIAR_THRESHOLD` / `SHINRAI_DIAR_THREADS`.
- **New formats**: extend `ALLOWED_EXTENSIONS` (and the matching FE `meetingAudio.ts` + BE
  `audioFormats.ts` allowlists), plus a QTA-style transcode if the container needs it.
- **GPU**: `SHINRAI_ASR_DEVICE=cuda`, `SHINRAI_ASR_COMPUTE=float16` — diarization stays on
  CPU/onnxruntime to leave the GPU to the LLM stack.

## Failure modes & debugging

- Model dir missing → **503** "model X not staged" (bilingual). Diarization deps/models missing →
  silent single-speaker degrade (`diarization: unavailable`), never an error.
- `webm` without container duration → probe returns 0, pre-guard skipped; whisper's
  post-transcribe `info.duration` is the authority.
- Missing ns → 422; bad extension → 415 (both covered by `tests/test_guards.py`).
- `.qta` ffmpeg extract failure → 500 with stderr tail.
- Throughput: `_engine_lock` = one transcription at a time, by design.

## Future improvements / known gaps

!!! warning "TODO – requires architectural clarification"
    `num_speakers_hint` is documented in the `/transcribe` docstring but is not wired into the
    handler body — accepted-but-unused. Whether anything downstream is expected to consume it is
    unknown.

- `ops/ws-asr-stage.sh` (host-side model staging, referenced in a Dockerfile comment) lives
  outside the ASR tree and was not inspected.

## Related

- [api/backend](../api/backend.md) — the `/agent/transcribe` and `/agent/meetings/:id/audio` proxy contract
- [pipelines/meetings-workflow](../pipelines/meetings-workflow.md) — operator workflow (record → minutes → moat)
- [pipelines/meetings](../pipelines/meetings.md) — full reference (API tables, audit)
- [services/backend](backend.md) — core-be operations (the only caller)
- [architecture/frontend](../architecture/frontend.md) — dictation + meeting-audio client half
- [services/ingest](ingest.md) — the sibling sidecar whose fail-closed doctrine ASR clones
- [glossary](../glossary.md)
