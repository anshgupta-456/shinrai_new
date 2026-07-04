#!/usr/bin/env bash
# ws-fastdeploy-setup.sh — PaddlePaddle + FastDeploy GPU for ERNIE B-lane eval.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Do NOT use PyPI fastdeploy-gpu-python (6KB stub). Install fastdeploy-gpu from Paddle:
#   https://paddlepaddle.github.io/FastDeploy/get_started/installation/nvidia_gpu/
#
# Usage:
#   bash ops/ws-fastdeploy-setup.sh install   # cu129 (default) or cu126 via CUDA_TAG
#   bash ops/ws-fastdeploy-setup.sh status
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
VENV="${SHINRAI_FASTDEPLOY_VENV:-${HOME}/.venv-fastdeploy}"
CUDA_TAG="${SHINRAI_FASTDEPLOY_CUDA:-cu129}"
PADDLE_VER="${SHINRAI_PADDLE_VERSION:-3.3.1}"
FD_VER="${SHINRAI_FASTDEPLOY_VERSION:-2.5.0}"
PADDLE_INDEX="https://www.paddlepaddle.org.cn/packages/stable/${CUDA_TAG}/"
TSINGHUA="https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple"

log() { printf '[fastdeploy-setup] %s\n' "$*"; }

load_hf() {
  # shellcheck source=/dev/null
  source "$REPO/ops/ws-hf-auth.sh" 2>/dev/null || true
  if [[ -z "${HF_TOKEN:-}" && -f "${HOME}/.shinrai/hf.token" ]]; then
    HF_TOKEN="$(python3 -c "print(open('${HOME}/.shinrai/hf.token', encoding='utf-8').read().strip())")"
    export HF_TOKEN HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"
  fi
}

install_fastdeploy() {
  log "Creating venv ${VENV} (CUDA ${CUDA_TAG})…"
  python3 -m venv "$VENV"
  # shellcheck disable=SC1091
  source "${VENV}/bin/activate"
  pip install -U pip wheel setuptools

  log "Installing paddlepaddle-gpu==${PADDLE_VER} …"
  pip install "paddlepaddle-gpu==${PADDLE_VER}" -i "$PADDLE_INDEX"

  log "Installing fastdeploy-gpu==${FD_VER} …"
  pip install "fastdeploy-gpu==${FD_VER}" -i "$PADDLE_INDEX" --extra-index-url "$TSINGHUA"

  python -c "import paddle; import fastdeploy; print('paddle', paddle.__version__, 'fastdeploy ok')"
  log "FastDeploy ready at ${VENV}/bin/python"
}

status() {
  echo "=== FastDeploy env ==="
  echo "Venv: ${VENV}"
  if [[ -x "${VENV}/bin/python" ]]; then
    "${VENV}/bin/python" -c "
import importlib.util
for m in ('paddle', 'fastdeploy'):
    print(m, 'OK' if importlib.util.find_spec(m) else 'MISSING')
try:
    import paddle
    print('paddle version:', paddle.__version__)
except Exception as e:
    print('paddle error:', e)
" 2>/dev/null || echo "  (venv broken)"
  else
    echo "  not installed"
  fi
  load_hf
  echo "HF token: ${HF_TOKEN:+set (${#HF_TOKEN} chars)}${HF_TOKEN:-missing}"
  echo "Model cache: ${FD_MODEL_CACHE:-~/ (default)}"
}

case "${1:-status}" in
  install) install_fastdeploy; status ;;
  status) status ;;
  *)
    echo "Usage: $0 {install|status}"
    exit 2
    ;;
esac
