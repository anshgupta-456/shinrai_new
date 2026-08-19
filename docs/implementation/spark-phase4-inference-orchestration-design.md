---
title: Phase 4 — Inference & Orchestration System (design)
description: Architecture and implementation plan for the Shinrai Intelligence Layer above Spark. Design ratified as-built by Phase 4 exit ARB Decision B (2026-08-02).
date: 2026-08-02
last_updated: 2026-08-02
status: as-built
---

# Phase 4 — Inference & Orchestration System

| Field | Value |
|---|---|
| Status | **AS-BUILT — ratified by exit ARB Decision B** ([sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) §2) |
| Scope | Historical design + as-built OADs. Implementation shipped in `shinrai-sil` 0.10.1 |
| Inherits | Spark Phase 3 **complete** (S3-M1…S3-M12 hardware-validated on H200, 2026-08-02) |
| Authority order | Exit ARB as-built OADs > Architecture Revision > GPU OS > Stateless > Phase 3 > this document (historical prose) |
| Spark posture | **Black-box execution engine.** Consume public gateway only |
| Build brief | **Waived / replaced** by exit ARB + [spark-phase4-progress](spark-phase4-progress.md) (Decision B) |

!!! success "Supersession (2026-08-02)"
    Pre-build status **PROPOSED** is historical. Programme closed under
    [exit ARB Decision B](../architecture/sil-phase4-exit-arb-2026-08-02.md).
    Forward work: [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md).
    Where historical prose conflicts with exit ARB §2 (e.g. OAD-P4-7 gRPC dual), **exit ARB wins**.

!!! danger "Hard constraints (non-negotiable)"
    The inference layer **MUST NOT** modify Spark scheduler, residency, `ModelManager`,
    admission, cost models, runner ABI, or transports. It **MUST NOT** duplicate Spark
    functionality. Spark remains the sole owner of GPU execution, residency, hot-swap,
    and kind-level pricing/admission.

!!! abstract "One-sentence mission"
    Turn a user request into an **execution DAG** that uses Spark’s capabilities
    (`generate` · `embed` · `rerank` · `ocr`) without putting model-specific or
    product-specific logic into the runtime.

---

## 0. Positioning

### 0.1 What Phase 3 closed

Spark is now the **execution runtime**:

| Capability | Spark surface |
|---|---|
| Generate | `POST /v1/generate` |
| Embedding | `POST /v1/embed` |
| Rerank | `POST /v1/rerank` |
| OCR (architectural kind) | `POST /v1/ocr` |
| Residency · admission · cost · hot-swap · OCI · metrics · auditor | Internal to Spark |

### 0.2 What Phase 4 owns

**Shinrai Intelligence Layer (SIL)** — planning, routing, memory orchestration,
retrieval orchestration, tool policy, context assembly, response construction —
sitting **above** Spark and **beside** (not inside) Core’s moat and product data plane.

```text
Product / Desktop / Core BE
        │
        ▼
┌───────────────────────────┐
│  Shinrai Intelligence     │  ← Phase 4 (this document)
│  Layer (SIL)              │
└─────────────┬─────────────┘
              │ public Spark APIs only
              ▼
┌───────────────────────────┐
│  Spark Runtime            │  ← Phase 1–3 (frozen for this programme)
│  (black box)              │
└───────────────────────────┘
```

### 0.3 What Phase 4 does **not** own

| Concern | Owner |
|---|---|
| HMAC moat mint / verify / land | Core BE + moat (sacred) |
| Edu ⊥ Corp namespace walls | Core + GBrain ns stores |
| Persistent chat / blobs / approvals | Product data plane (desktop-target; Core today) |
| Document index / FTS / citation substrate | GBrain (index) + ingest |
| GPU scheduling / residency / ABI | Spark |
| Product Unlimited-OCR / layout / bbox extract | Ingest / Unlimited-OCR lane (distinct from Spark `ExecuteKind.OCR`) |

!!! warning "OCR vocabulary collision"
    Spark’s Phase-3 **OCR ExecuteKind** is an **architectural generality proof**
    (encoder-backed `/v1/ocr`). Product document OCR (Unlimited-OCR, Paddle, layout)
    remains a **separate capability** routed by SIL. Do not conflate the two in
    planners or manifests. See [OAD-P4-3](#oad-p4-3--spark-ocr-vs-product-ocr).

---

## 1. Overall architecture

```mermaid
flowchart TB
  REQ[User request<br/>chat · doc QA · search · OCR · agent turn]
  RA[Request Analyzer]
  IC[Intent Classifier]
  CP[Capability Planner]
  WP[Workflow Planner]
  DAG[Execution DAG]
  EX[DAG Executor]
  SPARK[(Spark Runtime<br/>/v1/generate · embed · rerank · ocr)]
  GB[GBrain / local index]
  TOOLS[Tool Router<br/>read / mint-only write]
  MEM[Memory Plane<br/>conversation · workspace · semantic]
  RB[Response Builder]
  OUT[Streamed / final response<br/>+ citations + drafts]

  REQ --> RA --> IC --> CP --> WP --> DAG --> EX
  EX --> SPARK
  EX --> GB
  EX --> TOOLS
  EX --> MEM
  EX --> RB --> OUT
```

**Law:** Spark never sees “intent”, “tenant product policy”, or “which RAG recipe”.
It sees typed execute requests with digests/aliases, budgets, and cancel tokens.

---

## 2. Layered architecture

| Layer | Name | Lives in | Depends on |
|---|---|---|---|
| L0 | Product ingress | Core BE / desktop local BE | Auth, product header, session |
| L1 | Request Analyzer | SIL | L0 envelope |
| L2 | Intent Classifier | SIL (+ optional Spark generate for structured classify) | L1 features |
| L3 | Capability Planner | SIL | Capability Registry |
| L4 | Workflow Planner | SIL | Workflow recipes / templates |
| L5 | DAG Executor | SIL | Spark client, GBrain client, Tool Router, Memory |
| L6 | Response Builder | SIL | Stream frames + citation policy |
| X | Spark | `projects/spark` | — (black box) |
| X | Knowledge | GBrain / ingest | Spark embed/rerank via SIL or GBrain’s own peers during transition |
| X | Trust | Moat / approvals | Never called by Spark |

**Import rule (design):** `sil → spark_client` only. No import of Spark internal packages.
`sil` must not depend on Hermes internals; Hermes may become a **consumer** of SIL or a
**tool-loop backend** behind Tool Router ([OAD-P4-1](#oad-p4-1--sil-vs-hermes)).

---

## 3. Responsibilities of each layer

### 3.1 Request Analyzer

- Normalize ingress: locale, product, tenant, conversation id, attachments, UI surface.
- Extract **features** (not decisions): has_attachment, mime family, query length,
  explicit mode flags, prior turn summary pointer, budget hints.
- Fail closed on missing tenant/product.
- Emit `AnalyzedRequest` (immutable DTO).

### 3.2 Intent Classifier

- Map features → `Intent` union (chat, rag_qa, doc_qa, ocr_workflow, search,
  summarize, code_assist, multi_doc_reason, tool_turn, agent_plan, unknown).
- May use: deterministic rules ∪ fast structured classify via Spark `/v1/generate`
  (small/fast alias) ∪ hybrid (Conductor-style OR-bias).
- Never selects digests; only intents + confidence + evidence tags.

### 3.3 Capability Planner

- Expand intent → required **Capabilities** from the Capability Registry
  (e.g. `embed`, `rerank`, `generate`, `product_ocr`, `spark_ocr`, `fts_search`,
  `web_research`, `mint_email`, `memory_recall`).
- Attach **constraints**: max tokens, latency class, citation required, moat required.
- Output `CapabilityPlan` (unordered set + constraints).

### 3.4 Workflow Planner

- Compile CapabilityPlan → **WorkflowRecipe** → **Execution DAG**.
- Chooses node order, fan-out/fan-in, skip conditions, degradation alternatives.
- Binds **model aliases** (not hard-coded digests) via Model Routing table.
- Binds **tool allowlists** by product (corp vs edu vs factory).

### 3.5 Execution DAG / Executor

- Run nodes with dependency order; respect cancel and budgets.
- Invoke Spark / GBrain / tools / memory through adapters.
- Record node results into run state for Response Builder and observability.

### 3.6 Context Builder (cross-cutting service used by planner + executor)

- Assemble prompt windows: system persona, conversation window, retrieved chunks,
  tool results, UNTRUSTED fences, citation ladder inputs.
- Enforce token budgets and bilingual language policy.

### 3.7 Response Builder

- Merge streams, attach citations, emit SSE/gRPC frames compatible with product FE.
- Never land side effects; surface `approval_draft` frames only when tools mint.

---

## 4. Request lifecycle

```text
1. Authenticate + product-scope (Core) → SIL session context
2. Analyze request → AnalyzedRequest
3. Classify intent → IntentDecision
4. Plan capabilities → CapabilityPlan
5. Plan workflow → ExecutionDAG (versioned recipe id)
6. Persist run skeleton (local state) + emit run_started
7. Execute DAG nodes (Spark/GBrain/tools/memory)
8. Build streaming response / final envelope
9. Persist turn + memory updates (product store)
10. Close run; emit metrics; forget Spark-side state (already true)
```

**Idempotency:** every SIL run carries `run_id` + per-node `idempotency_key`.
Retries to Spark reuse the same key where Spark supports it; otherwise SIL
deduplicates at the node boundary.

---

## 5. Intent classification

### 5.1 Intent taxonomy (v1)

| Intent | Typical signals | Default capabilities |
|---|---|---|
| `chat` | free-form, no retrieval needed | generate |
| `rag_qa` | knowledge question, brain toggle, citations expected | embed, rerank, generate, cite |
| `doc_qa` | attached/selected docs | product_ocr? → chunk → retrieve → generate |
| `ocr_workflow` | scan/image upload, “extract text” | product_ocr (primary); spark_ocr only if recipe says so |
| `search` | “find”, federated search | fts/dense search, optional rerank |
| `summarize` | “まとめ/summary” + doc/thread | generate (± retrieve) |
| `code_assist` | code fences, repo context | generate (± tools) |
| `multi_doc_reason` | multiple doc ids | multi-retrieve → map-reduce generate |
| `tool_turn` | email/calendar/meetings verbs | generate + tool allowlist |
| `agent_plan` | multi-step / “plan then act” | planner generate + DAG expand |
| `unknown` | low confidence | safe chat + clarify |

### 5.2 Classifier policy

1. **Deterministic gates first** (attachment mime, explicit UI mode, product route).
2. **Structured classify** via Spark generate on a **fast alias** when ambiguous.
3. **Fail soft to `chat`** only when no retrieval/moat risk; else **clarify**.
4. **OR-bias** with heuristics for web/ground (preserve Conductor lesson: don’t miss
   needed retrieval).

### 5.3 Anti-goals

- No per-model if/else in Spark.
- No intent enum expansion that requires Spark ABI changes.
- Classifier outputs are **data**, not code paths hardcoded to digests.

---

## 6. Capability detection

### 6.1 Capability Registry

A versioned, declarative registry (YAML/JSON + code validators):

```text
capability_id: rag.hybrid_retrieve
requires: [spark.embed, spark.rerank, gbrain.search]
provides: [chunks_with_citations]
constraints: { citation_required: true }
degrade_to: [gbrain.lexical_only]
```

Capabilities are **product-filterable** (`corporate|education|factory`).

### 6.2 Detection algorithm

```text
Intent → required capability ids
∪ explicit user flags (web, ground)
∪ attachment-derived needs (ocr, asr)
∪ memory policy (recall if conversation long)
− capabilities forbidden by product / tenant policy
= CapabilityPlan
```

---

## 7. Workflow planning

### 7.1 Recipes

Workflows are **named DAGs** with parameters, not free-form LLM graphs in v1:

| Recipe | Use |
|---|---|
| `chat.simple` | generate only |
| `rag.hybrid_v1` | query embed → search → rerank → context → generate |
| `doc.qa_v1` | ensure indexed → retrieve scoped → generate |
| `ocr.extract_v1` | product OCR → optional index → optional summarize |
| `search.federated_v1` | multi-source search → merge |
| `agent.tool_loop_v1` | generate ↔ tools until stop (budgeted) |
| `multi_doc.map_reduce_v1` | per-doc retrieve/summarize → reduce |

### 7.2 Planner outputs

- `recipe_id` + `recipe_version`
- Node list with `op`, deps, inputs binding, budgets, degrade alternates
- Routing table snapshot (alias → digest resolved at admit time by Spark)

LLM-authored free DAGs are **Phase 4.x / agents future** — gated by eval
([OAD-P4-4](#oad-p4-4--static-recipes-vs-llm-planned-dags)).

---

## 8. Execution graph (DAG)

### 8.1 Node kinds (SIL-level)

| Node op | Side | Calls |
|---|---|---|
| `spark.generate` | Spark | `/v1/generate` |
| `spark.embed` | Spark | `/v1/embed` |
| `spark.rerank` | Spark | `/v1/rerank` |
| `spark.ocr` | Spark | `/v1/ocr` (architectural) |
| `product.ocr` | Ingest/Unlimited-OCR | product OCR API |
| `gbrain.search` | GBrain | `/search` |
| `gbrain.index_check` | GBrain | document presence |
| `memory.recall` / `memory.write` | Memory plane | local/semantic stores |
| `tool.invoke` | Tool Router | read tools or mint-only writes |
| `context.assemble` | SIL | pure |
| `respond.stream` | SIL | frames out |
| `control.clarify` / `control.fail` | SIL | terminal |

### 8.2 Semantics

- **DAG**, not cyclic — agent tool loops are **bounded iteration wrappers** around
  a generate↔tool micro-DAG, with max steps / tokens / wall-clock.
- Nodes are **pure adapters** + state writes to `RunState`.
- Parallelism allowed when deps allow (e.g. multi-doc map).
- Cancellation propagates to Spark cancel tokens.

### 8.3 Example: RAG hybrid

```mermaid
flowchart LR
  A[context.assemble query] --> B[spark.embed]
  B --> C[gbrain.search]
  C --> D[spark.rerank]
  D --> E[context.assemble prompt]
  E --> F[spark.generate stream]
  F --> G[respond.stream + citations]
```

---

## 9. Context assembly

### 9.1 Layers in the prompt window (order)

1. System / persona (product + locale)
2. Policy fences (UNTRUSTED, on-prem, moat doctrine)
3. Workspace memory (compact facts)
4. Conversation window (raw or rolling summary + tail)
5. Retrieved evidence blocks with `[n]` indices + bbox metadata sidecar
6. Tool results (fenced)
7. User turn

### 9.2 Budgets

- Hard token budget per recipe; drop order: oldest conversation → low-score chunks →
  memory fluff; **never** drop citation anchors required by TRUST policy when
  `citation_required`.
- JA/EN: chat mirrors user language; artifacts follow recipient/source rules
  (existing language policy).

### 9.3 TRUST

- Citations resolve to GBrain chunk metadata (`bbox`, page, char spans).
- Response Builder runs citation ladder verification before claiming groundedness.

---

## 10. Retrieval orchestration

### 10.1 Split of duties

| Step | Owner |
|---|---|
| Namespace open / FTS / vector store | GBrain (or desktop index under local-first) |
| Query embedding compute | Spark `/v1/embed` (target); GBrain peer during transition |
| Lexical + dense fusion | GBrain fusion (RRF) |
| Cross-encoder rerank compute | Spark `/v1/rerank` (target) |
| Generation | Spark `/v1/generate` |
| Citation packaging | SIL Response Builder |

### 10.2 Transition note

Today GBrain talks to standalone embed/rerank ports. Phase 4 **does not require**
rewriting GBrain on day one. Milestone plan introduces a **Retrieval Adapter** that
can target either legacy peers or Spark, behind one SIL interface
([OAD-P4-2](#oad-p4-2--gbrain-peers-vs-spark-for-embedrerank)).

### 10.3 Pipelines SIL must express

- Hybrid RAG (default corporate brain)
- Doc-scoped QA
- Multi-document map/reduce
- Search-only (no generate)
- Degraded lexical-only when dense/rerank shed

---

## 11. Model routing

### 11.1 Alias table (SIL-owned config)

| Alias | Purpose | Notes |
|---|---|---|
| `genius` | correctness-critical JA, tools, minutes | maps to Spark generate alias |
| `fast` | classify, triage, titles, light synth | generate |
| `embed` | dense vectors | `/v1/embed` |
| `rerank` | cross-encoder | `/v1/rerank` |
| `spark_ocr` | architectural OCR kind | `/v1/ocr` |
| `vision` / `doc_vlm` | future / factory | only when Spark kind exists |

SIL routes by **alias + recipe**, never by GGUF path. Digest resolution and
residency are Spark’s problem.

### 11.2 Routing rules

- Intent + risk class → alias (e.g. grading/legal → `genius` only).
- Latency class → prefer `fast` when eval-gated safe.
- Admission 429 / degrade hint from Spark → alternate alias or recipe degrade path.

---

## 12. Tool routing

### 12.1 Classes

| Class | Examples | Rule |
|---|---|---|
| Read | email read, calendar read, files, brain | UNTRUSTED fence; no moat |
| Mint-only write | send email, calendar write, minutes writeback | mint HMAC draft; never execute in SIL |
| Local desktop | filesystem, keychain, UI clarify | desktop-only when local-first |
| Remote sandbox | future code exec | Spark or isolated worker — not Core secrets |

### 12.2 Policy

- Product allowlists (corp/edu/factory) identical in spirit to hermes toolsets.
- Tool Router validates schema, tenant, product, then dispatches.
- Mutating tools **cannot** call Spark for side effects; they only mint.
- Agent loops: model proposes tool → Tool Router → result into context → continue.

---

## 13. Failure handling

| Failure class | SIL behaviour |
|---|---|
| Spark 5xx / connection | Retry node (policy §14); else fail run with partial |
| Spark 429 admission | Honour `retry_after`; try degrade recipe if declared |
| Spark cancel | Abort dependents; emit cancelled |
| GBrain 503 / degraded flags | Continue with lexical-only if recipe allows; else honest error |
| Tool error | Feed error to model as tool result once; then clarify/fail |
| Classifier low confidence | `control.clarify` |
| Context overflow | Rebuild with stricter budget; one retry |
| Schema / malformed model JSON | One repair generate; then fail closed |
| Moat / auth errors | Fail closed; never bypass |

---

## 14. Retry policy

| Node class | Max attempts | Backoff | Idempotency |
|---|---|---|---|
| Spark embed/rerank/ocr | 3 | jittered exponential | same key |
| Spark generate (pre-stream) | 2 | jitter | new stream after fail |
| Spark generate (mid-stream) | 0 auto-retry | — | client resumes / replan |
| GBrain search | 2 | short | safe re-query |
| Tools (read) | 2 | short | safe |
| Tools (mint) | 0 auto | — | user-visible; no double mint without new draft |
| Classifier | 1 repair | — | — |

Budgets: `max_node_retries`, `max_run_wall_clock`, `max_spark_tokens` enforced in SIL.

---

## 15. Degraded mode

Declarative per recipe:

| Trigger | Degradation |
|---|---|
| Rerank unavailable | Use RRF order only; flag `rerank_used=false` |
| Embed unavailable | Lexical-only search; flag `dense_used=false` |
| Genius overloaded | Fast alias **only** if risk class allows; else queue/429 to user |
| Product OCR down | Fail honest (no fake text); optional spark_ocr **only** if recipe explicitly allows non-product path |
| Memory store down | Continue without recall/write; flag |
| Web gate down | Skip web; answer from local knowledge |

Degraded responses **must** surface honesty flags to FE (existing GBrain pattern).

---

## 16. Streaming architecture

```mermaid
sequenceDiagram
  participant FE as Client
  participant SIL as SIL
  participant SK as Spark
  FE->>SIL: start run
  SIL-->>FE: run_started + recipe_id
  SIL->>SK: /v1/generate (stream)
  loop tokens
    SK-->>SIL: token / frame
    SIL-->>FE: agent_token / content delta
  end
  SIL-->>FE: citations / approval_draft / done
```

- Native path target: gRPC streaming (GPU OS); transitional: SSE compatible with Core FE.
- SIL may emit **progress** frames for long OCR/RAG nodes before generate starts.
- Cancellation: client disconnect → SIL cancel → Spark cancel token within one decode step (design goal).
- Tool-call mid-stream: pause generate, run tool node, continue or re-enter generate per recipe.

---

## 17. Conversation memory

| Item | Storage | Used by |
|---|---|---|
| Raw turns | Product conversation store | Context Builder |
| Rolling summary | Same store | Context Builder when window exceeds N |
| Session working set | RunState (ephemeral) | DAG nodes |
| Hermes SessionDB | **Do not grow**; migrate toward product store / desktop | OAD-P4-1 |

SIL **reads/writes** conversation memory through a Memory port; it does not keep
authoritative history inside Spark (Spark is stateless).

---

## 18. Workspace memory

- Per `(tenant, product)` workspace facts (projects, preferences, pinned docs).
- Compact, curated; not full document text.
- Injected as a small block in Context Builder.
- Writes are explicit (user or approved agent action), not silent model dumps.

---

## 19. Knowledge integration

```text
Ingest → chunks (+ bbox) → GBrain index
                │
User question → SIL recipe rag.hybrid_v1
                │
         embed/rerank (Spark target)
                │
         search/fusion (GBrain)
                │
         generate (Spark) + citation ladder (SIL)
```

Semantic memory (`/memory/*`) remains separate from doc RAG (GBrain doctrine).
SIL recipes must not mix lanes without explicit `memory.recall` nodes.

---

## 20. API contracts

### 20.1 External (product → SIL)

Transitional shape (SSE-friendly):

| Endpoint | Purpose |
|---|---|
| `POST /intel/v1/runs` | Start run (`AnalyzedRequest` body + auth context) |
| `GET /intel/v1/runs/{id}/events` | SSE event stream |
| `POST /intel/v1/runs/{id}/cancel` | Cancel |
| `GET /intel/v1/runs/{id}` | Status snapshot |
| `POST /intel/v1/classify` | Optional debug/classify-only |

Event types (illustrative): `run_started`, `intent`, `plan`, `node_started`,
`node_finished`, `token`, `citation`, `approval_draft`, `degraded`, `error`, `done`.

### 20.2 Spark (SIL → Spark) — consume only

| API | Use |
|---|---|
| `POST /v1/generate` | generate / classify / synthesize |
| `POST /v1/embed` | embeddings |
| `POST /v1/rerank` | rerank |
| `POST /v1/ocr` | architectural OCR kind |
| `GET /health*` | readiness before admit |
| Admin/metrics | **ops only**, not request path |

No Spark internal APIs.

### 20.3 GBrain / tools / moat

- GBrain: existing `/search`, `/index`, `/memory/*`.
- Tools: existing Core internal read channel + mint path.
- Moat: unchanged `POST /agent/approve` landing.

---

## 21. Internal interfaces (ports)

| Port | Responsibility |
|---|---|
| `SparkClient` | Typed wrappers for generate/embed/rerank/ocr + cancel |
| `RetrievalPort` | search / index_check / degrade flags |
| `MemoryPort` | conversation + workspace + semantic |
| `ToolPort` | invoke read / mint write |
| `CapabilityRegistry` | resolve capability ids |
| `RecipeCatalog` | load versioned DAGs |
| `ModelRouter` | alias → Spark model ref |
| `RunStore` | run/node state persistence (product-local) |
| `MetricsPort` | SIL metrics (distinct from Spark’s) |
| `Clock` / `IdFactory` | test seams |

---

## 22. State management

| State | Durability | Location |
|---|---|---|
| RunState / node results | Durable for audit + resume | Product DB / desktop |
| Conversation | Durable | Product store |
| Spark KV / weights residency | Ephemeral / Spark-owned | Spark |
| Classifier cache | Optional short TTL | SIL memory only; no tenant bleed |
| Recipe catalog | Config versioned | SIL config |

**Resume:** on SIL crash, reopen RunState and continue from last incomplete node if
idempotent; otherwise mark failed and let client retry run.

---

## 23. Observability

SIL metrics (examples):

- `sil_runs_total{intent,recipe,product,status}`
- `sil_node_seconds{op,status}`
- `sil_degraded_total{reason}`
- `sil_spark_calls_total{kind,alias,code}`
- `sil_tokens_out_total{alias}`
- `sil_citation_verify_fail_total`

Traces: one span per run, child per node; **no raw prompts** in attributes by default
(GPU OS allowlist discipline). Correlate `run_id` with Spark request ids if exposed.

Logs: structured; tenant ids hashed or scoped per ops policy.

---

## 24. Security considerations

- Fail closed on auth / product / tenant mismatch.
- Edu ⊥ Corp: product from header/context only; never from model output.
- UNTRUSTED fencing for tool/web/doc text.
- Mint-only writes; SIL never holds ability to send.
- Spark called with least privilege; no moat secret on Spark.
- Prompt injection: retrieval and tool outputs fenced; citation ladder required when grounded.
- On-prem: no cloud inference providers in SIL router.
- Rate limits at SIL ingress in addition to Spark admission.

---

## 25. Performance considerations

- Parallelize independent DAG nodes.
- Prefer `fast` alias for classify to protect genius residency.
- Avoid duplicate embeds for the same query within a run (node memoization).
- Stream early: don’t block tokens on non-critical postprocess.
- Cache recipe compile artifacts.
- Respect Spark admission; don’t thundering-herd retry.
- Measure p95 time-to-first-token and end-to-end per recipe on H200 before exit gate.

---

## 26. Future extensibility

| Extension | How without Spark changes |
|---|---|
| New workflow | Add recipe + tests |
| New intent | Taxonomy + classifier labels + recipe map |
| New Spark kind (e.g. transcribe) | New `SparkClient` method + capability + recipe when Spark ships producer |
| Free-form agents | LLM planner behind eval gate; still emits SIL DAG ops |
| Desktop local-first | Same ports; RunStore/MemoryPort implementations move |
| Multi-agent | Multiple SIL runs with shared parent budget |

---

## 27. Implementation roadmap

Suggested tree (design only): `projects/shinrai/intelligence/` (Python or TS —
[OAD-P4-5](#oad-p4-5--sil-implementation-language)).

### P4-M1 — Request Analyzer

| | |
|---|---|
| **Objective** | Normalize ingress into `AnalyzedRequest` |
| **Architecture** | L1 analyzer; no Spark calls |
| **Modules** | `sil/analyze/`, DTOs, validators |
| **APIs** | Internal; optional `POST /intel/v1/analyze` debug |
| **Tests** | Product/tenant fail-closed; attachment feature extraction; locale |
| **Acceptance** | Golden fixtures for chat/doc/ocr/search envelopes |
| **Risks** | Over-coupling to FE shapes — keep DTO stable |

### P4-M2 — Intent Classification

| | |
|---|---|
| **Objective** | Intent taxonomy + hybrid classifier |
| **Architecture** | Rules ∪ optional Spark `fast` structured generate |
| **Modules** | `sil/intent/`, prompts, eval set |
| **APIs** | `POST /intel/v1/classify` |
| **Tests** | Labeled corpus EN/JA; OR-bias web/ground cases |
| **Acceptance** | ≥ heuristic baseline on labeled set; no digest selection |
| **Risks** | Classifier latency; over-trigger retrieval |

### P4-M3 — Capability Registry

| | |
|---|---|
| **Objective** | Declarative capabilities + product filters |
| **Architecture** | Registry load/validate; Intent→CapabilityPlan |
| **Modules** | `sil/capabilities/*.yaml`, resolver |
| **APIs** | Internal resolve API |
| **Tests** | Unknown capability fail; edu cannot see corp tools |
| **Acceptance** | All v1 intents map to plans; degrade_to validated |
| **Risks** | Registry sprawl — keep capability count intentional |

### P4-M4 — Workflow Planner

| | |
|---|---|
| **Objective** | CapabilityPlan → versioned recipes → DAG |
| **Architecture** | Recipe catalog; static compilers |
| **Modules** | `sil/recipes/`, `sil/plan/` |
| **APIs** | Plan preview in run events |
| **Tests** | Snapshot DAGs per intent; param binding |
| **Acceptance** | chat/rag/doc/ocr/search/tool recipes compile |
| **Risks** | Premature free-form LLM DAGs |

### P4-M5 — Execution Graph / DAG Executor

| | |
|---|---|
| **Objective** | Execute DAG with budgets, cancel, retries |
| **Architecture** | Executor + RunStore + SparkClient stub |
| **Modules** | `sil/exec/`, `sil/spark_client/` |
| **APIs** | `POST /intel/v1/runs` (+ events) |
| **Tests** | Topological exec; cancel; retry; parallel map |
| **Acceptance** | Deterministic fixture DAG completes; cancel stops work |
| **Risks** | Leaking Spark internals into nodes |

### P4-M6 — Context Builder

| | |
|---|---|
| **Objective** | Budgeted bilingual context assembly + fences |
| **Architecture** | Pure assembler used by recipes |
| **Modules** | `sil/context/` |
| **APIs** | Internal |
| **Tests** | Drop order; citation retention; UNTRUSTED fence |
| **Acceptance** | Overflow handling; JA/EN policy cases |
| **Risks** | Silent truncation of required evidence |

### P4-M7 — Tool Executor

| | |
|---|---|
| **Objective** | ToolPort with read + mint-only write policy |
| **Architecture** | Allowlists; moat mint integration; no side-effect land |
| **Modules** | `sil/tools/` |
| **APIs** | Via DAG `tool.invoke` |
| **Tests** | Mutation-proof: mint ≠ send; product walls |
| **Acceptance** | Email mint draft appears; approve still Core-only |
| **Risks** | Bypassing moat via “helpful” shortcuts |

### P4-M8 — Memory Layer

| | |
|---|---|
| **Objective** | Conversation + workspace + semantic ports |
| **Architecture** | MemoryPort adapters to product stores / GBrain memory |
| **Modules** | `sil/memory/` |
| **APIs** | Internal nodes `memory.*` |
| **Tests** | Namespace isolation; summary triggers |
| **Acceptance** | Multi-turn recall without Spark persistence |
| **Risks** | Dual-write with Hermes SessionDB — migrate carefully |

### P4-M9 — Evaluation Framework

| | |
|---|---|
| **Objective** | Recipe/intent/citation/tool eval harness |
| **Architecture** | Offline corpora + live Spark optional profile |
| **Modules** | `sil/eval/`, testdata |
| **APIs** | CLI |
| **Tests** | CI CPU fixtures; GPU profile documented not required in PR CI |
| **Acceptance** | Baselines recorded for chat/rag/tool; regression gates |
| **Risks** | Eval flakiness on GPU contention |

### P4-M10 — Production Exit Gate

| | |
|---|---|
| **Objective** | End-to-end SIL on H200 beside Spark Phase-3 stack |
| **Architecture** | Full recipes: chat, RAG, OCR workflow, search, tool mint |
| **Modules** | `scripts/ci_phase4_exit_gate.sh` |
| **APIs** | All external SIL APIs stable |
| **Tests** | Hardware gate script + honesty/degrade drills |
| **Acceptance** | Listed workflows green; no Spark source diffs; moat intact; Edu⊥Corp intact |
| **Risks** | Scope creep into Spark “small fixes” — forbidden |

---

## 28. Final section

### 28.1 Complete component diagram

```mermaid
flowchart TB
  subgraph Ingress
    FE[FE / Desktop]
    BE[Core BE auth · product · moat land]
  end

  subgraph SIL["Shinrai Intelligence Layer"]
    AN[Analyzer]
    IN[Intent]
    CAP[Capability Registry]
    PL[Workflow Planner]
    EX[DAG Executor]
    CTX[Context Builder]
    RB[Response Builder]
    TR[Tool Router]
    MEM[Memory Ports]
    RC[Retrieval Port]
    SKC[Spark Client]
  end

  subgraph External
    SK[Spark /v1/*]
    GB[GBrain]
    ING[Ingest / product OCR]
    MOAT[Moat approve]
  end

  FE --> BE --> AN --> IN --> CAP --> PL --> EX
  EX --> CTX
  EX --> SKC --> SK
  EX --> RC --> GB
  EX --> TR
  EX --> MEM
  EX --> ING
  EX --> RB --> FE
  TR -->|mint only| BE
  BE --> MOAT
```

### 28.2 Data flow diagram

```mermaid
flowchart LR
  U[User utterance + attachments] --> AR[AnalyzedRequest]
  AR --> ID[IntentDecision]
  ID --> CP[CapabilityPlan]
  CP --> DAG[ExecutionDAG]
  DAG --> RS[RunState]
  RS --> SP[Spark requests]
  RS --> RT[Retrieval hits]
  RS --> TL[Tool results]
  RS --> MX[Memory facts]
  SP & RT & TL & MX --> CTX[Context window]
  CTX --> GEN[Generate stream]
  GEN --> OUT[Frames + citations + drafts]
```

### 28.3 Sequence diagrams

#### Chat

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant SK as Spark
  U->>SIL: chat message
  SIL->>SIL: intent=chat → recipe chat.simple
  SIL->>SK: /v1/generate
  SK-->>SIL: tokens
  SIL-->>U: stream
```

#### Document QA

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant GB as GBrain
  participant SK as Spark
  U->>SIL: question + doc_ids
  SIL->>GB: scoped search
  opt need dense
    SIL->>SK: /v1/embed
    SIL->>SK: /v1/rerank
  end
  SIL->>SK: /v1/generate grounded
  SIL-->>U: answer + citations
```

#### OCR (product workflow)

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant OCR as Product OCR
  participant SK as Spark
  U->>SIL: image/PDF extract
  SIL->>OCR: product.ocr
  OCR-->>SIL: text/chunks
  opt summarize
    SIL->>SK: /v1/generate
  end
  SIL-->>U: text (+ optional summary)
```

#### RAG

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant SK as Spark
  participant GB as GBrain
  U->>SIL: knowledge question
  SIL->>SK: embed query
  SIL->>GB: hybrid search
  SIL->>SK: rerank
  SIL->>SK: generate
  SIL-->>U: grounded answer
```

#### Search

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant GB as GBrain
  U->>SIL: find X
  SIL->>GB: search (optional spark embed/rerank)
  SIL-->>U: ranked hits (no or light generate)
```

#### Tool call

```mermaid
sequenceDiagram
  participant U as User
  participant SIL as SIL
  participant SK as Spark
  participant TR as Tool Router
  participant BE as Core / Moat
  U->>SIL: send email please
  SIL->>SK: generate → tool_call mint_email
  SIL->>TR: mint-only tool
  TR-->>SIL: approval draft token meta
  SIL-->>U: approval_draft frame
  U->>BE: approve
  BE->>BE: verify + land
```

### 28.4 Recommended implementation order

```text
P4-M1 Analyzer
  → P4-M3 Capability Registry (can parallel M2)
  → P4-M2 Intent Classifier
  → P4-M4 Workflow Planner
  → P4-M5 DAG Executor + SparkClient
  → P4-M6 Context Builder
  → P4-M8 Memory (parallel with M6/M7)
  → P4-M7 Tool Executor (moat-critical)
  → P4-M9 Eval harness
  → P4-M10 H200 exit gate
```

Do **not** start free-form agent DAG synthesis before M9 baselines exist.

### 28.5 Critical architectural decisions (proposed defaults)

| ID | Decision | Default proposal |
|---|---|---|
| D1 | Spark is black box | **Accepted** — public `/v1/*` only |
| D2 | Planning above Spark | **Accepted** — SIL owns intent→DAG |
| D3 | Moat outside SIL execution | **Accepted** — mint-only tools |
| D4 | Static recipes in v1 | **Proposed** — LLM DAGs later |
| D5 | Product OCR ≠ Spark OCR | **Proposed** — separate capabilities |
| D6 | Retrieval fusion stays in GBrain | **Proposed** — Spark supplies embed/rerank compute |
| D7 | SIL does not modify Spark | **Accepted** |

### 28.6 Open questions (design review required)

#### OAD-P4-1 — SIL vs Hermes {#oad-p4-1--sil-vs-hermes}

| | |
|---|---|
| **Question** | Is SIL a new orchestrator that **replaces** Hermes turn loop, a **façade in front of** Hermes, or a **library used by** Core while Hermes remains the tool loop? |
| **Impact** | Module ownership, SessionDB migration, SSE frame compatibility |
| **Options** | (A) SIL replaces Hermes loop · (B) SIL plans, Hermes executes tools · (C) Dual-run strangler |
| **Recommendation** | **(C) strangler**: SIL owns recipes for RAG/OCR/search first; tool-heavy assistant turns keep Hermes until M7/M8 prove mint parity |

#### OAD-P4-2 — GBrain peers vs Spark for embed/rerank {#oad-p4-2--gbrain-peers-vs-spark-for-embedrerank}

| | |
|---|---|
| **Question** | When does GBrain stop calling `:8220/:8221` and use Spark via SIL/RetrievalPort? |
| **Impact** | Latency, admission coupling, deploy topology |
| **Recommendation** | Adapter with dual backend; cut over after M5 + measured parity |

#### OAD-P4-3 — Spark OCR vs product OCR {#oad-p4-3--spark-ocr-vs-product-ocr}

| | |
|---|---|
| **Question** | Which recipes may call Spark `/v1/ocr` in product paths? |
| **Impact** | User-visible quality; TRUST citations |
| **Recommendation** | Product paths use ingest/Unlimited-OCR; Spark OCR reserved for kind-generality / experimental recipes until a real OCR model manifest ships |

#### OAD-P4-4 — Static recipes vs LLM-planned DAGs {#oad-p4-4--static-recipes-vs-llm-planned-dags}

| | |
|---|---|
| **Question** | When may the planner emit free-form DAGs? |
| **Recommendation** | After P4-M9 baselines; require schema validation + budget caps + eval gate |

#### OAD-P4-5 — SIL implementation language {#oad-p4-5--sil-implementation-language}

| | |
|---|---|
| **Question** | TypeScript in Core vs new Python service vs desktop-local? |
| **Impact** | Team velocity, streaming, reuse of Conductor |
| **Recommendation** | Prefer **new Python service** `projects/shinrai/intelligence` for DAG clarity + Spark client affinity; Core remains auth/moat ingress — **ARB to confirm** |

#### OAD-P4-6 — Process placement (appliance topology)

| | |
|---|---|
| **Question** | Does SIL run on the GPU appliance host, CPU product plane, or desktop? |
| **Recommendation** | CPU product plane (or desktop local BE under local-first); GPU host runs Spark only |

#### OAD-P4-7 — API transport (SSE vs gRPC)

| | |
|---|---|
| **Question** | Native SIL streaming protocol for GA? |
| **Recommendation** | SSE for FE parity in P4; gRPC as native path per GPU OS — dual support at M10 |

---

## 29. Explicit non-goals (Phase 4)

- Any Spark scheduler / residency / ABI / transport / admission / cost-model change
- Replacing GBrain’s citation substrate
- Widening the frozen ApprovalActionKind union
- Cloud model providers
- Claiming product Unlimited-OCR equivalence to Spark OCR kind
- Phase 5 desktop state migration (referenced, not delivered here)

---

## 30. Stop condition

!!! success "Satisfied / waived (2026-08-02)"
    Pre-build stop condition required ARB ratification of §28.5–§28.6 **and** an
    explicit build brief. That gate was **closed** by
    [exit ARB Decision B](../architecture/sil-phase4-exit-arb-2026-08-02.md) §2
    (as-built OADs) + [spark-phase4-progress](spark-phase4-progress.md). A separate
    Build Brief file was **not** published; exit ARB replaces it.
    Forward work: [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md).

Historical text: This document was the Phase 4 **design deliverable**. It did not
authorize implementation until ARB/founder ratification of §28.5–§28.6 and an
explicit build brief. **Implementation later shipped and exit-ratified.**
