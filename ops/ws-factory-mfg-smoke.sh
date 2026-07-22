#!/usr/bin/env bash
# Smoke: Factory manufacturing export lane (CadQuery STEP + DXF + compile sidecar).
set -euo pipefail

FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
COMPILE_URL="${COMPILE_URL:-http://127.0.0.1:8422}"
SAMPLE_ID="${SAMPLE_ID:-ja_plate_t10}"
FAIL=0

check() {
  local name="$1"
  shift
  if "$@"; then
    echo "PASS $name"
  else
    echo "FAIL $name"
    FAIL=1
  fi
}

set +e

echo "=== HEALTH ==="
check "factory-api" curl -sf "${FACTORY_URL}/health" >/dev/null
check "factory-compile" curl -sf "${COMPILE_URL}/health" >/dev/null

echo "=== SAMPLE JOB ${SAMPLE_ID} ==="
OUT="/tmp/factory-mfg-smoke.json"
curl -sf -X POST "${FACTORY_URL}/samples/${SAMPLE_ID}/job" -o "${OUT}"
JOB_ID="$(python3 -c "import json; print(json.load(open('${OUT}'))['id'])")"
echo "job_id=${JOB_ID}"

for _ in $(seq 1 60); do
  curl -sf "${FACTORY_URL}/jobs/${JOB_ID}" -o "${OUT}"
  ST="$(python3 -c "import json; print(json.load(open('${OUT}'))['status'])")"
  echo "poll status=${ST}"
  if [[ "${ST}" == "ready" || "${ST}" == "needs_clarify" || "${ST}" == "failed" ]]; then
    break
  fi
  sleep 3
done

python3 - "${OUT}" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("status", d.get("status"))
print("step_available", d.get("step_available"))
print("dxf_available", d.get("dxf_available"))
print("errors", d.get("errors"))
PY

ST="$(python3 -c "import json; print(json.load(open('${OUT}'))['status'])")"
if [[ "${ST}" != "ready" ]]; then
  echo "FAIL job not ready: ${ST}"
  exit 1
fi

STEP_OK=0
DXF_OK=0
CQ_OK=0
if curl -sf "${FACTORY_URL}/jobs/${JOB_ID}/step" -o "/tmp/model.step" && [[ $(wc -c </tmp/model.step) -gt 100 ]]; then
  STEP_OK=1
fi
if curl -sf "${FACTORY_URL}/jobs/${JOB_ID}/dxf" -o "/tmp/profile.dxf" && [[ $(wc -c </tmp/profile.dxf) -gt 50 ]]; then
  DXF_OK=1
fi
if curl -sf "${FACTORY_URL}/jobs/${JOB_ID}/cadquery" -o "/tmp/build.py" && grep -q cadquery /tmp/build.py; then
  CQ_OK=1
fi

check "step-download" test "${STEP_OK}" -eq 1
check "dxf-download" test "${DXF_OK}" -eq 1
check "cadquery-download" test "${CQ_OK}" -eq 1

if [[ "${FAIL}" -ne 0 ]]; then
  echo "=== SMOKE FAILED ==="
  exit 1
fi
echo "=== SMOKE OK ==="
