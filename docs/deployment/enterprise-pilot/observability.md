---
title: Observability — Enterprise Pilot
date: 2026-08-08
---

# Observability

## Health endpoints

| Service | Endpoint | Expect |
|---|---|---|
| Core | `GET /health` | 200; `phase`; `spark.live` |
| FE | `GET /` or `/login` | 200 |
| Hermes | `GET /health` | 200 |
| GBrain | `GET /health` | `embed_configured` |
| SIL | `GET /health` | `ok` / ready |
| Spark | `GET /health/ready` | bearer; 200 |
| OCR | `GET /health` | `model_loaded` |
| ASR / Ingest | `/health` | 200 |
| Platform (flag on) | `GET /agent/platform/health` | auth required |

## Structured logging

| Plane | Where |
|---|---|
| Core BE | stdout / `docker logs shinrai-core-be` — JSON/line prefixes `[shinrai-be]` |
| Hermes | `$HERMES_HOME` / hermes logs (`agent.log`, `errors.log`, `gateway.log`) |
| SIL | H200 process/journal for SIL service |
| Spark | H200 Spark gateway logs |
| FE | Next stdout |

Operators should ship logs to the site SIEM **without** exporting tenant document bodies off-prem if contract forbids it.

## Metrics / tracing

| Signal | Source |
|---|---|
| Spark capacity | Spark `/shinrai/capacity` / `/shinrai/metrics` (when enabled) |
| Core spark latency | `/health` → `spark.latency_ms` |
| GPU util | `nvidia-smi` on H200 (cron or node_exporter) |
| Disk | product DB volume + GBrain data + SIL store + H200 model disk |
| Memory | Core RSS; Hermes; GBrain; H200 VRAM |

Distributed tracing is **optional** for this pilot; do not block GO on OpenTelemetry if not deployed. Prefer health + structured logs + GPU/disk gauges.

## Crash reporting

- Docker `restart: unless-stopped` on product compose services.
- systemd `Restart=` on tunnel + Hermes units.
- Core boot recovery suspends sticky WR runs (no silent auto-resume of inference).

## Operator sample commands

```bash
curl -s http://127.0.0.1:3001/health | jq .
curl -s http://127.0.0.1:8210/health | jq .
nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv
df -h ~/.shinrai /var/lib/docker
```
