#!/bin/bash
# ws-postboot.sh — after ws-bootstrap.sh: restore identity + Forgejo admin + first snapshot.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
# Run as root. Expects /tmp/ws-dev-home-essentials.tgz pushed from the Mac salvage
# (contains .bashrc .gitconfig .git-credentials .config/restic/password of the old dev home).
set -euo pipefail
log() { echo "[postboot] $*"; }

# 1. restore dev identity + the E:-repo restic password
if [ -f /tmp/ws-dev-home-essentials.tgz ]; then
  tar xzf /tmp/ws-dev-home-essentials.tgz -C /home/dev
  chown -R dev:dev /home/dev
  chmod 600 /home/dev/.config/restic/password /home/dev/.git-credentials 2>/dev/null || true
  log "dev identity + restic password restored"
fi

# 2. Forgejo admin (ops user) — idempotent
if ! sudo -u git forgejo --config /etc/forgejo/app.ini admin user list 2>/dev/null | grep -q shristyverse-ops; then
  PASS=$(tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 28)
  sudo -u git forgejo --config /etc/forgejo/app.ini admin user create \
    --username shristyverse-ops --password "$PASS" --email ops@shristyverse.com --admin
  printf 'http://shristyverse-ops:%s@localhost:3000\n' "$PASS" > /home/dev/.git-credentials
  chown dev:dev /home/dev/.git-credentials && chmod 600 /home/dev/.git-credentials
  install -m 600 -o dev -g dev /dev/null /mnt/d/secrets/forgejo-ops.cred
  printf 'user=shristyverse-ops\npassword=%s\n' "$PASS" > /mnt/d/secrets/forgejo-ops.cred
  log "forgejo admin shristyverse-ops created (cred in /mnt/d/secrets/forgejo-ops.cred + dev .git-credentials)"
fi

# 3. token for API pushes (repo create etc.)
sudo -u git forgejo --config /etc/forgejo/app.ini admin user generate-access-token \
  --username shristyverse-ops --token-name "mac-ops-$(date +%s)" --scopes write:repository,write:organization --raw \
  > /mnt/d/secrets/forgejo-ops.token 2>/dev/null && chmod 600 /mnt/d/secrets/forgejo-ops.token \
  && log "forgejo API token minted → /mnt/d/secrets/forgejo-ops.token" || log "token mint skipped"

# 4. first campus snapshot (proves the backup loop end-to-end)
sudo -u dev bash -c 'campus-backup.sh' && log "first campus snapshot OK (E:+F:)"

# 5. doctor
if [ -f /home/dev/projects/shinrai-ws/ops/campus-doctor.sh ]; then
  bash /home/dev/projects/shinrai-ws/ops/campus-doctor.sh || true
else
  campus-doctor.sh || true
fi
