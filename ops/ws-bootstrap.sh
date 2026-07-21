#!/bin/bash
# ws-bootstrap.sh — build the SHRISTYVERSE AI-dev beast from a FRESH WSL Ubuntu-24.04.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Idempotent. Run as root inside the fresh distro:  bash ws-bootstrap.sh
# The beast is CODE — rerunning this on a fresh distro reproduces the whole machine.
# (The 2026-06-10 wipe taught us: artisanal machines die; scripted machines respawn.)
#
# Layout doctrine (docs/ARCHITECTURE.md):
#   D: hot (this distro's vhdx lives at D:\WSL; models; project checkouts; secrets)
#   E: bulk (datasets /mnt/e/ai, append-only archive, restic DR repo)
#   F: snapshots (second restic repo, cache, logs)
set -euo pipefail
log() { echo "[bootstrap] $*"; }

# ── 0. wsl.conf: systemd + default user dev ─────────────────────────────────
if ! grep -q "systemd=true" /etc/wsl.conf 2>/dev/null; then
  printf '[boot]\nsystemd=true\n[user]\ndefault=dev\n[automount]\noptions = "metadata,umask=22,fmask=11"\n' > /etc/wsl.conf
  log "wsl.conf written (systemd, default=dev) — requires wsl --terminate to take effect"
fi

# ── 1. user dev ──────────────────────────────────────────────────────────────
# NOPASSWD sudo + docker group = ACCEPTED TRADEOFF (security review 2026-06-10):
# single-operator headless box driven over scripted ssh (no interactive password
# entry possible); the trust boundary is the Windows OpenSSH key + Tailscale.
if ! id dev &>/dev/null; then
  useradd -m -s /bin/bash dev
  usermod -aG sudo dev
  echo "dev ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/dev
  chmod 440 /etc/sudoers.d/dev
  log "user dev created"
fi

# ── 2. base packages ─────────────────────────────────────────────────────────
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential git curl wget jq unzip zip htop btop \
  ca-certificates gnupg lsb-release restic python3-venv python3-pip pigz \
  poppler-utils ripgrep tmux sqlite3 >/dev/null
log "base packages installed"

# ── 3. docker-ce + compose + NVIDIA container toolkit ───────────────────────
if ! command -v docker &>/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -qq && apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null
  usermod -aG docker dev
  log "docker-ce installed"
fi
if [ ! -f /etc/apt/sources.list.d/nvidia-container-toolkit.list ]; then
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update -qq && apt-get install -y -qq nvidia-container-toolkit >/dev/null
  nvidia-ctk runtime configure --runtime=docker >/dev/null
  systemctl restart docker || true
  log "nvidia container toolkit installed"
fi

# ── 4. dev tooling (as dev) ──────────────────────────────────────────────────
sudo -u dev bash -c '
  set -e
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh -s -- -q
  command -v bun >/dev/null || curl -fsSL https://bun.sh/install | bash >/dev/null 2>&1
  grep -q ".bun/bin" ~/.bashrc || echo "export PATH=\"$HOME/.bun/bin:$PATH\"" >> ~/.bashrc
  mkdir -p ~/.npm-global && npm config set prefix ~/.npm-global 2>/dev/null || true
'
if ! command -v node &>/dev/null; then
  # signed-by apt repo (same integrity pattern as docker/gh) — no curl|bash as root
  curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg
  echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_22.x nodistro main" > /etc/apt/sources.list.d/nodesource.list
  apt-get update -qq && apt-get install -y -qq nodejs >/dev/null
  log "node LTS installed (signed apt repo)"
fi
if ! command -v gh &>/dev/null; then
  curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /usr/share/keyrings/githubcli-archive-keyring.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list
  apt-get update -qq && apt-get install -y -qq gh >/dev/null
fi

# ── 5. drive skeleton ────────────────────────────────────────────────────────
mkdir -p /mnt/d/{projects,models/gemma-4,models/retrieval,builds,cache,secrets,docs,git-mirrors}
mkdir -p /mnt/e/ai/{datasets,corpora,models-archive,eval,scratch} /mnt/e/archive
mkdir -p /mnt/f/{restic-cache,logs}
log "drive skeleton ensured"

# ── 6. Forgejo (the git remote of record) ────────────────────────────────────
# Data on ext4 (/var/lib/forgejo — physically inside the D:\WSL vhdx) for speed +
# POSIX perms; survivability comes from the DUAL restic backups (E:+F:) + Mac clones.
FORGEJO_VER="11.0.3"
if [ ! -x /usr/local/bin/forgejo ]; then
  # supply-chain gate: verify the published sha256 BEFORE making it executable
  curl -fsSL "https://codeberg.org/forgejo/forgejo/releases/download/v${FORGEJO_VER}/forgejo-${FORGEJO_VER}-linux-amd64" -o /tmp/forgejo.bin
  curl -fsSL "https://codeberg.org/forgejo/forgejo/releases/download/v${FORGEJO_VER}/forgejo-${FORGEJO_VER}-linux-amd64.sha256" -o /tmp/forgejo.sha256
  (cd /tmp && sed 's| .*forgejo.*| forgejo.bin|' forgejo.sha256 | sha256sum -c -) || { echo "FATAL: forgejo checksum mismatch"; exit 1; }
  install -m 0755 /tmp/forgejo.bin /usr/local/bin/forgejo && rm -f /tmp/forgejo.bin /tmp/forgejo.sha256
fi
id git &>/dev/null || useradd --system --create-home --home-dir /home/git --shell /bin/bash git
mkdir -p /var/lib/forgejo /etc/forgejo && chown -R git:git /var/lib/forgejo
if [ ! -f /etc/forgejo/app.ini ]; then
  cat > /etc/forgejo/app.ini <<'INI'
APP_NAME = Shristyverse Forge
RUN_USER = git
WORK_PATH = /var/lib/forgejo
[server]
; 127.0.0.1 ONLY (hardening doctrine): the Mac pushes over an ssh -L tunnel
; (ops/forge-tunnel.sh); nothing plaintext leaves loopback.
HTTP_ADDR = 127.0.0.1
HTTP_PORT = 3000
DOMAIN = localhost
ROOT_URL = http://localhost:3000/
DISABLE_SSH = true
LFS_START_SERVER = true
[database]
DB_TYPE = sqlite3
PATH = /var/lib/forgejo/data/forgejo.db
[repository]
ROOT = /var/lib/forgejo/repos
[security]
INSTALL_LOCK = true
[service]
DISABLE_REGISTRATION = true
[log]
ROOT_PATH = /var/lib/forgejo/log
INI
  chown -R git:git /etc/forgejo
fi
if [ ! -f /etc/systemd/system/forgejo.service ]; then
  cat > /etc/systemd/system/forgejo.service <<'UNIT'
[Unit]
Description=Forgejo (Shristyverse git remote of record)
After=network.target
[Service]
User=git
Group=git
WorkingDirectory=/var/lib/forgejo
Environment=GITEA_WORK_DIR=/var/lib/forgejo
ExecStart=/usr/local/bin/forgejo web --config /etc/forgejo/app.ini
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
fi
systemctl enable --now forgejo >/dev/null 2>&1 || true
log "forgejo ${FORGEJO_VER} service enabled (:3000)"

# ── 7. restic (3-2-1) ────────────────────────────────────────────────────────
sudo -u dev mkdir -p /home/dev/.config/restic
# The E: repo password is restored from salvage by the operator (NOT generated here).
# The F: repo gets initialized by ops/campus-backup.sh on first run if missing.
cat > /usr/local/bin/campus-backup.sh <<'BK'
#!/bin/bash
# campus-backup.sh — snapshot everything that matters to BOTH repos (E: + F:).
# Run before ANY destructive op, plus the daily timer.
set -euo pipefail
PASS=/home/dev/.config/restic/password
# P10·F1: db-snapshots holds the legacy crash-consistent snapshots. Candidate
# generations use a root-owned tree so the deployment operator cannot rewrite
# a completed generation before either encrypted restic repository sees it.
PATHS=(/mnt/d/projects /mnt/d/secrets /mnt/d/docs /var/lib/forgejo /etc/forgejo /home/dev/.config /home/dev/.shinrai/db-snapshots)
for PROTECTED in /home/dev/.shinrai/model-attestation; do
  [ ! -e "$PROTECTED" ] || PATHS+=("$PROTECTED")
done
# -wal/-shm are useless without a quiesced .db and only add inconsistent bytes — the staged copies are authoritative.
EXCL=(--exclude node_modules --exclude .venv --exclude __pycache__ --exclude .next --exclude '*.gguf' --exclude '*.safetensors' --exclude '*.db-wal' --exclude '*.db-shm')
# P10·F1 (CRITICAL survivability): stage crash-consistent SQLite snapshots (online .backup API) of
# the live Core-BE + GBrain + Forgejo DBs BEFORE restic. A naive restic of a live WAL-mode .db can
# restore corrupt/stale; and the product DBs (docker volumes) were not in the backup paths at all.
SNAP=/home/dev/projects/shinrai-ws/ops/ws-sqlite-consistent-backup.sh
if [ -x "$SNAP" ]; then
  ( [ "$(id -u)" = 0 ] && "$SNAP" || sudo -n "$SNAP" ) || echo "[campus-backup] WARN: sqlite snapshot failed — backing up files only"
else
  echo "[campus-backup] WARN: $SNAP absent — SQLite DBs may be backed up non-crash-consistently"
fi
# The new platform state spans 21 exact named volumes. This mandatory snapshot
# no-ops only when all 21 are absent and fails closed on a partial boundary.
DESIGN_SNAP=/home/dev/projects/shinrai-ws/ops/ws-shinrai-design-candidate-backup.sh
[ -x "$DESIGN_SNAP" ] || { echo "[campus-backup] ERROR: candidate snapshot tool is missing" >&2; exit 1; }
( [ "$(id -u)" = 0 ] && "$DESIGN_SNAP" || sudo -n "$DESIGN_SNAP" )
if [ -e /var/lib/shinrai-backups ] || [ -L /var/lib/shinrai-backups ]; then
  [ -d /var/lib/shinrai-backups ] && [ ! -L /var/lib/shinrai-backups ] && [ "$(stat -c %u /var/lib/shinrai-backups)" = 0 ] || {
    echo "[campus-backup] ERROR: candidate generation root is unsafe" >&2
    exit 1
  }
  PATHS+=(/var/lib/shinrai-backups)
fi
PROTECTED_LIST="$(mktemp)"
chmod 0600 "$PROTECTED_LIST"
cleanup_protected_list() { rm -f "$PROTECTED_LIST"; }
trap cleanup_protected_list EXIT INT TERM
( [ "$(id -u)" = 0 ] && "$DESIGN_SNAP" --print-protected-paths || sudo -n "$DESIGN_SNAP" --print-protected-paths ) >"$PROTECTED_LIST"
while IFS= read -r PROTECTED; do
  [ -n "$PROTECTED" ] || continue
  [ -f "$PROTECTED" ] && [ ! -L "$PROTECTED" ] || { echo "[campus-backup] ERROR: protected candidate path disappeared or became unsafe" >&2; exit 1; }
  case "$PROTECTED" in
    /mnt/d/secrets/*|/home/dev/.config/*|/home/dev/.shinrai/db-snapshots/*) ;;
    *) PATHS+=("$PROTECTED") ;;
  esac
done <"$PROTECTED_LIST"
rm -f "$PROTECTED_LIST"
trap - EXIT INT TERM
for REPO in /mnt/e/shristyverse/backup-repo /mnt/f/restic-snapshots-v2; do
  restic -r "$REPO" --password-file "$PASS" snapshots >/dev/null 2>&1 || restic -r "$REPO" --password-file "$PASS" init
  restic -r "$REPO" --password-file "$PASS" backup "${PATHS[@]}" "${EXCL[@]}" --tag campus
  restic -r "$REPO" --password-file "$PASS" forget --keep-daily 14 --keep-weekly 8 --prune
done
echo "campus backup complete: $(date -Is)"
BK
chmod +x /usr/local/bin/campus-backup.sh
cat > /etc/systemd/system/campus-backup.service <<'UNIT'
[Unit]
Description=Shristyverse campus restic backup (E:+F:)
[Service]
Type=oneshot
ExecStart=/usr/local/bin/campus-backup.sh
UNIT
FACTORY_BACKUP_SOURCE=/home/dev/projects/shinrai-ws/ops/ws-factory-open-design-backup.sh
FACTORY_RESTORE_SOURCE=/home/dev/projects/shinrai-ws/ops/ws-factory-open-design-restore-drill.sh
[ -f "$FACTORY_BACKUP_SOURCE" ] && [ ! -L "$FACTORY_BACKUP_SOURCE" ] && [ -f "$FACTORY_RESTORE_SOURCE" ] && [ ! -L "$FACTORY_RESTORE_SOURCE" ] || {
  echo "[ws-bootstrap] Factory recovery tools are missing or unsafe" >&2
  exit 1
}
install -o root -g root -m 0755 "$FACTORY_BACKUP_SOURCE" /usr/local/bin/factory-open-design-backup.sh
install -o root -g root -m 0755 "$FACTORY_RESTORE_SOURCE" /usr/local/bin/factory-open-design-restore-drill.sh
mkdir -p /etc/systemd/system/campus-backup.service.d
cat > /etc/systemd/system/campus-backup.service.d/factory-open-design.conf <<'UNIT'
[Service]
ExecStartPre=/usr/local/bin/factory-open-design-backup.sh
UNIT
cat > /etc/systemd/system/campus-backup.timer <<'UNIT'
[Unit]
Description=Daily campus backup
[Timer]
OnCalendar=03:30
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload && systemctl enable --now campus-backup.timer >/dev/null 2>&1
log "restic campus backup timer enabled (daily 03:30 → E:+F:)"

# ── 8. docker networks ───────────────────────────────────────────────────────
docker network inspect llm-stack-net >/dev/null 2>&1 || docker network create llm-stack-net
docker network inspect shinrai-net  >/dev/null 2>&1 || docker network create shinrai-net
log "docker networks ensured"

# ── 9. doctor ────────────────────────────────────────────────────────────────
cat > /usr/local/bin/campus-doctor.sh <<'DOC'
#!/bin/bash
# campus-doctor.sh — beast health gate. Run after any infra change.
ok=0; fail=0
chk() { if eval "$2" >/dev/null 2>&1; then echo "✓ $1"; ok=$((ok+1)); else echo "✗ $1"; fail=$((fail+1)); fi; }
chk "systemd"                 "systemctl is-system-running --quiet || systemctl is-system-running | grep -qE 'running|degraded'"
chk "docker"                  "docker info"
chk "gpu in container"        "docker run --rm --gpus all nvidia/cuda:13.0.0-base-ubuntu24.04 nvidia-smi"
chk "forgejo loopback"        "curl -fsS http://127.0.0.1:${FORGEJO_HTTP_PORT:-3000}/api/healthz || curl -fsS http://127.0.0.1:3010/api/healthz"
chk "restic E: repo"          "restic -r /mnt/e/shristyverse/backup-repo --password-file /home/dev/.config/restic/password snapshots"
chk "restic F: repo"          "restic -r /mnt/f/restic-snapshots-v2 --password-file /home/dev/.config/restic/password snapshots"
chk "llm-stack-net"           "docker network inspect llm-stack-net"
chk "drives D/E/F"            "test -d /mnt/d/projects && test -d /mnt/e/ai && test -d /mnt/f"
chk "Factory Open Design"      "docker inspect -f '{{.State.Health.Status}}' shinrai-factory-open-design 2>/dev/null | grep -qx healthy"
chk "Factory auth proxy"       "docker inspect -f '{{.State.Running}}' shinrai-factory-open-design-proxy 2>/dev/null | grep -qx true"
chk "Factory mail intake"      "docker inspect -f '{{.State.Health.Status}}' shinrai-factory-mail-intake 2>/dev/null | grep -qx healthy"
factory_restore_gate() {
  /home/dev/projects/shinrai-ws/ops/ws-factory-open-design-restore-drill.sh
}
chk "Factory immutable backup and restore drill" "factory_restore_gate"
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
echo "doctor: $ok ok, $fail fail"; exit $fail
DOC
chmod +x /usr/local/bin/campus-doctor.sh
log "campus-doctor installed"

log "BOOTSTRAP DONE. Next: restore /home/dev/.config/restic/password + .gitconfig from salvage,"
log "create the Forgejo admin (forgejo admin user create), then campus-doctor.sh"
