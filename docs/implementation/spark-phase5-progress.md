---
title: Phase 5 progress — P5-M1 … P5-M10
description: Progress ledger for Phase 5 desktop-owns-state + SIL cutover.
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 5 progress — P5-M1 … P5-M10

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Status | **IN PROGRESS** — hermetic gate green; **OAD-P5-5 Ruled (A)**; C1–C3 await H200 proper-close |
| Design | [spark-phase5-design](spark-phase5-design.md) |
| Spec | [spark-phase5-implementation-spec](spark-phase5-implementation-spec.md) |
| Brief | [spark-phase5-agent-brief](spark-phase5-agent-brief.md) |
| Entry conditions | [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Phase 4 | **ARB Decision B** — [sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| Next | H200 **`ci_phase5_h200_proper_close.sh`** (REMOTE + gemma + bge + OCR) · founder sign exit ARB |

---

## Carry-forward checklist (Decision B)

| ID | Status | Notes |
|---|---|---|
| **P5-C1** Real Gemma | ⬜ | Needs REMOTE engine + gemma digest (OAD-P5-5 **Ruled A**) |
| **P5-C2** Embed/rerank resident | ⬜ | Shipped plugins `bge-m3` + `bge-reranker-v2-m3`; live enable pending |
| **P5-C3** Real product OCR | ⬜ | Multipart Unlimited-OCR probe ready; URL + live pending |
| **P5-C4** Spark OCR ≠ product OCR | ✅ policy held | Must remain true |
| **P5-C5** Free-form DAGs off | ✅ held | Exit case still blocks |
| **P5-C6** Desktop-owns-state | 🟡 | RunStore + MemoryPort desktop SQLite; Core GA default still open |
| **P5-C7** Hermes fence | 🟡 | Matrix + dual-start mutation in Core; full route cutover ongoing |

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
| P5-M7 | Live genius + embed/rerank | 🟡 proper-close script + plugins shipped; H200 evidence pending |
| P5-M8 | Live product OCR | 🟡 multipart probe + handler; live URL pending |
| P5-M9 | Auditor & retention | ✅ |
| P5-M10 | Phase 5 exit gate | ✅ hermetic (C1–C3 deferred; ARB UNSIGNED) |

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

## Evidence log

### P5-M1 (2026-08-02)

Privacy defaults + retention; hot vs durable split. Gates: 140 pytest at M1 close.

### P5-M2 + P5-M3 (2026-08-02) — enterprise desktop deploy

| Item | Evidence |
|---|---|
| OAD-P5-1 / P5-2 | Ruled B / B in design §8 |
| Desktop store | `sil/runstore/desktop_sqlite.py` — WAL, busy_timeout, tenant×product indexes |
| Migrations | `sil/runstore/migrations.py` schema v1 · up/down smoke |
| Factory | `sil/runstore/factory.py` — `desktop` / `appliance_transitional` / `memory` |
| Config | `SIL_STATE_MODE` · `SIL_DESKTOP_STORE` · fail-closed if desktop without path |
| Expire appliance | `expire_legacy_appliance` when `SIL_RUNSTORE_PATH` set under desktop mode |
| Health | `/health` + `/health/ready` include `state_mode`, store backend, retention |
| Boot | `sil/main.py` exit 2 on ConfigError |
| Runbook | [spark-phase2-3-4-testing](spark-phase2-3-4-testing.md) Phase 5 desktop section |
| Isolation | `get_for_ns` fail-closed wrong tenant/product |
| Tests | `tests/runstore/test_desktop_store.py` · `tests/api/test_health_state_mode.py` |
| Gates | pytest **149** · mypy · ruff · import-linter **15/15** · Phase 4 exit `"ok": true` |

**Deploy contract (enterprise):**

```text
SIL_STATE_MODE=desktop
SIL_DESKTOP_STORE=<absolute path>
SIL_DURABLE_PAYLOAD_MODE=metadata
SIL_RUN_RETENTION_DAYS=30
SIL_BIND_HOST=127.0.0.1
python -m sil.main
```

**Stop line:** Do not claim P5-C6 fully closed until Core defaults to desktop mode. Do not start M4 without OAD-P5-3. Do not claim C1–C3.

### P5-M4 (2026-08-02) — Core strangler fence

| Item | Evidence |
|---|---|
| OAD-P5-3 | **Ruled (A)** — per-recipe matrix |
| Matrix | `BE/src/lib/silStrangler.ts` — chat/RAG/OCR/search → SIL when `SIL_ORCHESTRATOR=1`; `agent.tool_loop_v1` → Hermes |
| Dual-start | `armTurn()` mutation-proven fail-closed |
| SIL client | `BE/src/lib/silClient.ts` — `SIL_BASE_URL` + `SIL_INTEL_TOKEN` |
| Wire | `BE/src/routes/chats.ts` — exactly one of `runSilChatTurn` / `runChatTurn` |
| Moat | Untouched (`approvals.ts` / mint byte-parity) |
| Tests | `tests/unit/silStrangler.test.mts` · `silClient.test.mts` — **12 pass** |

**Enable:** `SIL_ORCHESTRATOR=1` · `SIL_BASE_URL=http://127.0.0.1:8700` · `SIL_INTEL_TOKEN=…`

### P5-M5 (2026-08-02) — Idempotent resume (SIL-BUG-04)

| Item | Evidence |
|---|---|
| Write-ahead | Durable `running` + idempotency key **before** Spark invoke |
| Hydrate | Resume loads completed/failed from `state.node_results` |
| Resume | Cached `running` / terminal statuses reuse key; no duplicate unbounded Spark work |
| Metric | `inc_idempotent_resume` / snapshot `idempotent_resume` |
| Soft-fail | `put_idempotency` on soft-degrade and final failure |
| Tests | `tests/exec/test_idempotent_resume.py` — write-ahead · skip-completed · crash-resume |
| Gates | pytest **152** · mypy · ruff · import-linter **15/15** · Phase 4 exit `"ok": true` |

**Stop line:** Do not claim P5-C1–C3. Next is M6 MemoryPort — not live Gemma.

### P5-M6 (2026-08-02) — MemoryPort desktop / SessionDB shrink

| Item | Evidence |
|---|---|
| Schema | Desktop SQLite **v2** — conversation / workspace / semantic tables |
| Adapter | `sil/memory/desktop_sqlite.py` + `sil/memory/factory.py` |
| Wire | `sil/api/app.py` process `_MEMORY`; runs pass MemoryPort into Executor |
| Health | `memory.backend=desktop_sqlite` · `hermes_sessiondb=false` · `oad_p5_6_sessiondb=do_not_grow` |
| Eval | SIL chat resume without Hermes SessionDB (`tests/memory/test_desktop_memory.py`) |
| Doc | [sil-sessiondb-retirement-path](sil-sessiondb-retirement-path.md) |
| Gates | pytest **161** · mypy · ruff · import-linter **15/15** · Phase 4 exit `"ok": true` |

**Stop line:** Do not grow SessionDB for SIL. Do not claim C1–C3. M7 gated on **OAD-P5-5**.

### P5-M9 (2026-08-02) — Auditor & retention

| Item | Evidence |
|---|---|
| Auditor | `sil/observability/disk_auditor.py` — scans `runs`/`idem` only |
| Fail-closed | Body-key leak under `metadata`/`redacted` → `ok=false` |
| CLI/CI | `scripts/ci_sil_disk_auditor.py` exit 1 on leak |
| Retention | Reports `expired_run_count` vs `SIL_RUN_RETENTION_DAYS` (GC already on create) |
| Tests | `tests/observability/test_disk_auditor.py` |
| Gates | pytest **161** · mypy · ruff · import-linter **15/15** · Phase 4 exit `"ok": true` · `ci_sil_disk_auditor` |

**Stop line:** Auditor does not claim C1–C3. MemoryPort conversation `text` is product state, not run-journal prompt leak.

### P5-M7 / P5-M8 harness + P5-M10 (2026-08-02) — exit gate (honest disposition)

| Item | Evidence |
|---|---|
| Live smoke | `scripts/ci_phase5_live_smoke.py` — genius challenge token · embed dim · rerank · product OCR |
| Null-probe guard | Short / marker responses ⇒ `looks_like_null_probe`; **C1 not claimed** |
| Exit gate | `scripts/ci_phase5_exit_gate.py` — Phase 4 hermetic + desktop slice + disposition |
| ARB draft | [sil-phase5-exit-arb-2026-08-02](../architecture/sil-phase5-exit-arb-2026-08-02.md) **UNSIGNED** |
| Tests | `tests/exit_gate/test_phase5_exit_gate.py` |
| Hermetic result | `ci_phase5_exit_gate` **PASS** with C1–C3 **deferred** · C4/C5 **pass** · C6/C7 **partial** |

**Stop line:** Do not tick C1–C3 until live smoke `--require` is green on real Gemma/OCR. Founder must sign exit ARB.

### P5-M7/M8 proper-close path (2026-08-02) — code ready, H200 evidence open

| Item | Evidence |
|---|---|
| OAD-P5-5 | **Ruled (A)** in design §8 |
| Artefact resolve | `spark/plugins/artefact.py` — plugin dir → `weights.gguf` / single `*.gguf` |
| Shipped plugins | `models/bge-m3/`, `models/bge-reranker-v2-m3/` (+ existing gemma) |
| OCR | Live smoke + product.ocr handler speak Unlimited-OCR **multipart** |
| Operator script | `intelligence/scripts/ci_phase5_h200_proper_close.sh` |
| Gate | Null-probe LOCAL path must not claim C1 |

**H200:**

```bash
cd ~/ansh/shinrai/shinrai_new/projects/shinrai/intelligence
export SPARK=~/ansh/shinrai/shinrai_new/projects/spark
export SPARKGATE_MODEL_GGUF=$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf
export SPARKGATE_EMBEDDING_GGUF=$HOME/ansh/models/retrieval/bge-m3-FP16.gguf
export SPARKGATE_RERANK_GGUF=$HOME/ansh/models/retrieval/bge-reranker-v2-m3-FP16.gguf
export SPARKGATE_LLAMA_SERVER=$HOME/ansh/llama.cpp/build/bin/llama-server
# optional C3:
# export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9010/v1/parse
# export SIL_PRODUCT_OCR_FIXTURE=/path/to/page.png
bash scripts/ci_phase5_h200_proper_close.sh
```

**Stop line:** Do not claim C1–C3 until that script exits 0 and evidence JSON shows `c1/c2(/c3)=true` with `looks_like_null_probe=false`.

---

## Explicit non-goals (unchanged)

- Spark internals redesign  
- Free-form DAG enablement  
- Spark OCR ≡ product OCR  
- Full Desktop Stages 0–12 in this programme alone  
