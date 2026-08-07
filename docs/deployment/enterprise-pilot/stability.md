---
title: Stability Harness — Enterprise Pilot
date: 2026-08-08
---

# Stability Harness

Script: `ops/enterprise-pilot/stability.mjs`

## What it covers

| Check | Behavior |
|---|---|
| Service uptime loop | Poll Core / FE / GBrain / SIL / Hermes / OCR health |
| Repeated pipeline | Hermetic WR pipeline unit path via `npm run test:workspace` subset **or** live SIL ping |
| Concurrent users | Parallel unauth health + authed probes when `PILOT_TOKEN` set |
| Concurrent workspaces | Covered by WR concurrency unit tests in regression |
| Memory sampling | Process RSS samples on Node host (best-effort Windows/Linux) |
| Restart recovery | Optional `--restart-probe` hits Core after SIG (manual) |
| SSE reconnect | Desktop experience SSE tests in `desktop/experience` gate |

## Usage

```bash
# Compressed pilot smoke (~10–15 min)
node ops/enterprise-pilot/stability.mjs --duration-min 15 --interval-sec 30

# Full 8-hour enterprise gate (run overnight on pilot host)
node ops/enterprise-pilot/stability.mjs --duration-min 480 --interval-sec 60 \
  --out docs/deployment/enterprise-pilot/evidence/stability-$(date +%Y%m%d).json
```

Environment (optional):

| Var | Meaning |
|---|---|
| `CORE_URL` | default `http://127.0.0.1:3001` |
| `FE_URL` | default `http://127.0.0.1:3137` |
| `GBRAIN_URL` | default `http://127.0.0.1:8210` |
| `SIL_URL` | default `http://127.0.0.1:8700` |
| `HERMES_URL` | default `http://127.0.0.1:8801` |
| `OCR_URL` | default `http://127.0.0.1:9010` |
| `SIL_INTEL_TOKEN` | enables live SIL ping |
| `PILOT_TOKEN` | JWT for authenticated concurrency (optional) |

## Pass criteria

- ≤1% health poll failures over the window (excluding planned maintenance).
- No sustained growth: RSS slope alert if >20% over window without traffic change.
- Live SIL ping (when token set) succeeds ≥99% when Spark ready.
- Full 8h evidence JSON attached to Production Readiness Report before **unconditional** pilot GO.
