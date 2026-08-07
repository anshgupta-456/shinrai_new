---
title: Extension Operational Model
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Operational Model

> Design for future Plugin Runtime observability. No metrics/tracing code in 7.0.5.

---

## 1. Logging

| Stream | Content | Redaction |
|---|---|---|
| Core `plugin.*` | lifecycle, grants, denies | secrets, raw tokens, PII minimization |
| Supervisor | spawn/kill/OOM | paths only under plugin store |
| Worker | `log.emit` RPC | size-capped; no tenant raw docs by default |

Correlation: `request_id` + `plugin_id` + `tenant_id` + `product`.  
Plugins cannot raise log level of Core.

---

## 2. Metrics (design names)

- `plugin_enabled_count{product}`  
- `plugin_ipc_requests_total{plugin_id,capability,result}`  
- `plugin_ipc_latency_ms`  
- `plugin_crash_total`  
- `plugin_deny_total{reason}`  
- `plugin_resource_memory_bytes`  
- `plugin_install_fail_total{reason}`  

Export via existing on-prem metrics path when 7.1 lands — never to cloud by default.

---

## 3. Tracing

Optional OpenTelemetry-style spans:

`plugin.enable` → `sandbox.spawn` → `ipc.capability` → `broker.handler`

Trace tenant data payloads **off** by default (metadata only).

---

## 4. Crash handling

1. Worker exit ≠ 0 → supervisor records crash  
2. Restart with backoff (e.g. 3 attempts / 10 min)  
3. Exceed threshold → auto-**disable** + notify operator  
4. Core continues serving first-party traffic  
5. Audit `plugin.crash` / `plugin.circuit_open`  

Core must not block request threads on plugin CPU (async IPC with timeouts).

---

## 5. Health reporting

| Probe | Meaning |
|---|---|
| Supervisor liveness | process up |
| Worker heartbeat | plugin responsive |
| Grant epoch freshness | config sync |
| Capability self-test (optional) | low-risk ping |

Surface on future `/agent/platform` or ops health — **not** a reason to expose Spark tokens.  
Phase 7.0 `/health` may list `SHINRAI_PLUGIN_RUNTIME` only when such a flag exists and is Founder-allowed; today forbidden env remains error in platform config.

---

## 6. Operator runbook sketch

- Disable plugin  
- Revoke capability  
- Collect supervisor logs + audit slice  
- Revoke publisher key if supply-chain incident  
- Rollback version  
- Uninstall + retain audit  

Backup: plugin store included in appliance backup design; restore does not auto-enable without policy.
