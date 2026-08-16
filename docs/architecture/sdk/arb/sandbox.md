---
title: Sandbox Architecture Specification
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Sandbox Architecture Specification

> **Design only.** No sandbox host is implemented. First-party Developer Runtime sandboxes are **not** the plugin host.

---

## 1. Goals

1. Third-party code never shares the Core BE address space.  
2. All product data access is **capability-mediated IPC** through Core.  
3. Default deny: network, host filesystem, process spawn, GPU, Spark/SIL.  
4. Crash of a plugin cannot crash Core or other tenants.  
5. Enforce Edu⟂Corp and tenant fences even if plugin is malicious.

---

## 2. Process model

| Component | Role |
|---|---|
| **Core BE** | Control plane: registry, grants, audit, IPC server, kill switch |
| **Sandbox supervisor** | Spawns/reaps per-plugin (or per-session) workers; applies cgroups/Job Objects |
| **Plugin worker** | Runs payload under isolate (WASM preferred for v1 design) |
| **Broker** | Inside Core: maps capability RPCs → existing first-party APIs |

**Recommended v1:** one worker process per enabled plugin per (tenant × product).  
**Rejected:** in-process `require()` / dynamic `import()` of plugin code in Core.

```
Core ──spawn──► Supervisor ──jail──► Worker (plugin)
         ▲                    │
         └──── IPC (UDS / named pipe; length-prefixed JSON or capnp)
```

On Windows appliance / WSL deployments, prefer Unix domain sockets inside WSL or an equivalent restricted local IPC; never expose plugin IPC on the public Cloudflare ingress.

---

## 3. IPC

**Allowlisted request types only** (examples):

| RPC | Required capability | Core action |
|---|---|---|
| `cap.brain.search` | `brain.search` | Call existing brain path; strip embeddings |
| `cap.meeting.read` | `meeting.read` | Scoped meeting read APIs |
| `cap.factory.search` | `factory.search` | Factory-intel search |
| `log.emit` | (none / always) | Structured log with plugin_id redaction rules |
| `health.ping` | (none) | Liveness |

**Denied RPC classes:** raw SQL, `child_process`, host `fs`, HTTP client, Spark submit, SIL intel, moat mint, `/internal/read`.

Every request carries: `plugin_id`, `tenant_id`, `product`, `grant_epoch`, `request_id`.  
Core rejects mismatched tenant/product or stale `grant_epoch`.

---

## 4. Filesystem access

| Path class | Policy |
|---|---|
| Host workspace / repo | **Deny** by default |
| Plugin payload dir | Read-only inside worker |
| Plugin scratch dir | Private ephemeral volume; wiped on disable |
| Core DB / blobs / restic | **Deny** |
| Capability `filesystem.read/write` | Mediated via Dev Runtime–style ToolPort **only if granted**; paths confined to operator-approved roots — never silent host FS |

Design default for third-party plugins: **no filesystem capabilities** until a separate Founder-gated “trusted partner” tier.

---

## 5. Network policy

| Egress | Default |
|---|---|
| Public internet | **Deny** |
| LAN / metadata endpoints | **Deny** |
| Core IPC only | **Allow** (local) |
| Explicit HTTPS allowlist | Founder-gated; logged; never for tenant raw email without moat |

Plugins must not embed their own cloud LLM calls for tenant content (on-prem invariant).

---

## 6. Resource limits

From manifest `resources` + host caps:

| Limit | Design floor |
|---|---|
| Memory | hard cap (e.g. 256–512 MB) |
| CPU | cgroup/Job Object percent |
| Wall clock per RPC | timeout → kill request |
| Process lifetime | idle reclaim |
| Concurrent RPCs | small N per plugin |
| Disk scratch | quota |

OOM / timeout → worker restart or disable after threshold (see [operations](operations.md)).

---

## 7. Isolation boundaries

1. **Process** — separate OS process  
2. **User / namespace** — distinct OS user or container where available  
3. **Filesystem** — private mount / directory jail  
4. **Network** — netns or firewall default-deny  
5. **Capability** — grant tickets + runtime checks  
6. **Product** — Edu⟂Corp header/token fence in Core broker  
7. **Secret** — no env inheritance of `MOAT_SECRET`, JWT secret, SIL/Spark tokens, cred enc keys  

---

## 8. Relationship to Developer Runtime

| | Dev Runtime | Plugin Sandbox |
|---|---|---|
| Code owner | First-party / operator workspace | Third-party publisher |
| Purpose | Coding tools for the user | Extension features |
| Trust | Tenant operator | Untrusted by default |
| Implementation today | Exists (Phase 6) | **Does not exist** |

Do **not** reuse Dev Runtime as a plugin host without an explicit 7.1 design amendment — threat models differ.

---

## 9. Phase 7.1 implementation note

When coding is authorized, ship in order: supervisor skeleton → IPC allowlist → one low-risk capability (`brain.search`) → critical caps last (or never for third-party).  
Until then: **zero** sandbox code in this programme.
