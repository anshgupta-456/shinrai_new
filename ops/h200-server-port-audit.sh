#!/usr/bin/env bash
# Print H200 server-plane port matrix (what's up vs required).
# Usage on H200: bash ops/h200-server-port-audit.sh
set -euo pipefail

check() {
  local port="$1" path="$2" name="$3" role="$4"
  local code body
  rm -f /tmp/h200-audit-body
  code=$(curl -sS -m 3 -o /tmp/h200-audit-body -w '%{http_code}' "http://127.0.0.1:${port}${path}" 2>/dev/null || true)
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
check 8080 "/health" "spark-embed-engine" "REQUIRED"
check 8081 "/health" "spark-rerank-engine" "REQUIRED"
check 8082 "/health" "spark-genius-engine" "REQUIRED"
check 9010 "/health" "unlimited-ocr" "REQUIRED"
check 8829 "/health" "paddle-ocr-jpn" "REQUIRED"

# Warm / product-adjacent on same box when meetings/docs use classic Core
check 8211 "/health" "asr-whisper" "WARM"
check 8209 "/health" "ingest-sidecar" "WARM"

# NOT expected on H200 compute box (WS / laptop product plane)
check 8229 "/health" "UNUSED-not-paddle" "NONE"
check 8220 "/health" "ws-embed-direct" "WS-only"
check 8221 "/health" "ws-rerank-direct" "WS-only"
check 8210 "/health" "gbrain" "WS-only"
check 3001 "/health" "core-be" "WS-only"
check 3137 "/" "core-fe" "WS-only"
check 8801 "/health" "hermes-corp" "WS-only"
check 8420 "/health" "factory" "WS-only"

echo
echo "gpurun:"
gpurun --status 2>/dev/null | head -12 || true
echo
echo "Listeners matching SHINRAI ports:"
ss -ltn | grep -E ':(8900|9010|8829|8211|8209|8080|8081|8082|8229|8220|8210|3001)\b' || true
