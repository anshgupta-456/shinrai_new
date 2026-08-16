#!/usr/bin/env bash
# KV / inflight / cancel probe for factory-vlm (lab).
set -uo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
OUT=/tmp/factory-vlm-kv-cancel
mkdir -p "$OUT"

python3 - <<'PY'
import json, time, urllib.request, threading, http.client
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
OUT='/tmp/factory-vlm-kv-cancel'
DIGEST='sha256:9f4a5a32daf1f3d17f162e24c95018dd17d8c859616cf685e23dfab373c89210'

def metrics():
    req=urllib.request.Request('http://127.0.0.1:8900/metrics', headers={'Authorization':f'Bearer {TOKEN}'})
    with urllib.request.urlopen(req, timeout=15) as r:
        text=r.read().decode()
    out={}
    for line in text.splitlines():
        if line.startswith('#') or not line.strip():
            continue
        if 'inflight_requests' in line or 'kv_pool' in line or 'residency_promotion' in line:
            out[line]=True
    return text

def status():
    req=urllib.request.Request('http://127.0.0.1:8900/v1/status', headers={'Authorization':f'Bearer {TOKEN}'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def inflight_from(metrics_text):
    for line in metrics_text.splitlines():
        if 'spark_plugins_inflight_requests{' in line and DIGEST[:20] in line:
            return float(line.rsplit(' ',1)[-1])
    return None

m0=metrics()
open(f'{OUT}/metrics0.txt','w').write(m0)
print('inflight_before', inflight_from(m0))
print('status_dispatch', status().get('dispatch'))

# Cancel mid-stream: open SSE then close socket early.
conn=http.client.HTTPConnection('127.0.0.1',8900,timeout=30)
body=json.dumps({'model':'factory-vlm','prompt':'Write a long detailed essay about steel plates. '*20,'max_tokens':256,'stream':True})
headers={'Authorization':f'Bearer {TOKEN}','Content-Type':'application/json','Connection':'close'}
t0=time.time()
conn.request('POST','/v1/generate', body=body, headers=headers)
resp=conn.getresponse()
# read a couple chunks then abort
got=resp.read(120)
conn.close()
print('cancel_probe http', resp.status, 't', round(time.time()-t0,3), 'got', got[:80])
time.sleep(1.0)
m1=metrics()
open(f'{OUT}/metrics1.txt','w').write(m1)
print('inflight_after_cancel', inflight_from(m1))
print('status_dispatch_after', status().get('dispatch'))

# Normal complete + check inflight returns 0
body=json.dumps({'model':'factory-vlm','prompt':'Say OK','max_tokens':8,'stream':False}).encode()
req=urllib.request.Request('http://127.0.0.1:8900/v1/generate', data=body, headers={'Authorization':f'Bearer {TOKEN}','Content-Type':'application/json'})
t0=time.time()
with urllib.request.urlopen(req, timeout=60) as r:
    data=r.read()
print('complete http', r.status, 't', round(time.time()-t0,3), data[:120])
time.sleep(0.5)
m2=metrics()
open(f'{OUT}/metrics2.txt','w').write(m2)
print('inflight_after_complete', inflight_from(m2))
st=status()
print('models',[ (m['digest'][7:15], m['state'], m['ready'], m.get('reason')) for m in st['models'] ])
print('DONE_KV_CANCEL')
PY

echo "== engine identity =="
ps -eo pid,etime,cmd | grep -E '[l]lama-server.*(8083|qwen35|mmproj)' || true
ss -lntp | grep -E ':(808[0-9]|8900)\b' || true
echo "== configured memory from spark cmdline =="
tr '\0' '\n' < /proc/$(pgrep -f 'python -m spark$' | head -1)/environ 2>/dev/null | grep SPARK_MEMORY || true
