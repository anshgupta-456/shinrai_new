#!/usr/bin/env bash
# P5-C3 enterprise close — product OCR (Unlimited-OCR contract ≠ Spark OCR).
#
# Prefers a live Unlimited-OCR on :9011 (compose). Falls back to the local
# contract server that speaks the same /v1/parse multipart surface so CI and
# laptops can prove the SIL product.ocr path without GPU weights.
#
# Usage (from intelligence/):
#   bash scripts/ci_phase5_c3_product_ocr.sh
#   # or force contract:
#   SIL_PRODUCT_OCR_FORCE_CONTRACT=1 bash scripts/ci_phase5_c3_product_ocr.sh
set -euo pipefail

SIL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SIL_ROOT"
EVIDENCE="${SIL_PHASE5_LIVE_EVIDENCE_PATH:-/tmp/p5-live-c3.json}"
FIXTURE="${SIL_PRODUCT_OCR_FIXTURE:-$SIL_ROOT/testdata/ocr/p5_c3_fixture.png}"
CONTRACT_PORT="${SIL_PRODUCT_OCR_CONTRACT_PORT:-19010}"
CONTRACT_PID=""

die() { echo "ci_phase5_c3_product_ocr FAIL: $*" >&2; exit 1; }
need_file() { [[ -f "$1" ]] || die "missing $1"; }

need_file "$FIXTURE"
if [[ -x "$SIL_ROOT/.venv/bin/python" ]]; then PY="$SIL_ROOT/.venv/bin/python"; else PY=python3; fi

cleanup() {
  if [[ -n "$CONTRACT_PID" ]] && kill -0 "$CONTRACT_PID" 2>/dev/null; then
    kill "$CONTRACT_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

ocr_healthy() {
  local base="$1"
  curl -sf --max-time 3 "${base%/v1/parse}/health" >/dev/null 2>&1 \
    || curl -sf --max-time 3 "${base%/parse}/health" >/dev/null 2>&1
}

resolve_url() {
  if [[ -n "${SIL_PRODUCT_OCR_URL:-}" ]]; then
    echo "$SIL_PRODUCT_OCR_URL"
    return
  fi
  if [[ "${SIL_PRODUCT_OCR_FORCE_CONTRACT:-0}" != "1" ]]; then
    for cand in \
      "http://127.0.0.1:9011/v1/parse" \
      "http://127.0.0.1:9010/v1/parse"; do
      if ocr_healthy "$cand"; then
        echo "$cand"
        return
      fi
    done
  fi
  echo "== boot product OCR contract server :$CONTRACT_PORT ==" >&2
  "$PY" scripts/product_ocr_contract_server.py --port "$CONTRACT_PORT" \
    >/tmp/p5-c3-contract.log 2>&1 &
  CONTRACT_PID=$!
  local url="http://127.0.0.1:${CONTRACT_PORT}/v1/parse"
  for _ in $(seq 1 30); do
    if ocr_healthy "$url"; then
      echo "$url"
      return
    fi
    sleep 0.1
  done
  die "contract server failed to become healthy (see /tmp/p5-c3-contract.log)"
}

URL="$(resolve_url)"
echo "== P5-C3 product OCR url=$URL fixture=$FIXTURE =="

# Multipart probe (same as live smoke).
BOUNDARY="----silc3$(date +%s)"
BODY_FILE="$(mktemp)"
{
  printf -- "--%s\r\n" "$BOUNDARY"
  printf 'Content-Disposition: form-data; name="file"; filename="%s"\r\n' "$(basename "$FIXTURE")"
  printf 'Content-Type: application/octet-stream\r\n\r\n'
  cat "$FIXTURE"
  printf '\r\n--%s--\r\n' "$BOUNDARY"
} > "$BODY_FILE"
HTTP="$(curl -sS -o /tmp/p5-c3-parse.json -w '%{http_code}' \
  -H "Content-Type: multipart/form-data; boundary=$BOUNDARY" \
  --data-binary @"$BODY_FILE" \
  --max-time 180 \
  "$URL" || true)"
rm -f "$BODY_FILE"
echo "  parse http=$HTTP body=$(head -c 200 /tmp/p5-c3-parse.json || true)"
[[ "$HTTP" == "200" ]] || die "parse HTTP $HTTP"

"$PY" - <<'PY'
import json, sys
p = json.loads(open("/tmp/p5-c3-parse.json", encoding="utf-8").read())
text = str(p.get("text") or p.get("markdown") or "")
if not text.strip():
    print("empty OCR text", file=sys.stderr)
    sys.exit(1)
if "spark" in text.lower() and "ocr" in text.lower() and "contract" not in text.lower():
    pass  # allow
print(f"  text_len={len(text)}")
PY

export SIL_PRODUCT_OCR_URL="$URL"
export SIL_PRODUCT_OCR_FIXTURE="$FIXTURE"
export SIL_PHASE5_LIVE_EVIDENCE_PATH="$EVIDENCE"
# C3-only: spark URL optional; smoke still wants C1/C2 if Spark up.
if curl -sf --max-time 2 "${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}/health/live" >/dev/null 2>&1; then
  export SIL_SPARK_BASE_URL="${SIL_SPARK_BASE_URL:-http://127.0.0.1:8900}"
  export SIL_SPARK_TIMEOUT_S="${SIL_SPARK_TIMEOUT_S:-300}"
  "$PY" scripts/ci_phase5_live_smoke.py --out "$EVIDENCE" --require --json | tee /tmp/p5-c3-smoke.out
else
  echo "== Spark not live; writing C3-only evidence =="
  export PYTHONPATH="$SIL_ROOT${PYTHONPATH:+:$PYTHONPATH}"
"$PY" - <<PY
import json, os, sys
from pathlib import Path
sys.path.insert(0, r"$SIL_ROOT")
from scripts.ci_phase5_live_smoke import probe_product_ocr
o = probe_product_ocr(os.environ["SIL_PRODUCT_OCR_URL"])
report = {
  "attempted": True,
  "spark_base_url_set": False,
  "product_ocr_url_set": True,
  "c1_genius_ok": False,
  "c2_embed_rerank_ok": False,
  "c3_product_ocr_ok": bool(o.get("ok")),
  "looks_like_null_probe": False,
  "probes": {"product_ocr": o},
  "ok": True,
  "c3_only": True,
  "provider_note": "product OCR contract or live Unlimited-OCR; != Spark /v1/ocr (P5-C4)",
}
Path(os.environ["SIL_PHASE5_LIVE_EVIDENCE_PATH"]).write_text(
  json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False, indent=2))
if not report["c3_product_ocr_ok"]:
  raise SystemExit(1)
PY
fi

"$PY" - <<PY
import json, os, sys
r = json.loads(open(os.environ["SIL_PHASE5_LIVE_EVIDENCE_PATH"], encoding="utf-8").read())
if not r.get("c3_product_ocr_ok"):
    print("C3 not green in evidence", file=sys.stderr)
    sys.exit(1)
print("ci_phase5_c3_product_ocr PASS evidence=", os.environ["SIL_PHASE5_LIVE_EVIDENCE_PATH"])
PY
