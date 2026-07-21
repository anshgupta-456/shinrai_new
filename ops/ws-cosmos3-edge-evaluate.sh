#!/usr/bin/env bash
# Run one isolated Cosmos3-Edge evaluation window, then reconcile the accepted
# Shinrai Genius production topology even when evaluation or verification fails.
set -euo pipefail

umask 077

EXPECTED_REPOSITORY="nvidia/Cosmos3-Edge"
EXPECTED_REVISION="6f58f6b4c91288838e60b6bcb2cc45d997e961de"
EXPECTED_MODEL_PATH="/mnt/d/models/cosmos3-edge/2026-07-20/${EXPECTED_REVISION}"
PACK_RELATIVE="projects/Shinrai-Capabilities/packs/physical-vision"
TIMER_UNIT="shinrai-model-attestation-refresh.timer"
PUBLIC_URL="https://shinrai.shristyverse.com"
PUBLIC_HOST="shinrai.shristyverse.com"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PACK_ROOT="$REPO/$PACK_RELATIVE"
PACK_MANIFEST="$PACK_ROOT/pack.yaml"
MODEL_CONTRACT="$PACK_ROOT/policy/model-contract.json"
EVALUATION_MANIFEST="$PACK_ROOT/eval/cases.ws.json"
FIXTURE_GENERATOR="$PACK_ROOT/eval/generate_fixtures.py"
MODEL_PATH="$EXPECTED_MODEL_PATH"
RESULT_PARENT="/home/dev/.shinrai/evaluations/physical-vision/cosmos3-edge"
MODEL_LOCK="/home/dev/.shinrai/active-gpu-model.lock"
SYNTHETIC_SOURCE_ROOT="/mnt/e/ai/datasets/factory/handwritten-sketch"
HOLDOUT_SOURCE_ROOT="/mnt/e/ai/datasets/factory/vlm-benchmark-20260703/gemma"

if [[ "${SHINRAI_COSMOS_TEST_MODE:-0}" == "1" ]]; then
  REPO="${SHINRAI_COSMOS_TEST_REPO:?test repository is required}"
  PACK_ROOT="$REPO/$PACK_RELATIVE"
  PACK_MANIFEST="$PACK_ROOT/pack.yaml"
  MODEL_CONTRACT="$PACK_ROOT/policy/model-contract.json"
  # Deterministic contract tests use the generated two-image smoke suite. The
  # real WS lane always selects the hash-bound bilingual/held-out suite above.
  EVALUATION_MANIFEST="$PACK_ROOT/eval/cases.json"
  FIXTURE_GENERATOR="$PACK_ROOT/eval/generate_fixtures.py"
  MODEL_PATH="${SHINRAI_COSMOS_TEST_MODEL_PATH:?test model path is required}"
  RESULT_PARENT="${SHINRAI_COSMOS_TEST_RESULT_PARENT:?test result parent is required}"
  MODEL_LOCK="${SHINRAI_COSMOS_TEST_MODEL_LOCK:?test lock is required}"
  SYNTHETIC_SOURCE_ROOT="$REPO/testdata/synthetic"
  HOLDOUT_SOURCE_ROOT="$REPO/testdata/holdout"
fi

STAGER="$REPO/ops/ws-cosmos3-edge-stage.sh"
SWITCH="$REPO/ops/ws-llm-switch.sh"
ATTESTER="$REPO/ops/ws-model-runtime-attestation.sh"
ROUTE_SMOKE="$REPO/ops/ws-shinrai-design-route-theme-smoke.sh"
AUTH_SMOKE="$REPO/ops/ws-shinrai-design-auth-smoke.sh"
JOURNEY_SMOKE="$REPO/ops/ws-shinrai-design-journey-smoke.sh"

log() { printf '[cosmos3-edge-evaluate] %s\n' "$*"; }
die() { printf '[cosmos3-edge-evaluate] ERROR: %s\n' "$*" >&2; exit 1; }

[[ $# -eq 0 ]] || die "this evaluator accepts no commands, images, or paths"
for command in curl docker flock jq python3 sha256sum stat sudo; do
  command -v "$command" >/dev/null 2>&1 || die "$command is required"
done
for script in "$STAGER" "$SWITCH" "$ATTESTER" "$ROUTE_SMOKE" "$AUTH_SMOKE" "$JOURNEY_SMOKE"; do
  [[ -f "$script" && ! -L "$script" ]] || die "missing regular controlled script: $script"
done
[[ -f "$PACK_MANIFEST" && ! -L "$PACK_MANIFEST" ]] || die "missing regular pack manifest"
[[ -f "$MODEL_CONTRACT" && ! -L "$MODEL_CONTRACT" ]] || die "missing regular model contract"
[[ -f "$EVALUATION_MANIFEST" && ! -L "$EVALUATION_MANIFEST" ]] || die "missing regular evaluation manifest"
[[ -f "$FIXTURE_GENERATOR" && ! -L "$FIXTURE_GENERATOR" ]] || die "missing regular fixture generator"
[[ -d "$SYNTHETIC_SOURCE_ROOT" && ! -L "$SYNTHETIC_SOURCE_ROOT" ]] \
  || die "fixed synthetic Factory evaluation root is missing or unsafe"
[[ -d "$HOLDOUT_SOURCE_ROOT" && ! -L "$HOLDOUT_SOURCE_ROOT" ]] \
  || die "fixed held-out Factory evaluation root is missing or unsafe"

repository="$(jq -er '.model_contract.repository' "$PACK_MANIFEST")"
revision="$(jq -er '.model_contract.revision' "$PACK_MANIFEST")"
artifact_digest="$(jq -er '.model_contract.digest' "$PACK_MANIFEST")"
contract_path="$(jq -er '.model_contract.path' "$PACK_MANIFEST")"
source_build_digest="$(jq -er '.images[0].source_build_digest' "$PACK_MANIFEST")"
container_model_path="$(jq -er '.path' "$MODEL_CONTRACT")"

[[ "$repository" == "$EXPECTED_REPOSITORY" ]] || die "unapproved evaluator repository"
[[ "$revision" == "$EXPECTED_REVISION" ]] || die "unapproved evaluator revision"
[[ "$contract_path" == "$EXPECTED_MODEL_PATH" ]] || die "unapproved evaluator model path"
[[ "$artifact_digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "invalid evaluator artifact digest"
[[ "$source_build_digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "invalid evaluator source-build digest"
[[ "$container_model_path" == "/models/nvidia/Cosmos3-Edge/$EXPECTED_REVISION" ]] \
  || die "model contract container path is not admitted"
jq -e \
  --arg repository "$EXPECTED_REPOSITORY" \
  --arg revision "$EXPECTED_REVISION" \
  --arg digest "$artifact_digest" \
  --arg path "$container_model_path" '
    .schema == "shinrai.physical-vision.model-contract.v1"
    and .repository == $repository
    and .revision == $revision
    and .digest == $digest
    and .path == $path
    and .local_files_only == true
    and .trust_remote_code == false
    and .network_mode == "none"
  ' "$MODEL_CONTRACT" >/dev/null || die "evaluator model contract is invalid"
image_ref="shinrai/physical-vision-evaluator:${source_build_digest#sha256:}"

# The image tag is derived from tracked source, not supplied by the caller. A
# source label is mandatory until the pack records a distinct promoted OCI
# digest; absence or mismatch fails before production is touched.
actual_source_digest="$(docker image inspect \
  --format '{{ index .Config.Labels "org.shinrai.source-build-digest" }}' \
  "$image_ref" 2>/dev/null || true)"
[[ "$actual_source_digest" == "$source_build_digest" ]] || die "evaluator image is absent or not source-attested"

if [[ "${SHINRAI_COSMOS_TEST_MODE:-0}" == "1" ]]; then
  SHINRAI_COSMOS_TEST_MODE=1 \
  SHINRAI_COSMOS_TEST_REPO="$REPO" \
  SHINRAI_COSMOS_TEST_DESTINATION="$MODEL_PATH" \
    bash "$STAGER" verify
else
  bash "$STAGER" verify
fi

mkdir -p "$RESULT_PARENT" "$(dirname "$MODEL_LOCK")"
[[ -d "$RESULT_PARENT" && ! -L "$RESULT_PARENT" ]] || die "evaluation result parent is unsafe"
run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
run_root="$RESULT_PARENT/$run_id"
mkdir "$run_root"
report="$run_root/report.json"
restore_receipt="$run_root/production-restoration.json"
container_name="shinrai-cosmos3-edge-eval-$run_id"
evaluation_root="$run_root/evaluation"
mkdir "$evaluation_root"
cp "$EVALUATION_MANIFEST" "$evaluation_root/cases.json"
# Docker cannot create a nested bind target below an already read-only parent
# mount. Materialize the two fixed corpus mountpoints before the parent becomes
# `/evaluation:ro`; the child binds still expose only their declared roots.
mkdir "$evaluation_root/sources"
mkdir "$evaluation_root/sources/synthetic" "$evaluation_root/sources/holdout"

# Test mode proves the control flow with genuinely self-contained generated
# sources. The production lane verifies the fixed WS corpora in place and
# exposes them read-only; customer bytes never enter Git, the evaluator image,
# or the result report.
if [[ "${SHINRAI_COSMOS_TEST_MODE:-0}" == "1" ]]; then
  python3 "$FIXTURE_GENERATOR" --output "$evaluation_root/sources"
fi

source_inventory="$(mktemp "${TMPDIR:-/tmp}/cosmos3-edge-eval-sources.XXXXXX")"
jq -r '[.cases[].request.sources[]] | unique_by(.path)[] | [.path,.sha256] | @tsv' \
  "$evaluation_root/cases.json" >"$source_inventory"
while IFS=$'\t' read -r source_path source_sha; do
  [[ "$source_sha" =~ ^sha256:[0-9a-f]{64}$ ]] || die "invalid evaluation source digest"
  # Engineering evidence legitimately carries Japanese customer names and
  # spaces. Admit Unicode path components, but retain a strict relative-path
  # grammar and walk every component so no symlink can escape the fixed roots.
  [[ -n "$source_path" && "$source_path" != /* && "$source_path" != *//* \
    && "$source_path" != */ && "$source_path" != *\\* ]] \
    || die "unsafe evaluation source path"
  IFS='/' read -r -a source_parts <<<"$source_path"
  for source_part in "${source_parts[@]}"; do
    [[ -n "$source_part" && "$source_part" != "." && "$source_part" != ".." ]] \
      || die "unsafe evaluation source segment"
  done
  if [[ "${SHINRAI_COSMOS_TEST_MODE:-0}" == "1" ]]; then
    source_base="$evaluation_root/sources"
    relative_source="$source_path"
  elif [[ "$source_path" == synthetic/* ]]; then
    source_base="$SYNTHETIC_SOURCE_ROOT"
    relative_source="${source_path#synthetic/}"
  elif [[ "$source_path" == holdout/* ]]; then
    source_base="$HOLDOUT_SOURCE_ROOT"
    relative_source="${source_path#holdout/}"
  else
    die "evaluation source is outside the fixed synthetic/holdout roots"
  fi
  [[ -d "$source_base" && ! -L "$source_base" ]] || die "evaluation source root is unsafe"
  source_cursor="$source_base"
  IFS='/' read -r -a relative_parts <<<"$relative_source"
  for source_part in "${relative_parts[@]}"; do
    [[ -n "$source_part" && "$source_part" != "." && "$source_part" != ".." ]] \
      || die "unsafe evaluation source segment"
    source_cursor="$source_cursor/$source_part"
    [[ ! -L "$source_cursor" ]] || die "evaluation source contains a symlink"
  done
  source_file="$source_cursor"
  [[ -f "$source_file" ]] || die "generated evaluation source is missing"
  [[ "sha256:$(sha256sum "$source_file" | awk '{print $1}')" == "$source_sha" ]] \
    || die "evaluation source digest mismatch"
done <"$source_inventory"
rm -f -- "$source_inventory"

# Keep the evaluation tree readable to the fixed non-root container without
# granting it directory creation or replacement authority. The sole writable
# object is a pre-created report file; its parent is non-writable to UID 65532,
# so the container can truncate the file but cannot unlink or substitute it.
: >"$report"
chmod 0755 "$run_root"
chmod 0555 "$evaluation_root" "$evaluation_root/sources" \
  "$evaluation_root/sources/synthetic" "$evaluation_root/sources/holdout"
chmod 0444 "$evaluation_root/cases.json"
chmod 0666 "$report"

LOCK_HELD=0
PRODUCTION_MUTATED=0
EVALUATOR_STARTED=0
EVALUATION_STATE="not_started"

release_model_lock() {
  if [[ "$LOCK_HELD" == "1" ]]; then
    flock -u 9 || true
    exec 9>&-
    LOCK_HELD=0
  fi
}

write_restoration_receipt() {
  local result="$1" switch_ok="$2" refresh_ok="$3" verify_ok="$4" timer_ok="$5" smoke_ok="$6" tmp
  tmp="$restore_receipt.tmp.$$"
  jq -n \
    --arg schema "shinrai.physical-vision.production-restoration.v1" \
    --arg run_id "$run_id" \
    --arg result "$result" \
    --arg evaluation_state "$EVALUATION_STATE" \
    --arg restored_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --argjson switch_ok "$switch_ok" \
    --argjson refresh_ok "$refresh_ok" \
    --argjson verify_ok "$verify_ok" \
    --argjson timer_ok "$timer_ok" \
    --argjson smoke_ok "$smoke_ok" \
    '{schema:$schema,run_id:$run_id,result:$result,evaluation_state:$evaluation_state,restored_at:$restored_at,checks:{product_switch:$switch_ok,attestation_refresh:$refresh_ok,attestation_verify:$verify_ok,timer_active:$timer_ok,public_smoke:$smoke_ok}}' \
    >"$tmp" && mv -- "$tmp" "$restore_receipt"
}

run_public_smokes() {
  local failed=0
  curl -fsS --proto '=https' --tlsv1.2 --max-time 60 "$PUBLIC_URL/factory/login" >/dev/null || failed=1
  SHINRAI_DESIGN_SMOKE_URL="$PUBLIC_URL" SHINRAI_DESIGN_SMOKE_HOST="$PUBLIC_HOST" \
    bash "$ROUTE_SMOKE" || failed=1
  SHINRAI_DESIGN_SMOKE_URL="$PUBLIC_URL" SHINRAI_DESIGN_SMOKE_HOST="$PUBLIC_HOST" \
    SHINRAI_DESIGN_AGENT_PROBE=1 bash "$AUTH_SMOKE" || failed=1
  SHINRAI_DESIGN_SMOKE_URL="$PUBLIC_URL" SHINRAI_DESIGN_SMOKE_HOST="$PUBLIC_HOST" \
    SHINRAI_REQUIRE_CONNECTORS=0 bash "$JOURNEY_SMOKE" || failed=1
  [[ "$failed" == "0" ]]
}

restore_production() {
  local failed=0 switch_ok=false refresh_ok=false verify_ok=false timer_ok=false smoke_ok=false
  if [[ "$EVALUATOR_STARTED" == "1" ]] \
    && [[ "$(docker inspect --format '{{.State.Running}}' "$container_name" 2>/dev/null || true)" == "true" ]]; then
    docker rm -f "$container_name" >/dev/null 2>&1 || failed=1
  fi

  # The existing production controller owns this same lock. Release our
  # maintenance lease only after the evaluator is gone, then let the controller
  # serialize and attest its own reconciliation.
  release_model_lock
  if bash "$SWITCH" product; then switch_ok=true; else failed=1; fi
  if bash "$ATTESTER" refresh; then refresh_ok=true; else failed=1; fi
  if bash "$ATTESTER" verify; then verify_ok=true; else failed=1; fi

  # Restart is attempted even when model reconciliation failed; the timer must
  # never be silently abandoned by an evaluation failure.
  if sudo -n systemctl start "$TIMER_UNIT" \
    && sudo -n systemctl is-active --quiet "$TIMER_UNIT"; then
    timer_ok=true
  else
    failed=1
  fi
  if run_public_smokes; then smoke_ok=true; else failed=1; fi

  if [[ "$failed" == "0" ]]; then
    write_restoration_receipt "restored" "$switch_ok" "$refresh_ok" "$verify_ok" "$timer_ok" "$smoke_ok" || true
    log "production Shinrai Genius, attestation lease, timer, and public journeys restored"
    return 0
  fi
  write_restoration_receipt "failed" "$switch_ok" "$refresh_ok" "$verify_ok" "$timer_ok" "$smoke_ok" || true
  log "CRITICAL: one or more production-restoration gates failed; inspect $restore_receipt"
  return 1
}

on_exit() {
  local primary_status=$? restoration_status=0 final_status
  trap - EXIT INT TERM HUP
  # Return the pre-created evaluator output to operator-only mode on every
  # path, including import, model-load, scoring, or Docker failures.
  if [[ -f "$report" && ! -L "$report" ]]; then chmod 0600 "$report" || true; fi
  if [[ "$PRODUCTION_MUTATED" == "1" ]]; then
    restore_production || restoration_status=$?
  else
    release_model_lock
  fi
  final_status="$primary_status"
  if [[ "$restoration_status" != "0" ]]; then final_status="$restoration_status"; fi
  exit "$final_status"
}
trap on_exit EXIT
trap 'exit 130' INT TERM HUP

exec 9>"$MODEL_LOCK"
flock -w 120 9 || die "another model controller owns the GPU model lock"
LOCK_HELD=1

[[ "$(docker inspect --format '{{.State.Running}}' llm-genius 2>/dev/null || true)" == "true" ]] \
  || die "accepted llm-genius is not running"
sudo -n systemctl is-active --quiet "$TIMER_UNIT" || die "model attestation timer is not active"

prove_two_idle_slots() {
  local slots
  slots="$(curl -fsS --max-time 15 http://127.0.0.1:8003/slots)" || return 1
  jq -e 'length == 2 and all(.[]; .is_processing == false)' <<<"$slots" >/dev/null
}
prove_two_idle_slots || die "both Shinrai Genius slots are not idle"
sleep 1
prove_two_idle_slots || die "both Shinrai Genius slots did not remain idle"

PRODUCTION_MUTATED=1
sudo -n systemctl stop "$TIMER_UNIT"
if sudo -n systemctl is-active --quiet "$TIMER_UNIT"; then die "attestation timer did not stop"; fi
docker stop --time 30 llm-genius >/dev/null
[[ "$(docker inspect --format '{{.State.Running}}' llm-genius 2>/dev/null || true)" != "true" ]] \
  || die "llm-genius did not stop"

EVALUATOR_STARTED=1
EVALUATION_STATE="running"
evaluation_status=0
docker run --rm --pull never \
  --name "$container_name" \
  --gpus all \
  --network none \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --read-only \
  --pids-limit 1024 \
  --shm-size 16g \
  --tmpfs /tmp:rw,nosuid,nodev,size=8g \
  --tmpfs /run:rw,nosuid,nodev,size=64m \
  -e HF_HUB_OFFLINE=1 \
  -e TRANSFORMERS_OFFLINE=1 \
  -e HF_DATASETS_OFFLINE=1 \
  -e TOKENIZERS_PARALLELISM=false \
  -v "$MODEL_PATH:$container_model_path:ro" \
  -v "$evaluation_root:/evaluation:ro" \
  -v "$SYNTHETIC_SOURCE_ROOT:/evaluation/sources/synthetic:ro" \
  -v "$HOLDOUT_SOURCE_ROOT:/evaluation/sources/holdout:ro" \
  -v "$run_root:/results:rw" \
  --entrypoint /opt/shinrai/deploy/evaluate.sh \
  "$image_ref" \
  --manifest /evaluation/cases.json \
  --output /results/report.json || evaluation_status=$?
EVALUATOR_STARTED=0

# Exit 2 is the evaluator's deliberate, content-safe "promotion rejected"
# result. It is a completed benchmark, not an infrastructure interruption.
# Every other non-zero status remains an execution failure and must not be
# reclassified merely because a partial report happens to exist.
[[ "$evaluation_status" == "0" || "$evaluation_status" == "2" ]] \
  || die "sealed evaluator failed before completing the benchmark (status $evaluation_status)"

[[ -f "$report" && ! -L "$report" ]] || die "evaluator did not produce a regular report"
jq -e \
  --arg repository "$EXPECTED_REPOSITORY" \
  --arg revision "$EXPECTED_REVISION" \
  --arg digest "$artifact_digest" '
    .schema == "shinrai.physical-vision.evaluation-report.v1"
    and .model.repository == $repository
    and .model.revision == $revision
    and .model.artifact_digest == $digest
    and (.cases | type == "array" and length > 0)
  ' "$report" >/dev/null || die "evaluation report does not bind the admitted model and cases"
EVALUATION_STATE="completed"
if [[ "$evaluation_status" == "2" ]]; then
  log "offline evaluation completed with promotion rejected; restoring production before returning: $report"
  exit 2
fi
log "offline evaluation completed with promotion gates passed; restoring production before returning: $report"
