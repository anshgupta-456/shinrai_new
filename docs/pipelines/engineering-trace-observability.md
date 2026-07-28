---
title: Engineering Trace — stage-attributable observability
date: 2026-07-27
tags:
  - factory
  - vision
  - cad
  - observability
  - hitl
  - benchmark
---

# Engineering Trace — stage-attributable observability

> **Status:** Phases 1–3 implemented and gated. Phase 4a (orchestrator kernel: enforced
> artifact bus, `Stage` protocol, replay, targeted rerun, bounded self-correction) built and
> tested, but **not yet driving the pipeline** — the Factory stage adapters and cutover
> (4a′) are the open work. Phases 5–6 not started. See [Phasing](#phasing).
> Gates green: kernel + vision **296 tests**, trace API smoke **31 checks**, FE `tsc` + `next build`.
> **Date:** 2026-07-27 · Extends [ADR-0006](../adr/0006-engineering-feature-ir.md) ·
> Decided in [ADR-0007](../adr/0007-engineering-trace-observability.md).

Factory can tell you *that* a CAD model is wrong. It cannot tell you **where the first
incorrect engineering assumption entered**. This document is the audit of why, and the
design that fixes it.

The objective is **not** more LLM agents and **not** better CAD. It is: for any wrong
model, answer six questions from stored evidence —

1. What did the system think at every stage?
2. Where did the first incorrect engineering assumption occur?
3. Which orchestrator introduced the mistake?
4. Which information was lost?
5. Which stage should be improved?
6. Can only that stage be rerun?

---

## Part 1 — What actually runs today

The execution path, verified against source (not the diagram in the older docs):

```mermaid
flowchart TD
    A["POST /jobs<br/>api/main.py"] --> B["_run_upload_pipeline<br/>(background task)"]
    B --> C["_image_paths_for_job<br/>PDF → per-page PNG @200dpi"]
    C --> D["run_factory_fugu_pipeline<br/>vision/factory_pipeline.py — one 360-line function"]
    D --> E["_finalize_job_from_ir_inplace<br/>parse → emit → compile → render"]
    E --> F["_finalize_readiness<br/>draft | review_required | quote_ready"]

    subgraph D2["inside run_factory_fugu_pipeline"]
        direction TB
        D3["ingest_sketch → OCR payload"]
        D4["hybrid_doc_markdown → Unlimited-OCR / PixelRAG"]
        D5["source_pages gate · order-form fast path"]
        D6["plan_factory_extraction (conductor)<br/>plan_manufacturing_brief (designer)"]
        D7["run_pipeline_a: dispatch → parse_drawing_pages →<br/>constraint_graph → cad_workspace → ir_from_constraints →<br/>merge → verify → cad_j_repair → qa_drawing"]
        D8["EUD / one-shot VLM fallback (conf &lt; 0.72)"]
        D9["merge_sketch_ir · designer_fusion · hole_normalize"]
        D10["verify_sketch_ir · shaft rebuild · L-profile repair"]
        D11["_run_reverify_pass (26B QA)"]
        D12["_stamp_cad_j (reflection)"]
        D3 --> D4 --> D5 --> D6 --> D7 --> D8 --> D9 --> D10 --> D11 --> D12
    end
    D -.-> D2
```

### What observability already exists

More than the framing suggests — but all of it lands in **one place**, as terminal state:

| Signal | Where it lives today |
|---|---|
| Extraction plan (complexity, part family, page budget) | `ir.metadata.fugu.plan` |
| Doc lane + page counts | `ir.metadata.doc_markdown`, `metadata.source_pages` |
| Constraint graph | `ir.metadata.constraint_graph` |
| Evidence + facts + unresolved + next_action | `ir.metadata.cad_workspace` ([`CADWorkspace`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/cad_workspace.py)) |
| Deterministic verdict + issue codes | `ir.metadata.verify_report` |
| Drawing↔IR parity | `ir.metadata.qa_drawing`, `metadata.qa_reverify` |
| Latent construction plan + reflection | `ir.metadata.cad_j` ([`cad_j_planner.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/vision/cad_j_planner.py)) |
| Per-element provenance/status/history | `engineering_ir.json` envelope (ADR-0006 + HITL v2) |
| Per-stage status/latency/error | `shinrai_bench.records.StageResult` — **benchmark only** |

The raw material is largely present. What is missing is *structure*.

### The seven precise gaps

1. **Terminal state, not per-stage state.** Every writer targets the same
   `metadata.verify_report` key. `verify_sketch_ir` runs up to five times in one job
   (Pipeline A, post-repair, post-merge, shaft rebuild, operator PATCH). You can read the
   last verdict. The first four are overwritten and gone.
2. **No IR history.** `ir.json` is a single file, rewritten in place. The constraint-graph
   IR, the merged IR, the repaired IR, and the reverified IR are four different engineering
   claims. Only the last survives.
3. **No stage identity on mutations.** `merge_sketch_ir`, `apply_designer_fusion`,
   `normalize_holes_in_plate`, `repair_ir_from_verify` and `build_shaft_ir_from_ocr` all
   mutate the same dict. Nothing records who changed what.
4. **No reasoning or assumption capture.** `cad_j` is the sole reflection, and it is one
   terminal snapshot, reconstructed *after* the fact from the final IR — not what each
   stage believed while it ran.
5. **Failure codes say WHAT, never WHERE.** `feature_count_underfit` means "OCR implies more
   features than the IR carries". It does not say whether the parser missed them, the merge
   dropped them, or the VLM never saw the page.
6. **The only retry unit is the entire pipeline.** Re-running a 12-page complex drawing to
   re-test one feature-recognition change costs 12–30 minutes and burns the GPU on OCR that
   was already correct.
7. **The benchmark's stage attribution is inferred, not reported.** `SampleResult.terminal_stage`
   is decided by the benchmark's own three coarse wrappers (`ocr`, `vision_eud`, `factory`),
   because the product emits no stages of its own.

!!! quote "The tell"
    `verify.py` produces an honest verdict and `cad_workspace.py` already computes
    `task_understood` from evidence. Both were built with attribution in mind. They just had
    nowhere to publish it.

---

## Part 2 — Where the hooks fit

**The key finding: the stage boundaries already exist as function boundaries.** Eight of the
nine requested orchestrators map onto call sites that are already separate. Three are fused
into a single IR build. Nothing here requires a rewrite.

| # | Requested orchestrator | Exists today as | Status |
|---|---|---|---|
| 1 | **Drawing Understanding** | `ingest_sketch` + `hybrid_doc_markdown` + `_document_read_pages` + `dispatch.classify_input` | Real, uninstrumented |
| 2 | **Mechanical Understanding** | `plan_factory_extraction` + `plan_manufacturing_brief` + `infer_part_family` | Real, split across 3 calls, never merged into one verdict |
| 3 | **Base Feature** | profile + extrude inside `ir_from_constraints` / EUD `geometry` | **Fused** into IR build |
| 4 | **Feature Recognition** | EUD `geometry.entities` + `_normalize_vision_ir` + `SemanticFeature` carry | **Fused** with #3/#5 |
| 5 | **Dimension Assignment** | `merge_sketch_ir` (OCR owns numbers) + `_apply_dimensions` | **Fused** with #4 |
| 6 | **Relationship & Constraint** | `build_constraint_graph` + `relationships[]` (ADR-0006) | Real |
| 7 | **CAD Planning** | `build_cad_workspace` + `build_cad_j_reflection` + `resolve()` | Real, latent — never surfaced |
| 8 | **CAD Generation** | `emit_openscad` / `emit_cadquery` / `emit_dxf` + compile + render | Real |
| 9 | **Mechanical Review** | `verify_sketch_ir` + `qa_drawing_parity` + `qa_reverify` (26B) | Real per-check; **no cross-stage view** |
| 10 | **HITL** | EngineeringIR v2 envelope + `/elements` + `/validate` | Shipped |

So the work is five things, not a redesign:

1. A **trace bus** every stage writes to (Part 3).
2. A uniform **`Stage` protocol** wrapping the existing functions, with declared
   `requires`/`produces` (Part 4).
3. **Splitting the fused stages** #3/#4/#5 so they can be attributed and rerun independently
   — the one genuinely invasive change, flagged and staged last.
4. A **Mechanical Reviewer** that reads the *trace*, not the drawing (Part 5).
5. A **rerun planner** driven by the dependency graph (Part 6).

### The invariants this must not break

Non-negotiable, carried from `AGENTS.md` and ADR-0002/0006:

- OCR owns numbers · kernel owns coordinates · vision owns topology.
- SketchIR is the boundary; `verify.py` is the final authority.
- TRUST: no fabricated geometry, and the VLM never draws bboxes.
- Fail-closed: auth/approval/separation/readiness gates block on error.

Three rules follow, and they are the difference between observability and theater:

!!! danger "Trace rules"
    - **The trace is write-only.** No gate may read it. A stage's self-reported confidence
      must never soften `verify.py`, readiness, or the HITL projection.
    - **Trace failure never fails the job.** The recorder is best-effort, like
      `_try_clarify_preview`.
    - **The Reviewer is advisory.** It attributes blame. It cannot bless geometry, change
      readiness, or mutate IR.

---

## Part 3 — The Engineering Trace data model

One trace per job run, append-only, content-addressed.

```python title="kernel/factory_kernel/trace.py (shape)"
class EngineeringTrace:
    trace_id: str
    job_id: str
    tenant_id: str | None
    pipeline_sha: str | None
    input_fingerprint: str        # sha256(source bytes + selected_part_id + config hash)
    started_at: str; ended_at: str | None
    stages: list[StageTrace]      # append-only; reruns append, never overwrite
    ir_versions: list[IRVersion]  # IR_v1 … IR_vN
    report: EngineeringReport | None

class StageTrace:
    stage: StageId                # the 10-member enum
    attempt: int                  # 1-based; a rerun appends attempt 2
    status: pass | degraded | fail | skipped | blocked
    started_at; ended_at; duration_ms

    input:  StageIO               # {refs: [...], summary: {...}}  — refs, never blobs
    output: StageIO

    understanding: dict           # "what it understood" — typed per stage (Part 3.1)
    confidence: float | None
    confidence_basis: str         # HOW it was computed — mandatory, never a vibe

    reasoning:     list[ReasoningNote]   # {text_en, text_ja, kind: derivation|heuristic|model}
    assumptions:   list[Assumption]      # {code, statement_en/ja, basis, impact, reversible}
    uncertainties: list[Uncertainty]     # {code, statement, affected[], resolution}
    warnings:      list[Warning]         # {code, severity, message_en/ja} — reuses clarify codes

    ir_delta: IRDelta | None
    ir_version_before: int | None
    ir_version_after:  int | None

    evidence: list[EvidenceRef]   # {kind: ocr_span|bbox|page|constraint|past_job, page, bbox, text}
    model: ModelCall | None       # {backend, model_id, url, prompt_version, tokens, latency_ms}
    next_action: proceed | rerun_self | ask_operator | escalate | abort
    cache_key: str                # input fingerprint for targeted rerun

class IRVersion:
    version: int                  # 1-based
    stage: StageId                # producer
    attempt: int
    sha256: str                   # content address → identical IRs dedupe to one blob
    path: str                     # trace/ir/{sha256}.json

class IRDelta:
    added:    list[ElementRef]              # {collection, id, type}
    removed:  list[ElementRef]
    modified: list[FieldChange]             # {ref, path, before, after}
    counts_before / counts_after: dict      # per collection
```

### 3.1 The `understanding` block

The one stage-specific field — a typed payload per stage, so the debug UI can render it as
engineering, not JSON. Examples matching the requested stage outputs:

| Stage | `understanding` keys |
|---|---|
| Drawing Understanding | `units`, `views[]`, `projection`, `pages_read`, `pages_unread`, `doc_lane`, `document_type` |
| Mechanical Understanding | `part_type`, `estimated_process`, `complexity`, `mental_3d_interpretation`, `material` |
| Base Feature | `base_sketch` (rect/circle/polygon), `extrude_mm`, `basis` (which OCR span gave thickness) |
| Feature Recognition | `detected[]` (type, confidence, bbox, source), `missing[]`, `rejected[]` |
| Dimension Assignment | `bindings[]` (feature ← dimension, evidence), `unbound_dimensions[]`, `unbound_features[]` |
| Relationship & Constraint | `relationships[]`, `constraints[]`, `unresolved[]` |
| CAD Planning | `operation_tree`, `manufacturability`, `next_action` |
| CAD Generation | `operations[]`, `artifacts` (scad/step/dxf/stl), `geometry_metrics` |
| Mechanical Review | `verdicts{}`, `findings[]`, `earliest_root_cause` |

### 3.2 Why these choices

- **Content-addressed IR versions.** A stage that changes nothing links to the existing sha.
  A 6-version trace on a large drawing stays in the low hundreds of KB, not megabytes.
- **Refs, not blobs.** `input.refs` points at IR versions and artifact paths, so the trace
  ships in one API response at default verbosity.
- **`confidence_basis` is mandatory.** `"min(constraint_graph.confidence, qa_drawing.score)"`
  is a number you can act on. `"vlm_self_reported"` is explicitly labelled low-trust. A
  confidence with no stated derivation is the failure mode this whole design exists to
  prevent — so the schema refuses to store one.
- **Append-only, mirroring `element_events.jsonl`.** Rerunning a stage appends attempt 2 next
  to attempt 1, so you can diff two attempts of the same stage — that *is* the improvement
  loop.
- **Bilingual.** Every operator-facing string carries `_en` and `_ja` per the language policy.

### 3.3 Storage

Mirrors the existing HITL layout inside the already tenant-walled job dir:

```
{job_dir}/
  ir.json                    # unchanged — the legacy contract
  engineering_ir.json        # unchanged — HITL v2 envelope
  element_events.jsonl       # unchanged — HITL audit
  trace/
    trace.json               # EngineeringTrace (stages + report; IR by reference)
    ir/{sha256}.json         # content-addressed IR snapshots
    events.jsonl             # append-only stage events (crash-safe reconstruction)
```

Tenant isolation is inherited: `_load_job` already checks `tenant_id` before any job dir is
opened. No new wall, no new hole.

---

## Part 4 — Orchestration interfaces

!!! info "Kernel layer implemented; Factory stage adapters pending"
    **Built and tested** —
    [`artifacts.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/artifacts.py)
    (`ArtifactBus` + `ScopedBus` + codecs + persistence) and
    [`orchestrator.py`](https://github.com/jaishy0x/SHINRAI/blob/main/projects/shinrai/factory/kernel/factory_kernel/orchestrator.py)
    (`Stage` protocol, `StageContext`, `StageOutcome`, `EngineeringOrchestrator` with replay,
    targeted rerun and bounded self-correction). 22 tests, including a fake pipeline that
    honours the real `STAGE_SPECS`.

    **Not yet built** — the Factory `Stage` adapters that wrap `ingest_sketch`,
    `parse_drawing_pages`, `build_constraint_graph`, `ir_from_constraints`,
    `merge_sketch_ir`, `verify_sketch_ir`, `emit_*`. Until those exist,
    `run_factory_fugu_pipeline` still runs its sequential body and the orchestrator drives
    nothing in production.

    The bus is the part that mattered most: `requires`/`produces` are now **enforced**, not
    asserted. A stage reading an undeclared artifact raises `UndeclaredRead`; writing one
    raises `UndeclaredWrite`. The graph can no longer drift from the code without a test
    going red.

!!! tip "Full reference"
    The orchestration layer has its own page:
    **[Engineering Orchestration](engineering-orchestration.md)** — the artifact vocabulary,
    the ten `StageSpec` declarations, execution vs presentation order, bus scoping and
    codecs, the run ladder, the stale-key rule, and the per-stage invalidation table. The
    summary below is the design context; that page is the implemented contract.

```python title="kernel/factory_kernel/orchestrator.py — as implemented"
@dataclass
class StageContext:
    job_id; tenant_id; product; job_dir: Path | None
    config: dict[str, Any]          # env snapshot; input_fingerprint feeds every cache_key
    artifacts: ScopedBus            # bound per stage — enforces requires/produces
    trace: StageRecorder            # write-only
    attempt: int = 1
    retry_hint: str | None = None
    notes: dict[str, Any]           # run-scoped state, never inter-stage geometry

class Stage(Protocol):
    id: StageId                     # requires/produces live in stage_graph.STAGE_SPECS,
                                    # not on the stage — so the planner needs no instances
    async def run(self, ctx: StageContext) -> StageOutcome
    def applies(self, ctx: StageContext) -> bool

@dataclass
class StageOutcome:
    status: StageStatus  = PASS
    next_action: NextAction = PROCEED
    terminal: Any = None            # set to end the run here (the old early `return`)
    retry_hint: str | None = None
```

The stage's *observations* — understanding, confidence, reasoning, assumptions, warnings, IR —
are reported through `ctx.trace` (the `StageRecorder` API) rather than returned in the outcome,
so recording stays independent of control flow. `requires`/`produces` live in `STAGE_SPECS`,
which lets the API and the debug UI plan a rerun without constructing a single stage.

`requires`/`produces` is what makes targeted rerun **computed rather than guessed**. Rerunning
stage *S* invalidates exactly the stages whose `requires` intersect the transitive closure of
`S.produces`. That is a literal answer to *"only rerun Feature Recognition — not OCR, not CAD
Planning"*: the orchestrator derives the set and shows it before it runs.

```python
class EngineeringOrchestrator:
    stages: list[Stage]                       # topologically sorted at construction
    async def run(
        ctx, *,
        bus: ArtifactBus | None = None,       # resume: a persisted bus to replay from
        recorder: TraceRecorder | None = None,
        only: StageId | None = None,          # targeted rerun: this stage + its dependents
    ) -> OrchestratorResult                   # terminal, trace, bus, executed/replayed/skipped
```

**Self-correction, bounded.** A stage returning `next_action=rerun_self` with a `retry_hint`
is rerun once (default `FACTORY_TRACE_MAX_ATTEMPTS=2`) and only if `retryable=True`. Both
attempts are kept. This would promote the *existing* repair behaviour (`cad_j_repair`, shaft
rebuild, L-profile repair) from a hidden `if` into a recorded, bounded, attributable event —
not a new retry loop. Today those repairs still run as inline `if` branches; the trace
*records* them (as `repairs_applied` on Mechanical Review) but does not *drive* them.

**Fail-closed behaviour is unchanged.** An unexpected exception → `status=fail`,
`next_action=abort`, no IR mutation, job → `pipeline_failed` exactly as today.

### What it would take

| Piece | Why it is the prerequisite |
|---|---|
| `StageContext` + artifacts bus | Turns `requires`/`produces` from assertion into enforced contract; gives the rerun executor something to replay from |
| `Stage` protocol + one adapter per existing call | Lets the orchestrator own execution without rewriting extraction logic |
| `EngineeringOrchestrator.run()` | Replaces the sequential body of `run_factory_fugu_pipeline`; `only=`/`resume=` become possible |
| Bounded `rerun_self` | Promotes the three inline repair branches into declared, attributable retries |

Sequencing note: this is the **highest-blast-radius** item in the plan — it rewrites the
control flow of the function that carries the TRUST law and every verified gate. It is
deliberately staged after observability, so that when the rewrite lands there is already a
per-stage record to prove the new control flow produces identical geometry to the old.

---

## Part 5 — The Mechanical Engineering Reviewer

It does not generate CAD and it does not read the drawing to re-derive geometry. It reads
**the trace** and asks the five questions, per stage:

| Question | Deterministic check (→ `CONFIRMED`) | Model judgement (→ `PLAUSIBLE`) |
|---|---|---|
| Did this stage lose engineering intent? | `ir_delta.removed` is non-empty, or a feature present in IR_v{n-1} is absent from IR_v{n} | 26B reads before/after + OCR and judges significance |
| Did this stage invent information? | `ir_delta.added` element has no `evidence[]` backing and `source ∉ {ocr, operator}` | 26B checks the added value against the OCR span |
| Did it miss obvious manufacturing features? | OCR carries a feature token (`C5`, `M8`, `P.C.D`, `⌴`, `皿`) with no matching IR element | 26B reads the drawing text for unlisted features |
| Did it misunderstand the drawing? | `qa_drawing_parity` / `verify_report` disagreement at this stage | 26B compares `understanding` against OCR |
| Did it make downstream CAD impossible? | A later stage failed with `requires` satisfied only by this stage's output | 26B traces the causal chain |

**Root cause = the earliest stage with a CONFIRMED *engineering* finding of severity ≥ error.**
Deterministic first, model second — so the attribution the founder acts on is evidence-backed,
and the model's opinion is visibly labelled as opinion.

### Infrastructure is not an engineering fault

Every finding carries a `fault_class`:

| Class | Meaning | Can be root cause? |
|---|---|---|
| `engineering` | the stage misread the drawing | **yes** |
| `infrastructure` | a dependency was unreachable or errored | no — reported separately |
| `cascade` | a consequence of an upstream outage | no — kept visible, never blamed |

When a dependency fails, `earliest_root_cause` is `None` and `blocked_by_infrastructure` names
the stage that lost its input; the recommendation becomes *restore the service*, not *rerun the
stage*. Engineering findings at or after the outage are re-classed `cascade` rather than dropped
— you cannot judge whether Feature Recognition misread a drawing when it was handed zero
characters of OCR text, but the signal is still worth seeing.

!!! example "Why this exists — caught on the first live corpus run"
    With the OCR sidecar down, the report named **Feature Recognition** as root cause. The true
    first failure was Drawing Understanding at `confidence 0.00` (0 of 1 pages read), and
    everything after it was a consequence. The old ranking fell back to "earliest stage with
    status `fail`", so a stage that produced *nothing usable* but was only marked `degraded`
    was ranked **below** a later hard failure. Acting on that verdict would have meant rewriting
    a stage that was never given input. Regression tests now pin both halves: a starved stage
    outranks a later hard failure, and a dead dependency can never be an engineering root cause.

The Engineering Report is then a pure function of the trace:

```
stage_verdicts:      {StageId: pass | degraded | fail | skipped | blocked}
findings:            [ReviewFinding]
earliest_root_cause: StageId | None
recommended_action:  {stage, action, rationale_en, rationale_ja}
```

!!! note "Shipped: the deterministic half"
    `trace_report.build_report()` implements all five questions as deterministic checks and
    emits only `CONFIRMED` findings. It runs at the end of every traced job and on
    `GET /trace/report?refresh=1`. The **26B pass that adds `PLAUSIBLE` findings is not wired
    yet** — `build_report(extra_findings=…)` is the seam it plugs into, and until then the
    report contains no model opinion at all. That ordering is deliberate: the evidence-backed
    attribution had to be trustworthy before an LLM was allowed to add to it.

---

## Part 6 — Targeted rerun

```
GET /jobs/{id}/trace/rerun-plan?stage=feature_recognition        ← shipped
  → 200 {"plan": {"rerun": ["feature_recognition", "base_feature", "dimension_assignment",
                            "relationship_constraint", "cad_planning", "cad_generation",
                            "mechanical_review", "hitl"],
                  "replayed": ["drawing_understanding", "mechanical_understanding"],
                  "skipped": []},
         "requires": ["source_doc", "ocr_text", "ocr_payload", "extraction_plan"],
         "produces": ["features", "part_family"],
         "uses_model": true,
         "fused_with": [],
         "estimated_saved_ms": 640000}

POST /jobs/{id}/trace/rerun   {"stage": "...", "hint": "..."}    ← Phase 4, not yet wired
```

Stages before the target replay from cache (their artifacts are already in the trace);
the target and its transitive dependents rerun live. The plan is returned **before** execution
so the operator sees the blast radius. This is the same shape as the `Workflow` resume
semantics used elsewhere in the stack: longest unchanged prefix cached, first changed call and
everything after it live.

!!! warning "Planner ≠ executor"
    The invalidation set, the requires/produces contract and the saved-time estimate ship
    now, and the debug UI shows them before it would run anything. The **replay engine** and
    the persisted artifact bus also ship, and survive a process restart. What is still
    missing is the Factory stage adapters the engine would drive (Phase 4a′), so the
    `POST /trace/rerun` route stays unwired and the UI says "planning only" — nobody can
    mistake a plan for a run. Mechanics:
    [Engineering Orchestration §7](engineering-orchestration.md#part-7-targeted-rerun).

---

## Part 7 — Integration

### With the Engineering IR (ADR-0006)

The trace's `ir_versions` are SketchIR snapshots; the final one is exactly what
`build_envelope` wraps. The envelope contract is untouched. *Planned (not yet shipped):* each
envelope element's `history[0]` (the AI proposal) gains `trace_ref: {stage, ir_version}` so an
operator reviewing a counterbore in the Manufacturing tab can jump straight to the stage that
proposed it — additive, no contract change.

### With HITL validation

*Shipped.* HITL is stage 10 of the same timeline, not a separate system. `POST
/jobs/{id}/validate` records a `StageTrace` with `actor=operator:<who>`, the element status
counts, and the `validated_projection` as a new IR version — so the operator's corrections
appear as an attributed IR delta against the AI's last version, and the subsequent CAD
generation appends to the same trace. One timeline covers AI and human.

`trace_report` deliberately exempts `actor=operator:*` stages from the `intent_lost` check:
an operator rejecting a proposed feature is a decision, not a loss.

This yields something strategically valuable beyond debugging: **every operator correction
becomes labeled ground truth attributed to the stage that got it wrong.** That is the training
and eval signal the Factory corpus has been missing.

### With the benchmark framework

*Phase 5 — designed, not yet implemented.*

`shinrai_bench.records.StageResult` already carries `stage / status / latency_ms / retries /
error / output_path / detail`. `StageTrace → StageResult` is a 1:1 projection (the trace is
strictly richer; `detail` carries confidence, confidence_basis, assumption codes and delta
counts). Three consequences:

- **`SampleResult.terminal_stage` becomes real.** Today it is decided by the benchmark's own
  three coarse wrappers. It becomes the product's own earliest root cause — which makes the
  `status_taxonomy` attribution reported rather than inferred.
- **New metric `stage_attribution`.** Over a corpus: *which stage is the earliest root cause,
  how often, at what confidence*. This answers "which stage should we improve" at corpus
  scale — the question that currently has no measurable answer.
- **`product_bridge` gets it free.** It already calls `run_factory_fugu_pipeline`; it will
  call the orchestrator and receive the trace.

This is complementary to — not blocked by — the outstanding ADR-0006 follow-up on
`geometry_prf` / `eud_facets` vocabulary.

---

## Part 8 — The developer/debug UI

Route `/{product}/sketch/{jobId}/trace`, gated by `NEXT_PUBLIC_SHINRAI_FACTORY_TRACE=1`
(same pattern as the HITL flag). A cockpit per `docs/DESIGN-LANGUAGE.md` — professional
density, no onboarding chrome.

```
┌────────────────────────────────────────────────────────────────────────────┐
│ job 89e0e137 · ja_plate_t10.pdf · sha fbafc62 · 6m12s · review_required     │
│ ⚠ EARLIEST ROOT CAUSE — Feature Recognition · chamfer C5 present in OCR,    │
│   absent from IR_v3                                    [ Rerun this stage ] │
├──────────────────┬─────────────────────────────────┬───────────────────────┤
│ STAGES           │ FEATURE RECOGNITION      0.86   │ IR_v2 → IR_v3         │
│ ✓ Drawing   0.99 │                                 │                       │
│ ✓ Mechanical 0.91│ Understanding                   │ + feature:h3  hole    │
│ ✓ Base       0.99│  detected  ✓ hole ⌀9   0.94     │ + feature:h4  hole    │
│ ⚠ Feature    0.86│            ✓ hole ⌀9   0.94     │ + feature:s1  slot    │
│ ✓ Dimension  0.88│            ✓ slot      0.81     │ ~ entity:plate        │
│ ✓ Relations  0.95│            ⚠ chamfer   0.58     │     .h  80 → 78       │
│ ✓ Planning   0.93│  missing   fillet               │                       │
│ ✓ Generation 1.00│                                 │ [ snapshot ] [ bbox ] │
│ ⚠ Review         │ Assumptions                     │                       │
│ ○ HITL           │  chamfer_below_threshold        │  ┌─────────────────┐  │
│                  │   → carried as proposed         │  │  source page 1  │  │
│                  │   reversible · impact: cosmetic │  │  ▭ bbox overlay │  │
│                  │                                 │  └─────────────────┘  │
│                  │ Warnings · Reasoning · JSON ▾   │                       │
└──────────────────┴─────────────────────────────────┴───────────────────────┘
│ ENGINEERING REPORT  Drawing PASS · Mechanical PASS · Base PASS ·            │
│ Feature FAIL (chamfer not detected) · Dimension PASS · Planning PASS ·      │
│ Generation PASS → geometry matches extracted features                       │
│ Overall: missing chamfer propagated from Feature Recognition                 │
└────────────────────────────────────────────────────────────────────────────┘
```

- **Left rail** — the stage ladder: status glyph, confidence, duration, delta chip
  (`+3 −0 ~1`), red marker on the root cause.
- **Center** — the selected stage: typed `understanding`, reasoning, assumptions,
  uncertainties, warnings, model call (backend / model / prompt version / tokens), raw JSON
  collapsed.
- **Right** — the IR diff `IR_v{n-1} → IR_v{n}`, toggle to full snapshot, and a bbox overlay
  on the source page for any element carrying `location` (reuses the existing TRUST overlay
  component — no new coordinate path).
- **Rerun** shows the invalidation set before it runs.

---

## Phasing

| Phase | Scope | Status | Risk |
|---|---|---|---|
| **1** | Trace model, recorder, storage, stage graph, instrumentation, API | ✅ **shipped** | Low — additive, no behaviour change |
| **2** | Deterministic reviewer + Engineering Report + root cause | ✅ **shipped** | Low — advisory, gated |
| **3** | Debug UI | ✅ **shipped** (flag) | Low — new route behind a flag |
| **4a** | Orchestrator kernel: artifact bus, `Stage` protocol, `EngineeringOrchestrator` | ✅ **shipped** | Low — standalone, drives nothing yet |
| **4a′** | **Factory stage adapters + cutover behind `FACTORY_ORCHESTRATOR=1`** | ○ **not started** | **High** — rewrites the control flow carrying the TRUST law |
| **4b** | Targeted rerun executor (`POST /trace/rerun`) + UI wiring | ◐ engine + planner shipped, HTTP route blocked on 4a′ | Medium |
| **5** | Benchmark `stage_attribution` + `terminal_stage` wiring | ○ not started | Low |
| **6** | Split the fused Base/Feature/Dimension stages | ○ not started | Medium-high — needs golden-emit byte-parity tests |

!!! warning "The orchestrator exists but does not yet drive the pipeline"
    Phases 1–3 make the pipeline *explicable*; 4a builds the machinery to *orchestrate* it.
    Production control flow is still the sequential body of `run_factory_fugu_pipeline` —
    the cutover is 4a′ and has not happened. Nothing in production behaviour changed.

### Corrections the enforced graph forced

Building the bus immediately falsified three things the design had asserted. All three were
wrong in the *declarations*, not in the pipeline — which is exactly the drift the enforcement
exists to catch, caught on day one:

1. **Execution order cannot be presentation order.** `STAGE_ORDER` places Relationship &
   Constraint after Dimension Assignment because it reads well; the code builds the constraint
   graph *before* the base feature. Sorting stages by `stage_index` scheduled Base Feature
   before its own input existed. `execution_order()` is now a topological sort over the
   artifact graph, tie-broken by `STAGE_ORDER` — the graph is the authority, the ladder is
   the narrative.
2. **Feature Recognition precedes the constraint graph, and produces `part_family`.** The
   original spec had it *requiring* `base_profile`, which reversed the deterministic lane:
   `parse_drawing_pages` decides the part family that `build_constraint_graph` consumes.
   A test that encoded the old graph was updated — rerunning detection *does* invalidate the
   constraint graph and base feature. OCR and Mechanical Understanding are still spared,
   which was the actual requirement.
3. **A refined artifact is not a normal dependency.** `sketch_ir` is created by Base Feature
   and refined by Dimension Assignment and Mechanical Review. Treating every producer as a
   dependency of every consumer produced a **cycle**; dropping every key a rerun touches
   deleted the upstream value the target needed as *input*. Both are now handled by an
   explicit originator/refiner distinction, with tests pinning that a late refiner never
   drags an earlier one into the rerun set.
4. **`verify.py` is a dependency, not an ordering coincidence.** CAD Generation now
   *requires* `verify_report`, so emit cannot be scheduled before the final authority has
   ruled — previously only the hardcoded call order enforced that.

### What shipped

| Layer | Files |
|---|---|
| Trace model + delta | `kernel/factory_kernel/trace.py` |
| Persistence + recorder | `kernel/factory_kernel/trace_store.py` |
| Root-cause reviewer | `kernel/factory_kernel/trace_report.py` |
| Stage dependency graph | `kernel/factory_kernel/stage_graph.py` |
| **Artifact bus (enforced contract)** | `kernel/factory_kernel/artifacts.py` |
| **Orchestrator engine** | `kernel/factory_kernel/orchestrator.py` |
| Instrumentation | `vision/pipeline_a.py`, `vision/factory_pipeline.py`, `api/main.py` |
| API | `GET /jobs/{id}/trace`, `/trace/report`, `/trace/ir/{version}`, `/trace/rerun-plan` |
| Frontend | `lib/coreClient.ts`, `components/factory/FactoryTracePanel.tsx`, `sketch/[jobId]/trace/page.tsx`, `app/globals.css` |
| Tests | `kernel/tests/test_engineering_trace.py` (42), `kernel/tests/test_orchestrator.py` (22), `vision/tests/test_trace_instrumentation.py` (9), `api/tests/smoke_trace.py` (31 checks) |

**Flags.** `FACTORY_TRACE=1` (backend, default **on** — write-only, so off changes storage
and nothing else) · `NEXT_PUBLIC_SHINRAI_FACTORY_TRACE=1` (debug UI, default off) ·
`FACTORY_PIPELINE_SHA` stamps the run.

**Stage coverage today.** Drawing Understanding, Mechanical Understanding, Feature
Recognition, Relationship & Constraint, Base Feature, Dimension Assignment, CAD Planning,
Mechanical Review, CAD Generation, HITL — all recorded. Base Feature / Feature Recognition /
Dimension Assignment are attributed separately on the **deterministic Pipeline A** lane
(`parse_drawing_pages` → `ir_from_constraints` → `merge_sketch_ir` are genuinely distinct
calls there); on the **VLM/EUD** lane they remain fused into detection + merge until Phase 6,
and `stage_graph.StageSpec.fused_with` says so rather than the UI faking a split.

## Honest limits

- **Trace size.** A 12-page complex drawing with 6 IR versions lands in the hundreds of KB.
  Mitigated by content addressing + refs + an API `verbosity` parameter; not eliminated.
- **The Reviewer can be wrong** once the model half lands. Hence deterministic-first,
  `CONFIRMED` vs `PLAUSIBLE`, and no authority over geometry or readiness.
- **Stage confidence is only as good as its basis.** `confidence_basis` makes a weak basis
  visible — the VLM lane literally records *"min per-feature confidence self-reported by the
  vision model (low-trust basis)"* — but naming a weak basis does not make it strong.
- **Feature-token detection is conservative by design.** `_FEATURE_TOKENS` omits patterns
  ambiguous with plain dimensions (a bare `R5` radius), so `missing_*` findings under-report
  rather than falsely accuse a stage. A wrong root cause is worse than a missing one.
- **Phase 6 is real surgery.** On the VLM/EUD lane, Base Feature / Feature Recognition /
  Dimension Assignment are genuinely fused. They report as one attributed unit there, and
  `StageSpec.fused_with` declares it rather than the UI faking a split.
- **Not verified on the live WS.** Everything above passed locally (270 backend tests, the
  API smoke, `tsc` + `next build`). Deployment to the workstation and browser verification on
  a real drawing at `shinrai.shristyverse.com/factory/sketch` remain an open gate.

## Related

- [Engineering Orchestration](engineering-orchestration.md) — the stage graph, artifact bus
  and rerun engine (the control-flow half of this design)
- [ADR-0007: Engineering Trace](../adr/0007-engineering-trace-observability.md)
- [ADR-0006: Engineering-feature IR](../adr/0006-engineering-feature-ir.md) ·
  [ADR-0002: SketchIR](../adr/0002-sketchir-intermediate-representation.md)
- [Engineering-Drawing Understanding](engineering-feature-understanding.md)
- [Factory pipeline](factory.md) · [Vision](../architecture/vision.md) · [CAD](../architecture/cad.md)
- [Evaluation](evaluation.md)
