---
title: Phase 5 SIL — Exit ARB packet (draft 2026-08-03)
description: >-
  UNSIGNED draft Architecture Review Board exit packet for Phase 5
  (desktop-owns-state + SIL cutover). C1/C2 live-proven on H200 2026-08-03;
  C3 deferred without product OCR URL; C4–C7 pass within Phase 5 scope.
  Recommend Option B pending founder signature.
date: 2026-08-02
last_updated: 2026-08-03
---

# Phase 5 SIL — Exit ARB packet (DRAFT — UNSIGNED)

!!! warning "Not signed"
    Founder/ARB must rule **A / B / C**. Implementation recommendation below is
    **B**. Live C1/C2 evidence is attached; C3 remains an explicit deferral.

| Field | Value |
|---|---|
| Programme | Phase 5 — desktop-owns-state + SIL strangler |
| Package | `projects/shinrai/intelligence` (+ Spark engine fixes for co-residence) |
| Date | 2026-08-03 |
| Progress | [spark-phase5-progress](../implementation/spark-phase5-progress.md) |
| Design | [spark-phase5-design](../implementation/spark-phase5-design.md) |
| Phase 4 exit | Decision **B** — [sil-phase4-exit-arb-2026-08-02](sil-phase4-exit-arb-2026-08-02.md) |
| OAD-P5-5 | **Ruled (A)** — C1 requires resident gemma (REMOTE); null-probe ≠ C1 |
| Live evidence | `/tmp/p5-live.json` on H200 · `ci_phase5_exit_gate.py --require-live` → `ok: true` |

---

## 1. Decision requested

| Option | Meaning |
|---|---|
| **A — APPROVE Phase 5 exit** | Only if C1–C3 are all live **or** founder records explicit deferral for each open cell |
| **B — APPROVE with conditions** | **RECOMMENDED** — C1/C2 live; C3 deferred until Unlimited-OCR URL; Phase 6 owns tool-loop mint + Core SQLite→desktop |
| **C — REJECT** | List blocking defects |

**Implementation recommendation:** **B**.

### Conditions under B

1. **C3** remains open until `SIL_PRODUCT_OCR_URL` live smoke passes (or founder closes as N/A for this SKU).
2. **`agent.tool_loop_v1`** stays on Hermes until Phase 6 mint-parity cutover.
3. Core product DB plane is **not** claimed migrated (Phase 6 Desktop stages).
4. Moat / Edu⟂Corp / Spark ABI untouched — no reopen.

---

## 2. Disposition (measured 2026-08-03)

| ID | Status | Evidence |
|---|---|---|
| P5-C1 | **pass** | Live Gemma challenge token · `01KZ1XMPZH0A903TK8XC7GSQT3` · not null-probe |
| P5-C2 | **pass** | Embed dim 1024 + rerank n=2 · resident `bge-m3` / `bge-reranker-v2-m3` |
| P5-C3 | **deferred** | `product_ocr_url_set=false` on close run |
| P5-C4 | **pass** | product OCR ≠ Spark OCR |
| P5-C5 | **pass** | free-form blocked |
| P5-C6 | **pass** | Desktop RunStore+MemoryPort · GA defaults `ops/ws-sil-ga-env.sh` |
| P5-C7 | **pass** | Strangler fence mutation-proven · tool-loop remains Hermes by matrix |

`oad_p5_5`: **live_proven**

---

## 3. How evidence was produced

```bash
# H200 (already run):
gpurun -g 1 bash scripts/ci_phase5_h200_proper_close.sh
# C1+C2 smoke green; evidence retained at /tmp/p5-live.json

export SIL_PHASE5_LIVE_EVIDENCE_PATH=/tmp/p5-live.json
python scripts/ci_phase5_exit_gate.py --require-live --json
# → ok: true
```

Optional C3 later:

```bash
export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse
export SIL_PRODUCT_OCR_FIXTURE=/path/to/page.png
# re-run live smoke --require + exit gate --require-live
```

---

## 4. Explicit non-claims

- No claim that Hermes SessionDB is deleted (retirement path only)
- No claim that Core product SQLite/blobs live on desktop yet
- No claim that SIL owns mint/approve tool loops
- Moat approve/land unchanged
- Spark ABI / scheduler not redesigned (multi-runner + QUEUE await were wire fixes for C2 co-residence only)
- This packet is **not** a founder signature

---

## 5. Signature block (founder)

| Role | Name | Date | Option (A/B/C) | Signature |
|---|---|---|---|---|
| Founder / ARB | | | | |
| Notes | | | | |
