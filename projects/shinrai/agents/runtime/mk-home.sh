#!/usr/bin/env bash
# mk-home.sh — instantiate a SHINRAI hermes runtime home for ONE (tenant, product).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# One HERMES_HOME per tenant×product (memory/skills/state.db/cron are process-global
# in hermes — sharing a home across products would violate Edu⟂Corp by construction).
#
# Usage:
#   bash mk-home.sh <home-dir> <product> <base-url> <api-port> [api-key] [moat-secret] [service-key] [model-name]
#   bash mk-home.sh /tmp/shinrai-homes/dev-corporate corporate http://127.0.0.1:8090/v1 8801 "" "" "" shinrai-genius
#
# MOAT_SECRET (6th arg, or $MOAT_SECRET in the caller env): per-deployment HMAC
# secret for approve-then-send minting. The SAME value must reach the Core BE as
# SHINRAI_MOAT_SECRET (Core verifies byte-intact, never re-signs). NEVER in git.
# If absent the runtime still boots but mint tools fail closed.
#
# Writes: config.yaml (from home-template, endpoint substituted), SOUL.md (the
# bilingual 信頼 identity), .env (API_SERVER_* — loopback bind + required key).
# Prints the API key on stdout (the caller wires it into the Core BE env).
set -euo pipefail

HOME_DIR="${1:?home dir}"
PRODUCT="${2:?product (corporate|education)}"
GENIUS_URL="${3:?OpenAI-compatible base url, e.g. http://127.0.0.1:8090/v1}"
API_PORT="${4:?api server port}"
API_KEY="${5:-$(openssl rand -hex 32)}"
MOAT_SECRET="${6:-${MOAT_SECRET:-}}"
# P9·4 read channel: same value must reach the Core BE as SHINRAI_RUNTIME_SERVICE_KEY.
SERVICE_KEY="${7:-${SHINRAI_RUNTIME_SERVICE_KEY:-}}"
MODEL_NAME="${8:-${SHINRAI_RUNTIME_MODEL:-shinrai-genius}}"
CORE_INTERNAL_URL="${SHINRAI_CORE_INTERNAL_URL:-http://127.0.0.1:3001/internal/read}"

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
  # Tolerate a CRLF-checked-out template (Windows git autocrlf): strip a trailing
  # carriage return so the "__PRODUCT_TOOLSETS__" exact match + YAML output stay
  # valid. Without this the placeholder is left verbatim → invalid config.yaml.
  line="${line%$'\r'}"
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
cat > "$HOME_DIR/.env" <<EOF
API_SERVER_ENABLED=true
API_SERVER_HOST=${RUNTIME_BIND_HOST}
API_SERVER_PORT=${API_PORT}
API_SERVER_KEY=${API_KEY}
SHINRAI_PRODUCT=${PRODUCT}
EOF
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
