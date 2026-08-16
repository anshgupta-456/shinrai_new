---
title: Phase 4 — Implementation Specification (SIL)
description: Milestone-by-milestone implementation specification for the Shinrai Intelligence Layer. As-built under exit ARB Decision B (2026-08-02). Historical milestone prose retained.
date: 2026-08-02
last_updated: 2026-08-02
status: as-built
authority: docs/implementation/spark-phase4-inference-orchestration-design.md
---

# Phase 4 — Implementation Specification

| Field | Value |
|---|---|
| Status | **AS-BUILT — ratified by exit ARB Decision B** ([sil-phase4-exit-arb](../architecture/sil-phase4-exit-arb-2026-08-02.md) §2) |
| Authority | Design + exit ARB as-built OADs (exit ARB wins on conflict) |
| Package | `projects/shinrai/intelligence/` · `shinrai-sil` **0.10.1** |
| Spark posture | **Black box** — public `/v1/generate|embed|rerank|ocr` and `/health*` only |
| Build brief | **Waived / replaced** by exit ARB + [spark-phase4-progress](spark-phase4-progress.md) |
| Non-goals | No Spark internals; no moat land; no GBrain citation substrate rewrite; no free-form LLM DAGs before M9 |

!!! success "Supersession (2026-08-02)"
    Pre-build status **SPECIFICATION — for build brief** is historical. Programme closed under
    [exit ARB Decision B](../architecture/sil-phase4-exit-arb-2026-08-02.md).
    Forward work: [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md).
    Milestone DoD checklists below remain useful as as-built evidence maps; open boxes
    are historical unless progress ledger still claims them open.

!!! note "Language placement (historical)"
    Paths follow the design’s recommended Python service layout — **selected and shipped**
    (OAD-P4-5). TypeScript-in-Core option was not taken.

---

## Global frozen assumptions (all milestones)

| Rule | Source |
|---|---|
| SIL must not modify Spark scheduler, residency, ModelManager, admission, cost models, ABI, transports | Design hard constraints |
| SIL consumes Spark only via public gateway | §20.2 |
| Moat land remains Core `POST /agent/approve`; SIL mint-only | §12, §20.3, D3 |
| Product OCR ≠ Spark OCR | §0.3, OAD-P4-3, D5 |
| Retrieval fusion stays in GBrain; embed/rerank compute targets Spark (dual adapter OK) | §10, D6 |
| Static recipes in v1; no free-form LLM DAGs until after M9 | §7.2, OAD-P4-4, D4 |
| `sil` must not import Hermes internals; tools via ToolPort | §2 import rule |
| Import rule: `sil → spark_client` only toward Spark | §2 |

---

## P4-M1 — Request Analyzer

### 1. Objective

Normalize product ingress into an immutable `AnalyzedRequest` (L1). Features only — no intent, no digests, no Spark calls.

### 2. Deliverables

- `sil` package skeleton + analyze module
- Validators fail-closed on missing tenant/product
- Optional debug analyze endpoint (or internal-only until M5)
- Golden fixtures: chat, doc, ocr, search envelopes

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/__init__.py` | Package |
| `sil/analyze/__init__.py` | Public analyze API |
| `sil/analyze/analyzer.py` | Normalize ingress → `AnalyzedRequest` |
| `sil/analyze/validators.py` | Tenant/product/locale/attachment checks |
| `sil/analyze/features.py` | Feature extraction helpers |
| `sil/dto/request.py` | `AnalyzedRequest`, attachment/feature DTOs |
| `sil/dto/session.py` | Session/auth context DTO passed from L0 |
| `sil/errors.py` | Fail-closed error types |
| `pyproject.toml` (intelligence) | Package metadata |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Core auth / product header / session (L0) | Supplies session context into analyzer; analyzer does not re-auth |
| Language/locale conventions from product | Locale field mapping only |

### 5. Existing modules that must NOT change

- Entire `projects/spark/`
- Moat / approvals / `actionExecutors`
- GBrain schema and citation substrate
- Hermes SessionDB / tool mint implementations
- ApprovalActionKind union

### 6. Public interfaces

- `analyze(ingress: IngressEnvelope, session: SessionContext) -> AnalyzedRequest`
- Optional: `POST /intel/v1/analyze` (debug) — design §27 M1

### 7. Internal interfaces

- `FeatureExtractor.extract(...)`
- `validate_session_context(...)` — fail closed

### 8. Required DTOs

| DTO | Fields (min) |
|---|---|
| `SessionContext` | `tenant_id`, `product`, `user_id`, auth scopes |
| `IngressEnvelope` | `message`, `locale`, `conversation_id`, `attachments[]`, `ui_surface`, explicit mode flags, budget hints |
| `AttachmentFeature` | `mime_family`, `size`, `doc_id?` |
| `AnalyzedRequest` | immutable: session + normalized message + features (`has_attachment`, `mime_family`, `query_length`, mode flags, prior summary pointer, budget hints) |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_MAX_ATTACHMENT_BYTES` | Feature gate / reject |
| `SIL_DEFAULT_LOCALE` | Fallback only after explicit miss policy |

### 10. Tests required

- Missing tenant → fail closed
- Missing product → fail closed
- Locale normalization EN/JA
- Attachment mime family extraction
- Golden fixtures: chat / doc / ocr / search envelopes
- Immutability of `AnalyzedRequest` (no post-hoc mutate)

### 11. Acceptance criteria

- Golden fixtures pass for chat/doc/ocr/search
- No Spark imports or network calls from analyze
- DTO stable (no FE-private field leakage)

### 12. Risks

- Over-coupling to FE shapes — keep DTO stable (design)
- Accidental intent decisions inside analyzer

### 13. Dependencies on previous milestones

- None

### 14. Estimated implementation order inside the milestone

1. Package skeleton + errors  
2. DTOs  
3. Validators  
4. Feature extraction  
5. `analyze()`  
6. Golden tests  
7. Optional debug route stub (wired fully at M5)

### 15. Definition of Done

Analyzer unit suite green; no Spark/Hermes imports; design L1 responsibilities covered; DTO documented.

### Files Added

```text
projects/shinrai/intelligence/pyproject.toml
projects/shinrai/intelligence/sil/__init__.py
projects/shinrai/intelligence/sil/errors.py
projects/shinrai/intelligence/sil/dto/__init__.py
projects/shinrai/intelligence/sil/dto/request.py
projects/shinrai/intelligence/sil/dto/session.py
projects/shinrai/intelligence/sil/analyze/__init__.py
projects/shinrai/intelligence/sil/analyze/analyzer.py
projects/shinrai/intelligence/sil/analyze/validators.py
projects/shinrai/intelligence/sil/analyze/features.py
projects/shinrai/intelligence/tests/analyze/test_analyzer.py
projects/shinrai/intelligence/tests/analyze/fixtures/*.json
```

### Files Modified

```text
(none required in Core/Spark for M1; optional later Core proxy at M5)
docs/implementation/spark-phase4-progress.md   # progress ledger only, if maintained
```

### Files Unchanged

```text
projects/spark/** (entire tree)
projects/shinrai/agents/** (mint/moat)
projects/shinrai/brain/** (GBrain)
projects/shinrai/BE/src/routes/approvals.ts
moat / ApprovalActionKind
```

### Architecture Impact

Introduces L1 only. No execution, no routing side effects.

### Public APIs

`analyze(...)`; optional `POST /intel/v1/analyze`.

### Internal APIs

Feature extractor + validators.

### Tests

See §10 above.

### Acceptance Criteria

See §11 above.

### Definition of Done

See §15 above.

---

## P4-M2 — Intent Classification

### 1. Objective

Map `AnalyzedRequest` → `IntentDecision` using taxonomy v1 + hybrid classifier (rules ∪ optional Spark `fast` structured generate ∪ OR-bias). Never select digests.

### 2. Deliverables

- Intent enum + decision DTO
- Deterministic gates + heuristic OR-bias
- Optional Spark-backed structured classify (behind port; stub until SparkClient in M5)
- `POST /intel/v1/classify`
- EN/JA labeled eval set

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/intent/__init__.py` | Public classify API |
| `sil/intent/taxonomy.py` | Intent union v1 |
| `sil/intent/rules.py` | Deterministic gates (mime, UI mode, product route) |
| `sil/intent/heuristics.py` | Web/ground OR-bias heuristics |
| `sil/intent/classifier.py` | Hybrid `classify()` |
| `sil/intent/prompts.py` | Structured JSON classify prompt for `fast` |
| `sil/dto/intent.py` | `IntentDecision` |
| `sil/ports/spark.py` | Protocol stub for classify-only generate (implemented M5) |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Conductor-style OR-bias lesson (design §5.2) | Heuristic ∪ classifier OR |
| Product route / UI mode signals from L0 | Deterministic gates |

### 5. Existing modules that must NOT change

- Spark ABI / manifests
- Moat
- GBrain
- Analyzer contract from M1 (extend only via new fields if versioned)

### 6. Public interfaces

- `classify(req: AnalyzedRequest) -> IntentDecision`
- `POST /intel/v1/classify`

### 7. Internal interfaces

- `RuleGate.decide(req) -> PartialIntent | None`
- `HeuristicSignals.web_ground(req) -> {web, ground}`
- `StructuredClassifier.classify(req) -> IntentDecision` (uses SparkPort when available)

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `Intent` | `chat \| rag_qa \| doc_qa \| ocr_workflow \| search \| summarize \| code_assist \| multi_doc_reason \| tool_turn \| agent_plan \| unknown` |
| `IntentDecision` | `intent`, `confidence`, `evidence_tags[]`, `web_hint`, `ground_hint`, `source: rules\|heuristic\|spark_fast\|hybrid` |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_INTENT_USE_SPARK` | Enable structured classify via Spark `fast` |
| `SIL_INTENT_CONFIDENCE_CLARIFY` | Threshold → `unknown` / clarify |
| `SIL_MODEL_ALIAS_FAST` | Alias name only (not digest) |

### 10. Tests required

- Labeled corpus EN/JA
- OR-bias: heuristic web/ground not dropped when classifier unsure
- No digest fields in decision
- Deterministic gates beat ambiguous LLM for attachment MIME
- Fail soft: Spark down → heuristics/rules only
- Low confidence → `unknown` when retrieval/moat risk

### 11. Acceptance criteria

- ≥ heuristic baseline on labeled set (design)
- No digest selection
- Taxonomy covers all v1 intents

### 12. Risks

- Classifier latency; over-trigger retrieval (design)
- Calling genius instead of `fast` (violates §25)

### 13. Dependencies on previous milestones

- **P4-M1** (`AnalyzedRequest`)
- Soft dependency: SparkClient (M5) for live structured classify — ship with port stub / fake in M2

### 14. Estimated implementation order inside the milestone

1. Taxonomy + DTO  
2. Rules + heuristics  
3. Hybrid classifier without Spark  
4. Port protocol + fake  
5. Classify API + HTTP  
6. Labeled eval  

### 15. Definition of Done

Classify API + unit/eval suite green; no digests; OR-bias tests pass.

### Files Added

```text
projects/shinrai/intelligence/sil/intent/__init__.py
projects/shinrai/intelligence/sil/intent/taxonomy.py
projects/shinrai/intelligence/sil/intent/rules.py
projects/shinrai/intelligence/sil/intent/heuristics.py
projects/shinrai/intelligence/sil/intent/classifier.py
projects/shinrai/intelligence/sil/intent/prompts.py
projects/shinrai/intelligence/sil/dto/intent.py
projects/shinrai/intelligence/sil/ports/__init__.py
projects/shinrai/intelligence/sil/ports/spark.py
projects/shinrai/intelligence/sil/api/classify.py
projects/shinrai/intelligence/tests/intent/test_classifier.py
projects/shinrai/intelligence/tests/intent/test_or_bias.py
projects/shinrai/intelligence/testdata/intent/labeled_en_ja.jsonl
```

### Files Modified

```text
projects/shinrai/intelligence/sil/dto/__init__.py
(optional) Core reverse-proxy route for /intel/v1/classify — prefer defer to M5 gateway
```

### Files Unchanged

```text
projects/spark/**
moat / approvals / actionExecutors
GBrain fusion / citation substrate
```

### Architecture Impact

Adds L2. Still no DAG execution.

### Public APIs

`classify`; `POST /intel/v1/classify`.

### Internal APIs

RuleGate, HeuristicSignals, StructuredClassifier, SparkPort protocol.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M3 — Capability Registry

### 1. Objective

Declarative, product-filtered Capability Registry; expand Intent → `CapabilityPlan` (unordered set + constraints).

### 2. Deliverables

- YAML/JSON capability definitions with validators
- Resolver: Intent ∪ flags ∪ attachments ∪ memory policy − forbidden → plan
- `degrade_to` graph validation
- Intent→default capability map for all v1 intents

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/capabilities/__init__.py` | Public resolve API |
| `sil/capabilities/registry.py` | Load + validate registry |
| `sil/capabilities/planner.py` | Intent → CapabilityPlan |
| `sil/capabilities/schema.py` | Capability record schema |
| `sil/capabilities/catalog/*.yaml` | Declarative capabilities |
| `sil/dto/capability.py` | `Capability`, `CapabilityPlan`, constraints |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Product allowlist spirit (corp/edu/factory toolsets) | Product filters on capabilities |
| Design §5.1 default capability columns | Seed intent maps |

### 5. Existing modules that must NOT change

- Spark
- Moat land / ApprovalActionKind
- GBrain index format
- Factory eval `capability` heatmaps (different concept — do not merge)

### 6. Public interfaces

- `CapabilityRegistry.resolve(ids) -> Capability[]`
- `plan_capabilities(intent: IntentDecision, req: AnalyzedRequest) -> CapabilityPlan`

### 7. Internal interfaces

- `load_catalog(path) -> Catalog`
- `validate_degrade_graph(catalog)`
- `product_allows(product, capability_id) -> bool`

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `Capability` | `capability_id`, `requires[]`, `provides[]`, `constraints`, `degrade_to[]`, `products[]` |
| `PlanConstraints` | `max_tokens?`, `latency_class?`, `citation_required`, `moat_required`, … |
| `CapabilityPlan` | `capability_ids: set`, `constraints`, `forbidden_removed[]`, `flags_applied` |

Example capability ids from design: `embed`, `rerank`, `generate`, `product_ocr`, `spark_ocr`, `fts_search`, `web_research`, `mint_email`, `memory_recall`, `rag.hybrid_retrieve`, `gbrain.lexical_only`.

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_CAPABILITY_CATALOG_PATH` | Catalog directory |
| `SIL_CAPABILITY_REGISTRY_VERSION` | Pin for runs |

### 10. Tests required

- Unknown capability id → fail
- Edu cannot resolve corp-only capabilities (e.g. mint_email if edu-forbidden)
- All v1 intents map to plans
- `degrade_to` targets exist and are acyclic
- Attachment OCR flag adds `product_ocr` without adding `spark_ocr` by default (OAD-P4-3)

### 11. Acceptance criteria

- All v1 intents map to plans; degrade_to validated (design)

### 12. Risks

- Registry sprawl — keep count intentional (design)
- Conflating `spark_ocr` with `product_ocr`

### 13. Dependencies on previous milestones

- **P4-M1**, **P4-M2** (IntentDecision)
- Can start catalog YAML in parallel with M2 once Intent enum is frozen

### 14. Estimated implementation order inside the milestone

1. Schema + DTOs  
2. Catalog YAML (core set)  
3. Loader/validator  
4. Planner algorithm  
5. Product filter tests  
6. Intent map completeness  

### 15. Definition of Done

Registry load + plan_capabilities green; all intents covered; OCR separation tested.

### Files Added

```text
projects/shinrai/intelligence/sil/capabilities/__init__.py
projects/shinrai/intelligence/sil/capabilities/registry.py
projects/shinrai/intelligence/sil/capabilities/planner.py
projects/shinrai/intelligence/sil/capabilities/schema.py
projects/shinrai/intelligence/sil/capabilities/catalog/rag.hybrid_retrieve.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/spark.generate.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/spark.embed.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/spark.rerank.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/spark.ocr.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/product.ocr.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/gbrain.search.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/gbrain.lexical_only.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/memory.recall.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/web_research.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/mint_email.yaml
projects/shinrai/intelligence/sil/capabilities/catalog/fts_search.yaml
projects/shinrai/intelligence/sil/dto/capability.py
projects/shinrai/intelligence/tests/capabilities/test_registry.py
projects/shinrai/intelligence/tests/capabilities/test_planner.py
projects/shinrai/intelligence/tests/capabilities/test_product_filter.py
```

### Files Modified

```text
(none outside intelligence required)
```

### Files Unchanged

```text
projects/spark/**
projects/shinrai/brain/** (citation substrate)
moat / approvals
```

### Architecture Impact

Adds L3 Capability Planner inputs.

### Public APIs

Internal resolve/plan APIs (design: internal resolve API).

### Internal APIs

Catalog load, degrade validation, product filter.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M4 — Workflow Planner

### 1. Objective

Compile `CapabilityPlan` → versioned `WorkflowRecipe` → `ExecutionDAG` via static recipe catalog. Bind model aliases (not digests) and product tool allowlists.

### 2. Deliverables

- Recipe catalog for: `chat.simple`, `rag.hybrid_v1`, `doc.qa_v1`, `ocr.extract_v1`, `search.federated_v1`, `agent.tool_loop_v1`, `multi_doc.map_reduce_v1`
- Static compiler (no free-form LLM DAGs)
- Plan preview payload for run events
- ModelRouter alias table (config)

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/recipes/__init__.py` | RecipeCatalog |
| `sil/recipes/catalog/*.yaml` | Named DAG templates |
| `sil/recipes/schema.py` | Recipe/node schema |
| `sil/plan/__init__.py` | Planner entry |
| `sil/plan/compiler.py` | CapabilityPlan → ExecutionDAG |
| `sil/plan/bindings.py` | Alias + tool allowlist binding |
| `sil/routing/model_router.py` | Alias → Spark model ref (name/alias only) |
| `sil/dto/dag.py` | `WorkflowRecipe`, `DagNode`, `ExecutionDAG` |
| `sil/dto/plan_event.py` | Plan preview for events |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Design §7.1 / §8.1 node ops | Recipe vocabulary |
| Design §11 alias table | ModelRouter defaults |

### 5. Existing modules that must NOT change

- Spark (digest resolution stays Spark-side)
- Moat
- Free-form LLM DAG generators (forbidden until post-M9)

### 6. Public interfaces

- `RecipeCatalog.get(recipe_id, version) -> WorkflowRecipe`
- `plan_workflow(plan: CapabilityPlan, req, intent) -> ExecutionDAG`
- Plan preview included in future `plan` run events

### 7. Internal interfaces

- `select_recipe(intent, plan) -> (recipe_id, version)`
- `compile_recipe(recipe, params) -> ExecutionDAG`
- `ModelRouter.resolve_alias(alias) -> SparkModelRef` (alias string for Spark admit)

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `DagNode` | `node_id`, `op`, `deps[]`, `inputs`, `budget`, `degrade_alternate?`, `idempotency_key_template` |
| `ExecutionDAG` | `run_recipe_id`, `recipe_version`, `nodes[]`, `routing_snapshot`, `tool_allowlist` |
| `SparkModelRef` | `alias` only (never GGUF path) |
| `NodeOp` | Ops from design §8.1 |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_RECIPE_CATALOG_PATH` | Recipes dir |
| `SIL_MODEL_ALIASES` / `sil_model_routing.yaml` | genius/fast/embed/rerank/spark_ocr |
| `SIL_TOOL_ALLOWLIST_CORPORATE` etc. | Product tool allowlists |

### 10. Tests required

- Snapshot DAGs per intent
- Param binding (doc_ids, locale)
- Recipe compile fails if required capability missing
- `ocr.extract_v1` uses `product.ocr` not `spark.ocr` by default
- No digest literals in recipes
- Reject LLM-authored free DAG input if accidental API

### 11. Acceptance criteria

- chat/rag/doc/ocr/search/tool recipes compile (design)

### 12. Risks

- Premature free-form LLM DAGs (design)
- Hard-coding digests into recipes

### 13. Dependencies on previous milestones

- **P4-M1, M2, M3**

### 14. Estimated implementation order inside the milestone

1. DAG DTOs + node op enum  
2. Recipe schema + chat.simple  
3. Remaining recipes  
4. Compiler + recipe selection  
5. ModelRouter + allowlists  
6. Snapshot tests  

### 15. Definition of Done

All listed recipes compile from CapabilityPlans; snapshots stable; no digests.

### Files Added

```text
projects/shinrai/intelligence/sil/recipes/__init__.py
projects/shinrai/intelligence/sil/recipes/schema.py
projects/shinrai/intelligence/sil/recipes/catalog/chat.simple.yaml
projects/shinrai/intelligence/sil/recipes/catalog/rag.hybrid_v1.yaml
projects/shinrai/intelligence/sil/recipes/catalog/doc.qa_v1.yaml
projects/shinrai/intelligence/sil/recipes/catalog/ocr.extract_v1.yaml
projects/shinrai/intelligence/sil/recipes/catalog/search.federated_v1.yaml
projects/shinrai/intelligence/sil/recipes/catalog/agent.tool_loop_v1.yaml
projects/shinrai/intelligence/sil/recipes/catalog/multi_doc.map_reduce_v1.yaml
projects/shinrai/intelligence/sil/plan/__init__.py
projects/shinrai/intelligence/sil/plan/compiler.py
projects/shinrai/intelligence/sil/plan/bindings.py
projects/shinrai/intelligence/sil/routing/__init__.py
projects/shinrai/intelligence/sil/routing/model_router.py
projects/shinrai/intelligence/sil/routing/sil_model_routing.yaml
projects/shinrai/intelligence/sil/dto/dag.py
projects/shinrai/intelligence/sil/dto/plan_event.py
projects/shinrai/intelligence/tests/plan/test_compiler_snapshots.py
projects/shinrai/intelligence/tests/plan/test_ocr_product_vs_spark.py
projects/shinrai/intelligence/tests/plan/test_no_digests.py
```

### Files Modified

```text
(none outside intelligence)
```

### Files Unchanged

```text
projects/spark/**
moat / GBrain citation substrate
```

### Architecture Impact

Adds L4. Produces DAGs but does not execute them.

### Public APIs

`plan_workflow`; plan preview for events.

### Internal APIs

RecipeCatalog, compiler, ModelRouter.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M5 — Execution Graph / DAG Executor + SparkClient

### 1. Objective

Execute DAGs with budgets, cancel, retries, idempotency; introduce real `SparkClient` + `RunStore`; expose `POST /intel/v1/runs` (+ events, cancel, status).

### 2. Deliverables

- DAG Executor
- SparkClient for `/v1/generate|embed|rerank|ocr` + cancel + health
- RunStore persistence of RunState/node results
- External SIL run APIs (SSE transitional)
- Node handlers for Spark ops + control/fail/clarify; stubs for ports filled in M6–M8
- RetrievalPort interface + dual-adapter skeleton (legacy vs Spark) per OAD-P4-2

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/exec/__init__.py` | Executor |
| `sil/exec/executor.py` | Topo exec, budgets, cancel |
| `sil/exec/retries.py` | Design §14 policy |
| `sil/exec/handlers/*.py` | Per-op handlers |
| `sil/spark_client/__init__.py` | SparkClient |
| `sil/spark_client/client.py` | HTTP to Spark public APIs |
| `sil/spark_client/types.py` | Request/response/stream types |
| `sil/runstore/__init__.py` | RunStore port + impl |
| `sil/runstore/state.py` | RunState |
| `sil/api/runs.py` | `/intel/v1/runs*` |
| `sil/api/events.py` | SSE event stream |
| `sil/response/frames.py` | Event frame types (partial; full M6/M10) |
| `sil/ports/retrieval.py` | RetrievalPort protocol |
| `sil/ports/runstore.py` | RunStore protocol |
| `sil/dto/run.py` | RunStatus, NodeResult |
| `sil/app.py` / `main.py` | Service entry (CPU product plane) |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Spark gateway public routes | Consume only |
| Product durable-run concepts | Shape RunStore; do not modify Spark |
| Design failure/retry tables §13–§14 | Implement literally |

### 5. Existing modules that must NOT change

- **Entire Spark tree** (especially scheduler, residency, ModelManager, admission, cost, ABI, transports)
- Moat land path
- GBrain fusion algorithm (adapter only)

### 6. Public interfaces

| Endpoint | Purpose |
|---|---|
| `POST /intel/v1/runs` | Start run |
| `GET /intel/v1/runs/{id}/events` | SSE |
| `POST /intel/v1/runs/{id}/cancel` | Cancel |
| `GET /intel/v1/runs/{id}` | Status |

Lifecycle: analyze → classify → capability plan → workflow plan → persist skeleton → execute → events.

### 7. Internal interfaces

- `SparkClient.generate|embed|rerank|ocr|cancel|health`
- `Executor.run(dag, ctx) -> RunState`
- `RunStore.create|append_node|get|mark_*`
- `RetrievalPort.search|index_check` (stub/fake OK if full adapter later in M5/M9)
- Handler registry `op -> handler`

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `RunState` | `run_id`, recipe, nodes status, results, degraded flags, budgets consumed |
| `NodeResult` | `node_id`, `status`, `output`, `error`, `attempts`, `idempotency_key` |
| `SilEvent` | `run_started`, `intent`, `plan`, `node_started`, `node_finished`, `token`, `degraded`, `error`, `done`, … |
| Spark request wrappers | alias, payload, cancel token, idempotency key |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_SPARK_BASE_URL` | Spark gateway |
| `SIL_SPARK_MTLS_*` / identity | Per deploy (no secrets in git) |
| `SIL_MAX_NODE_RETRIES` | Budget |
| `SIL_MAX_RUN_WALL_CLOCK_S` | Budget |
| `SIL_MAX_SPARK_TOKENS` | Budget |
| `SIL_RUNSTORE_DSN` / path | Persistence |
| `SIL_RETRIEVAL_BACKEND` | `gbrain_legacy` \| `spark_via_sil` |

### 10. Tests required

- Topological execution order
- Cancel stops dependents + Spark cancel invoked
- Retry policy per node class
- Parallel map for independent nodes
- Deterministic fixture DAG completes
- SparkClient unit tests against mocked HTTP (no Spark internals)
- Idempotency dedupe at node boundary
- Mid-stream generate: no auto-retry

### 11. Acceptance criteria

- Deterministic fixture DAG completes; cancel stops work (design)
- No imports of `spark.*` internals

### 12. Risks

- Leaking Spark internals into nodes (design)
- Thundering-herd retries on 429
- Implementing land/send in executor

### 13. Dependencies on previous milestones

- **P4-M1 … M4**

### 14. Estimated implementation order inside the milestone

1. SparkClient + mocks  
2. RunState/RunStore  
3. Retry/cancel/budgets  
4. Executor core  
5. Spark op handlers  
6. Control handlers  
7. HTTP runs API + SSE  
8. Integration fixture DAG  

### 15. Definition of Done

Runs API executes fixture DAGs; cancel/retry tests green; SparkClient talks only to public URLs; zero Spark source diffs.

### Files Added

```text
projects/shinrai/intelligence/sil/exec/__init__.py
projects/shinrai/intelligence/sil/exec/executor.py
projects/shinrai/intelligence/sil/exec/retries.py
projects/shinrai/intelligence/sil/exec/handlers/__init__.py
projects/shinrai/intelligence/sil/exec/handlers/spark_generate.py
projects/shinrai/intelligence/sil/exec/handlers/spark_embed.py
projects/shinrai/intelligence/sil/exec/handlers/spark_rerank.py
projects/shinrai/intelligence/sil/exec/handlers/spark_ocr.py
projects/shinrai/intelligence/sil/exec/handlers/control.py
projects/shinrai/intelligence/sil/exec/handlers/context_assemble.py  # thin until M6
projects/shinrai/intelligence/sil/spark_client/__init__.py
projects/shinrai/intelligence/sil/spark_client/client.py
projects/shinrai/intelligence/sil/spark_client/types.py
projects/shinrai/intelligence/sil/runstore/__init__.py
projects/shinrai/intelligence/sil/runstore/state.py
projects/shinrai/intelligence/sil/runstore/sqlite_store.py
projects/shinrai/intelligence/sil/ports/retrieval.py
projects/shinrai/intelligence/sil/ports/runstore.py
projects/shinrai/intelligence/sil/api/__init__.py
projects/shinrai/intelligence/sil/api/runs.py
projects/shinrai/intelligence/sil/api/events.py
projects/shinrai/intelligence/sil/api/app.py
projects/shinrai/intelligence/sil/response/__init__.py
projects/shinrai/intelligence/sil/response/frames.py
projects/shinrai/intelligence/sil/dto/run.py
projects/shinrai/intelligence/sil/main.py
projects/shinrai/intelligence/tests/exec/test_topo.py
projects/shinrai/intelligence/tests/exec/test_cancel.py
projects/shinrai/intelligence/tests/exec/test_retry.py
projects/shinrai/intelligence/tests/exec/test_parallel.py
projects/shinrai/intelligence/tests/spark_client/test_client_mock.py
projects/shinrai/intelligence/tests/api/test_runs.py
```

### Files Modified

```text
(optional) projects/shinrai/BE reverse-proxy /intel/* → SIL
deploy/product compose — SIL service on CPU plane (not GPU host)
```

### Files Unchanged

```text
projects/spark/**   # FORBIDDEN to modify
moat land / approvals / actionExecutors
GBrain fusion.py (unless dual-backend later under OAD-P4-2 — prefer SIL adapter first)
```

### Architecture Impact

Activates L5 against Spark black box. Core remains L0 + moat.

### Public APIs

`/intel/v1/runs`, events, cancel, status (+ classify/analyze if not yet exposed).

### Internal APIs

SparkClient, Executor, RunStore, handler registry, RetrievalPort.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M6 — Context Builder

### 1. Objective

Pure, budgeted, bilingual context assembly with UNTRUSTED fences and citation-anchor retention (`citation_required`).

### 2. Deliverables

- Context Builder used by `context.assemble` nodes and generate prompts
- Layer order per design §9.1
- Drop-order policy §9.2
- Citation ladder inputs for Response Builder

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/context/__init__.py` | Public assemble API |
| `sil/context/builder.py` | Window assembly |
| `sil/context/budget.py` | Token budget + drop order |
| `sil/context/fences.py` | UNTRUSTED / policy fences |
| `sil/context/language.py` | JA/EN policy |
| `sil/dto/context.py` | `AssembledContext`, evidence blocks |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Product language policy (design reference) | Mirror chat language rules |
| GBrain citation metadata fields | Evidence sidecar shape |

### 5. Existing modules that must NOT change

- Spark
- Moat
- GBrain bbox/citation substrate semantics

### 6. Public interfaces

- `assemble_context(parts: ContextParts, budget: TokenBudget, policy: ContextPolicy) -> AssembledContext`

### 7. Internal interfaces

- `apply_drop_order(...)`
- `fence_untrusted(text) -> fenced`
- `retain_citation_anchors(...)`

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `ContextParts` | persona, fences, workspace_memory, conversation_window, evidence[], tool_results[], user_turn |
| `EvidenceBlock` | `[n]`, text, bbox/page/char metadata |
| `AssembledContext` | messages/windows, citation_map, truncated_flags |
| `ContextPolicy` | `citation_required`, locale, product |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_CONTEXT_TOKEN_BUDGET_DEFAULT` | Default budget |
| `SIL_CONTEXT_SUMMARY_TAIL_TURNS` | Conversation tail |

### 10. Tests required

- Drop order: oldest conversation → low-score chunks → memory fluff
- Never drop citation anchors when `citation_required`
- UNTRUSTED fence present for tool/doc/web text
- JA/EN policy cases
- Overflow → one rebuild path

### 11. Acceptance criteria

- Overflow handling; JA/EN policy cases (design)

### 12. Risks

- Silent truncation of required evidence (design)

### 13. Dependencies on previous milestones

- **P4-M5** (handler wiring); logically can develop pure builder in parallel after M1 DTOs, integrate at M5/M6

### 14. Estimated implementation order inside the milestone

1. DTOs  
2. Fences + language  
3. Budget/drop order  
4. Builder  
5. Wire `context.assemble` handler  
6. Tests  

### 15. Definition of Done

Builder unit suite green; executor uses builder for assemble nodes; citation retention proven.

### Files Added

```text
projects/shinrai/intelligence/sil/context/__init__.py
projects/shinrai/intelligence/sil/context/builder.py
projects/shinrai/intelligence/sil/context/budget.py
projects/shinrai/intelligence/sil/context/fences.py
projects/shinrai/intelligence/sil/context/language.py
projects/shinrai/intelligence/sil/dto/context.py
projects/shinrai/intelligence/tests/context/test_budget_drop_order.py
projects/shinrai/intelligence/tests/context/test_citation_retention.py
projects/shinrai/intelligence/tests/context/test_fences.py
projects/shinrai/intelligence/tests/context/test_language.py
```

### Files Modified

```text
projects/shinrai/intelligence/sil/exec/handlers/context_assemble.py
```

### Files Unchanged

```text
projects/spark/**
GBrain citation substrate
moat
```

### Architecture Impact

Cross-cutting L5/L6 input quality.

### Public APIs

Internal `assemble_context` (design: internal).

### Internal APIs

Budget, fences, language helpers.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M7 — Tool Executor (ToolPort)

### 1. Objective

`ToolPort` with read + mint-only write policy; product allowlists; never land side effects; surface `approval_draft` only.

### 2. Deliverables

- ToolPort + allowlist validation
- Read invoke path (UNTRUSTED fence)
- Mint-only write path (HMAC mint via existing Core/mint seam — no approve/land)
- `tool.invoke` handler
- Mutation-proof tests

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/tools/__init__.py` | ToolPort |
| `sil/tools/router.py` | Validate + dispatch |
| `sil/tools/allowlists.py` | Product allowlists |
| `sil/tools/read_adapter.py` | Read tools adapter |
| `sil/tools/mint_adapter.py` | Mint-only adapter |
| `sil/ports/tools.py` | Protocol |
| `sil/exec/handlers/tool_invoke.py` | DAG handler |
| `sil/dto/tools.py` | ToolCall, ToolResult, ApprovalDraftMeta |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Core internal read channel + mint path (design §20.3) | Adapters call them |
| Product toolset spirit | Allowlists |

### 5. Existing modules that must NOT change

- `POST /agent/approve` landing
- `actionExecutors` / moat verify
- ApprovalActionKind frozen union (no widen)
- Spark (tools must not use Spark for side effects)

### 6. Public interfaces

- `ToolPort.invoke_read(...)`
- `ToolPort.invoke_mint(...)` → draft meta only
- DAG op `tool.invoke`

### 7. Internal interfaces

- Schema validation
- Tenant/product binding (never from model alone)
- Fence read outputs

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `ToolCall` | `name`, `args`, `class: read\|mint` |
| `ToolResult` | `ok`, `fenced_payload`, `error?` |
| `ApprovalDraftMeta` | `draft_id` / frame fields — **no raw landing** |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_TOOL_READ_ENDPOINT` | Core read channel |
| `SIL_TOOL_MINT_ENDPOINT` | Mint seam |
| `SIL_TOOL_ALLOWLIST_*` | Per product |

### 10. Tests required

- Mutation-proof: mint ≠ send
- Edu ⊥ Corp tool walls
- Model cannot escalate allowlist
- Mint failure → no auto-retry (design §14)
- Read errors feed once then clarify/fail path

### 11. Acceptance criteria

- Email mint draft appears; approve still Core-only (design)

### 12. Risks

- Bypassing moat via “helpful” shortcuts (design)
- Importing Hermes internals (forbidden)

### 13. Dependencies on previous milestones

- **P4-M4** (allowlist binding), **P4-M5** (executor), **P4-M6** recommended for fencing tool results into context

### 14. Estimated implementation order inside the milestone

1. Protocols + DTOs  
2. Allowlists  
3. Read adapter  
4. Mint adapter  
5. Router + handler  
6. Mutation tests  

### 15. Definition of Done

Mint draft frame path proven; land still only via Core approve; no Spark side effects from tools.

### Files Added

```text
projects/shinrai/intelligence/sil/tools/__init__.py
projects/shinrai/intelligence/sil/tools/router.py
projects/shinrai/intelligence/sil/tools/allowlists.py
projects/shinrai/intelligence/sil/tools/read_adapter.py
projects/shinrai/intelligence/sil/tools/mint_adapter.py
projects/shinrai/intelligence/sil/ports/tools.py
projects/shinrai/intelligence/sil/exec/handlers/tool_invoke.py
projects/shinrai/intelligence/sil/dto/tools.py
projects/shinrai/intelligence/tests/tools/test_mint_not_send.py
projects/shinrai/intelligence/tests/tools/test_product_walls.py
projects/shinrai/intelligence/tests/tools/test_allowlist_escalation.py
```

### Files Modified

```text
(optional) Core exposes stable mint/read HTTP for SIL adapters — additive only; approvals unchanged
```

### Files Unchanged

```text
projects/shinrai/BE/src/routes/approvals.ts
projects/shinrai/BE/src/lib/actionExecutors.ts
moat HMAC verify/land
projects/spark/**
ApprovalActionKind union
```

### Architecture Impact

Enables `agent.tool_loop_v1` under OAD-P4-1 strangler (tools via port, not Hermes imports).

### Public APIs

Via DAG `tool.invoke` + approval_draft events.

### Internal APIs

ToolPort, allowlists, adapters.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M8 — Memory Layer

### 1. Objective

`MemoryPort` for conversation + workspace + semantic memory; `memory.recall` / `memory.write` nodes; no Spark persistence of memory.

### 2. Deliverables

- MemoryPort + adapters to product conversation store and GBrain `/memory/*`
- Explicit write policy (no silent model dumps)
- Namespace isolation tests
- Summary trigger policy for long windows

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/memory/__init__.py` | MemoryPort façade |
| `sil/memory/conversation.py` | Turns + rolling summary adapter |
| `sil/memory/workspace.py` | Workspace facts |
| `sil/memory/semantic.py` | GBrain semantic memory adapter |
| `sil/ports/memory.py` | Protocol |
| `sil/exec/handlers/memory_recall.py` | Node |
| `sil/exec/handlers/memory_write.py` | Node |
| `sil/dto/memory.py` | MemoryFact, ConversationWindow |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Product conversation store | Conversation adapter |
| GBrain `/memory/*` | Semantic/workspace substrate |
| Design §17–§18 | Behavior |

### 5. Existing modules that must NOT change

- Spark (no memory writes there)
- Hermes SessionDB growth (design: do not grow; migrate carefully — OAD-P4-1)
- GBrain doc RAG lane mixing without explicit nodes

### 6. Public interfaces

- `MemoryPort.recall_conversation|workspace|semantic`
- `MemoryPort.write_*` (explicit)
- DAG ops `memory.recall`, `memory.write`

### 7. Internal interfaces

- Namespace open fail-closed
- Summary trigger when window exceeds N
- Lane separation (semantic ≠ doc RAG)

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `ConversationWindow` | turns[], summary? |
| `MemoryFact` | key, value, product, tenant |
| `MemoryRecallResult` | blocks for Context Builder |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_MEMORY_SUMMARY_EVERY_N` | Rolling summary trigger |
| `SIL_GBRAIN_MEMORY_URL` | `/memory/*` base |
| `SIL_CONVERSATION_STORE_URL` / path | Product store |

### 10. Tests required

- Namespace isolation Edu ⊥ Corp
- Summary triggers
- Multi-turn recall without Spark persistence
- Write requires explicit node (no auto-write from generate)
- Fail soft when memory down → continue with flag (design §15)

### 11. Acceptance criteria

- Multi-turn recall without Spark persistence (design)

### 12. Risks

- Dual-write with Hermes SessionDB (design)
- Mixing semantic memory into doc RAG silently

### 13. Dependencies on previous milestones

- **P4-M5**; parallelizable with **M6/M7** (design §28.4)
- **M6** for injecting recall into context

### 14. Estimated implementation order inside the milestone

1. Port + DTOs  
2. Conversation adapter  
3. Semantic/workspace adapters  
4. Handlers  
5. Isolation + summary tests  

### 15. Definition of Done

Memory nodes work in fixture recipes; no Spark memory; isolation tests green.

### Files Added

```text
projects/shinrai/intelligence/sil/memory/__init__.py
projects/shinrai/intelligence/sil/memory/conversation.py
projects/shinrai/intelligence/sil/memory/workspace.py
projects/shinrai/intelligence/sil/memory/semantic.py
projects/shinrai/intelligence/sil/ports/memory.py
projects/shinrai/intelligence/sil/exec/handlers/memory_recall.py
projects/shinrai/intelligence/sil/exec/handlers/memory_write.py
projects/shinrai/intelligence/sil/dto/memory.py
projects/shinrai/intelligence/tests/memory/test_namespace_isolation.py
projects/shinrai/intelligence/tests/memory/test_summary_trigger.py
projects/shinrai/intelligence/tests/memory/test_no_spark_persistence.py
```

### Files Modified

```text
projects/shinrai/intelligence/sil/exec/handlers/__init__.py  # register handlers
(optional) product store additive read APIs for SIL — not SessionDB growth
```

### Files Unchanged

```text
projects/spark/**
GBrain doc index schema (use /memory/* as designed)
Hermes SessionDB source (no feature growth)
```

### Architecture Impact

Completes memory plane ports for recipes.

### Public APIs

Internal memory nodes.

### Internal APIs

MemoryPort adapters.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M9 — Evaluation Framework

### 1. Objective

Offline (+ optional live Spark) eval harness for recipes, intent, citations, tools; record baselines; CI CPU fixtures; GPU profile documented optional.

### 2. Deliverables

- `sil/eval` harness + CLI
- Corpora for chat / rag / tool
- Citation verify gate hooks
- Regression thresholds documented
- **No** free-form LLM DAG enablement until baselines exist

### 3. Exact modules to create

| Module | Role |
|---|---|
| `sil/eval/__init__.py` | Harness |
| `sil/eval/runner.py` | Run cases |
| `sil/eval/metrics.py` | Scores |
| `sil/eval/baselines.py` | Recorded baselines |
| `sil/eval/cli.py` | CLI |
| `sil/eval/profiles/cpu.yaml` | CI profile |
| `sil/eval/profiles/gpu_spark.yaml` | Optional H200 profile |
| `testdata/**` | Corpora |
| `sil/response/citation_ladder.py` | Verify before grounded claims (if not earlier) |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Intent labeled set from M2 | Expand |
| Design honesty/degrade flags | Eval assertions |

### 5. Existing modules that must NOT change

- Spark source
- Moat
- Enabling OAD-P4-4 free-form DAGs in this milestone

### 6. Public interfaces

- CLI: `sil-eval run --profile cpu|gpu_spark`
- Library: `run_suite(profile) -> Report`

### 7. Internal interfaces

- Case loaders
- Recipe executors under test doubles / live Spark

### 8. Required DTOs

| DTO | Fields |
|---|---|
| `EvalCase` | id, intent, input, expected |
| `EvalReport` | scores, regressions, baseline delta |

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_EVAL_PROFILE` | cpu / gpu |
| `SIL_EVAL_SPARK_BASE_URL` | Optional live |
| `SIL_EVAL_BASELINE_PATH` | Baselines |

### 10. Tests required

- CI CPU fixtures deterministic
- GPU profile documented; not required in PR CI (design)
- Regression gate fails on baseline drop
- Citation verify fail counter path

### 11. Acceptance criteria

- Baselines recorded for chat/rag/tool; regression gates (design)

### 12. Risks

- Eval flakiness on GPU contention (design)

### 13. Dependencies on previous milestones

- **P4-M1 … M8** (full stack for meaningful baselines)
- Partial suites may run earlier but M9 closes harness

### 14. Estimated implementation order inside the milestone

1. Case schema + corpora  
2. CPU runner + doubles  
3. Metrics + baselines  
4. CLI  
5. Optional GPU profile docs  
6. Citation/tool suites  

### 15. Definition of Done

CPU eval green in CI; baselines checked in; GPU profile documented; free-form DAGs still disabled.

### Files Added

```text
projects/shinrai/intelligence/sil/eval/__init__.py
projects/shinrai/intelligence/sil/eval/runner.py
projects/shinrai/intelligence/sil/eval/metrics.py
projects/shinrai/intelligence/sil/eval/baselines.py
projects/shinrai/intelligence/sil/eval/cli.py
projects/shinrai/intelligence/sil/eval/profiles/cpu.yaml
projects/shinrai/intelligence/sil/eval/profiles/gpu_spark.yaml
projects/shinrai/intelligence/sil/response/citation_ladder.py
projects/shinrai/intelligence/testdata/eval/chat.jsonl
projects/shinrai/intelligence/testdata/eval/rag.jsonl
projects/shinrai/intelligence/testdata/eval/tool.jsonl
projects/shinrai/intelligence/testdata/eval/baselines.json
projects/shinrai/intelligence/tests/eval/test_cpu_suite.py
```

### Files Modified

```text
projects/shinrai/intelligence/pyproject.toml  # console script
CI workflow (CPU eval job) — additive
```

### Files Unchanged

```text
projects/spark/**
moat
```

### Architecture Impact

Gates quality before M10; blocks free-form planners.

### Public APIs

Eval CLI.

### Internal APIs

Runner, metrics, baselines.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

## P4-M10 — Production Exit Gate

### 1. Objective

End-to-end SIL on H200 beside Spark Phase-3 stack: chat, RAG, OCR workflow, search, tool mint; honesty/degrade drills; stable external APIs; observability metrics; **no Spark source diffs**.

### 2. Deliverables

- `scripts/ci_phase4_exit_gate.sh` (+ companion runner)
- Full recipe E2E against live Spark
- MetricsPort emitting design §23 series
- Degraded-mode drills
- Moat + Edu⊥Corp intact proofs
- SSE primary; gRPC dual-support only if OAD-P4-7 ratified (document either way)
- Response Builder complete (citations, approval_draft, degraded, done)

### 3. Exact modules to create

| Module | Role |
|---|---|
| `scripts/ci_phase4_exit_gate.sh` | Hardware gate |
| `scripts/ci_phase4_exit_gate.py` | Orchestrates cases |
| `sil/observability/metrics.py` | MetricsPort impl |
| `sil/observability/tracing.py` | Run/node spans (no raw prompts) |
| `sil/response/builder.py` | Final Response Builder |
| `sil/retrieval/adapter.py` | Production RetrievalPort (GBrain + dual backend) |
| `sil/exec/handlers/gbrain_search.py` | If not completed earlier |
| `sil/exec/handlers/product_ocr.py` | Product OCR node |
| `docs/implementation/spark-phase4-progress.md` | Gate evidence (ledger) |

### 4. Existing modules that should be reused

| Existing | How |
|---|---|
| Spark Phase-3 H200 procedure | Same machine discipline |
| Design workflows §28.3 | Exit cases |
| GBrain search + product OCR APIs | Handlers |

### 5. Existing modules that must NOT change

- **Any Spark source** — “small fixes” forbidden (design M10 risk)
- Moat land
- ApprovalActionKind
- GBrain citation substrate replacement

### 6. Public interfaces

All external SIL APIs stable (§20.1):

- `/intel/v1/runs`, events, cancel, status, classify  
- Event set: run_started, intent, plan, node_*, token, citation, approval_draft, degraded, error, done

### 7. Internal interfaces

- MetricsPort: `sil_runs_total`, `sil_node_seconds`, `sil_degraded_total`, `sil_spark_calls_total`, `sil_tokens_out_total`, `sil_citation_verify_fail_total`
- Retrieval production adapter
- Response Builder merge streams + citation ladder

### 8. Required DTOs

- Final `SilEvent` union frozen for GA transitional SSE
- Degraded flags DTO (`dense_used`, `rerank_used`, …)

### 9. Configuration additions

| Key | Purpose |
|---|---|
| `SIL_METRICS_ENABLED` | Observability |
| Exit-gate env | `SIL_SPARK_BASE_URL`, GBrain URL, OCR URL, model aliases |
| `SIL_EXIT_GATE_RECIPES` | Case list |

### 10. Tests required

- Hardware gate script cases: chat, RAG, OCR (product), search, tool mint
- Honesty/degrade drills (rerank/embed down)
- Moat: mint then Core approve only
- Edu⊥Corp walls
- Assert `git diff` empty under `projects/spark` during gate
- p95 TTFT / e2e measured and recorded (design §25)

### 11. Acceptance criteria

- Listed workflows green; no Spark source diffs; moat intact; Edu⊥Corp intact (design)

### 12. Risks

- Scope creep into Spark “small fixes” — forbidden (design)
- Claiming Spark OCR == product OCR

### 13. Dependencies on previous milestones

- **All of P4-M1 … M9**

### 14. Estimated implementation order inside the milestone

1. Response Builder completion  
2. Retrieval + product OCR handlers productionize  
3. Metrics/tracing  
4. Exit-gate script + cases  
5. H200 run + evidence ledger  
6. Freeze API surface  

### 15. Definition of Done

Exit gate green on H200; progress doc updated with evidence; Spark tree untouched; Phase 4 implementation programme closed pending ARB sign-off.

### Files Added

```text
projects/shinrai/intelligence/scripts/ci_phase4_exit_gate.sh
projects/shinrai/intelligence/scripts/ci_phase4_exit_gate.py
# or repo-level:
scripts/ci_phase4_exit_gate.sh
scripts/ci_phase4_exit_gate.py
projects/shinrai/intelligence/sil/observability/__init__.py
projects/shinrai/intelligence/sil/observability/metrics.py
projects/shinrai/intelligence/sil/observability/tracing.py
projects/shinrai/intelligence/sil/response/builder.py
projects/shinrai/intelligence/sil/retrieval/__init__.py
projects/shinrai/intelligence/sil/retrieval/adapter.py
projects/shinrai/intelligence/sil/exec/handlers/gbrain_search.py
projects/shinrai/intelligence/sil/exec/handlers/gbrain_index_check.py
projects/shinrai/intelligence/sil/exec/handlers/product_ocr.py
projects/shinrai/intelligence/sil/exec/handlers/respond_stream.py
projects/shinrai/intelligence/tests/exit_gate/test_degrade_drills.py
docs/implementation/spark-phase4-progress.md
```

### Files Modified

```text
deploy/product/* (SIL service) — additive
mkdocs.yml (progress/spec nav) — docs only
Core proxy routes for /intel/* — additive strangler
```

### Files Unchanged

```text
projects/spark/**                 # MUST remain byte-clean of Phase 4 edits
moat land / ApprovalActionKind
GBrain citation substrate
```

### Architecture Impact

Closes Phase 4 programme at hardware gate. Does not start Phase 5.

### Public APIs

Stable `/intel/v1/*` surface.

### Internal APIs

MetricsPort, production RetrievalPort, Response Builder.

### Tests / Acceptance Criteria / Definition of Done

As §10–§15.

---

# Dependency Graph

```mermaid
flowchart TD
  M1[P4-M1 Analyzer]
  M2[P4-M2 Intent]
  M3[P4-M3 Capabilities]
  M4[P4-M4 Planner]
  M5[P4-M5 Executor + SparkClient]
  M6[P4-M6 Context]
  M7[P4-M7 Tools]
  M8[P4-M8 Memory]
  M9[P4-M9 Eval]
  M10[P4-M10 Exit Gate]

  M1 --> M2
  M1 --> M3
  M2 --> M3
  M3 --> M4
  M2 --> M4
  M4 --> M5
  M5 --> M6
  M5 --> M7
  M5 --> M8
  M6 --> M7
  M6 --> M8
  M7 --> M9
  M8 --> M9
  M6 --> M9
  M9 --> M10
```

---

# Critical Path

Shortest path to exit gate (design §28.4):

```text
M1 → M3 → M2 → M4 → M5 → M6 → M7 → M9 → M10
         ↘_____↗         ↘ M8 ↗
```

Critical path length (serial essentials):

```text
M1 → M2 → M3 → M4 → M5 → M6 → M7 → M9 → M10
```

(M8 can sit on critical path if memory is required for RAG baselines; otherwise parallel to M6/M7.)

---

# Parallel Work

| Wave | Can run simultaneously | Notes |
|---|---|---|
| Wave A | M1 alone | Foundation |
| Wave B | M2 ∥ early M3 catalog YAML | After Intent enum freeze; M3 planner needs M2 |
| Wave C | M6 pure builder ∥ M8 adapters ∥ M7 allowlist drafting | After M5 interfaces exist; integrate handlers when ready |
| Wave D | M9 CPU doubles while GPU profile docs written | After M6–M8 |
| Forbidden parallel | Free-form LLM DAG work ∥ any milestone | Blocked until post-M9 |
| Forbidden parallel | Spark internal “fixes” ∥ M5–M10 | Violates D1/D7 |

---

# Architectural Risks

| Risk | Design principle violated | Mitigation in spec |
|---|---|---|
| Editing Spark scheduler/residency/ABI/admission/cost/transports | Hard constraints, D1/D7 | Frozen Boundaries; M10 git-diff gate |
| SIL importing Hermes internals | §2 import rule | ToolPort adapters only |
| Tool handler calls approve/land or send | D3, §12 | Mutation tests; approvals unchanged |
| Recipes hard-code GGUF digests | §11 | Snapshot `test_no_digests` |
| Product path uses `spark.ocr` as Unlimited-OCR | OAD-P4-3, D5 | Default `ocr.extract_v1` → `product.ocr` |
| Free-form LLM DAGs before baselines | OAD-P4-4 | Compiler rejects; M9 gate |
| Dual agent loops (Hermes + SIL) without strangler plan | OAD-P4-1 | Strangler: SIL owns RAG/OCR/search first |
| Embedding/reranking only via silent GBrain rewrite of Spark | OAD-P4-2 | Dual RetrievalPort backend |
| Context drops citation anchors | §9.2 TRUST | Citation retention tests |
| Moat secret on Spark | §24 | Never configure MOAT on Spark client |
| Cloud providers in ModelRouter | §24, non-goals | Allowlist on-prem aliases only |
| Metrics include raw prompts | §23 | Trace allowlist |
| Growing Hermes SessionDB as SIL memory | §17 | MemoryPort → product/GBrain only |
| SIL on GPU host contending with Spark | OAD-P4-6 | Deploy SIL on CPU product plane |
| Widening ApprovalActionKind | Non-goals | Explicit unchanged |

---

# Frozen Boundaries

**Must remain untouched for the entire Phase 4 programme:**

```text
projects/spark/src/**                 # runtime internals
projects/spark/engine/**              # transports / ABI
projects/spark models manifests that change ABI semantics without SIL-only config
Spark scheduler, residency, ModelManager, admission, cost models, runner ABI, transports

Moat:
  HMAC sign/verify land path
  POST /agent/approve semantics
  actionExecutors sole land site
  ApprovalActionKind frozen union (no widen)

GBrain:
  Citation substrate (bbox/page/char) — no replacement
  Namespace isolation engraving

Product OCR engines:
  Not replaced by Spark OCR kind

Cloud inference providers:
  Forbidden in SIL router
```

**May be called but not forked into SIL:**

```text
Spark public gateway /v1/* and /health*
GBrain /search /index /memory/*
Core read channel + mint path
Core auth/product ingress (L0)
```

---

# Expected Final Repository Layout

After P4-M10 (design default — Python intelligence package):

```text
projects/shinrai/intelligence/
  pyproject.toml
  sil/
    __init__.py
    errors.py
    main.py
    dto/
      request.py
      session.py
      intent.py
      capability.py
      dag.py
      plan_event.py
      run.py
      context.py
      tools.py
      memory.py
    analyze/
      analyzer.py
      validators.py
      features.py
    intent/
      taxonomy.py
      rules.py
      heuristics.py
      classifier.py
      prompts.py
    capabilities/
      registry.py
      planner.py
      schema.py
      catalog/*.yaml
    recipes/
      schema.py
      catalog/*.yaml
    plan/
      compiler.py
      bindings.py
    routing/
      model_router.py
      sil_model_routing.yaml
    exec/
      executor.py
      retries.py
      handlers/
        spark_*.py
        context_assemble.py
        tool_invoke.py
        memory_*.py
        gbrain_*.py
        product_ocr.py
        control.py
        respond_stream.py
    spark_client/
      client.py
      types.py
    runstore/
      state.py
      sqlite_store.py
    context/
      builder.py
      budget.py
      fences.py
      language.py
    tools/
      router.py
      allowlists.py
      read_adapter.py
      mint_adapter.py
    memory/
      conversation.py
      workspace.py
      semantic.py
    retrieval/
      adapter.py
    response/
      frames.py
      builder.py
      citation_ladder.py
    observability/
      metrics.py
      tracing.py
    ports/
      spark.py
      retrieval.py
      runstore.py
      tools.py
      memory.py
    api/
      app.py
      runs.py
      events.py
      classify.py
    eval/
      runner.py
      metrics.py
      baselines.py
      cli.py
      profiles/
        cpu.yaml
        gpu_spark.yaml
  tests/
    analyze/ intent/ capabilities/ plan/ exec/ spark_client/
    api/ context/ tools/ memory/ eval/ exit_gate/
  testdata/
    intent/ eval/ analyze/fixtures/
  scripts/
    ci_phase4_exit_gate.sh
    ci_phase4_exit_gate.py

projects/spark/                    # UNCHANGED black box
projects/shinrai/BE/               # L0 + moat land; optional /intel proxy only
projects/shinrai/brain/            # GBrain index unchanged substrate
projects/shinrai/agents/           # mint tools called via adapters; no SIL import of hermes internals
docs/implementation/
  spark-phase4-inference-orchestration-design.md   # unchanged authority
  spark-phase4-implementation-spec.md              # this document
  spark-phase4-progress.md                         # gate evidence ledger
scripts/ci_phase4_exit_gate.sh                     # optional repo-root mirror
```

---

# Pre-Milestone Checklist

Use before starting **each** of P4-M1 … P4-M10:

## Gate A — Authority

- [ ] Phase 4 design remains the only architecture authority for this work
- [ ] This implementation spec section for the milestone has been read end-to-end
- [ ] OAD-P4-1/5/6 decisions ratified for any milestone that depends on them (M5+ for placement/language; M7+ for Hermes strangler)
- [ ] Explicit build brief exists for this milestone (design §30)

## Gate B — Frozen boundaries

- [ ] No changes planned under `projects/spark/`
- [ ] No moat land / ApprovalActionKind / actionExecutors changes planned
- [ ] No GBrain citation substrate rewrite planned
- [ ] No cloud providers in routing plan
- [ ] Product OCR and Spark OCR kept as separate capabilities

## Gate C — Dependencies

- [ ] All required previous milestones’ Definitions of Done are green
- [ ] Required DTOs from upstream milestones are stable (no silent field renames)
- [ ] Ports expected from upstream exist (or fakes agreed for parallel work)

## Gate D — Scope control

- [ ] Deliverables limited to this milestone’s list
- [ ] No free-form LLM DAG work (blocked until after M9)
- [ ] No “while we’re here” Spark performance tweaks
- [ ] File Added/Modified lists reviewed; unexpected paths removed from plan

## Gate E — Verification plan

- [ ] Tests listed for the milestone are scheduled
- [ ] Acceptance criteria mapped to concrete test names
- [ ] Definition of Done checklist copied into the PR/build brief
- [ ] For M10: H200 env vars + Spark health + “no spark diff” check prepared

## Gate F — Security

- [ ] Tenant/product fail-closed preserved
- [ ] UNTRUSTED fencing planned for any new tool/doc/web ingress
- [ ] Mint-only for writes; approve remains Core-only
- [ ] No moat secret configured into SparkClient

---

**STOP.** Implementation specification complete. No code generated. Design document unmodified.
