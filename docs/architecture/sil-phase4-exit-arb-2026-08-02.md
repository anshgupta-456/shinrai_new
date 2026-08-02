---
title: Phase 4 SIL — Exit ARB packet (2026-08-02)
description: >-
  Architecture Review Board exit packet for Shinrai Intelligence Layer (Phase 4).
  SIGNED Decision B (2026-08-02): Phase 4 closed within scope; §4 non-claims are
  Phase 5 responsibilities. Phase 5 may open under that carry-forward.
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 4 SIL — Exit ARB packet

!!! success "Decision **B — APPROVE with conditions** (2026-08-02) — SIGNED"
    Phase 4 SIL is **closed within scope**. §4 non-claims are **Phase 5
    responsibilities** — see [sil-phase5-entry-conditions-2026-08-02](sil-phase5-entry-conditions-2026-08-02.md)
    and [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md).
    Phase 5 brief **may open** under that carry-forward.

| Field | Value |
|---|---|
| Programme | Phase 4 — Shinrai Intelligence Layer (SIL) |
| Package | `projects/shinrai/intelligence` (`shinrai-sil` **0.10.1**) |
| Date | **2026-08-02** |
| Pre-build ARB | [sil-architecture-review-board-2026-08-02](sil-architecture-review-board-2026-08-02.md) (hostile; was NOT APPROVED for *start*) |
| Design | [spark-phase4-inference-orchestration-design](../implementation/spark-phase4-inference-orchestration-design.md) |
| Spec | [spark-phase4-implementation-spec](../implementation/spark-phase4-implementation-spec.md) |
| Progress | [spark-phase4-progress](../implementation/spark-phase4-progress.md) |
| Test ladders | [spark-phase2-3-4-testing](../implementation/spark-phase2-3-4-testing.md) |
| Spark freeze | Phase 4 SIL must not modify Spark scheduler / residency / ABI — **held** |

---

## 1. Decision requested

ARB/founder is asked to rule **one** of:

| Option | Meaning |
|---|---|
| **A — APPROVE Phase 4 exit** | Programme closed as source-complete + hermetic + H200 null-probe evidence. Phase 5 may start only after a separate go. |
| **B — APPROVE with conditions** | Exit accepted; §4 non-claims become **mandatory Phase 5 tracked responsibilities**. Phase 5 **may open** under that carry-forward (not blocked until every C* closes). |
| **C — REJECT** | Phase 4 remains open; list blocking defects. |

**Recommendation from implementation evidence (pre-signature):** **A**, with explicit non-claims in §4.  
**Recorded decision:** **B** (see §7).

---

## 2. As-built OAD rulings (proposed for ratification)

These match what shipped in `shinrai-sil` 0.10.1. Signing Option A/B ratifies them.

| ID | Question | As-built ruling | Evidence |
|---|---|---|---|
| **OAD-P4-1** | SIL vs Hermes | **(C) strangler** — SIL owns static recipes (chat/RAG/OCR/search/tool mint path); Hermes remains Core tool-loop for turns not yet cut over. SIL must not import Hermes. | import-linter contract; mint-only ToolPort |
| **OAD-P4-2** | GBrain peers vs Spark embed/rerank | **Dual adapter** — RetrievalPort: GBrain HTTP when `SIL_GBRAIN_BASE_URL` set, else lexical fail-soft. Spark embed/rerank via SparkClient; catalog recipes soft-degrade (`gbrain.lexical_only` / `skip_rerank`) when Spark kinds unavailable. | `sil/retrieval/adapter.py`; recipe `degrade_alternate` |
| **OAD-P4-3** | Spark OCR vs product OCR | **Product OCR only on product paths** — `ocr.extract_v1` → `product.ocr` (Unlimited-OCR URL or honest `product_ocr_stub`). Spark `/v1/ocr` not defaulted. | exit case `ocr_product`; intent PDF+extract → `ocr_workflow` |
| **OAD-P4-4** | Free-form LLM DAGs | **Forbidden in P4** — static recipes only; free-form rejected. | exit case `free_form_blocked` |
| **OAD-P4-5** | Language | **Python service** `projects/shinrai/intelligence` | package layout |
| **OAD-P4-6** | Placement | **CPU / product-adjacent process** talking to Spark over HTTP; GPU host runs Spark only | live H200 topology `:8700` → `:8900` |
| **OAD-P4-7** | Transport | **SSE primary frozen for P4**; gRPC dual-support **not** ratified this exit (deferred). | exit gate `transport` block |

---

## 3. Evidence ledger (2026-08-02, H200)

### 3.1 Hermetic / CI DoD (required)

| Gate | Result |
|---|---|
| `bash scripts/ci_phase4_exit_gate.sh` | **OK** |
| pytest | **130 passed** |
| mypy `sil` | clean |
| ruff `sil` `tests` | clean |
| import-linter | **15/15 kept** |
| `sil-eval run --profile cpu` | **PASS** (all metrics Δ 0.0000) |
| Exit cases | chat · rag · ocr_product · search · tool_mint · edu_corp_wall · degrade_embed · degrade_rerank · free_form_blocked — **all ok** |

### 3.2 Live H200 null-probe orchestration (optional evidence — **done**)

| Smoke | Result |
|---|---|
| Spark SSE generate (null-probe / `genius`) | SSE chunks streamed |
| SIL `/health` | `spark_configured: true` |
| Chat run | `completed` · `chat.simple` |
| Search run | `completed` · `search.federated_v1` · `intent=search` |
| OCR run (PDF + extract) | `completed` · `ocr.extract_v1` · `intent=ocr_workflow` |
| `sil-eval --profile gpu_spark` | **PASS** (URL set; not merge-blocking) |

Live answers are **null-probe filler**, not Gemma quality. That is accepted for P4 orchestration proof.

### 3.3 Late fixes included in this exit bar

| Defect | Fix |
|---|---|
| Live search hard-failed without Spark `rerank` | Recipe `degrade_alternate: skip_rerank` + soft-degrade preserves FTS chunks |
| PDF “extract/scan” routed to `doc_qa` (needed embed) | `_ocr_signal` includes `pdf` → `ocr_workflow` / product OCR |

---

## 4. Explicit non-claims (do not sign these as done)

- Real Gemma / remote-engine product answers
- Live Spark embed + rerank models resident (soft-degrade path proven instead)
- Real Unlimited-OCR bytes (stub path honest when `SIL_PRODUCT_OCR_URL` unset)
- Spark OCR ≡ product OCR
- Free-form DAG planner (OAD-P4-4 remains off)
- Phase 5 desktop-owns-state
- Full Hermes strangler cutover for every assistant turn

---

## 5. Pre-build ARB P0 disposition (summary)

Hostile pre-build board: [sil-architecture-review-board-2026-08-02](sil-architecture-review-board-2026-08-02.md).

| Theme | Exit posture |
|---|---|
| Unratified OADs | Closed by **this packet’s §2** if founder signs A/B |
| Dual orchestrators | Strangler (OAD-P4-1 C); fencing remains a Core cutover checklist for Phase 5+ |
| RunStore on product plane | Accepted as **transitional** for P4; Phase 5 owns desktop migration |
| Spark black box | Held — no scheduler/ABI edits required for SIL exit |
| Moat mint-only | Proven hermetic (draft + land blocked + Edu⊥Corp) |

Residual local-first / dual-writer risks are **Phase 5 / Core wiring** work, not P4 exit blockers under Option A or B.

---

## 6. What happens after signature

| If | Then |
|---|---|
| **A** | Update [spark-phase4-progress](../implementation/spark-phase4-progress.md) status to **ARB-APPROVED**; Phase 5 brief may open |
| **B** | Phase 4 exit **APPROVED**; §4 non-claims become **mandatory Phase 5 tracked responsibilities** (must not be treated as already complete). Phase 5 brief may open under that carry-forward |
| **C** | Keep Phase 4 open; no Phase 5 |

---

## 7. Founder / ARB decision block

!!! success "Decision recorded — **B — APPROVE with conditions** (2026-08-02)"
    Phase 4 SIL deliverables are accepted as complete **within intended scope**.
    Explicit non-claims (§4) remain **Phase 5 responsibilities** and must not be
    implicitly accepted as already complete.

| Field | Value |
|---|---|
| **Decision** | **B — APPROVE with conditions** |
| **Condition** | Document and track §4 non-claims as Phase 5 (or later) responsibilities; do not treat them as Phase 4 complete |
| **Date** | 2026-08-02 |
| **Effect on Phase 4** | **CLOSED** (source + hermetic + H200 null-probe evidence accepted) |
| **Effect on Phase 5** | **May open** — must inherit the carry-forward checklist below |

### Condition carry-forward → Phase 5 (mandatory tracking)

| ID | Non-claim (not done in P4) | Phase 5+ ownership |
|---|---|---|
| **P5-C1** | Real Gemma / remote-engine product answers | Spark residency + SIL live quality gate |
| **P5-C2** | Live Spark embed + rerank models resident | Spark kinds + SIL soft-degrade exit criteria when real |
| **P5-C3** | Real Unlimited-OCR bytes (`SIL_PRODUCT_OCR_URL`) | Product OCR wiring + honesty tests |
| **P5-C4** | Spark OCR ≡ product OCR | **Still forbidden** unless separate OAD revises P4-3 |
| **P5-C5** | Free-form DAG planner (OAD-P4-4) | Eval-gated; remains off until explicit enable |
| **P5-C6** | Desktop-owns-state (Phase 5 core) | Desktop / local-first programme |
| **P5-C7** | Full Hermes strangler cutover | Core + OAD-P4-1 fencing matrix |

Progress ledger: [spark-phase4-progress](../implementation/spark-phase4-progress.md) · Carry-forward: [sil-phase5-entry-conditions-2026-08-02](sil-phase5-entry-conditions-2026-08-02.md) · Phase 5 programme: [spark-phase5-design](../implementation/spark-phase5-design.md)

**Status:** **SIGNED — B (conditions = §4 → Phase 5)**
