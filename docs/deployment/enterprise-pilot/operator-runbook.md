---
title: Operator Runbook — Enterprise Pilot
date: 2026-08-08
---

# Operator Runbook

## Daily operations

1. Check Core `/health` — `spark.live=true`.
2. Spot-check FE login page HTTPS.
3. Confirm tunnel process / systemd `shinrai-h200-tunnel` active (Profile A).
4. Glance GPU: `nvidia-smi` on H200 (no OOM).
5. Confirm overnight backup job succeeded.

## Log locations

| Component | Location |
|---|---|
| Core BE | `docker logs shinrai-core-be` or process stdout |
| FE | `docker logs shinrai-core-fe` / Next log |
| Hermes | `~/.shinrai/runtime/<product>/` + hermes `logs/` |
| GBrain | container logs |
| Tunnel | systemd journal / SSH `-v` log |
| SIL / Spark / OCR | H200 journals / bring-up logs |

## Restart procedures

| Service | Command |
|---|---|
| Product compose | `docker compose … up -d --force-recreate <svc>` |
| Hermes | restart systemd unit or `gateway run --replace` |
| Tunnel | restart `shinrai-h200-tunnel` / re-run tunnel script |
| Core only (laptop) | restart `npm run dev` / tsx `src/server.ts` with cleaned ambient env |

Shutdown / startup order: [Production Deployment Guide](production-deployment-guide.md).

## Common failures

| Symptom | Cause | Fix |
|---|---|---|
| Login **Failed to fetch** | CORS origin mismatch (`localhost` vs `127.0.0.1`) | Expand `CORS_ORIGIN` |
| `invalid_credentials` | Wrong password / no operator seed | Reset operator file; never enable prod dev-login casually |
| `spark.live=false` | Tunnel down / Spark not ready | Fix H200 + tunnel; recheck bearer |
| SIL 401 | Bad `SIL_INTEL_TOKEN` | Re-copy from H200 SIL; restart Core |
| GBrain empty search | Embed down | Spark embed path; `embed_configured` |
| Hermes down | `$HOME` vs `HERMES_HOME` mistake on Windows | Use dedicated var; genius → `:8910` |
| Approve 403 | Moat secret desync | Align BE + runtime `MOAT_SECRET` |
| Assistant 502 | Runtime key / bind host | `ops/ws-runtime-resync.sh`; bind `0.0.0.0` if Docker |

## Performance tuning

- Keep Spark B1 warm before opening users.
- Cap concurrent WR pipelines per tenant (scheduler limits).
- SSE: RP buffering off; 600s read timeout.
- Do not co-locate Product WS traffic on this pilot path.
- OCR/ASR CPU/GPU contention: serialize heavy jobs off genius peak.

## Escalation

1. Capture `/health` JSON + last 200 log lines (redact tokens).
2. Note SHA + flag matrix.
3. Founder / PM for any Plugin Runtime or architecture change request — **refuse**; Phase 7.1 only after pilot + approval.
