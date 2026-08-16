#!/usr/bin/env bash
# Lab-only Factory VLM prove script (H200). Not a product gate.
set -euo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
AH="Authorization: Bearer ${TOKEN}"

pkill -f 'fv1.json' 2>/dev/null || true
pkill -f '8900/v1/generate' 2>/dev/null || true
sleep 1

echo "== direct :8083 chat =="
curl -sS --max-time 60 -o /tmp/qwen-direct.json -w "http=%{http_code} t=%{time_total}\n" \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen35-9b-vision","messages":[{"role":"user","content":"Say OK"}],"max_tokens":8,"temperature":0}' \
  http://127.0.0.1:8083/v1/chat/completions || echo "direct_fail=$?"
head -c 600 /tmp/qwen-direct.json || true
echo

echo "== spark factory-vlm generate =="
curl -sS --max-time 90 -o /tmp/fv3.json -w "http=%{http_code} t=%{time_total}\n" \
  -H "$AH" -H 'Content-Type: application/json' \
  -d '{"model":"factory-vlm","prompt":"Say OK","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate || echo "spark_fail=$?"
head -c 600 /tmp/fv3.json || true
echo

echo "== second warm spark generate =="
curl -sS --max-time 90 -o /tmp/fv4.json -w "http=%{http_code} t=%{time_total}\n" \
  -H "$AH" -H 'Content-Type: application/json' \
  -d '{"model":"factory-vlm","prompt":"Say OK again","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate || echo "spark2_fail=$?"
head -c 400 /tmp/fv4.json || true
echo

echo "== unknown alias =="
curl -sS --max-time 15 -o /tmp/unk.json -w "http=%{http_code}\n" \
  -H "$AH" -H 'Content-Type: application/json' \
  -d '{"model":"not-a-real-model","prompt":"x","max_tokens":4}' \
  http://127.0.0.1:8900/v1/generate || true
cat /tmp/unk.json || true
echo

echo "== arbitrary digest =="
curl -sS --max-time 15 -o /tmp/arb.json -w "http=%{http_code}\n" \
  -H "$AH" -H 'Content-Type: application/json' \
  -d '{"model":"sha256:deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef","prompt":"x","max_tokens":4}' \
  http://127.0.0.1:8900/v1/generate || true
head -c 300 /tmp/arb.json || true
echo

echo "== status =="
curl -sS --max-time 15 -H "$AH" http://127.0.0.1:8900/v1/status | python3 - <<'PY'
import json,sys
d=json.load(sys.stdin)
for a in d.get("aliases",[]):
    if a.get("alias") in ("factory-vlm","genius","embed","rerank"):
        print("alias", a)
for m in d.get("models",[]):
    print("model", m.get("state"), str(m.get("digest",""))[:24], "ready", m.get("ready"), "mem", m.get("holds_memory"))
PY

echo "== listeners =="
ss -lntp 2>/dev/null | grep -E ':(808[0-9]|8900)\b' || true

echo "== metrics promotions =="
curl -sS --max-time 10 -H "$AH" http://127.0.0.1:8900/metrics 2>/dev/null \
  | grep -E 'residency_promotion|already_ready' | head -40 || true

echo DONE
