# shinrai-ingest sidecar image (:8209) — INGEST-PLAN step 8.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# JRE for the ODL JAR (subprocess-only) + CJK fonts. fonts-noto-cjk = OFL-1.1.
#
# AGPL DECISION (2026-06-10, adversarial-verify): LibreOffice AND ImageMagick
# both HARD-depend on libgs10 (ghostscript, AGPL) on Debian — it cannot be
# purged without removing them. The sacred on-prem/AGPL invariant (#4 /
# DECISIONS #2) wins over the SECONDARY office/image→PDF funnel, so this image
# ships PDF + plain-text ingest ONLY (the bbox TRUST spine is PDF — fully
# AGPL-clean: pdfium=BSD, ODL JAR=Apache subprocess). Office (docx/xlsx) and
# image (png/jpg) ingest are DEFERRED to a follow-up with an AGPL-free
# converter; the sidecar 415s them with a clear "deferred" message meanwhile.
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        default-jre-headless \
        fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

# AGPL gate (DECISIONS #2): assert ghostscript is genuinely ABSENT — fail the
# build if any apt dep ever drags it back in. (This assertion already caught
# the LibreOffice/ImageMagick libgs10 dependency — it works.)
RUN if dpkg -l | grep -qiE '^ii\s+(ghostscript|libgs)' || command -v gs >/dev/null 2>&1; then \
        echo "FATAL: ghostscript present in image (AGPL — forbidden)"; exit 1; \
    fi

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
