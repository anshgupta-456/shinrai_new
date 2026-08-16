---
title: Permission Model
date: 2026-08-07
status: normative
---

# Permission Model

Capability-based. **No unrestricted plugins.**

## Principals

| Principal | Phase 7 |
|---|---|
| `user` | May use public/experimental Core routes with JWT |
| `workspace_agent` | WR agents via Core when WR flag on — first-party only |
| `system` | Service-key / internal paths |
| `extension` | **All grants `allowed_in_phase7: false`** |

## Rules

1. Extensions cannot execute any capability in Phase 7.  
2. High/critical capabilities (terminal.exec, git.write, filesystem.write) remain sandbox-bound inside Developer Runtime for authenticated users — not open to third-party code.  
3. Moat approve/reject stays human CAS; `approvals.read` does not imply execute.  
4. Edu⟂Corp separation and product header law unchanged.  

Integrity check: `assertNoExtensionExecution()` must pass on every manifest build.
