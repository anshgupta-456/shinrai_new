#!/usr/bin/env bash
# ws-qwopus-fastlane.sh — ensure the Qwopus 4B fast-lane runs CO-RESIDENT on the GPU.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The fast lane (NO-TIERS reversal, AGENTS.md §4): a small, fast model that serves
#   • web_research synthesis in THINKING mode (deep grounding, no hallucination), and
#   • BE utility calls (triage · rolling summaries · follow-up suggestions) thinking-OFF.
# Runs alongside the genius (does NOT replace it; genius stays the brain). Reachable
# as http://127.0.0.1:8004/v1 (host/runtime) and http://llm-qwopus:8080/v1 (containers
# on llm-stack-net — the core-be path).
#
# Context is 64k so a long THINKING budget is never truncated mid-reasoning (truncation
# is what produces half-baked answers). KV is quantized (q8_0/q4_0) to keep it ~5-6GB
# co-resident with the genius (measured 21GB free at 16k → 64k adds ~1.5GB).
#
# Idempotent: re-run after a context/config change; safe to call from ws-product-deploy.
set -euo pipefail

NAME="${QWOPUS_CONTAINER:-llm-qwopus}"
IMAGE="${QWOPUS_IMAGE:-ghcr.io/ggml-org/llama.cpp@sha256:1c4ff61ab157cdaee20dcae39860394384e5e9703c8848a33d2e40d68b6df0fa}"
MODEL="${QWOPUS_MODEL:-/models/qwopus/Qwopus-Q6_K.gguf}"
PORT="${QWOPUS_PORT:-8004}"
# GENIUS-MODE defaults (Qwopus is now the product genius — founder switch 2026-06-14).
# 🔑 KV is f16 (NOT quantized): quantized KV (q8_0/q4_0) + flash-attn made PREFILL of the
# large agentic prompt catastrophically slow (~122 tok/s → ~100s); f16 prefills 16k tokens
# in ~1.9s (8780 tok/s). 128k ctx (512k spilled KV → 0.7 tok/s). np 2 = concurrent turns.
CTX="${QWOPUS_CTX:-131072}"
NP="${QWOPUS_NP:-2}"
KV_K="${QWOPUS_KV_K:-f16}"
KV_V="${QWOPUS_KV_V:-f16}"
MODELS_DIR="${QWOPUS_MODELS_DIR:-/mnt/d/models}"
RBUDGET="${QWOPUS_REASONING_BUDGET:--1}"   # token budget when thinking IS on (-1 unrestricted)
# Server-default chat-template kwargs. Genius-mode defaults {"enable_thinking":false} so the
# agentic turn (no per-request flag) runs thinking-OFF = FAST (unbounded thinking over-reasons
# the agentic prompt 60-80s); web_research overrides enable_thinking:true per request for deep synth.
TEMPLATE_KWARGS="${QWOPUS_CHAT_TEMPLATE_KWARGS:-{\"enable_thinking\":false}}"
# Vision: load the mmproj so the model can READ doc images/scans (genius-mode). Set
# QWOPUS_MMPROJ="" to run text-only. Bbox coords from a VLM still fail the TRUST bar —
# deterministic extractors own coordinates; this is for doc-understanding/grounding only.
MMPROJ="${QWOPUS_MMPROJ:-/models/qwopus/mmproj-F32.gguf}"
# Optional extra DNS alias on llm-stack-net. The `dev` co-resident mode (ws-llm-switch.sh dev)
# runs a SECOND qwopus in the GENIUS slot and sets QWOPUS_NET_ALIAS=llm-genius so the BE's
# `http://llm-genius:8080` (service-name path) transparently lands on the 4B while the 26B is off.
NET_ALIAS="${QWOPUS_NET_ALIAS:-}"

log() { printf '[ws-qwopus] %s\n' "$*"; }
die() { printf '[ws-qwopus] ERROR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || die "docker missing"
docker network inspect llm-stack-net >/dev/null 2>&1 || die "llm-stack-net missing — run ws-bootstrap/llm-stack first"

# Already healthy on the desired context? Leave it (idempotent no-op).
# Already RUNNING with the desired context + healthy? Leave it (idempotent no-op).
if docker ps --format '{{.Names}}' | grep -qx "$NAME"; then
  cur_ctx="$(docker inspect "$NAME" --format '{{join .Args " "}}' 2>/dev/null | grep -oE -- '-c [0-9]+' | awk '{print $2}' || true)"
  if [[ "$cur_ctx" == "$CTX" ]] && curl -fsS "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    log "already running with -c $CTX and healthy on :$PORT — nothing to do"
    exit 0
  fi
  log "reconfiguring (-c $cur_ctx → $CTX)…"
fi
# Always clear ANY existing container of this name — INCLUDING a stopped/exited/crash-
# looping one that `docker ps` (running-only) misses, which would collide on `docker run`.
docker rm -f "$NAME" >/dev/null 2>&1 || true

# Baseline: is the genius healthy BEFORE we launch? (so a post-launch regression is
# unambiguously attributable to the qwopus launch / VRAM pressure).
genius_before=down; curl -fsS "http://127.0.0.1:8003/v1/models" >/dev/null 2>&1 && genius_before=up
before="$(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null || echo '?')"
log "GPU before: $before — genius=$genius_before — launching $NAME with -c $CTX (KV ${KV_K}/${KV_V})…"

# restart=on-failure:0 → a model-load OOM does NOT self-restart-loop against the genius;
# ws-product-deploy owns respawn. Once healthy we flip it to unless-stopped (below).
mmproj_args=()
if [[ -n "$MMPROJ" ]]; then mmproj_args=(--mmproj "$MMPROJ"); log "vision: loading mmproj $MMPROJ"; fi
tmpl_args=()
if [[ -n "$TEMPLATE_KWARGS" ]]; then tmpl_args=(--chat-template-kwargs "$TEMPLATE_KWARGS"); log "chat-template-kwargs: $TEMPLATE_KWARGS"; fi
alias_args=()
if [[ -n "$NET_ALIAS" ]]; then alias_args=(--network-alias "$NET_ALIAS"); log "extra net-alias: $NET_ALIAS"; fi

docker run -d --name "$NAME" --gpus all \
  --restart on-failure:0 \
  --network llm-stack-net \
  "${alias_args[@]}" \
  -p "127.0.0.1:${PORT}:8080" \
  -v "${MODELS_DIR}:/models:ro" \
  "$IMAGE" \
  -m "$MODEL" \
  "${mmproj_args[@]}" \
  "${tmpl_args[@]}" \
  --alias qwopus-fast \
  -ngl 999 -fa on -c "$CTX" -np "$NP" \
  -ctk "$KV_K" -ctv "$KV_V" \
  --jinja --reasoning-format deepseek --reasoning-budget "$RBUDGET" \
  -t 6 --host 0.0.0.0 --port 8080

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    # Healthy → now make it durable across reboots (it won't crash-loop from here).
    docker update --restart unless-stopped "$NAME" >/dev/null 2>&1 || true
    log "healthy on :$PORT  GPU after: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>/dev/null)"
    if ! curl -fsS "http://127.0.0.1:8003/v1/models" >/dev/null 2>&1; then
      log "WARN: genius :8003 not responding after qwopus launch — check VRAM/contention"
    fi
    exit 0
  fi
  sleep 2
done
# Failure: capture logs, then REMOVE the container so it can't sit there (or restart-loop)
# contending VRAM with the genius. Re-probe the genius on this path too (OOM can take both).
docker logs "$NAME" --tail 30 >&2 || true
docker rm -f "$NAME" >/dev/null 2>&1 || true
if [[ "$genius_before" == up ]] && ! curl -fsS "http://127.0.0.1:8003/v1/models" >/dev/null 2>&1; then
  die "$NAME failed health AND genius :8003 is now DOWN (co-resident OOM — free VRAM / restart genius). PRODUCT OUTAGE."
fi
die "$NAME failed health on :$PORT (likely VRAM — lower QWOPUS_CTX and retry); genius still up"
