#!/usr/bin/env bash
# ws-load-verify.sh — 10-concurrent load verification against loopback product stack.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage (on WS as dev):
#   bash ops/ws-load-verify.sh
#   LOAD_CONCURRENCY=20 bash ops/ws-load-verify.sh
#
# Env overrides:
#   LOAD_CONCURRENCY  — parallel workers per endpoint (default 10)
#   BE_URL            — Core BE base        (default http://127.0.0.1:3001)
#   GBRAIN_URL        — GBrain base         (default http://127.0.0.1:8210)
#   GENIUS_URL        — Genius /v1 base     (default http://127.0.0.1:8003/v1)
#   LOAD_ROUNDS       — requests per worker (default 5)
#   P95_HEALTH_LIMIT  — p95 health ceiling  (default 2000 ms)
set -euo pipefail

CONCURRENCY="${LOAD_CONCURRENCY:-10}"
BE="${BE_URL:-http://127.0.0.1:3001}"
GBRAIN="${GBRAIN_URL:-http://127.0.0.1:8210}"
GENIUS="${GENIUS_URL:-http://127.0.0.1:8003/v1}"
ROUNDS="${LOAD_ROUNDS:-5}"
P95_LIMIT="${P95_HEALTH_LIMIT:-2000}"

TMPDIR_LOAD="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_LOAD"' EXIT

log() { printf '[load-verify] %s\n' "$*"; }

# --- worker: fire $ROUNDS requests, append latency (ms) to $outfile ---
# Usage: worker <label> <method> <url> <body|""> <outfile>
worker() {
  local method="$2" url="$3" body="$4" outfile="$5"
  local i=0
  while [[ $i -lt "$ROUNDS" ]]; do
    local ms
    if [[ -z "$body" ]]; then
      ms=$(curl -o /dev/null -s -w '%{time_total}' -X "$method" "$url" 2>/dev/null || echo "ERR")
    else
      ms=$(curl -o /dev/null -s -w '%{time_total}' -X "$method" "$url" \
        -H 'Content-Type: application/json' -d "$body" 2>/dev/null || echo "ERR")
    fi
    if [[ "$ms" == "ERR" ]]; then
      echo "ERR" >> "$outfile"
    else
      # time_total is seconds with decimals; convert to integer ms
      local ms_int
      ms_int=$(awk "BEGIN{printf \"%d\", $ms * 1000}")
      echo "$ms_int" >> "$outfile"
    fi
    i=$((i + 1))
  done
}

# --- percentile: read sorted latencies from file, compute pN ---
# Usage: percentile <file> <N>  (N = 50, 95, etc.)
percentile() {
  local file="$1" pct="$2"
  local count idx
  count=$(wc -l < "$file" | tr -d ' ')
  if [[ "$count" -eq 0 ]]; then echo "0"; return; fi
  idx=$(awk "BEGIN{i=int(($pct/100)*$count + 0.5); if(i<1)i=1; if(i>$count)i=$count; print i}")
  sed -n "${idx}p" "$file"
}

# --- launch workers for one endpoint ---
# Usage: run_endpoint <tag> <method> <url> <body|"">
run_endpoint() {
  local tag="$1" method="$2" url="$3" body="$4"
  local outfile="$TMPDIR_LOAD/${tag}.lat"
  : > "$outfile"

  local pids=()
  local w=0
  while [[ $w -lt "$CONCURRENCY" ]]; do
    worker "$tag" "$method" "$url" "$body" "$outfile" &
    pids+=($!)
    w=$((w + 1))
  done

  for pid in "${pids[@]}"; do
    wait "$pid" || true
  done

  # strip ERR lines, sort numerically for percentile calc
  local clean="$TMPDIR_LOAD/${tag}.clean"
  grep -v '^ERR$' "$outfile" | sort -n > "$clean" 2>/dev/null || true

  local total errs ok p50 p95
  total=$(wc -l < "$outfile" | tr -d ' ')
  errs=0
  if grep -q '^ERR$' "$outfile" 2>/dev/null; then
    errs=$(grep -c '^ERR$' "$outfile")
  fi
  ok=$((total - errs))

  if [[ "$ok" -eq 0 ]]; then
    printf '  ❌ %-18s  %d/%d ok  (all failed)\n' "$tag" "$ok" "$total"
    echo "FAIL" > "$TMPDIR_LOAD/${tag}.verdict"
    return
  fi

  p50=$(percentile "$clean" 50)
  p95=$(percentile "$clean" 95)

  printf '  %-18s  %d/%d ok   p50=%dms  p95=%dms' "$tag" "$ok" "$total" "$p50" "$p95"

  if [[ "$errs" -gt 0 ]]; then
    printf '  (%d errors)' "$errs"
    echo "FAIL" > "$TMPDIR_LOAD/${tag}.verdict"
  elif [[ "$tag" == "be-health" ]] && [[ "$p95" -gt "$P95_LIMIT" ]]; then
    printf '  (p95 > %dms limit)' "$P95_LIMIT"
    echo "FAIL" > "$TMPDIR_LOAD/${tag}.verdict"
  else
    echo "PASS" > "$TMPDIR_LOAD/${tag}.verdict"
  fi
  printf '\n'
}

# ─── preflight: verify endpoints are reachable ───
log "preflight — checking endpoints"
PREFLIGHT_FAIL=0
for pair in "be-health:${BE}/health" "gbrain-health:${GBRAIN}/health" "genius-health:${GENIUS%/v1}/health"; do
  tag="${pair%%:*}"
  url="${pair#*:}"
  if ! curl -fsS "$url" -o /dev/null 2>/dev/null; then
    printf '  ❌ %s unreachable (%s)\n' "$tag" "$url"
    PREFLIGHT_FAIL=1
  fi
done
if [[ "$PREFLIGHT_FAIL" -eq 1 ]]; then
  log "ABORT — one or more endpoints unreachable"
  exit 1
fi
log "preflight OK"

# ─── payloads ───
GBRAIN_BODY='{"tenant_id":"tenant-corp-0001","product":"corporate","query":"consent","top_k":2}'
GENIUS_BODY=$(cat <<'JEOF'
{"model":"shinrai-genius","messages":[{"role":"user","content":"hi"}],"max_tokens":16,"temperature":0}
JEOF
)

# ─── run ───
log "load test: ${CONCURRENCY} workers × ${ROUNDS} rounds per endpoint"

run_endpoint "be-health"     GET  "${BE}/health"        ""
run_endpoint "gbrain-search" POST "${GBRAIN}/search"    "$GBRAIN_BODY"
run_endpoint "genius-chat"   POST "${GENIUS}/chat/completions" "$GENIUS_BODY"

# ─── verdict ───
TOTAL_FAIL=0
for vf in "$TMPDIR_LOAD"/*.verdict; do
  [[ -f "$vf" ]] || continue
  if [[ "$(cat "$vf")" == "FAIL" ]]; then
    TOTAL_FAIL=$((TOTAL_FAIL + 1))
  fi
done

echo ""
if [[ "$TOTAL_FAIL" -gt 0 ]]; then
  log "RESULT: FAIL ($TOTAL_FAIL endpoint(s) failed)"
  exit 1
fi
log "RESULT: ALL GREEN — ${CONCURRENCY}-concurrent load OK"
exit 0
