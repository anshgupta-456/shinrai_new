#!/usr/bin/env bash
# shinrai-box-harness-runtime.sh — SHINRAI Corporate's and Factory's agent runtimes on Shinrai Harness, ON the GPU box.
#
# The harness gateway serves the same runtime contract Core already uses (POST /v1/runs + SSE events), so
# switching a product to it is a change of runtime URL in Core's environment — no Core code changes.
# See docs/HARNESS-RUNTIME.md. One gateway process serves one product, each with its own port, key and home:
#   corporate  :8811  RT_KEY_CORPORATE  (Core's SHINRAI_AGENT_RUNTIME_KEY_CORPORATE)
#   factory    :8815  RT_KEY_FACTORY    (Core's SHINRAI_AGENT_RUNTIME_KEY_FACTORY)
#
# Run over ssh, never with secrets on a command line:
#   { printf 'RT_KEY_CORPORATE=%q\n' "$KEY"; printf 'RT_SERVICE_KEY=%q\n' "$SERVICE_KEY"; \
#     tr -d '\r' < ops/shinrai-box-harness-runtime.sh; } | ssh saveenas@192.168.30.206 'bash -s -- up'
#   (Factory: RT_KEY_FACTORY=… and 'bash -s -- up factory'.)
# The keys arrive on stdin inside the ssh channel and are exported only into the runtime's environment.
#
# Same data rule as the other box runtimes: processing on the server, data on the laptop.
#   * no session persistence is mounted: every run is an in-memory agent, disposed when the run ends;
#   * the harness home and the log live in /run/user/<uid> (tmpfs, 0700) and are recreated at every start;
#   * bound to 127.0.0.1; the laptop reaches it through the tunnel (-L 8811 / -L 8815), and its read tools reach
#     Core's read-only listener through the existing reverse forward (127.0.0.1:13011 here). Core opens the run's
#     product's own data plane for every read: a Factory gateway reads Factory's mail, files and Brain only.
#
#   bash -s -- up [corporate|factory]       start it when down (needs the RT_* assignments above it)
#   bash -s -- status [corporate|factory]   is it answering
#   bash -s -- stop [corporate|factory]     stop it and delete its home and log
set -uo pipefail
umask 077

MODE="${1:-up}"
PRODUCT="${2:-corporate}"
HARNESS="${SHINRAI_BOX_HARNESS:-$HOME/temp_data/shinrai-harness}"
NODE_DIR="${SHINRAI_BOX_NODE_DIR:-$HOME/.local/share/pi-node/current/bin}"
case "$PRODUCT" in
  corporate) PORT="${SHINRAI_HARNESS_PORT:-8811}"; RT_ROOT="/run/user/$(id -u)/shinrai-harness"; KEY="${RT_KEY_CORPORATE:-}" ;;
  factory)   PORT="${SHINRAI_HARNESS_PORT_FACTORY:-8815}"; RT_ROOT="/run/user/$(id -u)/shinrai-harness-factory"; KEY="${RT_KEY_FACTORY:-}" ;;
  *) echo "usage: up | status | stop [corporate|factory]" >&2; exit 2 ;;
esac
MODEL="${SHINRAI_HARNESS_MODEL:-qwen35-9b-vision}"
MODEL_URL="${SHINRAI_HARNESS_MODEL_URL:-http://127.0.0.1:8009/v1}"
CORE_READ_URL="http://127.0.0.1:${RT_CORE_READ_PORT:-13011}/internal/read"
GATEWAY="$HARNESS/backend/packages/shinrai/gateway"

# Up = answering AND serving this product: a gateway of the other product on this port is not this one.
up() { curl -fsS --max-time 3 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q "\"product\":\"$PRODUCT\""; }

stop_it() {
  if [[ -f "$RT_ROOT/gateway.pid" ]]; then
    kill -TERM -- "-$(cat "$RT_ROOT/gateway.pid")" 2>/dev/null || kill -TERM "$(cat "$RT_ROOT/gateway.pid")" 2>/dev/null
    for _ in 1 2 3 4 5; do up || break; sleep 1; done
    kill -KILL -- "-$(cat "$RT_ROOT/gateway.pid")" 2>/dev/null
  fi
  rm -rf -- "${RT_ROOT:?}"
}

case "$MODE" in
  status)
    if up; then echo "  $PORT shinrai-harness $PRODUCT UP"; else echo "  $PORT shinrai-harness $PRODUCT DOWN"; fi
    exit 0 ;;
  stop)
    stop_it; echo "  [stopped] shinrai-harness $PRODUCT"; exit 0 ;;
  up) ;;
  *) echo "usage: up | status | stop [corporate|factory]" >&2; exit 2 ;;
esac

if up; then echo "  [skip] shinrai-harness $PRODUCT already up :$PORT"; exit 0; fi
[[ -x "$NODE_DIR/node" ]] || { echo "  [FAIL] no node at $NODE_DIR (the harness needs Node >= 22.19)" >&2; exit 1; }
[[ -f "$GATEWAY/lib/bin.js" ]] || { echo "  [FAIL] gateway not built at $GATEWAY/lib/bin.js" >&2; exit 1; }
[[ -d "/run/user/$(id -u)" ]] || { echo "  [FAIL] /run/user/$(id -u) missing (no login session)" >&2; exit 1; }
[[ ${#KEY} -ge 32 ]] || { echo "  [FAIL] no RT_KEY_${PRODUCT^^} (>= 32 chars) on stdin" >&2; exit 1; }
[[ -n "${RT_SERVICE_KEY:-}" ]] || { echo "  [FAIL] no RT_SERVICE_KEY on stdin — the read tools would fail closed" >&2; exit 1; }

export PATH="$NODE_DIR:$PATH"
# The context window is the model server's, read from it: a number assumed here would let the harness build prompts the
# server refuses. llama.cpp reports it on /props; unreadable -> the box's measured 32768, said out loud.
PROPS="$(curl -fsS --max-time 5 "${MODEL_URL%/v1}/props" 2>/dev/null || true)"
CTX="$(printf '%s' "$PROPS" \
  | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{const n=JSON.parse(s).default_generation_settings.n_ctx;if(Number.isInteger(n)&&n>0)process.stdout.write(String(n))}catch{}})')"
if [[ -z "$CTX" ]]; then CTX=32768; echo "  [warn] could not read the model's context size from ${MODEL_URL%/v1}/props; using $CTX" >&2; fi
# Whether the model reads images is the model server's to say, too. Core attaches the pictures of scanned pages; a
# model that cannot read them would fail every such run, so the gateway is told to leave them out (it then tells
# the model they were left out). RT_MAX_IMAGES overrides the count for a model that does read them.
VISION="$(printf '%s' "$PROPS" \
  | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{process.stdout.write(JSON.parse(s).modalities.vision===true?"yes":"no")}catch{process.stdout.write("no")}})')"
if [[ "$VISION" != yes ]]; then
  MAX_IMAGES=0; echo "  [warn] the model server does not report image support; page pictures will be left out" >&2
elif [[ "${RT_MAX_IMAGES:-}" =~ ^[0-9]{1,2}$ ]]; then MAX_IMAGES="$RT_MAX_IMAGES"
else MAX_IMAGES=6; fi

stop_it   # every start is a fresh, empty home
mkdir -p "$RT_ROOT/home" && chmod 700 "$RT_ROOT" "$RT_ROOT/home"

export SNH_HOME="$RT_ROOT/home"
export SHINRAI_GATEWAY_API_KEY="$KEY"
export SHINRAI_GATEWAY_PRODUCT="$PRODUCT"
export SHINRAI_RUNTIME_SERVICE_KEY="$RT_SERVICE_KEY"
export SHINRAI_GATEWAY_MODEL="$MODEL"
export SHINRAI_GATEWAY_CONTEXT_WINDOW="$CTX"
export SHINRAI_GATEWAY_MAX_IMAGES="$MAX_IMAGES"
# The zone for the date the model is told. Core's SHINRAI_DEFAULT_TZ when the bring-up passes one (a name like
# Asia/Kolkata, nothing else); otherwise the gateway uses this machine's zone.
if [[ "${RT_TIME_ZONE:-}" =~ ^[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}$ ]]; then export SHINRAI_GATEWAY_TIME_ZONE="$RT_TIME_ZONE"; fi
export SHINRAI_GATEWAY_PORT="$PORT"
export SHINRAI_CORE_READ_URL="$CORE_READ_URL"
export SNH_LOCAL_MODEL_BASE_URL="$MODEL_URL"
unset RT_KEY_CORPORATE RT_KEY_FACTORY RT_SERVICE_KEY KEY

setsid nohup node "$GATEWAY/lib/bin.js" "$GATEWAY/shinrai-runtime.cordis.yml" \
  > "$RT_ROOT/gateway.log" 2>&1 < /dev/null &
echo $! > "$RT_ROOT/gateway.pid"

for _ in $(seq 1 60); do
  if up; then echo "  [ok] shinrai-harness $PRODUCT :$PORT (model $MODEL, context $CTX, page pictures $MAX_IMAGES)"; exit 0; fi
  if ! kill -0 "$(cat "$RT_ROOT/gateway.pid")" 2>/dev/null; then break; fi
  sleep 1
done
echo "  [FAIL] shinrai-harness $PRODUCT did not come up; last log lines:" >&2
tail -n 20 "$RT_ROOT/gateway.log" >&2
exit 1
