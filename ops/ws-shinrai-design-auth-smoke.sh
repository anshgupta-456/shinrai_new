#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_DESIGN_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_DESIGN_SMOKE_HOST:-shinrai.shristyverse.com}"

die() { printf '[shinrai-auth-smoke] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[shinrai-auth-smoke] %s\n' "$*"; }

[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "missing regular candidate environment: $ENV_FILE"
# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_EMAIL:-}" ]] || die "operator email is missing"
[[ -f "${SHINRAI_OPERATOR_PASSWORD_FILE:-}" && ! -L "$SHINRAI_OPERATOR_PASSWORD_FILE" ]] \
  || die "operator password file is missing or unsafe"
password="$(<"$SHINRAI_OPERATOR_PASSWORD_FILE")"
[[ -n "$password" ]] || die "operator password is empty"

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
log "launcher=200 memberships=3 attribution=present"

declare -A product_cookies=()
for product in corporate education factory; do
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
    -X POST -H "Host: $PUBLIC_HOST" -H "Cookie: $platform_cookie" \
    "$BASE_URL/auth/switch/$product")"
  [[ "$status" == "303" ]] || die "$product switch returned HTTP $status"
  product_cookies[$product]="$(cookie_from_headers "__Host-shinrai_${product}")"
  [[ -n "${product_cookies[$product]}" ]] || die "$product switch did not mint a product cookie"

  status="$(curl -sS -o "$body" -w '%{http_code}' \
    -H "Host: $PUBLIC_HOST" \
    -H "Cookie: $platform_cookie; ${product_cookies[$product]}" \
    "$BASE_URL/$product")"
  [[ "$status" == "200" ]] || die "$product route returned HTTP $status"
  if [[ "$product" == "factory" ]]; then
    # Factory's provenance is rendered by its hydrated native workspace rather
    # than the initial SPA document, so the browser gate owns that assertion.
    log "$product=200 attribution=browser-gated"
  else
    grep -q 'Built by Shinrai' "$body" || die "$product route is missing Shinrai attribution"
    log "$product=200 attribution=present"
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
log "PASS"
