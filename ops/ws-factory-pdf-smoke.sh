#!/usr/bin/env bash
# Smoke-test factory sketch pipeline on one or more PDFs (run on WS).
set -euo pipefail

FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"

summarize() {
  python3 - "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("job_id", d.get("id"))
print("status", d.get("status"))
ir = d.get("ir") or {}
ents = ir.get("entities") or []
holes = [e for e in ents if e.get("kind") == "hole"]
rects = [e for e in ents if e.get("kind") == "rect"]
for r in rects[:2]:
    print("rect", r.get("id"), r.get("width_mm"), "x", r.get("height_mm"))
for h in holes[:10]:
    print("hole", h.get("id"), "d", h.get("diameter_mm"), "@", h.get("center_x_mm"), h.get("center_y_mm"))
print("holes", len(holes))
ops = ir.get("ops") or []
for op in ops[:3]:
    print("op", op.get("kind"), op)
print("clarify", d.get("clarify"))
print("scad_ready", bool(d.get("scad")))
print("errors", d.get("errors"))
PY
}

wait_job() {
  local job_id="$1"
  local out="$2"
  for _ in $(seq 1 90); do
    curl -sS "${FACTORY_URL}/jobs/${job_id}" -o "${out}"
    status="$(python3 -c "import json; print(json.load(open('${out}')).get('status',''))")"
    if [[ "${status}" == "ready" || "${status}" == "needs_clarify" || "${status}" == "failed" ]]; then
      return 0
    fi
    sleep 5
  done
  echo "timeout waiting for ${job_id}" >&2
}

echo "=== RUNTIME ==="
KEY="$(grep -E '^RUNTIME_KEY_FACTORY=' "${HOME}/.shinrai/product.env" | cut -d= -f2- || true)"
if [[ -n "${KEY}" ]]; then
  curl -sS -o /dev/null -w "factory8805:%{http_code}\n" \
    -H "Authorization: Bearer ${KEY}" \
    "http://127.0.0.1:8805/v1/models" || echo "factory8805:fail"
else
  echo "factory8805:no_key"
fi

for pdf in "$@"; do
  echo "=== PROCESS ${pdf} ==="
  out="/tmp/factory-smoke-$(basename "$pdf").json"
  curl -sS -X POST "${FACTORY_URL}/jobs" -F "file=@${pdf}" -o "${out}"
  job_id="$(python3 -c "import json; print(json.load(open('${out}')).get('id',''))")"
  echo "polling ${job_id}..."
  wait_job "${job_id}" "${out}"
  summarize "${out}"
done
