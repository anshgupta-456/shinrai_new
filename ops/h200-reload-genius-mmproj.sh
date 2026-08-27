#!/usr/bin/env bash
# Reload genius with staged mmproj (Education vision path).
# Run ON H200 after: ops/h200-download-gemma26b-mmproj.sh && ops/h200-stage-gemma26b-mmproj.sh
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
GATEWAY="${SPARK_GATEWAY:-http://127.0.0.1:8900}"
PLUGIN="$SPARK_ROOT/models/gemma-4-26b-a4b-qat"

[[ -L "$PLUGIN/mmproj.gguf" || -f "$PLUGIN/mmproj.gguf" ]] || {
  echo "ERROR: mmproj not staged at $PLUGIN/mmproj.gguf" >&2
  exit 1
}

PID="$(pgrep -af 'python -m spark' | grep -v grep | awk '{print $1}' | head -n1)"
[[ -n "$PID" ]] || { echo "ERROR: spark process not found" >&2; exit 1; }
ET="$(tr '\0' '\n' <"/proc/$PID/environ" | sed -n 's/^SHINRAI_SPARK_TOKEN=//p')"
[[ -n "$ET" ]] || { echo "ERROR: SHINRAI_SPARK_TOKEN missing on spark env" >&2; exit 1; }
AUTH=(-H "Authorization: Bearer $ET")
printf '%s' "$ET" > /tmp/spark-token-for-reload
chmod 600 /tmp/spark-token-for-reload

enc() { python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$1"; }

NEW_D="$(python3 -c "from pathlib import Path; import hashlib; print('sha256:'+hashlib.sha256(Path(r'''$PLUGIN/model.yaml''').read_bytes()).hexdigest())")"
echo "NEW_DIGEST=$NEW_D"

echo "== registry scan =="
code="$(curl -sS -o /tmp/registry-scan.json -w '%{http_code}' \
  "${AUTH[@]}" -X POST "$GATEWAY/admin/registry/scan" || true)"
echo "scan_http=$code"
python3 -c 'import json; print(json.dumps(json.load(open("/tmp/registry-scan.json")), indent=2)[:1200])'
[[ "$code" == "200" ]]

echo "== collect digests from admin/status =="
python3 - <<'PY'
import json, re, urllib.request
token = open("/tmp/spark-token-for-reload").read().strip()
req = urllib.request.Request(
    "http://127.0.0.1:8900/admin/status",
    headers={"Authorization": f"Bearer {token}"},
)
status = json.load(urllib.request.urlopen(req, timeout=30))
digests = set(re.findall(r"sha256:[0-9a-f]{64}", json.dumps(status)))
open("/tmp/resident-digests.txt", "w").write("\n".join(sorted(digests)) + ("\n" if digests else ""))
print(f"found_digests={len(digests)}")
for d in sorted(digests):
    print(d)
PY

echo "== disable found digests (force cold load) =="
while IFS= read -r dig; do
  [[ -n "$dig" ]] || continue
  denc="$(enc "$dig")"
  code="$(curl -sS -o "/tmp/disable.json" -w '%{http_code}' --max-time 300 \
    "${AUTH[@]}" -X POST "$GATEWAY/admin/models/${denc}/disable" || true)"
  echo "disable $dig http=$code $(head -c 180 /tmp/disable.json 2>/dev/null || true)"
done < /tmp/resident-digests.txt

# Also disable NEW_D in case a previous enable left it resident without mmproj argv
denc_new="$(enc "$NEW_D")"
code="$(curl -sS -o /tmp/disable-new.json -w '%{http_code}' --max-time 300 \
  "${AUTH[@]}" -X POST "$GATEWAY/admin/models/${denc_new}/disable" || true)"
echo "disable NEW http=$code $(head -c 180 /tmp/disable-new.json 2>/dev/null || true)"

sleep 3
echo "== llama after disable =="
if ps -eo args | grep -E '[l]lama-server.*8082' >/dev/null; then
  echo "WARN: 8082 still up after disable"
  ps -eo args | grep -E '[l]lama-server.*8082' | head -n2
else
  echo "no 8082 server (good)"
fi

echo "== enable $NEW_D =="
code="$(curl -sS -o /tmp/enable-genius-mmproj.json -w '%{http_code}' --max-time 1200 \
  "${AUTH[@]}" -X POST "$GATEWAY/admin/models/${denc_new}/enable" || true)"
echo "enable_http=$code"
python3 -c 'import json; print(json.dumps(json.load(open("/tmp/enable-genius-mmproj.json")), indent=2)[:2000])'
if [[ "$code" != "200" ]] && ! grep -qi already_resident /tmp/enable-genius-mmproj.json 2>/dev/null; then
  echo ENABLE_FAILED
  exit 1
fi

echo "== flip genius alias =="
code="$(curl -sS -o /tmp/flip-genius-mmproj.json -w '%{http_code}' \
  "${AUTH[@]}" -X POST "$GATEWAY/admin/aliases/genius/flip" \
  -H "Content-Type: application/json" \
  -d "{\"new_digest\":\"$NEW_D\"}" || true)"
echo "flip_http=$code"
cat /tmp/flip-genius-mmproj.json; echo
[[ "$code" == "200" ]]

echo "== llama-server argv =="
ps -eo args | grep -E '[l]lama-server.*8082' | head -n2 || true
if ps -eo args | grep -E '[l]lama-server.*8082' | grep -q -- '--mmproj'; then
  echo MMPROJ_IN_ARGV=yes
else
  echo MMPROJ_IN_ARGV=no
  # Debug: show what resolve would emit
  python3 - <<PY
from pathlib import Path
import sys
sys.path.insert(0, str(Path(r'''$SPARK_ROOT''') / "src"))
from spark.models.manifest import load_manifest_file
from spark.plugins.args import resolve_engine_argv
from spark.plugins.artefact import resolve_mmproj_artefact, resolve_model_artefact
m = load_manifest_file(Path(r'''$PLUGIN''') / "model.yaml")
print("manifest.runtime.mmproj", m.runtime.mmproj)
mp = resolve_model_artefact(str(Path(r'''$PLUGIN''')))
mm = resolve_mmproj_artefact(str(Path(r'''$PLUGIN''')), m.runtime.mmproj) if m.runtime.mmproj else None
print("weights", mp)
print("mmproj_path", mm)
argv = resolve_engine_argv(
    m.runtime.runner, mp,
    max_context_per_session=int(m.policy.max_context_per_session),
    max_concurrent_sequences=int(m.policy.max_concurrent_sequences),
    mmproj_path=mm,
)
print("argv", " ".join(argv))
PY
  exit 1
fi

rm -f /tmp/spark-token-for-reload
echo RELOAD_OK
