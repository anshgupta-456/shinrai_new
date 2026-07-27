# --- Stage 1: Build ---
FROM python:3.12-slim AS builder

WORKDIR /app

# Install uv for fast, deterministic dependency resolution
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Copy dependency specifications first to leverage caching
COPY pyproject.toml uv.lock ./

# Install dependencies into virtualenv without dev dependencies
RUN uv sync --frozen --no-dev

# Copy source code
COPY src ./src

# --- Stage 2: Runtime ---
FROM python:3.12-slim AS runtime

WORKDIR /app

# Create non-root user with explicit fixed UID
RUN groupadd -g 10001 spark && \
    useradd -u 10001 -g spark -s /bin/false -m spark

# Copy virtualenv and application from builder
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src

# The default configuration directory the loader reads (SPARK_CONFIG_DIR, default
# /etc/spark). Baked so the image is self-contained and `docker run` works without a
# compose file; compose still binds ./config over it read-only, so a site can change
# configuration without a rebuild. Without this copy the container cannot start at all:
# the loader refuses to boot on a missing base.toml rather than inventing defaults.
COPY config /etc/spark

# Set environment
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER spark

EXPOSE 8900 8901 8902

# Liveness probe check
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8900/health/live')" || exit 1

ENTRYPOINT ["python", "-m", "spark"]
