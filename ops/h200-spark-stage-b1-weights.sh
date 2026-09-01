#!/usr/bin/env bash
# Host GGUF map for the Spark plugins. Role bind/enable stays in bindings.yaml +
# role_plan.py; this file is the only place the H200 weight *source* paths are named.
#
# WHY THIS EXISTS AT ALL
# ----------------------
# A Spark model plugin is `model.yaml` plus the weights it names, and the weights
# live wherever the box keeps its models — so `models/<plugin>/weights.gguf` is a
# symlink into that store and is per-MACHINE state, never source.
#
# Five of those symlinks were committed to git before anyone noticed, each one an
# absolute path under a single machine's home. In any other clone they were
# dangling and the model behind them could not load. Untracked 2026-09-01; this
# script is what recreates them, so it now has to cover EVERY link, not the three
# it happened to start with.
#
# FAIL CLOSED ON A MISSING SOURCE
# -------------------------------
# `ln -sfn` creates a link whether or not the target exists, so the old version
# could not tell "staged" from "staged and broken" — it printed success and left a
# dangling link for the bring-up to trip over later, one layer away from the cause.
# Every source is checked first now, and a missing one is named and fatal.
#
#   bash ops/h200-spark-stage-b1-weights.sh            # stage (idempotent)
#   bash ops/h200-spark-stage-b1-weights.sh --verify   # check only, change nothing
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
QWEN_ROOT="${QWEN_ROOT:-$HOME/models/qwen35-9b}"

VERIFY_ONLY=0
[[ "${1:-}" == "--verify" ]] && VERIFY_ONLY=1

cd "$SPARK_ROOT"

# link-path <TAB> source-path. Optional links (a plugin the box has not staged)
# carry a trailing "optional" field: absent sources are reported, not fatal.
MAP=$(cat <<MAP
models/bge-m3/weights.gguf	${MODELS_ROOT}/retrieval/bge-m3-FP16.gguf	required
models/bge-reranker-v2-m3/weights.gguf	${MODELS_ROOT}/retrieval/bge-reranker-v2-m3-FP16.gguf	required
models/gemma-4-26b-a4b-qat/weights.gguf	${MODELS_ROOT}/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf	required
models/gemma-4-26b-a4b-qat/mmproj.gguf	${MODELS_ROOT}/gemma-4-26B-A4B-it/mmproj-F16.gguf	optional
models/qwen35-9b-vision/weights.gguf	${QWEN_ROOT}/Qwen3.5-9B-Q4_K_M.gguf	optional
models/qwen35-9b-vision/mmproj.gguf	${QWEN_ROOT}/mmproj-F16.gguf	optional
MAP
)

missing_required=0
missing_optional=0

while IFS=$'\t' read -r link src need; do
  [[ -n "${link:-}" ]] || continue
  if [[ ! -e "$src" ]]; then
    if [[ "$need" == "required" ]]; then
      echo "ERROR: missing source for ${link}: ${src}" >&2
      missing_required=$((missing_required + 1))
    else
      echo "skip (optional, source absent): ${link} <- ${src}"
      missing_optional=$((missing_optional + 1))
    fi
    continue
  fi
  # The plugin dir must already exist — this script stages weights, it does not
  # invent plugins. A missing dir means the manifest was never added.
  if [[ ! -d "$(dirname "$link")" ]]; then
    echo "ERROR: no plugin dir for ${link} — is model.yaml present?" >&2
    missing_required=$((missing_required + 1))
    continue
  fi
  if (( VERIFY_ONLY )); then
    if [[ -e "$link" ]]; then
      echo "ok   ${link}"
    else
      echo "ERROR: not staged (or dangling): ${link}" >&2
      missing_required=$((missing_required + 1))
    fi
  else
    ln -sfn "$src" "$link"
    # -e follows the link: this proves the result RESOLVES, not merely that a
    # symlink now exists at that path.
    [[ -e "$link" ]] || { echo "ERROR: staged but dangling: ${link}" >&2; exit 1; }
    echo "ok   ${link} -> ${src}"
  fi
done <<< "$MAP"

if (( missing_required > 0 )); then
  echo "FAILED: ${missing_required} required weight(s) missing or dangling" >&2
  exit 1
fi
if (( VERIFY_ONLY )); then
  echo "verify: all required weights resolve (${missing_optional} optional absent)"
else
  echo "staged: all required weights resolve (${missing_optional} optional absent)"
fi
