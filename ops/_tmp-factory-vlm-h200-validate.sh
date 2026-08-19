#!/usr/bin/env bash
# Lab-only Factory VLM H200 validation. Not a product gate.
set -euo pipefail

TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
if [[ -z "${SHINRAI_SPARK_TOKEN:-}" && -f "${HOME}/.shinrai/spark-dev-tokens.txt" ]]; then
  TOKEN="$(head -n1 "${HOME}/.shinrai/spark-dev-tokens.txt" | cut -d: -f1)"
fi
AH=( -H "Authorization: Bearer ${TOKEN}" )
OUT="/tmp/factory-vlm-validate-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
echo "OUT=$OUT token_len=${#TOKEN}"

echo "== spark status =="
curl -sS --max-time 20 "${AH[@]}" http://127.0.0.1:8900/v1/status -o "$OUT/status.json" -w "http=%{http_code}\n"
python3 - <<PY
import json
from pathlib import Path
out=Path("$OUT")
d=json.loads((out/"status.json").read_text())
(out/"status.pretty.json").write_text(json.dumps(d, indent=2, sort_keys=True))
if "aliases" not in d:
    print("STATUS_ERR", d)
else:
    for a in d.get("aliases", []):
        if a.get("alias") in ("factory-vlm","genius","embed","rerank"):
            print("ALIAS", a.get("alias"), "digest=", str(a.get("digest",""))[:64], "state=", a.get("state"), "tier=", a.get("tier") or a.get("residency_tier"))
            print("  raw=", json.dumps(a)[:400])
    print("MODELS")
    for m in d.get("models", []):
        print(json.dumps({k:m.get(k) for k in (
            "state","digest","ready","holds_memory","generation","engine_state",
            "request_path_residency","inflight","tier","residency_class",
            "weight_bytes","kv_reserved_bytes","alias","plugin_name","served_name",
            "port","engine_port","pid"
        )}, sort_keys=True))
    print("GPU", json.dumps(d.get("gpu"), sort_keys=True)[:1000])
    for k in ("kv","resources","admission","ledger","memory","budget"):
        if k in d:
            print(k.upper(), json.dumps(d[k], sort_keys=True)[:1000])
    print("TOP_KEYS", sorted(d.keys()))
PY

echo "== listeners =="
ss -lntp 2>/dev/null | grep -E ':(808[0-9]|8900|8910)\b' || true

echo "== factory-vlm engine cmdline =="
ps -eo pid,ppid,cmd | grep -E '[l]lama-server.*8083|[l]lama-server.*qwen35|[l]lama-server.*mmproj' || true
tr '\0' ' ' < /proc/2859973/cmdline 2>/dev/null; echo
ls -l /proc/2859973/cwd 2>/dev/null || true

echo "== engine models =="
curl -sS --max-time 10 http://127.0.0.1:8083/v1/models -o "$OUT/engine-models.json" -w "http=%{http_code}\n" || true
head -c 500 "$OUT/engine-models.json"; echo

echo "== metrics snapshot =="
curl -sS --max-time 15 "${AH[@]}" http://127.0.0.1:8900/metrics -o "$OUT/metrics1.txt" -w "http=%{http_code}\n" || true
grep -E 'residency_promotion|already_ready|kv_|inflight|resident' "$OUT/metrics1.txt" | head -80 || true

echo "== digests =="
sha256sum "$HOME/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf" "$HOME/models/qwen35-9b/mmproj-F16.gguf"
python3 - <<'PY'
from pathlib import Path
import hashlib
p=Path.home()/"ansh/shinrai/shinrai_new/projects/spark/models/qwen35-9b-vision/model.yaml"
print("manifest_digest", "sha256:"+hashlib.sha256(p.read_bytes()).hexdigest())
print("weights_link", (p.parent/"weights.gguf").resolve())
print("mmproj_link", (p.parent/"mmproj.gguf").resolve())
PY

echo "== nvidia (may fail) =="
nvidia-smi --query-gpu=index,name,memory.total,memory.used,memory.free,utilization.gpu --format=csv 2>&1 | tee "$OUT/nvidia.txt" || true
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv 2>&1 | tee -a "$OUT/nvidia.txt" || true

echo "DONE_PHASE1 $OUT"
