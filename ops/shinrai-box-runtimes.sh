#!/usr/bin/env bash
# shinrai-box-runtimes.sh — the three Hermes agent runtimes, ON the GPU box, keeping none of the user's data.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run by ops/shinrai-laptop-plane-up.sh over ssh — never by hand with secrets on a command line:
#   { printf 'RT_KEY_CORPORATE=%q\n' …; printf 'RT_SERVICE_KEY=%q\n' …; cat ops/shinrai-box-runtimes.sh; } | ssh box 'bash -s -- up'
# The secrets arrive at the top of the script on stdin (inside the ssh channel), are handed to mk-home.sh on file
# descriptors, and land only in each home's 0600 .env — which lives in RAM.
#
# WHY (2026-11-08). The user's rule: all processing on the server, the data on the laptop. The runtimes are processing,
# but a stock home keeps chat state (state.db), request dumps with whole prompts, and the approval-signing secret. Here:
#   * homes live in /run/user/<uid> (tmpfs, 0700) and are recreated at every start — nothing reaches the server's disk;
#   * SHINRAI_SESSIONDB_EPHEMERAL=1 — Core (SHINRAI_RUNTIME_STATELESS=1) sends each run its conversation, the runtime
#     attaches no session store, and its idle purge deletes state.db and every session file (VENDOR.md 11h);
#   * SHINRAI_MOAT_UNSIGNED_INTENT=1 — mint tools emit unsigned intents and Core signs them: no MOAT_SECRET here;
#   * bound to 127.0.0.1; the laptop reaches them through the tunnel, and they reach Core's read channel through a
#     reverse forward (127.0.0.1:13011 here → the laptop's /internal/read-only listener).
#
#   bash -s -- up       start what is down (needs the RT_* assignments above it)
#   bash -s -- status   which runtimes answer
#   bash -s -- stop     stop all three and delete their homes
set -uo pipefail
umask 077

MODE="${1:-up}"
TD="${SHINRAI_BOX_HOME:-$HOME/temp_data}"
AGENTS="${SHINRAI_BOX_AGENTS:-$TD/src/projects/shinrai/agents}"
VENV="$AGENTS/hermes/.venv"
RT_ROOT="/run/user/$(id -u)/shinrai-runtime"
GENIUS_URL="${SHINRAI_BOX_GENIUS_URL:-http://127.0.0.1:8009/v1}"
CORE_READ_URL="http://127.0.0.1:${RT_CORE_READ_PORT:-13011}/internal/read"
PRODUCTS="corporate:8801 education:8802 factory:8805"

up() { curl -fsS --max-time 3 "http://127.0.0.1:$1/health" >/dev/null 2>&1; }

stop_one() {
  local product="$1" pidf="$RT_ROOT/$1.pid"
  if [[ -f "$pidf" ]]; then
    # setsid made the runtime its own process group: stop the launcher and the gateway together.
    kill -TERM -- "-$(cat "$pidf")" 2>/dev/null || kill -TERM "$(cat "$pidf")" 2>/dev/null
    sleep 1
    kill -KILL -- "-$(cat "$pidf")" 2>/dev/null
    rm -f "$pidf"
  fi
  rm -rf -- "${RT_ROOT:?}/$product" "$RT_ROOT/$product.log"
}

if [[ "$MODE" == status ]]; then
  for spec in $PRODUCTS; do
    p="${spec%%:*}"; port="${spec##*:}"
    if up "$port"; then echo "  $port hermes-$p UP"; else echo "  $port hermes-$p DOWN"; fi
  done
  exit 0
fi

if [[ "$MODE" == stop ]]; then
  for spec in $PRODUCTS; do stop_one "${spec%%:*}"; echo "  [stopped] hermes-${spec%%:*}"; done
  rm -rf -- "$RT_ROOT"
  exit 0
fi

[[ -x "$VENV/bin/python" ]] || { echo "  [FAIL] no runtime venv at $VENV" >&2; exit 1; }
[[ -d "/run/user/$(id -u)" ]] || { echo "  [FAIL] /run/user/$(id -u) missing (no login session)" >&2; exit 1; }
[[ -n "${RT_SERVICE_KEY:-}" ]] || { echo "  [FAIL] no RT_SERVICE_KEY on stdin — the read tools would fail closed" >&2; exit 1; }
mkdir -p "$RT_ROOT" && chmod 700 "$RT_ROOT"

rc=0
for spec in $PRODUCTS; do
  product="${spec%%:*}"; port="${spec##*:}"
  keyvar="RT_KEY_$(echo "$product" | tr '[:lower:]' '[:upper:]')"
  key="${!keyvar:-}"
  if up "$port"; then echo "  [skip] hermes-$product already up :$port"; continue; fi
  if [[ -z "$key" ]]; then echo "  [FAIL] hermes-$product — no $keyvar on stdin" >&2; rc=1; continue; fi
  stop_one "$product"   # a dead one's pid file and home go first: every start is a fresh, empty home
  home="$RT_ROOT/$product"
  mkdir -p "$home" && chmod 700 "$home"
  # mk-home.sh needs a modern python3 (this box's /usr/bin/python3 is 3.5): the runtime venv's comes first.
  if ! PATH="$VENV/bin:$PATH" \
       SHINRAI_RUNTIME_BIND_HOST=127.0.0.1 \
       SHINRAI_MOAT_UNSIGNED_INTENT=1 \
       SHINRAI_SESSIONDB_EPHEMERAL=1 \
       SHINRAI_CORE_INTERNAL_URL="$CORE_READ_URL" \
       bash "$AGENTS/runtime/mk-home.sh" "$home" "$product" "$GENIUS_URL" "$port" shinrai-genius \
         3<<<"$key" 4<<<"" 5<<<"$RT_SERVICE_KEY" >/dev/null 2>"$RT_ROOT/$product.mk-home.err"; then
    echo "  [FAIL] hermes-$product — mk-home: $(tail -n 3 "$RT_ROOT/$product.mk-home.err")" >&2; rc=1; continue
  fi
  rm -f -- "$RT_ROOT/$product.mk-home.err"
  # Detached from this ssh session's stdin/stdout, so the session can end; its own process group, so stop can find it.
  # TMPDIR in the RAM home too: a temporary file (a page image for vision) never touches the disk either.
  mkdir -p "$home/tmp" && chmod 700 "$home/tmp"
  # The zone the read tools write times in (shinrai_read/tools/_time.py): Core's SHINRAI_DEFAULT_TZ when the bring-up
  # passes one (a zone name, nothing else), otherwise the tools use this machine's — the gateway's rule.
  tz=""; if [[ "${RT_TIME_ZONE:-}" =~ ^[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}$ ]]; then tz="$RT_TIME_ZONE"; fi
  ( setsid nohup env PATH="$VENV/bin:$PATH" HERMES_HOME="$home" TMPDIR="$home/tmp" SHINRAI_TIME_ZONE="$tz" bash "$AGENTS/runtime/run-api-server.sh" "$home" \
      </dev/null >"$RT_ROOT/$product.log" 2>&1 & echo $! >"$RT_ROOT/$product.pid" )
  for _ in $(seq 1 60); do up "$port" && break; sleep 1; done
  if up "$port"; then echo "  [ok] hermes-$product :$port (home in RAM: $home)"
  else echo "  [FAIL] hermes-$product :$port — $(tail -n 5 "$RT_ROOT/$product.log" 2>/dev/null)" >&2; rc=1; fi
done
exit $rc
