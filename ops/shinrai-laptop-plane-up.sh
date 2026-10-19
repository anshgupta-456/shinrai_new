#!/usr/bin/env bash
# shinrai-laptop-plane-up.sh — ONE command: the GPU box, the tunnel, every sidecar, the
# hermes runtimes, Core, the Factory docker stack and the FE — cold to warm, then a
# wiring check that proves every port the product points at actually answers.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WHY THIS EXISTS. The documented topology is three steps: STEP 1 starts the AI plane
# on the H200, STEP 2 tunnels to it, STEP 3 runs Core+FE here. The H200 account has
# EXPIRED, so STEP 1 has no host. This script is STEP 1+2+3 for the laptop against a
# reachable GPU box: the heavy models stay remote, every CPU sidecar runs locally, and
# Core sees the same loopback ports it always did (:8910 genius · :8220 embed ·
# :8221 rerank · :8829 ocr), so projects/shinrai/BE/.env needs no per-host rewriting.
#
# THE PROBLEM IT CLOSES (2026-09-11). A tunnel with nothing behind some of its ports,
# a container pointed at a Spark gateway (:8083 / :8900) and an Unlimited-OCR (:9010)
# this laptop does not run, and a FE started by hand — each looked like "the reader is
# broken" from the operator's chair. So: the box is brought up FIRST (and warmed), the
# tunnel only forwards ports that answer, the docker stack is (re)created from the
# committed env, and the run ends by asking the Factory container itself whether it
# can reach ingest, OCR and the VLM. A port nothing serves is a FAIL line, not a
# silence.
#
# Usage (Git Bash, repo root):
#   SHINRAI_MODEL_HOST=user@host bash ops/shinrai-laptop-plane-up.sh      # everything
#   bash ops/shinrai-laptop-plane-up.sh --status
#   bash ops/shinrai-laptop-plane-up.sh --stop                            # everything, docker + FE too
#   bash ops/shinrai-laptop-plane-up.sh --no-remote   # do not touch the box (already up / not ours)
#   bash ops/shinrai-laptop-plane-up.sh --rebuild     # rebuild the Factory image from the working tree
#   bash ops/shinrai-laptop-plane-up.sh --no-docker --no-fe
#
# IDEMPOTENT: a port that already answers is left alone.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# projects/shinrai's native deps (better-sqlite3) are built for the Node pinned in its .nvmrc.
# nvm's "active" version drifts independently (a reboot, a global nvm default bump) and does NOT
# follow .nvmrc automatically — when it drifts, EVERY DB call (including login) throws
# ERR_DLOPEN_FAILED -> internal_error, with no symptom that looks like a Node version problem.
# MEASURED 2026-10-03: active was v24.21.0 against a better-sqlite3 built for v22 (NODE_MODULE_VERSION
# 137 vs 127) — Core BE started and answered /health fine, only DB-touching routes failed.
if command -v nvm >/dev/null 2>&1 && [[ -f "$ROOT/projects/shinrai/.nvmrc" ]]; then
  PINNED_NODE="$(tr -d '\r\n' < "$ROOT/projects/shinrai/.nvmrc")"
  if nvm use "$PINNED_NODE" >/dev/null 2>&1; then
    echo "  [nvm] using $(node --version 2>/dev/null) (pinned by projects/shinrai/.nvmrc)"
  else
    echo "  [nvm] WARN: could not switch to Node $PINNED_NODE — if core-be starts but every DB call" >&2
    echo "        500s with internal_error, this is why: nvm install $PINNED_NODE && nvm use $PINNED_NODE," >&2
    echo "        then: cd projects/shinrai && npm rebuild better-sqlite3" >&2
  fi
fi

LOGS="${SHINRAI_LAPTOP_LOGS:-$HOME/.shinrai/logs}"
PIDS="${SHINRAI_LAPTOP_PIDS:-$HOME/.shinrai/pids}"
ASR_MODELS="${SHINRAI_ASR_MODELS:-$HOME/.shinrai/models/asr}"
COMPOSE=(docker compose -p shinrai-factory-cad --project-directory "$ROOT/deploy/product"
         -f "$ROOT/deploy/product/docker-compose.factory-cad.yml")
mkdir -p "$LOGS" "$PIDS"

MODE=up; REMOTE=1; DOCKER=1; FE=1; REBUILD=0
for a in "$@"; do
  case "$a" in
    --status) MODE=status ;;
    --stop) MODE=stop ;;
    --no-remote) REMOTE=0 ;;
    --no-docker) DOCKER=0 ;;
    --no-fe) FE=0 ;;
    --rebuild) REBUILD=1 ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
  esac
done

# ---- helpers ---------------------------------------------------------------------

# 8 s, not 3: the Factory API's /health walks every job record and probes the genius,
# and under a running job it took longer than 3 s and read as DOWN while it was fine.
healthy() { curl -sf --max-time 8 "http://127.0.0.1:$1${2:-/health}" >/dev/null 2>&1; }
# The FE has no /health; a TCP listener is the honest check there.
listening() { netstat -an 2>/dev/null | awk -v p=":$1" '$2 ~ p"$" && $4=="LISTENING" {found=1} END {exit !found}'; }

# python for a project venv (Windows Scripts/ layout first, then POSIX)
venv_py() {
  local d="$1"
  if [[ -x "$d/.venv/Scripts/python.exe" ]]; then echo "$d/.venv/Scripts/python.exe"
  elif [[ -x "$d/.venv/bin/python" ]]; then echo "$d/.venv/bin/python"
  else return 1; fi
}

# start_svc NAME PORT WORKDIR -- cmd...
start_svc() {
  local name="$1" port="$2" wd="$3"; shift 3; [[ "${1:-}" == "--" ]] && shift
  if healthy "$port"; then echo "  [skip] $name already healthy :$port"; return 0; fi
  echo "  [start] $name :$port"
  ( cd "$wd" && nohup "$@" >>"$LOGS/$name.log" 2>&1 & echo $! >"$PIDS/$name.pid" )
  for _ in $(seq 1 40); do
    healthy "$port" && { echo "  [ok] $name :$port"; return 0; }
    sleep 2
  done
  echo "  [FAIL] $name :$port — see $LOGS/$name.log" >&2
  tail -n 12 "$LOGS/$name.log" >&2 2>/dev/null
  return 1
}

stop_port() {
  local name="$1" port="$2"
  local pid
  # Git Bash: netstat is the portable way to find a Windows listener.
  pid="$(netstat -ano 2>/dev/null | awk -v p=":$port" '$2 ~ p"$" && $4=="LISTENING" {print $5; exit}')"
  if [[ -n "${pid:-}" ]]; then
    powershell.exe -NoProfile -Command "Stop-Process -Id $pid -Force" >/dev/null 2>&1 \
      || kill "$pid" 2>/dev/null
    echo "  [stopped] $name :$port (pid $pid)"
  else
    echo "  [--] $name :$port not listening"
  fi
}

# ---- the plane -------------------------------------------------------------------
# port  name        role            health path
PLANE="
8910 genius      remote-tunnel   /v1/models
8220 embed       remote-tunnel   /health
8221 rerank      remote-tunnel   /health
8829 ocr         remote-tunnel   /health
8004 fast        remote-tunnel   /v1/models
8210 gbrain      local           /health
8209 ingest      local           /health
8211 asr         local           /health
8801 hermes-corp local           /health
8802 hermes-edu  local           /health
8805 hermes-fact local           /health
8420 factory     docker          /health
8421 fct-render  docker          /health
8422 fct-compile docker          /health
3001 core-be     local           /health
3137 core-fe     local           tcp
"
# geniuscpu :8003 is intentionally NOT in PLANE: it's opt-in on the box (--with-genius-cpu,
# see shinrai-box-plane-up.sh) and would wrongly flag a routine bring-up "incomplete" just
# for being off by default. The tunnel still forwards it when it exists; check it
# explicitly: curl 127.0.0.1:8003/v1/models

status_table() {
  echo
  printf '  %-6s %-12s %-14s %s\n' PORT NAME ROLE STATE
  printf '  %-6s %-12s %-14s %s\n' ------ ------------ -------------- -----
  local bad=0
  while read -r port name role path; do
    [[ -z "${port:-}" ]] && continue
    if [[ "$path" == tcp ]]; then listening "$port" && st=UP || { st=DOWN; bad=1; }
    else healthy "$port" "$path" && st=UP || { st=DOWN; bad=1; }; fi
    printf '  %-6s %-12s %-14s %s\n' "$port" "$name" "$role" "$st"
  done <<<"$(echo "$PLANE" | sed '/^\s*$/d')"
  echo
  return $bad
}

# The wiring check: the Factory CONTAINER must reach what its env points at. A port
# nothing serves is reported here by name, from where the product actually calls it.
wiring_check() {
  echo "== wiring (asked from inside shinrai-factory) =="
  # -i: without it docker exec does not read the heredoc and the check silently prints nothing.
  docker exec -i shinrai-factory python3 - <<'PY' 2>&1 | sed 's/^/  /'
import os, sys, urllib.request
bad = []
def probe(name, url):
    try:
        code = urllib.request.urlopen(url, timeout=5).status
        print(f"[ok]   {name:<22} {url} -> {code}")
    except Exception as exc:
        bad.append(name); print(f"[FAIL] {name:<22} {url} -> {type(exc).__name__}: {str(exc)[:60]}")
env = os.environ
probe("FACTORY_INGEST_URL", env.get("FACTORY_INGEST_URL", "").rstrip("/") + "/health")
if env.get("FACTORY_DIRECT_OCR_URL"):
    base = env["FACTORY_DIRECT_OCR_URL"].rstrip("/").removesuffix("/ocr")
    probe("FACTORY_DIRECT_OCR_URL", base + "/health")
else:
    print("[warn] FACTORY_DIRECT_OCR_URL unset — the direct OCR rescue lane and the reading-plane probe are off")
for k in ("FACTORY_QWEN9B_VL_URL", "SHINRAI_FACTORY_VISION_URL", "FACTORY_QA_URL", "FACTORY_DESIGNER_URL", "FACTORY_CONDUCTOR_URL"):
    if env.get(k): probe(k, env[k].rstrip("/") + "/models")
for k in ("FACTORY_SPARK_URL", "SHINRAI_SPARK_URL"):
    if env.get(k): bad.append(k); print(f"[FAIL] {k:<22} = {env[k]!r} — no Spark gateway runs on this plane; must be empty")
u = env.get("FACTORY_UNLIMITED_OCR_URL", "")
print(f"[info] FACTORY_UNLIMITED_OCR_URL = {u!r} (timeout {env.get('FACTORY_UNLIMITED_OCR_TIMEOUT','?')}s) — off is a closed port with a short timeout")
sys.exit(1 if bad else 0)
PY
}

if [[ "$MODE" == status ]]; then status_table; rc=$?; [[ "$DOCKER" == 1 ]] && wiring_check; exit $rc; fi

if [[ "$MODE" == stop ]]; then
  echo "== stopping the laptop plane (everything) =="
  for spec in "core-fe 3137" "core-be 3001" "hermes-corp 8801" "hermes-edu 8802" "hermes-fact 8805" \
              "asr 8211" "ocr 8829" "ingest 8209" "gbrain 8210" "tunnel 8910"; do
    stop_port ${spec}
  done
  [[ -f "$PIDS/tunnel.pid" ]] && { kill "$(cat "$PIDS/tunnel.pid")" 2>/dev/null; rm -f "$PIDS/tunnel.pid"; }
  "${COMPOSE[@]}" stop >/dev/null 2>&1 && echo "  [stopped] factory docker stack"
  echo "(the GPU box is left running — stop it with ops/shinrai-box-plane-up.sh --stop over ssh)"
  exit 0
fi

echo "======== SHINRAI laptop plane ========"

# 0. the GPU box itself, cold -> warm ---------------------------------------------------
if [[ "$REMOTE" == 1 ]]; then
  : "${SHINRAI_MODEL_HOST:?set SHINRAI_MODEL_HOST=user@host (the GPU box), or pass --no-remote}"
  echo "  [box] $SHINRAI_MODEL_HOST: bringing the model plane up and warming it"
  # pipefail OFF for this one pipeline on purpose: the box prints SHINRAI_BOX_PLANE_UP_DONE and
  # then the ssh session is often reset ("Connection reset by peer") as it tears down — a real,
  # successful run then reports [FAIL] under pipefail because ssh's own exit code (non-zero from
  # the reset) outranks grep's (0, it found the marker). MEASURED 2026-10-03: box genuinely up
  # (vlm/embed/rerank/ocr all healthy, confirmed independently) while this reported [FAIL]. Only
  # grep's verdict — did the DONE marker appear — decides this step; a dirty disconnect after a
  # clean finish is not a failure.
  set +o pipefail
  ssh -o BatchMode=yes -o ConnectTimeout=10 ${SHINRAI_SSH_OPTS:-} "$SHINRAI_MODEL_HOST" \
      'bash -s -- --warm' <"$ROOT/ops/shinrai-box-plane-up.sh" 2>&1 | sed 's/^/    /' | tee "$LOGS/box-plane.log" \
      | grep -q SHINRAI_BOX_PLANE_UP_DONE
  box_ok=$?
  set -o pipefail
  if [[ $box_ok -eq 0 ]]; then
    echo "  [ok] box plane up"
  else
    echo "  [FAIL] box plane — see $LOGS/box-plane.log (the tunnel below will forward to whatever answers)" >&2
  fi
fi

# 1. the tunnel to the GPU box ------------------------------------------------------
# A LIVE TUNNEL LOOP IS LEFT TO HEAL ITSELF. Killing it on a failed health check -- a VPN
# blip is enough -- kills the loop but not the ssh it started, which keeps the four ports;
# the replacement loop then fails `bind: Address already in use` every few seconds until
# that orphan dies, and nothing heals when it does. MEASURED 2026-09-25 with FortiClient
# dropping the session every 1-5 minutes: the loop reconnects within ~30 s of the VPN.
tunnel_loop_alive() {
  [[ -f "$PIDS/tunnel.pid" ]] || return 1
  local pid cmd
  pid="$(cat "$PIDS/tunnel.pid")"
  kill -0 "$pid" 2>/dev/null || return 1
  # A live pid proves nothing: this file outlives a reboot and Windows reuses pids, so after a restart the
  # number can name an unrelated process. We would then "wait for the loop" forever and never start one.
  # Only a process whose command line is our tunnel.sh is the loop. (No pipeline: under pipefail grep -q's
  # early exit can hand tr a SIGPIPE and turn a match into a failure.)
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null)"
  [[ "$cmd" == *tunnel.sh* ]]
}
# An ssh still holding a forwarded port with no loop behind it is an orphan from a killed
# loop; a new loop cannot bind until it is gone.
free_tunnel_ports() {
  netstat -ano 2>/dev/null | tr -d '\r' \
    | awk '/127\.0\.0\.1:(8910|8220|8221|8829|8004|8003) .*LISTENING/ {print $NF}' | sort -u |
  while read -r pid; do
    if tasklist //FI "PID eq $pid" //NH 2>/dev/null | grep -qi '^ssh'; then
      taskkill //F //PID "$pid" >/dev/null 2>&1 && echo "  [clear] orphaned tunnel ssh (pid $pid)"
    fi
  done
}
if healthy 8910 /v1/models && healthy 8220 && healthy 8221 && healthy 8829; then
  echo "  [skip] model tunnel already up (:8910 :8220 :8221 :8829)"
elif tunnel_loop_alive; then
  echo "  [wait] tunnel loop already running (pid $(cat "$PIDS/tunnel.pid")); it reconnects by itself"
  for _ in $(seq 1 30); do healthy 8910 /v1/models && break; sleep 2; done
  healthy 8910 /v1/models && echo "  [ok] tunnel :8910 :8220 :8221 :8829" \
    || echo "  [FAIL] tunnel not answering yet (VPN down?) — it keeps retrying; see $LOGS/tunnel.log" >&2
else
  : "${SHINRAI_MODEL_HOST:?set SHINRAI_MODEL_HOST=user@host (the GPU box)}"
  rm -f "$PIDS/tunnel.pid"
  free_tunnel_ports
  echo "  [start] self-healing model tunnel -> $SHINRAI_MODEL_HOST"
  cat >"$PIDS/tunnel.sh" <<'TEOF'
#!/usr/bin/env bash
# Reconnecting forward. A bare `ssh -L` dies on "connection reset by peer" and takes
# the genius, embed, rerank and OCR lanes with it — silently, because Core only sees a
# refused connection. Restarting is the difference between a blip and an outage.
# Every forwarded port has a server behind it on the box (ops/shinrai-box-plane-up.sh);
# a port nothing serves is not forwarded, so a refused connection here means "down".
#
# THE BOX'S OCR BEATS THE HOST FALLBACK. When the box is unreachable at start-up, the
# plane starts the Windows host PaddleOCR on 127.0.0.1:8829 as a last resort. When the
# box comes back (VPN up), that fallback still holds 127.0.0.1:8829: ssh binds ::1 only
# -- and ExitOnForwardFailure does not fire, because one of the two binds worked -- so
# OCR requests split between the GPU box and a CPU server that takes minutes a page.
# MEASURED 2026-09-25: a 4-page PDF lost 3 pages to "error sending request" and came
# back `source_pages_unread` + `no_entities`, no model at all. So, whenever the box
# answers, the fallback is stopped BY PORT (the pid file names a launcher whose child
# is the real server) before the forward is opened.
free_ocr_port_for_the_box() {
  netstat -ano 2>/dev/null | tr -d '\r' | awk '/127\.0\.0\.1:8829 .*LISTENING/ {print $NF}' | sort -u |
  while read -r pid; do
    if tasklist //FI "PID eq $pid" //NH 2>/dev/null | grep -qi python; then
      taskkill //F //T //PID "$pid" >/dev/null 2>&1 \
        && echo "[tunnel] stopped the host OCR fallback (pid $pid): the box is back" >&2
    fi
  done
}
while true; do
  if ssh -o BatchMode=yes -o ConnectTimeout=5 ${SHINRAI_SSH_OPTS:-} "$SHINRAI_MODEL_HOST" true 2>/dev/null; then
    free_ocr_port_for_the_box
  fi
  ssh -o BatchMode=yes -o ExitOnForwardFailure=yes ${SHINRAI_SSH_OPTS:-} \
      -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o TCPKeepAlive=yes -N \
      -L 8910:127.0.0.1:8009 -L 8220:127.0.0.1:8220 -L 8221:127.0.0.1:8221 -L 8829:127.0.0.1:8829 \
      -L 8004:127.0.0.1:8004 -L 8003:127.0.0.1:8003 -L 8219:127.0.0.1:8209 \
      "$SHINRAI_MODEL_HOST"
  echo "[tunnel] dropped $(date -u +%H:%M:%S), reconnecting in 3s" >&2
  sleep 3
done
TEOF
  ( SHINRAI_MODEL_HOST="$SHINRAI_MODEL_HOST" SHINRAI_SSH_OPTS="${SHINRAI_SSH_OPTS:-}" nohup bash "$PIDS/tunnel.sh" \
      >>"$LOGS/tunnel.log" 2>&1 & echo $! >"$PIDS/tunnel.pid" )
  for _ in $(seq 1 20); do healthy 8910 /v1/models && break; sleep 1; done
  healthy 8910 /v1/models && echo "  [ok] tunnel :8910 :8220 :8221 :8829" \
                          || echo "  [FAIL] tunnel — see $LOGS/tunnel.log" >&2
fi

# 2. CPU sidecars -------------------------------------------------------------------
if PY="$(venv_py "$ROOT/projects/shinrai/brain")"; then
  # GBrain talks to the tunnelled bge-m3 / bge-reranker-v2-m3 through the OpenAI-shaped
  # llama.cpp endpoints; `spark` here would point at a gateway this laptop does not run.
  SHINRAI_EMBED_BACKEND=openai SHINRAI_EMBED_URL=http://127.0.0.1:8220 \
  SHINRAI_RERANK_BACKEND=openai SHINRAI_RERANK_URL=http://127.0.0.1:8221 \
  start_svc gbrain 8210 "$ROOT/projects/shinrai/brain" -- \
    "$PY" -m uvicorn shinrai_gbrain.server:app --host 127.0.0.1 --port 8210
else echo "  [skip] gbrain — no venv under projects/shinrai/brain"; fi

if PY="$(venv_py "$ROOT/projects/shinrai/ingest")"; then
  # SHINRAI_OCR_URL is what makes a SCANNED pdf reach PaddleOCR at all. Without it the
  # parser takes the born-digital path, returns almost no text, and reports success —
  # so it must be passed here, not assumed. Note the trailing /ocr: it is the endpoint,
  # not the base (docker-compose.yml sets http://ocr-server:8829/ocr for the same reason).
  # AUTO, not the JA-only default. PaddleOCR-japan TRANSLITERATES Latin text into
  # kana lookalikes at high confidence (`0.608` -> `ō.608`), and a drawing is almost
  # all digits, Ø, R and material codes -- the worst possible page for that engine.
  # The OCR server re-reads a non-Japanese page with the en engine when asked for
  # `auto`, and keeps it only if it covers the page; this lane never asked.
  # Document parsing for Corporate runs ON THE BOX (laptop :8219 is a tunnel to the box ingest :8209; BE/.env SHINRAI_INGEST_URL points
  # there). This local sidecar only serves what still reads :8209 here (the Factory container), so one parse worker is enough for a 7.5 GB laptop.
  SHINRAI_INGEST_PARSE_WORKERS=1 \
  SHINRAI_OCR_LANGUAGE=auto \
  SHINRAI_OCR_URL=http://127.0.0.1:8829/ocr \
  start_svc ingest 8209 "$ROOT/projects/shinrai/ingest" -- \
    "$PY" -m uvicorn shinrai_ingest.server:app --host 127.0.0.1 --port 8209
else echo "  [skip] ingest — no venv under projects/shinrai/ingest"; fi

if PY="$(venv_py "$ROOT/projects/shinrai/ingest/ocr-server")"; then
  # PREFER THE BOX: this only runs when the tunnel did NOT bring :8829 up. The Windows
  # host lane is a last resort — IR_OPTIM=0 avoids the fused_conv2d crash but also
  # removes the optimisation, and one A3 drawing page then takes ~290s, long enough
  # that LiteParse gives up with "error sending request" and the document reports 0
  # chunks. The SAME page on the Linux box with IR optim ON: 3.2s, 58 items (2026-09-10).
  SHINRAI_OCR_IR_OPTIM=0 SHINRAI_OCR_WARMUP=japan \
  start_svc ocr 8829 "$ROOT/projects/shinrai/ingest/ocr-server" -- \
    "$PY" -m uvicorn server:app --host 127.0.0.1 --port 8829
else echo "  [skip] ocr — no venv under ingest/ocr-server"; fi

if PY="$(venv_py "$ROOT/projects/shinrai/asr")"; then
  if [[ -d "$ASR_MODELS/kotoba-whisper-v2.0-faster" ]]; then
    SHINRAI_ASR_MODELS="$ASR_MODELS" SHINRAI_ASR_DEVICE=cpu SHINRAI_ASR_COMPUTE=int8 \
    start_svc asr 8211 "$ROOT/projects/shinrai/asr" -- \
      "$PY" -m uvicorn shinrai_asr.server:app --host 127.0.0.1 --port 8211
  else echo "  [skip] asr — models not staged under $ASR_MODELS"; fi
else echo "  [skip] asr — no venv under projects/shinrai/asr"; fi

# 3. hermes runtimes ----------------------------------------------------------------
# mk-home reuses the key already in BE/.env, so Core never desyncs from the gateway.
TOKEN="$(grep -E '^OPENAI_API_KEY=' "$ROOT/projects/shinrai/BE/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r\n')"
for product in corporate education factory; do
  port=8801; [[ "$product" == education ]] && port=8802
  [[ "$product" == factory ]] && port=8805
  if healthy "$port"; then echo "  [skip] hermes-$product already healthy :$port"; continue; fi
  SHINRAI_SPARK_TOKEN="$TOKEN" bash "$ROOT/ops/laptop-hermes-cutover-up.sh" \
    --product="$product" >>"$LOGS/hermes-$product.log" 2>&1 \
    && echo "  [ok] hermes-$product :$port" \
    || { echo "  [FAIL] hermes-$product — see $LOGS/hermes-$product.log" >&2; }
done

# 4. Core BE ------------------------------------------------------------------------
if ! healthy 3001; then
  echo "  [start] core-be :3001"
  ( cd "$ROOT/projects/shinrai/BE" && nohup npx tsx src/server.ts \
      >>"$LOGS/core-be.log" 2>&1 & echo $! >"$PIDS/core-be.pid" )
  for _ in $(seq 1 45); do healthy 3001 && break; sleep 2; done
  healthy 3001 && echo "  [ok] core-be :3001" || echo "  [FAIL] core-be — see $LOGS/core-be.log" >&2
else
  echo "  [skip] core-be already healthy :3001"
fi

# 5. the FE ---------------------------------------------------------------------------
# BEFORE the Factory docker stack: Docker serves only Factory, and Corporate must not queue behind it. MEASURED
# 2026-10-06 after a reboot with Docker Desktop not running: `up` plus three health waits held the FE back for
# minutes, and a sleeping laptop stretched that past the boot wrapper's attempt timeout.
if [[ "$FE" == 1 ]]; then
  if listening 3137; then echo "  [skip] core-fe already listening :3137"
  else
    fe="$ROOT/projects/shinrai/frontend"
    if [[ -f "$fe/.next/BUILD_ID" ]]; then cmd=(npx next start -p 3137); else cmd=(npx next dev -p 3137); fi
    echo "  [start] core-fe :3137 (${cmd[*]})"
    ( cd "$fe" && nohup "${cmd[@]}" >>"$LOGS/core-fe.log" 2>&1 & echo $! >"$PIDS/core-fe.pid" )
    for _ in $(seq 1 60); do listening 3137 && break; sleep 2; done
    listening 3137 && echo "  [ok] core-fe :3137" || echo "  [FAIL] core-fe — see $LOGS/core-fe.log" >&2
  fi
fi

# 6. the Factory docker stack, from the committed compose + deploy/product/.env ----------
# Ask the engine ONCE, briefly. With the engine down every docker call fails, but `up` plus three health waits took
# minutes to say so (each refused localhost connect costs ~2 s on Windows). An engine that is still STARTING can
# hang `docker info`, hence the timeout.
if [[ "$DOCKER" == 1 ]] && ! timeout 20 docker info >/dev/null 2>&1; then
  echo "  [FAIL] docker engine not reachable — Factory stack skipped. Start Docker Desktop, then: bash $0 --no-remote" >&2
  echo "SHINRAI_DOCKER_ENGINE_DOWN"
elif [[ "$DOCKER" == 1 ]]; then
  if [[ "$REBUILD" == 1 ]]; then
    # The code is BAKED into the image (api/Dockerfile copies kernel/ vision/ api/), so a
    # container recreated from an old image silently runs old code: rebuild first.
    echo "  [build] factory image from the working tree"
    "${COMPOSE[@]}" build factory >>"$LOGS/factory-build.log" 2>&1 \
      && echo "  [ok] image built" || { echo "  [FAIL] image build — see $LOGS/factory-build.log" >&2; }
  fi
  echo "  [up] factory docker stack"
  "${COMPOSE[@]}" up -d >>"$LOGS/factory-compose.log" 2>&1 || echo "  [FAIL] docker compose up — see $LOGS/factory-compose.log" >&2
  for spec in "factory 8420" "fct-render 8421" "fct-compile 8422"; do
    set -- $spec
    ok=0; for _ in $(seq 1 45); do healthy "$2" && { ok=1; break; }; sleep 2; done
    [[ "$ok" == 1 ]] && echo "  [ok] $1 :$2" || echo "  [FAIL] $1 :$2 — docker logs shinrai-$1" >&2
  done
  wiring_check || echo "  [FAIL] the Factory container cannot reach part of its plane — fix deploy/product/.env, then: bash $0 --no-remote" >&2
fi

status_table && echo "SHINRAI_LAPTOP_PLANE_UP_DONE" || { echo "SHINRAI_LAPTOP_PLANE_UP_INCOMPLETE — a DOWN row above is a port the product will call and nothing answers" >&2; exit 1; }
