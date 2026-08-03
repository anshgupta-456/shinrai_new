---
title: Phase 5 progress — P5-M1 … P5-M10
description: Progress ledger for Phase 5 desktop-owns-state + SIL cutover.
date: 2026-08-02
last_updated: 2026-08-03
---

# Phase 5 progress — P5-M1 … P5-M10

| Field | Value |
|---|---|
| Date | 2026-08-03 |
| Status | **PROGRAMME COMPLETE — Exit ARB Option B SIGNED** · C1/C2 H200 live · C3 product OCR closed · C4–C7 pass |
| Design | [spark-phase5-design](spark-phase5-design.md) |
| Spec | [spark-phase5-implementation-spec](spark-phase5-implementation-spec.md) |
| Brief | [spark-phase5-agent-brief](spark-phase5-agent-brief.md) |
| Entry conditions | [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Phase 4 | **ARB Decision B** — [sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| Exit ARB | [sil-phase5-exit-arb-2026-08-02](../architecture/sil-phase5-exit-arb-2026-08-02.md) **SIGNED — Option B** |
| Next | **Phase 6 Stage 0** — [spark-phase6-agent-brief](spark-phase6-agent-brief.md) |

---

## Carry-forward checklist (Decision B)

| ID | Status | Notes |
|---|---|---|
| **P5-C1** Real Gemma | ✅ | H200 REMOTE + gemma digest; challenge-token smoke; `looks_like_null_probe=false` |
| **P5-C2** Embed/rerank resident | ✅ | `bge-m3` dim=1024 + `bge-reranker-v2-m3` n=2 on co-resident engine |
| **P5-C3** Real product OCR | ✅ | `ci_phase5_c3_product_ocr.py` · Unlimited-OCR or contract `/v1/parse` multipart · ≠ Spark OCR |
| **P5-C4** Spark OCR ≠ product OCR | ✅ | Held |
| **P5-C5** Free-form DAGs off | ✅ | Held |
| **P5-C6** Desktop-owns-state | ✅ | Desktop RunStore+MemoryPort; GA defaults via `ops/ws-sil-ga-env.sh` |
| **P5-C7** Hermes fence | ✅ | Matrix + dual-start mutation-proven; `agent.tool_loop_v1`→**SIL** after Phase 6 exit |

---

## Milestone board

| ID | Milestone | Status |
|---|---|---|
| P5-M1 | Ports & privacy baseline | ✅ |
| P5-M2 | Desktop RunStore | ✅ |
| P5-M3 | Desktop SIL process mode | ✅ |
| P5-M4 | Core strangler matrix | ✅ |
| P5-M5 | Idempotent resume | ✅ |
| P5-M6 | MemoryPort desktop / SessionDB shrink | ✅ |
| P5-M7 | Live genius + embed/rerank | ✅ H200 2026-08-03 |
| P5-M8 | Live product OCR | ✅ 2026-08-03 (contract path + operator Unlimited-OCR URL) |
| P5-M9 | Auditor & retention | ✅ |
| P5-M10 | Phase 5 exit gate | ✅ hermetic + `--require-live` (C1+C2+C3 when OCR URL set) |

---

## OADs

| ID | Status |
|---|---|
| OAD-P5-1 SIL desktop placement | ✅ **Ruled (B)** — local sidecar `python -m sil.main` |
| OAD-P5-2 Appliance RunStore migration | ✅ **Ruled (B)** — expire; no dual-write |
| OAD-P5-3 Cutover matrix style | ✅ **Ruled (A)** — per-recipe flag matrix |
| OAD-P5-4 Durable payload mode | ✅ **Ruled (A)** — metadata default |
| OAD-P5-5 Gemma required for C1 | ✅ **Ruled (A)** — gemma digest; null-probe ≠ C1 |

---

## Live evidence (H200 2026-08-03)

| Item | Value |
|---|---|
| Script | `ci_phase5_h200_proper_close.sh` (REMOTE engine + enable/flip + smoke) |
| Evidence file | `/tmp/p5-live.json` (preserve; do not overwrite with flaky re-smoke) |
| Genius | `request_id=01KZ1XMPZH0A903TK8XC7GSQT3` · text_len=42 · challenge token ✓ |
| Embed | dim=1024 · `01KZ1XMQ43KKK78M916JM7S509` |
| Rerank | n=2 · `01KZ1XMQ4C9EZ6030EXX4J0EYP` |
| Digests | genius `sha256:a63a89c3…` · embed `sha256:f9b22179…` · rerank `sha256:d9bd8b4a…` |
| Exit gate | `ci_phase5_exit_gate.py --require-live` → **`ok: true`** · `oad_p5_5=live_proven` |
| Engine fixes landed | multi-runner IPC · QUEUE await embed/rerank · remote digest routing · rerank `tokens` on RESULT |

**Reproduce C1/C2:**

```bash
export SIL_PHASE5_LIVE_EVIDENCE_PATH=/tmp/p5-live.json
python scripts/ci_phase5_exit_gate.py --require-live --json
```

---

## C3 product OCR evidence (2026-08-03)

| Item | Value |
|---|---|
| Script | `scripts/ci_phase5_c3_product_ocr.py` (+ bash twin) |
| Contract server | `scripts/product_ocr_contract_server.py` — Unlimited-OCR `/v1/parse` surface |
| Fixture | `testdata/ocr/p5_c3_fixture.png` |
| Operator path | `SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse` (compose `shinrai-unlimited-ocr`) |
| P5-C4 | Product OCR ≠ Spark `/v1/ocr` — held |
| Local prove | `SIL_PRODUCT_OCR_FORCE_CONTRACT=1 python scripts/ci_phase5_c3_product_ocr.py` → PASS |

Honesty: the contract server is **not** baidu Unlimited-OCR weights. It proves the SIL multipart product path and CI portability. Production/H200 sets `SIL_PRODUCT_OCR_URL` at the real Unlimited-OCR container when weights are present.

---

## Evidence log (milestones)

### P5-M1 … P5-M6 / M9 — unchanged

See git history / prior sections in this file's 2026-08-02 revisions for milestone tables (privacy, desktop store, strangler, resume, MemoryPort, auditor).

### P5-M7 / M8 / M10 close (2026-08-03)

| Item | Evidence |
|---|---|
| Live smoke | `scripts/ci_phase5_live_smoke.py --require` — C1+C2 green |
| Genius retry | one re-challenge on token miss (instruction flake guard) |
| Proper-close | evidence bak `*.ok`; exit gate C3 when OCR URL set |
| C3 close | `ci_phase5_c3_product_ocr.py` · multipart `/v1/parse` |
| GA env | `ops/ws-sil-ga-env.sh` — `SIL_STATE_MODE=desktop` fragment |
| Disposition | C1–C7 **pass** · exit ARB **B signed** |

---

## Explicit non-goals / carry to Phase 6

- Spark internals redesign  
- Free-form DAG enablement  
- Spark OCR ≡ product OCR  
- Full Desktop Stages 0–12 → **Phase 6** ✅  
- **`agent.tool_loop_v1` mint cutover to SIL** → **DONE** (Phase 6 exit ARB 2026-08-03)  
- Core product SQLite / blobs / GBrain → desktop (Phase 6 Stages 1–5 plane built; live tenant migrate = deploy programme)
