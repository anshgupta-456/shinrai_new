# shinrai-gbrain service image (:8210) — GBRAIN-PLAN §4 step 7.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Pure-Python + wheels (Sudachi dict is a WHEEL — baked here at build, ZERO
# runtime egress). The brain's only network peers are the embed/rerank
# services on the compose net (SHINRAI_EMBED_URL / SHINRAI_RERANK_URL).
FROM python:3.12-slim-bookworm

RUN useradd --create-home --uid 10001 shinrai
WORKDIR /app

COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && \
    uv export --no-dev --no-emit-project --format requirements-txt -o /tmp/req.txt && \
    pip install --no-cache-dir -r /tmp/req.txt

COPY shinrai_gbrain/ ./shinrai_gbrain/
COPY THIRD-PARTY-LICENSES.md ./

# Warm the Sudachi dictionary once at build (proves the wheel is complete and
# keeps first-request latency flat). Runs AS the runtime user (the P4·6 lesson:
# bake caches as the user who reads them).
USER shinrai
RUN python -c "from shinrai_gbrain.tokenize_ja import wakati; assert '議事録' in wakati('議事録を確認')"

USER root
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

# ns data lives on a mounted volume; entrypoint chowns it for shinrai.
ENV SHINRAI_GBRAIN_DATA=/data/gbrain
EXPOSE 8210
ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["python", "-m", "uvicorn", "shinrai_gbrain.server:app", "--host", "0.0.0.0", "--port", "8210"]
