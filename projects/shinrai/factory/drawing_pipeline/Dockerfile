FROM python:3.12-slim-bookworm

# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# Factory CAD sidecar :8420 — drawing_pipeline nine stages.

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libxrender1 libsm6 libxext6 \
    && rm -rf /var/lib/apt/lists/*

COPY drawing_pipeline /app
COPY linear8 /linear8

ENV PYTHONPATH=/app:/linear8 \
    FACTORY_DATA_DIR=/data/jobs \
    FACTORY_PIPELINE_MODE=drawing_pipeline \
    FACTORY_BIND=0.0.0.0 \
    FACTORY_PORT=8420

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir \
        "numpy>=2.5.3" \
        "opencv-contrib-python-headless>=5.0.0.93" \
        "pypdfium2>=4,<5" \
        "scipy>=1.14,<2" \
        "shapely>=2,<3" \
        "scikit-image>=0.25,<0.27" \
        "ezdxf>=1.4,<2" \
        "cadquery>=2.5,<3" \
        "build123d>=0.11,<0.12"

EXPOSE 8420
VOLUME ["/data/jobs"]
CMD ["python", "-m", "drawing_pipeline.sidecar"]
