---
title: SIL Expansion Programme — implementation blueprint (post–Era B)
description: >-
  Complete implementation blueprint for the next intelligence programme after
  Era B. SIL Phases 4–6 remain CLOSED baseline. This is NOT a re-implementation
  of SIL Phase 4. No code — design only.
date: 2026-08-06
status: blueprint
programme: SIL-X (Intelligence Expansion)
---

# SIL Expansion Programme — implementation blueprint (2026-08-06)

| Field | Value |
|---|---|
| User label | “Phase 4” (intent = next intelligence programme) |
| Canonical name | **SIL-X — Intelligence Expansion** |
| Must not confuse with | **SIL Phase 4** (SIGNED B 2026-08-02 — **CLOSED**) |
| Baseline | SIL P4–P6 as-built · Era B cutover complete · `shinrai-sil` 0.10.1 |
| Binding law | Era B B1 · FastLane collapsed · `SIL_ORCHESTRATOR` opt-in · product OCR ≠ Spark OCR · static recipes · moat unchanged |
| This document | **Blueprint only — no implementation code** |

!!! danger "Naming"
    Do **not** reopen “SIL Phase 4.” Exit ARB Decision B closed that programme.
    All expansion work ships under **SIL-X** (or a founder-chosen new phase number ≥7).

!!! success "Era B gate"
    [era-b-complete-consistency-audit-2026-08-06](era-b-complete-consistency-audit-2026-08-06.md):
    **Era B COMPLETE → move here, do not extend Era B.**

---

## 0. Baseline (frozen — do not rebuild)

| Layer | Status | Own |
|---|---|---|
| Spark Phase 1–3 | Complete | GPU execution, residency, admit, `/v1/*` |
| SIL Phase 4 | **CLOSED** | Analyzer → Intent → Capability → Recipe DAG → handlers → SparkClient → SSE |
| SIL Phase 5 | **CLOSED** | Desktop RunStore/Memory · strangler fence · product OCR |
| SIL Phase 6 | **CLOSED** | Desktop Stages 0–12 · MCP broker Stage 9 · `agent.tool_loop_v1` → sil when flag on |
| Era B M1–M6 | **COMPLETE** | Cutover hygiene · Factory CAD · Meetings additive · SIL env wiring |

**Import fences (permanent):** SIL ↛ Spark internals · SIL ↛ Hermes · aliases not digests · mint-only tools · land = Core only.

---

## 1. SIL Architecture (expansion posture)

### Purpose
Evolve the **already-shipped** Intelligence Layer into the default product orchestrator (opt-in → proven → default), without violating Era B compute law.

### Architecture
```text
Product FE / Desktop
        │
        ▼
Core BE ──silStrangler──► SIL :8700 ──► Spark :8900 (genius/embed/rerank)
   │         (one owner/turn)   └──► Product OCR :9010
   └──Hermes :8801───────────────► Genius proxy :8910   (default until SIL-X.0)
```

### Dependencies
Closed SIL P4–P6 · Era B tunnel/topology · Core `silClient`/`silStrangler` · GBrain RetrievalPort · moat.

### APIs (existing — extend only via OAD)
`GET /health*` · `POST /intel/v1/classify` · `POST /intel/v1/runs` · `GET .../events` (SSE) · cancel/status.

### Interactions
| Plane | Rule |
|---|---|
| Spark | Public HTTP only; B1 single LLM |
| Core | Strangler matrix; JWT/product headers; moat land |
| GBrain | RetrievalPort HTTP; ns fail-closed |
| Factory | Out of SIL process; optional later recipe **bridge** via Core, not Spark |
| Meetings | ASR+TranscriptIR stay product plane; SIL may later consume transcript docs |
| MCP | Core/desktop broker — SIL tools call allowlisted ports, do not own broker |

### Rollout
SIL-X.0 warm strangler → SIL-X.1 first OAD recipe/matrix row → gradual matrix expansion → founder flip default `SIL_ORCHESTRATOR=1`.

### Risks
Dual orchestrator same turn (fatal) · unstarted `:8700` with default-on · free-form DAG temptation · FastLane restore.

### Testing
Hermetic sil-eval · M6 prove · live `chat.simple` + `agent.tool_loop_v1` under flag · mutation: flag off = Hermes path unchanged.

### Migration
Per-recipe matrix rows; never big-bang all recipes; keep Hermes rollback by unsetting flag.

---

## 2. Intelligence Layer

### Purpose
Single planning brain above Spark: request → intent → capability → static workflow → execution.

### Architecture
Packages already present: `analyze/` · `intent/` · `capabilities/` · `recipes/` · `plan/` · `exec/` · `context/` · `response/`.

### Expansion rule
New intelligence = **new static recipe + capability YAML + handler + Core matrix row + OAD** — never ad-hoc LLM DAGs (OAD-P4-4 remains off).

### Dependencies / APIs / interactions
Same as §1. Factory/Meetings intelligence = product-plane adapters feeding SIL recipes, not embedding CAD/ASR into Spark.

### Rollout / risks / testing / migration
Catalogue freeze → OAD → recipe PR → hermetic → live soft · Risk: recipe sprawl · Test: sil-eval profiles · Migrate: versioned recipe IDs, no silent renames.

---

## 3. Planner

### Purpose
Compile CapabilityPlan → ExecutionDAG with alias/tool bindings (existing `plan/`).

### Architecture
Static template bind + budget + UNTRUSTED fences. **No free-form planner** until eval gate + founder enable.

### Spark / Core
Planner emits aliases (`genius`/`embed`/`rerank`) only; Core never sees raw digests.

### Rollout
SIL-X keeps planner frozen; any “dynamic plan” is a **new OAD**, not a silent flag.

### Risks
Reintroducing free-form DAGs · digest leakage · cross-tenant tool bind.

### Testing
Plan snapshot tests · alias allowlist · fail-closed on unknown capability.

---

## 4. Execution Graph

### Purpose
Topo-execute DAG ops with cancel, budgets, degraded frames (`exec/` + handlers).

### Architecture
Existing handler set for generate/embed/rerank/ocr(product)/retrieve/tool/mint.

### Expansion
New op kinds require OAD + handler + eval; do not overload `generate` for CAD/ASR.

### Interactions
Spark for model ops · GBrain for retrieve · Core ToolPort for mint · product OCR URL for docs.

### Risks
Handler timeouts under B1 contention · partial-run journal honesty.

### Testing
Cancel mid-DAG · degraded SSE · RunStore journal round-trip.

---

## 5. Inference Graph

### Purpose
Map logical inference steps to Spark workloads under B1 residency.

### Architecture
`sil_model_routing.yaml` aliases → Spark admit. Era B: sole LLM = `genius`; embed/rerank pinned.

### Non-goals
Co-resident Qwopus · mmproj vision on Spark · `max_llm_residents>1` without OAD.

### Risks
VRAM thrash if expansion assumes multi-resident · proxy vs bare Spark confusion (`:8910` vs `:8900`).

### Testing
Routing table hermetic · live embed+generate under token identity.

---

## 6. Reasoner

### Purpose
Structured deliberation inside recipes (not a second product LLM tier).

### Architecture
Reasoning stays **in-recipe** (prompt stages / tool-loop reflection), using genius alias. Factory mechanical reasoner (ADR-0008 SketchIR comparator) remains **Factory plane**.

### Interactions
Spark `generate` only · never widens moat · never bypasses citations for RAG recipes.

### Risks
Confusing Conductor/FastLane “reasoner” with SIL · reflexion loops that regress latency (prior BE finding).

### Testing
Eval-gated quality vs latency; fail-soft to single-shot generate.

---

## 7. Tool Loop

### Purpose
`agent.tool_loop_v1` — allowlisted tools, mint-only, SSE `approval_draft`.

### Architecture
Already matrixed to `sil` when `SIL_ORCHESTRATOR=1` (P6). Hermes owns path when flag off.

### Expansion
New tools = ToolPort allowlist + product wall + hermetic mint tests; land still Core `/agent/approve`.

### Risks
Model claiming draft without mint · SessionDB growth (forbidden for SIL recipes).

### Testing
Mint byte-parity · CAS approve · foreign tenant 404 · flag-off Hermes parity.

---

## 8. MCP Broker

### Purpose
Enterprise tool surface for desktop/local MCP servers (Stage 9 **closed** on desktop track).

### Architecture
**Core/desktop owns broker**; SIL does not become a second MCP host. SIL may invoke broker-mediated tools only through ToolPort policy.

### Expansion (SIL-X)
Policy rows for which recipes may call which MCP servers · audit events · no cloud MCP on tenant data.

### Risks
SIL↔broker circular deps · egress · Edu⟂Corp leaks.

### Testing
Desktop Stage 9 gates remain green · SIL hermetic with fake ToolPort.

---

## 9. Memory Integration

### Purpose
Conversation/workspace memory via MemoryPort (desktop SQLite); do not grow Hermes SessionDB for SIL.

### Architecture
Existing `memory/` · P5 desktop-owns-state · local-first catalog on Core for FE SoR.

### Expansion
Long-horizon episodic → GBrain episodic ns · optional offline summaries (eval-gated) · never cloud memory SaaS.

### Risks
Dual transcript drift (catalog vs SessionDB) · cross-chat leakage.

### Testing
MemoryPort unit · ns walls · SIL run with empty history key.

---

## 10. Meeting Intelligence

### Purpose
Turn Meetings (ASR + TranscriptIR + minutes) into SIL-consumable intelligence without moving ASR into Spark.

### Architecture (target)
```text
ASR :8211 → TranscriptIR blob → GBrain meeting_transcript
                                      │
Core Meetings APIs ◄──────────────────┘
        │
        └──(future OAD)──► SIL recipe e.g. meeting.minutes_v1 / meeting.actions_v1
                              └──► Spark genius for structured minutes only
```

### Dependencies
M5 additive baseline · Meetings ADRs 0010–0020 (full orchestrator still deferred).

### Non-goals
Replace Layer-1 verbatim ASR with VLM audio · invent full meetings kernel inside SIL-X.0.

### Rollout
SIL-X.2 candidate after strangler warm · OAD for recipe IDs · Core matrix row · moat writeback unchanged (`committed_at`).

### Risks
Hallucinated minutes · speaker attribution · dual persistence authority (see ADRs).

### Testing
M5 prove remains green · golden TranscriptIR → minutes · GBrain facet search.

### Migration
Keep BE `meetingMinutes` path until SIL recipe proves parity; strangler per-recipe.

---

## 11. Factory Intelligence

### Purpose
Operator/designer QA and brief synthesis via genius — **CAD stays laptop `:8420`**.

### Architecture (target)
Factory Pipeline A → SketchIR → emit/STEP on CPU · SIL/Core may call genius for QA/designer text only · never emit manufacturing truth from LLM alone.

### Interactions
Factory health already points genius at `:8910` · SIL optional `factory.qa_v1` recipe (OAD) calling Spark generate with IR JSON as UNTRUSTED context.

### Non-goals
Move CadQuery into SIL · Spark-resident Qwen without M3 opt-in · VLM bbox ownership.

### Risks
Quote-ready false positives · IR/LLM desync.

### Testing
M2/M4 proves · Factory honesty gates · SIL recipe hermetic with fixture IR.

---

## 12. Desktop Runtime

### Purpose
Desktop owns durable state (RunStore, Memory, vaults); Core owns moat + orchestrator attach.

### Architecture
SIL Phase 6 Stages 0–12 **closed**. SIL-X consumes desktop ports; does not re-platform Electron.

### Expansion
Attach live SIL strangler to dock turns · journal `hermes|sil` owner · soak under Era B topology.

### Risks
ABI/native module drift · dual Core child env missing `SIL_*`.

### Testing
Existing desktop gates · dock turn with mock SIL · live optional.

---

## 13. Cursor-style Agent Runtime

### Purpose
Interactive agent loop: tools, streaming, interrupt, session — product analogue to IDE agent UX.

### Architecture
Map to existing `agent.tool_loop_v1` + Core SSE ShinraiEvent bus + FE turnReducer — **not** a new runtime binary.

### Expansion
UX: richer tool cards · interrupt/`stop` · clarify · approval dock · no second event protocol.

### Risks
Building a parallel “Cursor runtime” that bypasses moat/strangler.

### Testing
FE chrome-devtools · SSE contract smokes · tool mint→approve e2e.

---

## 14. Claude Code–style Workspace Runtime

### Purpose
Repo/workspace-scoped agent skills (read/search/patch) for **internal** forge/kaizen — not tenant product default.

### Architecture
Prefer desktop MCP + allowlisted terminal/file tools under ToolPort · **on-prem only** · separate from corporate tenant chat.

### Non-goals
Shipping cloud coding agents against tenant docs · widening ApprovalActionKind for shell.

### Risks
Path traversal · secret exfil · AGPL tooling.

### Testing
Allowlist mutation tests · sandboxed workspace fixtures.

---

## 15. Multi-Agent orchestration

### Purpose
Bounded parent/child agent graphs with shared budget (design mention in SIL docs; **not shipped** as programme).

### Architecture (proposal)
Static parent recipe spawns N child recipe runs via Core/SIL API with **shared token/time budget** · no Spark kanban · no free-form swarm.

### Dependencies
New OAD · budget accounting in RunStore · Edu⟂Corp walls per child.

### Risks
Cost amplification · deadlock · cross-tenant child mis-bind.

### Testing
Hermetic 2-child budget exhaustion · cancel parent cancels children.

### Migration
Off by default; matrix row experimental.

---

## 16. Approval DAG

### Purpose
Human-in-the-loop authorize-then-land for side effects.

### Architecture
**Unchanged sacred path:** SIL/Hermes mint → Core approvals table → `POST /agent/approve` verify (never re-sign) → executors. Frozen `ApprovalActionKind` union.

### Expansion
Multi-step **product** approval UX (sequential drafts) = Core orchestration of multiple mints — **not** SIL inventing a second moat.

### Risks
Union widening · re-sign bugs · SIL attempting land.

### Testing
Existing moat-loop smokes · mutation CAS · byte-parity.

---

## 17. Long-term Memory

### Purpose
Durable tenant memory across sessions beyond single-chat MemoryPort.

### Architecture
GBrain semantic/episodic/workspace per (tenant,product) · bbox TRUST citations · optional offline 26B section summaries (eval-gated, post-GA pattern from Knowhere steal).

### Non-goals
Postgres migration · cloud memory · SessionDB as SoR.

### Risks
Recall regression (C1 multi-query lesson) · JA tokenization.

### Testing
P5/P6 corpus gates · ns separation · citation ladder.

---

## 18. Enterprise deployment

### Purpose
Client-on-prem appliance: CPU product plane + GPU model plane (H200/Spark B1).

### Architecture
```text
Client site:
  deploy/product (Core/FE/GBrain) ──cutover──► Spark :8900 + siblings
  SIL :8700 (optional strangler)
  Factory CAD :8420 on product CPU
  No tenant cloud LLM
```

### Rollout
1. Sustained green Era B proves  
2. Founder llm-stack teardown / compose flip  
3. SIL default-on after warm prove  
4. Backup/doctor/restore drills  
5. Per-client token identity + ns provisioning  

### Risks
Compose dual-path confusion · wrong multi-LLM script · tunnel ops burden.

### Testing
`h200-laptop-cutover-prove` · ingest E2E · FE smoke · campus-doctor · restic restore.

---

## Phase 5 dependency roadmap (after SIL-X.0)

| Dep | Blocks | Owner |
|---|---|---|
| Warm `:8700`+`:8900` + Core flag prove | Default strangler | Ops + SIL-X.0 |
| Founder OAD for each new recipe | Meetings/Factory/multi-agent expansion | Founder |
| llm-stack teardown | Single compose story | Founder + deploy |
| Desktop dock SIL owner journal | Desktop UX parity | Desktop track |
| Meetings ADR kernel (optional) | Deep meeting.intelligence | Meetings track |
| Eval corpus JA depth | Reasoner/long-memory claims | Eval |

(Closed historical “SIL Phase 5” remains closed; this section means **dependencies for the fifth expansion wave**, not a reopen.)

---

## Production deployment roadmap

| Stage | Action | Gate |
|---|---|---|
| P0 | Keep Era B cutover as lab/canonical laptop path | Current proves green |
| P1 | Document operator runbook: B1 only; multi scripts blocked | This audit |
| P2 | SIL-X.0 warm strangler on lab | Chat e2e under flag |
| P3 | Founder: teardown `llm-stack` / flip base compose | Explicit go |
| P4 | Client appliance image: product + Spark B1 + optional SIL | Restore drill |
| P5 | Default `SIL_ORCHESTRATOR=1` on appliance after soak | Error budget + rollback unset |

---

## Next coding milestone (authoritative)

**Do not extend Era B.**

| Order | Milestone | Deliverable | Non-goals |
|---|---|---|---|
| **1** | **SIL-X.0** | ~~Live Core chat with `SIL_ORCHESTRATOR=1` → SSE + `owner=sil`~~ **DONE 2026-08-06** — [sil-x0-warm-live](sil-x0-warm-live-2026-08-06.md) | New recipes · default-on in cutover · llm-stack delete |
| **2** | **SIL-X.1** | Founder-signed OAD + first expansion recipe (meetings **or** factory QA bridge) | Free-form DAG · multi-LLM |
| **3** | Founder ops | llm-stack teardown decision | Coding invent-work |

Primary code roots when coding starts:  
`projects/shinrai/intelligence/sil/` · `BE/src/lib/silClient.ts` · `silStrangler.ts` · `ops/ws-sil-ga-env.sh` · `ops/laptop-sil-m6-prove.ts`.

Authority to cite on every PR:  
[spark-phase4-inference-orchestration-design](spark-phase4-inference-orchestration-design.md) (as-built) · exit ARBs P4/P5/P6 · [era-b-cutover-status](era-b-cutover-status-2026-08-05.md) · this blueprint.
