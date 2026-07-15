FROM python:3.12-slim

ARG CADQUERY_VERSION=2.8.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "cadquery==${CADQUERY_VERSION}" \
    && groupadd --gid 1001 shinrai \
    && useradd --uid 1001 --gid 1001 --no-create-home --shell /usr/sbin/nologin shinrai

WORKDIR /app
COPY server.py /app/server.py
ENV HOME=/tmp XDG_CACHE_HOME=/tmp/.cache
USER shinrai
EXPOSE 7470
CMD ["python3", "/app/server.py"]
