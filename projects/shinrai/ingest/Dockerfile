# shinrai-ingest sidecar image (:8209) — INGEST-PLAN step 8.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# JRE for the ODL JAR (subprocess-only) + LibreOffice/ImageMagick for the
# LiteParse office/image→PDF funnel. NO ghostscript (AGPL — A8).
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        default-jre-headless \
        libreoffice-writer libreoffice-calc libreoffice-impress \
        imagemagick \
        fonts-noto-cjk \
    && apt-get remove -y ghostscript || true \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 shinrai
WORKDIR /app

COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && \
    uv export --no-dev --no-emit-project --format requirements-txt -o /tmp/req.txt && \
    pip install --no-cache-dir -r /tmp/req.txt

COPY shinrai_ingest/ ./shinrai_ingest/
COPY THIRD-PARTY-LICENSES.md ./

USER shinrai
EXPOSE 8209
# layout lane default OFF (SHINRAI_LAYOUT_MODE=odl to enable);
# SHINRAI_OCR_URL points at the OCR server on the compose network.
CMD ["python", "-m", "uvicorn", "shinrai_ingest.server:app", "--host", "0.0.0.0", "--port", "8209"]
