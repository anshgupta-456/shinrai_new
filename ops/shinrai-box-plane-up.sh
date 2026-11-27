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
#   bash ops/shinrai-box-plane-up.sh --stop       # only OUR services; the box is shared
#   bash ops/shinrai-box-plane-up.sh --with-genius-cpu   # also start the CPU 26B genius —
#                                                   opt-in: 18 of 20 CPU threads, unproven latency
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
# Downloaded 2026-10-03 (see ops/SHINRAI-ONE-COMMAND.md). Both OPTIONAL — a box without these
# files just skips that service, same pattern as ocr/ingest below.
FAST_E4B_MODEL="${SHINRAI_FAST_E4B_MODEL:-$TD/models/gemma-4-E4B-it/gemma-4-E4B-it-Q4_K_M.gguf}"
GENIUS26B_MODEL="${SHINRAI_GENIUS26B_MODEL:-$TD/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-UD-Q4_K_M.gguf}"
GENIUS26B_MMPROJ="${SHINRAI_GENIUS26B_MMPROJ:-$TD/models/gemma-4-26B-A4B-it/mmproj-F16.gguf}"
export LD_LIBRARY_PATH="$BIN:$HOME/cuda-12.0/lib64:${LD_LIBRARY_PATH:-}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID

MODE=up; WARM=0; WITH_GENIUS_CPU=0
for a in "$@"; do
  case "$a" in
    --status) MODE=status ;;
    --stop) MODE=stop ;;
    --warm) WARM=1 ;;
    --with-genius-cpu) WITH_GENIUS_CPU=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
  esac
done

# ONE bring-up at a time. The laptop's logon task retries this script as soon as the box is reachable, and it can overlap a manual run:
# measured 2026-10-19, two overlapping runs started TWO keep-alive loops per OCR replica (the second one failing on "address in use" forever).
# A lock older than 15 minutes is a crashed run's leftover and is taken over.
if [[ "$MODE" == up ]]; then
  LOCK="$PIDS/plane-up.lock"
  if ! mkdir "$LOCK" 2>/dev/null; then
    lock_age=$(( $(date +%s) - $(stat -c %Y "$LOCK" 2>/dev/null || echo 0) ))
    if (( lock_age < 900 )); then echo "another bring-up is already running (lock ${lock_age}s old) — not starting a second one"; exit 0; fi
    rm -rf "$LOCK"; mkdir "$LOCK"
  fi
  trap 'rmdir "$LOCK" 2>/dev/null' EXIT
fi

# ---- helpers ---------------------------------------------------------------------

# up PORT [PATH]: the service answers (2xx/3xx) on its health path.
up() { curl -fsS --max-time 3 "http://127.0.0.1:$1${2:-/health}" >/dev/null 2>&1; }

# listening PORT: something already holds the port. A service reading work answers its health late (an OCR replica took
# 13.8 s on 2026-11-27): busy, not down — starting it again would only add a keep-alive loop that fails "address in use" forever.
listening() { ss -Hltn "sport = :$1" 2>/dev/null | grep -q .; }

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
  if listening "$port"; then echo "  [busy] $name :$port is listening but did not answer $path in 3 s — busy, not starting a second one"; return 0; fi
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
8004 fast    /v1/models
8211 asr     /health
"
# geniuscpu :8003 is intentionally NOT in PLANE: it's opt-in (--with-genius-cpu), 18 of 20
# CPU threads, and would wrongly flag a routine bring-up "incomplete" just for being off.
# Check it explicitly: curl 127.0.0.1:8003/v1/models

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
  pkill -f "vlm-keepalive.sh" 2>/dev/null   # the loop first, or it starts the server again
  pkill -f "llama-server.*--port 8009" 2>/dev/null && echo "  [stopped] vlm :8009"
  pkill -f "llama-server.*--port 8220" 2>/dev/null && echo "  [stopped] embed :8220"
  pkill -f "llama-server.*--port 8221" 2>/dev/null && echo "  [stopped] rerank :8221"
  pkill -f "uvicorn server:app --host 0.0.0.0 --port 8829" 2>/dev/null && echo "  [stopped] ocr :8829"
  pkill -f "uvicorn balancer:app --host 0.0.0.0 --port 8829" 2>/dev/null && echo "  [stopped] ocr balancer :8829"
  pkill -f "[r]un_replica.sh 883" 2>/dev/null   # the keep-alive loops first, or they start the replicas again
  pkill -f "uvicorn server:app --host 127.0.0.1 --port 883[0-9]" 2>/dev/null && echo "  [stopped] ocr replicas :8830.."
  pkill -f "uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209" 2>/dev/null && echo "  [stopped] ingest :8209"
  pkill -f "uvicorn shinrai_asr.server:app --host 127.0.0.1 --port 8211" 2>/dev/null && echo "  [stopped] asr :8211"
  pkill -f "llama-server.*--port 8004" 2>/dev/null && echo "  [stopped] fast :8004"
  pkill -f "llama-server.*--port 8003" 2>/dev/null && echo "  [stopped] geniuscpu :8003"
  exit 0
fi

echo "======== SHINRAI model plane on $(hostname) ========"
for f in "$BIN/llama-server" "$VLM_MODEL" "$VLM_MMPROJ" "$EMBED_MODEL" "$RERANK_MODEL"; do
  [[ -e "$f" ]] || { echo "  [FAIL] missing: $f" >&2; exit 1; }
done

# 1. the VLM on the big card ----------------------------------------------------------
# The vision model is the one server a drawing cannot be read without, and it has been found gone
# with no trace (the Factory now refuses jobs without it: vision_guard.py). It runs under a
# keep-alive loop that starts it again and RECORDS how it ended (exit code / signal) in
# $LOGS/vlm-exits.log, so the next disappearance says what happened. One loop only.
VLM_KEEPALIVE="$PIDS/vlm-keepalive.sh"
cat >"$VLM_KEEPALIVE" <<'KEOF'
#!/usr/bin/env bash
while true; do
  "$@"; rc=$?
  echo "$(date -u +%FT%TZ) vlm exited rc=$rc signal=$(( rc > 128 ? rc - 128 : 0 ))" >>"$VLM_EXIT_LOG"
  sleep 5
done
KEOF
export VLM_EXIT_LOG="$LOGS/vlm-exits.log"
if pgrep -f "vlm-keepalive.sh" >/dev/null && ! up 8009 /v1/models; then
  echo "  [wait] the vlm keep-alive loop is restarting the server"
  wait_up vlm 8009 /v1/models 120 3 || true
fi
CUDA_VISIBLE_DEVICES="$VLM_GPU" \
start vlm 8009 /v1/models 120 3 "$HOME" -- setsid bash "$VLM_KEEPALIVE" "$BIN/llama-server" \
  -m "$VLM_MODEL" --mmproj "$VLM_MMPROJ" --alias qwen35-9b-vision \
  --chat-template-kwargs '{"enable_thinking":false}' \
  -ngl 999 -fa on -c 32768 -np 1 --jinja --reasoning-format deepseek --reasoning-budget 0 \
  -t 6 --host 0.0.0.0 --port 8009

# 2. embed + rerank on the small card -------------------------------------------------
CUDA_VISIBLE_DEVICES="$UTIL_GPU" \
start embed 8220 /health 60 2 "$BIN" -- "$BIN/llama-server" \
  -m "$EMBED_MODEL" --host 127.0.0.1 --port 8220 --embedding --pooling cls -c 8192 -ngl 99 -a shinrai-embed
# -b/-ub = -c: a reranker reads query+passage as ONE sequence, and llama.cpp refuses any input longer than
# its physical batch (default 512) with a 500. GBrain sends passages of up to 4000 chars (~1000 EN tokens,
# far more in JA), so at 512 every real search lost its rerank (measured 2026-11-04). -fa on keeps the
# 8192 compute buffer to ~1.1 GB.
CUDA_VISIBLE_DEVICES="$UTIL_GPU" \
start rerank 8221 /health 60 2 "$BIN" -- "$BIN/llama-server" \
  -m "$RERANK_MODEL" --host 127.0.0.1 --port 8221 --reranking --pooling rank -c 8192 -b 8192 -ub 8192 -fa on \
  -ngl 99 -a shinrai-rerank

# 2b. fast lane (Gemma 4 E4B), same small card as embed+rerank -------------------------
# Text-only on purpose: with embed+rerank already resident (and, in practice, whatever else
# other work on this shared box has also claimed), there usually isn't enough free VRAM for
# the full ~4.75 GiB of weights, let alone --mmproj (~0.94 GiB) on top — a role (triage/
# summaries/suggestions/conductor, SHINRAI_FASTLANE_URL) that doesn't need vision anyway.
# NO explicit -ngl ON PURPOSE. MEASURED 2026-10-03: `-ngl 99` (force every layer onto GPU)
# loaded the weights but then crashed the FIRST real request with
# `cublasCreate_v2: the library was not initialized` — llama.cpp's own auto-fit logic
# ("failed to fit params to free device memory: n_gpu_layers already set by user to 99,
# abort") was being overridden by the explicit flag, so it tried to use more VRAM than was
# actually free instead of falling back to a safe partial-GPU/CPU split. Dropping -ngl lets
# llama.cpp measure free memory itself and offload only what fits (verified: stable,
# repeatable 200s on real generations, ~19 tok/s hybrid GPU+CPU — slower than a clean full-
# GPU load would be, but working and not stealing the whole box's VRAM budget).
if [[ -e "$FAST_E4B_MODEL" ]]; then
  CUDA_VISIBLE_DEVICES="$UTIL_GPU" \
  start fast 8004 /v1/models 90 2 "$BIN" -- "$BIN/llama-server" \
    -m "$FAST_E4B_MODEL" --alias shinrai-fast \
    -fa on -c 4096 -np 1 --host 0.0.0.0 --port 8004
else echo "  [skip] fast — no file at $FAST_E4B_MODEL" >&2; fi

# 3. the OCR, on the CPU ---------------------------------------------------------------
# One OCR process reads ONE page at a time. SHINRAI_OCR_REPLICAS processes (default 3, ~1.5 GB RAM each, no VRAM) sit on :8830.. and
# ocr-server/balancer.py on :8829 sends each page to the least busy one, so three users' files are read at the same time.
# REPLICAS=1 is the old single server on :8829. Measured on this box: 3 processes read 9 pages 2.3x faster than 1.
OCR_REPLICAS="${SHINRAI_OCR_REPLICAS:-3}"
ocr_start() {
  SHINRAI_OCR_LANGS=japan,en SHINRAI_OCR_WARMUP=japan SHINRAI_OCR_DET_LIMIT=2880 \
  SHINRAI_OCR_USE_ANGLE_CLS=0 FLAGS_use_mkldnn=0 CUDA_VISIBLE_DEVICES= \
  SHINRAI_OCR_MAX_RSS_MB="${SHINRAI_OCR_MAX_RSS_MB:-16384}" \
  SHINRAI_OCR_REC_BATCH="${SHINRAI_OCR_REC_BATCH:-1}" \
  start "$@"
}
if [[ -x "$OCR_DIR/.venv/bin/python" ]]; then
  if (( OCR_REPLICAS > 1 )); then
    OCR_BACKENDS=""
    OCR_RSS_BASE="${SHINRAI_OCR_MAX_RSS_MB:-16384}"
    for i in $(seq 1 "$OCR_REPLICAS"); do
      p=$((8829 + i))
      # each replica restarts itself past its own memory ceiling (15% apart), so they do not all restart in the same minute
      SHINRAI_OCR_MAX_RSS_MB=$(( OCR_RSS_BASE * (100 + 15 * (i - 1)) / 100 )) \
      ocr_start "ocr$i" "$p" /health 150 2 "$OCR_DIR" -- bash run_replica.sh "$p"
      OCR_BACKENDS+="http://127.0.0.1:$p,"
    done
    SHINRAI_OCR_BACKENDS="${OCR_BACKENDS%,}" \
    start ocr 8829 /health 30 2 "$OCR_DIR" -- .venv/bin/python -m uvicorn balancer:app --host 0.0.0.0 --port 8829
  else
    ocr_start ocr 8829 /health 150 2 "$OCR_DIR" -- .venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8829
  fi
else echo "  [skip] ocr — no venv under $OCR_DIR" >&2; fi

# 4. the box's own ingest (the Phase-0 gate stack reads through it) --------------------
if [[ -x "$INGEST_DIR/.venv/bin/python" ]]; then
  SHINRAI_OCR_URL=http://127.0.0.1:8829/ocr SHINRAI_OCR_LANGUAGE=auto HF_HUB_OFFLINE=1 \
  start ingest 8209 /health 60 2 "$INGEST_DIR" -- .venv/bin/python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209
else echo "  [skip] ingest — no venv under $INGEST_DIR" >&2; fi

# 4a. speech-to-text (meetings, audio files), on the CPU --------------------------------
# Moved off the laptop 2026-11-08: transcription is inference, and on a 7.5 GB laptop it competed with Core and GBrain
# for memory. It holds NO data here: the audio arrives with each request, is decoded in a private temp dir (0700) that is
# emptied whenever the service starts, and only the text goes back — the laptop's Core stores it. Bound to 127.0.0.1;
# the laptop reaches it through the tunnel on its own :8211, so Core's SHINRAI_ASR_URL does not change.
# Models: copied from the laptop (kotoba-whisper-v2.0-faster, faster-whisper-large-v3-turbo-ct2, sherpa-diarization).
# ffmpeg (iPhone .qta voice memos only) is imageio-ffmpeg's static binary from PyPI, linked into $TD/asr-bin.
ASR_DIR="${SHINRAI_ASR_DIR:-$TD/src/projects/shinrai/asr}"
ASR_MODELS="${SHINRAI_ASR_MODELS:-$TD/models/asr}"
if [[ -x "$ASR_DIR/.venv/bin/python" && -d "$ASR_MODELS/kotoba-whisper-v2.0-faster" ]]; then
  ASR_TMP="$TD/asr-tmp"
  up 8211 || rm -rf "$ASR_TMP"
  mkdir -p "$ASR_TMP" && chmod 700 "$ASR_TMP"
  PATH="$TD/asr-bin:$PATH" TMPDIR="$ASR_TMP" HF_HUB_OFFLINE=1 \
  SHINRAI_ASR_MODELS="$ASR_MODELS" SHINRAI_ASR_DEVICE=cpu SHINRAI_ASR_COMPUTE=int8 \
  start asr 8211 /health 120 2 "$ASR_DIR" -- .venv/bin/python -m uvicorn shinrai_asr.server:app --host 127.0.0.1 --port 8211
else echo "  [skip] asr — no venv under $ASR_DIR or no models under $ASR_MODELS" >&2; fi

# 4b. Unlimited-OCR (page-level document reader for Factory), on the CPU --------------
# fp32 on the i9 (no bf16): ~13.5 GB RSS, ~50-140 s/page. Weights do not fit either GPU next to
# the VLM. Bound 0.0.0.0 so the Factory container can reach it as host.docker.internal:9011.
# The venv is ~/temp_data/uocr-venv (torch CPU + transformers 4.57.1); modeling_unlimitedocr.py
# in the weights dir is patched to use self.device/self.dtype (original kept as .orig).
UOCR_DIR="${SHINRAI_UOCR_DIR:-$TD/linear8-src/projects/shinrai/ingest/unlimited-ocr}"
# OPT-IN (SHINRAI_BOX_UOCR=1): PaddleOCR is the first reader; this is an enrichment that costs
# 13.5 GB of RAM and 50-140 s per page, so it is not started unless asked for.
if [[ "${SHINRAI_BOX_UOCR:-0}" == 1 && -x "$TD/uocr-venv/bin/python" && -d "$UOCR_DIR" ]]; then
  UOCR_DEVICE=cpu UOCR_MODEL_DIR="$TD/models/unlimited-ocr" CUDA_VISIBLE_DEVICES=   start uocr 9011 /health 90 3 "$UOCR_DIR" -- "$TD/uocr-venv/bin/python" -m uvicorn server:app --host 0.0.0.0 --port 9011
else echo "  [skip] unlimited-ocr (opt-in: SHINRAI_BOX_UOCR=1)"; fi

# 5. the real genius (Gemma 4 26B-A4B QAT), CPU-only, deliberately not on either GPU -----
# Neither card has 18 GB free (weights 15.8 GiB + mmproj 1.1 GiB) without evicting vlm or
# embed/rerank, and those are the already-verified-working Corporate/Factory path — this
# does not touch them. CUDA_VISIBLE_DEVICES='' (empty, not unset) + -ngl 0 both force CPU;
# belt and suspenders on purpose. Context cut to 16K (not the 256K doctrine) because CPU
# prompt processing scales with it; 18 of 20 cores, 2 left for the OS and other services.
# UNPROVEN ON LATENCY for chat — nothing points interactive traffic at :8003 by default (BE/Factory still
# read the fast/tunnelled Qwen paths). MEASURED 2026-10-15 as a page reader (BE weak-page vision lane,
# SHINRAI_WEAK_PAGE_VISION_URL=http://127.0.0.1:8003/v1): 100–250 s per page image, correct text on a handwritten
# page and a dense infographic. It needs -b/-ub 4096: at the default 512 a page image aborts the server.
# docs/deployment/gpu.md and ops/SHINRAI-ONE-COMMAND.md record the rest.
if [[ "$WITH_GENIUS_CPU" == 1 ]]; then
  if [[ -e "$GENIUS26B_MODEL" ]]; then
    CUDA_VISIBLE_DEVICES= \
    start geniuscpu 8003 /v1/models 300 5 "$HOME" -- "$BIN/llama-server" \
      -m "$GENIUS26B_MODEL" ${GENIUS26B_MMPROJ:+--mmproj "$GENIUS26B_MMPROJ"} \
      --alias shinrai-genius-cpu -ngl 0 -fa on -c 16384 -b 4096 -ub 4096 -np 1 -t 18 --host 0.0.0.0 --port 8003
  else echo "  [skip] geniuscpu — no file at $GENIUS26B_MODEL" >&2; fi
else echo "  [skip] geniuscpu — opt-in only, pass --with-genius-cpu (18 of 20 CPU threads)"; fi

# 6. warm: one real request each, so the first user is not the cold start ---------------
if [[ "$WARM" == 1 ]]; then
  echo "== warm =="
  t() { local s; s=$(date +%s%N); "$@" >/dev/null 2>&1; local rc=$?; printf '%sms rc=%s' "$(( ( $(date +%s%N) - s ) / 1000000 ))" "$rc"; }
  echo "  vlm    $(t curl -fsS --max-time 120 http://127.0.0.1:8009/v1/chat/completions -H 'Content-Type: application/json' \
        -d '{"model":"qwen35-9b-vision","messages":[{"role":"user","content":"ping"}],"max_tokens":4}')"
  echo "  embed  $(t curl -fsS --max-time 60 http://127.0.0.1:8220/v1/embeddings -H 'Content-Type: application/json' \
        -d '{"model":"shinrai-embed","input":"warm"}')"
  echo "  rerank $(t curl -fsS --max-time 60 http://127.0.0.1:8221/v1/rerank -H 'Content-Type: application/json' \
        -d '{"model":"shinrai-rerank","query":"warm","documents":["a","b"]}')"
  if [[ -e "$FAST_E4B_MODEL" ]]; then
    echo "  fast   $(t curl -fsS --max-time 60 http://127.0.0.1:8004/v1/chat/completions -H 'Content-Type: application/json' \
          -d '{"model":"shinrai-fast","messages":[{"role":"user","content":"ping"}],"max_tokens":4}')"
  fi
  if [[ "$WITH_GENIUS_CPU" == 1 && -e "$GENIUS26B_MODEL" ]]; then
    # Generous timeout on purpose — this is the unproven CPU path; a slow number here is the
    # measurement, not a bug. See the comment on the geniuscpu start block above.
    echo "  geniuscpu $(t curl -fsS --max-time 300 http://127.0.0.1:8003/v1/chat/completions -H 'Content-Type: application/json' \
          -d '{"model":"shinrai-genius-cpu","messages":[{"role":"user","content":"ping"}],"max_tokens":4}')"
  fi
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
