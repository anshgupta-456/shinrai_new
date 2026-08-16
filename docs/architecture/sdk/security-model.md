---
title: Security Model
date: 2026-08-07
status: normative
---

# Security Model (SDK / Extension Contract)

1. **Core is the only public ingress** for tenant data APIs.  
2. **Fail-closed** auth, product separation, moat CAS.  
3. **No third-party code execution** in Phase 7.  
4. **Secrets** (JWT, moat, SIL, Spark, cred enc, runtime service key) stay server-side.  
5. **Capability risk tiers** gate future Plugin Runtime design — critical caps need human/moat or hard deny.  
6. **Sandbox today** exists only inside first-party Developer Runtime — not an extension host.  
7. Forbidden programme env flags rejected by Platform Integration validation.  
8. Manifest integrity: no internal path classified public; no extension principal allowed to execute.
