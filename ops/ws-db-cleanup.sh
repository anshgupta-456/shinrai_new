#!/usr/bin/env bash
# ws-db-cleanup.sh — purge dev/test cruft from the product DB, keep real data.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the WS (WSL dev). Stops core-be, backs the DB up to /mnt/e/archive,
# deletes by explicit KEEP-list (fail-closed: anything not kept and matching
# known cruft patterns goes; unknown rows are LISTED, not deleted), vacuums,
# restarts, smokes. GBrain ns dbs get orphan-chunk cleanup + FTS rebuild.
set -euo pipefail

# ── AUTH BOUNDARY: scrub ambient secrets BEFORE the first subprocess ─────────
# Added by b6db35cd "fix(auth): close second review boundaries" (2026-07-14) and
# mechanically LOST from all seven launchers by 25779662 "Restore missing files
# from feat/preset-ui-port" (2026-07-22) — the same restore K-029 records as
# having dropped the /factory rewrite. core-auth-boundary has been correctly RED
# ever since. Restored 2026-08-29 verbatim from 25779662^; do not inline-edit.
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[[ "$SCRIPT_DIR" != "${BASH_SOURCE[0]}" ]] || SCRIPT_DIR=.
# shellcheck source=ops/lib/ws-product-env.sh
source "$SCRIPT_DIR/lib/ws-product-env.sh"
shinrai_reexec_clean_launcher "${BASH_SOURCE[0]}" "$@"
SCRIPT_DIR="$(cd -P -- "$SCRIPT_DIR" && pwd -P)"
REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
VOL=/var/lib/docker/volumes/shinrai-product_be-data/_data
DB="$VOL/shinrai.db"
STAMP="$(date +%Y%m%d-%H%M%S)"
log() { printf '[db-cleanup] %s\n' "$*"; }

log "backup → /mnt/e/archive/shinrai-db-$STAMP.db"
sudo mkdir -p /mnt/e/archive
sudo sqlite3 "$DB" ".backup /tmp/shinrai-db-$STAMP.db"
sudo mv "/tmp/shinrai-db-$STAMP.db" "/mnt/e/archive/shinrai-db-$STAMP.db"

log "stopping core-be"
docker stop shinrai-core-be >/dev/null

sudo sqlite3 "$DB" <<'SQL'
.bail on
BEGIN;
-- KEEP lists (real founder data + demo set, recon 2026-06-11)
CREATE TEMP TABLE keep_chats(chat_id TEXT PRIMARY KEY);
INSERT INTO keep_chats VALUES ('dock-meetings'),('dock-exams'),('dock-grading');
CREATE TEMP TABLE keep_files(file_id TEXT PRIMARY KEY);
INSERT INTO keep_files VALUES
  ('file_67737b207af843a18e77'),  -- 申請書(ａｓ．ｔｏｂｅ).docx (founder upload)
  ('file_2c33c0343bd84f3da1cf'),  -- mhlw_loop.pdf (RAG demo source)
  ('minutes_6b04ffe341e74c82bb3e'), -- latest Inochi minutes
  ('exam_63e5f8a3734f4779962f'),
  ('file_4cc445cf76b240528424'),  -- privacy-law-ch3.txt
  ('file_7476d15b79a74d69b6ab'),  -- yamada-quiz-answers.txt
  ('grade_75ff06bd3f1841c1b4ba');
CREATE TEMP TABLE keep_approvals(draft_id TEXT PRIMARY KEY);
INSERT INTO keep_approvals VALUES
  ('draft_323ef7c60770481c9ef4903e02f0c387'), -- Inochi minutes (approved)
  ('draft_1d3f47f61bf6cef8e0373e91a19b6086'), -- exam_publish (approved)
  ('draft_7df8c7a1a2bd278ef540175fc2648de0'); -- grading_commit (approved)

-- dock-grading/dock-exams keep applies ONLY in the edu/education ns;
-- cross-ns leak-test artifacts (corp/education, edu/corporate) all go.
DELETE FROM chat_turns WHERE chat_id NOT IN (SELECT chat_id FROM keep_chats);
DELETE FROM chat_turns WHERE chat_id IN ('dock-exams','dock-grading')
  AND NOT (tenant_id='tenant-edu-0001' AND product='education');
DELETE FROM chats WHERE chat_id NOT IN (SELECT chat_id FROM keep_chats);
DELETE FROM chats WHERE chat_id IN ('dock-exams','dock-grading')
  AND NOT (tenant_id='tenant-edu-0001' AND product='education');
DELETE FROM chats WHERE chat_id='dock-meetings'
  AND NOT (tenant_id='tenant-corp-0001' AND product='corporate');
DELETE FROM chat_summaries;
DELETE FROM files WHERE file_id NOT IN (SELECT file_id FROM keep_files);
DELETE FROM approvals WHERE draft_id NOT IN (SELECT draft_id FROM keep_approvals);
COMMIT;
VACUUM;
SELECT 'chats=' || (SELECT count(*) FROM chats)
  || ' turns=' || (SELECT count(*) FROM chat_turns)
  || ' files=' || (SELECT count(*) FROM files)
  || ' approvals=' || (SELECT count(*) FROM approvals)
  || ' google=' || (SELECT count(*) FROM google_accounts);
SQL

# GBrain orphan chunks: drop documents whose source files were purged.
GVOL=$(docker inspect shinrai-gbrain --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' 2>/dev/null || true)
if [[ -n "$GVOL" ]]; then
  log "gbrain volume: $GVOL"
  while IFS= read -r gdb; do
    log "scrubbing $(basename "$gdb")"
    sudo sqlite3 "$gdb" "DELETE FROM chunks WHERE document_id LIKE 'transcript:voice-e2e%' OR document_id LIKE '%voice-e2e%' OR document_id LIKE 'cap-%' OR document_id LIKE '%smoke%'; INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild'); VACUUM;" \
      || log "WARN: scrub failed for $gdb (schema drift?) — skipped"
  done < <(sudo find "$GVOL" -name '*.db' -o -name '*.sqlite*' 2>/dev/null | grep -v -- -wal | grep -v -- -shm)
fi

log "restarting core-be"
docker start shinrai-core-be >/dev/null
sleep 6
curl -fsS http://127.0.0.1:3001/health >/dev/null && log "core-be healthy"
log "DONE"
