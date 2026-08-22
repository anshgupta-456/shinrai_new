#!/usr/bin/env bash
# Build llama.cpp on the H200 exactly as the running plane was built.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Every model service is a llama-server: the genius, bge-m3 embeddings, and the
# reranker are all launched from this binary by Spark (plugins/args.py emits a
# bare `llama-server`, so it must be on PATH). Without it there is no model
# plane at all.
#
# The flags below are READ FROM the build that is running today
# (build/CMakeCache.txt, 2026-08-22), not guessed:
#
#   GGML_CUDA=ON                    CUDA offload; -ngl 999 is meaningless without it
#   CMAKE_CUDA_ARCHITECTURES=90     sm_90 = H100/H200 Hopper
#   CMAKE_BUILD_TYPE=Release
#   LLAMA_CURL=OFF                  no libcurl dependency on this box
#
# Usage on the H200:
#   bash ops/h200-llamacpp-build.sh
#   LLAMACPP_REF=afeebe1 bash ops/h200-llamacpp-build.sh   # pin the known-good commit
set -euo pipefail

DEST="${LLAMACPP_DIR:-$HOME/ansh/llama.cpp}"
REPO="${LLAMACPP_REPO:-https://github.com/ggml-org/llama.cpp}"
# The commit the plane was built from on 2026-08-22. Unset to track master.
REF="${LLAMACPP_REF:-afeebe1}"
JOBS="${JOBS:-$(nproc)}"
CUDA_ARCH="${CUDA_ARCH:-90}"

if [ -x "$DEST/build/bin/llama-server" ] && [ "${FORCE_REBUILD:-0}" != "1" ]; then
  echo "[llama.cpp] already built: $DEST/build/bin/llama-server"
  echo "[llama.cpp] rebuild with FORCE_REBUILD=1"
  exit 0
fi

if [ ! -d "$DEST/.git" ]; then
  echo "== cloning $REPO =="
  mkdir -p "$(dirname "$DEST")"
  git clone "$REPO" "$DEST"
fi

cd "$DEST"
git fetch --all --tags --quiet || true
if [ -n "$REF" ]; then
  echo "== checking out $REF =="
  git checkout --quiet "$REF"
fi

echo "== configuring (CUDA arch $CUDA_ARCH) =="
cmake -B build \
  -DGGML_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES="$CUDA_ARCH" \
  -DCMAKE_BUILD_TYPE=Release \
  -DLLAMA_CURL=OFF

echo "== building with $JOBS jobs (this takes a while) =="
cmake --build build --config Release -j "$JOBS"

echo "== verify =="
"$DEST/build/bin/llama-server" --version 2>&1 | head -2 || true
echo "  binary: $DEST/build/bin/llama-server"
echo
echo "Spark needs this on PATH — h200-spark-b1-bringup.sh exports"
echo "  PATH=\"\$HOME/ansh/llama.cpp/build/bin:\$PATH\""
