#!/usr/bin/env bash
# coder.sh — RUN ON THE MAC. Toggle the WS GPU between SHINRAI (product) and the gemma4-12B coder,
# and drive open-codex (agentic local coding) against the WS model. Producer: SHRISTYVERSE G.K (JAPAN).
#
# The 48GB GPU runs ONE chat model at a time, so the coder and SHINRAI are MUTUALLY EXCLUSIVE:
# turning the coder ON takes the live product DOWN (intended — code with the genius coder, then restore).
# open-codex (Apache-2.0) is the agent because Cursor's agent can't use a local model; this can.
#
#   coder on        WS → coder (SHINRAI DOWN) · open the SSH tunnel · verify the endpoint
#   coder run [...]  ensure on, then run open-codex pointed at the WS 12B (reads/writes files, sandboxed)
#   coder off       close the tunnel · WS → product (SHINRAI restored)
#   coder status    show WS active model · tunnel · endpoint health
#
# Install: `ln -sf "$PWD/ops/coder.sh" ~/.local/bin/coder` (then just `coder on` / `coder run`).
# Speed: ~30 tok/s (KV-quant, the registered config) — set CODER_KV_K=f16 CODER_KV_V=f16 on the WS for ~67.
set -uo pipefail

WS="${SHINRAI_WS_HOST:-shristyverse-win}"
WSL="wsl.exe -d Ubuntu-24.04 -- bash -lc"
SWITCH="/home/dev/projects/shinrai-ws/ops/ws-llm-switch.sh"
LPORT="${CODER_LOCAL_PORT:-8005}"     # Mac-side port open-codex talks to
RPORT="${CODER_WS_PORT:-8003}"        # WS chat slot the coder runs on
ENDPOINT="http://localhost:${LPORT}/v1"
MODEL="${CODER_MODEL:-gemma4-coder}"

ws()         { ssh -o BatchMode=yes -o ConnectTimeout=15 "$WS" "$WSL \"$1\""; }
tunnel_pid() { pgrep -f "ssh.*-L ${LPORT}:.*:${RPORT} ${WS}" | head -1; }
endpoint_up(){ curl -fsS "${ENDPOINT}/models" >/dev/null 2>&1; }
# the CODER is reachable (not just any model — guards against the tunnel being up while the WS
# is back in product mode, where :8003 would serve the genius, not the coder).
coder_ready(){ curl -fsS "${ENDPOINT}/models" 2>/dev/null | grep -q "$MODEL"; }

open_tunnel() { # try host-loopback first, then the docker-bridge IP (WSL/socat reachability varies)
  [ -n "$(tunnel_pid)" ] && return 0
  for TARGET in 127.0.0.1 172.17.0.1; do
    ssh -o BatchMode=yes -fN -L "${LPORT}:${TARGET}:${RPORT}" "$WS"; sleep 2
    if endpoint_up; then echo "[coder] tunnel up → ${TARGET}:${RPORT}"; return 0; fi
    kill "$(tunnel_pid)" 2>/dev/null
  done
  echo "[coder] WARN: tunnel opened but endpoint unreachable — check the WS coder (\`coder status\`)"; return 1
}

coder_on() {
  echo "[coder] WS → coder (SHINRAI goes DOWN; one GPU, mutually exclusive)…"
  ws "bash $SWITCH coder" 2>&1 | tail -5
  open_tunnel
  endpoint_up && echo "[coder] READY → $ENDPOINT (model $MODEL). Use: coder run \"refactor X\"" \
              || echo "[coder] endpoint NOT ready — see \`coder status\`"
}

coder_off() {
  [ -n "$(tunnel_pid)" ] && { kill "$(tunnel_pid)" && echo "[coder] tunnel closed"; }
  echo "[coder] restoring SHINRAI (WS → product: genius + qwopus)…"
  ws "bash $SWITCH product" 2>&1 | tail -5
}

coder_run() {
  coder_ready || coder_on
  coder_ready || { echo "[coder] coder not reachable — aborting (try \`coder status\`)"; exit 1; }
  echo "[coder] open-codex → WS $MODEL  (cwd: $PWD)"
  # open-codex's `openai` provider hard-codes api.openai.com; its `ollama` provider reads
  # OLLAMA_BASE_URL (host; it appends /v1) and needs no key — so we point ollama at the tunnel.
  OLLAMA_BASE_URL="http://localhost:${LPORT}" \
    open-codex --provider ollama --model "$MODEL" "$@"
}

coder_status() {
  echo "WS active model : $(ws 'cat ~/.shinrai/active-llm 2>/dev/null' 2>/dev/null || echo '?')"
  echo "tunnel          : $([ -n "$(tunnel_pid)" ] && echo "up (localhost:${LPORT} → ${RPORT})" || echo down)"
  echo "endpoint        : $(curl -fsS -o /dev/null -w '%{http_code}' "${ENDPOINT}/models" 2>/dev/null || echo unreachable) ($ENDPOINT)"
}

case "${1:-status}" in
  on)     coder_on ;;
  off)    coder_off ;;
  run)    shift; coder_run "$@" ;;
  status) coder_status ;;
  *) echo "usage: coder {on|off|run [open-codex args]|status}"; exit 1 ;;
esac
