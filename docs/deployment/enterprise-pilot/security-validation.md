---
title: Security Validation — Enterprise Pilot
date: 2026-08-08
---

# Security Validation

## Scope

Confirm production-like security **without** opening Plugin Runtime or Marketplace, and **without** Product WS dependency.

## Controls

| Control | Mechanism | How to verify |
|---|---|---|
| JWT | HS256 `SUPABASE_JWT_SECRET`; `auth_version` binding | `npm run test:unit` (auth tests); unauth `/auth/session` → 401 |
| Tenant isolation | ns SQLite + `requireAuth` | `npm run test:separation` |
| Edu⟂Corp | product header / membership | separation smoke both directions |
| Workspace isolation | WR ns + owner checks | `test:workspace` lifecycle / foreign tenant cases |
| Developer sandbox | path jail · no SIL spawn in local tools | Dev Runtime architecture fences in `test:workspace` |
| Factory isolation | factory product + factory brain | Factory SKU walls; factory intelligence mounts |
| Meeting isolation | meeting ns + intel flags | Meeting intelligence smokes |
| Brain isolation | GBrain per-(tenant,product) | Brain grounding / brain-intel smokes |
| Moat | HMAC approve-then-send | `npm run test:moat-loop` |
| Secrets | env / `0600` files; never git | Audit `.env` not tracked; `git check-ignore` |
| Audit | WR audit append-only; platform activity | unit tests + platform integration smoke |
| Product WS | absent | No `shristyverse-win` in env; DNS unused |
| Dev login | off in prod | `SHINRAI_ALLOW_DEV_LOGIN=0` |

## Automated gate

```bash
bash ops/enterprise-pilot/security.sh
# or manually from projects/shinrai/BE:
npm run typecheck
npm run test:separation
npm run test:moat-loop
npm run test:workspace
```

## Manual probes

1. `GET /health` — no secrets in body.
2. Cross-origin login without allow-listed `CORS_ORIGIN` → browser fail-closed.
3. Token from tenant A cannot read tenant B resources (separation suite).
4. Factory product header with corporate token → 403/empty.
5. Confirm `SIL_INTEL_TOKEN` / `SHINRAI_SPARK_TOKEN` / moat / JWT not logged at info level.

## Production posture checklist

- [ ] `SHINRAI_ALLOW_DEV_LOGIN=0`
- [ ] Fresh per-site JWT + moat secrets
- [ ] Ports loopback-bound; RP is sole ingress
- [ ] No Product WS URLs
- [ ] No FastLane unless explicitly licensed eval
- [ ] Plugin Runtime / Marketplace flags absent
- [ ] Operator password file `0600`, non-symlink (Core auth boundary)
