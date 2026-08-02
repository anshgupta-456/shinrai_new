---
title: Phase 3 — OAD + Appendix E closure (2026-08-02)
description: >-
  Formal rulings for remaining Phase 3 Open Architectural Decisions (OAD-1…OAD-5, OAD-8)
  and Appendix E documentation banners. OAD-6/7/9 already ruled 2026-08-01; OAD-3 Option B
  implemented as a warning-only geometry cross-check.
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 3 — OAD + Appendix E closure

| Field | Value |
|---|---|
| Authority | [Decision review](spark-phase3-decision-review-2026-07-31.md) recommendations · Phase 3 design Appendix D |
| Scope | **Paper + OAD-3 warning check only** — no scheduler / residency / ABI redesign |
| Hardware | M0-b (DGX / arm64 / `sm_121`) remains **HARDWARE-BLOCKED** — see [M0-b status](spark-m0b-hardware-blocked-2026-08-02.md) |

!!! success "Phases 1–3 actionable leftovers closed"
    All Phase 3 OADs are **ruled**. Appendix E banners applied. OAD-3 Option B ships as a
    **warning**, never a refusal. The only Phase 0/2 item still open is **M0-b**, which needs
    DGX Spark hardware this environment does not have.

---

## 1. Rulings

| ID | Question | Ruling | Code |
|---|---|---|---|
| **OAD-1** | Which sequence owns naming? | **Runtime phase designs own sequencing.** GPU OS §20 / Stateless §9 / Desktop §29 remain historical roadmaps; annotate as superseded **for sequencing only** | Docs |
| **OAD-2** | PagedAttention vs llama.cpp | **Superseded-for-engine.** GPU OS §3.2 / §5 / §20 P2 describe a vLLM-era design. Serving uses llama.cpp **slot model** ([Phase 2 Baseline §1](../architecture/spark-phase2-baseline-2026-07-29.md)). **Do not rewrite** those sections | Banners |
| **OAD-3** | §8.3 geometry check | **Option B — warning only.** Two-type formula `global × n_kv × head_dim × (k + v)`; single-type fallback `× 2 × kv_element_bytes`; residual logged; **never refuse** until residual explained | `manifest.py` |
| **OAD-4** | CX-3 interactive vs long-context | **Accept ARB split:** separate workload classes / deadlines by context length. `WorkloadClass` stays Phase-2-frozen for now; S3-M3 parameters remain as shipped. Implementation of split classes is **out of Phase 3** (desktop/scheduler follow-on) | Docs |
| **OAD-5** | `iswa.local_*` | **Ratified** into Arch Rev §8.1 | Docs |
| **OAD-6** | Kind order | Already **RESOLVED** 2026-08-01 — embed → rerank → OCR | — |
| **OAD-7** | `cost_model` | Already **RESOLVED** 2026-08-01 — approved, lookup-not-branch | Docs catch-up |
| **OAD-8** | Desktop boundary | **Parallel programme.** Phase 3 has **no** desktop dependency; desktop Stages 0–12 remain their own sequence | Docs |
| **OAD-9** | `residency_class` | Already **RESOLVED** 2026-08-01 — explicit field, default `llm` | Docs catch-up |

---

## 2. OAD-3 promotion condition (unchanged from decision review)

The warning becomes a **refusal** only when the linear-term residual is explained by a
matched-pair experiment: sweep `-c` at fixed `-np` across **matched** quantization pairs
(`q8_0/q8_0`, `q4_0/q4_0`, `f16/f16`). Until then, operators see the residual on every load
that declares element sizes; admission continues to trust the **weighed** `kv_bytes_per_token`.

Production residual (Gemma 4 26B-A4B, H200): predicted **8,320** vs measured **13,440**
(~38 %). Field values on the shipped manifest: `kv_k_element_bytes: 1.0625`,
`kv_v_element_bytes: 0.5625`.

---

## 3. Appendix E application map

| # | Applied? | Where |
|---|---|---|
| E-1 | ✅ | Arch Rev §1 — anchor quantization clarified |
| E-2 | ✅ | Arch Rev §1 / §6.4 — ~105 sessions note |
| E-3 | ✅ | Arch Rev §8.3 — warning + two-type formula |
| E-4 | ✅ | Arch Rev §8.1 — `local_*` |
| E-5 | ✅ | Arch Rev §8.1 — `cost_model` + `residency_class` |
| E-6 | ✅ | GPU OS §3.2 / §5 / §20 P2 banners |
| E-7 | ✅ | Feasibility B7/B8 annotations |
| E-8 | ➖ | Optional low-severity; reference `min_abi` already corrected in-tree |
| E-9 | ✅ | ARB CX-3 resolution note |
| E-10 | ✅ | ARB CX-2 resolved-in-practice note |
| E-11 | ✅ | OAD-1 sequencing banner on GPU OS §20 |
| E-12 | ✅ | Already recorded via S3-M11 / progress |

---

## 4. What remains outside Phases 1–3

- **M0-b** DGX Spark / arm64 / `sm_121` empirical — [hardware-blocked](spark-m0b-hardware-blocked-2026-08-02.md)
- Desktop Stages 0–12, local-first store moves, SIL / Phase 4 — **separate programmes**
- OAD-3 residual **explanation** experiment (promotion to refusal) — measurement work, not a Phase 3 gate

## Related

- [Decision review](spark-phase3-decision-review-2026-07-31.md)
- [Phase 3 design Appendix D](spark-runtime-phase3-design.md#appendix-d--open-architectural-decisions)
- [Phase 3 progress](spark-phase3-progress.md)
- [Foundation checklist](../architecture/spark-foundation-status-checklist-2026-08-02.md)
