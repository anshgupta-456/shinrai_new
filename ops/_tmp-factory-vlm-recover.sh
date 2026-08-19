#!/usr/bin/env bash
# Recover factory-vlm only: drain -> disable -> enable -> flip. Do not touch B1.
set -uo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
DIGEST=sha256:9f4a5a32daf1f3d17f162e24c95018dd17d8c859616cf685e23dfab373c89210
DENC=$(python3 -c "import urllib.parse; print(urllib.parse.quote('$DIGEST', safe=''))")
AH=( -H "Authorization: Bearer $TOKEN" )
OUT=/tmp/factory-vlm-recover
mkdir -p "$OUT"

echo "== pre status =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/v1/status | python3 -c 'import json,sys; d=json.load(sys.stdin);
[print(m) for m in d["models"] if "9f4a" in m["digest"]]; print("aliases", [a for a in d["aliases"] if a["alias"]=="factory-vlm"])'

echo "== drain =="
curl -sS --max-time 60 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/drain" -o "$OUT/drain.json" -w "http=%{http_code}\n" || true
cat "$OUT/drain.json" 2>/dev/null; echo

echo "== disable =="
curl -sS --max-time 60 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/disable" -o "$OUT/disable.json" -w "http=%{http_code}\n" || true
cat "$OUT/disable.json"; echo

echo "== status mid =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/v1/status | python3 -c 'import json,sys; d=json.load(sys.stdin);
[print(m["state"], m["digest"][7:15], m["ready"], m.get("reason"), "lease", m.get("lease")) for m in d["models"]]'

echo "== enable =="
curl -sS --max-time 900 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/enable" -o "$OUT/enable.json" -w "http=%{http_code}\n" || true
head -c 600 "$OUT/enable.json"; echo

echo "== flip =="
curl -sS --max-time 30 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/aliases/factory-vlm/flip" \
  -H 'Content-Type: application/json' -d "{\"new_digest\":\"$DIGEST\"}" -o "$OUT/flip.json" -w "http=%{http_code}\n" || true
cat "$OUT/flip.json"; echo

echo "== listeners =="
ss -lntp | grep -E ':(808[0-9]|8900)\b' || true
ps -eo pid,etime,cmd | grep -E '[l]lama-server.*(8083|qwen35|mmproj)' || true

echo "== status final =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/v1/status | python3 -c 'import json,sys; d=json.load(sys.stdin);
[print(a) for a in d["aliases"] if a["alias"] in ("factory-vlm","genius","embed","rerank")];
[print(m["state"], m["digest"][7:15], "ready", m["ready"], "mem", m["holds_memory"], m.get("reason")) for m in d["models"]]'

echo "== spark generate =="
python3 - <<'PY'
import json, urllib.request, time
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
body=json.dumps({"model":"factory-vlm","prompt":"Say OK","max_tokens":8,"stream":False}).encode()
req=urllib.request.Request("http://127.0.0.1:8900/v1/generate", data=body, headers={"Content-Type":"application/json","Authorization":f"Bearer {TOKEN}"})
t0=time.time()
try:
    with urllib.request.urlopen(req, timeout=90) as r:
        print("http", r.status, "t", round(time.time()-t0,3))
        print(r.read()[:800])
except Exception as e:
    print("ERR", type(e).__name__, e, "t", round(time.time()-t0,3))
PY

echo "== direct engine if up =="
PORT=$(ss -lntp | python3 -c "import sys,re; s=sys.stdin.read();
import subprocess
# find qwen alias process port
")
# Prefer any new llama with mmproj
QPORT=$(ps -eo args | python3 -c "import sys,re; 
for line in sys.stdin:
  if 'mmproj' in line and 'qwen35' in line and '--port' in line:
    m=re.search(r'--port\s+(\d+)', line)
    if m: print(m.group(1)); break
")
echo "qwen_port=$QPORT"
if [[ -n "$QPORT" ]]; then
  python3 - <<PY
import json, urllib.request, time
body=json.dumps({"model":"qwen35-9b-vision","messages":[{"role":"user","content":"Say OK"}],"max_tokens":8,"temperature":0}).encode()
req=urllib.request.Request(f"http://127.0.0.1:$QPORT/v1/chat/completions", data=body, headers={"Content-Type":"application/json"})
t0=time.time()
with urllib.request.urlopen(req, timeout=60) as r:
    print("direct http", r.status, "t", round(time.time()-t0,3))
    print(r.read()[:400])
PY
fi

echo "== log =="
tail -n 50 /tmp/spark-b1.log
echo DONE_RECOVER
