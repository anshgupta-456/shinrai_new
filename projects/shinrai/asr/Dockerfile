# shinrai-asr sidecar image (:8211) — P9·1.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# CPU int8 whisper; models mounted READ-ONLY at /models/asr; zero egress
# (HF_HUB_OFFLINE) — staging happens host-side via ops/ws-asr-stage.sh.
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY shinrai_asr ./shinrai_asr
RUN pip install --no-cache-dir ".[diarize]" || pip install --no-cache-dir .

ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    SHINRAI_ASR_MODELS=/models/asr

EXPOSE 8211
CMD ["uvicorn", "shinrai_asr.server:app", "--host", "0.0.0.0", "--port", "8211"]
