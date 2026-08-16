#!/usr/bin/env bash
# Live-prove Core local-first ingest against Spark embed + Unlimited-OCR on H200.
# Run ON the H200 host (or any host that can reach :8900 and product OCR).
#
# Usage (on H200):
#   bash ops/h200-local-first-live-prove.sh
#
# Env overrides:
#   SHINRAI_SPARK_URL          default http://127.0.0.1:8900
#   SIL_PRODUCT_OCR_URL        default http://127.0.0.1:9010/v1/parse
#     H200 bare-metal binds Unlimited-OCR on host :9010 (ops/h200-unlimited-ocr-bringup.sh).
#     WS product compose publishes host :9011 → container :9010 — use :9011 on the WS host
#     (sibling Hamro MCP owns WS :9010). Do not copy the H200 default onto a WS laptop.
#   SHINRAI_DATA_ROOT          default /tmp/shinrai-lf-live-<pid>
#   SHINRAI_LOCAL_FIRST_EVIDENCE  default docs/…/evidence/…json (repo-relative if checkout found)
#
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

HOST="${SHINRAI_H200_HOST:-}"
SPARK="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
OCR="${SIL_PRODUCT_OCR_URL:-${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010/v1/parse}}"

# Prefer known H200 checkout; fall back to locating BE from this script.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BE_DIR=""
for cand in \
  "${SHINRAI_WS_ROOT:-}/projects/shinrai/BE" \
  "$HOME/ansh/shinrai/shinrai_new/projects/shinrai/BE" \
  "$REPO_ROOT/projects/shinrai/BE"; do
  if [[ -f "$cand/tests/local-first-ingest.live.mjs" ]]; then
    BE_DIR="$cand"
    break
  fi
done

if [[ -z "$BE_DIR" ]]; then
  echo "ERROR: local-first-ingest.live.mjs not found — sync laptop Core localFirst to H200 first" >&2
  exit 2
fi

DATA_ROOT="${SHINRAI_DATA_ROOT:-/tmp/shinrai-lf-live-$$}"
mkdir -p "$DATA_ROOT"
EVIDENCE="${SHINRAI_LOCAL_FIRST_EVIDENCE:-$DATA_ROOT/local-first-live-evidence.json}"

echo "=== local-first live prove ==="
echo "BE_DIR=$BE_DIR"
echo "SPARK=$SPARK"
echo "OCR=$OCR"
echo "DATA_ROOT=$DATA_ROOT"
echo "EVIDENCE=$EVIDENCE"

# Preflight
curl -sS -m 10 "$SPARK/health/ready" | head -c 200; echo
# OCR may reject empty GET — probe with HEAD/GET and accept any non-connection-fail
if ! curl -sS -m 5 -o /dev/null -w "ocr_http=%{http_code}\n" "$OCR" ; then
  echo "WARN: OCR endpoint not reachable at $OCR" >&2
fi

# Refuse Spark OCR as product URL
case "$OCR" in
  */v1/ocr|*/v1/ocr/*)
    echo "ERROR: product OCR must not be Spark /v1/ocr (P5-C4): $OCR" >&2
    exit 2
    ;;
esac

export SHINRAI_LOCAL_FIRST_LIVE=1
export SHINRAI_LOCAL_FIRST=1
export SHINRAI_DATA_ROOT="$DATA_ROOT"
export SHINRAI_SPARK_URL="$SPARK"
export SIL_PRODUCT_OCR_URL="$OCR"
export SHINRAI_LOCAL_FIRST_EVIDENCE="$EVIDENCE"
export SHINRAI_SPARK_EMBED_MODEL="${SHINRAI_SPARK_EMBED_MODEL:-embed}"

cd "$BE_DIR"
if [[ ! -d node_modules ]]; then
  echo "Installing BE deps (first run)…"
  npm ci --ignore-scripts 2>/dev/null || npm install --ignore-scripts
fi

node --experimental-strip-types tests/local-first-ingest.live.mjs
RC=$?

# Copy evidence into repo docs if path under a checkout
DOCS_EVI="$REPO_ROOT/docs/implementation/evidence/local-first-live-h200-$(date -u +%Y-%m-%d).json"
if [[ $RC -eq 0 && -f "$EVIDENCE" && -d "$REPO_ROOT/docs/implementation/evidence" ]]; then
  cp -f "$EVIDENCE" "$DOCS_EVI"
  echo "Copied evidence → $DOCS_EVI"
fi

exit $RC
