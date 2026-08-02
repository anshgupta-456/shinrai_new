#!/usr/bin/env bash
# S3-M12 Phase 3 exit gate — run on the H200 under gpurun.
#
# Does not run from the Windows checkout. Operator stages GGUFs then:
#
#   export SPARKGATE_MODEL_GGUF=/path/to/genius.gguf
#   export SPARKGATE_OCR_GGUF=/path/to/small.gguf   # any measurable GGUF; OCR is architectural
#   export SPARKGATE_LLAMA_SERVER=~/ansh/llama.cpp/build/bin/llama-server  # if not on PATH
#   gpurun -g 1 bash scripts/ci_phase3_exit_gate.sh
#
set -euo pipefail
cd "$(dirname "$0")/.."

uv run python scripts/ci_phase3_exit_gate.py "$@"
