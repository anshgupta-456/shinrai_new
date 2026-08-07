---
title: Enterprise Deployment Checklist
date: 2026-08-08
---

# Enterprise Deployment Checklist

## Installation

- [ ] Checkout pinned release SHA on product host
- [ ] Create `shinrai-net` / networks as required
- [ ] Fill `deploy/enterprise-pilot/.env.example` → site `.env` (secrets off-git)
- [ ] Bring up H200 AI plane (Spark B1, SIL, OCR, ASR, Ingest)
- [ ] Start tunnels (`ops/h200-spark-laptop-tunnel.sh` or systemd unit)
- [ ] Start GBrain + Core + FE (compose Era B overlay) **or** laptop process plane
- [ ] Start Hermes corporate (systemd / resync)
- [ ] Install nginx/Caddy TLS; DNS A/AAAA records
- [ ] `CORS_ORIGIN` = public FE origin; `SHINRAI_ALLOW_DEV_LOGIN=0`
- [ ] Smoke: login · `/health` · one grounded query · one SIL intel path if WR on
- [ ] Confirm Product WS unused; Plugin Runtime absent

## Upgrade

- [ ] restic / `ops/ws-sqlite-consistent-backup.sh` snapshot
- [ ] Note current SHA; pull target SHA
- [ ] Migrate DB if release notes require
- [ ] Rolling: AI plane (if needed) → tunnels → GBrain → Hermes → Core → FE → RP
- [ ] Re-run `ops/enterprise-pilot/regression.sh`
- [ ] Browser login + one agent turn

## Rollback

- [ ] `git checkout <previous-sha>`
- [ ] Redeploy compose / processes
- [ ] Restore DB snapshot only if schema migrated forward-incompatibly
- [ ] Verify `/health` + login
- [ ] Record incident ticket

## Backup

- [ ] Daily: `ops/ws-sqlite-consistent-backup.sh` + campus restic (E:+F: or site equivalent)
- [ ] Include: Core SQLite, GBrain volumes, Hermes homes (no secrets in git backups), SIL metadata store if on product disk
- [ ] Encrypt restic; passwords in password manager ×3

## Restore

- [ ] `ops/ws-restore-drill.sh` (non-destructive) monthly
- [ ] Full restore to scratch; integrity check; spot-check chat/approvals counts

## Disaster recovery

- [ ] RPO/RTO documented with client
- [ ] Cold start from backup + model re-pull on H200
- [ ] Tunnel/DNS runbook printed offline
- [ ] Moat/JWT re-mint procedure if secrets compromised

## Certificate renewal

- [ ] ACME or corp CA calendar ≤ 30 days before expiry
- [ ] Reload RP; verify HTTPS
- [ ] No private key in git

## Credential rotation

- [ ] JWT secret rotation ⇒ all sessions invalidate; communicate downtime
- [ ] Moat secret rotation ⇒ coordinate BE + Hermes homes
- [ ] `SIL_INTEL_TOKEN` / `SHINRAI_SPARK_TOKEN` rotate on H200 + product `.env`; restart Core
- [ ] Hermes `API_SERVER_KEY` + BE runtime key pairs
- [ ] Operator password file rotation (`auth_version` bump)
