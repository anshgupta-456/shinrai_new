#!/usr/bin/env bash
# h200-ocr-watchdog.sh — restart Unlimited-OCR when it wedges (CADIMPROVEMENTPLAN §7.3.8).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# WHY THIS EXISTS. Unlimited-OCR shares the GPU with the genius and the factory VLM. A
# hung or overloaded OCR process does not present as an OCR error — it presents to the
# operator as "Failed to fetch" on the Factory page, or as a job that extracts forever.
# That symptom is in AGENTS.md as tribal knowledge and in the plan as a known contention
# failure; a health probe with a restart is what turns it into a self-clearing incident.
#
# WEDGED IS NOT DOWN, AND THE DIFFERENCE IS THE WHOLE POINT. A process that has exited is
# already handled by whatever started it. The failure this catches is a process that is
# RUNNING, holding its port, answering nothing — so the probe must exercise the real parse
# path with a real deadline, not ask the process whether it feels well. A liveness check
# that only opens a socket reports a wedged OCR as healthy, which is how it stayed
# invisible.
#
# Usage on H200:
#   bash ops/h200-ocr-watchdog.sh            # one check, restart if wedged
#   WATCH_INTERVAL_S=60 bash ops/h200-ocr-watchdog.sh --loop
#
# Env:
#   SHINRAI_UNLIMITED_OCR_PORT   port to probe (default 9010)
#   OCR_PROBE_TIMEOUT_S          how long a healthy parse may take (default 45)
#   OCR_MAX_RESTARTS             restarts allowed per run before giving up (default 3)
#   WATCH_INTERVAL_S             seconds between checks in --loop (default 120)
#   OCR_BRINGUP                  the script that starts it (default ops/h200-unlimited-ocr-bringup.sh)
#   DRY_RUN=1                    report only; never restart
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
PORT="${SHINRAI_UNLIMITED_OCR_PORT:-9010}"
TIMEOUT_S="${OCR_PROBE_TIMEOUT_S:-45}"
MAX_RESTARTS="${OCR_MAX_RESTARTS:-3}"
INTERVAL_S="${WATCH_INTERVAL_S:-120}"
BRINGUP="${OCR_BRINGUP:-$ROOT/ops/h200-unlimited-ocr-bringup.sh}"
DRY_RUN="${DRY_RUN:-0}"

restarts=0

log() { printf '[ocr-watchdog] %s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

# A one-page PNG, generated here rather than kept as a fixture: a watchdog that depends
# on a file on disk fails the moment someone tidies the repo, and it would fail LOOKING
# LIKE the outage it is meant to detect.
make_probe_page() {
  local out="$1"
  python3 - "$out" <<'PY'
import sys, struct, zlib

path = sys.argv[1]
w = h = 64
# a white page with one black bar — enough ink that a working OCR returns *something*
rows = []
for y in range(h):
    row = bytearray([0])  # filter byte
    for x in range(w):
        row.append(0 if 20 <= y <= 28 and 8 <= x <= 56 else 255)
    rows.append(bytes(row))
raw = b"".join(rows)

def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

png = (b"\x89PNG\r\n\x1a\n"
       + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(raw))
       + chunk(b"IEND", b""))
with open(path, "wb") as fh:
    fh.write(png)
PY
}

probe() {
  # Exercises the REAL parse path with a deadline. Exit 0 = healthy.
  local tmp probe_png code
  tmp="$(mktemp -d)"
  probe_png="$tmp/probe.png"
  trap 'rm -rf "$tmp"' RETURN

  if ! make_probe_page "$probe_png"; then
    log "could not build the probe page — treating as INCONCLUSIVE, not as a wedge"
    return 2
  fi

  code="$(curl -sS -o "$tmp/out.json" -w '%{http_code}' \
      --max-time "$TIMEOUT_S" \
      -F "file=@$probe_png" \
      "http://127.0.0.1:$PORT/v1/parse?filename=probe.png" 2>/dev/null || echo 000)"

  case "$code" in
    2*) return 0 ;;
    000) log "no response within ${TIMEOUT_S}s — WEDGED (port held, nothing served)"; return 1 ;;
    5*)  log "HTTP $code — WEDGED (serving errors)"; return 1 ;;
    *)   log "HTTP $code — reachable and answering; not a wedge"; return 0 ;;
  esac
}

port_is_held() {
  # A wedge holds its port. If nothing is listening the process is DOWN, which is a
  # different problem with a different owner — say so rather than restarting into a
  # fight with whatever supervises it.
  ss -ltn 2>/dev/null | grep -q ":$PORT " || return 1
}

restart_ocr() {
  if [[ "$DRY_RUN" == "1" ]]; then
    log "DRY_RUN=1 — would restart via $BRINGUP"
    return 0
  fi
  if (( restarts >= MAX_RESTARTS )); then
    log "already restarted $restarts time(s) this run — refusing to loop; escalate"
    return 1
  fi
  restarts=$((restarts + 1))
  log "restart $restarts/$MAX_RESTARTS via $BRINGUP"
  pkill -f "doc_processing_server|unlimited-ocr" 2>/dev/null || true
  sleep 3
  if [[ -x "$BRINGUP" || -f "$BRINGUP" ]]; then
    FORCE_RESTART=1 bash "$BRINGUP" || log "bringup returned non-zero"
  else
    log "ERROR: bringup script not found at $BRINGUP"
    return 1
  fi
}

check_once() {
  if ! port_is_held; then
    log "nothing listening on :$PORT — OCR is DOWN, not wedged; leaving it to its supervisor"
    return 0
  fi
  if probe; then
    log "healthy on :$PORT"
    return 0
  fi
  local status=$?
  if (( status == 2 )); then
    return 0   # inconclusive never restarts: a broken probe must not take OCR down
  fi
  restart_ocr
}

if [[ "${1:-}" == "--loop" ]]; then
  log "watching :$PORT every ${INTERVAL_S}s (timeout ${TIMEOUT_S}s, max ${MAX_RESTARTS} restarts)"
  while true; do
    check_once || true
    sleep "$INTERVAL_S"
  done
else
  check_once
fi
