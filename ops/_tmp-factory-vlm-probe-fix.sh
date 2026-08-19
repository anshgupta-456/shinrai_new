#!/usr/bin/env bash
set -uo pipefail
OUT=/tmp/factory-vlm-probe
mkdir -p "$OUT"

echo "== native /completion =="
python3 - <<'PY'
import json, urllib.request, time
body=json.dumps({"prompt":"Say OK","n_predict":8,"stream":False}).encode()
req=urllib.request.Request("http://127.0.0.1:8083/completion", data=body, headers={"Content-Type":"application/json"})
t0=time.time()
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        data=r.read()
        print("http", r.status, "t", round(time.time()-t0,3))
        print(data[:500])
except Exception as e:
    print("ERR", type(e), e, "t", round(time.time()-t0,3))
PY

echo "== openai /v1/completions =="
python3 - <<'PY'
import json, urllib.request, time
body=json.dumps({"model":"qwen35-9b-vision","prompt":"Say OK","max_tokens":8,"stream":False}).encode()
req=urllib.request.Request("http://127.0.0.1:8083/v1/completions", data=body, headers={"Content-Type":"application/json"})
t0=time.time()
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        data=r.read()
        print("http", r.status, "t", round(time.time()-t0,3))
        print(data[:500])
except Exception as e:
    print("ERR", type(e), e, "t", round(time.time()-t0,3))
PY

echo "== openai chat =="
python3 - <<'PY'
import json, urllib.request, time
body=json.dumps({"model":"qwen35-9b-vision","messages":[{"role":"user","content":"Say OK"}],"max_tokens":8,"temperature":0}).encode()
req=urllib.request.Request("http://127.0.0.1:8083/v1/chat/completions", data=body, headers={"Content-Type":"application/json"})
t0=time.time()
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        data=r.read()
        print("http", r.status, "t", round(time.time()-t0,3))
        print(data[:500])
except Exception as e:
    print("ERR", type(e), e, "t", round(time.time()-t0,3))
PY

echo "== disable/enable clean VLM only =="
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
DIGEST=sha256:9f4a5a32daf1f3d17f162e24c95018dd17d8c859616cf685e23dfab373c89210
DENC=$(python3 -c "import urllib.parse; print(urllib.parse.quote('$DIGEST', safe=''))")
# Kill ONLY the factory-vlm llama-server (8083), not B1
PID=$(ss -lntp | python3 -c "import sys,re; s=sys.stdin.read(); m=re.search(r':8083\b.*?pid=(\d+)', s); print(m.group(1) if m else '')")
echo "vlm_pid=$PID"
if [[ -n "$PID" ]]; then
  kill "$PID" || true
  sleep 2
  ss -lntp | grep 8083 || echo "8083 closed"
fi
curl -sS --max-time 60 -H "Authorization: Bearer $TOKEN" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/disable" -o "$OUT/disable.json" -w "disable_http=%{http_code}\n" || true
cat "$OUT/disable.json"; echo
sleep 1
curl -sS --max-time 900 -H "Authorization: Bearer $TOKEN" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/enable" -o "$OUT/enable.json" -w "enable_http=%{http_code}\n" || true
head -c 400 "$OUT/enable.json"; echo
curl -sS --max-time 30 -H "Authorization: Bearer $TOKEN" -X POST "http://127.0.0.1:8900/admin/aliases/factory-vlm/flip" -H 'Content-Type: application/json' -d "{\"new_digest\":\"$DIGEST\"}" -o "$OUT/flip.json" -w "flip_http=%{http_code}\n" || true
cat "$OUT/flip.json"; echo

echo "== new listener =="
ss -lntp | grep -E ':(808[0-9]|8900)\b' || true
ps -eo pid,etime,cmd | grep -E '[l]lama-server' 

echo "== spark generate factory-vlm after clean reload =="
python3 - <<'PY'
import json, urllib.request, time
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
body=json.dumps({"model":"factory-vlm","prompt":"Say OK","max_tokens":8,"stream":False}).encode()
req=urllib.request.Request(
    "http://127.0.0.1:8900/v1/generate",
    data=body,
    headers={"Content-Type":"application/json","Authorization":f"Bearer {TOKEN}"},
)
t0=time.time()
try:
    with urllib.request.urlopen(req, timeout=90) as r:
        data=r.read()
        print("http", r.status, "t", round(time.time()-t0,3))
        print(data[:800])
except Exception as e:
    print("ERR", type(e).__name__, e, "t", round(time.time()-t0,3))
PY

echo "== status =="
curl -sS --max-time 15 -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8900/v1/status | python3 -c 'import json,sys; d=json.load(sys.stdin); print("pending", d.get("dispatch"));
[print(m["state"], m["digest"][7:15], m["ready"], m.get("reason")) for m in d["models"]]'

echo "== log tail =="
tail -n 40 /tmp/spark-b1.log
echo DONE_PROBE
