#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
BASE_URL="${SHINRAI_FACTORY_CAD_SMOKE_URL:-http://127.0.0.1:3210}"
PUBLIC_HOST="${SHINRAI_FACTORY_CAD_SMOKE_HOST:-shinrai.shristyverse.com}"
SOURCE_FILE="${SHINRAI_FACTORY_CAD_SOURCE_FILE:-}"
SOURCE_MATCH="${SHINRAI_FACTORY_CAD_SOURCE_MATCH:-636-260302-4951}"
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
command -v sha256sum >/dev/null || die "sha256sum is required"

# shellcheck disable=SC1090
source "$ENV_FILE"
[[ -n "${SHINRAI_OPERATOR_EMAIL:-}" ]] || die "operator email is missing"
[[ -f "${SHINRAI_OPERATOR_PASSWORD_FILE:-}" && ! -L "$SHINRAI_OPERATOR_PASSWORD_FILE" ]] \
  || die "operator password file is missing or unsafe"
SOURCE_SHA256="${SHINRAI_FACTORY_CAD_SOURCE_SHA256:-}"
[[ "$SOURCE_SHA256" =~ ^[a-f0-9]{64}$ ]] \
  || die "SHINRAI_FACTORY_CAD_SOURCE_SHA256 must seal the exact acceptance PDF"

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

header_from_headers() {
  local name="$1"
  awk -v wanted="$name" '
    {
      line = $0
      split(line, fields, ":")
      if (tolower(fields[1]) == tolower(wanted)) {
        sub(/^[^:]+:[[:space:]]*/, "", line)
        sub(/\r$/, "", line)
        print line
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

request_json_path_as_is() {
  local method="$1" path="$2" payload="${3:-}" max_time="${4:-60}"
  local args=(-sS --path-as-is -D "$headers" -o "$body" -w '%{http_code}' --max-time "$max_time"
    -X "$method" -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST"
    -H "Accept: application/json" -H "Cookie: $factory_cookies")
  if [[ -n "$payload" ]]; then
    args+=(-H "Content-Type: application/json" --data "$payload")
  fi
  curl "${args[@]}" "$BASE_URL$path"
}

refresh_factory_auth() {
  local status
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' --max-time 60 \
    -H "Host: $PUBLIC_HOST" -H 'Content-Type: application/x-www-form-urlencoded' \
    --data-urlencode "email=$SHINRAI_OPERATOR_EMAIL" \
    --data-urlencode "password=$password" \
    "$BASE_URL/auth/login")"
  expect_code "$status" 303 "Factory session refresh login"
  platform_cookie="$(cookie_from_headers '__Host-shinrai_platform')"
  [[ -n "$platform_cookie" ]] || die "session refresh did not mint a platform cookie"
  status="$(curl -sS -D "$headers" -o /dev/null -w '%{http_code}' --max-time 60 \
    -X POST -H "Host: $PUBLIC_HOST" -H "Origin: https://$PUBLIC_HOST" \
    -H "Cookie: $platform_cookie" "$BASE_URL/auth/switch/factory")"
  expect_code "$status" 303 "Factory session refresh switch"
  product_cookie="$(cookie_from_headers '__Host-shinrai_factory')"
  active_cookie="$(cookie_from_headers '__Host-shinrai_active_product')"
  [[ -n "$product_cookie" && -n "$active_cookie" ]] || die "session refresh did not mint Factory cookies"
  factory_cookies="$platform_cookie; $product_cookie; $active_cookie"
}

expect_code() {
  local code="$1" expected="$2" label="$3"
  [[ "$code" == "$expected" ]] || die "$label returned HTTP $code; body=$(body_excerpt)"
}

expect_error_code() {
  local code="$1" expected_http="$2" expected_error="$3" label="$4"
  expect_code "$code" "$expected_http" "$label"
  jq -e --arg expected "$expected_error" '.code == $expected' "$body" >/dev/null \
    || die "$label did not return $expected_error; body=$(body_excerpt)"
}

expect_prepared_project_code() {
  local code="$1" label="$2"
  case "$code" in
    200|201) return 0 ;;
    *) die "$label returned HTTP $code; body=$(body_excerpt)" ;;
  esac
}

assert_protected_cad_hidden() {
  local phase="$1" protected_path expected_error
  if [[ "$phase" == "before-review" ]]; then
    expected_error="CAD_REVIEW_NOT_READY"
  else
    expected_error="FACTORY_CAD_ARTIFACT_BLOCKED"
  fi
  status="$(request_json GET "/factory/api/projects/$project_id/files")"
  expect_code "$status" 200 "$phase protected CAD inventory"
  jq -e '
    (.files | map(.path // .name)) as $paths
    | all([
        "04-cad/model.step",
        "04-cad/model.stl",
        "04-cad/model-preview.svg",
        "04-cad/verification.json"
      ][]; . as $protected | ($paths | index($protected)) == null)
  ' "$body" >/dev/null || die "$phase exposed protected CAD artifacts in the project inventory"

  for protected_path in \
    "/factory/api/projects/$project_id/raw/04-cad/model.stl" \
    "/factory/api/projects/$project_id/files/04-cad/model.step"; do
    status="$(request_json GET "$protected_path")"
    expect_code "$status" 409 "$phase protected CAD direct access"
    jq -e --arg expected "$expected_error" '.code == $expected' "$body" >/dev/null \
      || die "$phase protected CAD direct access did not fail closed with $expected_error; body=$(body_excerpt)"
  done
}

assert_protected_cad_alias_boundary() {
  local phase="$1" current="$2" expected_step_sha="${3:-}" expected_stl_sha="${4:-}"
  local alias_path

  alias_path="/factory/api/projects/$project_id/raw/04-cad%5Cmodel.stl"
  status="$(request_json_path_as_is GET "$alias_path")"
  if [[ "$current" == "1" ]]; then
    expect_code "$status" 200 "$phase encoded-backslash CAD alias"
    [[ "$(header_from_headers 'X-Shinrai-CAD-Store')" == "protected-external-snapshot" ]] \
      || die "$phase encoded-backslash alias did not terminate at the protected external snapshot"
    [[ "$(sha256sum "$body" | awk '{print $1}')" == "$expected_stl_sha" ]] \
      || die "$phase encoded-backslash alias returned different STL bytes"
  else
    expect_error_code "$status" 409 "FACTORY_CAD_ARTIFACT_BLOCKED" "$phase encoded-backslash CAD alias"
  fi

  alias_path="/factory/api/projects/$project_id/files/04-cad//model.step"
  status="$(request_json_path_as_is GET "$alias_path")"
  if [[ "$current" == "1" ]]; then
    expect_code "$status" 200 "$phase doubled-slash CAD alias"
    [[ "$(sha256sum "$body" | awk '{print $1}')" == "$expected_step_sha" ]] \
      || die "$phase doubled-slash alias returned different STEP bytes"
  else
    expect_error_code "$status" 409 "FACTORY_CAD_ARTIFACT_BLOCKED" "$phase doubled-slash CAD alias"
  fi

  alias_path="/factory/api/projects/$project_id/raw/04-cad/%2e%2e/04-cad/model.stl"
  status="$(request_json_path_as_is GET "$alias_path")"
  expect_error_code "$status" 409 "FACTORY_CAD_ARTIFACT_PATH_INVALID" "$phase reserved-dot CAD alias"

  alias_path="/factory/api/projects/$project_id/raw/04-cad/unknown-probe.bin"
  status="$(request_json_path_as_is GET "$alias_path")"
  expect_error_code "$status" 404 "FACTORY_CAD_ARTIFACT_NOT_FOUND" "$phase unknown reserved CAD artifact"
}

assert_protected_cad_search_excluded() {
  local phase="$1" needle="$2" encoded_needle
  encoded_needle="$(printf '%s' "$needle" | jq -sRr @uri)"
  status="$(request_json GET "/factory/api/projects/$project_id/search?q=$encoded_needle&pattern=04-cad%2F*")"
  expect_code "$status" 200 "$phase protected CAD search"
  jq -e '
    all(.matches[]?;
      .file != "04-cad/model.step"
      and .file != "04-cad/model.stl"
      and .file != "04-cad/model-preview.svg"
      and .file != "04-cad/verification.json")
  ' "$body" >/dev/null || die "$phase generic search exposed a protected CAD artifact"
}

assert_protected_cad_mutations_blocked() {
  local phase="$1" scratch="cad-boundary-probe.txt" payload

  payload="$(jq -cn --arg name "$scratch" --arg content "$phase boundary probe" \
    '{name:$name,content:$content,encoding:"utf8",overwrite:true}')"
  status="$(request_json POST "/factory/api/projects/$project_id/files" "$payload")"
  expect_code "$status" 200 "$phase harmless mutation-control write"

  payload="$(jq -cn --arg content '{"forged":true}' \
    '{name:"04-cad/verification.json",content:$content,encoding:"utf8",overwrite:true}')"
  status="$(request_json POST "/factory/api/projects/$project_id/files" "$payload")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase protected CAD generic write"

  payload="$(jq -cn --arg from "$scratch" '{from:$from,to:"04-cad/model.step"}')"
  status="$(request_json POST "/factory/api/projects/$project_id/files/rename" "$payload")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase rename into protected CAD path"

  payload="$(jq -cn --arg to "cad-boundary-moved-$phase.txt" '{from:"04-cad/model.step",to:$to}')"
  status="$(request_json POST "/factory/api/projects/$project_id/files/rename" "$payload")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase rename from protected CAD path"

  status="$(request_json_path_as_is DELETE "/factory/api/projects/$project_id/files/04-cad%5Cmodel.stl")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase protected CAD delete"

  status="$(request_json_path_as_is POST "/factory/api/projects/$project_id/files/04-cad//verification.json/versions/forged/restore" '{}')"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase protected CAD version restore"

  status="$(request_json DELETE "/factory/api/projects/$project_id/folders" '{"path":"04-cad"}')"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase protected CAD folder delete"
}

assert_generic_cad_surfaces_blocked() {
  local phase="$1" forged_message_id payload

  status="$(request_json GET "/factory/api/projects/$project_id/export/manifest")"
  expect_error_code "$status" 403 "FACTORY_CAD_GENERIC_EXPORT_DISABLED" "$phase generic export manifest"

  status="$(request_json GET "/factory/api/projects/$project_id/archive")"
  expect_error_code "$status" 403 "FACTORY_CAD_GENERIC_EXPORT_DISABLED" "$phase whole-project archive"

  status="$(request_json GET "/factory/api/runs/$cad_run/result-package")"
  expect_error_code "$status" 403 "FACTORY_CAD_GENERIC_EXPORT_DISABLED" "$phase generic run result package"

  payload="$(jq -cn '{attachments:["04-cad\\model.step"]}')"
  status="$(request_json POST "/factory/api/runs" "$payload")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase protected run attachment"

  forged_message_id="cad-boundary-message-$stamp-$phase"
  payload="$(jq -cn --arg id "$forged_message_id" --arg run "$cad_run" '{
    id:$id,
    role:"assistant",
    content:"bounded protected-path rejection probe",
    runId:$run,
    attachments:[{path:"04-cad/model.step"}],
    commentAttachments:[{file:"04-cad/model.stl"}],
    producedFiles:["04-cad/model-preview.svg"],
    traceObjectFiles:[{name:"04-cad/verification.json"}],
    preTurnFileNames:["04-cad//model.step"]
  }')"
  status="$(request_json PUT "/factory/api/projects/$project_id/conversations/$conversation_id/messages/$forged_message_id" "$payload")"
  expect_error_code "$status" 403 "FACTORY_CAD_ARTIFACT_PROTECTED" "$phase forged protected message metadata"

  status="$(request_json GET "/factory/api/projects/$project_id/conversations/$conversation_id/messages")"
  expect_code "$status" 200 "$phase conversation message inventory"
  jq -e --arg forged "$forged_message_id" '
    def protected_path:
      type == "string"
      and (gsub("\\\\"; "/") | gsub("/+"; "/") | sub("^\\./"; "")
        | test("(^|/)04-cad(?:/|$)"; "i"));
    ([.messages[]?
      | (.attachments // []),
        (.commentAttachments // []),
        (.producedFiles // []),
        (.traceObjectFiles // []),
        (.preTurnFileNames // [])
      | .. | strings]) as $references
    | all(.messages[]?; .id != $forged)
      and all($references[]; protected_path | not)
  ' "$body" >/dev/null || die "$phase conversation metadata exposed a protected CAD path"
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
  [[ "$(sha256sum "$SOURCE_FILE" | awk '{print $1}')" == "$SOURCE_SHA256" ]] \
    || die "local acceptance source differs from SHINRAI_FACTORY_CAD_SOURCE_SHA256"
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
  corpus_match_count="$(jq -r --arg match "$SOURCE_MATCH" '[.files[] | select(.relativePath | contains($match))] | length' "$body")"
  [[ "$corpus_match_count" == "1" ]] \
    || die "Factory corpus match must identify exactly one sealed drawing; match=$SOURCE_MATCH count=$corpus_match_count"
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

status="$(request_json GET "/factory/api/projects/$project_id/raw/project-intake.json")"
expect_code "$status" 200 "sealed Factory project intake"
source_project_path="$(jq -er '
  select(.schemaVersion == 1)
  | .attachments
  | select(type == "array" and length == 1)
  | .[0]
  | select(.sha256 == $sha)
  | .projectPath
' --arg sha "$SOURCE_SHA256" "$body")" || die "prepared project intake does not bind the sealed acceptance PDF"
[[ "$source_project_path" != /* && ! "$source_project_path" =~ (^|/)\.\.(/|$) ]] \
  || die "prepared project source path is unsafe"
source_url_path="$(printf '%s' "$source_project_path" | jq -sRr 'split("/") | map(@uri) | join("/")')"
status="$(request_json GET "/factory/api/projects/$project_id/raw/$source_url_path")"
expect_code "$status" 200 "sealed Factory source artifact"
[[ "$(head -c 5 "$body")" == '%PDF-' ]] || die "sealed Factory source artifact is not a PDF"
[[ "$(sha256sum "$body" | awk '{print $1}')" == "$SOURCE_SHA256" ]] \
  || die "prepared Factory source bytes differ from the sealed acceptance digest"
assert_protected_cad_hidden "before-review"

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
    --arg source "$source_project_path" \
    '{agentId:$agent,message:$message,currentPrompt:$message,projectId:$project,conversationId:$conversation,sessionMode:"design",assistantMessageId:$assistant,clientRequestId:$request,skillId:$skill,skillIds:[$skill],model:"shinrai-genius",locale:"en",attachments:[$source]}')"
  status="$(request_json POST /factory/api/runs "$payload" 120)"
  expect_code "$status" 202 "$phase Shinrai Build run"
  jq -er '.runId' "$body" || die "$phase run id is missing"
}

wait_run() {
  local phase="$1" run_id="$2" started=$SECONDS run_status
  while (( SECONDS - started < RUN_TIMEOUT_SECONDS )); do
    status="$(request_json GET "/factory/api/runs/$run_id" '' 60)"
    if [[ "$status" == "401" ]]; then
      log "$phase=session-expired; refreshing product assertion"
      refresh_factory_auth
      continue
    fi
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

review_prompt='Review every drawing page in order and reconstruct this Factory project as an editable, evidence-linked, non-manufacturing review. Use only project-intake.json and 01-source as evidence. Complete .factory/evidence-ledger.md, .factory/review-data.json, and the drawing-review HTML. Every geometry-bearing normalized row must use the exact locale-independent typed CAD grammar documented by the skill. Do not guess, derive, or silently omit geometry; preserve every real conflict or unresolved decision so this acceptance journey fails closed.'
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

status="$(request_json GET "/api/factory/reviews/projects/$project_id")"
expect_code "$status" 200 "pending drawing review"
jq -e '
  def number: "[-+]?(?:[0-9]+(?:\\.[0-9]+)?|\\.[0-9]+)";
  def dimension_clause:
    "dim\\((?:length|legA|legB|thickness|depth|outer\\.width|outer\\.height)\\)"
    + "[[:space:]]*=[[:space:]]*" + number + "[[:space:]]*mm";
  def number_list:
    "\\[[[:space:]]*" + number
    + "(?:[[:space:]]*,[[:space:]]*" + number + ")*[[:space:]]*\\]";
  def center_list:
    "\\[[[:space:]]*\\([[:space:]]*" + number + "[[:space:]]*,[[:space:]]*" + number
    + "[[:space:]]*\\)(?:[[:space:]]*,[[:space:]]*\\([[:space:]]*" + number
    + "[[:space:]]*,[[:space:]]*" + number + "[[:space:]]*\\))*[[:space:]]*\\]";
  def angle_holes:
    "face[[:space:]]*=[[:space:]]*(?:top|vertical)[[:space:]]*;[[:space:]]*"
    + "count[[:space:]]*=[[:space:]]*[1-9][0-9]*[[:space:]]*;[[:space:]]*"
    + "diameter[[:space:]]*=[[:space:]]*" + number + "[[:space:]]*;[[:space:]]*"
    + "longitudinal[[:space:]]*=[[:space:]]*" + number_list + "[[:space:]]*;[[:space:]]*"
    + "offsetFromBend[[:space:]]*=[[:space:]]*" + number;
  def sketch_holes:
    "face[[:space:]]*=[[:space:]]*unspecified[[:space:]]*;[[:space:]]*"
    + "count[[:space:]]*=[[:space:]]*[1-9][0-9]*[[:space:]]*;[[:space:]]*"
    + "diameter[[:space:]]*=[[:space:]]*" + number + "[[:space:]]*;[[:space:]]*"
    + "centers[[:space:]]*=[[:space:]]*" + center_list;
  def geometry_bearing:
    ([.label, .verbatim, .normalized] | join(" "))
    | test("hole|diameter|radius|dimension|length|width|height|depth|thickness|pitch|offset|angle|profile|leg|face|datum|corner|fillet|chamfer|thread|tap|[RrCcMm][[:space:]]*[0-9]|[Øø⌀φΦ][[:space:]]*[0-9]|穴|孔|キリ|径|半径|寸法|長さ|幅|高さ|奥行|厚さ|ピッチ|間隔|角度|形状|脚|面|基準|コーナー|アール|フィレット|面取り|ねじ|ネジ|螺子|タップ"; "i");
  def typed_geometry:
    (.normalized | test("^(?:" + dimension_clause + ")(?:[[:space:]]*;[[:space:]]*(?:" + dimension_clause + "))*$"))
    or (.normalized | test("^(?:(?:" + dimension_clause + ")[[:space:]]*;[[:space:]]*)?(?:" + angle_holes + "|" + sketch_holes + ")$"));
  .review.reviewState != "accepted"
  and (.review.conflicts | type == "array" and length == 0)
  and (.review.decisions | type == "array" and length == 0)
  and (.review.requirements | type == "array" and length > 0)
  and all(.review.requirements[];
    (.normalized | type == "string" and length > 0)
    and ((geometry_bearing | not) or typed_geometry))
' "$body" >/dev/null || die "reconstruction is ambiguous or lacks exact typed CAD grammar; refusing dishonest human acceptance"
base_review_sha="$(jq -er '.reviewSha256 | select(test("^[a-f0-9]{64}$"))' "$body")" \
  || die "pending drawing review hash is missing"
acceptance_payload="$(jq -c '
  . as $state
  | {
      baseReviewSha256: $state.reviewSha256,
      review: {
        requirements: ($state.review.requirements | map({
          id, label, verbatim, normalized, confidence, provenance, state: "confirmed"
        })),
        conflicts: [],
        decisions: [],
        resolutions: []
      }
    }
' "$body")" || die "could not construct the human review acceptance payload"
jq -e --argjson acceptance "$acceptance_payload" '
  (.review.requirements | map(.id)) == ($acceptance.review.requirements | map(.id))
  and (.review.requirements | length) == ($acceptance.review.requirements | length)
  and (.review.requirements | map({id, label, verbatim, normalized, confidence, provenance}))
    == ($acceptance.review.requirements | map({id, label, verbatim, normalized, confidence, provenance}))
  and all($acceptance.review.requirements[];
    .state == "confirmed"
    and ([.id, .label, .verbatim, .normalized, .confidence, .provenance] | all(. != null)))
  and ($acceptance.review.conflicts | length) == 0
  and ($acceptance.review.decisions | length) == 0
  and ($acceptance.review.resolutions | length) == ((.review.conflicts | length) + (.review.decisions | length))
  and ($acceptance.review.resolutions | map(select(.kind == "conflict") | .source)) == .review.conflicts
  and ($acceptance.review.resolutions | map(select(.kind == "decision") | .source)) == .review.decisions
  and all($acceptance.review.resolutions[];
    (.kind == "conflict" or .kind == "decision")
    and (.index | type == "number")
    and (.source | type == "string" and length > 0)
    and (.resolution | type == "string" and length > 0))
' "$body" >/dev/null || die "human review acceptance payload changed source rows or canonical issue order"

stale_acceptance_payload="$(jq -cn --argjson acceptance "$acceptance_payload" \
  '$acceptance | .baseReviewSha256 = ("0" * 64)')"
status="$(request_json POST "/api/factory/reviews/projects/$project_id" "$stale_acceptance_payload")"
expect_code "$status" 409 "stale drawing review acceptance"
jq -e '.code == "FACTORY_REVIEW_STALE"' "$body" >/dev/null \
  || die "stale drawing review acceptance did not fail closed"

status="$(request_json POST "/api/factory/reviews/projects/$project_id" "$acceptance_payload")"
expect_code "$status" 200 "human drawing review acceptance"
accepted_review_sha="$(jq -er '.reviewSha256 | select(test("^[a-f0-9]{64}$"))' "$body")" \
  || die "accepted drawing review hash is missing"
[[ "$accepted_review_sha" != "$base_review_sha" ]] || die "human acceptance did not mint a new review hash"
jq -e '
  .review.reviewState == "accepted"
  and (.review.humanReview.reviewedAt | type == "string" and length > 0)
  and (.review.humanReview.reviewedBy | type == "string" and length > 0)
  and (.review.conflicts | length) == 0
  and (.review.decisions | length) == 0
  and all(.review.requirements[]; .state == "confirmed" or .state == "revised")
  and all(.review.resolutions[]; .resolution | type == "string" and length > 0)
' "$body" >/dev/null || die "drawing review was not accepted with explicit human resolutions"

status="$(request_json GET "/api/factory/reviews/projects/$project_id")"
expect_code "$status" 200 "persisted accepted drawing review"
jq -e --arg sha "$accepted_review_sha" '
  .reviewSha256 == $sha
  and .review.reviewState == "accepted"
  and (.review.requirements | length > 0)
' "$body" >/dev/null || die "accepted drawing review did not persist at its returned hash"

status="$(request_json GET "/factory/api/projects/$project_id/raw/project-intake.json")"
expect_code "$status" 200 "accepted Factory intake"
actual_intake_sha="$(sha256sum "$body" | awk '{print $1}')"
status="$(request_json GET "/factory/api/projects/$project_id/raw/.factory/review-data.json")"
expect_code "$status" 200 "accepted Factory review artifact"
actual_review_sha="$(sha256sum "$body" | awk '{print $1}')"
[[ "$actual_review_sha" == "$accepted_review_sha" ]] \
  || die "accepted review API hash does not match the persisted review artifact"
log "drawing-review=accepted intake_sha=$actual_intake_sha review_sha=$actual_review_sha"

status="$(request_json PATCH "/factory/api/projects/$project_id" '{"skillId":"shinrai-parametric-cad"}')"
expect_code "$status" 200 "CAD skill selection"

cad_prompt='Prepare the evidence-linked parametric 3D CAD request for this Factory project. Read only the completed and human-accepted review artifacts and write only .factory/cad-request.json through the typed Shinrai CAD MCP. Include every source-explicit part feature in canonical review order. Do not guess, derive, omit, or reinterpret geometry; if the accepted typed rows cannot completely support the request, stop without writing a CAD request. Do not generate CAD or execute code.'
cad_run="$(start_run cad-request shinrai-parametric-cad "$cad_prompt")"
wait_run cad-request "$cad_run"

status="$(request_json GET "/api/factory/cad/projects/$project_id/challenge")"
expect_code "$status" 200 "CAD challenge"
jq -e '
  .projectId == $project
  and .request.schemaVersion == 2
  and (.requestSha256 | test("^[a-f0-9]{64}$"))
  and (.evidenceSha256 | test("^[a-f0-9]{64}$"))
  and .request.sourceBinding.intakeSha256 == $intake
  and .request.sourceBinding.reviewSha256 == $review
  and .request.sourceBinding.requirementIds == (.request.coverage.requirements | map(.requirementId))
  and .sourceVerification.status == "source_verified"
  and .sourceVerification.intakeSha256 == $intake
  and .sourceVerification.reviewSha256 == $review
  and .sourceVerification.coverageSha256 == .request.coverage.coverageSha256
  and .sourceVerification.coverageSha256 == .evidenceSha256
  and .sourceVerification.requirementCount == (.request.sourceBinding.requirementIds | length)
  and .sourceVerification.assertionCount == (.request.coverage.assertions | length)
  and (.sourceVerification.attachmentSetSha256 | test("^[a-f0-9]{64}$"))
  and (.sourceVerification.modeledRequirementCount + .sourceVerification.referenceOnlyRequirementCount)
    == .sourceVerification.requirementCount
  and all(.request.coverage.requirements[];
    if .disposition == "modeled" then (.geometryRefs | length > 0)
    elif .disposition == "reference_only" then (.geometryRefs | length == 0)
    else false end)
  and .kernelVerificationCurrent == false
' --arg project "$project_id" --arg intake "$actual_intake_sha" --arg review "$actual_review_sha" "$body" >/dev/null \
  || die "CAD challenge is not the current canonical schemaVersion 2 source-coverage contract"
request_sha="$(jq -er '.requestSha256' "$body")"
evidence_sha="$(jq -er '.evidenceSha256' "$body")"
challenge_source_verification="$(jq -c '.sourceVerification' "$body")"
assert_protected_cad_hidden "before-generation"
assert_protected_cad_alias_boundary "before-generation" 0
assert_protected_cad_mutations_blocked "before-generation"
assert_protected_cad_search_excluded "before-generation" "$project_id"
status="$(request_json GET "/api/factory/cad/projects/$project_id/challenge")"
expect_code "$status" 200 "post-attack pre-generation CAD challenge"
jq -e --arg project "$project_id" --arg request "$request_sha" --arg evidence "$evidence_sha" \
  --argjson source "$challenge_source_verification" '
  .projectId == $project
  and .requestSha256 == $request
  and .evidenceSha256 == $evidence
  and .sourceVerification == $source
  and .kernelVerificationCurrent == false
' "$body" >/dev/null || die "pre-generation alias/mutation attacks changed the source-bound CAD challenge"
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
  and .verification.schemaVersion == 2
  and .verification.status == "draft_non_manufacturing"
  and .verification.manufacturingExport == "blocked"
  and (.verification | has("integrityAuthenticatorSha256") | not)
  and .verification.projectId == $project
  and .verification.requestSha256 == $request
  and .verification.evidenceSha256 == $evidence
  and (.verification.requestInvariantValidation.geometryKind == "sketch_extrude_v2"
    or .verification.requestInvariantValidation.geometryKind == "l_angle_v1")
  and (.verification.requestInvariantValidation.profileAreaMm2 | type == "number" and . > 0)
  and (.verification.requestInvariantValidation.materialAreaMm2 | type == "number" and . > 0)
  and .verification.requestInvariantValidation.materialAreaMm2
    <= .verification.requestInvariantValidation.profileAreaMm2
  and (.verification.requestInvariantValidation.expectedVolumeMm3 | type == "number" and . > 0)
  and (.verification.requestInvariantValidation.holeFeatures | type == "array")
  and all(.verification.requestInvariantValidation.holeFeatures[];
    (.id | type == "string" and length > 0)
    and (.axis == "y" or .axis == "z")
    and ([.centerX, .centerY, .centerZ, .radius, .span] | all(type == "number")))
  and .verification.throughHoleCount == (.verification.requestInvariantValidation.holeFeatures | length)
  and .verification.sourceCoverageValidation.complete == true
  and .verification.sourceCoverageValidation.intakeSha256 == $intake
  and .verification.sourceCoverageValidation.reviewSha256 == $review
  and .verification.sourceCoverageValidation.coverageSha256 == $evidence
  and .verification.sourceCoverageValidation.requirementCount == $source.requirementCount
  and .verification.sourceCoverageValidation.assertionCount == $source.assertionCount
  and .verification.shinraiCadValidation.solidCount == 1
  and .verification.shinraiCadValidation.engine == "Shinrai CAD"
  and .verification.shinraiCadValidation.mode == "read_only_step_round_trip"
  and .verification.shinraiCadValidation.holeFeatures
    == .verification.requestInvariantValidation.holeFeatures
  and .verification.shinraiCadValidation.stepSha256 == .verification.artifactSha256.step
  and .verification.shinraiCadValidation.stl.stlSha256 == .verification.artifactSha256.stl
  and .verification.shinraiCadValidation.stl.watertight == true
  and .verification.shinraiCadValidation.stl.consistentWinding == true
' --arg project "$project_id" --arg request "$request_sha" --arg evidence "$evidence_sha" \
  --arg intake "$actual_intake_sha" --arg review "$actual_review_sha" \
  --argjson source "$challenge_source_verification" "$body" >/dev/null \
  || die "CAD generation verification receipt is not project-bound and typed"
expected_step_sha="$(jq -er '.verification.artifactSha256.step | select(test("^[a-f0-9]{64}$"))' "$body")" \
  || die "typed CAD receipt is missing the STEP digest"
expected_stl_sha="$(jq -er '.verification.artifactSha256.stl | select(test("^[a-f0-9]{64}$"))' "$body")" \
  || die "typed CAD receipt is missing the STL digest"

status="$(request_json POST "/api/factory/cad/projects/$project_id/generate" "$(jq -cn --arg token "$approval_token" '{approvalToken:$token}')" 180)"
expect_code "$status" 401 "single-use CAD approval replay"
jq -e '.error | type == "string" and length > 0' "$body" >/dev/null \
  || die "single-use CAD approval replay did not return a bounded denial"

curl -fsS --max-time 120 -H "Host: $PUBLIC_HOST" -H "Cookie: $factory_cookies" \
  "$BASE_URL/factory/api/projects/$project_id/raw/04-cad/model.step" -o "$step_file"
curl -fsS --max-time 120 -H "Host: $PUBLIC_HOST" -H "Cookie: $factory_cookies" \
  "$BASE_URL/factory/api/projects/$project_id/raw/04-cad/model.stl" -o "$stl_file"
[[ "$(wc -c <"$step_file")" -gt 12 && "$(head -c 12 "$step_file")" == 'ISO-10303-21' ]] \
  || die "generated STEP artifact is invalid"
[[ "$(wc -c <"$stl_file")" -gt 84 ]] || die "generated STL artifact is invalid"
[[ "$(sha256sum "$step_file" | awk '{print $1}')" == "$expected_step_sha" ]] \
  || die "downloaded STEP artifact does not match its typed receipt"
[[ "$(sha256sum "$stl_file" | awk '{print $1}')" == "$expected_stl_sha" ]] \
  || die "downloaded STL artifact does not match its typed receipt"

status="$(request_json GET "/factory/api/projects/$project_id/raw/04-cad/verification.json")"
expect_code "$status" 200 "current CAD verification receipt"
[[ "$(header_from_headers 'X-Shinrai-CAD-Store')" == "protected-external-snapshot" ]] \
  || die "current CAD verification receipt did not come from the protected external snapshot"
jq -e 'has("integrityAuthenticatorSha256") | not' "$body" >/dev/null \
  || die "current CAD verification receipt exposed its private integrity authenticator"
verification_sha_before_attacks="$(sha256sum "$body" | awk '{print $1}')"
[[ "$verification_sha_before_attacks" =~ ^[a-f0-9]{64}$ ]] \
  || die "current CAD verification receipt digest is invalid"

assert_protected_cad_mutations_blocked "after-generation"
assert_protected_cad_search_excluded "after-generation" "$project_id"
assert_protected_cad_alias_boundary "after-generation" 1 "$expected_step_sha" "$expected_stl_sha"

status="$(request_json GET "/factory/api/projects/$project_id/raw/04-cad/verification.json")"
expect_code "$status" 200 "post-attack CAD verification receipt"
verification_sha_after_attacks="$(sha256sum "$body" | awk '{print $1}')"
[[ "$verification_sha_after_attacks" == "$verification_sha_before_attacks" ]] \
  || die "protected CAD attacks changed the current verification receipt"

assert_generic_cad_surfaces_blocked "after-generation"

status="$(request_json GET "/api/factory/cad/projects/$project_id/challenge")"
expect_code "$status" 200 "post-generation CAD challenge"
jq -e --arg project "$project_id" --arg request "$request_sha" --arg evidence "$evidence_sha" \
  --argjson source "$challenge_source_verification" '
  .projectId == $project
  and .request.schemaVersion == 2
  and .requestSha256 == $request
  and .evidenceSha256 == $evidence
  and .sourceVerification == $source
  and .kernelVerificationCurrent == true
' "$body" >/dev/null || die "generated CAD is not bound to the current project/request/evidence tuple"

status="$(request_json GET "/factory/api/projects/$project_id/files")"
expect_code "$status" 200 "verified CAD artifact inventory"
jq -e '
  def protected: [
    "04-cad/model.step",
    "04-cad/model.stl",
    "04-cad/model-preview.svg",
    "04-cad/verification.json"
  ];
  (.files | map(.path // .name)) as $paths
  | ([.files[] | select((.path // .name) as $path | protected | index($path))]) as $cad
  | all(protected[]; . as $protected | ($paths | index($protected)) != null)
  and ($cad | length) == 4
  and all($cad[];
    .protectedStore == "external_snapshot"
    and (has("localPath") | not))
' "$body" >/dev/null \
  || die "verified CAD artifacts are not virtual entries from the protected external snapshot"

status="$(request_json DELETE "/factory/api/projects/$project_id/files/cad-boundary-probe.txt")"
expect_code "$status" 200 "CAD boundary probe cleanup"

log "PASS project=$project_id source=$source_label outputs=STEP,STL,interactive-viewer status=draft_non_manufacturing"
