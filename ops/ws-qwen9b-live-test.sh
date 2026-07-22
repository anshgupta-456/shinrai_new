#!/usr/bin/env bash
# ws-qwen9b-live-test.sh — quick live checks for deployed qwen9b + factory stack.
set -euo pipefail

log() { printf '[qwen9b-test] %s\n' "$*"; }
fail=0

check_url() {
  local name="$1" url="$2"
  if curl -fsS "$url" >/dev/null 2>&1; then
    log "OK $name"
  else
    log "FAIL $name ($url)"
    fail=1
  fi
}

log "GPU: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || echo '?')"
check_url "genius :8003" "http://127.0.0.1:8003/v1/models"
check_url "qwopus :8004" "http://127.0.0.1:8004/v1/models"
check_url "qwen9b :8009" "http://127.0.0.1:8009/v1/models"
check_url "factory :8420" "http://127.0.0.1:8420/health"

log "factory env:"
docker inspect shinrai-factory --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
  | grep -E 'FACTORY_VISION_BACKEND|FACTORY_WORKER_DEFAULT|FACTORY_QWEN9B' || true

log "mfg smoke:"
if bash "${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}/ops/ws-factory-mfg-smoke.sh"; then
  log "smoke PASS"
else
  log "smoke FAIL"
  fail=1
fi

FIXTURE="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}/projects/shinrai/factory/eval/corpus/handwritten-sketch/ja_plate_t10.png"
if [[ -f "$FIXTURE" ]]; then
  log "vision probe on ja_plate_t10.png…"
  python3 - "$FIXTURE" <<'PY'
import base64, json, sys, urllib.request
from pathlib import Path

png = Path(sys.argv[1])
b64 = base64.b64encode(png.read_bytes()).decode()
payload = {
    "model": "qwen35-9b-vision",
    "messages": [{
        "role": "user",
        "content": [
            {"type": "text", "text": "List dimension numbers in mm from this drawing. One short line."},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ],
    }],
    "max_tokens": 128,
    "temperature": 0,
    "chat_template_kwargs": {"enable_thinking": False},
}
req = urllib.request.Request(
    "http://127.0.0.1:8009/v1/chat/completions",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=180) as r:
    body = json.load(r)
text = (body["choices"][0]["message"].get("content") or "").strip().replace("\n", " ")
print(f"[qwen9b-test] vision_reply: {text[:200]}")
if not any(c.isdigit() for c in text):
    raise SystemExit("vision probe returned no digits")
PY
  log "vision probe PASS"
else
  log "vision probe SKIP (fixture missing)"
fi

if [[ "$fail" -eq 0 ]]; then
  log "ALL CHECKS PASS"
else
  log "SOME CHECKS FAILED"
  exit 1
fi
