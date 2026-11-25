#!/usr/bin/env bash
# shinrai-factory-on-box.sh — run the WHOLE Factory (API :8420 · render :8421 · compile
# :8422) on the model box, next to the models it talks to, from the working tree.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WHY. Factory is CPU-only but chatty: every job makes dozens of calls to the VLM (:8009),
# the ingest sidecar (:8209) and PaddleOCR (:8829). Run on the laptop, each call crosses an
# SSH tunnel that drops; run on the box they are loopback. The laptop keeps Core + FE and
# reaches Factory through ONE forward (8420), see ops/shinrai-laptop-plane-up.sh.
#
# WHAT IT FIXES (found 2026-10-21). The Factory containers on the box were built from
# 2026-09-16 source and every model URL in ~/temp_data/factory.env pointed at
# ai-ws.tail6d4e59.ts.net:8443 — unreachable from the box. The container was up and
# healthy and could not read a drawing.
#
# Usage (Git Bash, repo root):
#   SHINRAI_MODEL_HOST=user@box bash ops/shinrai-factory-on-box.sh
#   ... --status      # health + wiring check only, change nothing
#   ... --no-build    # reuse images, just recreate with fresh env
#   SHINRAI_FACTORY_UOCR=1 ...   # also point Factory at Unlimited-OCR (:9011); off by default
#
# Idempotent. Job data lives in the docker volume temp_data_factory-jobs-data and is kept.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# The box is configuration, never a constant: SHINRAI_MODEL_HOST, else the one the plane script saved.
HOST="${SHINRAI_MODEL_HOST:-$(cat "$HOME/.shinrai/model-host" 2>/dev/null)}"
[[ -n "$HOST" ]] || { echo "set SHINRAI_MODEL_HOST=user@host (the GPU box), or save it in ~/.shinrai/model-host" >&2; exit 2; }
BOXDIR='$HOME/temp_data'          # expanded on the box
MODE=up; BUILD=1
for a in "$@"; do
  case "$a" in
    --status) MODE=status ;;
    --no-build) BUILD=0 ;;
    -h|--help) sed -n 2,22p "$0"; exit 0 ;;
    *) echo "unknown arg: $a" >&2; exit 2 ;;
  esac
done
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST")

# The wiring check runs INSIDE the container: it asks the process that has to use each
# URL whether it can reach it. A port nothing serves is a FAIL line by name.
wiring_check() {
  "${SSH[@]}" 'docker exec -i td-api python -' <<'PYEOF'
import os, sys, urllib.request
def get(url, t=8):
    try:
        with urllib.request.urlopen(url, timeout=t) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception as e: return f"{type(e).__name__}"
def base(u): return u.rstrip("/")
checks = [
  ("render",   base(os.environ["FACTORY_RENDER_URL"]) + "/health"),
  ("compile",  base(os.environ["FACTORY_COMPILE_URL"]) + "/health"),
  ("ingest",   base(os.environ["FACTORY_INGEST_URL"]) + "/health"),
  ("ocr",      base(os.environ["FACTORY_DIRECT_OCR_URL"]) + "/health"),
  *([("uocr", base(os.environ["FACTORY_UNLIMITED_OCR_URL"]) + "/health")]
    if not os.environ["FACTORY_UNLIMITED_OCR_URL"].startswith("http://127.0.0.1") else []),
  ("vlm",      base(os.environ["FACTORY_QWEN9B_VL_URL"]) + "/models"),
  ("genius",   base(os.environ["FACTORY_GENIUS_URL"]) + "/models"),
  ("qa",       base(os.environ["FACTORY_QA_URL"]) + "/models"),
  ("designer", base(os.environ["FACTORY_DESIGNER_URL"]) + "/models"),
  ("conductor",base(os.environ["FACTORY_CONDUCTOR_URL"]) + "/models"),
]
bad = 0
for name, url in checks:
    s = get(url)
    ok = s == 200
    bad += not ok
    print(f"  [{'ok' if ok else 'FAIL'}] {name:9s} {url} -> {s}")
sys.exit(1 if bad else 0)
PYEOF
}

if [[ "$MODE" == status ]]; then
  "${SSH[@]}" 'docker ps --filter name=td- --format "  {{.Names}}  {{.Status}}  {{.Ports}}"'
  wiring_check; exit $?
fi

echo "== 1. pack the working tree"
PACK="$(mktemp -d)/factory-src.tgz"
( cd "$ROOT" && tar czf "$PACK" \
    --exclude='__pycache__' --exclude='*.pyc' --exclude='.venv' --exclude='node_modules' \
    --exclude='.pytest_cache' \
    projects/shinrai/factory/render projects/shinrai/factory/compile \
    projects/shinrai/factory/kernel projects/shinrai/factory/vision \
    projects/shinrai/factory/adapters projects/shinrai/factory/api \
    projects/shinrai/factory/eval/corpus/handwritten-sketch \
    deploy/product/docker-compose.factory-cad.yml ) || { echo "pack failed" >&2; exit 1; }
echo "  $(du -h "$PACK" | cut -f1)  $PACK"

echo "== 2. back up the box's source, replace the Factory dirs"
STAMP="$(date +%Y%m%d-%H%M%S)"
"${SSH[@]}" "set -e; cd $BOXDIR
  tar czf factory_src_backup_$STAMP.tgz src
  cp -p factory.env factory.env.bak-$STAMP
  mkdir -p src
  cd src
  rm -rf projects/shinrai/factory/{render,compile,kernel,vision,adapters,api} \
         projects/shinrai/factory/eval/corpus/handwritten-sketch
  tar xzf - " < "$PACK" || { echo "upload/extract failed (old source is in factory_src_backup_$STAMP.tgz)" >&2; exit 1; }
echo "  backup: factory_src_backup_$STAMP.tgz, factory.env.bak-$STAMP"

echo "== 3. env: every model URL -> the box's own servers"
# Rewrites only the lines that must change; the spark token line is kept untouched.
ENVFIX="$(mktemp)"
cat >"$ENVFIX" <<'PY'
import os, re, pathlib
p = pathlib.Path('factory.env')
keep = {}
for line in p.read_text().splitlines():
    if '=' in line and not line.startswith('#'):
        k, v = line.split('=', 1); keep[k] = v
# Ports are the box plane's own (ops/shinrai-box-plane-up.sh); each can be overridden.
def port(name, default): return os.environ.get(name, default)
HOSTGW = 'http://host.docker.internal'
VLM = '%s:%s/v1' % (HOSTGW, port('SHINRAI_BOX_VLM_PORT', '8009'))
# The model's name is whatever the server on the box says it is -- asked, not assumed.
M = keep.get('FACTORY_QWEN9B_VL_MODEL') or ''
try:
    import json, urllib.request
    with urllib.request.urlopen('http://127.0.0.1:%s/v1/models' % port('SHINRAI_BOX_VLM_PORT', '8009'), timeout=8) as r:
        listed = json.load(r)
    M = (listed.get('data') or listed.get('models') or [{}])[0].get('id') or (listed.get('models') or [{}])[0].get('name') or M
except Exception:
    pass
if not M:
    raise SystemExit('could not read the model name from the box (is the VLM up?)')
keep.update({
  'SHINRAI_FACTORY_VISION_URL': VLM, 'FACTORY_QA_URL': VLM, 'FACTORY_DESIGNER_URL': VLM,
  'FACTORY_CONDUCTOR_URL': VLM, 'FACTORY_QWEN9B_VL_URL': VLM,
  'FACTORY_QWEN9B_VL_MODEL': M, 'FACTORY_QA_MODEL': M, 'FACTORY_DESIGNER_MODEL': M,
  'FACTORY_CONDUCTOR_MODEL': M, 'FACTORY_QWEN9B_DOC_MODEL': M,
  'FACTORY_INGEST_URL': '%s:%s' % (HOSTGW, port('SHINRAI_BOX_INGEST_PORT', '8209')),
  'FACTORY_DIRECT_OCR_URL': '%s:%s' % (HOSTGW, port('SHINRAI_BOX_OCR_PORT', '8829')),
  'FACTORY_SPARK_URL': '', 'SHINRAI_SPARK_URL': '',
  'FACTORY_VISION_BACKEND': 'qwen9b',
  # PaddleOCR (via ingest) is the first reader. Unlimited-OCR is an opt-in enrichment: off
  # means a closed port with a 3 s timeout (it fails fast and the lane is skipped).
  'SHINRAI_UNLIMITED_OCR_URL': ('%s:%s' % (HOSTGW, port('SHINRAI_BOX_UOCR_PORT', '9011')) if os.environ.get('FACTORY_UOCR') == '1' else 'http://127.0.0.1:1'),
  'FACTORY_UNLIMITED_OCR_TIMEOUT': ('300' if os.environ.get('FACTORY_UOCR') == '1' else '3'),
  # A deterministic read must pass the shape check to beat the vision read (verify.py).
  # MEASURED 2026-10-21 on a customer sheet: advisory let a a plate beat a correct 306 x 50.
  'FACTORY_REPROJECTION_GATE': 'hard',
  'FACTORY_VERTICAL_REREAD': '',
})
# Variables the current compose no longer reads / that named dead hosts.
for k in ('SHINRAI_FACTORY_VISION_MODEL', 'FACTORY_GENIUS_URL', 'FACTORY_PIPELINE_A_MIN_CONF'):
    keep.pop(k, None)
p.write_text('\n'.join('%s=%s' % (k, v) for k, v in keep.items()) + '\n')
PY
"${SSH[@]}" "cd $BOXDIR && FACTORY_UOCR=${SHINRAI_FACTORY_UOCR:-0} python3 - && chmod 600 factory.env" < "$ENVFIX" \
  || { echo "env rewrite failed" >&2; exit 1; }

if (( BUILD )); then
  echo "== 4. build + recreate (project temp_data keeps the jobs volume)"
  UPARGS=(--build)
else
  echo "== 4. recreate (no build)"; UPARGS=()
fi
"${SSH[@]}" "set -e; cd $BOXDIR
  docker compose -p temp_data --project-directory src/deploy/product \
    --env-file factory.env \
    -f src/deploy/product/docker-compose.factory-cad.yml -f compose.override.yml \
    up -d ${UPARGS[*]:-} --remove-orphans 2>&1 | tail -25" || { echo "compose failed" >&2; exit 1; }

echo "== 5. wait for health"
for i in $(seq 1 40); do
  st="$("${SSH[@]}" 'docker inspect -f "{{.State.Health.Status}}" td-api 2>/dev/null')"
  [[ "$st" == healthy ]] && break; sleep 3
done
echo "  td-api: ${st:-unknown}"
"${SSH[@]}" 'docker ps --filter name=td- --format "  {{.Names}}  {{.Status}}  {{.Image}}"'

echo "== 6. wiring check (from inside the container)"
wiring_check; rc=$?
(( rc == 0 )) && echo "OK: Factory is running on the box and reaches every server it needs." \
              || echo "FAIL: see the FAIL lines above." >&2
exit $rc
