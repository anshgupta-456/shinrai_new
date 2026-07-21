#!/usr/bin/env bash
# Deterministic contract test: no network, Docker daemon, GPU, sudo mutation, or
# model download is required.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STAGER="$ROOT/ops/ws-cosmos3-edge-stage.sh"
EVALUATOR="$ROOT/ops/ws-cosmos3-edge-evaluate.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }
assert_not_contains() { ! grep -F -- "$2" "$1" >/dev/null || fail "unexpected $2"; }

assert_contains "$EVALUATOR" "EVALUATION_MANIFEST=\"\$PACK_ROOT/eval/cases.ws.json\""

TEST_REPO="$TMP/repo"
PACK="$TEST_REPO/projects/Shinrai-Capabilities/packs/physical-vision"
DESTINATION="$TMP/models/revision"
RESULTS="$TMP/results"
FAKE_BIN="$TMP/fake-bin"
ACTION_LOG="$TMP/actions.log"
DOCKER_LOG="$TMP/docker.log"
CHMOD_LOG="$TMP/chmod.log"
DOCKER_STATE="$TMP/docker.state"
TIMER_STATE="$TMP/timer.state"
mkdir -p "$PACK/legal" "$PACK/policy" "$PACK/eval" "$TEST_REPO/ops" "$TEST_REPO/testdata/synthetic" \
  "$TEST_REPO/testdata/holdout" "$FAKE_BIN" "$RESULTS"

printf 'alpha' >"$TMP/alpha"
printf 'beta' >"$TMP/beta"
alpha_sha="$(shasum -a 256 "$TMP/alpha" | awk '{print $1}')"
beta_sha="$(shasum -a 256 "$TMP/beta" | awk '{print $1}')"
repository="nvidia/Cosmos3-Edge"
revision="6f58f6b4c91288838e60b6bcb2cc45d997e961de"
source_digest="sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

jq -n \
  --arg repository "$repository" \
  --arg revision "$revision" \
  --arg alpha_sha "$alpha_sha" \
  --arg beta_sha "$beta_sha" '
    {
      schema:"shinrai.physical-vision.model-provenance.v1",
      model:{repository:$repository,revision:$revision},
      snapshot:{
        manifest_digest:"pending",
        file_count:2,
        total_bytes:9,
        files:[
          {path:"config.json",size:5,sha256:$alpha_sha},
          {path:"weights/model.safetensors",size:4,sha256:$beta_sha}
        ]
      }
    }
  ' >"$PACK/legal/model-provenance.json"
canonical="$(jq -cS --arg model_id "$repository" --arg revision "$revision" \
  '{files:(.snapshot.files | sort_by(.path)),model_id:$model_id,revision:$revision}' \
  "$PACK/legal/model-provenance.json")"
artifact_digest="sha256:$(printf '%s' "$canonical" | shasum -a 256 | awk '{print $1}')"
jq --arg digest "$artifact_digest" '.snapshot.manifest_digest=$digest' \
  "$PACK/legal/model-provenance.json" >"$PACK/legal/model-provenance.json.next"
mv "$PACK/legal/model-provenance.json.next" "$PACK/legal/model-provenance.json"

jq -n \
  --arg repository "$repository" \
  --arg revision "$revision" \
  --arg digest "$artifact_digest" \
  --arg source_digest "$source_digest" '
    {
      model_contract:{
        repository:$repository,
        revision:$revision,
        path:("/mnt/d/models/cosmos3-edge/2026-07-20/"+$revision),
        digest:$digest,
        attestation_file:".shinrai-artifact.json"
      },
      images:[{source_build_digest:$source_digest}]
    }
  ' >"$PACK/pack.yaml"
jq -n \
  --arg repository "$repository" \
  --arg revision "$revision" \
  --arg digest "$artifact_digest" '
    {schema:"shinrai.physical-vision.model-contract.v1",repository:$repository,revision:$revision,path:("/models/nvidia/Cosmos3-Edge/"+$revision),digest:$digest,local_files_only:true,trust_remote_code:false,network_mode:"none"}
  ' >"$PACK/policy/model-contract.json"
fixture_sha="sha256:$(printf 'fixture' | shasum -a 256 | awk '{print $1}')"
jq -n --arg fixture_sha "$fixture_sha" '
  {schema:"shinrai.physical-vision.evaluation-manifest.v1",source_root:"/evaluation/sources",cases:[{case_id:"fixture",request:{sources:[{path:"fixture-図面 １.png",sha256:$fixture_sha}]}}]}
' >"$PACK/eval/cases.json"
cat >"$PACK/eval/generate_fixtures.py" <<'EOF'
#!/usr/bin/env python3
import argparse
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument("--output",type=Path,required=True); a=p.parse_args()
a.output.mkdir(parents=True,exist_ok=True); (a.output/"fixture-図面 １.png").write_bytes(b"fixture")
EOF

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
else
  exit 2
fi
EOF

cat >"$FAKE_BIN/sha256sum" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "-" || $# -eq 0 ]]; then
  shasum -a 256
else
  shasum -a 256 "$1" | awk '{print $1 "  " $2}'
fi
EOF

cat >"$FAKE_BIN/sync" <<'EOF'
#!/usr/bin/env bash
printf 'sync\n' >>"$FAKE_ACTION_LOG"
EOF

cat >"$FAKE_BIN/chmod" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_CHMOD_LOG"
exit 0
EOF

cat >"$FAKE_BIN/sleep" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

cat >"$FAKE_BIN/curl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
output=""
url="${!#}"
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "--output" ]]; then output="$2"; shift 2; else shift; fi
done
printf 'curl %s\n' "$url" >>"$FAKE_ACTION_LOG"
case "$url" in
  http://127.0.0.1:8003/slots)
    printf '[{"id":0,"is_processing":false},{"id":1,"is_processing":false}]\n'
    ;;
  *'/config.json?download=true')
    mkdir -p "$(dirname "$output")"; printf 'alpha' >"$output"
    ;;
  *'/weights/model.safetensors?download=true')
    mkdir -p "$(dirname "$output")"; printf 'beta' >"$output"
    ;;
  https://shinrai.shristyverse.com/factory/login)
    printf 'ok\n'
    ;;
  *)
    printf 'unexpected URL: %s\n' "$url" >&2; exit 1
    ;;
esac
EOF

cat >"$FAKE_BIN/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_DOCKER_LOG"
case "${1:-}" in
  image)
    [[ "${2:-}" == "inspect" ]] || exit 1
    printf '%s\n' "$FAKE_SOURCE_DIGEST"
    ;;
  inspect)
    if [[ "$(cat "$FAKE_DOCKER_STATE")" == "running" ]]; then printf 'true\n'; else printf 'false\n'; fi
    ;;
  stop)
    printf 'stopped\n' >"$FAKE_DOCKER_STATE"
    ;;
  rm)
    ;;
  run)
    if [[ "${FAKE_EVAL_FAIL:-0}" == "1" ]]; then exit 42; fi
    result_mount=""
    evaluation_mount=""
    previous=""
    for value in "$@"; do
      if [[ "$previous" == "-v" && "$value" == *':/results:rw' ]]; then result_mount="$value"; fi
      if [[ "$previous" == "-v" && "$value" == *':/evaluation:ro' ]]; then evaluation_mount="$value"; fi
      previous="$value"
    done
    [[ -n "$result_mount" ]] || exit 2
    [[ -n "$evaluation_mount" ]] || exit 2
    result_root="${result_mount%:/results:rw}"
    evaluation_root="${evaluation_mount%:/evaluation:ro}"
    [[ -d "$evaluation_root/sources/synthetic" && -d "$evaluation_root/sources/holdout" ]] || exit 2
    jq -n \
      --arg model_id "nvidia/Cosmos3-Edge" \
      --arg revision "6f58f6b4c91288838e60b6bcb2cc45d997e961de" \
      --arg digest "$FAKE_ARTIFACT_DIGEST" '
        {schema:"shinrai.physical-vision.evaluation-report.v1",model:{repository:$model_id,revision:$revision,artifact_digest:$digest},cases:[{id:"fixture",passed:true}]}
      ' >"$result_root/report.json"
    if [[ "${FAKE_EVAL_REJECT:-0}" == "1" ]]; then exit 2; fi
    ;;
  *) exit 2 ;;
esac
EOF

cat >"$FAKE_BIN/sudo" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "-n" ]] && shift
[[ "${1:-}" == "systemctl" ]] || exit 2
shift
case "${1:-}" in
  is-active)
    [[ "$(cat "$FAKE_TIMER_STATE")" == "active" ]]
    ;;
  stop)
    printf 'inactive\n' >"$FAKE_TIMER_STATE"; printf 'timer-stop\n' >>"$FAKE_ACTION_LOG"
    ;;
  start)
    printf 'active\n' >"$FAKE_TIMER_STATE"; printf 'timer-start\n' >>"$FAKE_ACTION_LOG"
    ;;
  *) exit 2 ;;
esac
EOF
chmod +x "$FAKE_BIN"/*

run_stager() {
  PATH="$FAKE_BIN:$PATH" \
  FAKE_ACTION_LOG="$ACTION_LOG" \
  FAKE_CHMOD_LOG="$CHMOD_LOG" \
  SHINRAI_COSMOS_TEST_MODE=1 \
  SHINRAI_COSMOS_TEST_REPO="$TEST_REPO" \
  SHINRAI_COSMOS_TEST_DESTINATION="$DESTINATION" \
    bash "$STAGER" "$@"
}

run_stager stage >/dev/null
[[ -f "$DESTINATION/config.json" && -f "$DESTINATION/weights/model.safetensors" ]] \
  || fail "atomic snapshot was not published"
jq -e --arg digest "$artifact_digest" \
  '.schema == "shinrai.model-artifact-attestation.v1" and .artifact_digest == $digest and .integrity_mode == "content_attested_ro_bind_required"' \
  "$DESTINATION/.shinrai-artifact.json" >/dev/null || fail "artifact attestation mismatch"
[[ ! -s "$CHMOD_LOG" ]] || fail "v9fs staging attempted chmod"
assert_contains "$ACTION_LOG" "/resolve/$revision/config.json?download=true"
assert_contains "$ACTION_LOG" "/resolve/$revision/weights/model.safetensors?download=true"
run_stager verify >/dev/null

cp "$STAGER" "$TEST_REPO/ops/ws-cosmos3-edge-stage.sh"
cat >"$TEST_REPO/ops/ws-llm-switch.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "product" ]] || exit 2
printf 'running\n' >"$FAKE_DOCKER_STATE"
printf 'switch-product\n' >>"$FAKE_ACTION_LOG"
EOF
cat >"$TEST_REPO/ops/ws-model-runtime-attestation.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "refresh" || "${1:-}" == "verify" ]] || exit 2
printf 'attestation-%s\n' "$1" >>"$FAKE_ACTION_LOG"
EOF
for smoke in route-theme auth journey; do
  cat >"$TEST_REPO/ops/ws-shinrai-design-${smoke}-smoke.sh" <<EOF
#!/usr/bin/env bash
printf 'smoke-$smoke\n' >>"\$FAKE_ACTION_LOG"
EOF
done
chmod +x "$TEST_REPO/ops"/*.sh

run_evaluator() {
  printf 'running\n' >"$DOCKER_STATE"
  printf 'active\n' >"$TIMER_STATE"
  PATH="$FAKE_BIN:$PATH" \
  FAKE_ACTION_LOG="$ACTION_LOG" \
  FAKE_CHMOD_LOG="$CHMOD_LOG" \
  FAKE_DOCKER_LOG="$DOCKER_LOG" \
  FAKE_DOCKER_STATE="$DOCKER_STATE" \
  FAKE_TIMER_STATE="$TIMER_STATE" \
  FAKE_SOURCE_DIGEST="$source_digest" \
  FAKE_ARTIFACT_DIGEST="$artifact_digest" \
  SHINRAI_COSMOS_TEST_MODE=1 \
  SHINRAI_COSMOS_TEST_REPO="$TEST_REPO" \
  SHINRAI_COSMOS_TEST_MODEL_PATH="$DESTINATION" \
  SHINRAI_COSMOS_TEST_RESULT_PARENT="$RESULTS" \
  SHINRAI_COSMOS_TEST_MODEL_LOCK="$TMP/model.lock" \
    bash "$EVALUATOR"
}

: >"$DOCKER_LOG"
run_evaluator >/dev/null
assert_contains "$CHMOD_LOG" "0444"
assert_contains "$CHMOD_LOG" "0666"
assert_contains "$CHMOD_LOG" "0600"
assert_contains "$DOCKER_LOG" "stop --time 30 llm-genius"
assert_not_contains "$DOCKER_LOG" "stop --time 30 llm-embed"
assert_not_contains "$DOCKER_LOG" "stop --time 30 llm-rerank"
assert_contains "$DOCKER_LOG" "--network none"
assert_contains "$DOCKER_LOG" "--cap-drop ALL"
assert_contains "$DOCKER_LOG" "--security-opt no-new-privileges:true"
assert_contains "$DOCKER_LOG" "--read-only"
assert_contains "$DOCKER_LOG" "$DESTINATION:/models/nvidia/Cosmos3-Edge/$revision:ro"
assert_contains "$DOCKER_LOG" "$TEST_REPO/testdata/synthetic:/evaluation/sources/synthetic:ro"
assert_contains "$DOCKER_LOG" "$TEST_REPO/testdata/holdout:/evaluation/sources/holdout:ro"
assert_not_contains "$DOCKER_LOG" "--privileged"
for expected in switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
[[ "$(cat "$DOCKER_STATE")" == "running" ]] || fail "production model was not restored"
[[ "$(cat "$TIMER_STATE")" == "active" ]] || fail "attestation timer was not restored"
successful_receipt="$(find "$RESULTS" -mindepth 2 -maxdepth 2 -name production-restoration.json -type f | sort | tail -n 1)"
jq -e '.result == "restored" and .evaluation_state == "completed"' "$successful_receipt" >/dev/null \
  || fail "successful benchmark was not recorded as completed and restored"

# A well-formed report that fails promotion gates is still a completed
# benchmark. The wrapper must return the evaluator's rejection status only
# after validating the report and traversing the full restoration chain.
: >"$ACTION_LOG"
: >"$DOCKER_LOG"
if FAKE_EVAL_REJECT=1 run_evaluator >/dev/null 2>&1; then
  fail "promotion-rejected evaluator unexpectedly succeeded"
fi
for expected in switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
rejected_receipt="$(find "$RESULTS" -mindepth 2 -maxdepth 2 -name production-restoration.json -type f | sort | tail -n 1)"
jq -e '.result == "restored" and .evaluation_state == "completed"' "$rejected_receipt" >/dev/null \
  || fail "promotion-rejected benchmark was not recorded as completed and restored"
[[ "$(cat "$DOCKER_STATE")" == "running" ]] || fail "rejection path did not restore production"
[[ "$(cat "$TIMER_STATE")" == "active" ]] || fail "rejection path did not restart timer"

# Failure in the sealed evaluator must still traverse the same restoration
# chain and leave production running.
: >"$ACTION_LOG"
: >"$DOCKER_LOG"
if FAKE_EVAL_FAIL=1 run_evaluator >/dev/null 2>&1; then
  fail "forced evaluator failure unexpectedly succeeded"
fi
for expected in switch-product attestation-refresh attestation-verify timer-start smoke-route-theme smoke-auth smoke-journey; do
  assert_contains "$ACTION_LOG" "$expected"
done
[[ "$(cat "$DOCKER_STATE")" == "running" ]] || fail "failure path did not restore production"
[[ "$(cat "$TIMER_STATE")" == "active" ]] || fail "failure path did not restart timer"

printf 'ws-cosmos3-edge-evaluation: PASS\n'
