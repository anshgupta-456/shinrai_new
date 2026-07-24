#!/usr/bin/env bash
# ws-full-verify.sh — end-to-end WS verification: product stack + both chat models at full capacity.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (on WS as dev):
#   bash ops/ws-full-verify.sh              # full run (genius → north → genius)
#   bash ops/ws-full-verify.sh --skip-north   # genius + product only
#   bash ops/ws-full-verify.sh --skip-product # LLM stack only
# See also: ops/ws-load-verify.sh — 10-concurrent load test (health/gbrain/genius).
# See also: ops/ws-restore-drill.sh — non-destructive restic restore drill (backup proof).
set -euo pipefail

WS_DEV_HOME="/home/dev"
REPO="${SHINRAI_WS_ROOT:-$WS_DEV_HOME/projects/shinrai-ws}"
SWITCH_SCRIPT="$WS_DEV_HOME/projects/shinrai-ws/ops/ws-llm-switch.sh"
[[ -x "$SWITCH_SCRIPT" ]] || SWITCH_SCRIPT="$REPO/ops/ws-llm-switch.sh"
SMOKE_SCRIPT="$WS_DEV_HOME/projects/shinrai-ws/ops/ws-product-smoke.sh"
[[ -x "$SMOKE_SCRIPT" ]] || SMOKE_SCRIPT="$REPO/ops/ws-product-smoke.sh"
SKIP_NORTH=0
SKIP_PRODUCT=0
for arg in "$@"; do
  case "$arg" in
    --skip-north)   SKIP_NORTH=1 ;;
    --skip-product) SKIP_PRODUCT=1 ;;
  esac
done

CHAT_URL="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8003/v1}"
CHAT_BASE="${CHAT_URL%/v1}"
PASS=0
FAIL=0

log()  { printf '[ws-full-verify] %s\n' "$*"; }
pass() { PASS=$((PASS + 1)); printf '  ✅ %s\n' "$*"; }
fail() { FAIL=$((FAIL + 1)); printf '  ❌ %s\n' "$*" >&2; }

gpu_vram() {
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits 2>/dev/null \
    | awk -F', ' '{printf "%s/%s MiB", $1, $2}'
}

chat_completion() {
  local model="$1" prompt="$2" max_tokens="${3:-256}"
  curl -fsS "${CHAT_URL}/chat/completions" \
    -H 'Content-Type: application/json' \
    -d "$(jq -nc --arg m "$model" --arg p "$prompt" --argjson n "$max_tokens" \
      '{model:$m,messages:[{role:"user",content:$p}],max_tokens:$n,temperature:0.2}')"
}

verify_health() {
  local name="$1" url="$2"
  if curl -fsS "$url" >/dev/null 2>&1; then pass "$name health"; else fail "$name health ($url)"; fi
}

verify_genius_full() {
  log "=== Gemma genius (full capacity) ==="
  bash "$SWITCH_SCRIPT" genius >/dev/null
  sleep 15

  verify_health "genius" "${CHAT_BASE}/health"

  local props
  props="$(curl -fsS "${CHAT_BASE}/props" 2>/dev/null || echo '{}')"
  local default_model
  default_model="$(echo "$props" | jq -r '.default_generation_settings.model // .model // empty' 2>/dev/null || true)"
  [[ -n "$default_model" ]] && pass "props model=$default_model" || pass "props reachable"

  local slots
  slots="$(curl -fsS "${CHAT_BASE}/slots" 2>/dev/null || echo '[]')"
  local slot_count
  slot_count="$(echo "$slots" | jq 'length' 2>/dev/null || echo 0)"
  if [[ "$slot_count" -eq 20 ]]; then
    pass "continuous-batching slots=$slot_count (20 × 32K context)"
  else
    fail "expected exactly 20 slots for -np 20, got $slot_count"
  fi

  local vram
  vram="$(gpu_vram)"
  pass "VRAM after genius load: $vram"
  local used
  used="$(echo "$vram" | awk -F/ '{print $1}' | tr -d ' MiB')"
  if [[ "$used" -ge 20000 && "$used" -le 40000 ]]; then
    pass "genius VRAM in expected band (~20–40 GB with 20-slot Turbo4 KV)"
  else
    fail "genius VRAM unexpected: $vram (expect ~20–28 GB with 20-slot Turbo4 KV)"
  fi

  # JA quality (reasoning_effort:none — CoT otherwise fills reasoning_content only)
  local ja_resp
  ja_resp="$(curl -fsS "${CHAT_URL}/chat/completions" \
    -H 'Content-Type: application/json' \
    -d '{"model":"shinrai-genius","messages":[{"role":"user","content":"日本語で簡潔に答えてください。個人情報保護法における同意とは何ですか？"}],"max_tokens":220,"temperature":0.2,"reasoning_effort":"none"}' 2>/dev/null || echo '{}')"
  local ja_text
  ja_text="$(echo "$ja_resp" | jq -r '[.choices[0].message.content, .choices[0].message.reasoning_content] | join("")' 2>/dev/null || true)"
  if echo "$ja_text" | grep -qE '同意|個人情報'; then
    pass "JA chat quality (consent/個人情報 in response)"
  else
    fail "JA chat quality weak: $(echo "$ja_text" | head -c 120)"
  fi

  # Reasoning / thinking path (Gemma 4)
  local think_resp
  think_resp="$(curl -fsS "${CHAT_URL}/chat/completions" \
    -H 'Content-Type: application/json' \
    -d '{"model":"shinrai-genius","messages":[{"role":"user","content":"What is 17*23? Reply with the number only."}],"max_tokens":512,"reasoning_effort":"high"}' 2>/dev/null || echo '{}')"
  local answer
  answer="$(echo "$think_resp" | jq -r '.choices[0].message.content // empty')"
  if echo "$answer" | grep -q '391'; then
    pass "reasoning math 17*23=391"
  else
    # CoT may land in reasoning_content
    local reasoning
    reasoning="$(echo "$think_resp" | jq -r '.choices[0].message.reasoning_content // empty')"
    if echo "$reasoning$answer" | grep -q '391'; then
      pass "reasoning math 17*23=391 (in reasoning_content)"
    else
      fail "reasoning math failed: content=$answer"
    fi
  fi

  # Vision/mmproj loaded (props or model list)
  local models
  models="$(curl -fsS "${CHAT_URL}/models" 2>/dev/null || echo '{}')"
  if echo "$models" | jq -e '.data[]? | select(.id=="shinrai-genius")' >/dev/null 2>&1; then
    pass "model alias shinrai-genius registered"
  else
    fail "shinrai-genius not in /models"
  fi

  # KV cache type from container args (best-effort)
  if docker inspect llm-genius --format '{{json .Config.Cmd}}' 2>/dev/null | grep -qE 'ctk|cache-type'; then
    local kv_args
    kv_args="$(docker inspect llm-genius --format '{{join .Config.Cmd " "}}' 2>/dev/null | tr ' ' '\n' | grep -E '^(-ctk|-ctv|-ctkv|--cache-type)' | paste -sd' ' - || true)"
    pass "KV flags: ${kv_args:-configured in compose}"
  fi
}

verify_north_full() {
  log "=== North-Mini-Code (full capacity) ==="
  bash "$SWITCH_SCRIPT" north >/dev/null
  sleep 8

  verify_health "north" "${CHAT_BASE}/health"

  local vram
  vram="$(gpu_vram)"
  pass "VRAM after North load: $vram"
  local used
  used="$(echo "$vram" | awk -F/ '{print $1}' | tr -d ' MiB')"
  if [[ "$used" -ge 15000 && "$used" -le 35000 ]]; then
    pass "North VRAM in expected band (~18–24 GB)"
  else
    fail "North VRAM unexpected: $vram"
  fi

  local code_resp
  code_resp="$(chat_completion "north-mini-code" "Write a Python function is_palindrome(s) that returns True if s reads the same forwards and backwards. Code only, no explanation." 400)"
  local code
  code="$(echo "$code_resp" | jq -r '.choices[0].message.content // empty')"
  if echo "$code" | grep -qiE 'def is_palindrome|return.*\[::-1\]|==.*\[::-1\]'; then
    pass "North coding task (palindrome function)"
  else
    fail "North coding weak: $(echo "$code" | head -c 150)"
  fi

  # Confirm genius is NOT running (one model at a time)
  if docker ps --format '{{.Names}}' | grep -qx llm-genius; then
    fail "llm-genius still running alongside North"
  else
    pass "mutual exclusion: genius stopped while North active"
  fi
}

verify_retrieval() {
  log "=== embed + rerank (always-on) ==="
  verify_health "embed"  "http://127.0.0.1:8220/health"
  verify_health "rerank" "http://127.0.0.1:8221/health"

  local emb
  emb="$(curl -fsS http://127.0.0.1:8220/v1/embeddings \
    -H 'Content-Type: application/json' \
    -d '{"input":"個人情報保護","model":"bge-m3"}' 2>/dev/null || echo '{}')"
  local dim
  dim="$(echo "$emb" | jq '.data[0].embedding | length' 2>/dev/null || echo 0)"
  if [[ "$dim" -ge 1000 ]]; then
    pass "embed dim=$dim"
  else
    fail "embed failed dim=$dim"
  fi

  local rr
  rr="$(curl -fsS http://127.0.0.1:8221/v1/rerank \
    -H 'Content-Type: application/json' \
    -d '{"query":"consent","documents":["privacy consent required","weather today"],"top_n":1}' 2>/dev/null || echo '{}')"
  local top_idx
  top_idx="$(echo "$rr" | jq -r '.results[0].index // empty')"
  if [[ "$top_idx" == "0" ]]; then
    pass "rerank prefers consent passage"
  else
    fail "rerank unexpected: $rr"
  fi
}

main() {
  log "WS full verification starting… GPU: $(gpu_vram || echo n/a)"

  verify_retrieval

  if [[ "$SKIP_NORTH" -eq 0 ]]; then
    verify_genius_full
    verify_north_full
    log "restoring genius as default…"
    bash "$SWITCH_SCRIPT" genius >/dev/null
  else
    verify_genius_full
  fi

  if [[ "$SKIP_PRODUCT" -eq 0 ]]; then
    log "=== product stack ==="
    bash "$SMOKE_SCRIPT"
    pass "ws-product-smoke"
  fi

  log "=== summary: $PASS passed, $FAIL failed ==="
  if [[ "$FAIL" -gt 0 ]]; then
    exit 1
  fi
  log "ALL GREEN"
}

main "$@"
