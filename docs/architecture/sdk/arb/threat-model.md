---
title: Extension Threat Model
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Threat Model

> STRIDE-oriented review for a **future** Plugin Runtime. Not a claim that plugins are safe today — they do not exist.

---

## 1. Assets

| Asset | Sensitivity |
|---|---|
| Tenant documents, meetings, factory drawings | Critical |
| Chat history / memory facts | Critical |
| Moat approval tokens / HMAC secret | Critical |
| JWT / cred enc / SIL / Spark tokens | Critical |
| Edu vs Corp isolation | Critical |
| Host filesystem / git / terminal | High–Critical |
| Plugin audit integrity | High |

---

## 2. Adversaries

1. Malicious publisher (trojan plugin)  
2. Compromised update channel / MITM package  
3. Malicious tenant user enabling over-privileged plugin  
4. Cross-tenant attacker via confused deputy  
5. Plugin escape to host OS  
6. Supply-chain dependency inside payload  

---

## 3. Threats & mitigations (design)

| ID | Threat | Mitigation |
|---|---|---|
| T1 | Plugin reads other product (Edu↔Corp) | Product fence on every IPC; separate stores |
| T2 | Plugin mints approvals / sends email | No moat mint capability; approve stays human CAS |
| T3 | Plugin calls Spark/SIL | Broker deny; no tokens in worker env |
| T4 | Unsigned / tampered package | Signature + hash + revocation |
| T5 | Zip bomb / path traversal | Install validators |
| T6 | Capability confusion (declare low, get exec) | Closed catalogue + grant checks + no wildcards |
| T7 | Privilege escalation via Dev Runtime | Separate plugin host; deny critical caps in v1 third-party tier |
| T8 | Secret exfiltration via network | Default deny egress |
| T9 | DoS Core via plugin loops | Process isolation + CPU/mem/RPC limits + crash circuit breaker |
| T10 | Log injection / audit wipe | Structured logs; plugin cannot delete audit |
| T11 | SSRF via broker | Broker only allowlisted Core handlers; no open URL fetch |
| T12 | Rollback to vulnerable version | Revocation list blocks known-bad hashes |
| T13 | Marketplace trojans (future) | Signing, review checklist, staged publish — see marketplace doc |

---

## 4. Supply chain

- Require SBOM at Marketplace maturity  
- Pin/ban known-malicious hashes  
- Prefer WASM payload (smaller native attack surface)  
- No `npm install` at enable-time on customer hosts (ship deps inside signed payload)  
- Publisher key ceremony + revocation runbook (ops)  

---

## 5. Privilege escalation

Explicit **non-goals** for plugins:

- Becoming `system` principal  
- Reading `/internal/*`  
- Loading into Core process  
- Disabling Edu⟂Corp checks  
- Widening ApprovalActionKind  

Any design that requires the above is **ARB REJECT**.

---

## 6. Secret handling

| Secret | Plugin access |
|---|---|
| `SHINRAI_MOAT_SECRET` | Never |
| JWT signing secret | Never |
| SIL / Spark tokens | Never |
| Runtime service key | Never |
| OAuth refresh tokens | Never |
| Capability grant tickets | Opaque short-lived; not reusable off-box |

Worker env is an explicit allowlist (locale, plugin_id, scratch path) — not `process.env` passthrough.

---

## 7. Code signing

- Ed25519 (or equivalent) over canonical artifact  
- Production profiles: unsigned = reject  
- Key compromise → revoke key id; force re-sign; disable plugins under that key  
- Hash allow/deny lists for emergency response  

---

## 8. Residual risk (accept or defer)

| Risk | Notes |
|---|---|
| Logic abuse within granted low caps | Residual; rate limits + audit |
| Malicious but signed publisher | Trust/review process; not crypto |
| Side channels (timing) | Deferred |
| Native runtime if ever allowed | Separate Founder gate |

**ARB residual risk posture:** Accept only with Founder acknowledgement before 7.1.
