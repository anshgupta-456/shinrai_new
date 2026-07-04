#!/usr/bin/env bash
# ws-hf-auth.sh — load Hugging Face token for model-download ops (never commit the token).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Resolution order:
#   1. HF_TOKEN / HUGGING_FACE_HUB_TOKEN already in env
#   2. SHINRAI_HF_TOKEN_FILE if set
#   3. ~/.shinrai/hf.token (WS canonical)
#   4. $SHINRAI_WS_ROOT/.shinrai/hf.token (Mac project mirror)
#
# Usage: source ops/ws-hf-auth.sh   (or: bash ops/ws-hf-auth.sh export)
if [[ "${BASH_SOURCE[0]:-}" == "${0:-}" ]]; then
  set -euo pipefail
fi

_hf_read() {
  local f="$1"
  [[ -f "$f" ]] || return 1
  python3 -c "import sys; print(open(sys.argv[1], encoding='utf-8').read().strip())" "$f" 2>/dev/null \
    || tr -d '\r\n' <"$f"
}

if [[ -z "${HF_TOKEN:-}" ]]; then
  repo="${SHINRAI_WS_ROOT:-}"
  if [[ -z "$repo" && -f "${BASH_SOURCE[1]:-}" ]]; then
    repo="$(cd "$(dirname "${BASH_SOURCE[1]}")/.." && pwd)"
  fi
  for candidate in \
    "${SHINRAI_HF_TOKEN_FILE:-}" \
    "${HOME}/.shinrai/hf.token" \
    "${repo}/.shinrai/hf.token"; do
    [[ -n "$candidate" ]] || continue
    if tok="$(_hf_read "$candidate")" && [[ -n "$tok" ]]; then
      export HF_TOKEN="$tok"
      export HUGGING_FACE_HUB_TOKEN="$tok"
      break
    fi
  done
fi

if [[ "${1:-}" == "export" ]]; then
  if [[ -z "${HF_TOKEN:-}" ]]; then
    echo "ERROR: HF token not found — set HF_TOKEN or create ~/.shinrai/hf.token" >&2
    exit 1
  fi
  printf 'export HF_TOKEN=%q\n' "$HF_TOKEN"
  printf 'export HUGGING_FACE_HUB_TOKEN=%q\n' "$HF_TOKEN"
fi
