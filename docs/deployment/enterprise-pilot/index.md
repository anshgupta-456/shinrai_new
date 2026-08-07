---
title: Enterprise Pilot Package (Phase 7.0.7)
description: >-
  Production-like deployment, hardening, and operations package for Laptop + H200.
  Plugin Runtime and Marketplace remain CLOSED.
date: 2026-08-08
status: enterprise-pilot-package
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Era B · Extension SDK freeze ·
  Founder Decision Packet (Plugin Runtime CLOSED)
---

# Enterprise Pilot Package

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Topology:** Product plane (laptop / client CPU box) + AI plane (H200 / Spark)  
> **Product WS:** **MUST REMAIN UNUSED**  
> **Plugin Runtime / Marketplace:** **DO NOT EXIST** — do not implement

Frozen (do not redesign): Workspace Runtime · Developer Runtime · Meeting / Factory / Brain Intelligence · Platform Integration · Extension SDK.

## Package contents

| Doc | Purpose |
|---|---|
| [Production Deployment Guide](production-deployment-guide.md) | Architecture, ports, firewall, TLS, env, start/stop/recovery |
| [Reverse Proxy](reverse-proxy.md) | HTTPS, SSE/WebSocket, FE/Core/SIL/GBrain/OCR health |
| [Security Validation](security-validation.md) | JWT, ns isolation, secrets, audit, Product WS absence |
| [Observability](observability.md) | Health, logs, metrics, disk/GPU |
| [Deployment Checklist](deployment-checklist.md) | Install · upgrade · rollback · backup · DR · certs · rotation |
| [Operator Runbook](operator-runbook.md) | Daily ops, troubleshooting, restarts, log paths |
| [Stability Harness](stability.md) | Long-run / concurrent / SSE reconnect procedures |
| [Production Readiness Report](production-readiness-report.md) | Final GO / NO-GO |

## Deploy artifacts

| Path | Role |
|---|---|
| `deploy/enterprise-pilot/` | Era B compose overlay, nginx/Caddy, systemd units, `.env.example` |
| `ops/enterprise-pilot/` | Regression, security, stability scripts |

## Binding law

```text
Desktop → Core → Workspace Runtime → Pipeline → Recipe → Tool → ToolPort
  → (product) → SIL → Spark
```

Clients never call Spark / SIL / Genius / OCR / ASR / Embed directly.
