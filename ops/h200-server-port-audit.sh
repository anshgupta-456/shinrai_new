#!/usr/bin/env bash
# Print H200 server-plane port matrix (what's up vs required).
# Usage on H200: bash ops/h200-server-port-audit.sh
#
# Under Spark token identity, /health/* needs Bearer — uses SHINRAI_SPARK_TOKEN
# or the first token from ~/.shinrai/spark-dev-tokens.txt.
set -euo pipefail

spark_token() {
  local tok="${SHINRAI_SPARK_TOKEN:-}"
  if [[ -z "$tok" && -f "$HOME/.shinrai/spark-dev-tokens.txt" ]]; then
    tok="$(awk -F: 'NF && $0 !~ /^#/ {print $1; exit}' "$HOME/.shinrai/spark-dev-tokens.txt" | tr -d '\r')"
  fi
  printf '%s' "$tok"
}

SPARK_AUTH=()
_tok="$(spark_token)"
if [[ -n "$_tok" ]]; then
  SPARK_AUTH=(-H "Authorization: Bearer ${_tok}")
fi

check() {
  local port="$1" path="$2" name="$3" role="$4"
  local code body
  local -a hdr=()
  rm -f /tmp/h200-audit-body
  # Spark gateway under token identity requires Bearer even on /health/*
  if [[ "$port" == "8900" && ${#SPARK_AUTH[@]} -gt 0 ]]; then
    hdr=("${SPARK_AUTH[@]}")
  fi
  if [[ "$port" == "8910" && ${#SPARK_AUTH[@]} -gt 0 ]]; then
    hdr=("${SPARK_AUTH[@]}")
  fi
  code=$(curl -sS -m 3 -o /tmp/h200-audit-body -w '%{http_code}' "${hdr[@]}" "http://127.0.0.1:${port}${path}" 2>/dev/null || true)
  if [[ -z "$code" || "$code" == "000" ]]; then
    # connection refused / timeout
    if ! ss -ltn | grep -qE ":${port}\\b"; then
      printf '%-6s %-28s %-8s %-10s %s\n' "$port" "$name" "$role" "DOWN" "(not listening)"
      return
    fi
    code="000"
  fi
  body=$(head -c 120 /tmp/h200-audit-body 2>/dev/null | tr '\n' ' ' || true)
  printf '%-6s %-28s %-8s %-10s %s\n' "$port" "$name" "$role" "$code" "$body"
}

echo "H200 server-plane audit $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "host=$(hostname)"
printf '%-6s %-28s %-8s %-10s %s\n' "PORT" "SERVICE" "NEED" "HTTP" "BODY"
echo "--------------------------------------------------------------------------------"

# Required for Spark/local-first compute plane
check 8900 "/health/ready" "spark-gateway" "REQUIRED"
check 8910 "/health" "genius-openai-proxy" "REQUIRED"
check 8080 "/health" "spark-embed-engine" "REQUIRED"
check 8081 "/health" "spark-rerank-engine" "REQUIRED"
check 8082 "/health" "spark-genius-engine" "REQUIRED"
check 9010 "/health" "unlimited-ocr" "REQUIRED"
check 8829 "/health" "paddle-ocr-jpn" "REQUIRED"

# Warm / product-adjacent on same box when meetings/docs use classic Core
check 8211 "/health" "asr-whisper" "WARM"
check 8209 "/health" "ingest-sidecar" "WARM"

# H200-hosted agent/brain/intel (laptop accesses via SSH tunnel only)
check 8700 "/health" "sil" "WARM"
check 8210 "/health" "gbrain" "REQUIRED"
check 8899 "/health" "hermes-sku-warm" "WARM"
check 8801 "/health" "hermes-corp" "COLD-OK"
check 8802 "/health" "hermes-edu" "COLD-OK"
check 8805 "/health" "hermes-factory" "COLD-OK"

# Extra GPU sidecars — must stay DOWN on the 1-GPU plane
check 8009 "/v1/models" "qwen9b-factory-vlm" "MUST-DOWN"
check 8005 "/v1/models" "gemma12b-factory-vision" "MUST-DOWN"

# NOT expected on H200 compute box (laptop product plane)
check 8229 "/health" "UNUSED-not-paddle" "NONE"
check 8220 "/health" "ws-embed-direct" "NONE"
check 8221 "/health" "ws-rerank-direct" "NONE"
check 3001 "/health" "core-be" "laptop-only"
check 3137 "/" "core-fe" "laptop-only"
check 8420 "/health" "factory" "laptop-only"

echo
echo "gpurun:"
gpurun --status 2>/dev/null | head -12 || true
echo
echo "Listeners matching SHINRAI ports:"
ss -ltn | grep -E ':(8900|8910|9010|8829|8211|8209|8080|8081|8082|8700|8229|8220|8210|8801|8802|8805|8899|8009|8005|3001)\b' || true
echo
echo "STEP 1 command center: bash ops/shinrai-h200-up.sh"
echo "STEP 2 (laptop):       powershell -File ops/shinrai-laptop-up.ps1"
echo "Matrix: docs/implementation/product-ws-to-spark-local-matrix.md"
