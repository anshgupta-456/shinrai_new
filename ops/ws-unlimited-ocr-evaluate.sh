#!/usr/bin/env bash
# Run one sealed Unlimited-OCR document evaluation, then restore and prove the
# accepted Shinrai Genius production topology on every mutated exit path.
set -euo pipefail

umask 077

EXPECTED_REPOSITORY="baidu/Unlimited-OCR"
EXPECTED_REVISION="2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f"
EXPECTED_MODEL_PATH="/mnt/d/models/unlimited-ocr/2026-07-21/${EXPECTED_REVISION}"
EXPECTED_CONTAINER_PATH="/models/baidu/Unlimited-OCR/${EXPECTED_REVISION}"
EXPECTED_ARTIFACT_DIGEST="sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a"
EXPECTED_BASE_DIGEST="sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39"
EXPECTED_SOURCE_SHA256="sha256:e5ab1994b9c5f4c501f0fbea3bc06debdbe5f187af6e1f112b3cddb122824f59"
EXPECTED_SOURCE_PATH="/mnt/e/ai/datasets/factory/vlm-benchmark-20260703/gemma/636-260302-4951－NAM-88690001_0001/pages/636-260302-4951－NAM-88690001_0001-page1.png"
PACK_RELATIVE="projects/Shinrai-Capabilities/packs/document-ocr-eval"
TIMER_UNIT="shinrai-model-attestation-refresh.timer"
PUBLIC_URL="https://shinrai.shristyverse.com"
PUBLIC_HOST="shinrai.shristyverse.com"

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
PACK_ROOT="$REPO/$PACK_RELATIVE"
MODEL_PATH="$EXPECTED_MODEL_PATH"
SOURCE_PATH="$EXPECTED_SOURCE_PATH"
SOURCE_SHA256="$EXPECTED_SOURCE_SHA256"
RESULT_PARENT="/home/dev/.shinrai/evaluations/document-ocr/unlimited-ocr"
MODEL_LOCK="/home/dev/.shinrai/active-gpu-model.lock"

if [[ "${SHINRAI_UNLIMITED_OCR_TEST_MODE:-0}" == "1" ]]; then
  REPO="${SHINRAI_UNLIMITED_OCR_TEST_REPO:?test repository is required}"
  PACK_ROOT="$REPO/$PACK_RELATIVE"
  MODEL_PATH="${SHINRAI_UNLIMITED_OCR_TEST_MODEL_PATH:?test model path is required}"
  SOURCE_PATH="${SHINRAI_UNLIMITED_OCR_TEST_SOURCE_PATH:?test source path is required}"
  SOURCE_SHA256="${SHINRAI_UNLIMITED_OCR_TEST_SOURCE_SHA256:?test source digest is required}"
  RESULT_PARENT="${SHINRAI_UNLIMITED_OCR_TEST_RESULT_PARENT:?test result parent is required}"
  MODEL_LOCK="${SHINRAI_UNLIMITED_OCR_TEST_MODEL_LOCK:?test lock is required}"
fi

PACK_MANIFEST="$PACK_ROOT/pack.yaml"
MODEL_CONTRACT="$PACK_ROOT/policy/model-contract.json"
EVALUATION_MANIFEST="$PACK_ROOT/eval/cases.ws.json"
STAGER="$REPO/ops/ws-unlimited-ocr-stage.sh"
SWITCH="$REPO/ops/ws-llm-switch.sh"
ATTESTER="$REPO/ops/ws-model-runtime-attestation.sh"
ROUTE_SMOKE="$REPO/ops/ws-shinrai-design-route-theme-smoke.sh"
AUTH_SMOKE="$REPO/ops/ws-shinrai-design-auth-smoke.sh"
JOURNEY_SMOKE="$REPO/ops/ws-shinrai-design-journey-smoke.sh"

log() { printf '[unlimited-ocr-evaluate] %s\n' "$*"; }
die() { printf '[unlimited-ocr-evaluate] ERROR: %s\n' "$*" >&2; exit 1; }

[[ $# -eq 0 ]] || die "this evaluator accepts no commands, images, URLs, or paths"
for command in curl docker flock jq python3 sha256sum stat sudo; do
  command -v "$command" >/dev/null 2>&1 || die "$command is required"
done
for script in "$STAGER" "$SWITCH" "$ATTESTER" "$ROUTE_SMOKE" "$AUTH_SMOKE" "$JOURNEY_SMOKE"; do
  [[ -f "$script" && ! -L "$script" ]] || die "missing regular controlled script: $script"
done
for input in "$PACK_MANIFEST" "$MODEL_CONTRACT" "$EVALUATION_MANIFEST"; do
  [[ -f "$input" && ! -L "$input" && "$(stat -c %h "$input")" == "1" ]] \
    || die "missing or unsafe evaluator contract: $input"
done

repository="$(jq -er '.model_contract.repository' "$PACK_MANIFEST")"
revision="$(jq -er '.model_contract.revision' "$PACK_MANIFEST")"
artifact_digest="$(jq -er '.model_contract.digest' "$PACK_MANIFEST")"
contract_path="$(jq -er '.model_contract.path' "$PACK_MANIFEST")"
source_build_digest="$(jq -er '.images[0].source_build_digest' "$PACK_MANIFEST")"
image_tag="$(jq -er '.images[0].deterministic_local_tag' "$PACK_MANIFEST")"
container_model_path="$(jq -er '.path' "$MODEL_CONTRACT")"

[[ "$repository" == "$EXPECTED_REPOSITORY" ]] || die "unapproved evaluator repository"
[[ "$revision" == "$EXPECTED_REVISION" ]] || die "unapproved evaluator revision"
[[ "$contract_path" == "$EXPECTED_MODEL_PATH" ]] || die "unapproved evaluator model path"
[[ "$artifact_digest" == "$EXPECTED_ARTIFACT_DIGEST" ]] || die "unapproved evaluator artifact digest"
[[ "$container_model_path" == "$EXPECTED_CONTAINER_PATH" ]] || die "unapproved evaluator container path"
[[ "$source_build_digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "invalid evaluator source-build digest"
[[ "$image_tag" == "shinrai/document-ocr-evaluator:${source_build_digest#sha256:}" ]] \
  || die "evaluator image tag is not derived from its source digest"

jq -e --arg repository "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" \
  --arg digest "$EXPECTED_ARTIFACT_DIGEST" --arg path "$EXPECTED_CONTAINER_PATH" \
  --arg base "$EXPECTED_BASE_DIGEST" '
    .schema == "shinrai.document-ocr-eval.model-contract.v1"
    and .repository == $repository and .revision == $revision
    and .digest == $digest and .path == $path
    and .runtime_image_digest == $base
    and .local_files_only == true and .trust_remote_code == false
    and .model_impl == "vllm" and .snapshot_contains_executable_code == false
    and .network_mode == "none"
  ' "$MODEL_CONTRACT" >/dev/null || die "evaluator model contract is invalid"
jq -e --arg source "$SOURCE_SHA256" '
    .schema == "shinrai.document-ocr-eval.manifest.v1"
    and .lifecycle == "evaluation-only" and .repetitions == 3
    and .report_content == "digests-and-scores-only"
    and (.cases | length) == 1
    and .cases[0].source.sha256 == $source
    and .cases[0].pass_contract.promotion_authorized == false
  ' "$EVALUATION_MANIFEST" >/dev/null || die "sealed evaluation manifest is invalid"
jq -e '
    .candidate.lifecycle == "evaluation-only"
    and .candidate.admitted == false
    and .candidate.product_routes_enabled == false
    and .candidate.agent_tool_admitted == false
    and .allowed_products == [] and .modules == [] and .tasks == []
    and .native_ui_module == null and .mcp_server == null
    and .approval_actions == [] and .external_effects == []
  ' "$PACK_MANIFEST" >/dev/null || die "evaluation-only authority contract drifted"

compute_source_digest() {
  python3 - "$PACK_ROOT" <<'PY'
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

root = Path(sys.argv[1])
records = []
for name in ("deploy", "eval", "legal", "policy"):
    base = root / name
    info = os.lstat(base)
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise SystemExit("unsafe source root")
    for current, directories, files in os.walk(base, topdown=True, followlinks=False):
        directories[:] = sorted(item for item in directories if item != "__pycache__")
        for directory in directories:
            child = Path(current) / directory
            child_info = os.lstat(child)
            if not stat.S_ISDIR(child_info.st_mode) or stat.S_ISLNK(child_info.st_mode):
                raise SystemExit("unsafe source directory")
        for filename in sorted(files):
            if filename.endswith((".pyc", ".pyo")):
                continue
            path = Path(current) / filename
            path_info = os.lstat(path)
            if not stat.S_ISREG(path_info.st_mode) or stat.S_ISLNK(path_info.st_mode) or path_info.st_nlink != 1:
                raise SystemExit("unsafe source file")
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            records.append({"path": path.relative_to(root).as_posix(), "size": path_info.st_size, "sha256": digest.hexdigest()})
payload = json.dumps({"files": sorted(records, key=lambda item: item["path"])}, sort_keys=True, separators=(",", ":")).encode()
print("sha256:" + hashlib.sha256(payload).hexdigest())
PY
}

actual_source_digest="$(compute_source_digest)"
[[ "$actual_source_digest" == "$source_build_digest" ]] || die "pack source-build digest does not match its files"

inspect_label() {
  docker image inspect --format "{{ index .Config.Labels \"$1\" }}" "$image_tag" 2>/dev/null || true
}
[[ "$(inspect_label org.shinrai.source-build-digest)" == "$source_build_digest" ]] \
  || die "evaluator image is absent or not source-attested"
[[ "$(inspect_label org.shinrai.model-artifact-digest)" == "$EXPECTED_ARTIFACT_DIGEST" ]] \
  || die "evaluator image model label drifted"
[[ "$(inspect_label org.shinrai.base-image-digest)" == "$EXPECTED_BASE_DIGEST" ]] \
  || die "evaluator image base label drifted"
[[ "$(inspect_label org.shinrai.lifecycle)" == "evaluation-only" ]] \
  || die "evaluator image lifecycle label drifted"

if [[ "${SHINRAI_UNLIMITED_OCR_TEST_MODE:-0}" == "1" ]]; then
  SHINRAI_UNLIMITED_OCR_TEST_MODE=1 \
  SHINRAI_UNLIMITED_OCR_TEST_REPO="$REPO" \
  SHINRAI_UNLIMITED_OCR_TEST_DESTINATION="$MODEL_PATH" \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_DIGEST="$artifact_digest" \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_FILE_COUNT="$(jq -er '.model_contract.file_count' "$PACK_MANIFEST")" \
  SHINRAI_UNLIMITED_OCR_TEST_EXPECTED_TOTAL_BYTES="$(jq -er '.model_contract.total_bytes' "$PACK_MANIFEST")" \
    bash "$STAGER" verify
else
  bash "$STAGER" verify
fi

[[ -f "$SOURCE_PATH" && ! -L "$SOURCE_PATH" && "$(stat -c %h "$SOURCE_PATH")" == "1" ]] \
  || die "fixed Factory source is missing or unsafe"
source_size="$(stat -c %s "$SOURCE_PATH")"
(( source_size >= 24 && source_size <= 33554432 )) || die "fixed Factory source exceeds its byte contract"
[[ "sha256:$(sha256sum "$SOURCE_PATH" | awk '{print $1}')" == "$SOURCE_SHA256" ]] \
  || die "fixed Factory source digest mismatch"

mkdir -p "$RESULT_PARENT" "$(dirname "$MODEL_LOCK")"
[[ -d "$RESULT_PARENT" && ! -L "$RESULT_PARENT" ]] || die "evaluation result parent is unsafe"
run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
run_root="$RESULT_PARENT/$run_id"
mkdir "$run_root"
manifest_copy="$run_root/cases.json"
report="$run_root/report.json"
restore_receipt="$run_root/production-restoration.json"
container_name="shinrai-unlimited-ocr-eval-$run_id"
cp "$EVALUATION_MANIFEST" "$manifest_copy"
: >"$report"
chmod 0755 "$run_root"
chmod 0444 "$manifest_copy"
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
    --arg run_id "$run_id" --arg result "$result" --arg evaluation_state "$EVALUATION_STATE" \
    --arg restored_at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --argjson switch_ok "$switch_ok" --argjson refresh_ok "$refresh_ok" \
    --argjson verify_ok "$verify_ok" --argjson timer_ok "$timer_ok" --argjson smoke_ok "$smoke_ok" '
      {schema:"shinrai.document-ocr-eval.production-restoration.v1",run_id:$run_id,result:$result,
       evaluation_state:$evaluation_state,restored_at:$restored_at,
       checks:{product_switch:$switch_ok,attestation_refresh:$refresh_ok,attestation_verify:$verify_ok,
               timer_active:$timer_ok,public_smoke:$smoke_ok}}
    ' >"$tmp" && mv -- "$tmp" "$restore_receipt"
}

run_public_smokes() {
  local failed=0
  curl -fsS --proto '=https' --tlsv1.2 --max-time 60 "$PUBLIC_URL/health" >/dev/null || failed=1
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
  release_model_lock
  if bash "$SWITCH" product; then switch_ok=true; else failed=1; fi
  if bash "$ATTESTER" refresh; then refresh_ok=true; else failed=1; fi
  if bash "$ATTESTER" verify; then verify_ok=true; else failed=1; fi
  if sudo -n systemctl start "$TIMER_UNIT" \
    && sudo -n systemctl is-active --quiet "$TIMER_UNIT"; then timer_ok=true; else failed=1; fi
  if run_public_smokes; then smoke_ok=true; else failed=1; fi
  if [[ "$failed" == "0" ]]; then
    write_restoration_receipt restored "$switch_ok" "$refresh_ok" "$verify_ok" "$timer_ok" "$smoke_ok" || true
    log "production Shinrai Genius, attestation, timer, and public journeys restored"
    return 0
  fi
  write_restoration_receipt failed "$switch_ok" "$refresh_ok" "$verify_ok" "$timer_ok" "$smoke_ok" || true
  log "CRITICAL: one or more production-restoration gates failed; inspect $restore_receipt"
  return 1
}

on_exit() {
  local primary_status=$? restoration_status=0 final_status
  trap - EXIT INT TERM HUP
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
  --user 65532:65532 \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --read-only \
  --pids-limit 1024 \
  --shm-size 16g \
  --tmpfs /tmp:rw,exec,nosuid,nodev,size=8g,uid=65532,gid=65532,mode=0700 \
  --tmpfs /run:rw,exec,nosuid,nodev,size=64m,uid=65532,gid=65532,mode=0700 \
  -e HF_HUB_OFFLINE=1 \
  -e TRANSFORMERS_OFFLINE=1 \
  -e HF_DATASETS_OFFLINE=1 \
  -e HF_HUB_DISABLE_TELEMETRY=1 \
  -e DO_NOT_TRACK=1 \
  -e TOKENIZERS_PARALLELISM=false \
  -e SHINRAI_PROCESS=evaluate \
  -v "$MODEL_PATH:$EXPECTED_CONTAINER_PATH:ro" \
  -v "$SOURCE_PATH:/evaluation/source/page.png:ro" \
  -v "$manifest_copy:/evaluation/cases.json:ro" \
  -v "$report:/results/report.json:rw" \
  "$image_tag" \
  --manifest /evaluation/cases.json \
  --output /results/report.json || evaluation_status=$?
EVALUATOR_STARTED=0

[[ "$evaluation_status" == "0" || "$evaluation_status" == "2" ]] \
  || die "sealed evaluator failed before completing the benchmark (status $evaluation_status)"
[[ -f "$report" && ! -L "$report" && "$(stat -c %h "$report")" == "1" ]] \
  || die "evaluator did not produce a safe report"
(( $(stat -c %s "$report") <= 65536 )) || die "evaluator report exceeded its byte contract"

jq -e --arg repository "$EXPECTED_REPOSITORY" --arg revision "$EXPECTED_REVISION" \
  --arg digest "$EXPECTED_ARTIFACT_DIGEST" --arg source "$SOURCE_SHA256" \
  --arg base "$EXPECTED_BASE_DIGEST" '
    (keys | sort) == (["aggregate","attribution","authority","evaluated_at","lifecycle","manifest_digest","model","passed","repetition_count","runs","runtime","schema","source","suite_id"] | sort)
    and .schema == "shinrai.document-ocr-eval.report.v1"
    and .lifecycle == "evaluation-only" and .attribution == "Built by Shinrai"
    and .model == {alias:"shinrai-unlimited-ocr-eval",repository:$repository,revision:$revision,artifact_digest:$digest}
    and .runtime.image_digest == $base and .runtime.model_impl == "vllm"
    and .runtime.trust_remote_code == false and .runtime.network_mode == "none"
    and .source.sha256 == $source and .source.media_type == "image/png" and .source.raster_dpi == 220
    and .repetition_count == 3 and (.runs | length) == 3
    and all(.runs[];
      (has("run") and has("output_sha256") and has("output_bytes") and has("latency_ms")
       and has("passed") and has("score") and has("matched_fields") and has("total_fields")
       and has("conflict_count") and has("grounding_region_count") and has("field_results"))
      and ((keys - ["run","output_sha256","output_bytes","latency_ms","passed","error_code","score","matched_fields","total_fields","conflict_count","grounding_region_count","field_results"]) | length) == 0
      and (.field_results | type) == "array" and (.field_results | length) <= 14
      and all(.field_results[]; (keys | sort) == ["conflict","field_id","matched"] and (.field_id | type) == "string"))
    and .authority == {read_only:true,product_admitted:false,promotion_authorized:false,writes:false,approvals:false,exports:false,cad:false,release:false}
    and ([.. | objects | keys[]] | all(. != "text" and . != "content" and . != "prompt" and . != "ocr"))
  ' "$report" >/dev/null || die "content-free evaluator report contract failed"
if [[ "$evaluation_status" == "0" ]]; then
  jq -e '.passed == true and .aggregate.all_runs_exact == true' "$report" >/dev/null \
    || die "successful evaluator status did not carry an exact-pass report"
else
  jq -e '.passed == false and .authority.promotion_authorized == false' "$report" >/dev/null \
    || die "rejected evaluator status did not carry a fail-closed report"
fi

EVALUATION_STATE="completed"
exit "$evaluation_status"
