#!/usr/bin/env bash
# mk-home.sh — instantiate a SHINRAI hermes runtime home for ONE (tenant, product).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# One HERMES_HOME per tenant×product (memory/skills/state.db/cron are process-global
# in hermes — sharing a home across products would violate Edu⟂Corp by construction).
#
# Usage:
#   bash mk-home.sh <home-dir> <product> <base-url> <api-port> <model-name> \
#     3<<<"$api_key" 4<<<"$moat_secret" 5<<<"$runtime_service_key"
#
# File descriptors 3, 4, and 5 carry the API key, moat secret, and runtime read
# service key. They are never accepted through argv or inherited environment.
# An empty API-key record mints a new key; empty moat/service records preserve
# fail-closed tool behavior.
#
# Writes: config.yaml (from home-template, endpoint substituted), SOUL.md (the
# bilingual 信頼 identity), .env (API_SERVER_* — loopback bind + required key).
# Prints the API key on stdout (the caller writes it to protected product.env).
set -euo pipefail
umask 077

die() { printf '[mk-home] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$#" -eq 5 ]] || die "expected 5 nonsecret arguments and secret FDs 3, 4, 5"

HOME_DIR="${1:?home dir}"
PRODUCT="${2:?product (corporate|education)}"
GENIUS_URL="${3:?OpenAI-compatible base url, e.g. http://127.0.0.1:8090/v1}"
API_PORT="${4:?api server port}"
MODEL_NAME="${5:?model name}"
CORE_INTERNAL_URL="${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"

for secret_fd in 3 4 5; do
  : <&"$secret_fd" 2>/dev/null || die "secret fd $secret_fd is not open"
done
API_KEY=""
MOAT_SECRET=""
SERVICE_KEY=""
IFS= read -r API_KEY <&3 || true
IFS= read -r MOAT_SECRET <&4 || true
IFS= read -r SERVICE_KEY <&5 || true
if IFS= read -r _extra <&3 || IFS= read -r _extra <&4 || IFS= read -r _extra <&5; then
  die "secret descriptors must contain exactly one record"
fi
exec 3<&- 4<&- 5<&-
for secret_value in "$API_KEY" "$MOAT_SECRET" "$SERVICE_KEY"; do
  [[ "$secret_value" != *$'\r'* ]] || die "secret descriptors must not contain carriage returns"
done
if [[ -z "$API_KEY" ]]; then
  API_KEY="$(openssl rand -hex 32)"
fi

case "$PRODUCT" in corporate|education|factory) ;; *) echo "invalid product: $PRODUCT" >&2; exit 1;; esac

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHINRAI_DIR="$(dirname "$HERE")/shinrai"

mkdir -p "$HOME_DIR"
# Product-gated write toolsets (Edu⟂Corp at the allow-list level — a corporate
# home never lists grading/exams toolsets and vice versa). All mint-only.
if [[ "$PRODUCT" == "corporate" ]]; then
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_calendar shinrai_calendar_read shinrai_meetings shinrai_files shinrai_brain shinrai_mesh shinrai_web_read)
elif [[ "$PRODUCT" == "factory" ]]; then
  # FACTORY: email intake (drawings/RFQ) + files + brain + web. No calendar/
  # meetings/grading/exams — those are other products' surfaces (separation).
  TOOLSET_LINES=(shinrai_inbox shinrai_inbox_read shinrai_files shinrai_brain shinrai_mesh shinrai_web_read)
else
  TOOLSET_LINES=(shinrai_files shinrai_brain shinrai_grading shinrai_exams shinrai_mesh shinrai_web_read)
fi
: > "$HOME_DIR/config.yaml"
while IFS= read -r line; do
  if [[ "$line" == "__PRODUCT_TOOLSETS__" ]]; then
    for ts in "${TOOLSET_LINES[@]}"; do printf '    - %s\n' "$ts" >> "$HOME_DIR/config.yaml"; done
  else
    line="${line//__GENIUS_BASE_URL__/${GENIUS_URL}}"
    printf '%s\n' "${line//__MODEL_NAME__/${MODEL_NAME}}" >> "$HOME_DIR/config.yaml"
  fi
done < "$HERE/home-template/config.yaml"
cp "$SHINRAI_DIR/soul/SOUL.md" "$HOME_DIR/SOUL.md"

# Curated product-agent skills (define-goal, create-plan, …): copied per-home so
# the vendored hermes `skills` toolset (skills_list/skill_view) discovers them.
# Per-home → namespace-isolated by construction (Edu⟂Corp safe). On-prem, license-
# clean, no egress. See shinrai/skills/README.md.
if [[ -d "$SHINRAI_DIR/skills" ]]; then
  mkdir -p "$HOME_DIR/skills"
  cp -R "$SHINRAI_DIR/skills/." "$HOME_DIR/skills/"
fi

# .env is loaded into the process env by hermes (override=true). Default bind is
# 0.0.0.0 so containerized core-be (host.docker.internal / bridge gateway) reaches
# the gateway; key-required auth is the access gate. Override with
# SHINRAI_RUNTIME_BIND_HOST=127.0.0.1 for loopback-only dev.
RUNTIME_BIND_HOST="${SHINRAI_RUNTIME_BIND_HOST:-0.0.0.0}"
{
  printf 'API_SERVER_ENABLED=true\n'
  printf 'API_SERVER_HOST=%s\n' "$RUNTIME_BIND_HOST"
  printf 'API_SERVER_PORT=%s\n' "$API_PORT"
  printf 'API_SERVER_KEY=%s\n' "$API_KEY"
  printf 'SHINRAI_PRODUCT=%s\n' "$PRODUCT"
} > "$HOME_DIR/.env"
if [[ -n "${SEARXNG_URL:-}" ]]; then
  # research toolset gate — the hermes web backend lights up only when set
  echo "SEARXNG_URL=${SEARXNG_URL}" >> "$HOME_DIR/.env"
fi
if [[ -n "${SHINRAI_FASTLANE_URL:-}" ]]; then
  # fast-lane synthesis endpoint — persist so RESEARCH mode survives a standalone
  # gateway restart (else web_research silently degrades to SEARCH mode).
  echo "SHINRAI_FASTLANE_URL=${SHINRAI_FASTLANE_URL}" >> "$HOME_DIR/.env"
fi
if [[ -n "$MOAT_SECRET" ]]; then
  echo "MOAT_SECRET=${MOAT_SECRET}" >> "$HOME_DIR/.env"
else
  echo "WARN: no MOAT_SECRET — mint tools will fail closed in this home" >&2
fi
if [[ -n "$SERVICE_KEY" ]]; then
  echo "SHINRAI_RUNTIME_SERVICE_KEY=${SERVICE_KEY}" >> "$HOME_DIR/.env"
  echo "SHINRAI_CORE_INTERNAL_URL=${CORE_INTERNAL_URL}" >> "$HOME_DIR/.env"
else
  echo "WARN: no SHINRAI_RUNTIME_SERVICE_KEY — read tools will fail closed in this home" >&2
fi
chmod 600 "$HOME_DIR/.env"

echo "$API_KEY"
