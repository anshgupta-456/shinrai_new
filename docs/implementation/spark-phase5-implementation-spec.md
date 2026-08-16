---
title: Phase 5 — Implementation Specification
description: >-
  Milestone-by-milestone implementation specification for desktop-owns-state SIL
  cutover and Decision B carry-forward (P5-C1…C7). Derived from spark-phase5-design.
date: 2026-08-02
last_updated: 2026-08-02
status: proposed
authority: docs/implementation/spark-phase5-design.md
---

# Phase 5 — Implementation Specification

| Field | Value |
|---|---|
| Status | **SPECIFICATION — for agent brief** |
| Authority | [`spark-phase5-design.md`](spark-phase5-design.md) |
| SIL package | `projects/shinrai/intelligence` (`sil/`) |
| Desktop | Integrates with [`desktop-runtime`](../architecture/desktop-runtime.md); does not replace Stages 0–12 |
| Spark | Black box — public HTTP only |

!!! danger "Before any milestone"
    Confirm OAD-P5-* that gate the milestone (§ design §8). Phase 4 ARB Decision B
    carry-forward checklist must remain linked from progress.

---

## Global frozen assumptions

| Rule | Source |
|---|---|
| No Spark scheduler/ABI/residency edits | Design §3 |
| Moat land = Core only; SIL mint-only | P4 as-built |
| Product OCR ≠ Spark OCR | P5-C4 / OAD-P4-3 |
| Free-form DAGs off | P5-C5 |
| One turn → one orchestrator | P5-C7 |
| Durable SIL default = metadata-only (no raw prompts) | OAD-P5-4 rec A |
| Phase 4 hermetic gate must not regress | Exit bar |

---

## P5-M1 — Ports & privacy baseline

### Objective
Make RunStore/Memory retention and payload policy explicit; default **no raw prompt/completion** in durable rows.

### Deliverables
- Config: `SIL_DURABLE_PAYLOAD_MODE=metadata|redacted|full` (default `metadata`)
- Retention: `SIL_RUN_RETENTION_DAYS` enforced on store
- Tests: mutation — full mode off ⇒ bodies absent from store dumps
- Progress note: P5-C6 portability prerequisite

### Modules
| Touch | Role |
|---|---|
| `sil/ports/runstore.py` | Document durable field allowlist |
| `sil/runstore/*` | Enforce payload mode |
| `sil/observability/*` | No raw prompts in metrics/traces (already P4 — verify) |
| tests | `tests/memory/`, new `tests/runstore/test_payload_privacy.py` |

### Must NOT change
Spark; Core moat; recipe YAML semantics.

### Tests
- Default mode strips/omits prompt+completion bodies
- Retention GC deletes expired runs
- Import-linter still 15/15

### Done when
Privacy defaults green; documented in progress.

---

## P5-M2 — Desktop RunStore

### Objective
Ship a **desktop-local** RunStore backend (SQLite under workspace or `SIL_DESKTOP_STORE`) implementing `RunStorePort`.

### Deliverables
- `sil/runstore/desktop_sqlite.py` (or equivalent)
- Schema migration versioned
- Factory selects desktop vs in-memory vs transitional appliance path
- OAD-P5-2: default **expire** old appliance rows (no silent dual-write)

### Gated on
**OAD-P5-1**, **OAD-P5-2** ruled.

### Must NOT change
Spark; recipe compiler.

### Tests
- Round-trip create/append/get across process restart
- Isolation by tenant×product (fail closed)
- Migration up/down smoke

### Done when
New runs can persist only to desktop store in `SIL_STATE_MODE=desktop`.

---

## P5-M3 — Desktop SIL process mode

### Objective
Document and implement process topology: SIL reachable from Core/desktop local BE with desktop store; appliance-only mode flagged transitional.

### Deliverables
- Env contract: `SIL_STATE_MODE=desktop|appliance_transitional|memory`
- Health reports `state_mode`
- Runbook section in testing doc
- OAD-P5-1: prefer local sidecar (`python -m sil.main`) unless ARB picks library

### Tests
- Health JSON includes `state_mode`
- Desktop mode refuses to start if store path missing (fail closed)

### Done when
H200/desktop operator can boot SIL in `desktop` mode against local store.

---

## P5-M4 — Core strangler matrix (P5-C7)

### Objective
Core routes cut-over intents to **exactly one** orchestrator.

### Deliverables
- Matrix doc + code flag: recipe/intent → `sil` | `hermes`
- Cut-over defaults: chat/RAG/OCR/search → SIL when `SIL_ORCHESTRATOR=1`
- Mutation tests: both paths armed ⇒ fail closed / log fatal

### Gated on
**OAD-P5-3**.

### Modules
| Touch | Role |
|---|---|
| Core BE chat/intel ingress | Fence |
| Docs | Matrix table in progress |
| tests (BE) | Dual-start impossible |

### Must NOT change
Moat approve path; Hermes mint byte-parity.

### Done when
Mutation-proven fence for cut-over routes; Hermes still serves non-cut-over tool turns.

---

## P5-M5 — Idempotent resume

### Objective
Close SIL-BUG-04: Spark success + process kill before `node_finished` resumes safely.

### Deliverables
- Durable node state `running` + idempotency key before Spark call
- Resume reuses key; no duplicate unbounded Spark work
- Tests: kill injection / simulated crash mid-node

### Modules
`sil/exec/executor.py`, `sil/runstore/*`, tests under `tests/exec/`

### Done when
Crash-resume test green; metrics show idempotent retry.

---

## P5-M6 — MemoryPort desktop / SessionDB shrink

### Objective
SIL memory backends write to desktop-scoped store; **do not grow** Hermes SessionDB for SIL recipes.

### Deliverables
- Desktop MemoryPort adapter
- Eval: SIL chat resume does not require Hermes SessionDB
- Doc: SessionDB retirement path (read-only / migrate)

### Done when
P5-C6 memory slice green; import-linter still forbids Hermes imports in `sil`.

---

## P5-M7 — Live genius + embed/rerank (P5-C1, C2)

### Objective
H200 (or product GPU) evidence with **real** genius + embed + rerank aliases.

### Deliverables
- Runbook: enable gemma + encoder models; flip aliases
- Live smoke: chat not null-probe filler; RAG uses dense path when healthy
- Soft-degrade only on measured failure (keep honesty flags)

### Gated on
**OAD-P5-5** (gemma required for C1 exit).

### Must NOT change
Spark ABI; SIL recipe IDs.

### Done when
Recorded live evidence in progress; C1/C2 checkboxes can tick.

---

## P5-M8 — Live product OCR (P5-C3)

### Objective
Wire `SIL_PRODUCT_OCR_URL` to Unlimited-OCR; OCR runs return non-empty extracted text on fixtures.

### Deliverables
- Deploy/env contract
- Fixture PDF/image live smoke
- Assert `not_spark_ocr`; stub path still honest when URL unset

### Done when
P5-C3 evidence recorded; P5-C4 still held.

---

## P5-M9 — Auditor & retention

### Objective
SIL disk subject to retention + optional zero-persistence-adjacent audit (no prompt bodies; tenant paths).

### Deliverables
- Doctor/audit script or SIL admin check
- CI job or ops script scans for forbidden payload fields

### Done when
Audit fails closed on raw prompt leak in default mode.

---

## P5-M10 — Phase 5 exit gate

### Objective
Programme exit: hermetic regression + C1–C7 disposition + exit ARB packet.

### Deliverables
- `scripts/ci_phase5_exit_gate.{sh,py}`
- `docs/architecture/sil-phase5-exit-arb-*.md` (when ready to sign)
- Progress ledger final

### Disposition table (must appear in exit JSON/doc)

| ID | Required |
|---|---|
| P5-C1 | Live gemma evidence **or** founder deferral note |
| P5-C2 | Live embed/rerank **or** deferral |
| P5-C3 | Live OCR **or** deferral |
| P5-C4 | Policy still true |
| P5-C5 | Free-form still blocked |
| P5-C6 | Desktop state mode default for GA path |
| P5-C7 | Fence mutation-proven |

### Done when
Exit script OK + founder exit ARB (separate packet).

---

## Dependency graph

```text
P5-M1  →  P5-M2  →  P5-M3
                ↘
P5-M4 (parallel after M1)     P5-M5 (after M2)
P5-M6 (after M2/M3)
P5-M7 · P5-M8 (after M3; need GPU/OCR)
P5-M9 (after M1–M3)
P5-M10 (after all)
```

**Start at P5-M1.** Do not begin M7/M8 until desktop/appliance state mode is explicit (M3).

---

## Related

- Design: [spark-phase5-design](spark-phase5-design.md)
- Brief: [spark-phase5-agent-brief](spark-phase5-agent-brief.md)
- Progress: [spark-phase5-progress](spark-phase5-progress.md)
- Entry conditions: [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md)
