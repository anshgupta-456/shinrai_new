---
title: Phase 3 — sequence conflict report and roadmap composition proposal
description: There is no unified Phase 3 in this repository. Four documents define four incompatible sequences and the two highest-authority documents define none at all. This reports the conflict, composes the work items that exist independently of numbering, and presents the numbering options without choosing one.
date: 2026-07-31
last_updated: 2026-07-31
---

# Phase 3 — sequence conflict report

!!! danger "NON-AUTHORITATIVE. This document decides nothing"
    It reports a conflict and proposes options. **No numbering is adopted, no architecture document
    is superseded, and no implementation follows from it** until a reviewer rules. An earlier draft
    of a Phase 3 design that *did* make these choices unilaterally was withdrawn before review.

| Field | Value |
|---|---|
| Question | What is Spark Phase 3? |
| Answer | **Undefined.** No document in this repository specifies it |
| Searched | `Phase 3` · `phase3` · `phase-3` · `roadmap` · `milestone` · `future work` · `deferred` · `out of scope` · `desktop` · `retrieval` · `OCR` · `embedding` · `reranker` · `MCP` · `Hermes` · `vision`, case-insensitive, whole repository excluding `.venv` |
| External documents | **None assumed and none used.** Repository contents only |
| Status | Blocked on a human decision |

---

## 1. Finding: there is no unified Phase 3

The string "Phase 3" appears in a Spark context **exactly once** in this repository, and it is not a
definition. It is [`spark-runtime-phase2-completion.md`](spark-runtime-phase2-completion.md) §
criticising the baseline for renaming a skipped Phase 2 milestone:

> *"The Phase 2 baseline reports Phase 2 COMPLETE and moves the Gemma 4 plugin to 'Phase 3'. The
> Phase 2 design places that plugin at M4, inside Phase 2 … Renaming a skipped milestone into the
> next phase does not complete the current one."*

Every other occurrence in the repository belongs to an unrelated subsystem with its own independent
phase numbering — Factory CAD (`CAD-J-PLAN.md`, `factory_eval_results.md`), the benchmark harness,
`hermes` internal refactors, and the SHINRAI product roadmap. None is Spark.

### 1.1 The two highest-authority documents define no sequence at all

This matters, because the authority order cannot resolve a conflict between documents that do not
speak to it.

| Authority | Document | Does it define a phase sequence? |
|---|---|---|
| **1** | `spark-architecture-revision-2026-07-27.md` | **No.** §13 lists *"migration steps 1–6"* — pre-Phase-2 remediation, not phases. §14 is a readiness assessment *for Phase 2* |
| **2** | `implementation-feasibility-review-2026-07-26.md` | **No.** Its `P0` / `P1` / `P2` are **priority** labels — *"REQUIRED, P0"*, *"Nice to have, P2"* — not phases. See [§3](#3-the-p-token-is-overloaded-five-ways) |
| **3** | `spark-gpu-os.md` §20 | **Yes** — `P0`–`P11` |
| **4** | `spark-runtime-phase1.md` / `phase2.md` | **Yes** — `Phase 0/1/2` with `M0`–`M9` |
| 6b | `spark-stateless-compute.md` §9 | **Yes** — `P1`–`P7` |
| 6b | `desktop-runtime.md` §29 | **Yes** — `Stage 0`–`Stage 12` |

**Consequence.** Applied mechanically, the authority order selects **GPU OS §20** — the
highest-authority document that defines any sequence — and its `P3` is *"Admission control + queues +
bandwidth ledger"*. [§4](#4-why-the-mechanical-answer-is-not-safe-to-adopt-unreviewed) explains why
that answer cannot simply be taken.

---

## 2. The four sequences, compared

### 2.1 GPU OS §20 — "Build sequence" (authority 3)

| # | Deliverable | Exit gate | Built? |
|---|---|---|---|
| P0 | arm64 + sm_121 platform spike | Q1–Q5 answered with evidence | Partial — H200 only; M0-b open |
| P1 | Gateway + mTLS + Model Manager + registry; one pinned model | Desktop completes a turn against Spark | **Mostly built** in runtime Phase 1/2 — **except mTLS** |
| P2 | GRM + KV Manager with **paged allocation**; elastic pool | 4 concurrent sessions, no OOM, zeroization verified | **Not buildable as written** — engine has no paged KV |
| **P3** | **Admission control + queues + bandwidth ledger** | Worst-case 8-user scenario meets the §8.1 latency table | Admission **built**; ledger field exists, **no consumer**; queues partial |
| P4 | Continuous batching + chunked prefill + CUDA graphs | p95 TTFT unaffected by a concurrent 200k prefill | Engine-owned; Phase 2 §2.1 declares it a non-objective |
| P5 | Plugin ABI + hot-swap | Model swapped under live traffic, zero dropped | ABI **built** in Phase 1; hot-swap unproven |
| P6 | Stateless turns; SessionDB off | Multi-turn recall with `state.db` deleted | Not built — needs desktop |
| P7 | Move the signer to the desktop; remove `MOAT_SECRET` | Byte-parity 20/20; secret absent from server env | Not built — needs desktop |
| P8 | Split GBrain: local index, remote embed/rerank | Recall@5 within noise of 90.3 % | Not built — needs desktop |
| P9 | MCP broker + remote MCP plane | Remote tool cannot reach user data | Not built |
| P10 | Retrieval quality services, one at a time | Answer accuracy materially above 31.3 % | Not built |
| P11 | Zero-Persistence Auditor in CI; privacy metrics | `disk_writes_outside_tmpfs_total` == 0 | Not built |

### 2.2 stateless-compute §9 — "Migration sequence"

| # | Move | Exit gate |
|---|---|---|
| P1 | Prove statelessness — Zero-Persistence Auditor; sidecars read-only + tmpfs | Auditor green; eval numbers unchanged |
| P2 | Move the signer — runtime emits unsigned `ActionIntent` | Byte-parity 20/20; secret absent from server env |
| **P3** | **Stateless turns** — desktop supplies `conversation_history`; SessionDB off | Multi-turn recall with `state.db` deleted |
| P4 | Split GBrain — extract `shinrai-index` local; embed/rerank remote | Recall@5 within noise of 90.3 % |
| P5 | Move the stores — SQLite + blobs + factory jobs to desktop | Offline browse, BM25, citations with Spark off |
| P6 | Port to Spark — arm64 rebuild; gateway, admission, GRM | Concurrency target met, p95 within budget |
| P7 | New services — chunking → distiller → verification → post-processor, **each eval-gated** | Answer accuracy materially above 31.3 % |

### 2.3 desktop-runtime §29 — "Build sequence"

| # | Deliverable |
|---|---|
| 0 | Platform spike (SQLCipher/WAL/mmap, Sudachi, `utilityProcess`, keychain) |
| 1 | Storage foundation |
| 2 | Workspace runtime |
| **3** | **Process model** — Main / Core / workers, typed IPC |
| 4 | Documents and ingest |
| 5 | Index and retrieval |
| 6 | Context and conversation |
| 7 | MOAT and approvals |
| 8 | Agent orchestrator |
| 9 | MCP broker + eight local servers |
| 10 | Plugins |
| 11 | Offline, sync, update, telemetry |
| 12 | Hardening |

### 2.4 Runtime phase designs (authority 4) — `Phase 0/1/2`, `M0`–`M9`

**Defines no Phase 3.** It contains only two forward references, and they match nothing above:

| Reference | Location | Content | Collides with |
|---|---|---|---|
| *"Processes: non-LLM runners (Phase 4+)"* | `phase1.md:152`, `:729` | OCR/embed/rerank/ASR runners | GPU OS P4 = continuous batching |
| *"OCI pull becomes a second `PluginSource` in Phase 5"* | `phase1.md:1124`, `:1155`, `:1162`, `:1208`; `phase2.md:1276` | OCI plugin source | GPU OS P5 = plugin ABI + **hot-swap** |

### 2.5 Same token, different meaning

| Token | GPU OS §20 | stateless §9 | desktop §29 | feasibility review | runtime designs |
|---|---|---|---|---|---|
| **P1** | Gateway + mTLS + manager + registry | Prove statelessness | Storage foundation | *priority: required* | — |
| **P2** | GRM + KV paged allocation | Move the signer | Workspace runtime | *priority: nice to have* | — |
| **P3** | **Admission + queues + ledger** | **Stateless turns** | **Process model** | — | — |
| **P4** | Continuous batching | Split GBrain | Documents and ingest | — | *non-LLM runners* |
| **P5** | Plugin ABI + hot-swap | Move the stores | Index and retrieval | — | *OCI plugin pull* |

**No two columns agree on any row.**

---

## 3. The `P` token is overloaded five ways

Worth isolating, because it is the mechanical cause of most of the confusion:

1. **GPU OS §20** — a build *phase* (`P0`–`P11`)
2. **stateless-compute §9** — a migration *phase* (`P1`–`P7`)
3. **feasibility review Part 10** — a *priority* (`REQUIRED, P0` / `REQUIRED, P1` / `Nice to have, P2`)
4. **`spark-phase0-completion` §** — *"Bandwidth ledger (C5) ⏳ Deferred to P3"*, which matches GPU OS
   P3 **by content** but never says which namespace it means
5. **The SHINRAI product roadmap** — `P0`–`P10`, an entirely different programme

---

## 4. Why the mechanical answer is not safe to adopt unreviewed

Taking GPU OS §20 because it is the highest-authority sequence produces three problems a reviewer
should see before ruling:

| # | Problem |
|---|---|
| **1** | **GPU OS §20 predates the runtime phase designs and was never reconciled with them.** Its P1, P2 and P5 describe the registry, Model Manager, plugin ABI and admission control — all of which shipped in runtime Phase 1 and Phase 2. Adopting it literally makes "P3" partly already-built and leaves no name for what actually remains |
| **2** | **P2 requires paged allocation, which the shipped engine does not have.** M0 selected llama.cpp; the Phase 2 baseline records *"no paged KV, the elastic-pool plans are rebuilt on a slot model"*. A sequence whose P2 cannot be built cannot order the work after it. This is [C5](spark-documentation-change-proposal-2026-07-31.md#c5) and is reported there as a documentation issue, **not** as grounds to change code |
| **3** | **The accepted baseline follows a different scheme.** `spark-runtime-phase2-completion.md` (authority 5) is the frozen artifact and uses `Phase 2` / `M0–M9`. The built system is numbered in a namespace the authoritative sequence does not use |

---

## 5. Roadmap composition — what exists, independent of numbering

**The work items are sourced and stable regardless of what they are called.** This is offered as a
composition of existing documents, not as a plan.

### 5.1 Buildable now, server-side, no desktop dependency

| Work | Source | Evidence it is unbuilt |
|---|---|---|
| **Residency policy** | arch-revision §7, §7.1 | §2.3: *"the residency machine is complete; the residency policy is not yet written"*. `ResidencyTier` is read only for consistency against `idle_timeout_s` |
| **mTLS identity** | Phase 1 §14 Q4; `docker-compose.yml` | The **production profile cannot boot**: `identity_mode=mutual_tls` raises, process exits 78 |
| **The four §8.1 manifest fields** | arch-revision §8.1 | `metadata.family`, `runtime.tokenizer`, `resources.kv_element_bytes`, `policy.max_batch_width` — **none exists in `manifest.py`** |
| **Bandwidth ledger consumer** | GPU OS §4.4; phase0-completion C5 | `RunnerStats.bandwidth_bytes_per_step` exists and is conformance-asserted; **nothing reads it** |
| **Prefill token bucket** | feasibility B10 | *"Per-user prefill token bucket. **Not** DRF"* |
| **Non-LLM runner kinds** | phase1 *"Phase 4+"*; stateless §6 | `ExecuteKind.EMBED / RERANK / TRANSCRIBE / OCR` and `Modality.EMBEDDING / RERANK` are **declared with no producer anywhere** |
| **Hot-swap under live traffic** | GPU OS §20 P5 | Exit gate stated; unproven |
| **OCI `PluginSource`** | phase1 §Q3 | *"a class and one line of `bootstrap/container.py`"* |
| **Zero-Persistence Auditor** | stateless §7, §6.6; GPU OS P11 | Not built |

### 5.2 Blocked on the desktop

Retrieval-quality services · GBrain split · stateless turns · moving the signer · moving the stores ·
MCP broker · agent runtime · workflow engine. [GPU OS §13.1](../architecture/spark-gpu-os.md#131-where-the-ownership-line-falls)
places documents, the vector index, BM25, fusion and citation→bbox resolution on the **desktop**;
`desktop-runtime.md` §29 is a 13-stage programme that has not started.

### 5.3 Blocked on hardware

M0-b — arm64 + `sm_121`, prefill TFLOPS, allocatable-vs-nominal, unified-memory coherence, swap — and
the arm64 M7 image. Phase 2 carry-over, owed to the DGX Spark.

### 5.4 The observation that orders §5.1 without needing a numbering

`ExecuteKind` already contains `EMBED`, `RERANK`, `TRANSCRIBE` and `OCR`; `Modality` already contains
`EMBEDDING` and `RERANK`. **The ABI vocabulary for non-LLM runners is already frozen and already
shipped — it simply has no producer.** Whichever numbering is adopted, giving those members a
producer converts every item in §5.2's document-understanding, speech and embedding surface into a
manifest drop rather than a milestone, which is Phase 2 objective **O-5** extended from model
*families* to model *kinds*.

Offered as an observation about the existing code and the existing ABI. **It is not a proposal to
sequence anything, and no milestone is derived from it here.**

---

## 6. The decision required

A reviewer must rule on **one** question, and the rest follows mechanically:

> **Which document owns the Spark implementation sequence, and at what authority level?**

| Option | Consequence |
|---|---|
| **A — GPU OS §20 is authoritative** | The built system is renumbered into `P`-space. `P1`/`P2`/`P5` are marked partly-delivered. C5 must be resolved first, because `P2` is unbuildable as written |
| **B — the runtime phase designs are authoritative** | GPU OS §20 is annotated as superseded for sequencing. A Phase 3 design is written at authority level 4, continuing `M10+` |
| **C — a new reconciling document is written at authority level 1** | The architecture revision is extended with a single sequence that all lower documents map to. Highest cost, removes the ambiguity permanently |
| **D — no unified sequence; each document owns its own plane** | GPU OS owns serving, desktop-runtime owns the client, stateless-compute owns migration. Requires an explicit statement that they are not one programme |

**This document does not recommend one.** Each option changes which documents must be edited, and
editing an architecture document requires the review process described in
[the documentation-change proposal](spark-documentation-change-proposal-2026-07-31.md).

---

## Related

- [Documentation change proposal 2026-07-31](spark-documentation-change-proposal-2026-07-31.md) — C2/C3/C4/C5, for review
- [Phase 2 completion design](spark-runtime-phase2-completion.md) — the accepted, frozen baseline
- [SHINRAI GPU OS §20](../architecture/spark-gpu-os.md#20-build-sequence) · [stateless-compute §9](../architecture/spark-stateless-compute.md#9-migration-sequence) · [desktop-runtime §29](../architecture/desktop-runtime.md#29-build-sequence)
