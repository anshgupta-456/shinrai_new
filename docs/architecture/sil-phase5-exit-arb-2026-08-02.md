---
title: Phase 5 SIL — Exit ARB packet (draft 2026-08-02)
description: >-
  UNSIGNED draft Architecture Review Board exit packet for Phase 5
  (desktop-owns-state + SIL cutover). Hermetic programme complete for
  M1–M6/M9/M10; C1–C3 remain deferred pending H200 proper-close live evidence
  (OAD-P5-5 Ruled A — gemma required for C1).
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 5 SIL — Exit ARB packet (DRAFT — UNSIGNED)

!!! warning "Not signed"
    This packet is **draft**. Founder/ARB must rule A/B/C after reviewing
    disposition. Hermetic `ci_phase5_exit_gate.py` may PASS with C1–C3
    **deferred** — that is intentional, not a live-model claim.

| Field | Value |
|---|---|
| Programme | Phase 5 — desktop-owns-state + SIL strangler |
| Package | `projects/shinrai/intelligence` |
| Date | 2026-08-02 |
| Progress | [spark-phase5-progress](../implementation/spark-phase5-progress.md) |
| Design | [spark-phase5-design](../implementation/spark-phase5-design.md) |
| Phase 4 exit | Decision **B** — [sil-phase4-exit-arb-2026-08-02](sil-phase4-exit-arb-2026-08-02.md) |
| OAD-P5-5 | **Ruled (A)** — C1 requires resident gemma (REMOTE); null-probe ≠ C1 |

---

## 1. Decision requested

| Option | Meaning |
|---|---|
| **A — APPROVE Phase 5 exit** | Only if C1–C3 live evidence is attached **or** founder records explicit deferral for each |
| **B — APPROVE with conditions** | Hermetic + desktop slice accepted; C1–C3 / Core GA default remain tracked open items |
| **C — REJECT** | List blocking defects |

**Implementation recommendation:** **B** until H200 `ci_phase5_h200_proper_close.sh` evidence is attached.

---

## 2. Disposition (from `ci_phase5_exit_gate.py`)

| ID | Expected hermetic status | Notes |
|---|---|---|
| P5-C1 | deferred | Live Gemma / OAD-P5-5 Ruled A |
| P5-C2 | deferred | Live `bge-m3` + `bge-reranker-v2-m3` |
| P5-C3 | deferred | Live Unlimited-OCR multipart |
| P5-C4 | pass | product OCR ≠ Spark OCR |
| P5-C5 | pass | free-form blocked |
| P5-C6 | partial | Desktop store+memory ship; Core GA default open |
| P5-C7 | partial | Strangler matrix shipped; tool-loop cutover ongoing |

---

## 3. How to attach live evidence

**Preferred (H200 proper close):**

```bash
bash scripts/ci_phase5_h200_proper_close.sh
# requires SPARKGATE_*_GGUF + SPARKGATE_LLAMA_SERVER; optional SIL_PRODUCT_OCR_*
```

**Manual:**

```bash
export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse  # optional
export SIL_PRODUCT_OCR_FIXTURE=/path/to/page.png             # optional
python scripts/ci_phase5_live_smoke.py --out /tmp/p5-live.json --require
export SIL_PHASE5_LIVE_EVIDENCE_PATH=/tmp/p5-live.json
python scripts/ci_phase5_exit_gate.py --json
# Full close of C1–C3:
python scripts/ci_phase5_exit_gate.py --require-live
```

Null-probe / short filler / `sparknullrunnerok` responses **do not** tick C1.

---

## 4. Explicit non-claims

- No claim that Core defaults to `SIL_STATE_MODE=desktop` in production yet
- No claim that Hermes SessionDB is deleted (retirement path only)
- Moat approve/land unchanged
- Spark ABI / scheduler untouched
