---
title: Spark GPU Runtime — B8 Observability
description: Status, metrics honesty, ledger_only GPU fields.
date: 2026-08-08
status: IMPLEMENTED (honest nulls)
---

# Spark GPU Runtime — B8 Observability

> **Status:** **IMPLEMENTED** with truthful labels — no fake NVML

## Surfaces

| Endpoint | Role |
|----------|------|
| `GET /v1/status` | Residency, budget, queues snapshot |
| `GET /admin/status` | Same behind admin gate |
| `GET /metrics` | Prometheus text (`NullMetricsSink.render()` empty, never 501) |

## GPU fields

- Capability `ledger_only`
- Utilization / temperature: **null** (unavailable) — control plane must not poll NVML
- Weight bytes at load: **measured**
- Outstanding admit / ledger: **estimated** admit accounting

## Hardening counters (B3–B7)

- `spark_plugins_inflight_requests` (gauge)
- `spark_engine_recover_reloads_total{outcome=…}`
- `spark_scheduler_cancels_total{reason=client_gone}`
- Existing residency promotion / transition counters

Keep health endpoints cheap; no NVML loop in the control plane.
