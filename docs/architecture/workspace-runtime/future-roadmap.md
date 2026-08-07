---
title: Workspace Runtime — Future Programme Roadmap
date: 2026-08-07
status: roadmap-only
authority: WR ARB · OAD-SIL-WR-002 · SIL Expansion Blueprint
---

# Future Programme Roadmap

!!! danger "No implementation"
    This page defines **future programmes only**. None are authorized to start without Founder approval after stabilization.

---

## 0. Immediate (authorized by ARB Conditional GO)

| Programme | Intent |
|---|---|
| **Platform Stabilization (this)** | Docs, audits, checklists — **in progress / complete as docs** |
| **Optional WR-S Hardening** (future brief) | ACL, metrics, orphan tooling, façade enforcement — **code only after Founder go** |

---

## 1. Developer Runtime

| Field | Value |
|---|---|
| **Why** | Internal forge/kaizen needs repo-scoped read/search/patch/terminal under ToolPort — blueprint §14 |
| **Dependencies** | Stable WR SoR · ToolPort allowlists · Desktop/MCP posture · on-prem sandbox policy |
| **Entry criteria** | Founder APPROVE · ACL trusted for automation principals · path-traversal mutation tests designed |
| **Exit criteria** | Allowlisted tools only · no ApprovalActionKind widen · Edu⟂Corp walls · no tenant-default enablement |
| **Must not** | Ship cloud coding agents against tenant docs · bypass Moat |

---

## 2. Plugin Runtime

| Field | Value |
|---|---|
| **Why** | Extend WR with third-party/product plugins without forking Core |
| **Dependencies** | WR-S hardening · signed plugin manifest OAD · ToolPort/Moat interaction rules |
| **Entry criteria** | Founder APPROVE · security review · no Spark access from plugins |
| **Exit criteria** | Sandbox · allowlist · audit · kill switch · hermetic tests |
| **Must not** | Become second Hermes · load models · land side effects without Moat |

---

## 3. Marketplace

| Field | Value |
|---|---|
| **Why** | Distribute signed plugins/recipes commercially |
| **Dependencies** | Plugin Runtime exit · signing PKI · license gates · on-prem distribution story |
| **Entry criteria** | Plugin Runtime GA-capable · Founder APPROVE commerce/legal |
| **Exit criteria** | Signed artifacts only · revoke path · no unsigned load |
| **Must not** | Pull cloud LLM plugins into tenant data plane |

---

## 4. Enterprise Collaboration

| Field | Value |
|---|---|
| **Why** | Multi-user workspaces with roles (owner/member/admin) — closes ACL-1/2 |
| **Dependencies** | Core auth memberships · WR ACL model · audit |
| **Entry criteria** | Founder APPROVE ACL brief · mutation-proven separation tests |
| **Exit criteria** | Permission matrix enforced · destroy owner-gated · member cannot escalate |
| **Must not** | Row-level hacks that break Edu⟂Corp |

---

## 5. Execution Graph

| Field | Value |
|---|---|
| **Why** | Product visibility into static recipe chains / pipeline stages (UX + approved static chain ids) |
| **Dependencies** | Pipeline preferred path · event payload tightening |
| **Entry criteria** | Founder APPROVE · **explicit non-supersession of OAD-P4-4** (no free-form LLM DAG) |
| **Exit criteria** | Static chain catalogue only · progress UI · cancel unified |
| **Must not** | LLM-emitted arbitrary DAGs · digest model routing · swarm debate |

---

## 6. Sequencing recommendation

```text
Stabilization docs (done)
    → Founder choose: WR-S hardening (ACL/metrics) OR hold
        → Enterprise Collaboration (ACL)
            → Developer Runtime (internal)
                → Plugin Runtime
                    → Marketplace
        ↘ Execution Graph (UX) can parallel after Pipeline preference adopted
```

**WR-9** as a name should mean **one** Founder-chosen programme above — not “all of them.”

---

## 7. Explicitly rejected until OAD

- Autonomous multi-agent debate / voting  
- Recursive agent spawn  
- WR-owned inference  
- Second Moat  
