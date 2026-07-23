#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_DESIGN_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_DESIGN_SMOKE_HOST:-shinrai.shristyverse.com}"

log() { printf '[shinrai-route-theme] %s\n' "$*"; }
die() { printf '[shinrai-route-theme] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "missing regular candidate environment: $ENV_FILE"
command -v curl >/dev/null || die "curl is required"
command -v jq >/dev/null || die "jq is required"

# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_EMAIL:-}" ]] || die "operator email is missing"
[[ -f "${SHINRAI_OPERATOR_PASSWORD_FILE:-}" && ! -L "$SHINRAI_OPERATOR_PASSWORD_FILE" ]] \
  || die "operator password file is missing or unsafe"

password="$(<"$SHINRAI_OPERATOR_PASSWORD_FILE")"
[[ -n "$password" ]] || die "operator password is empty"

headers="$(mktemp)"
body="$(mktemp)"
failures=0

cleanup() {
  password=""
  rm -f -- "$headers" "$body"
}
trap cleanup EXIT

record_failure() {
  failures=$((failures + 1))
  printf '[shinrai-route-theme] FAIL: %s\n' "$*" >&2
}

body_excerpt() {
  tr '\n' ' ' <"$body" | cut -c 1-500
}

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

request() {
  local method="$1"
  local path="$2"
  local cookies="${3:-}"
  shift 3 || true
  local args=(-sS -D "$headers" -o "$body" -w '%{http_code}' --max-time 60 -X "$method" -H "Host: $PUBLIC_HOST" -H "Accept: text/html,application/json")
  if [[ -n "$cookies" ]]; then
    args+=(-H "Cookie: $cookies")
  fi
  for extra_header in "$@"; do
    args+=(-H "$extra_header")
  done
  curl "${args[@]}" "$BASE_URL$path"
}

assert_http() {
  local status="$1"
  local expected="$2"
  local label="$3"
  if ! [[ "$status" =~ ^($expected)$ ]]; then
    record_failure "$label returned HTTP $status; body=$(body_excerpt)"
    return 1
  fi
}

assert_no_legacy_branding() {
  local label="$1"
  if grep -qi 'Open Design' "$body"; then
    record_failure "$label exposes legacy Open Design branding"
    return 1
  fi
}

assert_shinrai_build_shell() {
  local label="$1"
  grep -q 'data-shinrai-provenance="product-chrome"' "$body" \
    || { record_failure "$label is missing product-chrome provenance marker"; return 1; }
  grep -q 'Built by Shinrai' "$body" \
    || { record_failure "$label is missing Shinrai attribution"; return 1; }
  grep -q 'Shinrai Design' "$body" \
    || { record_failure "$label is missing Shinrai Design shell identity"; return 1; }
  grep -q 'Shinrai Build' "$body" \
    || { record_failure "$label is missing Shinrai Build agent identity"; return 1; }
  grep -Eq 'sd-build-trace|shinrai-native-work-trace' "$body" \
    || { record_failure "$label is missing Shinrai Build work-loop chrome"; return 1; }
  for phase in 'Research' 'Deep Think' 'Plan' 'Act' 'Verify' 'Fix'; do
    grep -q "$phase" "$body" \
      || { record_failure "$label is missing $phase work-loop phase"; return 1; }
  done
  assert_no_legacy_branding "$label"
}

assert_shinrai_portal() {
  local label="$1"
  grep -q 'data-shinrai-provenance="product-chrome"' "$body" \
    || { record_failure "$label is missing product-chrome provenance marker"; return 1; }
  grep -q 'Built by Shinrai' "$body" \
    || { record_failure "$label is missing Shinrai attribution"; return 1; }
  grep -q '<strong>Shinrai</strong>' "$body" \
    || { record_failure "$label is missing the Shinrai identity"; return 1; }
  if grep -q 'Shinrai Design' "$body"; then
    record_failure "$label exposes the retired Shinrai Design name"
    return 1
  fi
  assert_no_legacy_branding "$label"
}

manifest_path() {
  case "$1" in
    corporate) printf '%s/projects/Shinrai-Corporate/edition.json\n' "$REPO" ;;
    education) printf '%s/projects/Shinrai-Education/edition.json\n' "$REPO" ;;
    factory) printf '%s/projects/Shinrai-Factory-Edition/edition.json\n' "$REPO" ;;
    *) die "unknown product $1" ;;
  esac
}

manifest_routes() {
  local product="$1"
  local manifest
  manifest="$(manifest_path "$product")"
  [[ -f "$manifest" ]] || die "missing manifest for $product: $manifest"
  printf '/%s\n' "$product"
  jq -r --arg base "/$product" '
    .navigation[]
    | ascii_downcase
    | gsub("[^a-z0-9]+"; "-")
    | sub("^-+"; "")
    | sub("-+$"; "")
    | select(length > 0)
    | "\($base)/\(.)"
  ' "$manifest"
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

status="$(request GET /launcher "$platform_cookie")"
assert_http "$status" "200" "launcher" || true
assert_shinrai_portal "launcher" || true
card_count="$(grep -o 'class="card"' "$body" | wc -l | tr -d ' ')"
[[ "$card_count" == "3" ]] || record_failure "launcher exposes $card_count memberships instead of 3"

declare -A product_cookies=()
declare -A active_product_cookies=()
declare -A cookies=()

for product in corporate education factory; do
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
    -X POST -H "Host: $PUBLIC_HOST" -H "Cookie: $platform_cookie" \
    "$BASE_URL/auth/switch/$product")"
  if [[ "$status" != "303" ]]; then
    record_failure "$product switch returned HTTP $status"
    continue
  fi
  product_cookies[$product]="$(cookie_from_headers "__Host-shinrai_${product}")"
  active_product_cookies[$product]="$(cookie_from_headers '__Host-shinrai_active_product')"
  if [[ -z "${product_cookies[$product]:-}" || -z "${active_product_cookies[$product]:-}" ]]; then
    record_failure "$product switch did not mint both product and active-product cookies"
    continue
  fi
  cookies[$product]="$platform_cookie; ${product_cookies[$product]}; ${active_product_cookies[$product]}"
done

for product in corporate education; do
  while IFS= read -r route; do
    status="$(request GET "$route" "${cookies[$product]:-}" "Accept: text/html")"
    assert_http "$status" "200" "$product route $route" || continue
    assert_shinrai_build_shell "$product route $route" || continue
    log "$product route $route=200 shinrai-shell=present"
  done < <(manifest_routes "$product")
done

for route in /factory/login; do
  status="$(request GET "$route" "" "Accept: text/html")"
  assert_http "$status" "200" "Factory public route $route" || continue
  grep -q 'Built by Shinrai' "$body" \
    || { record_failure "Factory public route $route is missing Shinrai attribution"; continue; }
  grep -q 'aria-label="Shinrai, Factory"' "$body" \
    || { record_failure "Factory public route $route is missing the Shinrai and Factory identity"; continue; }
  grep -q '<strong>Shinrai</strong>Factory' "$body" \
    || { record_failure "Factory public route $route is missing Factory product identity"; continue; }
  grep -q 'From drawing to <span>3D CAD.</span>' "$body" \
    || { record_failure "Factory public route $route is missing the minimal CAD journey"; continue; }
  if grep -q 'Shinrai Design' "$body"; then
    record_failure "Factory public route $route exposes the retired Shinrai Design login name"
    continue
  fi
  assert_no_legacy_branding "Factory public route $route" || continue
  log "factory public route $route=200 shinrai-branding=present"
done

while IFS= read -r route; do
  status="$(request GET "$route" "${cookies[factory]:-}" "Accept: text/html" "Origin: https://$PUBLIC_HOST")"
  assert_http "$status" "200" "Factory route $route" || continue
  assert_no_legacy_branding "Factory route $route" || continue
  log "factory route $route=200 legacy-branding=absent"
done < <(manifest_routes factory)

for disabled in \
  /education/mail \
  /education/calendar \
  /education/meeting \
  /api/education/mail/accounts \
  /api/education/mail/threads \
  /api/education/calendar-accounts \
  /api/education/calendars \
  /api/education/events \
  /api/education/meetings \
  /api/education/meeting-devices/code; do
  status="$(request GET "$disabled" "${cookies[education]:-}")"
  assert_http "$status" "404" "Education disabled surface $disabled" || continue
  log "education disabled surface $disabled=404"
done

status="$(request GET /corporate "${cookies[education]:-}" "Accept: text/html")"
assert_http "$status" "302|303|401|403" "Education cookie replay against Corporate" || true
log "cross-product replay guard=$status"

if (( failures > 0 )); then
  die "$failures route/theme failure(s)"
fi
log "PASS"
