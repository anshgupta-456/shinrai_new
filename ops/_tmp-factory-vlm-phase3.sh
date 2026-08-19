#!/usr/bin/env bash
set -uo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
AH=( -H "Authorization: Bearer ${TOKEN}" )
OUT=/tmp/factory-vlm-validate-phase3
mkdir -p "$OUT"

echo "== status =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/v1/status -o "$OUT/status.json"
python3 - <<'PY'
import json
d=json.load(open("/tmp/factory-vlm-validate-phase3/status.json"))
print("spark", d.get("spark"))
print("queues", d.get("queues"))
print("dispatch", d.get("dispatch"))
for m in d["models"]:
    print(m["state"], m["digest"][7:15], "ready", m["ready"], "mem", m["holds_memory"], "reason", m.get("reason"), "lease", m.get("lease"))
PY

echo "== direct 8083 text =="
curl -sS --max-time 60 -H 'Content-Type: application/json' \
  -d '{"model":"qwen35-9b-vision","messages":[{"role":"user","content":"Say OK"}],"max_tokens":8,"temperature":0}' \
  http://127.0.0.1:8083/v1/chat/completions -o "$OUT/direct.json" -w "http=%{http_code} t=%{time_total}\n" || echo direct_fail=$?
head -c 500 "$OUT/direct.json"; echo

echo "== spark genius generate =="
curl -sS --max-time 60 "${AH[@]}" -H 'Content-Type: application/json' \
  -d '{"model":"genius","prompt":"Say OK","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate -o "$OUT/genius.json" -w "http=%{http_code} t=%{time_total}\n" || echo genius_fail=$?
head -c 400 "$OUT/genius.json"; echo

echo "== spark factory-vlm generate short timeout =="
curl -sS --max-time 30 "${AH[@]}" -H 'Content-Type: application/json' \
  -d '{"model":"factory-vlm","prompt":"Say OK","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate -o "$OUT/fv.json" -w "http=%{http_code} t=%{time_total}\n" || echo fv_fail=$?
ls -la "$OUT/fv.json" 2>/dev/null || true
head -c 400 "$OUT/fv.json" 2>/dev/null; echo

echo "== spark log tail =="
tail -n 80 /tmp/spark-b1.log | sed -n '1,80p'

echo "== engine log? =="
ls -la /tmp/spark-engine* 2>/dev/null || true
# check if second 8083 exists
ss -lntp | grep 8083 || true
ps -eo pid,etime,cmd | grep -E '[l]lama-server' 

echo "== metrics inflight =="
curl -sS --max-time 10 "${AH[@]}" http://127.0.0.1:8900/metrics | grep -E 'inflight|queue|admission|generate' | head -40 || true

echo DONE_PHASE3
