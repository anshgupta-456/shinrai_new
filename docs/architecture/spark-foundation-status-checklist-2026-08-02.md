---
title: Spark architecture foundation & pre-build — status checklist
description: >-
  Full DONE / PARTIAL / LEFT checklist across architecture foundation, pre-build reviews,
  runtime Phases 0–3, deferred programmes, SIL Phases 4–5 and Desktop Phase 6.
  Documentation-authoritative as of 2026-08-04.
date: 2026-08-02
last_updated: 2026-08-04
---

# Spark foundation & pre-build — status checklist

**As of:** 2026-08-04  
**Rule:** Status from **docs**, not guessed from code.  
**Legend:** ✅ Done · 🟡 Partial · ⬜ Left / open · ➖ Superseded / withdrawn / moot · 📄 Spec only (not built)

---

## 0. One-line programme status

| Plane | Status |
|---|---|
| **Spark runtime (Phases 1–3 on H200)** | ✅ **Complete** — S3-M1…S3-M12, exit gate 4/4 |
| **Architecture foundation (local-first / desktop / GPU OS full roadmap)** | 🟡 **Partial** — runtime slice done; desktop + migration left |
| **Pre-build paper gates (Jul-25/26/feasibility)** | 🟡 **Partial** — enough to build Spark; many desktop/paper items still open |
| **DGX Spark / arm64 / sm_121 empirical (Phase 0 / M0-b)** | ⬜ **HARDWARE-BLOCKED** — [status](../implementation/spark-m0b-hardware-blocked-2026-08-02.md) |
| **Phase 3 OADs / Appendix E** | ✅ **Closed** — [OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md) |
| **Phase 4 SIL** | ✅ **Closed (ARB Decision B)** — [exit ARB](sil-phase4-exit-arb-2026-08-02.md) · [roadmap](../implementation/spark-future-roadmap-2026-08-02.md) |
| **Phase 5 SIL / desktop-owns-state** | ✅ **Closed (ARB Decision B, 2026-08-03)** — P5-M1…M10, C1–C7 — [exit ARB](sil-phase5-exit-arb-2026-08-02.md) |
| **Phase 6 Desktop (Stages 0–12)** | ✅ **Exit accepted (2026-08-03)** — [exit ARB](sil-phase6-exit-arb-2026-08-03.md) · [progress](../implementation/spark-phase6-progress.md) |

---

## 1. Architecture foundation

### 1.1 Stateless compute — six blockers ([`spark-stateless-compute.md`](spark-stateless-compute.md) §3)

| # | Item | Status |
|---|---|---|
| B1 | Core SQLite → desktop | ⬜ Left |
| B2 | Blob store → desktop | ⬜ Left |
| B3 | GBrain namespaces → desktop index | ⬜ Left |
| B4 | Hermes SessionDB → desktop | ⬜ Left |
| B5 | Factory job store → desktop | ⬜ Left |
| B6 | `MOAT_SECRET` → desktop signer | ⬜ Left |

### 1.2 Stateless migration sequence (§9)

| Phase | Intent | Status |
|---|---|---|
| P1 | Zero-Persistence Auditor + tmpfs sidecars | 🟡 Partial — S3-M11 auditor ✅; full sidecar fleet / eval-load not claimed closed |
| P2 | Move signer to desktop | ⬜ Left (desktop-blocked) |
| P3 | Stateless turns (desktop supplies history) | ⬜ Left |
| P4 | Split GBrain (index local; embed/rerank remote) | ⬜ Left |
| P5 | Move stores to desktop | ⬜ Left |
| P6 | Port to Spark (arm64 / Blackwell) | 🟡 Partial — H200 path ✅; DGX/`sm_121` ⬜ |
| P7 | Retrieval-quality services | 🟡 Desktop local half shipped (sufficiency · verify · citations · Recall@5 fixture); Spark verify/accuracy lift open → [parallel tracks](../implementation/spark-parallel-tracks-2026-08-03.md) |

### 1.3 GPU OS build sequence ([`spark-gpu-os.md`](spark-gpu-os.md) §20)

| Phase | Intent | Status |
|---|---|---|
| P0 | arm64 + sm_121 spike | ⬜ Left (empirical) — Phase 0 table empty |
| P1 | Gateway + mTLS + Model Manager | 🟡→✅ Largely done via Phases 1–3 (mTLS = S3-M5 ✅) |
| P2 | GRM + paged KV | ➖ Superseded path (llama.cpp; **OAD-2 ruled**) |
| P3 | Admission + queues + bandwidth | 🟡 Partial — S3-M3/M4 ✅; full GPU OS queue story not claimed |
| P4 | Continuous batching / CUDA graphs | ⬜ Left / engine-owned (Phase 3: not planned) |
| P5 | Plugin ABI + hot-swap | ✅ Done (S3-M9 H200) |
| P6–P9 | Stateless turns, signer, GBrain, MCP | ⬜ Left (desktop-blocked) |
| P10 | Retrieval quality | ⬜ Left |
| P11 | Zero-Persistence Auditor | 🟡→✅ Runtime gate S3-M11 ✅ (metric renamed vs original GPU OS wording) |

### 1.4 Desktop runtime ([`desktop-runtime.md`](desktop-runtime.md))

| Item | Status |
|---|---|
| Spec written (closes Jul-25 §2.1) | ✅ / 📄 Spec done 2026-07-25 |
| Stages 0–12 implemented | ✅ Stages 0–12 gates green (2026-08-03) — [Phase 6 progress](../implementation/spark-phase6-progress.md) · [exit ARB](sil-phase6-exit-arb-2026-08-03.md). Stage 0 authority = win32; darwin/desktop-linux Q3/Q4 pre-GA |
| Feasibility desktop blockers B2–B6, B11, F4, F5 | ⬜ Left on paper |
| Key manager / store schema / offline SM (as built) | ⬜ Left |

### 1.5 Companion foundation docs

| Doc | Role | Status |
|---|---|---|
| [`spark-p0-spike.md`](spark-p0-spike.md) | Measurement plan | 🟡 Plan exists; results ⬜ |
| [`spark-phase0-completion-2026-07-27.md`](spark-phase0-completion-2026-07-27.md) | Phase 0 half | 🟡 Docs ✅ · hardware ❌ |
| [`spark-phase2-baseline-2026-07-29.md`](spark-phase2-baseline-2026-07-29.md) | Phase 2 baseline | ✅ H200 · ⬜ M0-b DGX |
| [`spark-architecture-revision-2026-07-27.md`](spark-architecture-revision-2026-07-27.md) | Accepted fixes R1–R6 | ✅ Accepted in docs |

---

## 2. Pre-build reviews

### 2.1 Gap analysis — Jul-25 ([`spark-architecture-review-2026-07-25.md`](spark-architecture-review-2026-07-25.md))

| Item | Status |
|---|---|
| Verdict “conditional go” + 22 P0s | ➖ Superseded by Jul-26 board → then feasibility |
| §0 BF16 premise conflict | ✅ Settled → int4/QAT (Arch Rev / production stack) |
| §2.1 Desktop architecture missing | ✅ Closed 2026-07-25 (spec written) |
| Remaining ~20 P0s as a closed checklist | ⬜ **Not closed as a list** — many partially addressed by later runtime; no “all 22 closed” banner |

**Notable Jul-25 P0 themes (paper status):**

| Theme | Status |
|---|---|
| Workload classifier | ⬜ / 🟡 Not stated closed as Jul-25 item (SIL/Conductor later ≠ this P0) |
| Rate limiter | 🟡 Admission exists in runtime; Jul-25 item not re-ticked |
| Load generator harness | ⬜ Not stated closed |
| Session manager (first-class) | ⬜ Desktop/runtime session object not claimed |
| Key manager (desktop) | ⬜ Left |
| Model artifact signing | 🟡 OCI/plugin path in Phase 3; Jul-25 signing P0 not fully re-ticked |
| Hallucination detection / retrieval eval merge gate | ⬜ Left (eval-gated product work) |
| Durable agent workflows | ⬜ Left (desktop/MCP) |
| Idempotency fully specified | 🟡 Partial in runtime; SIL still open on consumer contract |

### 2.2 Hostile ARB — Jul-26 ([`spark-desktop-review-board-2026-08-02` → `spark-desktop-review-board-2026-07-26.md`](spark-desktop-review-board-2026-07-26.md))

| Finding | Status |
|---|---|
| Overall **NOT APPROVED** | ➖ Superseded by feasibility **APPROVED TO BUILD** (14 blockers) |
| **RM-1** CUDA VMM broker | ➖ **Withdrawn** (20–30 user target) |
| **KV-7** sequence ceiling | ➖ **Downgraded** Critical → Medium |
| **SC-1** DRF | ➖ **Simplified** → prefill bucket; **S3-M3 ✅** |
| **GM-1** / multi-process GRM | ✅ Addressed via single-engine design (B1); **Gate 2 paper closed** in [Phase 6 exit ARB](sil-phase6-exit-arb-2026-08-03.md) §4 |
| **ML-1 / B8** unload memory | 🟡 Addressed via process-granularity residency |
| Desktop Criticals (DT-*) | 🟡 Disposed in [Phase 6 exit ARB](sil-phase6-exit-arb-2026-08-03.md) §3 (DT-1/3/5 closed or waived; DT-2/6–8 deferred with triggers) |
| Gate 1 spike results on DGX | ⬜ Left |
| Gate 2 “closed on paper” | ✅ Recorded finished — [Phase 6 exit ARB](sil-phase6-exit-arb-2026-08-03.md) §4 |

### 2.3 Feasibility — Jul-26 ([`implementation-feasibility-review-2026-07-26.md`](implementation-feasibility-review-2026-07-26.md))

| ID | Topic | Status |
|---|---|---|
| B1 | Single in-process LLM / GRM ownership | ✅ Accepted & used in Phases 2–3 |
| B2 | mmap under SQLCipher | ✅ Phase 6 Stage 0–1 gates |
| B3 | Vector compaction Windows rename | ✅ Stage 5 CoW + AC `CompactScheduler` |
| B4 | Desktop memory budgets | ✅ Stage 12 RSS soak + min spec + fleet RSS governor (`gate:electron-rss`) |
| B5 | Plaintext `index.db` | ✅ Justified derived store (exit ARB DT-5 waive) |
| B6 | Millions of chunks / ANN | ⬜ Deferred until corpus demands |
| B7 | vLLM sleep_mode | ➖ **Moot** (llama.cpp) |
| B8 | Unload returns memory | ✅ Addressed (process eviction) |
| B9 | Hibernation / KV on disk | 🟡 **Code+preflight shipped** — hostguard + [`ops/spark-b9-host-preflight.sh`](../../ops/spark-b9-host-preflight.sh); live appliance prove open ([exit ARB](sil-phase6-exit-arb-2026-08-03.md) §2) |
| B10 | Prefill fairness bucket | ✅ **S3-M3 Done** |
| B11 | OAuth ownership (desktop) | ✅ Phase 6 Stage 7 |
| F4 | Single-writer `index.db` | ✅ Phase 6 Stage 5 ownership |
| F5 | Job lease fencing | ✅ Phase 6 Stage 4 |
| F9 | Scheduler authority split | ✅ Server admission + Stage 3 desktop arbiter half |

**Feasibility verdict:** APPROVED TO BUILD — Spark compute half largely satisfied; **desktop half closed for Phase 6 programme**; B9 preflight + DT-2 CoW/scheduler shipped — live appliance prove + Electron worker wiring remain ([exit ARB](sil-phase6-exit-arb-2026-08-03.md)).

---

## 3. Runtime implementation Phases 0–3

### 3.1 Phase 0

| Item | Status |
|---|---|
| Docs / readiness half | ✅ |
| Empirical spike table / Q1–Q5 on DGX | ⬜ |
| OQ open questions in Phase 0 doc | ⬜ Many not closed in that doc (some may be stale post-H200) |

### 3.2 Phase 1

| Item | Status |
|---|---|
| Control-plane skeleton, tests, import-linter | ✅ Done (per Arch Rev / Phase 0 readiness) |

### 3.3 Phase 2

| Item | Status |
|---|---|
| First inference engine on H200 | ✅ Complete ([phase2-baseline](spark-phase2-baseline-2026-07-29.md)) |
| **M0-b** arm64 / sm_121 / TFLOPS / coherence / arm64 image | ⬜ **HARDWARE-BLOCKED** |

### 3.4 Phase 3 ([`spark-phase3-progress.md`](../implementation/spark-phase3-progress.md))

| Milestone | Status |
|---|---|
| S3-M1 Residency policy | ✅ |
| S3-M2 Manifest fields | ✅ (OAD-3 **warning** check shipped 2026-08-02) |
| S3-M3 Prefill cost + fairness | ✅ |
| S3-M4 Bandwidth ledger | ✅ |
| S3-M5 mTLS | ✅ |
| S3-M6 Cost models beyond KV | ✅ (OAD-7 ruled + §8.1 catch-up) |
| S3-M7 Embedding kind | ✅ H200 |
| S3-M8 Rerank kind | ✅ H200 |
| S3-M9 Hot-swap | ✅ H200 |
| S3-M10 OCI PluginSource | ✅ |
| S3-M11 Zero-Persistence Auditor | ✅ |
| S3-M12 Metrics + OCR exit gate | ✅ H200 **4/4** 2026-08-02 |
| **Phase 3 hardware pending** | ✅ **None** |

---

## 4. Open Architectural Decisions (Phase 3)

| OAD | Topic | Status |
|---|---|---|
| OAD-1 | Unified sequence / naming across docs | ✅ Ruled — runtime phases own sequencing |
| OAD-2 | Paged KV vs llama.cpp | ✅ Ruled — superseded-for-engine banners |
| OAD-3 | §8.3 geometry rule | ✅ Ruled — Option B warning only |
| OAD-4 | CX-3 interactive vs long-context SLO | ✅ Ruled — split classes (follow-on impl) |
| OAD-5 | `iswa.local_*` ratification | ✅ Ruled — ratified in §8.1 |
| OAD-6 | Kind order | ✅ Resolved (embed → rerank → OCR) |
| OAD-7 | `cost_model` field approval | ✅ Resolved + §8.1 catch-up |
| OAD-8 | Desktop boundary | ✅ Ruled — parallel programme |
| OAD-9 | Residency class inferred | ✅ Resolved (`policy.residency_class`) |

---

## 5. Explicitly deferred (do not confuse with “Spark incomplete”)

| Work | Deferred to | Status |
|---|---|---|
| Desktop Stages 0–12 | Desktop programme | ⬜ |
| Signer / stores / GBrain split / stateless turns | Desktop + later | ⬜ |
| MCP broker / three-plane MCP | [Future roadmap](../implementation/spark-future-roadmap-2026-08-02.md) §3 Stage 9 + §4 | ⬜ |
| Agent workflow durability (GPU OS sense) | Desktop + MCP | ⬜ |
| Speech / full doc-understanding product kinds | [Future roadmap](../implementation/spark-future-roadmap-2026-08-02.md) §4 | ⬜ (OCR **kind proof** ✅ in S3-M12) |
| Retrieval-quality > baseline | [Future roadmap](../implementation/spark-future-roadmap-2026-08-02.md) §4 | ⬜ |
| Multi-Spark scale-out | After single-box local-first — **not** SIL Phase 5 M* ([roadmap §4](../implementation/spark-future-roadmap-2026-08-02.md)) | ⬜ |
| Continuous batching / CUDA graphs as runtime | Engine-owned / not planned | ➖ / ⬜ |

---

## 6. Phase 4 SIL (above Spark — not Spark runtime)

| Item | Status |
|---|---|
| Design | 📄 Exists — [`spark-phase4-inference-orchestration-design.md`](../implementation/spark-phase4-inference-orchestration-design.md) |
| Implementation spec | 📄 Exists — [`spark-phase4-implementation-spec.md`](../implementation/spark-phase4-implementation-spec.md) |
| Code `projects/shinrai/intelligence` | ✅ **Source-complete** (`shinrai-sil` 0.10.1) — P4-M1…M10 |
| Hermetic exit | ✅ **PASS** — 130 pytest · mypy · ruff · 15 contracts · `sil-eval cpu` · [`spark-phase4-progress.md`](../implementation/spark-phase4-progress.md) |
| H200 live null-probe | ✅ Recorded 2026-08-02 (chat · search · OCR orchestration) |
| Pre-build gap / hostile ARB / feasibility | 📄 Historical — [`sil-*.md`](sil-phase4-consolidated-issues-2026-08-02.md) |
| **Exit ARB** | ✅ **SIGNED B** — [sil-phase4-exit-arb-2026-08-02](sil-phase4-exit-arb-2026-08-02.md) |
| Phase 5 entry conditions | 📄 [sil-phase5-entry-conditions-2026-08-02](sil-phase5-entry-conditions-2026-08-02.md) (P5-C1…C7) |
| Phase 5 design / spec / brief / progress | 📄 [spark-phase5-design](../implementation/spark-phase5-design.md) · [spec](../implementation/spark-phase5-implementation-spec.md) · [brief](../implementation/spark-phase5-agent-brief.md) · [progress](../implementation/spark-phase5-progress.md) |
| Phase 5 desktop-owns-state | ✅ **Complete** — P5-M1…M10 · C1–C7 · [exit ARB **B SIGNED**](sil-phase5-exit-arb-2026-08-02.md) 2026-08-03 |

---

## 7. Master checkbox summary (counts)

| Bucket | ✅ | 🟡 | ⬜ | ➖ |
|---|---:|---:|---:|---:|
| Stateless six blockers | 0 | 0 | **6** | 0 |
| Stateless P1–P7 | 0 | **2** | **5** | 0 |
| GPU OS P0–P11 (as roadmap) | ~**3–4** | ~**3** | ~**4–5** | ~**1–2** |
| Desktop Stages 0–12 | 0 | 0 | **13** | 0 |
| Feasibility B1–B14 | **~4** | **1** | **~9** | **1** (B7) |
| Runtime Phase 1/2/3 milestones | **Phase 3: 12/12** | Phase 2 M0-b | Phase 0 empirical | — |
| Phase 3 OADs | **9** | 0 | **0** | 0 |
| Phase 4 SIL exit | hermetic+H200 ✅ | — | — | ARB **B** signed |

---

## 8. What to do next (recommended order)

1. **Treat Spark Phase 3 runtime + OADs as closed on H200** (do not reopen for SIL).  
2. **Phase 4 SIL exit ARB** — ✅ **SIGNED B** — [sil-phase4-exit-arb-2026-08-02](sil-phase4-exit-arb-2026-08-02.md); carry-forward [sil-phase5-entry-conditions-2026-08-02](sil-phase5-entry-conditions-2026-08-02.md).  
3. **Phase 5** — follow [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md); start **P5-M1** per [spark-phase5-agent-brief](../implementation/spark-phase5-agent-brief.md).  
4. **M0-b** — run when DGX Spark hardware exists, or keep [HARDWARE-BLOCKED](../implementation/spark-m0b-hardware-blocked-2026-08-02.md).  
5. **Phase 6 Desktop Stages 0–12** — after / parallel with P5 store work (see roadmap §3).  

---

## 9. Doc map (where this checklist came from)

| Layer | Paths |
|---|---|
| Foundation | `docs/architecture/spark-stateless-compute.md`, `spark-gpu-os.md`, `desktop-runtime.md` |
| Pre-build | `spark-architecture-review-2026-07-25.md`, `spark-desktop-review-board-2026-07-26.md`, `implementation-feasibility-review-2026-07-26.md`, `spark-architecture-revision-2026-07-27.md` |
| Runtime done | `docs/implementation/spark-runtime-phase1.md` … `spark-phase3-progress.md`, `spark-phase3-oad-closure-2026-08-02.md` |
| SIL / Phase 5+ | `docs/implementation/spark-phase4-*.md` (as-built), `spark-phase5-*.md`, `spark-future-roadmap-2026-08-02.md`, `docs/architecture/sil-*.md` |

**Bottom line:** Spark **Phases 1–3 done**. SIL **Phase 4 ARB-B closed**. Forward plan: **[spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md)** (Phase 5 → Phase 6 Desktop → parallel M0-b / platform / Factory).
