# shinrai-asr third-party licenses
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
- faster-whisper / CTranslate2 — MIT.
- OpenAI Whisper large-v3-turbo weights (CT2 conversion) — MIT.
- kotoba-whisper-v2.0-faster — Apache-2.0 (kotoba-tech).
- PyAV + bundled FFmpeg libs — LGPL-2.1+ (dynamic linkage only).
- Diarization (sherpa-onnx offline pipeline — all NON-gated, staged offline via
  ops/ws-asr-stage.sh, never fetched at runtime):
  - sherpa-onnx (k2-fsa) runtime — Apache-2.0.
  - segmentation: **pyannote-segmentation-3.0 ONNX — MIT** (commercial-OK).
  - embedding: **3D-Speaker ERes2Net ONNX — Apache-2.0** (modelscope).
  (Prior pyannote.audio community-1 weights were CC-BY-4.0 + HF-gated → dropped:
  un-deployable on-prem without a per-account HF token.)
