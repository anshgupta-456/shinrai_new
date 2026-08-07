---
title: Marketplace Readiness Checklist
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Marketplace Readiness Checklist

> **Documentation only.** Marketplace is **not** implemented and remains **NO-GO** until Plugin Runtime exists and Founder approves a Marketplace programme.

---

## 1. Hard prerequisites (all required)

- [ ] Phase 7.0 SDK freeze accepted  
- [ ] Phase 7.0.5 ARB accepted  
- [ ] Phase 7.1 Plugin Runtime implemented + security review passed  
- [ ] Out-of-process sandbox + capability enforcement live  
- [ ] Code signing + revocation operational  
- [ ] Audit trail for install/enable/grant proven  
- [ ] Edu⟂Corp isolation mutation-tested with plugins  
- [ ] Critical caps policy decided (deny vs trusted tier)  
- [ ] On-prem distribution model (no mandatory cloud phone-home)  

---

## 2. Catalogue & UX

- [ ] EN+JA listing fields  
- [ ] Publisher identity display  
- [ ] Capability + risk disclosure before enable  
- [ ] Version + changelog  
- [ ] License + privacy statement  
- [ ] Report/abuse path  

---

## 3. Supply chain & legal

- [ ] Publisher agreement  
- [ ] SBOM requirement  
- [ ] Malware / policy review process  
- [ ] DMCA / takedown runbook  
- [ ] Export / on-prem air-gap install path (signed offline bundle)  

---

## 4. Operations

- [ ] Staging → production publish pipeline  
- [ ] Kill switch for listed plugins  
- [ ] Metrics for install success/fail  
- [ ] Support escalation to publisher  

---

## 5. Explicit non-goals until later programmes

- Paid billing marketplace  
- Automatic plugin-to-plugin dependency graph  
- Cloud-hosted plugin execution  
- Unrestricted network plugins  

---

## 6. Verdict

| Item | Status |
|---|---|
| Marketplace implementation | **NOT STARTED · NO-GO** |
| This checklist | **READY as gate document** |
| Next programme after 7.1 | Marketplace only with new Founder brief |
