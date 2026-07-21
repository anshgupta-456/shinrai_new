#!/usr/bin/env bash
# Deterministic contract test: no network, Docker daemon, GPU, model download,
# sudo mutation, or production data is used.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STAGER="$ROOT/ops/ws-unlimited-ocr-stage.sh"
EVALUATOR="$ROOT/ops/ws-unlimited-ocr-evaluate.sh"
PACK_SOURCE="$ROOT/projects/Shinrai-Capabilities/packs/document-ocr-eval"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }
assert_not_contains() { ! grep -F -- "$2" "$1" >/dev/null || fail "unexpected $2"; }

for file in "$STAGER" "$EVALUATOR" "$PACK_SOURCE/deploy/Dockerfile" "$PACK_SOURCE/deploy/evaluate.sh"; do
  [[ -f "$file" ]] || fail "missing $file"
done
assert_contains "$EVALUATOR" 'EXPECTED_SOURCE_PATH="/mnt/e/ai/datasets/factory/vlm-benchmark-20260703/gemma/636-260302-4951－NAM-88690001_0001/pages/636-260302-4951－NAM-88690001_0001-page1.png"'
assert_not_contains "$PACK_SOURCE/deploy/evaluate.sh" "--trust-remote-code"
assert_contains "$PACK_SOURCE/deploy/evaluate.sh" "--model-impl vllm"
assert_contains "$PACK_SOURCE/deploy/evaluate.sh" "vllm.model_executor.models.unlimited_ocr:NGramPerReqLogitsProcessor"

TEST_REPO="$TMP/repo"
PACK="$TEST_REPO/projects/Shinrai-Capabilities/packs/document-ocr-eval"
DESTINATION="$TMP/models/revision"
RESULTS="$TMP/results"
FAKE_BIN="$TMP/fake-bin"
ACTION_LOG="$TMP/actions.log"
DOCKER_LOG="$TMP/docker.log"
DOCKER_STATE="$TMP/docker.state"
TIMER_STATE="$TMP/timer.state"
mkdir -p "$PACK/legal" "$TEST_REPO/ops" "$FAKE_BIN" "$RESULTS"

printf 'alpha' >"$TMP/alpha"
printf 'beta' >"$TMP/beta"
alpha_sha="$(shasum -a 256 "$TMP/alpha" | awk '{print $1}')"
beta_sha="$(shasum -a 256 "$TMP/beta" | awk '{print $1}')"
repository="baidu/Unlimited-OCR"
revision="2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f"

jq -n --arg repository "$repository" --arg revision "$revision" \
  --arg alpha_sha "$alpha_sha" --arg beta_sha "$beta_sha" '
    {schema:"shinrai.document-ocr-eval.model-provenance.v1",
     model:{repository:$repository,revision:$revision},
     snapshot:{manifest_digest:"pending",file_count:2,total_bytes:9,
       files:[{path:"config.json",size:5,sha256:$alpha_sha},{path:"weights.safetensors",size:4,sha256:$beta_sha}]}}
  ' >"$PACK/legal/model-provenance.json"
canonical="$(jq -cS --arg model_id "$repository" --arg revision "$revision" \
  '{files:(.snapshot.files | sort_by(.path)),model_id:$model_id,revision:$revision}' "$PACK/legal/model-provenance.json")"
artifact_digest="sha256:$(printf '%s' "$canonical" | shasum -a 256 | awk '{print $1}')"
jq --arg digest "$artifact_digest" '.snapshot.manifest_digest=$digest' \
  "$PACK/legal/model-provenance.json" >"$PACK/legal/model-provenance.json.next"
mv "$PACK/legal/model-provenance.json.next" "$PACK/legal/model-provenance.json"
jq -n --arg repository "$repository" --arg revision "$revision" --arg digest "$artifact_digest" '
  {model_contract:{repository:$repository,revision:$revision,
   path:("/mnt/d/models/unlimited-ocr/2026-07-21/"+$revision),digest:$digest,
   file_count:2,total_bytes:9,attestation_file:".shinrai-artifact.json"}}
  ' >"$PACK/pack.yaml"

cat >"$FAKE_BIN/flock" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF
cat >"$FAKE_BIN/stat" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == "-f" && "$2" == "-c" && "$3" == "%T" ]]; then
  printf 'v9fs\n'
elif [[ "$1" == "-c" && "$2" == "%s" ]]; then
  wc -c <"$3" | tr -d '[:space:]'
elif [[ "$1" == "-c" && "$2" == "%h" ]]; then
  printf '1\n'
else
  exit 2
fi
EOF
cat >"$FAKE_BIN/sha256sum" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "-" || $# -eq 0 ]]; then shasum -a 256; else shasum -a 256 "$1" | awk '{print $1 "  " $2}'; fi
EOF
cat >"$FAKE_BIN/sync" <<'EOF'
#!/usr/bin/env bash
printf 'sync\n' >>"$FAKE_ACTION_LOG"
EOF
cat >"$FAKE_BIN/chmod" <<'EOF'
#!/usr/bin/env bash
printf 'chmod %s\n' "$*" >>"$FAKE_ACTION_LOG"
/bin/chmod "$@"
EOF
cat >"$FAKE_BIN/sleep" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF
cat >"$FAKE_BIN/curl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
output=""; url="${!#}"
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "--output" ]]; then output="$2"; shift 2; else shift; fi
done
printf 'curl %s\n' "$url" >>"$FAKE_ACTION_LOG"
case "$url" in
  http://127.0.0.1:8003/slots) printf '[{"id":0,"is_processing":false},{"id":1,"is_processing":false}]\n' ;;
  *'/config.json?download=true') printf 'alpha' >"$output" ;;
  *'/weights.safetensors?download=true') printf 'beta' >"$output" ;;
  https://shinrai.shristyverse.com/health) printf 'ok\n' ;;
  *) printf 'unexpected URL: %s\n' "$url" >&2; exit 1 ;;
esac
EOF
chmod +x "$FAKE_BIN"/*

run_stager() {
  PATH="$FAKE_BIN:$PATH" FAKE_ACTION_LOG="$ACTION_LOG" \
  SHINRAI_UNLIMITED_OCR_TEST_MODE=1 \
  SHINRAI_UNLIMITED_OCR_TEST_REPO="$TEST_REPO" \
  SHINRAI_UNLIMITED_OCR_TEST_DESTINATION="$DESTINATION" \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_DIGEST="$artifact_digest" \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_FILE_COUNT=2 \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_TOTAL_BYTES=9 \
    bash "$STAGER" "$@"
}

: >"$ACTION_LOG"
run_stager stage >/dev/null
[[ -f "$DESTINATION/config.json" && -f "$DESTINATION/weights.safetensors" ]] \
  || fail "atomic snapshot was not published"
jq -e --arg digest "$artifact_digest" '
  .schema == "shinrai.model-artifact-attestation.v1" and .artifact_digest == $digest
  and .integrity_mode == "content_attested_ro_bind_required"
  ' "$DESTINATION/.shinrai-artifact.json" >/dev/null || fail "artifact attestation mismatch"
assert_contains "$ACTION_LOG" "/resolve/$revision/config.json?download=true"
assert_contains "$ACTION_LOG" "/resolve/$revision/weights.safetensors?download=true"
assert_not_contains "$ACTION_LOG" "chmod -R"
run_stager verify >/dev/null

# Use the real immutable pack contracts for the evaluator-wrapper test while
# replacing only the sealed input hash and derived source-build digest inside
# this disposable test repository.
rm -rf "$PACK"
mkdir -p "$(dirname "$PACK")"
cp -R "$PACK_SOURCE" "$PACK"
source_file="$TMP/source 636 図面.png"
printf '\211PNG\r\n\032\n\000\000\000\rIHDR\000\000\000\002\000\000\000\003\010\002\000\000\000' >"$source_file"
source_sha="sha256:$(shasum -a 256 "$source_file" | awk '{print $1}')"
jq --arg source "$source_sha" '.cases[0].source.sha256=$source' "$PACK/eval/cases.ws.json" >"$PACK/eval/cases.ws.json.next"
mv "$PACK/eval/cases.ws.json.next" "$PACK/eval/cases.ws.json"
source_digest="$(python3 - "$PACK" <<'PY'
import hashlib, json, os, stat, sys
from pathlib import Path
root=Path(sys.argv[1]); records=[]
for name in ("deploy","eval","legal","policy"):
    for current, directories, files in os.walk(root/name, topdown=True, followlinks=False):
        directories[:] = sorted(item for item in directories if item != "__pycache__")
        for filename in sorted(files):
            if filename.endswith((".pyc",".pyo")): continue
            path=Path(current)/filename; info=os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_nlink != 1: raise SystemExit(1)
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            records.append({"path":path.relative_to(root).as_posix(),"size":info.st_size,"sha256":digest})
raw=json.dumps({"files":sorted(records,key=lambda item:item["path"])},sort_keys=True,separators=(",",":")).encode()
print("sha256:"+hashlib.sha256(raw).hexdigest())
PY
)"
jq --arg digest "$source_digest" --arg tag "shinrai/document-ocr-evaluator:${source_digest#sha256:}" \
  --arg source_form "source-sha256:${source_digest#sha256:}" '
    .images[0].source_build_digest=$digest | .images[0].digest=$source_form
    | .images[0].deterministic_local_tag=$tag
    | .images[0].required_label=("org.shinrai.source-build-digest="+$digest)
  ' "$PACK/pack.yaml" >"$PACK/pack.yaml.next"
mv "$PACK/pack.yaml.next" "$PACK/pack.yaml"

cat >"$TEST_REPO/ops/ws-unlimited-ocr-stage.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${1:-}" == "verify" ]] || exit 2
printf 'stage-verify\n' >>"$FAKE_ACTION_LOG"
EOF
cat >"$TEST_REPO/ops/ws-llm-switch.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${1:-}" == "product" ]] || exit 2
printf 'running\n' >"$FAKE_DOCKER_STATE"; printf 'switch-product\n' >>"$FAKE_ACTION_LOG"
EOF
cat >"$TEST_REPO/ops/ws-model-runtime-attestation.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${1:-}" == "refresh" || "${1:-}" == "verify" ]] || exit 2
printf 'attestation-%s\n' "$1" >>"$FAKE_ACTION_LOG"
EOF
for smoke in route-theme auth journey; do
  printf '#!/usr/bin/env bash\nprintf "smoke-%s\\n" >>"$FAKE_ACTION_LOG"\n' "$smoke" \
    >"$TEST_REPO/ops/ws-shinrai-design-${smoke}-smoke.sh"
done

cat >"$FAKE_BIN/sudo" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "-n" ]] && shift
[[ "${1:-}" == "systemctl" ]] || exit 2; shift
case "${1:-}" in
  is-active) [[ "$(cat "$FAKE_TIMER_STATE")" == "active" ]] ;;
  stop) printf 'inactive\n' >"$FAKE_TIMER_STATE"; printf 'timer-stop\n' >>"$FAKE_ACTION_LOG" ;;
  start) printf 'active\n' >"$FAKE_TIMER_STATE"; printf 'timer-start\n' >>"$FAKE_ACTION_LOG" ;;
  *) exit 2 ;;
esac
EOF
cat >"$FAKE_BIN/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_DOCKER_LOG"
case "${1:-}" in
  image)
    [[ "${2:-}" == "inspect" ]] || exit 2
    case "$*" in
      *org.shinrai.source-build-digest*) printf '%s\n' "$FAKE_SOURCE_DIGEST" ;;
      *org.shinrai.model-artifact-digest*) printf '%s\n' "$FAKE_ARTIFACT_DIGEST" ;;
      *org.shinrai.base-image-digest*) printf '%s\n' "$FAKE_BASE_DIGEST" ;;
      *org.shinrai.lifecycle*) printf 'evaluation-only\n' ;;
      *) exit 2 ;;
    esac
    ;;
  inspect)
    [[ "$(cat "$FAKE_DOCKER_STATE")" == "running" ]] && printf 'true\n' || printf 'false\n'
    ;;
  stop) printf 'stopped\n' >"$FAKE_DOCKER_STATE" ;;
  rm) ;;
  run)
    if [[ "${FAKE_EVAL_FAIL:-0}" == "1" ]]; then exit 42; fi
    report_mount=""
    previous=""
    for value in "$@"; do
      if [[ "$previous" == "-v" && "$value" == *':/results/report.json:rw' ]]; then report_mount="$value"; fi
      previous="$value"
    done
    [[ -n "$report_mount" ]] || exit 2
    report="${report_mount%:/results/report.json:rw}"
    passed=true; passed_runs=3; all_runs_exact=true
    if [[ "${FAKE_EVAL_REJECT:-0}" == "1" ]]; then passed=false; passed_runs=0; all_runs_exact=false; fi
    jq -n --arg repository "baidu/Unlimited-OCR" \
      --arg revision "2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f" \
      --arg digest "$FAKE_ARTIFACT_DIGEST" --arg base "$FAKE_BASE_DIGEST" --arg source "$FAKE_SOURCE_SHA" \
      --argjson passed "$passed" --argjson passed_runs "$passed_runs" --argjson exact "$all_runs_exact" '
      def run($n): {run:$n,output_sha256:(if $passed then "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" else null end),
        output_bytes:(if $passed then 123 else 0 end),latency_ms:1.0,passed:$passed,score:(if $passed then 1.0 else 0.0 end),
        matched_fields:(if $passed then 14 else 0 end),total_fields:14,conflict_count:0,grounding_region_count:1,field_results:[]};
      {schema:"shinrai.document-ocr-eval.report.v1",suite_id:"factory-636-exact-document-ocr-v1",
       manifest_digest:"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
       lifecycle:"evaluation-only",model:{alias:"shinrai-unlimited-ocr-eval",repository:$repository,revision:$revision,artifact_digest:$digest},
       runtime:{image_digest:$base,vllm_revision:"7aaf016a14ef897f6840d70b27a84c2f20fb061e",model_impl:"vllm",trust_remote_code:false,network_mode:"none"},
       source:{sha256:$source,media_type:"image/png",raster_dpi:220,width:2,height:3},repetition_count:3,passed:$passed,
       aggregate:{required_runs:3,completed_runs:3,passed_runs:$passed_runs,critical_field_count:14,all_runs_exact:$exact},
       runs:[run(1),run(2),run(3)],authority:{read_only:true,product_admitted:false,promotion_authorized:false,writes:false,approvals:false,exports:false,cad:false,release:false},
       attribution:"Built by Shinrai",evaluated_at:"2026-07-22T00:00:00+00:00"}
      ' >"$report"
    if [[ "${FAKE_EVAL_REJECT:-0}" == "1" ]]; then exit 2; fi
    ;;
  *) exit 2 ;;
esac
EOF
chmod +x "$FAKE_BIN"/* "$TEST_REPO/ops"/*.sh

run_evaluator() {
  printf 'running\n' >"$DOCKER_STATE"
  printf 'active\n' >"$TIMER_STATE"
  PATH="$FAKE_BIN:$PATH" \
  FAKE_ACTION_LOG="$ACTION_LOG" FAKE_DOCKER_LOG="$DOCKER_LOG" \
  FAKE_DOCKER_STATE="$DOCKER_STATE" FAKE_TIMER_STATE="$TIMER_STATE" \
  FAKE_SOURCE_DIGEST="$source_digest" \
  FAKE_ARTIFACT_DIGEST="sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a" \
  FAKE_BASE_DIGEST="sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39" \
  FAKE_SOURCE_SHA="$source_sha" \
  FAKE_EVAL_REJECT="${FAKE_EVAL_REJECT:-0}" FAKE_EVAL_FAIL="${FAKE_EVAL_FAIL:-0}" \
  SHINRAI_UNLIMITED_OCR_TEST_MODE=1 \
  SHINRAI_UNLIMITED_OCR_TEST_REPO="$TEST_REPO" \
  SHINRAI_UNLIMITED_OCR_TEST_MODEL_PATH="$DESTINATION" \
  SHINRAI_UNLIMITED_OCR_TEST_SOURCE_PATH="$source_file" \
  SHINRAI_UNLIMITED_OCR_TEST_SOURCE_SHA256="$source_sha" \
  SHINRAI_UNLIMITED_OCR_TEST_RESULT_PARENT="$RESULTS" \
  SHINRAI_UNLIMITED_OCR_TEST_MODEL_LOCK="$TMP/model.lock" \
    bash "$EVALUATOR"
}

: >"$ACTION_LOG"; : >"$DOCKER_LOG"
run_evaluator >/dev/null
for expected in stage-verify switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
assert_contains "$DOCKER_LOG" "--network none"
assert_contains "$DOCKER_LOG" "--user 65532:65532"
assert_contains "$DOCKER_LOG" "--cap-drop ALL"
assert_contains "$DOCKER_LOG" "--security-opt no-new-privileges:true"
assert_contains "$DOCKER_LOG" "--read-only"
assert_contains "$DOCKER_LOG" "$source_file:/evaluation/source/page.png:ro"
assert_contains "$DOCKER_LOG" ":/results/report.json:rw"
assert_not_contains "$DOCKER_LOG" "stop --time 30 llm-embed"
assert_not_contains "$DOCKER_LOG" "stop --time 30 llm-rerank"
[[ "$(cat "$DOCKER_STATE")" == "running" ]] || fail "production model was not restored"
[[ "$(cat "$TIMER_STATE")" == "active" ]] || fail "attestation timer was not restored"
successful_receipt="$(find "$RESULTS" -mindepth 2 -maxdepth 2 -name production-restoration.json -type f | sort | tail -n 1)"
jq -e '.result == "restored" and .evaluation_state == "completed"' "$successful_receipt" >/dev/null \
  || fail "successful benchmark was not completed and restored"

: >"$ACTION_LOG"; : >"$DOCKER_LOG"
if FAKE_EVAL_REJECT=1 run_evaluator >/dev/null 2>&1; then fail "semantic rejection unexpectedly succeeded"; fi
for expected in switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
rejected_receipt="$(find "$RESULTS" -mindepth 2 -maxdepth 2 -name production-restoration.json -type f | sort | tail -n 1)"
jq -e '.result == "restored" and .evaluation_state == "completed"' "$rejected_receipt" >/dev/null \
  || fail "semantic rejection was not completed and restored"

: >"$ACTION_LOG"; : >"$DOCKER_LOG"
if FAKE_EVAL_FAIL=1 run_evaluator >/dev/null 2>&1; then fail "forced evaluator failure unexpectedly succeeded"; fi
for expected in switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
[[ "$(cat "$DOCKER_STATE")" == "running" ]] || fail "failure path did not restore production"
[[ "$(cat "$TIMER_STATE")" == "active" ]] || fail "failure path did not restart timer"

printf 'ws-unlimited-ocr-evaluation: PASS\n'
