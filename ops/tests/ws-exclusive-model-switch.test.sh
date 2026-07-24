#!/usr/bin/env bash
# Deterministic controller test: no Docker daemon, GPU, model download, or WS
# state is required. It exercises an evaluation-profile handoff end to end.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="$ROOT/ops/ws-exclusive-model-switch.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }
assert_not_contains() { ! grep -F -- "$2" "$1" >/dev/null || fail "unexpected $2"; }

MODEL_ROOT="$TMP/models"
FAKE_BIN="$TMP/fake-bin"
REGISTRY="$TMP/model-registry.json"
STATE="$TMP/state/active.json"
LOCK="$TMP/state/active.lock"
DOCKER_LOG="$TMP/docker.log"
mkdir -p "$MODEL_ROOT/gemma/e4b" "$MODEL_ROOT/gemma/26b" "$FAKE_BIN" "$TMP/state"
printf x >"$MODEL_ROOT/gemma/e4b/weights.gguf"
printf y >"$MODEL_ROOT/gemma/e4b/projector.gguf"
printf w >"$MODEL_ROOT/gemma/26b/weights.gguf"
printf p >"$MODEL_ROOT/gemma/26b/projector.gguf"
printf t >"$MODEL_ROOT/gemma/26b/chat_template.jinja"
WEIGHTS_SHA="$(shasum -a 256 "$MODEL_ROOT/gemma/e4b/weights.gguf" | awk '{print $1}')"
PROJECTOR_SHA="$(shasum -a 256 "$MODEL_ROOT/gemma/e4b/projector.gguf" | awk '{print $1}')"
WEIGHTS_26B_SHA="$(shasum -a 256 "$MODEL_ROOT/gemma/26b/weights.gguf" | awk '{print $1}')"
PROJECTOR_26B_SHA="$(shasum -a 256 "$MODEL_ROOT/gemma/26b/projector.gguf" | awk '{print $1}')"
TEMPLATE_SHA="$(shasum -a 256 "$MODEL_ROOT/gemma/26b/chat_template.jinja" | awk '{print $1}')"
IMAGE_ID="sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

jq -n \
  --arg weights_sha "$WEIGHTS_SHA" \
  --arg projector_sha "$PROJECTOR_SHA" \
  --arg weights_26b_sha "$WEIGHTS_26B_SHA" \
  --arg projector_26b_sha "$PROJECTOR_26B_SHA" \
  --arg template_sha "$TEMPLATE_SHA" \
  --arg image_id "$IMAGE_ID" \
  '{
    serving_runtime:{engine:"llama.cpp-turboquant",image:"shinrai/llama.cpp-turboquant:f272689",image_id:$image_id},
    production:{
      alias:"shinrai-genius",
      weights:{path:"gemma/26b/weights.gguf",size:1,sha256:$weights_26b_sha},
      projector:{path:"gemma/26b/projector.gguf",size:1,sha256:$projector_26b_sha},
      chat_template:{path:"gemma/26b/chat_template.jinja",size:1,sha256:$template_sha},
      runtime:{context_size:32768,aggregate_context_capacity:655360,per_slot_context_size:32768,parallel:20,continuous_batching:true,cache_type_k:"turbo4",cache_type_v:"turbo4",image_max_tokens:1120,reasoning_budget:-1,chat_template_source:"pinned_file"}
    },
    evaluation_only:{
      "12b":{
        alias:"shinrai-gemma-4-12b",
        lifecycle:"evaluation-only",
        artifact_status:"corrected-vocabulary-candidate",
        activation_enabled:true,
        admission:"evaluation-only-loader-pass",
        weights:{path:"gemma/e4b/weights.gguf",size:1,sha256:$weights_sha},
        projector:{path:"gemma/e4b/projector.gguf",size:1,sha256:$projector_sha},
        runtime:{context_size:16384,parallel:1,cache_type_k:"turbo4",cache_type_v:"turbo4",image_max_tokens:1120,reasoning_budget:0}
      },
      e4b:{
        alias:"shinrai-gemma-4-e4b",
        lifecycle:"evaluation-only",
        artifact_status:"superseded-vocabulary",
        activation_enabled:false,
        admission:"rejected-loader"
      }
    }
  }' >"$REGISTRY"

cat >"$FAKE_BIN/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_DOCKER_LOG"
last="${!#}"
case "${1:-}" in
  image)
    [[ "${2:-}" == "inspect" ]] || exit 1
    printf '%s\n' "$FAKE_IMAGE_ID"
    ;;
  inspect)
    if [[ "$*" == *".Config.Image"* ]]; then
      if [[ "$last" == "shinrai-factory-llm" ]]; then printf 'caddy:2-alpine\n'; else printf 'shinrai/llama.cpp-turboquant:f272689\n'; fi
      exit 0
    fi
    if [[ "$last" == "old-a" || "$last" == "exclusive-slot" || "$last" == "shinrai-factory-llm" ]]; then printf 'true\n'; else printf 'false\n'; fi
    ;;
  network|stop|rm|ps|logs) ;;
  run) printf 'fake-container-id\n' ;;
  *) printf 'unexpected docker invocation: %s\n' "$*" >&2; exit 1 ;;
esac
EOF

cat >"$FAKE_BIN/curl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
url="${!#}"
case "$url" in
  */health) printf '{"status":"ok"}\n' ;;
  */v1/models) printf '{"data":[{"id":"shinrai-gemma-4-12b"},{"id":"shinrai-genius"}]}\n' ;;
  *) exit 1 ;;
esac
EOF

cat >"$FAKE_BIN/flock" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

cat >"$FAKE_BIN/stat" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == "-c" && "$2" == "%s" ]] || exit 1
wc -c <"$3" | tr -d '[:space:]'
EOF

cat >"$FAKE_BIN/sha256sum" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
shasum -a 256 "$1" | awk '{print $1 "  " $2}'
EOF

chmod +x "$FAKE_BIN"/*

run_switch() {
  PATH="$FAKE_BIN:$PATH" \
  FAKE_DOCKER_LOG="$DOCKER_LOG" \
  FAKE_IMAGE_ID="$IMAGE_ID" \
  SHINRAI_MODEL_REGISTRY="$REGISTRY" \
  SHINRAI_MODEL_ROOT="$MODEL_ROOT" \
  SHINRAI_ACTIVE_GPU_MODEL="$STATE" \
  SHINRAI_GPU_MODEL_LOCK="$LOCK" \
  SHINRAI_GPU_SLOT_CONTAINER="exclusive-slot" \
  SHINRAI_GPU_SLOT_NETWORK="exclusive-network" \
  SHINRAI_GPU_MODEL_DRAIN_SECONDS=7 \
  SHINRAI_GPU_MODEL_HEALTH_ATTEMPTS=1 \
  SHINRAI_MANAGED_GPU_CONTAINERS="${MANAGED_CONTAINERS:-old-a old-b}" \
  bash "$SCRIPT" "$@"
}

run_switch activate 12b >/dev/null
jq -e '.state == "ready" and .profile == "12b" and .alias == "shinrai-gemma-4-12b"' "$STATE" >/dev/null || fail "ready state not written"
assert_contains "$DOCKER_LOG" "stop --time 7 old-a"
assert_contains "$DOCKER_LOG" "stop --time 7 exclusive-slot"
assert_contains "$DOCKER_LOG" "--gpus all"
assert_contains "$DOCKER_LOG" "--restart unless-stopped"
assert_contains "$DOCKER_LOG" "--alias shinrai-gemma-4-12b"
assert_contains "$DOCKER_LOG" "--network-alias llm-genius"
assert_contains "$DOCKER_LOG" "-c 16384 -np 1 --cont-batching --kv-unified -ctk turbo4 -ctv turbo4"
assert_contains "$DOCKER_LOG" "--reasoning-budget 0"

rm -f "$DOCKER_LOG"
rm -f "$STATE"
MANAGED_CONTAINERS="old-a shinrai-factory-llm old-b" run_switch activate 12b >/dev/null
assert_contains "$DOCKER_LOG" "inspect --format {{.Config.Image}} shinrai-factory-llm"
assert_not_contains "$DOCKER_LOG" "stop --time 7 shinrai-factory-llm"
assert_contains "$DOCKER_LOG" "stop --time 7 old-a"

rm -f "$DOCKER_LOG"
rm -f "$STATE"
run_switch activate 26b-a4b >/dev/null
jq -e '.state == "ready" and .profile == "26b-a4b" and .alias == "shinrai-genius" and .chat_template == "gemma/26b/chat_template.jinja"' "$STATE" >/dev/null || fail "qualified 26B ready state not written"
assert_contains "$DOCKER_LOG" "image inspect --format {{.Id}} shinrai/llama.cpp-turboquant:f272689"
assert_contains "$DOCKER_LOG" "-c 32768 -np 20 --cont-batching --kv-unified -ctk turbo4 -ctv turbo4"
assert_contains "$DOCKER_LOG" "-b 2048 -ub 2048 --cache-reuse 256"
assert_contains "$DOCKER_LOG" "--reasoning-budget -1"
assert_contains "$DOCKER_LOG" "--jinja --chat-template-file /models/gemma/26b/chat_template.jinja --image-max-tokens 1120"

rm -f "$DOCKER_LOG" "$STATE"
if run_switch activate e4b >/dev/null 2>&1; then
  fail "quarantined E4B unexpectedly activated"
fi
[[ ! -s "$DOCKER_LOG" ]] || fail "controller touched Docker for quarantined E4B"

rm -f "$DOCKER_LOG" "$STATE"
cp "$REGISTRY" "$REGISTRY.pristine"
jq '.production.chat_template.sha256 = "0000000000000000000000000000000000000000000000000000000000000000"' "$REGISTRY" >"$REGISTRY.invalid"
mv "$REGISTRY.invalid" "$REGISTRY"
if run_switch activate 26b-a4b >/dev/null 2>&1; then
  fail "tampered chat template unexpectedly activated"
fi
[[ ! -s "$DOCKER_LOG" ]] || fail "controller touched Docker before chat-template verification"

cp "$REGISTRY.pristine" "$REGISTRY"
jq '.evaluation_only["12b"].weights.sha256 = "0000000000000000000000000000000000000000000000000000000000000000"' "$REGISTRY" >"$REGISTRY.invalid"
mv "$REGISTRY.invalid" "$REGISTRY"
if run_switch activate 12b >/dev/null 2>&1; then
  fail "tampered weights unexpectedly activated"
fi
[[ ! -s "$DOCKER_LOG" ]] || fail "controller touched Docker before artifact verification"

printf 'ws-exclusive-model-switch: PASS\n'
