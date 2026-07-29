---
title: Engineering Orchestration — stage graph, artifact bus, rerun engine
date: 2026-07-29
tags:
  - factory
  - orchestration
  - cad
  - observability
  - kernel
---

# Engineering Orchestration — the stage graph, artifact bus and rerun engine

> **Status:** Built and tested (ADR-0007 Phase 4a). **Not yet driving the production
> pipeline** — the Factory `Stage` adapters and the cutover behind `FACTORY_ORCHESTRATOR=1`
> are Phase 4a′ and have not landed. `run_factory_fugu_pipeline` still runs its sequential
> body; nothing in production behaviour has changed.
> Gates green: `kernel/tests/test_orchestrator.py` **22/22**.
> **Date:** 2026-07-29 · Decided in [ADR-0007](../adr/0007-engineering-trace-observability.md) ·
> Companion to [Engineering Trace](engineering-trace-observability.md).

The [Engineering Trace](engineering-trace-observability.md) makes a run **explicable** — every
stage publishes what it understood and what it changed. This document covers the other half:
the layer that makes the pipeline **orchestrated** rather than merely sequential.

The distinction matters because three things a long function cannot do are exactly the three
things Factory needs:

1. **Prove its own dependency graph.** In a sequential body, "Feature Recognition consumes the
   extraction plan" is a comment. Here it is a declaration the runtime enforces — a stage that
   reads an artifact it did not declare raises.
2. **Rerun one stage.** *"The chamfer was lost at Feature Recognition — rerun only that"*
   requires knowing precisely what becomes stale. That set is **computed** from the graph, and
   shown to the operator before anything executes.
3. **Bound its own repairs.** The pipeline already self-corrects (`cad_j_repair`, shaft
   rebuild, L-profile repair) inside hidden `if` branches. As a declared retry, a repair
   becomes one extra attempt, capped, recorded, and attributable.

---

## Part 1 — The three modules

Orchestration is deliberately **kernel-level and dependency-free**: it knows nothing about
drawings, OCR or CAD. The API, the benchmark and the debug UI can therefore plan a rerun
without importing the heavy vision tree.

| Module | Owns | Lines of authority |
|---|---|---|
| [`stage_graph.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/stage_graph.py) | The artifact vocabulary, the ten `StageSpec` declarations, execution order, invalidation, `rerun_plan` | *What depends on what* |
| [`artifacts.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/artifacts.py) | `ArtifactBus`, `ScopedBus`, codecs, persistence | *What a stage may touch, and what survives a restart* |
| [`orchestrator.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/orchestrator.py) | `Stage` protocol, `StageContext`, `StageOutcome`, `EngineeringOrchestrator` | *When each stage runs, replays, skips, retries or aborts* |

The recording side — `trace.py` and `trace_store.py` — is documented in
[Engineering Trace](engineering-trace-observability.md) and is **write-only** here: the
orchestrator writes to the recorder and never reads it back to make a decision.

```mermaid
flowchart LR
  SG[stage_graph.py<br/>StageSpec · execution_order<br/>invalidation_set · rerun_plan]
  AB[artifacts.py<br/>ArtifactBus · ScopedBus<br/>codecs · persistence]
  OR[orchestrator.py<br/>EngineeringOrchestrator]
  TR[trace_store.py<br/>TraceRecorder]
  ST[Factory stages<br/>Phase 4a′ — not yet built]

  SG -->|declarations| OR
  AB -->|scoped views| OR
  OR -->|runs| ST
  OR -->|write-only| TR
  ST -->|get/set| AB
```

---

## Part 2 — The artifact vocabulary

Artifacts are the **only** channel between stages. Fourteen keys carry the entire pipeline.

| Key | Carries | Originated by |
|---|---|---|
| `source_doc` | document path + rendered page images | *seeded* (no producing stage) |
| `ocr_payload` | ingest sidecar payload (chunks / regions) | Drawing Understanding |
| `ocr_text` | flattened OCR / doc markdown text | Drawing Understanding |
| `doc_markdown` | Unlimited-OCR / PixelRAG markdown | Drawing Understanding |
| `source_pages` | read / unread page ledger | Drawing Understanding |
| `dispatch` | input classification (drawing / photo / …) | Drawing Understanding |
| `extraction_plan` | per-drawing extraction strategy | Mechanical Understanding |
| `part_family_estimate` | the designer's **estimate**, before parsing | Mechanical Understanding |
| `designer_brief` | manufacturing brief (26B genius) | Mechanical Understanding |
| `part_catalog` | multi-part sheet catalog | Mechanical Understanding |
| `part_family` | the deterministic parser's **verdict** | Feature Recognition |
| `features` | detected engineering features | Feature Recognition |
| `constraint_graph` | the constraint graph | Relationship & Constraint |
| `base_profile` | outline entity + extrude / revolve op | Base Feature |
| `sketch_ir` | the Engineering IR itself | Base Feature *(refined downstream)* |
| `dimensions` | dimensions bound to features | Dimension Assignment |
| `cad_plan` | workspace + operation tree | CAD Planning |
| `verify_report` | `verify.py`'s ruling | Mechanical Review |
| `cad_artifacts` | scad / cadquery / step / dxf / stl / preview | CAD Generation |
| `envelope` | HITL v2 EngineeringIR envelope | Operator Review |

!!! note "Estimate ≠ verdict"
    `part_family_estimate` and `part_family` are separate keys on purpose. The designer's
    guess (a model call, before the drawing is parsed) must never be mistaken for the
    deterministic parser's ruling, which is what the constraint graph actually consumes.
    Collapsing them would let a model opinion silently become geometry.

`StageContext.notes` exists for run-scoped state that is *not* an inter-stage artifact —
ingest errors, timing flags. It is deliberately **never** used to pass geometry between
stages; anything that shapes the IR goes through the bus, where it is declared and enforced.

---

## Part 3 — The stage graph

Each stage declares what it `requires` and `produces`. These are the only things the rerun
planner trusts, which is why the bus enforces them (Part 4) rather than taking them on faith.

| Stage | requires | produces | retryable | uses model |
|---|---|---|---|---|
| **Drawing Understanding** | `source_doc` | `ocr_payload`, `ocr_text`, `doc_markdown`, `source_pages`, `dispatch` | — | — |
| **Mechanical Understanding** | `ocr_text`, `source_pages` | `extraction_plan`, `part_family_estimate`, `designer_brief`, `part_catalog` | — | ✅ |
| **Feature Recognition** | `source_doc`, `ocr_text`, `ocr_payload`, `extraction_plan` | `features`, `part_family` | ✅ | ✅ |
| **Relationship & Constraint** | `ocr_text`, `part_family`, `features` | `constraint_graph` | — | — |
| **Base Feature** | `ocr_text`, `constraint_graph` | `base_profile`, `sketch_ir` | — | — |
| **CAD Planning** | `constraint_graph`, `source_pages` | `cad_plan` | — | — |
| **Dimension Assignment** | `ocr_payload`, `sketch_ir` | `dimensions`, `sketch_ir` | — | — |
| **Mechanical Review** | `sketch_ir`, `ocr_text` | `verify_report`, `sketch_ir` | — | ✅ |
| **CAD Generation** | `sketch_ir`, `cad_plan`, `verify_report` | `cad_artifacts` | — | — |
| **Operator Review (HITL)** | `sketch_ir`, `verify_report` | `envelope` | — | — |

!!! danger "`verify_report` is a requirement, not an ordering hint"
    CAD Generation **requires** `verify_report`. `verify.py` is the final authority, and CAD
    is never emitted from geometry it has not cleared. Previously only the hardcoded call
    order enforced that; now the graph refuses to schedule emit before the ruling exists.

`uses_model` is not decoration: a rerun of a model stage costs GPU time on the shared
workstation, and the rerun-plan API returns the flag so the UI can say so before the operator
commits.

### Originators, refiners, and why the distinction exists

```python
def _originates(sid, key):  # creates it
    return key in spec.produces and key not in spec.requires

def _refines(sid, key):     # reads it and writes it back
    return key in spec.produces and key in spec.requires
```

`sketch_ir` is the case that forces this. Base Feature **creates** it; Dimension Assignment
and Mechanical Review each **refine** it; CAD Generation consumes it. Modelling every producer
as a dependency of every consumer makes the two refiners mutually dependent — a cycle.
Refiners are instead chained in presentation order, which is exactly what the IR version chain
in the trace already records.

```mermaid
flowchart TD
  DU[Drawing Understanding]
  MU[Mechanical Understanding]
  FR[Feature Recognition]
  RC[Relationship & Constraint]
  BF[Base Feature]
  CP[CAD Planning]
  DA[Dimension Assignment]
  MR[Mechanical Review]
  CG[CAD Generation]
  HL[Operator Review]

  DU --> MU --> FR --> RC --> BF --> DA --> MR --> CG
  RC --> CP --> CG
  DU --> FR
  DU --> RC
  DU --> BF
  DU --> DA
  DU --> MR
  BF --> MR
  BF --> CG
  DA --> CG
  MR --> HL
  BF --> HL
  DA --> HL
```

---

## Part 4 — Execution order is not presentation order

`STAGE_ORDER` (in `trace.py`) is the order stages are **shown**, and the order the root-cause
report walks. The **data** order is the graph. They genuinely differ, and conflating them was
the first bug the enforced bus caught:

| # | Presentation (`STAGE_ORDER`) | Execution (`execution_order()`) |
|---|---|---|
| 1 | Drawing Understanding | Drawing Understanding |
| 2 | Mechanical Understanding | Mechanical Understanding |
| 3 | **Base Feature** | **Feature Recognition** |
| 4 | **Feature Recognition** | **Relationship & Constraint** |
| 5 | **Dimension Assignment** | **Base Feature** |
| 6 | **Relationship & Constraint** | **Dimension Assignment** |
| 7 | CAD Planning | CAD Planning |
| 8 | **CAD Generation** | **Mechanical Review** |
| 9 | **Mechanical Review** | **CAD Generation** |
| 10 | Operator Review | Operator Review |

On the deterministic Pipeline A lane the constraint graph is built **before** the base feature
(`parse_drawing_pages` → `build_constraint_graph` → `ir_from_constraints`), while the
presentation ladder puts Relationship & Constraint after Dimension Assignment because that
reads better in the UI. Sorting by presentation order would schedule Base Feature before its
own input existed.

`execution_order()` is therefore a **topological sort over the artifact graph, tie-broken by
`STAGE_ORDER`** — the graph is the authority, the ladder is the narrative. A declaration set
with no valid order raises `CyclicStageGraph` in the `EngineeringOrchestrator` constructor,
making it a build-time failure rather than a mid-run surprise.

A requirement no selected stage produces (`source_doc`) is treated as externally seeded and
does not constrain the order.

---

## Part 5 — The artifact bus

Before this module, `requires`/`produces` were assertions *about* the pipeline. Nothing
checked them, so a reordered pipeline would make the rerun planner confidently return a wrong
invalidation set — the worst possible failure, because it is silent.

### Scoping is the whole point

A stage never sees `ArtifactBus`. It receives a `ScopedBus` bound to its own declaration:

| Access | Result |
|---|---|
| `get(key)` where `key ∉ requires` | `UndeclaredRead` |
| `get(key)` where key declared but absent | `MissingArtifact` (or the supplied default) |
| `set(key, value)` where `key ∉ produces` | `UndeclaredWrite` |
| `has(key)` where `key ∉ requires` | `UndeclaredRead` — a probe is still an access |

`has()` raising rather than quietly returning `False` is deliberate: an undeclared probe that
answers "no" would let a stage silently branch on an artifact the graph does not know it
reads, which is precisely the drift being prevented.

The bus also records every `(stage, key)` read and write, so what a stage *actually* touched
can be audited against what it declared.

### Codecs, persistence, and honest opacity

Artifacts with a registered codec persist to `‹job_dir›/trace/artifacts/artifacts.json`
(written to a temp file and atomically replaced). The kernel registers its plain-data
vocabulary at import time; `source_doc` uses a path codec (stored as strings, restored as
`Path`); the vision layer registers its own dataclass-backed keys at import time, so the
kernel never imports vision.

A key with **no** codec is **opaque**: it lives in memory for the run but cannot be replayed.

!!! success "Opacity is a feature"
    An opaque artifact is not persisted and is not pretended to be. On a targeted rerun, a
    prefix stage whose declared outputs are not all restorable is **re-executed rather than
    skipped**. Serving a stale artifact as fresh is the one failure this layer must never
    allow, so the honest answer — "I cannot restore that, so I will run it again" — is the
    built-in one. `save()` also proves each value round-trips through `json.dumps` before
    accepting it; a codec that lies is dropped rather than corrupting the replay.

Persistence is best-effort throughout, like the trace itself: a failed save returns `False`
and never fails the job.

---

## Part 6 — The orchestrator

### The contracts

```python
@dataclass
class StageContext:
    job_id: str
    tenant_id: str | None
    product: str
    job_dir: Path | None
    config: dict[str, Any]

    artifacts: ScopedBus        # bound per stage by the orchestrator, before run()
    trace: StageRecorder        # write-only
    attempt: int = 1
    retry_hint: str | None = None
    notes: dict[str, Any]       # run-scoped state — never inter-stage geometry


class Stage(Protocol):
    id: StageId
    async def run(self, ctx: StageContext) -> StageOutcome: ...
    def applies(self, ctx: StageContext) -> bool: ...


@dataclass
class StageOutcome:
    status: StageStatus = StageStatus.PASS
    next_action: NextAction = NextAction.PROCEED
    terminal: Any = None            # set to end the run here
    retry_hint: str | None = None   # guidance carried into a rerun_self attempt


@dataclass
class OrchestratorResult:
    terminal: Any
    trace: EngineeringTrace
    bus: ArtifactBus
    executed: list[StageId]
    replayed: list[StageId]
    skipped: list[StageId]
    aborted_at: StageId | None
```

Every `StageOutcome` field is optional: a stage that only produces artifacts and says nothing
still yields a valid trace entry. `applies()` returns `False` when a stage is legitimately not
on this drawing's path — the VLM lane when Pipeline A has already cleared its confidence gate,
for instance — which records as `SKIPPED`, not `FAIL`.

Stages **wrap existing functions**. The orchestrator owns sequencing and contracts; it does
not reimplement extraction.

### The run ladder

```python
async def run(ctx, *, bus=None, recorder=None, only=None) -> OrchestratorResult
```

For each stage, in execution order:

1. **Replay?** On a targeted rerun, a stage outside the rerun set is replayed — but only when
   *every* declared output is actually back in the bus. Otherwise it falls through and
   executes.
2. **Bind the scope.** `ctx.artifacts = bus.scoped(stage.id, requires, produces)`.
3. **Requirements met?** A missing requirement records `BLOCKED` with
   `code="upstream_artifact_missing"` (bilingual EN/JA) and the stage is skipped — it does not
   crash.
4. **Applies?** `False` → recorded `SKIPPED` with a bilingual reason.
5. **Execute**, with bounded retry (Part 8).
6. **Stop?** `status=FAIL` with no terminal → `aborted_at` is set and the loop breaks.
   A non-`None` `terminal` ends the run with that value — the explicit form of the sequential
   body's early `return`s.

After the loop, the bus is persisted to `ctx.job_dir` if there is one.

!!! note "The caller owns `recorder.finish()`"
    `run()` returns `rec.trace`; it does not close the trace. The caller decides when the run
    is over — which is what lets a targeted rerun append attempts to an existing trace rather
    than starting a new one.

### Construction-time validation

The constructor rejects stages with no `StageSpec`, rejects duplicates, and sorts the given
stages topologically. A malformed pipeline fails at construction, not halfway through a
drawing.

### Cache keys

Each stage records a `cache_key`: a 16-hex-character SHA-256 over the run's
`input_fingerprint`, the stage id, and its sorted `requires`. Nothing consumes it as a cache
yet — it is recorded now so a rerun can show what changed, and so a future cache has a
fingerprint that already exists in historical traces.

---

## Part 7 — Targeted rerun

### The computed blast radius

`invalidation_set(stage)` is the transitive closure over dependency edges, excluding the stage
itself. It is **conservative by construction**: a stage consuming an artifact produced by
several stages is invalidated by any of them. Better one stage too many than one stale result
served as fresh.

| Rerun this stage | …and these rerun with it | …these replay from cache |
|---|---|---|
| Drawing Understanding | all nine downstream | — |
| Mechanical Understanding | all eight downstream | Drawing Understanding |
| Feature Recognition | Base Feature, Dimension Assignment, Relationship & Constraint, CAD Planning, CAD Generation, Mechanical Review, HITL | Drawing Understanding, Mechanical Understanding |
| Relationship & Constraint | Base Feature, Dimension Assignment, CAD Planning, CAD Generation, Mechanical Review, HITL | the two Understanding stages, Feature Recognition |
| Base Feature | Dimension Assignment, CAD Generation, Mechanical Review, HITL | everything upstream + CAD Planning |
| Dimension Assignment | CAD Generation, Mechanical Review, HITL | everything upstream |
| CAD Planning | CAD Generation | everything else |
| Mechanical Review | CAD Generation, HITL | everything upstream |
| CAD Generation | — | everything upstream |
| Operator Review | — | everything upstream |

Rerunning Feature Recognition spares OCR and Mechanical Understanding — the two most expensive
stages — which was the actual requirement.

### The stale-key rule that makes it work

A rerun drops an artifact only when **every** stage that produces it is re-running.

!!! warning "Why the naive version silently defeats targeted rerun"
    `sketch_ir` is produced by Base Feature, Dimension Assignment **and** Mechanical Review.
    Rerunning only Mechanical Review must keep the version Dimension Assignment left behind —
    that value is Mechanical Review's *input*. Dropping every key the rerun set touches would
    delete it and force the whole upstream chain to re-execute, quietly turning a targeted
    rerun back into a full run while still reporting success.

### It survives a process restart

`ArtifactBus.load(job_dir)` restores the persisted bus, so a rerun requested minutes or days
later replays from disk. Keys with no codec are dropped rather than guessed, which routes back
to the re-execute path in Part 5. This is pinned by
`test_rerun_survives_a_process_restart_via_the_persisted_bus`.

### API surface

```
GET /jobs/{id}/trace/rerun-plan?stage=feature_recognition          ← shipped (planning only)
  → 200 {
      "stage": "feature_recognition",
      "plan": {
        "rerun":    ["feature_recognition", "base_feature", "dimension_assignment",
                     "relationship_constraint", "cad_planning", "cad_generation",
                     "mechanical_review", "hitl"],
        "replayed": ["drawing_understanding", "mechanical_understanding"],
        "skipped":  []
      },
      "requires": ["source_doc", "ocr_text", "ocr_payload", "extraction_plan"],
      "produces": ["features", "part_family"],
      "uses_model": true,
      "fused_with": [],
      "estimated_saved_ms": 640000
    }

POST /jobs/{id}/trace/rerun    {"stage": "…", "hint": "…"}         ← blocked on Phase 4a′
```

The endpoint returns `409` for a stage that did not run on this job, and `400` for an unknown
stage id. `rerun_plan(stage, completed=…)` reports stages outside `completed` as `skipped`
rather than silently promising them.

!!! warning "Planner ≠ executor"
    The invalidation set, the contract and the saved-time estimate ship now, and the debug UI
    shows them before it would run anything. The **engine** to execute a rerun is built and
    tested. What is missing is the Factory stage adapters it would drive — so the HTTP route
    stays unwired and the UI says "planning only". Nobody can mistake a plan for a run.

---

## Part 8 — Bounded self-correction

A stage returning `next_action=RERUN_SELF` with a `retry_hint` is rerun **once**, and only if
its spec sets `retryable=True`. The cap is `FACTORY_TRACE_MAX_ATTEMPTS` (default `2`, floored
at 1). Today only Feature Recognition is retryable.

Both attempts are kept as separate `StageTrace` entries, so they can be diffed. The retry hint
is recorded on the second attempt as a `heuristic` reasoning note, bilingually. A stage that
keeps asking is still capped — pinned by
`test_retry_is_capped_even_when_the_stage_keeps_asking`.

This does not add a retry loop to Factory. It promotes the repair behaviour the pipeline
*already has* — `cad_j_repair`, shaft rebuild, L-profile repair — from a hidden `if` into a
declared, bounded, attributable event. Those repairs still run inline today; the cutover moves
them.

---

## Part 9 — Fail-closed, unchanged

The sacred invariants survive the control-flow rewrite intact:

- **An unexpected exception aborts the run**, exactly as the sequential pipeline did:
  `status=FAIL`, `next_action=ABORT`, no IR mutation, job → `pipeline_failed`. The recorder
  captures it and re-raises; the orchestrator decides what a failed stage means.
- **The trace is write-only.** No orchestration decision reads a stage's self-reported
  confidence. It cannot soften `verify.py`, job readiness, or the HITL `validated_projection`.
- **Trace and bus failure never fail the job.** Both persistence layers swallow I/O errors.
- **OCR owns numbers · kernel owns coordinates · vision owns topology.** The orchestrator
  moves references between stages; it never introduces geometry, and never a bbox.
- **A blocked stage blocks.** A missing upstream artifact is `BLOCKED`, not a best-effort
  guess at what the artifact might have contained.

---

## Part 10 — On disk

```
‹job_dir›/trace/
├── trace.json                 # the EngineeringTrace (stages, ir_versions, report)
├── events.jsonl               # append-only per-stage event log
├── ir/‹sha256›.json           # content-addressed IR snapshots
└── artifacts/artifacts.json   # the persisted bus — what a rerun replays from
```

---

## Part 11 — Adding a stage

1. **Declare the artifacts.** Add any new key to `stage_graph.py` and register a codec in
   `artifacts.py` — or knowingly leave it opaque, accepting that its producer will always
   re-execute on a rerun.
2. **Add the `StageSpec`.** `requires`/`produces` must be exact. They are load-bearing: the
   bus enforces them at runtime and the rerun planner trusts them completely.
3. **Place it in `StageId`/`STAGE_ORDER`** if it is a new domain, with bilingual names in
   `STAGE_NAMES`. Presentation order only — execution order is derived.
4. **Implement the `Stage`**: `id`, `async run(ctx)`, `applies(ctx)`. Read and write **only**
   through `ctx.artifacts`. Report via `ctx.trace`; never read from it.
5. **Set `retryable`** only if the stage can meaningfully use a `retry_hint`, and
   **`uses_model`** if it calls the genius or a VLM, so the UI can price a rerun.
6. **Test the graph, not just the stage.** `execution_order()` must stay acyclic and
   `invalidation_set()` must match what the rerun plan promises.

See also [Adding a pipeline](../developers/adding-pipeline.md).

---

## Tests

`kernel/tests/test_orchestrator.py` — **22 passing**. A fake pipeline honours the real
`STAGE_SPECS`, so the tests exercise the shipped graph rather than a convenient fiction.

| Area | Pinned behaviour |
|---|---|
| Bus enforcement | undeclared read / write / probe each raise a distinct error; declared-but-absent is distinguishable from undeclared; reads and writes are audited |
| Codecs | codec-backed artifacts round-trip; opaque artifacts are not persisted; every kernel key used by a spec is persistable |
| Execution | topological order; terminal stops the run; exception aborts fail-closed; not-applicable skips rather than fails; missing upstream blocks rather than crashes |
| Retry | bounded; both attempts kept; non-retryable never retries; capped when the stage keeps asking |
| Construction | duplicate or unknown stages rejected |
| Rerun | prefix replays and the rest reruns; stale outputs dropped; unrestorable prefix re-executes; survives a process restart; `replay_set` matches the published `rerun_plan` |

---

## Honest limits

- **It drives nothing in production.** The Factory `Stage` adapters wrapping `ingest_sketch`,
  `parse_drawing_pages`, `build_constraint_graph`, `ir_from_constraints`, `merge_sketch_ir`,
  `verify_sketch_ir` and `emit_*` do not exist yet. This is the highest-blast-radius change in
  the plan — it rewrites the control flow carrying the TRUST law and every verified gate —
  and it is deliberately staged after observability, so that when the cutover lands there is
  already a per-stage record to prove the new control flow produces identical geometry.
- **Three stages are fused on the VLM/EUD lane.** Base Feature, Feature Recognition and
  Dimension Assignment are genuinely one implementation there. `StageSpec.fused_with` declares
  it rather than the UI faking a split. Splitting them is Phase 6 and needs golden-emit
  byte-parity tests.
- **The rerun executor has no HTTP route.** Engine and planner ship; `POST /trace/rerun` waits
  on the adapters.
- **`cache_key` is recorded, not honoured.** There is no cache yet.
- **Conservative invalidation over-reruns.** A stage whose artifact has several producers is
  invalidated by any of them. That is the intended trade.
- **Not verified on the live workstation.** Local tests only; deployment and browser
  verification on a real drawing remain an open gate.

---

## Related

- [Engineering Trace — stage-attributable observability](engineering-trace-observability.md)
  — the recording side, the reviewer, and the debug UI
- [ADR-0007: Engineering Trace](../adr/0007-engineering-trace-observability.md) — the decision
- [ADR-0006: Engineering-feature IR](../adr/0006-engineering-feature-ir.md) ·
  [ADR-0002: SketchIR](../adr/0002-sketchir-intermediate-representation.md)
- [Engineering-Drawing Understanding](engineering-feature-understanding.md) ·
  [Factory pipeline](factory.md) · [CAD](cad.md)
- [Factory service](../services/factory.md) · [Factory API](../api/factory.md)
