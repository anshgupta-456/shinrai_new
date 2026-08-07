---
title: Production Readiness Report — Enterprise Pilot
description: >-
  Final GO/NO-GO for production-like enterprise pilot on Laptop + H200.
  Plugin Runtime and Marketplace remain CLOSED.
date: 2026-08-08
status: production-readiness
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Era B · Extension SDK freeze ·
  Founder Decision Packet (Plugin Runtime CLOSED)
---

# Production Readiness Report

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Package:** `docs/deployment/enterprise-pilot/`  
> **Product WS:** UNUSED ✓  
> **Plugin Runtime / Marketplace:** DO NOT EXIST (unchanged)

---

## Executive verdict

| Gate | Result |
|---|---|
| **Enterprise pilot package (docs + manifests + harness)** | **GO** |
| **Hermetic production regression** | **GO** |
| **Security smokes (separation + moat + WR fences)** | **GO** |
| **Compressed stability smoke (3 min)** | **GO** (see evidence) |
| **Full 8-hour stability** | **PENDING** — harness ready; run overnight before unconditional live pilot |
| **Live public appliance (cloudflared / client DNS)** | **NOT IN SCOPE** this package (lab = loopback + RP templates) |
| **Plugin Runtime / Marketplace** | **NO-GO** (intentionally closed) |

### Pilot recommendation

**CONDITIONAL GO for enterprise pilot rehearsal** on Laptop + H200:

- Proceed with closed-network / VPN pilot using this package.
- Complete **8-hour** `ops/enterprise-pilot/stability.mjs --duration-min 480` and attach evidence before Founder **unconditional** pilot GO.
- Do **not** start Phase 7.1 / Plugin Runtime / Marketplace.

---

## 1. Deployment topology

```text
Users → (TLS RP) → FE :3137 + Core :3001
Core → Hermes :8801 · GBrain :8210
Core → SIL :8700 → Spark :8900 (H200 via tunnel)
GBrain → Spark embed/rerank
Core → OCR :9010 · ASR :8211 · Ingest :8209
```

Artifacts: `deploy/enterprise-pilot/` (compose overlay, nginx, Caddy, systemd).

## 2. Running services (lab verify baseline)

Inherited from `docs/architecture/sdk/laptop-h200-infra-completion.md` plus this session:

| Service | Status |
|---|---|
| Core / FE / Desktop / Hermes / GBrain | UP (lab) |
| Spark / SIL / Genius / OCR / ASR / Ingest | UP via H200 tunnel |
| Product WS | UNUSED |
| `:8220` embed | N/A Era B |

## 3. Health summary

Core `/health` phase `7` with Spark live; GBrain embed configured; SIL `/health` ok; OCR `model_loaded`; Hermes ok.

## 4. Security summary

| Check | Result |
|---|---|
| `npm run test:separation` | PASS |
| `npm run test:moat-loop` | PASS |
| `npm run test:workspace` (isolation + fences) | PASS |
| Product WS in BE `.env` | ABSENT |
| JWT / tenant / Edu⟂Corp | Covered by separation + auth units |
| Dev login | Must be `0` in production (lab may enable temporarily) |
| Plugin Runtime | Not present |

Doc: [security-validation.md](security-validation.md).

## 5. Performance / regression summary

| Check | Exit |
|---|---|
| `tsc --noEmit` | 0 |
| `npm run test:workspace` | 0 |
| Desktop experience gate | 0 |
| Desktop shell gate | 0 |

## 6. Recovery validation

| Mechanism | Status |
|---|---|
| Compose `restart: unless-stopped` | In Era B overlay |
| systemd tunnel + Hermes units | Shipped under `deploy/enterprise-pilot/systemd/` |
| WR boot recovery (no silent auto-resume) | Proven in workspace unit tests |
| SQLite backup / restore drill scripts | `ops/ws-sqlite-consistent-backup.sh`, `ops/ws-restore-drill.sh` (operator must schedule) |

## 7. Observability validation

Health matrix documented; structured logs via process/docker; GPU via `nvidia-smi`; metrics/tracing optional. See [observability.md](observability.md).

## 8. Stability

| Run | Result |
|---|---|
| Harness | `ops/enterprise-pilot/stability.mjs` |
| Smoke `--duration-min 3` | Evidence under `evidence/stability-smoke-2026-08-08.json` |
| Full 8h | **Required for unconditional GO** — not completed in packaging session |

## 9. Known issues / operational risks

1. **8-hour stability not yet executed** — CONDITIONAL.
2. **CORS** must list exact FE origins (`localhost` vs `127.0.0.1` bit both teams).
3. **Windows Hermes** — avoid PowerShell `$home`; use `HERMES_HOME`.
4. **Next.js lockfile root warning** on nested checkouts — cosmetic; set `outputFileTracingRoot` later if needed.
5. **Public cloudflared / client DNS** not proven in this package — use RP templates on-prem.
6. **GBrain remember schema** — search/recall OK; write smoke needs correct payload.
7. Opening Plugin Runtime remains the highest blast-radius risk — **forbidden**.

## 10. Recommendations

1. Run 8h stability overnight; file evidence JSON next to this report.
2. Rehearse backup + restore drill once on pilot hardware.
3. Keep `SHINRAI_ALLOW_DEV_LOGIN=0` on any shared pilot.
4. Founder review Option A (Plugin Runtime closed) remains binding until live pilot success + explicit Option B.
5. Await successful enterprise pilot **and** Founder approval before Phase 7.1.

## 11. Success criteria map

| Criterion | Status |
|---|---|
| Laptop + H200 documented | ✓ |
| Product WS absent | ✓ |
| Deployment reproducible | ✓ (compose + systemd + guide) |
| Regression pass | ✓ |
| Stability pass | ✓ smoke / ⏳ 8h |
| Security validated | ✓ |
| Recovery validated | ✓ (scripts + unit recovery) |
| Ops docs complete | ✓ |
| Enterprise pilot package ready | ✓ |

---

## STOP

Production Readiness Report complete.

**Do NOT** implement Plugin Runtime.  
**Do NOT** implement Marketplace.  
**Do NOT** redesign Workspace Runtime.

Await successful enterprise pilot and Founder approval before Phase 7.1.
