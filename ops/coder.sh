#!/usr/bin/env bash
# coder.sh — RUN ON THE MAC. Drive open-codex (agentic local coding) against the WS gemma4-12B coder,
# switching the WS GPU into the right mode first. Producer: SHRISTYVERSE G.K (JAPAN).
#
# TWO ways to run the coder (both free, fully local, no API key — open-codex's ollama provider talks
# to the WS model over an SSH tunnel):
#
#   coder dev        CO-RESIDENT — the 26B genius goes OFF and SHINRAI keeps running on the qwopus 4B
#                    (degraded JA-depth, still live), freeing GPU for the 12B coder on :8005.
#                    → you can code AND the demo stays up. The friendly default.
#   coder on         SOLO — SHINRAI goes fully DOWN, the whole 48GB card serves the 12B coder on :8003.
#                    → use when nobody needs the live product and you want max headroom.
#   coder run [...]   ensure a coder is up (re-uses dev/solo if already running, else brings up `dev`),
#                    then run open-codex pointed at the WS 12B in the current repo (reads/writes files).
#   coder off        close the tunnel · WS → product (full 26B genius + qwopus restored).
#   coder status     WS active mode · tunnel · endpoint health.
#
# Install: `ln -sf "$PWD/ops/coder.sh" ~/.local/bin/coder` (then just `coder dev` / `coder run`).
# Speed: ~30 tok/s (KV-quant, the registered config) — set CODER_KV_K=f16 CODER_KV_V=f16 on the WS for ~67.
set -uo pipefail

WS="${SHINRAI_WS_HOST:-shristyverse-win}"
WSL="wsl.exe -d Ubuntu-24.04 -- bash -lc"
SWITCH="/home/dev/projects/shinrai-ws/ops/ws-llm-switch.sh"
LPORT="${CODER_LOCAL_PORT:-8005}"          # Mac-side port open-codex talks to (constant)
RPORT="${CODER_WS_PORT:-8003}"             # WS chat slot the coder runs on (resolved per mode below)
MODEL="${CODER_MODEL:-gemma4-coder}"
ENDPOINT="http://localhost:${LPORT}/v1"
# SOLO mode = the whole 48GB card → run the coder at MAX: full 131K context + f16 KV (fastest
# decode, ~2× quantized) + unlimited thinking (the switch already passes --reasoning-budget -1).
# Override any of these via env if a run needs to be leaner.
SOLO_CTX="${CODER_CTX:-131072}"
SOLO_KV_K="${CODER_KV_K:-f16}"
SOLO_KV_V="${CODER_KV_V:-f16}"

ws()         { ssh -o BatchMode=yes -o ConnectTimeout=15 "$WS" "$WSL \"$1\""; }
# NB: `~` does NOT expand to /home/dev in the ssh→wsl→bash-lc context (the WSL default user
# isn't `dev`) — always use the absolute path for files under the dev home.
ACTIVE_FILE="${CODER_WS_ACTIVE_FILE:-/home/dev/.shinrai/active-llm}"
ws_active()  { ws "cat $ACTIVE_FILE 2>/dev/null" 2>/dev/null | tr -d '[:space:]'; }
any_tunnel() { pgrep -f "ssh.*-L ${LPORT}:" | head -1; }                       # any forward on our Mac port
endpoint_up(){ curl -fsS "${ENDPOINT}/models" >/dev/null 2>&1; }
# the CODER is reachable (not just any model — guards against the tunnel being up while the WS is
# back in product mode, where :8003 would serve the genius/4B, not the coder).
coder_ready(){ curl -fsS "${ENDPOINT}/models" 2>/dev/null | grep -q "$MODEL"; }
close_tunnel(){ local p; p="$(any_tunnel)"; [ -n "$p" ] && { kill "$p" 2>/dev/null && echo "[coder] tunnel closed"; }; return 0; }

open_tunnel() { # forward LPORT → WS :$RPORT (kill any stale forward on LPORT first — RPORT may have changed)
  coder_ready && return 0
  close_tunnel
  for TARGET in 127.0.0.1 172.17.0.1; do   # host-loopback first, then the docker-bridge IP
    ssh -o BatchMode=yes -fN -L "${LPORT}:${TARGET}:${RPORT}" "$WS"; sleep 2
    if coder_ready; then echo "[coder] tunnel up → ${TARGET}:${RPORT}"; return 0; fi
    close_tunnel
  done
  echo "[coder] WARN: tunnel up but coder not reachable on :$RPORT — check the WS (\`coder status\`)"; return 1
}

coder_dev() {  # co-resident: 26B off, SHINRAI on the 4B, 12B coder on :8005
  RPORT=8005
  echo "[coder] WS → dev co-resident (26B OFF · SHINRAI stays UP on the 4B · 12B coder on :$RPORT)…"
  ws "bash $SWITCH dev" 2>&1 | tail -8
  open_tunnel
  coder_ready && echo "[coder] READY → $ENDPOINT (model $MODEL) · SHINRAI still live. Use: coder run \"…\"" \
              || echo "[coder] coder NOT ready — see \`coder status\`"
}

coder_on() {   # solo: SHINRAI down, full GPU to the coder on :8003 — MAX ctx + f16 KV + unlimited thinking
  RPORT=8003
  echo "[coder] WS -> coder SOLO MAX (SHINRAI DOWN; full GPU; ctx ${SOLO_CTX}; KV ${SOLO_KV_K}/${SOLO_KV_V}; thinking unlimited) on :${RPORT}"
  ws "CODER_CTX=$SOLO_CTX CODER_KV_K=$SOLO_KV_K CODER_KV_V=$SOLO_KV_V bash $SWITCH coder" 2>&1 | tail -10
  open_tunnel
  coder_ready && echo "[coder] READY → $ENDPOINT (model $MODEL). Use: coder run \"…\"" \
              || echo "[coder] coder NOT ready — see \`coder status\`"
}

coder_off() {
  close_tunnel
  echo "[coder] restoring SHINRAI (WS → product: 26B genius + qwopus)…"
  ws "bash $SWITCH product" 2>&1 | tail -6
}

# re-use a coder that's already running (dev:8005 / solo:8003) by reading the WS mode; return 1 if none.
resolve_running() {
  case "$(ws_active)" in
    dev)   RPORT=8005 ;;
    coder) RPORT=8003 ;;
    *) return 1 ;;
  esac
  open_tunnel
}

coder_run() {
  resolve_running || coder_dev          # default to dev (keeps SHINRAI up) when nothing is running
  coder_ready || { echo "[coder] coder not reachable — aborting (try \`coder status\`)"; exit 1; }
  echo "[coder] open-codex → WS $MODEL  (cwd: $PWD)"
  # open-codex's `openai` provider hard-codes api.openai.com; its `ollama` provider reads
  # OLLAMA_BASE_URL (host; it appends /v1) and needs no key — so we point ollama at the tunnel.
  OLLAMA_BASE_URL="http://localhost:${LPORT}" \
    open-codex --provider ollama --model "$MODEL" "$@"
}

coder_status() {
  local m; m="$(ws_active)"
  case "$m" in dev) RPORT=8005 ;; coder) RPORT=8003 ;; esac
  echo "WS active mode  : ${m:-?}  $( [ "$m" = dev ] && echo '(SHINRAI live on the 4B + coder co-resident)' || { [ "$m" = coder ] && echo '(SHINRAI DOWN — coder solo)' || echo '(no coder running)'; } )"
  echo "tunnel          : $([ -n "$(any_tunnel)" ] && echo "up (localhost:${LPORT} → WS:${RPORT})" || echo down)"
  echo "endpoint        : $(curl -fsS -o /dev/null -w '%{http_code}' "${ENDPOINT}/models" 2>/dev/null || echo unreachable) ($ENDPOINT)  coder-ready=$(coder_ready && echo yes || echo no)"
}

case "${1:-status}" in
  dev)    coder_dev ;;
  on)     coder_on ;;
  off)    coder_off ;;
  run)    shift; coder_run "$@" ;;
  status) coder_status ;;
  *) echo "usage: coder {dev|on|off|run [open-codex args]|status}"; exit 1 ;;
esac
