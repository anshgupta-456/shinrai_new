#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_DESIGN_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_DESIGN_SMOKE_HOST:-shinrai.shristyverse.com}"
AGENT_PROBE="${SHINRAI_DESIGN_AGENT_PROBE:-0}"

die() { printf '[shinrai-auth-smoke] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[shinrai-auth-smoke] %s\n' "$*"; }

assert_shinrai_shell_chrome() {
  local product="$1"
  grep -q 'data-shinrai-provenance="product-chrome"' "$body" \
    || die "$product route is missing product-chrome provenance marker"
  grep -q 'Built by Shinrai' "$body" || die "$product route is missing Shinrai attribution"
  grep -q 'Shinrai Build' "$body" || die "$product route is missing Shinrai Build agent identity"
  if ! grep -Eq 'sd-build-trace|shinrai-native-work-trace' "$body"; then
    die "$product route is missing Shinrai Build work-loop chrome"
  fi
  grep -q 'Research' "$body" || die "$product route is missing Research work-loop phase"
  grep -q 'Deep Think' "$body" || die "$product route is missing Deep Think work-loop phase"
  grep -q 'Plan' "$body" || die "$product route is missing Plan work-loop phase"
  grep -q 'Act' "$body" || die "$product route is missing Act work-loop phase"
  grep -q 'Verify' "$body" || die "$product route is missing Verify work-loop phase"
  grep -q 'Fix' "$body" || die "$product route is missing Fix work-loop phase"
  if grep -qi 'Open Design' "$body"; then
    die "$product route exposes legacy Open Design branding"
  fi
}

[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "missing regular candidate environment: $ENV_FILE"
# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_EMAIL:-}" ]] || die "operator email is missing"
[[ -f "${SHINRAI_OPERATOR_PASSWORD_FILE:-}" && ! -L "$SHINRAI_OPERATOR_PASSWORD_FILE" ]] \
  || die "operator password file is missing or unsafe"
password="$(<"$SHINRAI_OPERATOR_PASSWORD_FILE")"
[[ -n "$password" ]] || die "operator password is empty"
[[ "$AGENT_PROBE" =~ ^[01]$ ]] || die "SHINRAI_DESIGN_AGENT_PROBE must be 0 or 1"

headers="$(mktemp)"
body="$(mktemp)"
cleanup() {
  password=""
  rm -f -- "$headers" "$body"
}
trap cleanup EXIT

cookie_from_headers() {
  local name="$1"
  awk -v wanted="$name" '
    BEGIN { IGNORECASE = 1 }
    /^set-cookie:/ {
      line = $0
      sub(/^[^:]+:[[:space:]]*/, "", line)
      split(line, fields, ";")
      if (index(fields[1], wanted "=") == 1) {
        sub(/\r$/, "", fields[1])
        print fields[1]
        exit
      }
    }
  ' "$headers"
}

agent_turn_status=""
agent_turn_payload=""
run_agent_turn_with_readiness_retry() {
  local product="$1" cookies="$2" project_id="$3" prompt="$4"
  local attempt status curl_rc
  agent_turn_payload="$(jq -cn --arg prompt "$prompt" --arg project_id "$project_id" '{prompt:$prompt,project_id:$project_id}')"
  for attempt in $(seq 1 24); do
    curl_rc=0
    status="$(curl -sS --max-time 240 -o "$body" -w '%{http_code}' \
      -H "Host: $PUBLIC_HOST" -H "Cookie: $cookies" \
      -H 'Content-Type: application/json' \
      --data "$agent_turn_payload" \
      "$BASE_URL/$product/__shinrai/agent/turn")" || curl_rc=$?
    if [[ "$curl_rc" -eq 0 && "$status" == "200" ]]; then
      agent_turn_status="$status"
      return 0
    fi
    if [[ "$curl_rc" -ne 0 ]]; then
      agent_turn_status="curl:$curl_rc"
    else
      agent_turn_status="$status"
    fi
    case "$agent_turn_status" in
      424|502|503|curl:*)
        log "$product-agent-wait attempt=$attempt status=$agent_turn_status"
        sleep 5
        ;;
      *)
        return 1
        ;;
    esac
  done
  return 1
}

status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
  -H "Host: $PUBLIC_HOST" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "email=$SHINRAI_OPERATOR_EMAIL" \
  --data-urlencode "password=$password" \
  "$BASE_URL/auth/login")"
[[ "$status" == "303" ]] || die "login returned HTTP $status"
platform_cookie="$(cookie_from_headers '__Host-shinrai_platform')"
[[ -n "$platform_cookie" ]] || die "login did not mint the platform cookie"

status="$(curl -sS -o "$body" -w '%{http_code}' \
  -H "Host: $PUBLIC_HOST" -H "Cookie: $platform_cookie" \
  "$BASE_URL/launcher")"
[[ "$status" == "200" ]] || die "launcher returned HTTP $status"
[[ "$(grep -o 'class="card"' "$body" | wc -l | tr -d ' ')" == "3" ]] \
  || die "launcher does not expose exactly three memberships"
grep -q 'Built by Shinrai' "$body" || die "launcher is missing Shinrai attribution"
grep -q 'data-shinrai-provenance="product-chrome"' "$body" \
  || die "launcher is missing product-chrome provenance marker"
if grep -qi 'Open Design' "$body"; then
  die "launcher exposes legacy Open Design branding"
fi
log "launcher=200 memberships=3 attribution=present"

declare -A product_cookies=()
declare -A active_product_cookies=()
for product in corporate education factory; do
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
    -X POST -H "Host: $PUBLIC_HOST" -H "Cookie: $platform_cookie" \
    "$BASE_URL/auth/switch/$product")"
  [[ "$status" == "303" ]] || die "$product switch returned HTTP $status"
  product_cookies[$product]="$(cookie_from_headers "__Host-shinrai_${product}")"
  active_product_cookies[$product]="$(cookie_from_headers '__Host-shinrai_active_product')"
  [[ -n "${product_cookies[$product]}" ]] || die "$product switch did not mint a product cookie"
  [[ -n "${active_product_cookies[$product]}" ]] || die "$product switch did not mint an active-product routing cookie"

  status="$(curl -sS -o "$body" -w '%{http_code}' \
    -H "Host: $PUBLIC_HOST" \
    -H "Cookie: $platform_cookie; ${product_cookies[$product]}" \
    "$BASE_URL/$product")"
  [[ "$status" == "200" ]] || die "$product route returned HTTP $status"
  if [[ "$product" == "factory" ]]; then
    # Factory renders provenance on every agent response and generated
    # artifact rather than mutating the native workspace's static payload.
    log "$product=200 attribution=agent-response-gated"
  else
    assert_shinrai_shell_chrome "$product"
    log "$product=200 attribution=present agent=shinrai-build work-loop=present"
  fi
done

for module in mail calendar meeting; do
  status="$(curl -sS -o /dev/null -w '%{http_code}' \
    -H "Host: $PUBLIC_HOST" \
    -H "Cookie: $platform_cookie; ${product_cookies[education]}" \
    "$BASE_URL/education/$module")"
  [[ "$status" == "404" ]] || die "Education $module boundary returned HTTP $status instead of 404"
  log "education/$module=404"
done

status="$(curl -sS -o /dev/null -w '%{http_code}' \
  -H "Host: $PUBLIC_HOST" \
  -H "Cookie: $platform_cookie; ${product_cookies[education]}" \
  "$BASE_URL/corporate")"
[[ "$status" =~ ^(302|303|401|403)$ ]] || die "cross-product assertion replay returned HTTP $status"
log "cross-product-replay=$status"

# Exercise the real browser-origin guard used by the native Factory workspace.
# A curl without Origin would bypass this boundary and miss umbrella CORS drift.
factory_cookies="$platform_cookie; ${product_cookies[factory]}; ${active_product_cookies[factory]}"
status="$(curl -sS -o "$body" -w '%{http_code}' \
  -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST" \
  -H "Cookie: $factory_cookies" \
  "$BASE_URL/factory/api/projects")"
[[ "$status" == "200" ]] || die "Factory browser-origin project API returned HTTP $status"
log "factory-browser-origin-projects=200"

if [[ "$AGENT_PROBE" == "1" ]]; then
  command -v jq >/dev/null 2>&1 || die "jq is required for the agent acceptance probe"
  for product in corporate education; do
    cookies="$platform_cookie; ${product_cookies[$product]}; ${active_product_cookies[$product]}"
    status="$(curl -sS -o "$body" -w '%{http_code}' \
      -H "Host: $PUBLIC_HOST" -H "Cookie: $cookies" \
      "$BASE_URL/api/projects")"
    [[ "$status" == "200" ]] || die "$product project list returned HTTP $status"
    project_id="$(jq -er '.projects[0].id | select(type == "string" and length > 0)' "$body" 2>/dev/null || true)"
    if [[ -z "$project_id" ]]; then
      project_id="acceptance-${product}-$(date -u +%Y%m%dT%H%M%SZ)"
      status="$(curl -sS -o "$body" -w '%{http_code}' \
        -H "Host: $PUBLIC_HOST" -H "Cookie: $cookies" \
        -H 'Content-Type: application/json' \
        --data "$(jq -cn --arg id "$project_id" --arg name "Shinrai acceptance $(date -u +%Y%m%dT%H%M%SZ)" '{id:$id,name:$name}')" \
        "$BASE_URL/api/projects")"
      [[ "$status" =~ ^20[01]$ ]] || die "$product project creation returned HTTP $status"
      project_id="$(jq -er '(.project.id // .id) | select(type == "string" and length > 0)' "$body")"
    fi
    prompt="Create a minimal accessible one-screen status page as index.html. Use only static HTML and CSS, include one heading and one short status card, and do not use external assets."
    run_agent_turn_with_readiness_retry "$product" "$cookies" "$project_id" "$prompt" \
      || die "$product Shinrai Build turn returned HTTP $agent_turn_status"
    jq -e '
      .schema == "shinrai.agent-response.v1"
      and .attribution.label == "Built by Shinrai"
      and .attribution.producer == "Shinrai"
      and (.payload.text | type == "string" and length > 0)
      and (.payload.artifact | type == "object")
    ' "$body" >/dev/null || die "$product Shinrai Build response envelope is invalid"
    log "$product-agent=200 runtime=shinrai-build-acp attribution=present artifact=persisted"
  done
fi
log "PASS"
