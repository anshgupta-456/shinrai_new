# shinrai-ingest sidecar image (:8209) — INGEST-PLAN step 8.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# JRE for the ODL JAR (subprocess-only) + LibreOffice/ImageMagick for the
# LiteParse office/image→PDF funnel + CJK fonts (OFL-1.1).
#
# AGPL note (verified 2026-06-10): ghostscript is a RECOMMENDS (not Depends) of
# LibreOffice/ImageMagick, so `--no-install-recommends` keeps it OUT — the real
# `ghostscript`/`libgs10` packages are NEVER installed (confirmed by dpkg).
# The build-time assertion below proves it on every build (DECISIONS #2).
FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        default-jre-headless \
        libreoffice-writer libreoffice-calc libreoffice-impress \
        imagemagick \
        fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

# AGPL gate (DECISIONS #2): fail the build if real ghostscript ever appears.
# The pattern matches the ACTUAL packages (ghostscript, libgs9/10, libgs-common)
# with a word boundary — NOT a bare `libgs` substring, which spuriously hit the
# base image's libgssapi-krb5 (Kerberos, MIT) and is a false positive.
RUN if dpkg -l | awk '/^ii/{print $2}' | grep -qxE 'ghostscript|libgs[0-9]+|libgs-common' \
        || command -v gs >/dev/null 2>&1; then \
        echo "FATAL: ghostscript present in image (AGPL — forbidden)"; exit 1; \
    fi

# ImageMagick hardening (ImageTragick class): disable the dangerous coders the
# image funnel never needs (URL/HTTPS/MSL/EPHEMERAL/PS/EPS/PDF via delegate).
RUN POLICY=$(find /etc -name policy.xml -path '*ImageMagick*' | head -1); \
    if [ -n "$POLICY" ]; then \
        sed -i '/<\/policymap>/i \  <policy domain="coder" rights="none" pattern="{HTTPS,HTTP,URL,FTP,MSL,EPHEMERAL,PS,PS2,PS3,EPS,PDF,XPS}" />' "$POLICY"; \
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
