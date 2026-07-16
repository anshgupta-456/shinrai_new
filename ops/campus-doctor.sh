#!/usr/bin/env bash
# campus-doctor.sh — beast health gate. Run after any infra change.
set -u

ok=0
fail=0

chk() {
  if eval "$2" >/dev/null 2>&1; then
    echo "✓ $1"
    ok=$((ok + 1))
  else
    echo "✗ $1"
    fail=$((fail + 1))
  fi
}

chk "systemd"                 "systemctl is-system-running --quiet || systemctl is-system-running | grep -qE 'running|degraded'"
chk "docker"                  "docker info"
chk "gpu in container"        "docker run --rm --gpus all nvidia/cuda:13.0.0-base-ubuntu24.04 nvidia-smi"
# WSL mirrored networking can reserve Windows :3000. Forgejo uses :3010 on that
# host while fresh appliances retain the documented :3000 default.
chk "forgejo loopback"        "curl -fsS http://127.0.0.1:${FORGEJO_HTTP_PORT:-3000}/api/healthz || curl -fsS http://127.0.0.1:3010/api/healthz"
chk "restic E: repo"          "restic -r /mnt/e/shristyverse/backup-repo --password-file /home/dev/.config/restic/password snapshots"
chk "restic F: repo"          "restic -r /mnt/f/restic-snapshots-v2 --password-file /home/dev/.config/restic/password snapshots"
chk "llm-stack-net"           "docker network inspect llm-stack-net"
chk "drives D/E/F"            "test -d /mnt/d/projects && test -d /mnt/e/ai && test -d /mnt/f"
chk "Factory Open Design"      "docker inspect -f '{{.State.Health.Status}}' shinrai-factory-open-design 2>/dev/null | grep -qx healthy"
chk "Factory auth proxy"       "docker inspect -f '{{.State.Running}}' shinrai-factory-open-design-proxy 2>/dev/null | grep -qx true"
chk "Factory mail intake"      "docker inspect -f '{{.State.Health.Status}}' shinrai-factory-mail-intake 2>/dev/null | grep -qx healthy"
chk "Factory backup snapshot"  "test -s /home/dev/.shinrai/db-snapshots/factory-open-design/data.tar.gz && grep -qx 'open_design_sqlite_integrity=ok' /home/dev/.shinrai/db-snapshots/factory-open-design/manifest.txt && grep -qx 'mail_sqlite_integrity=ok' /home/dev/.shinrai/db-snapshots/factory-open-design/manifest.txt"
# Invoked through chk's deliberately constrained eval interface below.
# shellcheck disable=SC2329
candidate_restore_gate() {
  local state
  state="$(/home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-backup.sh --check-boundary)" || return 1
  case "$state" in
    absent) return 0 ;;
    complete) /home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-restore-drill.sh ;;
    *) return 1 ;;
  esac
}
chk "Shinrai Design exact boundary and restore drill" "candidate_restore_gate"
# MOAT_SECRET containment: a concrete secret value may live ONLY in .env files
# (runtime homes / Core BE, mode 600) — never in tracked source under /mnt/d/projects.
chk "moat secret containment" "! grep -rIE --exclude='.env' --exclude-dir=node_modules --exclude-dir=.git 'MOAT_SECRET=[A-Za-z0-9+/]{16,}' /mnt/d/projects 2>/dev/null | grep -q ."

echo "doctor: $ok ok, $fail fail"
exit "$fail"
