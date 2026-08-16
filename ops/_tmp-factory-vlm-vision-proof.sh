#!/usr/bin/env bash
# Vision + warm + unknown-alias + KV/inflight probes for Factory VLM.
set -uo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
AH=( -H "Authorization: Bearer $TOKEN" )
OUT=/tmp/factory-vlm-vision-proof
mkdir -p "$OUT"
IMG_DIR="$HOME/ansh/shinrai/shinrai_new/projects/shinrai/factory/eval/corpus/handwritten-sketch/images"
SIMPLE="$IMG_DIR/simple_rect_2d.png"
ENG="$IMG_DIR/ja_plate_t10.png"
# Prefer Spark-managed qwen port from live process
QPORT=$(ps -eo args | python3 -c "
import sys,re
for line in sys.stdin:
  if 'Qwen3.5-9B' in line and '--mmproj' in line and '--port' in line:
    m=re.search(r'--port\\s+(\\d+)', line)
    if m:
      print(m.group(1)); break
")
echo "qwen_port=$QPORT"
[[ -n "$QPORT" ]] || { echo "ERROR: no qwen llama-server"; exit 1; }

python3 - <<PY
import base64, json, time, urllib.request, pathlib, os
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
OUT=pathlib.Path('$OUT')
QPORT='$QPORT'
SIMPLE=pathlib.Path('$SIMPLE')
ENG=pathlib.Path('$ENG')

def b64(p):
    return base64.b64encode(p.read_bytes()).decode('ascii')

def post_json(url, payload, headers=None, timeout=180):
    data=json.dumps(payload).encode()
    hdr={'Content-Type':'application/json'}
    if headers: hdr.update(headers)
    req=urllib.request.Request(url, data=data, headers=hdr)
    t0=time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body=r.read()
            return r.status, round(time.time()-t0,3), body
    except Exception as e:
        return getattr(e,'code',None), round(time.time()-t0,3), str(e).encode()

def chat_vision(path, prompt, tag):
    img='data:image/png;base64,'+b64(path)
    payload={
      'model':'qwen35-9b-vision',
      'messages':[{'role':'user','content':[
        {'type':'text','text':prompt},
        {'type':'image_url','image_url':{'url':img}},
      ]}],
      'max_tokens':120,
      'temperature':0,
    }
    code,t,body=post_json(f'http://127.0.0.1:{QPORT}/v1/chat/completions', payload)
    (OUT/f'{tag}.json').write_bytes(body if isinstance(body,bytes) else body)
    print(f'VISION {tag} http={code} t={t}s bytes={len(body)}')
    try:
        d=json.loads(body)
        msg=d['choices'][0]['message']['content']
        print('  content=', msg[:300].replace('\\n',' '))
        return True, t, msg
    except Exception as e:
        print('  parse_err', e, body[:300])
        return False, t, ''

print('== status before ==')
req=urllib.request.Request('http://127.0.0.1:8900/v1/status', headers={'Authorization':f'Bearer {TOKEN}'})
with urllib.request.urlopen(req, timeout=20) as r:
    status=json.loads(r.read())
(OUT/'status_before.json').write_text(json.dumps(status, indent=2))
for a in status.get('aliases',[]):
    if a['alias'] in ('factory-vlm','genius','embed','rerank'):
        print('alias', a)
for m in status.get('models',[]):
    print(m['state'], m['digest'][7:15], 'ready', m['ready'], 'mem', m['holds_memory'], m.get('reason'))

print('== metrics before ==')
req=urllib.request.Request('http://127.0.0.1:8900/metrics', headers={'Authorization':f'Bearer {TOKEN}'})
with urllib.request.urlopen(req, timeout=20) as r:
    metrics0=r.read().decode()
(OUT/'metrics0.txt').write_text(metrics0)
for line in metrics0.splitlines():
    if 'residency_promotion' in line or 'inflight_requests' in line or 'kv_pool' in line:
        if not line.startswith('#'):
            print(line)

ok1,t1,msg1=chat_vision(SIMPLE, 'Describe this engineering sketch in one short sentence. List any rectangle dimensions if visible.', 'simple')
ok2,t2,msg2=chat_vision(ENG, 'This is a Japanese engineering plate drawing. List material/thickness cues and main plate shape in short English.', 'engineering')

print('== malformed image ==')
payload={
  'model':'qwen35-9b-vision',
  'messages':[{'role':'user','content':[
    {'type':'text','text':'What is in this image?'},
    {'type':'image_url','image_url':{'url':'data:image/png;base64,not-valid-base64!!!'}},
  ]}],
  'max_tokens':32,
  'temperature':0,
}
code,t,body=post_json(f'http://127.0.0.1:{QPORT}/v1/chat/completions', payload, timeout=60)
(OUT/'malformed.json').write_bytes(body if isinstance(body,bytes) else body)
print(f'malformed http={code} t={t}s body={body[:240]!r}')

print('== spark generate warm x2 ==')
for i in (1,2):
    code,t,body=post_json(
      'http://127.0.0.1:8900/v1/generate',
      {'model':'factory-vlm','prompt':'Say OK only.','max_tokens':8,'stream':False},
      headers={'Authorization':f'Bearer {TOKEN}'},
      timeout=90,
    )
    (OUT/f'gen{i}.bin').write_bytes(body if isinstance(body,bytes) else body)
    print(f'gen{i} http={code} t={t}s body={body[:200]!r}')

print('== unknown alias ==')
code,t,body=post_json(
  'http://127.0.0.1:8900/v1/generate',
  {'model':'definitely-not-factory-vlm','prompt':'x','max_tokens':4},
  headers={'Authorization':f'Bearer {TOKEN}'},
  timeout=20,
)
print(f'unknown http={code} t={t}s body={body[:240]!r}')

print('== genius still ok ==')
code,t,body=post_json(
  'http://127.0.0.1:8900/v1/generate',
  {'model':'genius','prompt':'Say OK','max_tokens':8,'stream':False},
  headers={'Authorization':f'Bearer {TOKEN}'},
  timeout=60,
)
print(f'genius http={code} t={t}s body={body[:200]!r}')

print('== metrics after ==')
req=urllib.request.Request('http://127.0.0.1:8900/metrics', headers={'Authorization':f'Bearer {TOKEN}'})
with urllib.request.urlopen(req, timeout=20) as r:
    metrics1=r.read().decode()
(OUT/'metrics1.txt').write_text(metrics1)
for line in metrics1.splitlines():
    if any(k in line for k in ('residency_promotion','inflight_requests','kv_pool','already_ready','unknown_alias','promoted')):
        if not line.startswith('#'):
            print(line)

req=urllib.request.Request('http://127.0.0.1:8900/v1/status', headers={'Authorization':f'Bearer {TOKEN}'})
with urllib.request.urlopen(req, timeout=20) as r:
    status=json.loads(r.read())
(OUT/'status_after.json').write_text(json.dumps(status, indent=2))
print('budget', status.get('budget'))
print('gpu', status.get('gpu'))
print('DONE_VISION', {'simple_ok':ok1,'simple_t':t1,'eng_ok':ok2,'eng_t':t2})
PY
