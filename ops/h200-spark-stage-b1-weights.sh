#!/usr/bin/env bash
# Host GGUF map for B1 plugins. Role bind/enable stays in bindings.yaml + role_plan.py;
# this file is the only place the H200 weight *source* paths are named.
set -euo pipefail
SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
MODELS_ROOT="${MODELS_ROOT:-$HOME/ansh/models}"
cd "$SPARK_ROOT"
echo "== stage GGUF symlinks =="
ln -sfn "$MODELS_ROOT/retrieval/bge-m3-FP16.gguf" models/bge-m3/weights.gguf
ln -sfn "$MODELS_ROOT/retrieval/bge-reranker-v2-m3-FP16.gguf" models/bge-reranker-v2-m3/weights.gguf
ln -sfn "$MODELS_ROOT/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf" models/gemma-4-26b-a4b-qat/weights.gguf
ls -l models/bge-m3/weights.gguf models/bge-reranker-v2-m3/weights.gguf models/gemma-4-26b-a4b-qat/weights.gguf
