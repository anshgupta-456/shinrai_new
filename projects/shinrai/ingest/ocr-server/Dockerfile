# SHINRAI OCR server image (:8829) — INGEST-PLAN step 7/8. CPU-only.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
FROM python:3.12-slim-bookworm

# Paddle on slim needs these three (C4 — the hard-won gotcha)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgomp1 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10002 shinrai-ocr
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY formatting.py imageprep.py orientation.py numreread.py server.py ./

# Bake the JA det/rec/cls models at BUILD time AS the runtime user —
# zero runtime egress (C5). The image ships ready; the container never
# downloads anything.
USER shinrai-ocr
RUN python - <<'PY'
from paddleocr import PaddleOCR
for lang in ("japan", "en"):
    PaddleOCR(lang=lang, use_angle_cls=True, det_limit_side_len=2880,
              det_limit_type="max", show_log=False)
    print(f"{lang} models baked")
PY

EXPOSE 8829
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8829"]
