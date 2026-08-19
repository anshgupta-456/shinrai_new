---
title: Production Runbook
tags:
  - deployment
  - production
  - operations
---

# Production Runbook

For first bring-up (manual steps, SSH, tunnels, stay-alive after logout) see
[Start the stack (manual + SSH)](../RUNBOOK-STARTUP.md).

Operating a live SHINRAI site: the reference deployment is the workstation
(`shristyverse-win`, WSL2 Ubuntu-24.04) serving `shinrai.shristyverse.com`; client sites
follow the appliance contract in `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`.

## Golden rules (binding)

1. **Fail-closed beats fail-open.** If a secret is missing, the affected path returns
   4xx/5xx — never a permissive default. Don't "fix" this by weakening a guard.
2. **No raw model access for clients.** Browsers/edge clients talk to Core only.
3. **Per-site secrets.** Fresh `SHINRAI_MOAT_SECRET` + `SUPABASE_JWT_SECRET` per client
   site — never reused. Secrets never enter git.
4. **Snapshot before destructive ops.** restic first; move to archive, don't delete.
5. **Verify after.** Live domain returns 200 + `docker ps` healthy after any change.

## Deploy / update

```bash
# from the repo root on the WS
git pull                       # Forgejo is the remote of record
bash ops/ws-product-deploy.sh  # rebuild + up + runtime homes + smoke
```

The deploy script starts per-product hermes runtimes
(`SHINRAI_PRODUCTS="corporate education"` loop), ensures the factory vision server, and
runs browser verification (`ops/browser-1per-tier-verify.mjs`,
`ops/browser-factory-tier-verify.mjs`).

## After a reboot

```bash
bash ops/ws-factory-vision-12b.sh   # or the full ws-product-deploy.sh
```

Orphaned agent runs are reaped automatically at BE boot (`runtime_orphaned`).

## Backups (3-2-1, automated)

- restic **campus job**: projects + factory share + docs + ops + Forgejo data + configs
  → repos on **E:** *and* **F:** (two physical disks), daily systemd timer + manual
  `campus-backup.sh` before any risky op.
- Passwords held in three places (WS config, operator machine, password manager) —
  *a backup with a lost password is not a backup*.
- **Monthly restore drill:** restore one snapshot to scratch and diff spot-check.

## Monitoring & health

| Check | Command / URL |
|---|---|
| BE liveness + version | `curl localhost:3001/health` (boot marker `shinrai-be-p9`) |
| GBrain capability | `curl localhost:8210/health` (`embed_configured`, `rerank_configured`) |
| Factory + sidecars | `curl localhost:8420/health` |
| Containers | `docker ps` — everything `Up`/healthy |
| Ingress | `https://shinrai.shristyverse.com` returns 200 |
| Logs | `docker logs shinrai-core-be` — prefixes `[shinrai-be] [sync] [brain] [approvals]` |

## Incident quick table

| Symptom | Likely cause | First move |
|---|---|---|
| Every approve → 403 | `SHINRAI_MOAT_SECRET` unset/mismatch | compare BE env vs runtime home `.env` `MOAT_SECRET` |
| All authed routes 401 | `SUPABASE_JWT_SECRET` unset/<32 | check `deploy/product/.env`; FE and BE must share it |
| Assistant 503 for one product | that product's runtime down / key unset | `curl :880x/health` with the runtime key; re-run `mk-home.sh` boot |
| Search returns `[]` everywhere | `SHINRAI_BRAIN_URL` unset or gbrain down | `/health` on 8210; grounding is silently OFF when unset |
| Ingest 503 on scans | OCR server down (`SHINRAI_OCR_URL`) | check `:8829/health`; density gate is fail-closed by design |
| Factory jobs stuck | check `:8421`/`:8422` sidecars; restart marks orphans failed | re-submit from the FE |
| Draft stuck `approving` | indeterminate executor failure | **operator decision** — inspect logs; this state is intentional |

## Security posture checklist (per site)

- [ ] `SHINRAI_ALLOW_DEV_LOGIN=0` (must reach **core-be**, not just core-fe)
- [ ] `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_DEMO_ONLY_AUTH` per the site's auth posture
- [ ] Fresh moat + JWT secrets minted; runtime keys per product
- [ ] All service ports loopback-bound; only the tunnel/RP exposed
- [ ] `SHINRAI_ALLOWED_PRODUCTS` matches the license

!!! warning "TODO – requires architectural clarification"
    The intended production combination of `SHINRAI_DEMO_ONLY_AUTH` /
    `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_ALLOW_DEV_LOGIN` is not documented in-repo, and
    demo-tenant seeding coexists with per-user tenants (Phase A auth). Confirm the GA
    posture before a client deployment.

## Related

- [Docker](docker.md) · [GPU](gpu.md) · [Configuration](configuration.md)
- [Architecture → Deployment](../architecture/deployment.md)
- [Authentication & the Moat](../architecture/authentication.md)
