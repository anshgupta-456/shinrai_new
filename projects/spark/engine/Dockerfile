FROM nvcr.io/nvidia/l4t-cuda:12.2.2-devel-ubuntu22.04 AS build

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PATH="/root/.local/bin:$PATH"

# Install uv and python build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN curl -LsSf https://astral.sh/uv/install.sh | sh

WORKDIR /build

COPY engine/pyproject.toml .
# No uv.lock in engine/ right now, but we prepare for one
# Install dependencies into a virtualenv
RUN uv venv /opt/venv && \
    uv pip install --system --no-cache-dir build wheel && \
    uv pip install -p /opt/venv --no-cache-dir .

COPY engine/src ./src
COPY src/spark/interfaces ./src/spark/interfaces
COPY src/spark/common ./src/spark/common

# Install engine code
RUN uv pip install -p /opt/venv --no-cache-dir -e .


FROM nvcr.io/nvidia/l4t-cuda:12.2.2-runtime-ubuntu22.04 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PATH="/opt/venv/bin:$PATH"

# Non-root user setup
RUN groupadd -r spark && useradd -r -g spark -s /bin/false spark

COPY --from=build --chown=spark:spark /opt/venv /opt/venv
COPY --from=build --chown=spark:spark /build/src /app/src

WORKDIR /app

# Ensure no writable paths in rootfs except what we mount
USER spark

ENTRYPOINT ["python", "-m", "spark_engine"]
