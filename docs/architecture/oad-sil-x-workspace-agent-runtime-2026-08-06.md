---
title: OAD — Workspace Agent Runtime (SIL Expansion)
description: >-
  Founder / ARB decision packet proposing Workspace Agent Runtime as the next
  SIL Expansion programme after SIL-X.0. Supersedes blueprint §13 “not a new
  runtime binary” only if APPROVED. PROPOSED — not implemented.
date: 2026-08-06
status: proposed
decision: pending
oad_id: OAD-SIL-X-WR-2026-08-06
---

# OAD — Workspace Agent Runtime (SIL Expansion)

!!! warning "PROPOSED — not ratified · not implemented"
    This packet requests Founder / ARB ruling. **No code may land** until §12
    Decision block is signed. Source of the STOP that required this OAD:
    [sil-x1-stop-oad-gate-2026-08-06](../implementation/sil-x1-stop-oad-gate-2026-08-06.md).

| Field | Value |
|---|---|
| OAD ID | **OAD-SIL-X-WR-2026-08-06** |
| Programme name (if approved) | **SIL-X-WR — Workspace Agent Runtime** |
| Relation to blueprint SIL-X.1 | **Not the same** — blueprint SIL-X.1 remains “one expansion recipe / recipe-pin”; this OAD proposes a **later / parallel** programme |
| Date | 2026-08-06 |
| Status | **PROPOSED** |
| Authority cited | [sil-expansion-programme-blueprint](../implementation/sil-expansion-programme-blueprint-2026-08-06.md) · [sil-x0-warm-live](../implementation/sil-x0-warm-live-2026-08-06.md) · [era-b-complete audit](../implementation/era-b-complete-consistency-audit-2026-08-06.md) · [era-b-cutover-status](../implementation/era-b-cutover-status-2026-08-05.md) · [inference-topology-server-local](../implementation/inference-topology-server-local.md) · [product-ws-to-spark-local-matrix](../implementation/product-ws-to-spark-local-matrix.md) · SIL exit ARBs P4–P6 |

---

## 1. Context (what is already complete)

| Layer | Status | Implication |
|---|---|---|
| Spark Phase 1–3 | Complete | GPU inference black box; B1 `max_llm_residents=1` |
| SIL Phase 4–6 | Closed / signed | Static recipes · strangler · desktop RunStore/Memory · MCP broker Stage 9 |
| Platform Integration | Complete | Core ↔ Spark / Hermes / GBrain / ingest |
| Era B + M1–M6 | Complete | Cutover law; FastLane collapsed; SIL opt-in |
| SIL-X.0 | Complete | Core `SIL_ORCHESTRATOR=1` → `owner=sil` warm-live |

**Frozen non-goals (Era B / Spark law — this OAD must not reopen them):**

- Spark scheduler / residency / admission / ModelManager / runner ABI / transports  
- Multi-LLM co-residency / mmproj without separate OAD  
- Free-form LLM DAGs (OAD-P4-4 remains **forbidden** unless explicitly superseded here — **this OAD does not supersede OAD-P4-4**)  
- Moat / `ApprovalActionKind` union widening  
- Product OCR ≠ Spark `/v1/ocr`  
- Edu ⟂ Corp walls  

Blueprint §13 today says Cursor-style UX must map to existing `agent.tool_loop_v1` + Core SSE — **“not a new runtime binary.”** This OAD asks Founder to **selectively supersede §13** for a scoped orchestration layer, while keeping Spark and SIL recipe law intact.

---

## 2. Problem statement

### 2.1 What the recipe + single-turn model does well

SIL static recipes (`chat.simple`, `rag.hybrid_v1`, `ocr.extract_v1`, `search.federated_v1`, `agent.tool_loop_v1`, …) correctly:

- keep Spark as the only inference engine  
- enforce one orchestrator per turn (strangler)  
- mint-only tools with Core land  
- stream ShinraiEvent SSE without a second protocol  

SIL-X.0 proved that path is live.

### 2.2 What it cannot express

| Gap | Symptom today | Blocks (product analogues) |
|---|---|---|
| Single-request lifecycle | Each Core turn → one SIL run → done | Multi-hour “workspace session” like Cursor |
| No durable project/workspace object | Chat id ≠ project; no shared tool/fs/git context | Claude Code / Copilot Workspace project binding |
| No long-running agent state | Pause/resume/checkpoint not a first-class product API | Background agent tasks |
| No sequenced multi-recipe jobs | Heuristic picks **one** recipe per turn; no approved static **chain** | retrieve → tool → reason → approve → respond as one job |
| No workspace-owned context assembly | Prompt/context scattered across Core persona + SIL context | Deterministic project context (files, retrieval, memory, instructions) |
| No agent-owned run graph | RunStore journals SIL runs; no product-level task DAG above recipes | Progress UI, retry of one step, partial resume |
| Recipe pin gap (SIL-X.0 finding) | Core matrix may select `chat.simple` while SIL intent still chooses `agent.tool_loop_v1` | Predictable UX; strangler fidelity |

**Conclusion:** Enterprise “AI OS” UX (Cursor / Claude Code / Copilot Workspace class) needs an **orchestration façade** above SIL — not more Spark capability and not free-form planning.

---

## 3. Decision requested

ARB / Founder is asked to rule **one** of:

| Option | Meaning |
|---|---|
| **A — APPROVE SIL-X-WR** | Ratify this OAD; open programme **SIL-X-WR** under §10 migration stages; supersede blueprint §13 “not a new runtime binary” **only** as scoped herein. |
| **B — APPROVE with conditions** | Approve architecture; list mandatory conditions (placement, flags, tool allowlists, desktop ownership) before coding starts. |
| **C — DEFER** | Keep §13; pursue only blueprint SIL-X.1 (recipe OAD or recipe-pin) + FE polish on existing tool-loop. |
| **D — REJECT** | Workspace Runtime remains invent-work; do not reopen. |

**Author recommendation:** **B — APPROVE with conditions** (see §11–§12).  
**Naming recommendation:** Do **not** call this SIL-X.1. Keep blueprint **SIL-X.1** for recipe-pin / first expansion recipe; assign Workspace Runtime as **SIL-X-WR** (or SIL-X.3+ after X.1/X.2).

---

## 4. Proposed decision (architecture)

### 4.1 One-sentence ruling (if approved)

**Workspace Agent Runtime (WAR)** is a **CPU orchestration layer** that owns durable workspace/agent/task state and sequences **static SIL recipes** (and Core moat land) without becoming an inference engine, without free-form DAGs, and without modifying Spark.

### 4.2 Placement

```text
Product FE / Desktop
        │
        ▼
┌───────────────────────────┐
│  Core BE                  │  auth · tenancy · moat land · product APIs
│  (+ optional WAR module   │  OR sibling CPU process behind Core proxy
│   / sidecar — TBD in B)   │
└─────────────┬─────────────┘
              │ strangler / recipe runs (existing)
              ▼
┌───────────────────────────┐
│  SIL :8700                │  static recipes · ToolPort mint · MemoryPort
└─────────────┬─────────────┘
              │ public HTTP only
              ▼
┌───────────────────────────┐
│  Spark :8900 (B1)         │  generate · embed · rerank ONLY
└───────────────────────────┘
```

**CPU only.** WAR never loads models, never talks GPU, never sets residency.

### 4.3 Component catalogue (orchestration only)

| Component | Responsibility | Must not |
|---|---|---|
| Workspace Manager | `workspace_id` · tenant · product · project binding | Store embeddings / run GPU |
| Agent Session Manager | Long-running agent session · pause/resume/cancel | Bypass strangler dual-start |
| Context Builder | Deterministic structured context blocks | Arbitrary string concat / hidden prompts |
| Planner | Select **static** recipe or **static chain id** · bind tools via allowlist | Free-form LLM DAG / digest routing |
| Tool Executor | Invoke ToolPort / MCP via existing ports | Bypass ToolPort or moat |
| Workspace Memory Adapter | MemoryPort + GBrain refs | Second SQLite/vector DB |
| Approval Coordinator | Surface `approval_draft` · wait Core land | Verify/re-sign/land |
| Event Bus | Emit ShinraiEvent-compatible SSE | New wire protocol |
| Run Graph | Task → ordered static recipe runs · progress | Dynamic graph synthesis |
| Task Scheduler | Background/queued tasks (stage 4+) | Spark admission / batching |
| Interrupt Manager | stop / pause / resume / cancel / retry | Corrupt RunStore / dual orchestrator |
| Execution State | Checkpoints of orchestration state | Model weights / KV |

### 4.4 Ownership boundaries

| Plane | Owns | Does not own |
|---|---|---|
| **Spark** | Inference, residency, admission, GPU | Product state, tools land, workspace |
| **Core** | Auth, tenancy, product APIs, moat land, Edu⟂Corp | GPU scheduling |
| **SIL** | Static recipe compile/exec, ToolPort mint, MemoryPort, SparkClient | Workspace product object model |
| **WAR (proposed)** | Workspace/agent/task orchestration above SIL | Inference, moat verify/land, GBrain index writes |
| **GBrain** | Retrieval, embeddings storage, ns memory | Agent UI session |
| **Factory** | CAD `:8420`, SketchIR, manufacturing truth | Being absorbed into WAR |
| **Meetings** | ASR, TranscriptIR, minutes writeback | Being absorbed into WAR |
| **Desktop Runtime** | Closed Stages 0–12 RunStore/Memory/MCP broker | Replaced by WAR (must **integrate**, not fork) |

!!! danger "Desktop compatibility condition"
    If APPROVED, WAR **must** reuse Desktop/SIL MemoryPort + RunStore contracts
    (or explicitly broker through them). Creating a second durable store is **out of
    scope** unless a follow-on OAD names migration from desktop SQLite.

### 4.5 Session model (proposed)

| Entity | Definition | Lifecycle owner |
|---|---|---|
| **Workspace** | Bound (tenant, product, project/path identity) | WAR |
| **Agent** | Long-running assistant persona instance in a workspace | WAR |
| **Task** | User goal; decomposes to ordered **static** steps | WAR |
| **Recipe** | Existing SIL recipe id (or approved static chain id) | SIL catalogue (+ OAD for new ids) |
| **Run** | One SIL `/intel/v1/runs` execution | SIL RunStore; WAR holds reference |
| **Checkpoint** | Serialised WAR orchestration state (task cursor, tool/approval waits) | WAR (metadata); payloads via existing ports |

### 4.6 Memory model (proposed)

| Layer | Backing | Rule |
|---|---|---|
| Conversation memory | Existing chat/catalog + SIL MemoryPort | No second transcript DB |
| Workspace / project memory | GBrain workspace/episodic ns + MemoryPort keys | Ns fail-closed |
| Retrieval memory | GBrain search + citation ladder | TRUST bbox law unchanged |
| Tool / recent-action cache | WAR metadata → MemoryPort | TTL; no unbounded growth |
| Long-term memory | GBrain only | Eval-gated summaries later; not a new DB |

### 4.7 Tool model (proposed)

All tools:

1. Enter through **ToolPort** (SIL) or **Core MCP broker** (desktop Stage 9) — never direct shell from WAR.  
2. Side effects that mutate external systems remain **mint → Core `/agent/approve` land**.  
3. Filesystem / git / terminal / browser: **allowlisted**, product-scoped; forge/kaizen profiles may differ from corporate tenant (blueprint §14) — Founder must pick default product posture in §12.  
4. Factory / Meetings: WAR may **invoke product APIs / approved recipes**; never absorb CAD or ASR kernels.

### 4.8 Planner law (non-negotiable)

| Allowed | Forbidden |
|---|---|
| Pick SIL recipe id from matrix / static chain table | LLM emits arbitrary DAG JSON |
| Bind allowlisted tools to recipe slots | Digest-based model routing |
| Track progress across static steps | Co-resident Qwopus / multi-LLM “planner model” |

New SIL recipes or static **chain** definitions still require **per-artefact OAD** (or an appendix schedule ratified with this packet).

---

## 5. API changes (**PROPOSED** — not implemented)

All routes additive; auth = existing Core JWT + `x-shinrai-product`; ns fail-closed.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/agent/workspace/open` | Open/bind workspace |
| `POST` | `/agent/workspace/run` | Start task (static chain or recipe) |
| `GET` | `/agent/workspace/state` | Workspace + agent + task cursor |
| `GET` | `/agent/workspace/events` | SSE (ShinraiEvent / existing frames) |
| `POST` | `/agent/workspace/pause` | Pause agent/task |
| `POST` | `/agent/workspace/resume` | Resume from checkpoint |
| `POST` | `/agent/workspace/cancel` | Cancel task/runs |
| `POST` | `/agent/workspace/checkpoint` | Force checkpoint |
| `GET` | `/agent/workspace/checkpoint/:id` | Load checkpoint metadata |

Exact prefix (`/agent/workspace` vs `/workspace`) is an implementation detail under Core conventions; **PROPOSED** only.

SIL public `/intel/v1/*` remains; WAR is a client of SIL, not a fork.

**Related seam (may ship earlier without full WAR):** Core→SIL **recipe_id pin** (SIL-X.0 finding) — recommend as **SIL-X.1** independent of this OAD.

---

## 6. Event model (**PROPOSED**)

Reuse existing ShinraiEvent / SIL SSE vocabulary; WAR may add **orchestration** frames only if they extend the frozen union additively and FE already ignore-unknown:

| Event class | Examples | Owner |
|---|---|---|
| Run lifecycle | `run_started` · `run_finished` · `run_error` | SIL/Core (existing) |
| Generation | `text_delta` · `thinking_delta` | SIL/Core (existing) |
| Tools | `tool_started` · `tool_completed` | SIL/Core (existing) |
| Retrieval / memory | existing grounding / `memories_used` | Core/SIL (existing) |
| Approval | `approval_draft` | Mint path (existing); land Core |
| Workspace (new, additive) | `workspace_task_step` · `workspace_checkpoint` · `workspace_paused` | WAR — **only if** protocol addendum approved |

**No new wire protocol.** No gRPC requirement (OAD-P4-7 SSE primary stands).

---

## 7. Alternatives considered

| Alternative | Pros | Cons | Verdict |
|---|---|---|---|
| **A. FE-only Cursor UX on `agent.tool_loop_v1`** (keep §13) | Zero new plane; fast | No durable workspace/task graph; background/checkpoint weak | Acceptable if Founder chooses Option C |
| **B. Expand SIL recipes only** (blueprint SIL-X.1) | Fits M6 law | Does not deliver workspace OS UX alone | **Still required** for domain recipes; not a substitute for WAR |
| **C. Put workspace state inside Spark** | — | Violates Spark black box / desktop-owns-state | **Reject** |
| **D. Second agent runtime beside Hermes+SIL** without strangler | — | Dual orchestrator fatal; moat bypass risk | **Reject** |
| **E. WAR as orchestration above SIL** (this OAD) | Matches product vision; preserves Spark/SIL | Complexity; must not fork Desktop stores | **Proposed** |

---

## 8. Compatibility (no forced migration)

| System | Impact if APPROVED |
|---|---|
| Spark | **None** — still HTTP client target only |
| Core | Additive routes + feature flag; auth/moat unchanged |
| Hermes | Remains strangler fallback when `SIL_ORCHESTRATOR` off or matrix says hermes |
| SIL | Remains recipe engine; WAR calls `/intel/v1/runs` |
| GBrain | Unchanged indexing; WAR reads via RetrievalPort/Core |
| Factory / Meetings | Unchanged kernels; optional later static chains |
| Desktop Runtime | Must integrate ports; no Stage 0–12 rewrite required to *start* Stage 1 |

Era B cutover env fragment still must **not** default `SIL_ORCHESTRATOR=1` until separate founder soak decision.

---

## 9. Deployment (CPU)

```text
Laptop / appliance CPU product plane
  Core :3001
  WAR   (in-process module OR :87xx sidecar — Founder picks in conditions)
  SIL   :8700
  GBrain :8210
  Factory CAD :8420–8422
        │
        ▼ tunnel / LAN
H200 GPU plane
  Spark B1 :8900
  Genius OpenAI proxy :8910
  OCR/ASR/ingest siblings
```

WAR runs on **CPU product infrastructure** for the same reasons as SIL (OAD-P4-6): orchestration latency and state, not GPU residency.

---

## 10. Migration plan (if APPROVED)

| Stage | Scope | Gate |
|---|---|---|
| **0** | Sign this OAD; freeze non-goals | Founder signature §12 |
| **1** | WAR behind feature flag; open/state/events only; no background | Hermetic + flag-off = today’s SIL-X.0 path |
| **2** | Single-agent interactive run → one static recipe/chain | SSE + moat mint prove |
| **3** | Persistent workspace + checkpoint/resume | Crash-restore drill |
| **4** | Background tasks / scheduler (CPU) | Cancel/pause under load |
| **5** | Multi-agent (bounded parent/child) | **Requires additional OAD** (blueprint §15) — not granted by this packet alone |

**Parallel (recommended, not blocked by WAR):** blueprint **SIL-X.1** = recipe-pin seam and/or first domain recipe OAD.

---

## 11. Risks

| Risk | Mitigation |
|---|---|
| Complexity / second brain | Flag-off rollback; WAR never calls Spark except via SIL |
| State consistency vs Desktop RunStore | Mandatory reuse of MemoryPort/RunStore; import-linter fences |
| Memory growth | Retention TTL; metadata-only checkpoints (SIL P5 pattern) |
| Tool safety | ToolPort allowlists; no ambient shell; mutation tests |
| Approval safety | Mint-only; land only Core; no ApprovalActionKind widen |
| Dual orchestrator | Keep `silStrangler` fatal; WAR must not start Hermes+SIL same turn |
| Scope creep into free-form DAG | Explicit non-goal; CI case `free_form_blocked` remains red-proof |
| Naming collision with SIL-X.1 | Use **SIL-X-WR**; keep X.1 for recipe work |

---

## 12. Non-goals (explicit)

- No Spark redesign (scheduler, residency, admission, batching, ModelManager, ABI, transports)  
- No inference inside WAR  
- No GPU logic in WAR  
- No multi-LLM / FastLane restore / mmproj via this OAD  
- No free-form DAG planner  
- No new vector/memory database engine  
- No Core replacement; no Hermes deletion  
- No Factory CAD or Meetings ASR absorption  
- No widening frozen `ApprovalActionKind` union  
- No default `SIL_ORCHESTRATOR=1` in cutover fragment via this OAD  

---

## 13. Acceptance criteria (for Founder approval of *architecture*)

Founder may sign Option A/B when satisfied that:

1. WAR is defined as **orchestration-only** with a hard Spark black-box boundary.  
2. OAD-P4-4 (no free-form DAG) remains in force.  
3. Moat land path is unchanged; tools never bypass ToolPort.  
4. Memory/RunStore strategy reuses existing ports (no silent second DB).  
5. Programme name **SIL-X-WR** is distinct from blueprint **SIL-X.1**.  
6. Migration Stage 1 is flag-gated with rollback = today’s SIL-X.0 behaviour.  
7. Multi-agent Stage 5 is **not** pre-approved.  
8. Product vs forge tool posture (filesystem/git/terminal) is chosen in §14 open questions or deferred with corporate-safe default (chat/tools only).  

*(Implementation acceptance gates are a separate coding brief after signature.)*

---

## 14. Open questions (Founder must answer or defer)

| # | Question | Default if deferred |
|---|---|---|
| Q1 | WAR **in-process Core module** vs **sidecar process**? | In-process module first (fewer moving parts) |
| Q2 | Corporate product: enable fs/git/terminal or **chat+MCP allowlist only** until forge OAD? | Chat + existing mint tools only |
| Q3 | Static **chain** catalogue: who authors (YAML in SIL vs WAR)? | SIL recipe repo + WAR chain table referencing recipe ids |
| Q4 | Desktop Electron: WAR state visible in dock Stage 8 in Stage 1 or later? | Later (Stage 3+) |
| Q5 | JA/EN workspace context policy identical to chat localeGate? | Yes |

---

## 15. Founder / ARB decision block

```text
OAD-SIL-X-WR-2026-08-06 — Workspace Agent Runtime

Decision (circle one):   A APPROVE  /  B APPROVE WITH CONDITIONS  /  C DEFER  /  D REJECT

Conditions (if B):
________________________________________________________________
________________________________________________________________

Q1 placement:     in-process Core / sidecar / defer
Q2 tool posture:  corporate-safe / forge-enabled / defer

Signed: ______________________  Date: __________

Programme name if approved: SIL-X-WR (recommended)
Blueprint SIL-X.1 (recipe-pin / first recipe): remains SEPARATE
```

---

## 16. Recommendation — SIL-X.1 vs this OAD

| Programme | Should be |
|---|---|
| **SIL-X.1** (blueprint) | **Recipe-pin seam** and/or **first domain recipe OAD** (meetings **or** factory QA). Ship next without waiting for WAR. |
| **SIL-X-WR** (this packet) | **Later (or parallel after X.1 starts)** Cursor/Claude-Code-class workspace orchestration — **only if** this OAD is signed. |

```text
Recommendation: Do NOT overload the name SIL-X.1 with Workspace Runtime.
Sign this OAD as SIL-X-WR (Option B), and keep SIL-X.1 = recipe fidelity / first recipe.
Until signature: no Workspace Runtime implementation (STOP stands).
```

---

## 17. Document control

| Item | Value |
|---|---|
| Author | Implementation agent (draft for Founder) |
| Supersedes | Blueprint §13 sentence “not a new runtime binary” — **only if Option A/B signed** |
| Does not supersede | OAD-P4-1…7 (except §13 product UX mapping), Era B B1, moat union, SIL-X.0 opt-in cutover law |
| Related STOP | [sil-x1-stop-oad-gate-2026-08-06](../implementation/sil-x1-stop-oad-gate-2026-08-06.md) |
