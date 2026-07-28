---
title: "ADR-0007: Engineering Trace — stage-attributable pipeline observability"
date: 2026-07-27
tags:
  - adr
  - factory
  - observability
  - hitl
  - benchmark
---

# ADR-0007: Engineering Trace — stage-attributable pipeline observability

- **Status:** Accepted
- **Date:** 2026-07-27
- **Deciders:** Founder / Factory team
- **Extends:** [ADR-0002](0002-sketchir-intermediate-representation.md),
  [ADR-0006](0006-engineering-feature-ir.md)

## Context

ADR-0006 stopped Factory from *discarding* engineering features. It did not make Factory
*explicable*. When a generated CAD model is wrong today, the system can report the final
verdict (`feature_count_underfit`, `review_required`) but cannot answer where the first
incorrect engineering assumption entered.

The concrete causes, verified in source:

- `run_factory_fugu_pipeline` is one ~360-line function whose internal steps share a single
  mutable IR dict. `merge_sketch_ir`, `apply_designer_fusion`, `normalize_holes_in_plate`,
  `repair_ir_from_verify` and `build_shaft_ir_from_ocr` all mutate it with no stage identity.
- `verify_sketch_ir` runs up to five times per job and every run overwrites the same
  `metadata.verify_report` key. Only the last verdict survives.
- `ir.json` is a single file rewritten in place — the constraint-graph IR, merged IR, repaired
  IR and reverified IR are four distinct engineering claims, and three are lost.
- Verify codes describe *what* is wrong, never *where* it entered.
- The only retry unit is the whole pipeline (12–30 min on a complex drawing).
- `shinrai_bench` has a `StageResult` record, but the product emits no stages, so
  `SampleResult.terminal_stage` is inferred by the harness rather than reported by the system.

Rich signals already exist (`cad_workspace`, `constraint_graph`, `verify_report`, `qa_drawing`,
`cad_j`, the HITL envelope). They are unstructured terminal metadata, not per-stage state.

## Decision

Introduce an **Engineering Trace**: an append-only, content-addressed, per-run record in which
every pipeline stage publishes what it received, what it understood, what it produced,
its confidence *and the basis of that confidence*, its assumptions, uncertainties, reasoning,
warnings, evidence, and its **Engineering IR delta**.

Five moves:

1. **A trace bus + typed model** (`kernel/factory_kernel/trace.py`) — `EngineeringTrace`,
   `StageTrace`, `IRVersion`, `IRDelta`, `EngineeringReport`. IR snapshots are
   content-addressed so identical IRs dedupe; stages reference them rather than embedding.
2. **A stage dependency graph + an enforced artifact bus**
   (`stage_graph.py`, `artifacts.py`, `orchestrator.py`): each stage declares
   `requires`/`produces`, and a stage's scoped view of the bus **raises** on any undeclared
   read or write — so the graph cannot drift from the code, and the rerun-invalidation set is
   computed rather than guessed. Execution order is a topological sort over the artifact
   graph (presentation order is for the ladder only). The `Stage` protocol,
   `EngineeringOrchestrator`, replay, targeted rerun and bounded self-correction are
   implemented and tested; **the Factory stage adapters and the cutover are deliberately not
   done yet**, so production control flow remains the sequential body of
   `run_factory_fugu_pipeline`.
3. **A Mechanical Engineering Reviewer** that reads the trace — not the drawing — and asks the
   five review questions per stage, emitting `CONFIRMED` findings from deterministic checks
   and `PLAUSIBLE` findings from the 26B genius. Earliest CONFIRMED error-severity finding =
   root cause.
4. **Targeted rerun**: replay cached artifacts up to a chosen stage, rerun it and only its
   transitive dependents, and return the invalidation plan before executing.
5. **Projection into the existing systems**: `StageTrace → shinrai_bench.StageResult` 1:1;
   HITL element history gains a `trace_ref`; a `stage_attribution` corpus metric.

Three rules make this observability rather than theater:

- **The trace is write-only.** No gate may read it. Stage self-confidence must never soften
  `verify.py`, readiness, or the HITL `validated_projection`.
- **Trace failure never fails the job.** The recorder is best-effort.
- **The Reviewer is advisory.** It attributes; it cannot bless geometry or change readiness.

`confidence_basis` is a **required** field. A confidence with no stated derivation is exactly
the failure mode this ADR exists to remove, so the schema refuses to store one.

## Consequences

- **Root cause becomes reportable.** "Missing chamfer propagated from Feature Recognition" is
  derived from a stored IR delta, not guessed from the final model.
- **The improvement loop becomes measurable.** `stage_attribution` over a corpus answers
  "which stage should we improve" at scale; two attempts of the same stage sit side by side in
  one trace and can be diffed.
- **Operator corrections become labeled ground truth attributed to a stage** — the training
  and eval signal the corpus lacked.
- **Rerun cost drops from the whole pipeline to one stage** for iteration on extraction.
- **Costs.** Every new stage must declare `requires`/`produces` — now enforced, so a wrong
  declaration fails loudly instead of silently corrupting a rerun plan. An artifact with no
  registered codec is *opaque*: it cannot be replayed, so its producer re-runs. That is the
  honest outcome, but it means each opaque key quietly widens every rerun. Trace storage grows
  per job. The Reviewer adds one gated 26B call per run once its model half lands.
- **Enforcement immediately falsified three of this ADR's own claims** — presentation order is
  not a valid execution order; Feature Recognition precedes rather than follows the constraint
  graph; and a refined artifact (`sketch_ir`) is not an ordinary dependency (naive modelling
  produced a cycle, and naive invalidation deleted the value a rerun target needed as input).
  All three were errors in the declarations, caught on the first run against the bus. That is
  the argument for enforcement over documentation, made by the code itself.
- **The orchestrator does not yet drive anything.** Cutting production control flow over is
  the highest-blast-radius change available — it rewrites the function carrying the TRUST law
  and every verified gate. Sequencing it after per-stage recording exists means the cutover
  can be *proven* to produce identical geometry rather than asserted to.
- **Three stages stay fused until Phase 6.** Base Feature / Feature Recognition / Dimension
  Assignment are genuinely interleaved inside `ir_from_constraints` and the EUD conversion;
  they report as one attributed unit, and the UI says so rather than faking a split.

## Alternatives considered

- **Structured logging only** (emit stage events to the log stream) — rejected: no IR
  snapshots means no delta, no root cause, no rerun; and logs are not tenant-walled per job.
- **Rewrite the pipeline as nine real LLM orchestrators** — rejected: the founder's objective
  is observability, not more agents; the stage boundaries already exist as function
  boundaries, and a rewrite would put the moat integration, the TRUST coordinate law, and
  every verified gate through the highest-blast-radius change available for zero user value.
- **Extend the HITL envelope to carry stage history** — rejected: the envelope is a
  *per-element* validation contract with a fail-closed projection. Overloading it with
  pipeline-run state would couple observability to the CAD authorization path — precisely
  where a write-only signal must never reach.
- **Reuse `shinrai_bench` records as the product's trace** — rejected in that direction:
  the benchmark is an offline harness with no per-job storage or tenant wall. The dependency
  runs the other way (product trace → benchmark record).

## Related

- [Engineering Trace — design of record](../pipelines/engineering-trace-observability.md)
- [ADR-0006: Engineering-feature IR](0006-engineering-feature-ir.md)
- [ADR-0002: SketchIR as the canonical Factory IR](0002-sketchir-intermediate-representation.md)
- [Engineering-Drawing Understanding](../pipelines/engineering-feature-understanding.md)
