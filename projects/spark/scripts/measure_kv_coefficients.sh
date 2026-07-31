#!/usr/bin/env bash
# Measure the two-term KV coefficients (M5b) by weighing the device, not by reading logs.
#
#   scripts/measure_kv_coefficients.sh <model.gguf> [llama-server] [port]
#
# WHY DEVICE MEMORY AND NOT THE SERVER LOG
#
# The obvious method is to grep `KV self size` out of the startup log. That line does not exist
# in this llama.cpp: at verbosity 3 the 26B prints `n_slots`, `n_ctx_slot`, `model loaded` and
# nothing about KV allocation. Scraping it would mean depending on a log format that has already
# changed once.
#
# Device memory is the thing the budget is actually about. `nvidia-smi --query-compute-apps`
# reports per-process usage, so this reads exactly what llama-server holds on the card — and on a
# shared cluster it will not accidentally count somebody else's job.
#
# THE MODEL BEING FITTED
#
#   used(c) = weights + C + g·c
#
# with `-np 1`, so `n_ctx_slot == c` and the whole context belongs to one sequence. Sweeping `c`
# gives a line: the slope is `g` (kv_bytes_per_token) and the intercept minus the measured weight
# footprint is `C` (kv_seq_const_bytes). Those two numbers price every admission in the system,
# which is why they are worth measuring rather than solving on paper.
#
# Run it inside an allocation: `gpurun -g 1 scripts/measure_kv_coefficients.sh <model.gguf>`

set -euo pipefail

MODEL="${1:?usage: measure_kv_coefficients.sh <model.gguf> [llama-server] [port]}"
SERVER="${2:-$HOME/ansh/llama.cpp/build/bin/llama-server}"
PORT="${3:-8099}"
OUT="${TMPDIR:-/tmp}/spark-kv-measure"

# The production KV quantisation. Measuring at f16 and deploying at q8_0/q4_0 would produce a
# budget wrong by a factor, and wrong in the direction that kills the box.
KV_FLAGS=(-fa on -ctk q8_0 -ctv q4_0)

# Powers of two spanning a wide range: a two-point fit cannot show whether the relationship is
# actually linear, and a curve here would mean the two-term model is the wrong shape for this
# engine — which is itself worth knowing before the budget is built on it.
CONTEXTS=(4096 8192 16384 32768 65536)

mkdir -p "$OUT"
[[ -f "$MODEL"  ]] || { echo "no such model: $MODEL"  >&2; exit 1; }
[[ -x "$SERVER" ]] || { echo "no such server: $SERVER" >&2; exit 1; }

echo "model  : $MODEL"
echo "server : $SERVER"
echo "logs   : $OUT"
echo

printf '%10s  %16s  %s\n' "n_ctx" "device_bytes" "note"

for c in "${CONTEXTS[@]}"; do
  log="$OUT/c${c}.log"

  "$SERVER" -m "$MODEL" -ngl 999 "${KV_FLAGS[@]}" \
      -c "$c" -np 1 --host 127.0.0.1 --port "$PORT" >"$log" 2>&1 &
  pid=$!

  # Wait for readiness rather than sleeping a fixed amount: a cold load and a warm one differ by
  # a minute, and a sleep long enough for the first wastes it on every other iteration.
  ready=""
  for _ in $(seq 1 240); do
    if grep -q "listening on" "$log" 2>/dev/null; then ready=yes; break; fi
    if ! kill -0 "$pid" 2>/dev/null; then break; fi   # it died; the log says why
    sleep 0.5
  done

  if [[ -z "$ready" ]]; then
    printf '%10s  %16s  %s\n' "$c" "-" "FAILED — see $log"
    kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true
    continue
  fi

  # Per-process, so a shared GPU does not contaminate the reading. MiB from nvidia-smi.
  mib="$(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits \
         | awk -F', *' -v p="$pid" '$1==p {print $2}')"

  if [[ -z "$mib" ]]; then
    printf '%10s  %16s  %s\n' "$c" "-" "pid $pid not visible to nvidia-smi"
  else
    printf '%10s  %16d  %s\n' "$c" "$((mib * 1024 * 1024))" "${mib} MiB"
  fi

  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  sleep 1                     # let the driver reclaim before the next reading
done

echo
echo "Fit with:  used(c) = weights + C + g·c"
echo "  g = slope           → kv_bytes_per_token"
echo "  C = intercept − weights (weights = 14618145824 for the 26B-A4B Q4_0)"
echo
echo "Paste the table back and the coefficients go into models/<model>/model.yaml —"
echo "the design says correct the MANIFEST, not kv_cost.py: the coefficients are manifest fields."
