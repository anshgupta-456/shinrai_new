#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="$ROOT/ops/ws-docker-storage-maintenance.sh"
SERVICE="$ROOT/deploy/workstation/systemd/shinrai-docker-storage-maintenance.service"
TIMER="$ROOT/deploy/workstation/systemd/shinrai-docker-storage-maintenance.timer"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_contains() { grep -F -- "$2" "$1" >/dev/null || fail "missing $2"; }
assert_not_contains() { ! grep -F -- "$2" "$1" >/dev/null || fail "unexpected $2"; }

FAKE_BIN="$TMP/bin"
DOCKER_LOG="$TMP/docker.log"
STATE_ROOT="$TMP/state"
mkdir -p "$FAKE_BIN" "$STATE_ROOT"

cat >"$FAKE_BIN/docker" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_DOCKER_LOG"
case "${1:-} ${2:-}" in
  "ps -q")
    printf 'container-a\ncontainer-b\n'
    ;;
  "inspect --format")
    printf 'container-a image-a /service-a unless-stopped true healthy\n'
    printf 'container-b image-b /service-b unless-stopped true healthy\n'
    ;;
  "system df")
    printf '{"Type":"Build Cache","TotalCount":"100","Active":"0","Size":"500GB","Reclaimable":"300GB (60%%)"}\n'
    ;;
  "builder prune")
    printf 'bounded cache prune complete\n'
    ;;
  *)
    printf 'unexpected docker call: %s\n' "$*" >&2
    exit 1
    ;;
esac
EOF

cat >"$FAKE_BIN/df" <<'EOF'
#!/usr/bin/env bash
printf 'Filesystem 1024-blocks Used Available Capacity Mounted on\n'
printf '/dev/fake 100 86 14 86%% /\n'
EOF

cat >"$FAKE_BIN/curl" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

cat >"$FAKE_BIN/flock" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

chmod +x "$FAKE_BIN"/*

run_maintenance() {
  PATH="$FAKE_BIN:$PATH" \
  FAKE_DOCKER_LOG="$DOCKER_LOG" \
  SHINRAI_STATE_ROOT="$STATE_ROOT" \
  SHINRAI_DOCKER_MAINTENANCE_LOCK="$STATE_ROOT/locks/maintenance.lock" \
  SHINRAI_DOCKER_MAINTENANCE_RECEIPTS="$STATE_ROOT/receipts" \
  bash "$SCRIPT" "$@"
}

run_maintenance report >/dev/null
assert_not_contains "$DOCKER_LOG" "builder prune"

: >"$DOCKER_LOG"
run_maintenance apply >/dev/null
assert_contains "$DOCKER_LOG" "builder prune --force --filter until=168h --keep-storage 250GB"
assert_not_contains "$DOCKER_LOG" "system prune"
assert_not_contains "$DOCKER_LOG" "image prune"
assert_not_contains "$DOCKER_LOG" "volume prune"

receipt="$(find "$STATE_ROOT/receipts" -type f -name 'receipt-*.json' | sort | tail -n 1)"
[[ -n "$receipt" ]] || fail "receipt was not written"
jq -e '
  .schema == "shinrai.docker-storage-maintenance.v1"
  and .action == "build_cache_pruned"
  and .policy.permitted_deletion_class == "build-cache-only"
  and .running_container_snapshot.unchanged == true
' "$receipt" >/dev/null || fail "receipt contract failed"

grep -F -- "docker system prune" "$SCRIPT" >/dev/null && fail "script contains global Docker prune"
grep -F -- "docker image prune" "$SCRIPT" >/dev/null && fail "script contains image prune"
grep -F -- "docker volume prune" "$SCRIPT" >/dev/null && fail "script contains volume prune"
assert_contains "$SERVICE" "ExecStart=/home/dev/projects/shinrai-ws/ops/ws-docker-storage-maintenance.sh apply"
assert_contains "$TIMER" "Persistent=true"

printf 'ws-docker-storage-maintenance: PASS\n'
