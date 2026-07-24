#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="$ROOT/ops/ws-reboot-readiness.sh"
UNIT="$ROOT/deploy/workstation/systemd/shinrai-runtime-readiness.service"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }

FAKE_BIN="$TMP/bin"
mkdir -p "$FAKE_BIN"

cat >"$FAKE_BIN/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  info) exit 0 ;;
  inspect)
    printf 'true|unless-stopped|healthy\n'
    ;;
  *) exit 1 ;;
esac
EOF

cat >"$FAKE_BIN/curl" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

chmod +x "$FAKE_BIN"/*
PATH="$FAKE_BIN:$PATH" \
SHINRAI_REBOOT_READINESS_ATTEMPTS=1 \
SHINRAI_REBOOT_READINESS_DELAY_SECONDS=0 \
SHINRAI_REBOOT_CRITICAL_CONTAINERS=one,two \
SHINRAI_REBOOT_HEALTH_ENDPOINTS=http://127.0.0.1:3210/health \
bash "$SCRIPT" >"$TMP/output"

assert_contains "$TMP/output" "all local health contracts passed"
assert_contains "$UNIT" "After=docker.service network-online.target"
assert_contains "$UNIT" "ExecStart=/home/dev/projects/shinrai-ws/ops/ws-reboot-readiness.sh"
assert_contains "$UNIT" "WantedBy=multi-user.target"
printf 'ws-reboot-readiness: PASS\n'
