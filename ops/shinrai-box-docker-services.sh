#!/usr/bin/env bash
# shinrai-box-docker-services.sh — the Factory's servers on a GPU box, as containers: the vision model
# (:8009), the OCR (:8829, replicas behind a balancer) and the ingest sidecar (:8209).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WHY. ops/shinrai-box-plane-up.sh runs these as host processes from venvs and a llama.cpp built on the
# box. That needs a recent OS; 192.168.30.53 (RTX A5000 24 GB, 2026-11-26) runs Ubuntu 20.04 (glibc
# 2.31) with a CUDA 11.1 toolkit, too old for both. Its Docker has the NVIDIA runtime, so here every
# server is a container: llama.cpp is built and run in NVIDIA's CUDA 12.2 image (the driver's level),
# the OCR and ingest from the repo's own Dockerfiles (projects/shinrai/ingest).
#
# EXPOSURE. Every port is published only on the box's Docker bridge address (172.17.0.1): the Factory
# containers reach it as host.docker.internal, nothing on the LAN can. The box is shared and its
# account is root-equivalent (docker group): everything lives under ~/temp_data, all containers are
# named shinrai-*, and nothing else on the box is touched.
#
# Usage (Git Bash, repo root):
#   SHINRAI_MODEL_HOST=user@box bash ops/shinrai-box-docker-services.sh            # build what is missing, start, check
#   ... --status       # health only, change nothing
#   ... --rebuild      # rebuild the OCR/ingest images from the working tree, then start
# Needs on the box: ~/temp_data/models/qwen35-9b/{Qwen3.5-9B-Q4_K_M.gguf,mmproj-F16.gguf} and the llama.cpp
# source in ~/temp_data/llama.cpp (copied from the other box, same commit; see AGENTS.md 2026-11-26) WITH its web UI
# in tools/ui/dist -- copied from the other box's build/tools/ui/dist. MEASURED 2026-11-27 rebuilding .53 from fresh
# source: llama.cpp then fetches the UI from Hugging Face, cannot tell its own version inside the build container
# (no git build number), takes the "latest" UI, and the build fails on that UI's asset list.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOST="${SHINRAI_MODEL_HOST:?set SHINRAI_MODEL_HOST=user@host}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST")
MODE=up; REBUILD=0
for a in "$@"; do
  case "$a" in
    --status) MODE=status ;;
    --rebuild) REBUILD=1 ;;
    -h|--help) sed -n 2,24p "$0"; exit 0 ;;
    *) echo "unknown arg: $a" >&2; exit 2 ;;
  esac
done

check() {
  "${SSH[@]}" 'for p in "8009 /v1/models" "8829 /health" "8209 /health"; do set -- $p
    code=$(curl -s -m 10 -o /dev/null -w "%{http_code}" "http://172.17.0.1:$1$2"); echo "  :$1 $code"; done
    docker ps --filter name=shinrai- --format "  {{.Names}}  {{.Status}}"'
}
if [[ "$MODE" == status ]]; then check; exit 0; fi

if (( REBUILD )) || ! "${SSH[@]}" 'docker image inspect shinrai-ocr shinrai-ingest >/dev/null 2>&1'; then
  echo "== upload the ingest + OCR source and build their images"
  PACK="$(mktemp -d)/ingest-src.tgz"
  ( cd "$ROOT/projects/shinrai" && tar czf "$PACK" --exclude=.venv --exclude=__pycache__ --exclude='*.egg-info' \
      --exclude=eval --exclude=tests --exclude=unlimited-ocr ingest ) || { echo "pack failed" >&2; exit 1; }
  "${SSH[@]}" 'mkdir -p ~/temp_data/src && rm -rf ~/temp_data/src/ingest && tar xzf - -C ~/temp_data/src' < "$PACK" || exit 1
  "${SSH[@]}" 'cd ~/temp_data/src/ingest && docker build -q -t shinrai-ocr ocr-server && docker build -q -t shinrai-ingest .' || exit 1
fi

echo "== the vision model's server (llama.cpp, built in the CUDA 12.2 image when missing)"
"${SSH[@]}" 'set -e; TD=$HOME/temp_data
  if [ ! -x $TD/llama.cpp/build/bin/llama-server ]; then
    [ -f $TD/llama.cpp/tools/ui/dist/index.html ] || { echo "no web UI in llama.cpp/tools/ui/dist (see the header)" >&2; exit 1; }
    docker rm -f shinrai-llama-build >/dev/null 2>&1 || true
    docker run --rm --name shinrai-llama-build -v $TD/llama.cpp:/src -w /src nvidia/cuda:12.2.2-devel-ubuntu22.04 bash -c "
      set -e; apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cmake build-essential >/dev/null
      cmake -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF \
            -DLLAMA_BUILD_TESTS=OFF -DCMAKE_BUILD_TYPE=Release > build-config.log 2>&1
      cmake --build build -j 14 --target llama-server > build.log 2>&1; chown -R $(id -u):$(id -g) build"
  fi
  docker rm -f shinrai-vlm >/dev/null 2>&1 || true
  # --gpus alone leaves the container without the device: MEASURED on .53 (cgroupfs, cgroup v1),
  # "Failed to initialize NVML: Unknown Error" and llama.cpp silently ran on the CPU at 5 tok/s.
  # Naming the device files as well is what works there.
  docker run -d --name shinrai-vlm --restart unless-stopped --gpus device=0 --network host \
    --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm --device /dev/nvidia-uvm-tools \
    -v $TD/models/qwen35-9b:/models:ro -v $TD/llama.cpp/build/bin:/llama:ro nvidia/cuda:12.2.2-devel-ubuntu22.04 \
    /llama/llama-server -m /models/Qwen3.5-9B-Q4_K_M.gguf --mmproj /models/mmproj-F16.gguf --alias qwen35-9b-vision \
      --chat-template-kwargs "{\"enable_thinking\":false}" -ngl 999 -fa on -c 32768 -np 1 --jinja \
      --reasoning-format deepseek --reasoning-budget 0 -t 6 --host 172.17.0.1 --port 8009 >/dev/null' \
  || { echo "the vision model's server did not build or start (llama.cpp/build.log on the box; a failed BUILD leaves" \
            "the server already running untouched)" >&2
       exit 1; }

echo "== the OCR (replicas + balancer) and the ingest sidecar"
REPLICAS="${SHINRAI_OCR_REPLICAS:-3}"
"${SSH[@]}" "set -e; N=$REPLICAS; TD=\$HOME/temp_data
  docker network inspect shinrai-net >/dev/null 2>&1 || docker network create shinrai-net >/dev/null
  docker rm -f shinrai-ingest shinrai-ocr \$(seq -f 'shinrai-ocr-%g' 1 \$N) >/dev/null 2>&1 || true
  backends=''
  for i in \$(seq 1 \$N); do
    # each replica restarts past its own memory ceiling (15% apart, as on the other box); Docker restarts it
    docker run -d --name shinrai-ocr-\$i --restart unless-stopped --network shinrai-net \
      -e SHINRAI_OCR_LANGS=japan,en -e SHINRAI_OCR_WARMUP=japan -e SHINRAI_OCR_DET_LIMIT=2880 \
      -e SHINRAI_OCR_USE_ANGLE_CLS=0 -e FLAGS_use_mkldnn=0 -e SHINRAI_OCR_REC_BATCH=1 \
      -e SHINRAI_OCR_MAX_RSS_MB=\$(( 16384 * (100 + 15 * (i - 1)) / 100 )) shinrai-ocr >/dev/null
    backends=\"\$backends,http://shinrai-ocr-\$i:8829\"
  done
  docker run -d --name shinrai-ocr --restart unless-stopped --network shinrai-net -p 172.17.0.1:8829:8829 \
    -v \$TD/src/ingest/ocr-server/balancer.py:/app/balancer.py:ro -e SHINRAI_OCR_BACKENDS=\${backends#,} \
    shinrai-ocr python -m uvicorn balancer:app --host 0.0.0.0 --port 8829 >/dev/null
  docker run -d --name shinrai-ingest --restart unless-stopped --network shinrai-net -p 172.17.0.1:8209:8209 \
    -e SHINRAI_OCR_URL=http://shinrai-ocr:8829/ocr -e SHINRAI_OCR_LANGUAGE=auto -e HF_HUB_OFFLINE=1 \
    shinrai-ingest >/dev/null"

echo "== wait for health"
for _ in $(seq 1 60); do
  out="$(check)"
  if ! grep -qE ':(8009|8829|8209) [^2]' <<<"$out"; then break; fi
  sleep 5
done
echo "$out"
grep -qE ':(8009|8829|8209) [^2]' <<<"$out" && { echo "NOT all healthy" >&2; exit 1; }
echo "OK: the Factory's servers are up on $HOST"
