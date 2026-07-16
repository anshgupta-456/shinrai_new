#!/usr/bin/env bash
# Docker-free vLLM/TurboQuant exclusive-slot contract test.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="$ROOT/ops/ws-exclusive-vllm-switch.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }

MODEL_ROOT="$TMP/models"
MODEL="$MODEL_ROOT/gemma/e4b"
REGISTRY="$TMP/registry.json"
STATE="$TMP/state/active.json"
LOCK="$TMP/state/active.lock"
FAKE="$TMP/fake"
DOCKER_LOG="$TMP/docker.log"
mkdir -p "$MODEL" "$TMP/state" "$FAKE"
printf '{}' >"$MODEL/config.json"
printf weights >"$MODEL/model.safetensors"
printf '%s\n' '{"model_id":"google/e4b","revision":"revision-e4b","state":"verified"}' >"$MODEL/.shinrai-artifact.json"

jq -n '{runtime:{engine:"vllm",version:"0.25.1",image:"registry.example/vllm@sha256:test",kv_cache_dtype:"turboquant_k8v4",container_port:8080},profiles:{e4b:{alias:"shinrai-gemma-4-e4b",model_id:"google/e4b",revision:"revision-e4b",path:"gemma/e4b",enabled:true,max_model_len:131072,gpu_memory_utilization:0.96}},unsupported_profiles:{"26b-a4b":"unsupported"}}' >"$REGISTRY"

cat >"$FAKE/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_DOCKER_LOG"
last="${!#}"
case "${1:-}" in
  image) exit 0 ;;
  inspect)
    if [[ "$last" == "old-a" || "$last" == "exclusive-vllm" ]]; then printf true; else printf false; fi
    ;;
  network|stop|rm|ps|logs) ;;
  run) printf fake-container ;;
  *) exit 1 ;;
esac
EOF
cat >"$FAKE/curl" <<'EOF'
#!/usr/bin/env bash
url="${!#}"
case "$url" in
  */health) printf '{"status":"ok"}' ;;
  */v1/models) printf '{"data":[{"id":"shinrai-gemma-4-e4b"}]}' ;;
  *) exit 1 ;;
esac
EOF
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"$FAKE/flock"
chmod +x "$FAKE"/*

run_switch() {
  PATH="$FAKE:$PATH" FAKE_DOCKER_LOG="$DOCKER_LOG" \
  SHINRAI_VLLM_MODEL_REGISTRY="$REGISTRY" SHINRAI_MODEL_ROOT="$MODEL_ROOT" \
  SHINRAI_ACTIVE_GPU_MODEL="$STATE" SHINRAI_GPU_MODEL_LOCK="$LOCK" \
  SHINRAI_GPU_SLOT_CONTAINER="exclusive-vllm" SHINRAI_LEGACY_GPU_SLOT_CONTAINER="legacy-slot" \
  SHINRAI_GPU_MODEL_DRAIN_SECONDS=7 SHINRAI_MANAGED_GPU_CONTAINERS="old-a old-b" \
  bash "$SCRIPT" "$@"
}

run_switch activate e4b >/dev/null
jq -e '.state == "ready" and .engine == "vllm" and .alias == "shinrai-gemma-4-e4b"' "$STATE" >/dev/null || fail "ready state missing"
contains "$DOCKER_LOG" 'stop --time 7 old-a'
contains "$DOCKER_LOG" 'stop --time 7 exclusive-vllm'
contains "$DOCKER_LOG" '--kv-cache-dtype turboquant_k8v4'
contains "$DOCKER_LOG" '--served-model-name shinrai-gemma-4-e4b'

rm -f "$STATE" "$DOCKER_LOG"
jq '.revision = "wrong"' "$MODEL/.shinrai-artifact.json" >"$MODEL/.invalid"
mv "$MODEL/.invalid" "$MODEL/.shinrai-artifact.json"
if run_switch activate e4b >/dev/null 2>&1; then fail "mismatched Hub revision activated"; fi
[[ ! -s "$DOCKER_LOG" ]] || fail "Docker was touched before native-model attestation"

printf 'ws-exclusive-vllm-switch: PASS\n'
