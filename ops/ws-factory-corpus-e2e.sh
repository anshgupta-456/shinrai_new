#!/usr/bin/env bash
# ws-factory-corpus-e2e.sh — run every AIテストデータ PDF through live factory :8420
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (WS user dev):
#   bash ops/ws-factory-corpus-e2e.sh
#   FACTORY_CORPUS_TIER=easy bash ops/ws-factory-corpus-e2e.sh
#   FACTORY_CORPUS_LIMIT=5 bash ops/ws-factory-corpus-e2e.sh
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ROOT="${FACTORY_AI_TEST_ROOT:-/mnt/e/ai/datasets/factory/ai-test-data}"
OUT="${FACTORY_CORPUS_OUT:-/home/dev/factory-corpus-e2e}"
FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8420}"
TIER="${FACTORY_CORPUS_TIER:-all}"
LIMIT="${FACTORY_CORPUS_LIMIT:-0}"
POLL_S="${FACTORY_CORPUS_POLL_S:-460}"

mkdir -p "$OUT"
LOG="$OUT/run-$(date +%Y%m%d-%H%M%S).log"
TSV="$OUT/summary.tsv"
echo -e "tier\tfile\tstatus\tplate\tthickness\holes\tscad\tclarify\tsec\terrors" >"$TSV"

log() { printf '[corpus-e2e] %s\n' "$*" | tee -a "$LOG"; }

mapfile -t PDFS < <(
  python3 - "$ROOT" "$TIER" "$LIMIT" <<'PY'
import glob, os, sys
root, tier, limit = sys.argv[1:4]
limit = int(limit)
tiers = ["guide", "easy", "standard", "complex"] if tier == "all" else [tier]
rows = []
for t in tiers:
    for p in sorted(glob.glob(os.path.join(root, t, "*.pdf"))):
        if os.path.basename(p).startswith("._"):
            continue
        rows.append((t, p))
if limit > 0:
    rows = rows[:limit]
for t, p in rows:
    print(f"{t}\t{p}")
PY
)

log "START pdfs=${#PDFS[@]} tier=$TIER factory=$FACTORY_URL vision=${FACTORY_VISION_BACKEND:-gemma}"

python3 -u - "$FACTORY_URL" "$POLL_S" "$TSV" "$OUT" "${PDFS[@]}" <<'PY'
import json, sys, time, urllib.request, uuid
from pathlib import Path

factory_url, poll_s, tsv_path, out_dir, *rows = sys.argv[1:]
poll_s = int(poll_s)
out_dir = Path(out_dir)

def post_pdf(path: Path):
    boundary = uuid.uuid4().hex
    data = path.read_bytes()
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{factory_url.rstrip('/')}/jobs",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)

def get_job(job_id: str):
    with urllib.request.urlopen(f"{factory_url.rstrip('/')}/jobs/{job_id}", timeout=60) as r:
        return json.load(r)

def summarize(tier, path, d, sec):
    ir = d.get("ir") or {}
    rects = [e for e in (ir.get("entities") or []) if e.get("kind") == "rect"]
    holes = [f for f in (ir.get("features") or []) if f.get("kind") == "hole"]
    t = next((op.get("height") for op in (ir.get("ops") or []) if op.get("kind") == "extrude"), None)
    plate = f"{rects[0].get('width')}x{rects[0].get('height')}" if rects else "-"
    codes = ",".join(sorted({c.get("code", "?") for c in (d.get("clarify") or [])})) or "-"
    errs = ";".join(str(e)[:80] for e in (d.get("errors") or [])) or "-"
    line = f"{tier}\t{path.name}\t{d.get('status')}\t{plate}\t{t}\t{len(holes)}\t{bool(d.get('scad'))}\t{codes}\t{sec}\t{errs}"
    with open(tsv_path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)

fail = 0
for row in rows:
    tier, path_s = row.split("\t", 1)
    path = Path(path_s)
    start = time.time()
    try:
        job = post_pdf(path)
        jid = job.get("id")
        if not jid:
            print(f"{tier}\t{path.name}\tSUBMIT_FAIL", flush=True)
            fail += 1
            continue
        d = job
        while d.get("status") not in ("ready", "needs_clarify", "failed") and time.time() - start < poll_s:
            time.sleep(5)
            d = get_job(jid)
        (out_dir / f"{tier}--{path.name}.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        summarize(tier, path, d, int(time.time() - start))
        if d.get("status") == "failed":
            fail += 1
    except Exception as exc:
        print(f"{tier}\t{path.name}\tEXC\t{type(exc).__name__}: {exc}", flush=True)
        fail += 1

print(f"=== DONE failed={fail} total={len(rows)} ===", flush=True)
sys.exit(1 if fail else 0)
PY

log "SUMMARY $TSV"
log "DONE log=$LOG"
