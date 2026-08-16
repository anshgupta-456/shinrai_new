# FACTORY CadQuery compile sidecar (:8422) — OCCT B-Rep STEP export.
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN pip install --no-cache-dir \
    "numpy>=1.26,<2" \
    "cadquery==2.4.0" \
    "fastapi==0.115.12" \
    "uvicorn[standard]==0.34.0" \
    "pydantic==2.12.5"

COPY server.py /app/server.py

ENV FACTORY_COMPILE_DIR=/tmp/factory-compile \
    FACTORY_COMPILE_TIMEOUT=180

EXPOSE 8422
VOLUME ["/tmp/factory-compile"]

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8422", "--timeout-keep-alive", "75"]
