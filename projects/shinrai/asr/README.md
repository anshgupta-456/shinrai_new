# ASR sidecar (`shinrai-asr`) — :8211

Voice → text for meetings and push-to-talk dictation. Whisper family — **not** the LLM
stack: `kotoba-whisper-v2.0-faster` (JA) + `faster-whisper-large-v3-turbo-ct2`
(general), with an automatic JA rerun when auto-detect finds Japanese (≤20 min).
Optional speaker diarization via sherpa-onnx on CPU (graceful single-speaker degrade
when models absent).

- **Doctrine:** fail-closed clone of the ingest sidecar — never writes the brain, never
  egresses (`HF_HUB_OFFLINE=1`), models mounted read-only from `/mnt/d/models/asr`.
- **API:** `GET /health` · `POST /transcribe` (multipart: `file` + `tenant_id` +
  `product` required; optional `language`, `diarize`) →
  `{language, duration_s, model, diarization, speakers, text, segments[]}`.
- **Guards:** ns fail-closed 422 · 250 MiB cap · 3 h cap · ~28-extension allowlist ·
  `.qta` transcoded via ffmpeg to 16 kHz mono WAV.
- **Throughput:** one transcription at a time by design (global engine lock, CPU box).
- **Run:** `uv sync && uv run uvicorn shinrai_asr.server:app --port 8211`
  (Docker: loopback-published on `shinrai-net`). **Tests:** `uv run pytest`.

Consumed via the BE: `POST /agent/transcribe` (dictation, synchronous) and
`POST /agent/meetings/:id/audio` (202 + background transcript → GBrain index).

Docs: [services/asr](../../../docs/services/asr.md) ·
[pipelines/chat](../../../docs/pipelines/chat.md)
