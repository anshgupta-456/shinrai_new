#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_FACTORY_CAD_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_FACTORY_CAD_SMOKE_HOST:-shinrai.shristyverse.com}"
SOURCE_FILE="${SHINRAI_FACTORY_CAD_SOURCE_FILE:-}"
SOURCE_MATCH="${SHINRAI_FACTORY_CAD_SOURCE_MATCH:-143-260702-6003-CAD-143}"
KEEP_PROJECT="${SHINRAI_FACTORY_KEEP_CAD_SMOKE_PROJECT:-1}"
RUN_TIMEOUT_SECONDS="${SHINRAI_FACTORY_CAD_RUN_TIMEOUT_SECONDS:-900}"
POLL_SECONDS="${SHINRAI_FACTORY_CAD_POLL_SECONDS:-10}"

log() { printf '[shinrai-factory-cad-journey] %s\n' "$*"; }
die() { printf '[shinrai-factory-cad-journey] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$KEEP_PROJECT" =~ ^[01]$ ]] || die "SHINRAI_FACTORY_KEEP_CAD_SMOKE_PROJECT must be 0 or 1"
[[ "$RUN_TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]] || die "run timeout must be a positive integer"
[[ "$POLL_SECONDS" =~ ^[1-9][0-9]*$ ]] || die "poll interval must be a positive integer"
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
step_file="$(mktemp)"
stl_file="$(mktemp)"
project_id=""
conversation_id=""
stamp="$(date -u +%Y%m%dT%H%M%SZ)"

cleanup() {
  local rc=$?
  password=""
  if [[ "$KEEP_PROJECT" == "0" && -n "$project_id" && -n "${factory_cookies:-}" ]]; then
    curl -sS -o /dev/null --max-time 30 -X DELETE \
      -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST" \
      -H "Cookie: $factory_cookies" \
      "$BASE_URL/factory/api/projects/$project_id" || true
  fi
  rm -f -- "$headers" "$body" "$step_file" "$stl_file"
  exit "$rc"
}
trap cleanup EXIT

body_excerpt() { tr '\n' ' ' <"$body" | cut -c 1-800; }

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

request_json() {
  local method="$1" path="$2" payload="${3:-}" max_time="${4:-60}"
  local args=(-sS -D "$headers" -o "$body" -w '%{http_code}' --max-time "$max_time"
    -X "$method" -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST"
    -H "Accept: application/json" -H "Cookie: $factory_cookies")
  if [[ -n "$payload" ]]; then
    args+=(-H "Content-Type: application/json" --data "$payload")
  fi
  curl "${args[@]}" "$BASE_URL$path"
}

expect_code() {
  local code="$1" expected="$2" label="$3"
  [[ "$code" == "$expected" ]] || die "$label returned HTTP $code; body=$(body_excerpt)"
}

expect_prepared_project_code() {
  local code="$1" label="$2"
  case "$code" in
    200|201) return 0 ;;
    *) die "$label returned HTTP $code; body=$(body_excerpt)" ;;
  esac
}

status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' --max-time 60 \
  -H "Host: $PUBLIC_HOST" -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "email=$SHINRAI_OPERATOR_EMAIL" \
  --data-urlencode "password=$password" \
  "$BASE_URL/auth/login")"
expect_code "$status" 303 "platform login"
platform_cookie="$(cookie_from_headers '__Host-shinrai_platform')"
[[ -n "$platform_cookie" ]] || die "platform login did not mint a session cookie"

status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' --max-time 60 \
  -X POST -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST" \
  -H "Cookie: $platform_cookie" "$BASE_URL/auth/switch/factory")"
expect_code "$status" 303 "Factory product switch"
product_cookie="$(cookie_from_headers '__Host-shinrai_factory')"
active_cookie="$(cookie_from_headers '__Host-shinrai_active_product')"
[[ -n "$product_cookie" && -n "$active_cookie" ]] || die "Factory switch did not mint product routing cookies"
factory_cookies="$platform_cookie; $product_cookie; $active_cookie"
log "auth=ok product=factory"

if [[ -n "$SOURCE_FILE" ]]; then
  [[ -f "$SOURCE_FILE" && ! -L "$SOURCE_FILE" ]] || die "source file is missing or unsafe: $SOURCE_FILE"
  status="$(curl -sS -D "$headers" -o "$body" -w '%{http_code}' --max-time 120 \
    -X POST -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST" \
    -H "Accept: application/json" -H "Cookie: $factory_cookies" \
    -F "projectName=Factory CAD acceptance $stamp" \
    -F 'request=Review every source page and produce a complete evidence-linked drawing review.' \
    -F "files=@$SOURCE_FILE" \
    "$BASE_URL/api/factory/intake/workspace-project")"
  expect_prepared_project_code "$status" "direct drawing intake"
  source_label="file:$SOURCE_FILE"
else
  status="$(request_json GET /api/factory/corpus/files)"
  expect_code "$status" 200 "Factory corpus list"
  corpus_id="$(jq -er --arg match "$SOURCE_MATCH" '.files[] | select(.relativePath | contains($match)) | .id' "$body" | head -n 1)" \
    || die "no Factory corpus drawing matched: $SOURCE_MATCH"
  corpus_path="$(jq -er --arg id "$corpus_id" '.files[] | select(.id == $id) | .relativePath' "$body")"
  status="$(request_json POST "/api/factory/corpus/files/$(printf '%s' "$corpus_id" | jq -sRr @uri)/workspace-project" '{}')"
  expect_prepared_project_code "$status" "Factory corpus promotion"
  source_label="corpus:$corpus_path"
fi

project_id="$(jq -er '.workspaceProject.id' "$body")" || die "prepared project id is missing"
conversation_id="$(jq -er '.workspaceProject.conversationId' "$body")" || die "prepared conversation id is missing"
[[ "$project_id" =~ ^[A-Za-z0-9_-]+$ && "$conversation_id" =~ ^[A-Za-z0-9_-]+$ ]] \
  || die "prepared project identifiers are invalid"
log "source=$source_label project=$project_id"

persist_user_message() {
  local phase="$1" prompt="$2"
  local message_id="acceptance-user-$stamp-$phase"
  local payload
  payload="$(jq -cn --arg id "$message_id" --arg content "$prompt" '{id:$id,role:"user",content:$content}')"
  status="$(request_json PUT "/factory/api/projects/$project_id/conversations/$conversation_id/messages/$message_id" "$payload")"
  expect_code "$status" 200 "$phase user-message persistence"
}

start_run() {
  local phase="$1" skill="$2" prompt="$3"
  local assistant_id="acceptance-assistant-$stamp-$phase"
  local payload
  persist_user_message "$phase" "$prompt"
  payload="$(jq -cn \
    --arg agent 'grok-build' --arg message "$prompt" --arg project "$project_id" \
    --arg conversation "$conversation_id" --arg assistant "$assistant_id" \
    --arg request "factory-cad-smoke-$stamp-$phase" --arg skill "$skill" \
    '{agentId:$agent,message:$message,currentPrompt:$message,projectId:$project,conversationId:$conversation,sessionMode:"design",assistantMessageId:$assistant,clientRequestId:$request,skillId:$skill,skillIds:[$skill],model:"shinrai-genius",locale:"en"}')"
  status="$(request_json POST /factory/api/runs "$payload" 120)"
  expect_code "$status" 202 "$phase Shinrai Build run"
  jq -er '.runId' "$body" || die "$phase run id is missing"
}

wait_run() {
  local phase="$1" run_id="$2" started=$SECONDS run_status
  while (( SECONDS - started < RUN_TIMEOUT_SECONDS )); do
    status="$(request_json GET "/factory/api/runs/$run_id" '' 60)"
    expect_code "$status" 200 "$phase run status"
    run_status="$(jq -r '.status // "unknown"' "$body")"
    case "$run_status" in
      succeeded)
        log "$phase=passed run=$run_id"
        return 0
        ;;
      failed|canceled)
        die "$phase run ended as $run_status; body=$(body_excerpt)"
        ;;
      queued|running)
        log "$phase=$run_status elapsed=$((SECONDS - started))s"
        ;;
      *)
        die "$phase run returned unknown status: $run_status"
        ;;
    esac
    sleep "$POLL_SECONDS"
  done
  die "$phase run timed out after ${RUN_TIMEOUT_SECONDS}s"
}

review_prompt='Review every drawing page in order and reconstruct this Factory project as an editable, evidence-linked, non-manufacturing review. Use only project-intake.json and 01-source as evidence. Complete .factory/evidence-ledger.md, .factory/review-data.json, and the drawing-review HTML. Do not guess invisible geometry; record real conflicts or unresolved decisions.'
review_run="$(start_run review shinrai-drawing-reconstruction "$review_prompt")"
wait_run review "$review_run"

status="$(request_json GET "/factory/api/projects/$project_id/files")"
expect_code "$status" 200 "review artifact inventory"
jq -e '
  (.files | map(.path // .name)) as $paths
  | ($paths | index("project-intake.json")) != null
  and any($paths[]; endswith("-drawing-review.html"))
' "$body" >/dev/null || die "drawing review did not produce the complete evidence artifact set"

# The normal project inventory deliberately hides .factory control artifacts.
# Prove them through the authenticated raw-artifact boundary instead of
# weakening that UI/API hiding contract.
status="$(request_json GET "/factory/api/projects/$project_id/raw/.factory/evidence-ledger.md")"
expect_code "$status" 200 "drawing evidence ledger"
[[ "$(wc -c <"$body")" -gt 100 ]] || die "drawing evidence ledger is empty"

status="$(request_json GET "/factory/api/projects/$project_id/raw/.factory/review-data.json")"
expect_code "$status" 200 "structured drawing review"
jq -e '
  (.pages | type == "array" and length > 0)
  and (.requirements | type == "array" and length > 0)
' "$body" >/dev/null || die "structured drawing review is incomplete"
log "drawing-review=verified"

status="$(request_json PATCH "/factory/api/projects/$project_id" '{"skillId":"shinrai-parametric-cad"}')"
expect_code "$status" 200 "CAD skill selection"

cad_prompt='Prepare the evidence-linked parametric 3D CAD request for this Factory project. Read only the completed review artifacts and write only .factory/cad-request.json through the typed Shinrai CAD MCP. Include every visible part feature. Use an explicit evidence-supported derivation assumption when the drawing visibly establishes symmetry; otherwise stop with a specific unresolved decision. Do not generate CAD or execute code.'
cad_run="$(start_run cad-request shinrai-parametric-cad "$cad_prompt")"
wait_run cad-request "$cad_run"

status="$(request_json GET "/api/factory/cad/projects/$project_id/challenge")"
expect_code "$status" 200 "CAD challenge"
jq -e '
  .projectId == $project
  and (.requestSha256 | test("^[a-f0-9]{64}$"))
  and (.evidenceSha256 | test("^[a-f0-9]{64}$"))
  and .verificationCurrent == false
' --arg project "$project_id" "$body" >/dev/null || die "CAD challenge contract is invalid"
request_sha="$(jq -er '.requestSha256' "$body")"
evidence_sha="$(jq -er '.evidenceSha256' "$body")"
approval_payload="$(jq -cn --arg project "$project_id" --arg request "$request_sha" --arg evidence "$evidence_sha" --arg password "$password" \
  '{projectId:$project,requestSha256:$request,evidenceSha256:$evidence,password:$password}')"
status="$(request_json POST /factory/cad-approval "$approval_payload")"
expect_code "$status" 200 "fresh CAD re-authentication"
approval_token="$(jq -er '.approvalToken' "$body")" || die "single-use approval token is missing"

status="$(request_json POST "/api/factory/cad/projects/$project_id/generate" "$(jq -cn --arg token "$approval_token" '{approvalToken:$token}')" 180)"
expect_code "$status" 201 "deterministic CAD generation"
jq -e '
  .ok == true
  and (.files | index("04-cad/model.step")) != null
  and (.files | index("04-cad/model.stl")) != null
  and (.files | index("04-cad/verification.json")) != null
  and .verification.status == "draft_non_manufacturing"
  and .verification.shinraiCadValidation.solidCount == 1
' "$body" >/dev/null || die "CAD generation verification receipt is invalid"

status="$(request_json POST "/api/factory/cad/projects/$project_id/generate" "$(jq -cn --arg token "$approval_token" '{approvalToken:$token}')" 180)"
[[ "$status" != "201" ]] || die "single-use CAD approval token was replayable"

curl -fsS --max-time 120 -H "Host: $PUBLIC_HOST" -H "Cookie: $factory_cookies" \
  "$BASE_URL/factory/api/projects/$project_id/raw/04-cad/model.step" -o "$step_file"
curl -fsS --max-time 120 -H "Host: $PUBLIC_HOST" -H "Cookie: $factory_cookies" \
  "$BASE_URL/factory/api/projects/$project_id/raw/04-cad/model.stl" -o "$stl_file"
[[ "$(wc -c <"$step_file")" -gt 12 && "$(head -c 12 "$step_file")" == 'ISO-10303-21' ]] \
  || die "generated STEP artifact is invalid"
[[ "$(wc -c <"$stl_file")" -gt 84 ]] || die "generated STL artifact is invalid"

status="$(request_json GET "/api/factory/cad/projects/$project_id/challenge")"
expect_code "$status" 200 "post-generation CAD challenge"
jq -e '.verificationCurrent == true' "$body" >/dev/null || die "generated CAD is not bound to the current request/evidence hashes"

log "PASS project=$project_id source=$source_label outputs=STEP,STL,interactive-viewer status=draft_non_manufacturing"
