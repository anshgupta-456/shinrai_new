# FACTORY API image (:8420)
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY kernel/ ./kernel/
COPY vision/ ./vision/
COPY adapters/ ./adapters/
COPY eval/corpus/handwritten-sketch/ ./eval/corpus/handwritten-sketch/
COPY api/ ./api/

RUN pip install --no-cache-dir ./kernel ./api

ENV FACTORY_DATA_DIR=/data/jobs \
    FACTORY_RENDER_URL=http://factory-render:8421 \
    FACTORY_COMPILE_URL=http://factory-compile:8422 \
    FACTORY_INGEST_URL=http://ingest:8209 \
    FACTORY_GENIUS_URL=http://host.docker.internal:8003/v1 \
    FACTORY_SAMPLES_DIR=/app/eval/corpus/handwritten-sketch \
    PYTHONPATH=/app/kernel:/app/vision:/app/adapters:/app/api

EXPOSE 8420
VOLUME ["/data/jobs"]

# timeout-keep-alive > default 5s — long extract/emit jobs reuse pooled sockets;
# without this, browsers see intermittent disconnects mid-job (doc audit gap).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8420", "--app-dir", "/app/api", "--timeout-keep-alive", "75"]
