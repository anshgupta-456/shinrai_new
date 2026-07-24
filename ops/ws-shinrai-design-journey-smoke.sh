#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_DESIGN_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_DESIGN_SMOKE_HOST:-shinrai.shristyverse.com}"
REQUIRE_CONNECTORS="${SHINRAI_REQUIRE_CONNECTORS:-1}"
EXPECTED_MODEL_DIGEST="${SHINRAI_EXPECTED_MODEL_DIGEST:-sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000}"

log() { printf '[shinrai-journey] %s\n' "$*"; }
die() { printf '[shinrai-journey] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$REQUIRE_CONNECTORS" =~ ^[01]$ ]] || die "SHINRAI_REQUIRE_CONNECTORS must be 0 or 1"
[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "missing regular candidate environment: $ENV_FILE"

# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_EMAIL:-}" ]] || die "operator email is missing"
[[ -f "${SHINRAI_OPERATOR_PASSWORD_FILE:-}" && ! -L "$SHINRAI_OPERATOR_PASSWORD_FILE" ]] \
  || die "operator password file is missing or unsafe"
command -v curl >/dev/null || die "curl is required"
command -v jq >/dev/null || die "jq is required"

password="$(<"$SHINRAI_OPERATOR_PASSWORD_FILE")"
[[ -n "$password" ]] || die "operator password is empty"

headers="$(mktemp)"
body="$(mktemp)"
body2="$(mktemp)"
failures=0
connector_gaps=0
stamp="$(date -u +%Y%m%dT%H%M%SZ)"

cleanup() {
  password=""
  rm -f -- "$headers" "$body" "$body2"
}
trap cleanup EXIT

record_failure() {
  failures=$((failures + 1))
  printf '[shinrai-journey] FAIL: %s\n' "$*" >&2
}

record_gap() {
  connector_gaps=$((connector_gaps + 1))
  printf '[shinrai-journey] CONNECTOR-GAP: %s\n' "$*" >&2
}

body_excerpt() {
  tr '\n' ' ' <"$body" | cut -c 1-500
}

expect_http() {
  local code="$1" pattern="$2" label="$3"
  if ! [[ "$code" =~ ^($pattern)$ ]]; then
    record_failure "$label returned HTTP $code; body=$(body_excerpt)"
    return 1
  fi
}

expect_jq() {
  local expression="$1" label="$2"
  if ! jq -e "$expression" "$body" >/dev/null; then
    record_failure "$label response contract failed; body=$(body_excerpt)"
    return 1
  fi
}

request() {
  local method="$1"
  local path="$2"
  local cookies="${3:-}"
  local payload="${4:-}"
  local max_time="${5:-60}"
  shift 5 || true
  local args=(-sS -D "$headers" -o "$body" -w '%{http_code}' --max-time "$max_time" -X "$method" -H "Host: $PUBLIC_HOST" -H "Accept: application/json")
  if [[ -n "$cookies" ]]; then
    args+=(-H "Cookie: $cookies")
  fi
  for extra_header in "$@"; do
    args+=(-H "$extra_header")
  done
  if [[ -n "$payload" ]]; then
    args+=(-H "Content-Type: application/json" --data "$payload")
  fi
  curl "${args[@]}" "$BASE_URL$path"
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

status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
  -H "Host: $PUBLIC_HOST" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "email=$SHINRAI_OPERATOR_EMAIL" \
  --data-urlencode "password=$password" \
  "$BASE_URL/auth/login")"
[[ "$status" == "303" ]] || die "login returned HTTP $status"
platform_cookie="$(cookie_from_headers '__Host-shinrai_platform')"
[[ -n "$platform_cookie" ]] || die "login did not mint the platform cookie"

declare -A product_cookies=()
declare -A active_product_cookies=()
declare -A cookies=()

for product in corporate education factory; do
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' \
    -X POST -H "Host: $PUBLIC_HOST" -H "Cookie: $platform_cookie" \
    "$BASE_URL/auth/switch/$product")"
  [[ "$status" == "303" ]] || die "$product switch returned HTTP $status"
  product_cookies[$product]="$(cookie_from_headers "__Host-shinrai_${product}")"
  active_product_cookies[$product]="$(cookie_from_headers '__Host-shinrai_active_product')"
  [[ -n "${product_cookies[$product]}" ]] || die "$product switch did not mint a product cookie"
  [[ -n "${active_product_cookies[$product]}" ]] || die "$product switch did not mint an active-product routing cookie"
  cookies[$product]="$platform_cookie; ${product_cookies[$product]}; ${active_product_cookies[$product]}"
done
log "auth=ok memberships=corporate,education,factory"

assert_shinrai_surface() {
  local label="$1"
  grep -q 'Built by Shinrai' "$body" || { record_failure "$label missing Shinrai attribution"; return 1; }
  if grep -qi 'Open Design' "$body"; then
    record_failure "$label exposes legacy Open Design branding"
    return 1
  fi
}

approval_by_hash() {
  local action="$1"
  local hash="$2"
  jq -cer --arg action "$action" --arg hash "$hash" \
    '.approvals[] | select(.action == $action and .payload_hash == $hash)' "$body"
}

refresh_approvals() {
  local product="$1"
  local cookie_bundle="$2"
  status="$(request GET "/api/$product/approvals" "$cookie_bundle" "" 60)"
  expect_http "$status" "200" "$product approvals list" || return 1
  expect_jq '.approvals | type == "array"' "$product approvals list" || return 1
}

confirm_approval_from_file() {
  local product="$1"
  local cookie_bundle="$2"
  local approval_file="$3"
  local id hash
  id="$(jq -er '.id' "$approval_file")" || return 1
  hash="$(jq -er '.payload_hash' "$approval_file")" || return 1
  status="$(request POST "/api/$product/approvals/$id/confirm" "$cookie_bundle" "$(jq -cn --arg hash "$hash" '{payload_hash:$hash,human_confirmation:true}')" 60)"
  expect_http "$status" "200" "$product approval confirm" || return 1
  expect_jq '.schema == "shinrai.approval-action.v1" and .approval.status == "confirmed"' "$product approval confirm" || return 1
}

execute_approval_from_file() {
  local product="$1"
  local cookie_bundle="$2"
  local approval_file="$3"
  local id hash
  id="$(jq -er '.id' "$approval_file")" || return 1
  hash="$(jq -er '.payload_hash' "$approval_file")" || return 1
  status="$(request POST "/api/$product/approvals/$id/execute" "$cookie_bundle" "$(jq -cn --arg hash "$hash" '{payload_hash:$hash,deliberate_execute:true}')" 120)"
  expect_http "$status" "200" "$product approval execute" || return 1
  expect_jq '.schema == "shinrai.approval-action.v1" and .approval.status == "executed"' "$product approval execute" || return 1
}

run_corporate() {
  log "corporate: start"
  for route in /corporate /corporate/mail /corporate/calendar /corporate/meeting /corporate/approvals; do
    status="$(request GET "$route" "${cookies[corporate]}" "" 60 "Accept: text/html")"
    expect_http "$status" "200" "Corporate route $route" || return
    assert_shinrai_surface "Corporate route $route" || return
  done

  for endpoint in \
    /api/corporate/mail/accounts \
    /api/corporate/mail/threads \
    /api/corporate/mail/folders \
    /api/corporate/mail/tags \
    /api/corporate/calendar-accounts \
    /api/corporate/calendars \
    /api/corporate/events \
    /api/corporate/event-occurrences \
    /api/corporate/meetings \
    /api/corporate/approvals; do
    status="$(request GET "$endpoint" "${cookies[corporate]}" "" 60)"
    expect_http "$status" "200" "Corporate API $endpoint" || return
  done

  status="$(request GET /api/corporate/mail/accounts "${cookies[corporate]}" "" 60)"
  expect_http "$status" "200" "Corporate mail accounts" || return
  mail_account_id="$(jq -er '.[0].id // empty' "$body" 2>/dev/null || true)"
  if [[ -z "$mail_account_id" ]]; then
    mail_payload="$(jq -cn \
      --arg label "Shinrai journey mailbox $stamp" \
      --arg user "shinrai.acceptance@example.invalid" \
      --arg pass "candidate-only-$stamp" \
      '{label:$label,host:"imap.gmail.com",port:993,username:$user,password:$pass,smtp:{host:"smtp.gmail.com",port:465,username:$user,password:$pass,from_address:$user}}')"
    status="$(request POST /api/corporate/mail/accounts "${cookies[corporate]}" "$mail_payload" 60)"
    expect_http "$status" "201" "Corporate mail account create" || return
    mail_account_id="$(jq -er '.id' "$body")" || { record_failure "Corporate mail account create did not return an id"; return; }
  fi

  mail_draft_payload="$(jq -cn \
    --arg account_id "$mail_account_id" \
    --arg subject "Shinrai journey draft $stamp" \
    '{account_id:$account_id,to:["acceptance@example.com"],subject:$subject,body_text:"This is an approval-gated Shinrai Mail journey draft. Do not send externally during smoke verification."}')"
  status="$(request POST /api/corporate/mail/drafts "${cookies[corporate]}" "$mail_draft_payload" 60)"
  expect_http "$status" "201" "Corporate mail draft" || return
  expect_jq '.status == "approval_required" and (.payload_hash | test("^sha256:[a-f0-9]{64}$"))' "Corporate mail draft" || return
  mail_hash="$(jq -er '.payload_hash' "$body")" || return
  refresh_approvals corporate "${cookies[corporate]}" || return
  approval_by_hash mail_send "$mail_hash" >"$body2" || { record_failure "Corporate mail approval was not listed"; return; }
  confirm_approval_from_file corporate "${cookies[corporate]}" "$body2" || return
  log "corporate: mail draft approval confirmed; send execution intentionally not performed"

  status="$(request GET /api/corporate/calendars "${cookies[corporate]}" "" 60)"
  expect_http "$status" "200" "Corporate calendars" || return
  calendar_id="$(jq -er '.[0].id // empty' "$body" 2>/dev/null || true)"
  if [[ -n "$calendar_id" ]]; then
    event_payload="$(jq -cn \
      --arg calendar_id "$calendar_id" \
      --arg title "Shinrai journey event $stamp" \
      '{calendar_id:$calendar_id,title:$title,description:"Approval-gated Shinrai Calendar journey draft.",starts_at:"2026-08-01T09:00:00.000Z",ends_at:"2026-08-01T09:30:00.000Z",timezone:"UTC",attendees:["acceptance@example.com"]}')"
    status="$(request POST /api/corporate/event-drafts "${cookies[corporate]}" "$event_payload" 60)"
    expect_http "$status" "201" "Corporate event draft" || return
    expect_jq '.status == "approval_required" and (.payload_hash | test("^sha256:[a-f0-9]{64}$"))' "Corporate event draft" || return
    event_hash="$(jq -er '.payload_hash' "$body")" || return
    refresh_approvals corporate "${cookies[corporate]}" || return
    approval_by_hash calendar_event_create "$event_hash" >"$body2" || { record_failure "Corporate event approval was not listed"; return; }
    confirm_approval_from_file corporate "${cookies[corporate]}" "$body2" || return
    log "corporate: calendar event draft approval confirmed; CalDAV write execution intentionally not performed"
  else
    record_gap "Corporate has no synced CalDAV calendar; event draft/writeback acceptance needs a real test calendar"
  fi

  status="$(request POST /api/corporate/meeting-devices/code "${cookies[corporate]}" "{}" 60)"
  expect_http "$status" "201" "Corporate meeting device code" || return
  device_code="$(jq -er '.code' "$body")" || { record_failure "Corporate meeting device code missing"; return; }
  status="$(request POST /api/corporate/meeting-devices/exchange "" "$(jq -cn --arg code "$device_code" '{code:$code}')" 60)"
  expect_http "$status" "200" "Corporate meeting device exchange" || return
  device_assertion="$(jq -er '.device_assertion' "$body")" || { record_failure "Corporate meeting device assertion missing"; return; }
  meeting_id="journey-meeting-$stamp"
  meeting_payload="$(jq -cn \
    --arg id "$meeting_id" \
    --arg title "Shinrai journey meeting $stamp" \
    '{id:$id,title:$title,started_at:"2026-08-01T10:00:00.000Z",ended_at:"2026-08-01T10:15:00.000Z",recording_consent:false,audio_present:false,transcript:[{speaker:"S1",start:0,end:6,text:"We approved the Shinrai corporate demo scope and need a concise client-ready summary."},{speaker:"S2",start:6,end:14,text:"Action item: Aki will prepare the Factory evidence packet by Friday. The owner for calendar follow-up is to be confirmed."}]}')"
  status="$(request POST /api/corporate/meetings/sync "" "$meeting_payload" 60 "Authorization: Bearer $device_assertion")"
  expect_http "$status" "200" "Corporate meeting sync" || return
  if ! jq -e --arg id "$meeting_id" '.id == $id and .synced == true and .audio_retention_days == 0' "$body" >/dev/null; then
    record_failure "Corporate meeting sync response contract failed; body=$(body_excerpt)"
    return
  fi
  status="$(request POST "/api/corporate/meetings/$meeting_id/summarize" "${cookies[corporate]}" "{}" 600)"
  expect_http "$status" "200" "Corporate meeting summarize" || return
  if ! jq -e --arg digest "$EXPECTED_MODEL_DIGEST" '.artifact.type == "meeting_summary" and .provenance.model_alias == "shinrai-genius" and .provenance.model_artifact_digest == $digest and (.artifact.source_refs | length > 0) and (.artifact.payload.summary | type == "string")' "$body" >/dev/null; then
    record_failure "Corporate meeting summarize response contract failed; body=$(body_excerpt)"
    return
  fi
  status="$(request POST "/api/corporate/meetings/$meeting_id/minutes-draft" "${cookies[corporate]}" "{}" 120)"
  expect_http "$status" "201" "Corporate meeting minutes draft" || return
  expect_jq '.action == "meeting_minutes_writeback" and .status == "approval_required" and (.payload_hash | test("^sha256:[a-f0-9]{64}$"))' "Corporate meeting minutes draft" || return
  minutes_hash="$(jq -er '.payload_hash' "$body")" || return
  refresh_approvals corporate "${cookies[corporate]}" || return
  approval_by_hash meeting_minutes_writeback "$minutes_hash" >"$body2" || { record_failure "Corporate meeting approval was not listed"; return; }
  confirm_approval_from_file corporate "${cookies[corporate]}" "$body2" || return
  refresh_approvals corporate "${cookies[corporate]}" || return
  approval_by_hash meeting_minutes_writeback "$minutes_hash" >"$body2" || { record_failure "Corporate confirmed meeting approval was not listed"; return; }
  execute_approval_from_file corporate "${cookies[corporate]}" "$body2" || return
  log "corporate: meeting summary and minutes approval executed"
}

run_education() {
  log "education: start"
  for route in /education /education/grading /education/exams /education/approvals; do
    status="$(request GET "$route" "${cookies[education]}" "" 60 "Accept: text/html")"
    expect_http "$status" "200" "Education route $route" || return
    assert_shinrai_surface "Education route $route" || return
  done

  for disabled in /education/mail /education/calendar /education/meeting /api/education/mail/threads /api/education/calendars /api/education/meetings; do
    status="$(request GET "$disabled" "${cookies[education]}" "" 60)"
    expect_http "$status" "404" "Education disabled surface $disabled" || return
  done

  rubric_payload="$(jq -cn \
    --arg title "Shinrai journey rubric $stamp" \
    '{title:$title,criteria:[{id:"analysis",description:"Source-grounded analysis",max_points:6},{id:"sources",description:"Citation quality",max_points:4}]}')"
  status="$(request POST /api/education/rubric-drafts "${cookies[education]}" "$rubric_payload" 60)"
  expect_http "$status" "201" "Education rubric draft" || return
  rubric_id="$(jq -er '.id' "$body")" || { record_failure "Education rubric id missing"; return; }

  submission_id="journey-submission-$stamp"
  grade_payload="$(jq -cn \
    --arg rubric_id "$rubric_id" \
    '{rubric_id:$rubric_id,criteria:[{criterion_id:"analysis",points:5,source_refs:["course/demo/submission#analysis"],rationale:"The answer connects its claim to the supplied course source."},{criterion_id:"sources",points:4,source_refs:["course/demo/submission#sources"],rationale:"The response cites both required source excerpts."}]}')"
  status="$(request POST "/api/education/submissions/$submission_id/grade-drafts" "${cookies[education]}" "$grade_payload" 600)"
  expect_http "$status" "201" "Education grade draft" || return
  expect_jq '.status == "approval_required" and .approval.action == "grade_commit" and (.approval.payload_hash | test("^sha256:[a-f0-9]{64}$"))' "Education grade draft" || return
  grade_hash="$(jq -er '.approval.payload_hash' "$body")" || return
  refresh_approvals education "${cookies[education]}" || return
  approval_by_hash grade_commit "$grade_hash" >"$body2" || { record_failure "Education grade approval was not listed"; return; }
  confirm_approval_from_file education "${cookies[education]}" "$body2" || return
  refresh_approvals education "${cookies[education]}" || return
  approval_by_hash grade_commit "$grade_hash" >"$body2" || { record_failure "Education confirmed grade approval was not listed"; return; }
  execute_approval_from_file education "${cookies[education]}" "$body2" || return
  log "education: grade approval executed"

  exam_payload="$(jq -cn \
    --arg title "Shinrai journey exam $stamp" \
    '{title:$title,expected_total_points:10,questions:[{prompt:"Explain how Shinrai Design keeps product data separated.",answer_key:"A correct answer names product-scoped data, memory, credentials, and approvals.",points:10,source_refs:["course/demo/source#boundaries"]}]}')"
  status="$(request POST /api/education/exam-drafts "${cookies[education]}" "$exam_payload" 60)"
  expect_http "$status" "201" "Education exam draft" || return
  exam_id="$(jq -er '.id' "$body")" || { record_failure "Education exam id missing"; return; }
  status="$(request POST "/api/education/exam-drafts/$exam_id/publish-draft" "${cookies[education]}" "{}" 60)"
  expect_http "$status" "201" "Education exam publish draft" || return
  expect_jq '.status == "approval_required" and .approval.action == "exam_publish" and (.approval.payload_hash | test("^sha256:[a-f0-9]{64}$"))' "Education exam publish draft" || return
  exam_hash="$(jq -er '.approval.payload_hash' "$body")" || return
  refresh_approvals education "${cookies[education]}" || return
  approval_by_hash exam_publish "$exam_hash" >"$body2" || { record_failure "Education exam approval was not listed"; return; }
  confirm_approval_from_file education "${cookies[education]}" "$body2" || return
  refresh_approvals education "${cookies[education]}" || return
  approval_by_hash exam_publish "$exam_hash" >"$body2" || { record_failure "Education confirmed exam approval was not listed"; return; }
  execute_approval_from_file education "${cookies[education]}" "$body2" || return
  log "education: exam publish approval executed"
}

run_factory() {
  log "factory: start"
  status="$(request GET /factory "${cookies[factory]}" "" 60 "Accept: text/html")"
  expect_http "$status" "200" "Factory route" || return
  if grep -qi 'Open Design' "$body"; then
    record_failure "Factory route exposes legacy Open Design branding"
    return
  fi
  log "factory: static workspace loaded; Factory provenance is gated on agent responses and generated artifacts"

  status="$(request GET /factory/api/projects "${cookies[factory]}" "" 60 "Origin: https://$PUBLIC_HOST")"
  expect_http "$status" "200" "Factory browser-origin project API" || return
  expect_jq '.projects | type == "array"' "Factory browser-origin project API" || return

  status="$(request GET /factory/api/health "${cookies[factory]}" "" 60 "Origin: https://$PUBLIC_HOST")"
  if [[ "$status" != "200" && "$status" != "404" ]]; then
    record_failure "Factory health route returned HTTP $status; body=$(body_excerpt)"
    return
  fi

  status="$(request GET /api/factory/approvals "${cookies[factory]}" "" 60)"
  if [[ "$status" != "409" && "$status" != "404" && "$status" != "200" ]]; then
    record_failure "Factory approval boundary returned unexpected HTTP $status; body=$(body_excerpt)"
    return
  fi
  log "factory: launcher and browser-origin boundary verified"
}

run_corporate || true
run_education || true
run_factory || true

if (( connector_gaps > 0 )); then
  log "connector_gaps=$connector_gaps"
fi
if (( failures > 0 )); then
  die "$failures journey failure(s)"
fi
if (( connector_gaps > 0 && REQUIRE_CONNECTORS == 1 )); then
  die "$connector_gaps connector acceptance gap(s); set SHINRAI_REQUIRE_CONNECTORS=0 only for non-destructive development smoke"
fi

log "PASS"
