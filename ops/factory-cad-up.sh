#!/usr/bin/env bash
# Bring the Factory CAD stack up WITH its readers, or refuse to bring it up at all.
#
# WHY THIS EXISTS. The compose file takes every reader URL from the environment with a
# Spark default:
#
#     FACTORY_QWEN9B_VL_URL: ${FACTORY_QWEN9B_VL_URL:-http://host.docker.internal:8083/v1}
#
# so a plain `docker compose up` on a host where Spark is not running produces a container
# that is HEALTHY, answers /health with `status: ok`, accepts jobs — and has no vision lane
# and no OCR. Measured 2026-09-07 and again 2026-09-08 after a host restart: three times the
# stack came back pointing at :8083, and the only symptom was the drawings getting quietly
# worse. The wiring lived in shell exports at `up` time and nothing recorded it.
#
# So: check the readers FIRST, bring the stack up second, and verify afterwards that the
# container reports the URLs it was given. A missing reader is a hard stop here, because the
# failure it causes downstream is silent.
#
#   bash ops/factory-cad-up.sh                     # H200 defaults below
#   FACTORY_QWEN9B_VL_URL=... bash ops/factory-cad-up.sh
#   FACTORY_ALLOW_NO_READERS=1 bash ops/factory-cad-up.sh   # deliberately readerless
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE="${FACTORY_COMPOSE:-$REPO/deploy/product/docker-compose.factory-cad.yml}"

# The H200 serves both readers; see AGENTS.md. Override either for another host.
FACTORY_QWEN9B_VL_URL="${FACTORY_QWEN9B_VL_URL:-http://192.168.2.69:8009/v1}"
FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-$FACTORY_QWEN9B_VL_URL}"
FACTORY_DIRECT_OCR_URL="${FACTORY_DIRECT_OCR_URL:-http://192.168.2.69:8829/ocr}"
FACTORY_DIRECT_OCR_ORIENTATIONS="${FACTORY_DIRECT_OCR_ORIENTATIONS:-0,90,270}"
FACTORY_VISION_BACKEND="${FACTORY_VISION_BACKEND:-qwen9b}"
# Set-but-empty disables Spark. The compose uses `${VAR-default}` for these two precisely so
# an empty value can turn it off; `${VAR:-default}` would substitute the default here.
FACTORY_SPARK_URL="${FACTORY_SPARK_URL-}"
SHINRAI_SPARK_URL="${SHINRAI_SPARK_URL-}"

export FACTORY_QWEN9B_VL_URL FACTORY_QWEN9B_DOC_URL FACTORY_DIRECT_OCR_URL \
       FACTORY_DIRECT_OCR_ORIENTATIONS FACTORY_VISION_BACKEND \
       FACTORY_SPARK_URL SHINRAI_SPARK_URL

probe() {  # probe <label> <url> <health-path>
  local label="$1" base="$2" path="$3"
  local root="${base%/v1}"; root="${root%/ocr}"
  if curl -fsS --max-time 6 "${root}${path}" >/dev/null 2>&1; then
    echo "[factory-cad] ${label} OK  ${base}"
    return 0
  fi
  echo "[factory-cad] ${label} UNREACHABLE  ${base}" >&2
  return 1
}

missing=0
probe "vision (Qwen3.5-9B)" "$FACTORY_QWEN9B_VL_URL" "/health" || missing=1
probe "OCR"                 "$FACTORY_DIRECT_OCR_URL" "/health" || missing=1

if [[ "$missing" -ne 0 && "${FACTORY_ALLOW_NO_READERS:-0}" != "1" ]]; then
  cat >&2 <<'EOF'

[factory-cad] REFUSING to start: a reader is unreachable.

A Factory container without its readers still reports healthy and still accepts jobs. It
just cannot read a drawing, and the only symptom is worse geometry. Start the readers
first (ops/h200-start-qwen9b-8009.sh for vision), or pass FACTORY_ALLOW_NO_READERS=1 if a
readerless stack is what you actually want.
EOF
  exit 1
fi

echo "[factory-cad] backend=${FACTORY_VISION_BACKEND} spark=${FACTORY_SPARK_URL:-<disabled>}"
docker compose -f "$COMPOSE" up -d --force-recreate factory

for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 http://127.0.0.1:8420/health >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

health="$(curl -fsS --max-time 5 http://127.0.0.1:8420/health || true)"
if [[ -z "$health" ]]; then
  echo "[factory-cad] container did not come up on :8420" >&2
  exit 1
fi

# The container reporting a DIFFERENT url than it was given is the silent failure this
# script exists to catch: compose substituted its default and nothing said so.
if ! grep -qF "$FACTORY_QWEN9B_VL_URL" <<<"$health"; then
  echo "[factory-cad] MISMATCH: asked for ${FACTORY_QWEN9B_VL_URL}, container reports:" >&2
  echo "$health" | head -c 400 >&2
  echo >&2
  exit 1
fi

echo "[factory-cad] up and wired:"
echo "$health" | head -c 300
echo
