#!/usr/bin/env bash
# Phase 2: re-promote factory-vlm if ABSENT, warm generates, vision probes.
set -euo pipefail
TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "${HOME}/.shinrai/spark-dev-tokens.txt" ]]; then
  TOKEN="$(head -n1 "${HOME}/.shinrai/spark-dev-tokens.txt" | cut -d: -f1)"
fi
AH=( -H "Authorization: Bearer ${TOKEN}" )
OUT="/tmp/factory-vlm-validate-phase2"
mkdir -p "$OUT"
DIGEST="sha256:9f4a5a32daf1f3d17f162e24c95018dd17d8c859616cf685e23dfab373c89210"
DENC="$(python3 -c "import urllib.parse; print(urllib.parse.quote('$DIGEST', safe=''))")"

echo "== pre status =="
curl -sS --max-time 20 "${AH[@]}" http://127.0.0.1:8900/v1/status -o "$OUT/status0.json"
python3 - <<PY
import json
from pathlib import Path
d=json.load(open("$OUT/status0.json"))
for m in d["models"]:
    if m["digest"].startswith("sha256:9f4a"):
        print("factory-vlm model", m)
for a in d["aliases"]:
    if a["alias"]=="factory-vlm":
        print("alias", a)
print("budget", d.get("budget"))
PY

STATE="$(python3 -c "import json; d=json.load(open('$OUT/status0.json'));
print(next(m['state'] for m in d['models'] if m['digest'].startswith('sha256:9f4a')))")"
echo "factory_state=$STATE"

if [[ "$STATE" != "ready" ]]; then
  echo "== enable (re-promote) =="
  curl -sS --max-time 900 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/models/${DENC}/enable" \
    -o "$OUT/enable.json" -w "http=%{http_code}\n" || true
  head -c 800 "$OUT/enable.json"; echo
  echo "== flip =="
  curl -sS --max-time 60 "${AH[@]}" -X POST "http://127.0.0.1:8900/admin/aliases/factory-vlm/flip" \
    -H 'Content-Type: application/json' \
    -d "{\"new_digest\":\"$DIGEST\"}" \
    -o "$OUT/flip.json" -w "http=%{http_code}\n" || true
  cat "$OUT/flip.json"; echo
fi

echo "== status after =="
curl -sS --max-time 20 "${AH[@]}" http://127.0.0.1:8900/v1/status -o "$OUT/status1.json"
python3 - <<PY
import json
d=json.load(open("$OUT/status1.json"))
for m in d["models"]:
    short=m["digest"][7:15]
    print(m["state"], short, "ready", m["ready"], "mem", m["holds_memory"], "gen", m["generation"], "reason", m.get("reason"))
print("budget pools", json.dumps(d.get("budget"), indent=2)[:2000])
PY

echo "== metrics before generate =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/metrics -o "$OUT/metrics0.txt"
grep -E 'already_ready|promoted|unknown_alias|inflight|kv_lease|kv_pool' "$OUT/metrics0.txt" | head -60 || true

echo "== spark generate #1 factory-vlm =="
curl -sS --max-time 120 "${AH[@]}" -H 'Content-Type: application/json' \
  -d '{"model":"factory-vlm","prompt":"Say OK only.","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate -o "$OUT/gen1.json" -w "http=%{http_code} t=%{time_total}\n" || echo fail=$?
head -c 600 "$OUT/gen1.json"; echo

echo "== spark generate #2 warm =="
curl -sS --max-time 120 "${AH[@]}" -H 'Content-Type: application/json' \
  -d '{"model":"factory-vlm","prompt":"Say OK again.","max_tokens":8,"stream":false}' \
  http://127.0.0.1:8900/v1/generate -o "$OUT/gen2.json" -w "http=%{http_code} t=%{time_total}\n" || echo fail=$?
head -c 400 "$OUT/gen2.json"; echo

echo "== unknown alias =="
curl -sS --max-time 20 "${AH[@]}" -H 'Content-Type: application/json' \
  -d '{"model":"not-a-real-factory-alias","prompt":"x","max_tokens":4}' \
  http://127.0.0.1:8900/v1/generate -o "$OUT/unk.json" -w "http=%{http_code}\n" || true
cat "$OUT/unk.json"; echo

echo "== metrics after =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/metrics -o "$OUT/metrics1.txt"
grep -E 'already_ready|promoted|unknown_alias|inflight_requests|kv_' "$OUT/metrics1.txt" | head -80 || true

echo "== status final =="
curl -sS --max-time 20 "${AH[@]}" http://127.0.0.1:8900/v1/status -o "$OUT/status2.json"
python3 - <<PY
import json
d=json.load(open("$OUT/status2.json"))
for a in d["aliases"]:
    if a["alias"] in ("factory-vlm","genius","embed","rerank"):
        print("alias", a)
for m in d["models"]:
    print(m["state"], m["digest"][:24], "ready", m["ready"], "mem", m["holds_memory"])
print("budget", json.dumps(d.get("budget"))[:1500])
PY

echo "== listeners =="
ss -lntp | grep -E ':(808[0-9]|8900)\b' || true
ps -eo pid,ppid,cmd | grep -E '[l]lama-server.*8083' || true
echo DONE_PHASE2
