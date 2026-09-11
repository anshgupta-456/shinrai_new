#!/usr/bin/env bash
# shinrai-box-plane-up.sh — the SHINRAI model plane on the GPU box, one command, idempotent.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WHAT IT STARTS (each skipped when it already answers):
#   :8009  Qwen3.5-9B + mmproj   llama-server, the 3060 (12 GB)  — genius, Factory VLM, QA, designer
#   :8220  bge-m3                llama-server, the 2060 SUPER    — embeddings (OpenAI shape)
#   :8221  bge-reranker-v2-m3    llama-server, the 2060 SUPER    — rerank   (OpenAI shape)
#   :8829  PaddleOCR (japan,en)  uvicorn, CPU                    — the detection OCR every drawing goes through
#   :8209  shinrai_ingest        uvicorn, CPU                    — the box's own ingest (the Phase-0 gate stack uses it)
#
# WHY. These five were started by hand from three different scripts in ~/temp_data and
# one shell history; after a reboot or an OOM the laptop found a tunnel with nothing
# behind some of its ports and reported every drawing as unreadable. One script, one
# health table, and a WARM step so the first real request is not the one that pays the
# cold start (the VLM's first completion loads the vision projector; PaddleOCR's first
# page builds its predictor).
#
# Usage — on the box, or piped from the laptop:
#   bash ops/shinrai-box-plane-up.sh              # start what is down
#   bash ops/shinrai-box-plane-up.sh --warm       # ...and send one real request to each
#   bash ops/shinrai-box-plane-up.sh --status
#   bash ops/shinrai-box-plane-up.sh --stop       # only OUR five; the box is shared
#   ssh user@box 'bash -s -- --warm' < ops/shinrai-box-plane-up.sh
#
# GPU PINNING. CUDA orders devices fastest-first by default, which puts embed+rerank on
# the 3060 beside the VLM and leaves it ~2 GB. PCI_BUS_ID ordering is what makes index
# 0 = the 2060 SUPER and 1 = the 3060, every boot. Override with SHINRAI_VLM_GPU /
# SHINRAI_UTIL_GPU if the cards move.
set -uo pipefail

TD="${SHINRAI_BOX_HOME:-$HOME/temp_data}"
BIN="${SHINRAI_LLAMA_BIN:-$TD/llama.cpp/build/bin}"
LOGS="$TD/logs"; PIDS="$TD/pids"; mkdir -p "$LOGS" "$PIDS"
VLM_MODEL="${SHINRAI_VLM_MODEL:-$TD/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf}"
VLM_MMPROJ="${SHINRAI_VLM_MMPROJ:-$TD/models/qwen35-9b/mmproj-F16.gguf}"
EMBED_MODEL="${SHINRAI_EMBED_MODEL:-$TD/models/bge/bge-m3-FP16.gguf}"
RERANK_MODEL="${SHINRAI_RERANK_MODEL:-$TD/models/bge/bge-reranker-v2-m3-FP16.gguf}"
OCR_DIR="${SHINRAI_OCR_DIR:-$TD/src/projects/shinrai/ingest/ocr-server}"
INGEST_DIR="${SHINRAI_INGEST_DIR:-$TD/src/projects/shinrai/ingest}"
VLM_GPU="${SHINRAI_VLM_GPU:-1}"
UTIL_GPU="${SHINRAI_UTIL_GPU:-0}"
export LD_LIBRARY_PATH="$BIN:$HOME/cuda-12.0/lib64:${LD_LIBRARY_PATH:-}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID

MODE=up; WARM=0
for a in "$@"; do
  case "$a" in
    --status) MODE=status ;;
    --stop) MODE=stop ;;
    --warm) WARM=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
  esac
done

# ---- helpers ---------------------------------------------------------------------

# up PORT [PATH]: the service answers (2xx/3xx) on its health path.
up() { curl -fsS --max-time 3 "http://127.0.0.1:$1${2:-/health}" >/dev/null 2>&1; }

# wait_up NAME PORT PATH TRIES SLEEP
wait_up() {
  local name="$1" port="$2" path="$3" tries="$4" nap="$5" i
  for i in $(seq 1 "$tries"); do
    up "$port" "$path" && { echo "  [ok] $name :$port (${i}x${nap}s)"; return 0; }
    sleep "$nap"
  done
  echo "  [FAIL] $name :$port — see $LOGS/$name.log" >&2
  tail -n 12 "$LOGS/$name.log" >&2 2>/dev/null
  return 1
}

# start NAME PORT PATH TRIES SLEEP WORKDIR -- cmd...   (env is whatever the caller exported)
start() {
  local name="$1" port="$2" path="$3" tries="$4" nap="$5" wd="$6"; shift 6
  [[ "${1:-}" == "--" ]] && shift
  if up "$port" "$path"; then echo "  [skip] $name already up :$port"; return 0; fi
  echo "  [start] $name :$port"
  ( cd "$wd" && nohup "$@" >>"$LOGS/$name.log" 2>&1 & echo $! >"$PIDS/$name.pid" )
  wait_up "$name" "$port" "$path" "$tries" "$nap"
}

# ---- the plane -------------------------------------------------------------------
PLANE="
8009 vlm     /v1/models
8220 embed   /health
8221 rerank  /health
8829 ocr     /health
8209 ingest  /health
"

status_table() {
  echo
  printf '  %-6s %-8s %s\n' PORT NAME STATE
  printf '  %-6s %-8s %s\n' ------ -------- -----
  local bad=0
  while read -r port name path; do
    [[ -z "${port:-}" ]] && continue
    if up "$port" "$path"; then st=UP; else st=DOWN; bad=1; fi
    printf '  %-6s %-8s %s\n' "$port" "$name" "$st"
  done <<<"$(echo "$PLANE" | sed '/^\s*$/d')"
  nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv,noheader 2>/dev/null | sed 's/^/  gpu /'
  echo
  return $bad
}

if [[ "$MODE" == status ]]; then status_table; exit $?; fi

if [[ "$MODE" == stop ]]; then
  echo "== stopping the SHINRAI model plane (only our five; the box is shared) =="
  pkill -f "llama-server.*--port 8009" 2>/dev/null && echo "  [stopped] vlm :8009"
  pkill -f "llama-server.*--port 8220" 2>/dev/null && echo "  [stopped] embed :8220"
  pkill -f "llama-server.*--port 8221" 2>/dev/null && echo "  [stopped] rerank :8221"
  pkill -f "uvicorn server:app --host 0.0.0.0 --port 8829" 2>/dev/null && echo "  [stopped] ocr :8829"
  pkill -f "uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209" 2>/dev/null && echo "  [stopped] ingest :8209"
  exit 0
fi

echo "======== SHINRAI model plane on $(hostname) ========"
for f in "$BIN/llama-server" "$VLM_MODEL" "$VLM_MMPROJ" "$EMBED_MODEL" "$RERANK_MODEL"; do
  [[ -e "$f" ]] || { echo "  [FAIL] missing: $f" >&2; exit 1; }
done

# 1. the VLM on the big card ----------------------------------------------------------
CUDA_VISIBLE_DEVICES="$VLM_GPU" \
start vlm 8009 /v1/models 120 3 "$HOME" -- "$BIN/llama-server" \
  -m "$VLM_MODEL" --mmproj "$VLM_MMPROJ" --alias qwen35-9b-vision \
  --chat-template-kwargs '{"enable_thinking":false}' \
  -ngl 999 -fa on -c 32768 -np 1 --jinja --reasoning-format deepseek --reasoning-budget 0 \
  -t 6 --host 0.0.0.0 --port 8009

# 2. embed + rerank on the small card -------------------------------------------------
CUDA_VISIBLE_DEVICES="$UTIL_GPU" \
start embed 8220 /health 60 2 "$BIN" -- "$BIN/llama-server" \
  -m "$EMBED_MODEL" --host 127.0.0.1 --port 8220 --embedding --pooling cls -c 8192 -ngl 99 -a shinrai-embed
CUDA_VISIBLE_DEVICES="$UTIL_GPU" \
start rerank 8221 /health 60 2 "$BIN" -- "$BIN/llama-server" \
  -m "$RERANK_MODEL" --host 127.0.0.1 --port 8221 --reranking --pooling rank -c 8192 -ngl 99 -a shinrai-rerank

# 3. the OCR, on the CPU ---------------------------------------------------------------
if [[ -x "$OCR_DIR/.venv/bin/python" ]]; then
  SHINRAI_OCR_LANGS=japan,en SHINRAI_OCR_WARMUP=japan SHINRAI_OCR_DET_LIMIT=2880 \
  SHINRAI_OCR_USE_ANGLE_CLS=0 FLAGS_use_mkldnn=0 CUDA_VISIBLE_DEVICES= \
  start ocr 8829 /health 150 2 "$OCR_DIR" -- .venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8829
else echo "  [skip] ocr — no venv under $OCR_DIR" >&2; fi

# 4. the box's own ingest (the Phase-0 gate stack reads through it) --------------------
if [[ -x "$INGEST_DIR/.venv/bin/python" ]]; then
  SHINRAI_OCR_URL=http://127.0.0.1:8829/ocr SHINRAI_OCR_LANGUAGE=auto HF_HUB_OFFLINE=1 \
  start ingest 8209 /health 60 2 "$INGEST_DIR" -- .venv/bin/python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209
else echo "  [skip] ingest — no venv under $INGEST_DIR" >&2; fi

# 5. warm: one real request each, so the first user is not the cold start ---------------
if [[ "$WARM" == 1 ]]; then
  echo "== warm =="
  t() { local s; s=$(date +%s%N); "$@" >/dev/null 2>&1; local rc=$?; printf '%sms rc=%s' "$(( ( $(date +%s%N) - s ) / 1000000 ))" "$rc"; }
  echo "  vlm    $(t curl -fsS --max-time 120 http://127.0.0.1:8009/v1/chat/completions -H 'Content-Type: application/json' \
        -d '{"model":"qwen35-9b-vision","messages":[{"role":"user","content":"ping"}],"max_tokens":4}')"
  echo "  embed  $(t curl -fsS --max-time 60 http://127.0.0.1:8220/v1/embeddings -H 'Content-Type: application/json' \
        -d '{"model":"shinrai-embed","input":"warm"}')"
  echo "  rerank $(t curl -fsS --max-time 60 http://127.0.0.1:8221/v1/rerank -H 'Content-Type: application/json' \
        -d '{"model":"shinrai-rerank","query":"warm","documents":["a","b"]}')"
  if [[ -x "$OCR_DIR/.venv/bin/python" ]]; then
    "$OCR_DIR/.venv/bin/python" - <<'PY' >"$LOGS/warm-ocr.png" 2>/dev/null
import io, sys
from PIL import Image, ImageDraw
im = Image.new("RGB", (320, 120), "white"); d = ImageDraw.Draw(im); d.text((20, 40), "t=3.2 100x50", fill="black")
b = io.BytesIO(); im.save(b, "PNG"); sys.stdout.buffer.write(b.getvalue())
PY
    echo "  ocr    $(t curl -fsS --max-time 300 http://127.0.0.1:8829/ocr -F language=japan -F file=@"$LOGS/warm-ocr.png")"
  fi
fi

status_table
echo "SHINRAI_BOX_PLANE_UP_DONE"
