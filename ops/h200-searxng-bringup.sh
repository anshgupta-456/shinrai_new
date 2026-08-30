#!/usr/bin/env bash
# h200-searxng-bringup.sh — the ONLY web backend in the artifact, on :8230.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# On-prem doctrine: the genius never talks to a cloud search API. SearXNG is a
# metasearch aggregator we host ourselves — only the QUERY leaves the box, never
# tenant data, and every fetched page stays UNTRUSTED per the persona.
#
# Web is opt-in per turn: the composer globe is the sole authority (BE
# routes/chats.ts). This service only makes the capability EXIST; nothing here
# decides when it is used.
#
# Container runtime: rootless podman is preferred because docker on the H200 is
# daemon-restricted (`docker info` fails for this account) — the same reason
# llama.cpp is built from source rather than run in a container. Falls back to
# docker where it actually works, so the script is portable to the WS.
#
#   bash ops/h200-searxng-bringup.sh            # idempotent: no-op when healthy
#   bash ops/h200-searxng-bringup.sh --force    # recreate the container
#   bash ops/h200-searxng-bringup.sh --status
#   bash ops/h200-searxng-bringup.sh --stop
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${SHINRAI_SEARXNG_PORT:-8230}"
NAME="${SHINRAI_SEARXNG_CONTAINER:-shinrai-searxng}"
IMAGE="${SHINRAI_SEARXNG_IMAGE:-docker.io/searxng/searxng:latest}"
CONF_DIR="${SHINRAI_SEARXNG_CONF:-$HOME/.shinrai/searxng}"
BASE="http://127.0.0.1:${PORT}"

MODE=up
for arg in "$@"; do
  case "$arg" in
    --force|-f) MODE=force ;;
    --status|-s) MODE=status ;;
    --stop) MODE=stop ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "ERROR: unknown arg: $arg" >&2; exit 1 ;;
  esac
done

log() { printf '[searxng] %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# Pick a runtime that can actually run a container, not merely one on $PATH.
RT=""
for candidate in podman docker; do
  command -v "$candidate" >/dev/null 2>&1 || continue
  if "$candidate" info >/dev/null 2>&1; then RT="$candidate"; break; fi
done
[[ -n "$RT" ]] || die "no usable container runtime (podman/docker info both failed)"

# A JSON search is the only honest health check. /healthz answers 200 while the
# JSON format is disabled or every upstream engine is blocked — which is exactly
# the state that makes web_research return zero results with no error.
searxng_ok() {
  local body
  body="$(curl -sf --max-time 20 "${BASE}/search?q=shinrai+test&format=json" 2>/dev/null)" || return 1
  printf '%s' "$body" | grep -q '"results"' || return 1
}

case "$MODE" in
  status)
    "$RT" ps --filter "name=^${NAME}$" --format '{{.Names}} {{.Status}}' 2>/dev/null || true
    if searxng_ok; then echo "[ok] SearXNG JSON search live on ${BASE}"; exit 0; fi
    echo "[down] no JSON search on ${BASE}" >&2; exit 1
    ;;
  stop)
    "$RT" rm -f "$NAME" >/dev/null 2>&1 || true
    log "stopped ${NAME}"
    exit 0
    ;;
esac

if [[ "$MODE" != "force" ]] && searxng_ok; then
  log "already healthy on ${BASE} (JSON search returns results)"
  exit 0
fi

# Config lives outside the repo: the container runs as an unprivileged in-image
# user that maps to a subuid on the host, so it can only read a world-readable
# file, and the repo checkout is not guaranteed to stay that way.
mkdir -p "$CONF_DIR"
SECRET_FILE="$CONF_DIR/secret_key"
if [[ ! -s "$SECRET_FILE" ]]; then
  (umask 077; openssl rand -hex 32 >"$SECRET_FILE")
  log "generated $SECRET_FILE"
fi
SECRET="$(tr -d '\r\n' <"$SECRET_FILE")"

# Rendered from the repo template so the JSON format / limiter settings stay
# under version control; only the secret is injected.
SETTINGS="$CONF_DIR/settings.yml"
sed "s|^  secret_key:.*|  secret_key: \"${SECRET}\"|" \
  "$ROOT/deploy/searxng/settings.yml" >"$SETTINGS"
chmod 644 "$SETTINGS"

MOUNT_OPT="ro"
if command -v selinuxenabled >/dev/null 2>&1 && selinuxenabled 2>/dev/null; then
  MOUNT_OPT="ro,Z"
fi

log "recreating ${NAME} via ${RT} on ${BASE}"
"$RT" rm -f "$NAME" >/dev/null 2>&1 || true
"$RT" run -d --name "$NAME" \
  --restart unless-stopped \
  -p "127.0.0.1:${PORT}:8080" \
  -v "${SETTINGS}:/etc/searxng/settings.yml:${MOUNT_OPT}" \
  -e "SEARXNG_BASE_URL=${BASE}/" \
  -e "SEARXNG_SECRET=${SECRET}" \
  "$IMAGE" >/dev/null

for i in $(seq 1 60); do
  if searxng_ok; then
    log "UP on ${BASE} after ${i}s (JSON search returns results)"
    exit 0
  fi
  sleep 1
done

echo "ERROR: SearXNG never returned JSON results on ${BASE}" >&2
"$RT" logs --tail 40 "$NAME" >&2 2>&1 || true
exit 1
