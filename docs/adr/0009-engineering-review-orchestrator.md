---
title: "ADR-0009: Engineering Review Orchestrator"
tags: [adr]
---

# ADR-0009: Engineering Review Orchestrator — post-execution engineering audit

- **Status:** Proposed
- **Date:** 2026-07-29
- **Deciders:** Founder (Shivashish) · Factory engineering
- **Extends:** [ADR-0006](0006-engineering-feature-ir.md) · [ADR-0007](0007-engineering-trace-observability.md) · [ADR-0008](0008-dual-reasoning-comparator.md)

## Context

ADR-0007 made the pipeline explicable: every stage publishes what it understood, its
confidence, its assumptions and its Engineering IR delta, and a deterministic reviewer
names the earliest stage carrying a confirmed error. ADR-0008 added a second,
independent reading so the critic is not limited to errors the pipeline confessed to.

Both are **execution-centric**. They answer *what did each stage do* and *which stage
is to blame*. Neither answers the question the operator and the founder actually have:

> Given this run, can this part be made?

The gap is visible in the surfaces themselves. The Pipeline Inspector renders

```
Feature Recognition    confidence 0.60
Dimension Assignment   confidence 0.50
```

which is true, traceable, and useless to a mechanical engineer. It requires the reader
to be an AI engineer before they are allowed to be a design engineer, and it leaves
five things unstated that a design review would never omit:

1. **Which failure caused which.** The trace lists per-stage findings; it does not say
   that the unsupported dimension exists *because* the feature was never recognised.
2. **What is safe to trust.** One overall confidence cannot distinguish "the geometry
   is right but the tolerances are missing" from "the geometry is wrong".
3. **How close it came.** Seven holes of eight scores the same as zero holes.
4. **What the smallest fix is.** The rerun planner shows a blast radius; nothing ranks
   interventions by what they would buy.
5. **What may be done with the result.** No surface says *quote it, but do not cut it*.

## Decision

Build the **Engineering Review Orchestrator**: a deterministic, post-processing
analysis layer that turns an execution record into an engineering review.

**It is not a pipeline stage.** It runs after the pipeline has finished, reads only
what ADR-0007 and ADR-0008 already persisted, and the pipeline has no knowledge of it.
Nothing about execution changes.

It lives in `factory_kernel/engineering_review/` as a package of pure analyzers
composed in dependency order, and it produces one document
(`trace/engineering_review.json`) covering: executive summary · earliest root cause ·
failure propagation · geometry-first trust · mechanical findings · near misses ·
artifact provenance · engineering rules · counterfactuals · recovery · missing
information · capability profile · observability gaps · learning report ·
manufacturing risk · engineering verdict.

Six constraints define it. Each exists because its absence would make the review
plausible and wrong, which is worse than absent.

### 1. No inference. Ever.

The orchestrator calls no model and touches no network. Same trace + same IR blobs ⇒
byte-identical document, apart from the review timestamp. Every conclusion is a pure
function of the stored record.

This is not a performance choice. A review that consults a model inherits that model's
failure modes, and the whole point is to *audit* a system that already used models. An
auditor that hallucinates is not an auditor.

### 2. Advisory. It never touches the part.

`verify.py` remains the sole authority on emittable geometry. Job readiness, status and
geometry are untouched (ADR-0007 rule 3). A `BLOCKING` rule violation means *a reviewer
should not release this*, never *the pipeline should have refused*.

Where the review and `verify.py` disagree — the check passes but the review bands HIGH —
**both are reported, out loud**. They answer different questions: the check validates
internal consistency, the review asks whether the model is supported by the drawing.
Collapsing them silently is the exact failure this ADR exists to prevent.

### 3. Trust is geometry-first, and a level can never exceed its support.

Eight levels arranged as a dependency graph, not a list:

```
Drawing Interpretation
  └─ Geometry Integrity
       └─ Topology
            ├─ Feature Trust
            │    ├─ Dimension Trust
            │    └─ Constraint Trust
            └─ …
                 └─ Manufacturability
                      └─ Assembly Readiness
```

Each level's `effective` score is clamped to its weakest support, and the level that
clamped it is reported as `capped_by`. A dimension measured on geometry that is already
inconsistent is not a trustworthy dimension, however clean the annotation was.

`local` (own evidence) and `effective` (after clamping) are **both** kept. Collapsing
them hides whether a low score is the level's own fault or an inherited one, which is
the single most useful thing a reviewer needs to know.

### 4. Unobservable is not failure.

A level nothing in the run could measure is marked `measured=False`, excluded from the
overall score, and — critically — **does not clamp anything downstream**. Scoring a
blind spot as zero would cascade a missing instrument into a fabricated engineering
verdict. Same rule as `capability.ExclusionReason.UNOBSERVABLE`, one layer up.

### 5. Four outcomes, not two.

`CORRECT · NEAR MISS · INCORRECT · UNSUPPORTED`. Seven holes of eight is a near miss
that scores partial credit into Feature Trust, not a failure. Near misses are where the
system is one fix from working, and pass/fail throws that signal away.

### 6. Every assertion is labelled and traceable.

Each statement carries a `Basis` — `OBSERVED` (the run recorded it) · `VERIFIED` (a
deterministic check ran) · `INFERRED` (a conclusion by a stated rule) · `RECOMMENDED`
(a proposed action) — and a `provenance` list pointing back at the stage, IR version,
element, artifact or rule it came from. A statement nobody can check is a statement this
subsystem must not make.

### Root cause: earliest *condition*, in execution order

The propagation graph is over **engineering conditions**, not stages — a graph over
stages would only re-tell the pipeline. Conditions carry a rank and an edge may only run
from lower rank to higher, so the graph is **acyclic by construction** rather than by
inspection, and "earliest" is well defined. Every edge states its mechanism; an arrow
without one is a correlation drawn as causation.

The root cause is the source condition (nothing upstream explains it), attributed to its
owning stage in **execution order** from the artifact graph — not presentation order,
which differs on the deterministic lane. The ADR-0007 reviewer's own conclusion is
carried alongside, and a disagreement is **reported rather than resolved**.

### Counterfactuals and recovery share one engine

Because the trust ladder is a pure function, "what if this had held?" has a real answer:
neutralise the condition, re-score, report the delta. Recovery options are costed from
`stage_graph.rerun_plan` (blast radius) and *this run's own* measured stage durations
(runtime), and ranked by benefit per second — with the ratio exposed as `leverage` so
the ordering is auditable. Recovery quotes the counterfactual, so a recommendation can
never promise a gain the analysis does not show.

## Consequences

**Easier.**

- "Can this be made?" is answerable from stored evidence, in manufacturing language.
- A near-miss corpus view shows which capabilities are one fix from working — the
  highest-leverage roadmap input the Factory has ever had.
- Every operator-visible number is traceable to an artifact, an IR delta or a rule.
- §15 turns pipeline blind spots into reported defects: a stage that mutates the IR but
  publishes nothing cannot be attributed, and now says so.

**Harder.**

- A new closed vocabulary (conditions, mechanisms, rules, expected specifications) that
  must be reviewed as code. Adding a mechanism is an engineering claim about causation.
- Two root-cause answers exist. Deliberate — they are different questions — but it
  demands the disagreement always be surfaced, never averaged.
- Register discipline. Findings must read as mechanical engineering; the test suite
  enforces a forbidden-vocabulary list because prose regressions are otherwise invisible.

**Now forbidden.**

- The review may never call a model, mutate the trace or IR, or influence readiness.
- The review may never be a pipeline stage or a gate.
- Trust levels may not be reordered without re-deriving the support graph — the order
  *is* the engineering claim.
- A finding without provenance, or a propagation edge without a mechanism, may not ship.

## Alternatives considered

**Extend `trace_report.build_report` with more findings.** Rejected: that module answers
"which stage introduced a confirmed error", correctly and narrowly, and it is consumed
by the benchmark's attribution. Loading manufacturing judgement onto it would couple two
different questions and put engineering opinion inside the deterministic attribution the
benchmark depends on.

**Make it a final pipeline stage.** Rejected: it would then be able to influence
readiness, and the trace would record a stage that reads the trace. The write-only rule
(ADR-0007) exists precisely so no gate can consult stage self-assessment.

**Use the 26B to author the review.** Rejected for now. `vision/mechanical_reviewer.py`
remains the reserved seam for `PLAUSIBLE` findings feeding `build_report(extra_findings=…)`.
The deterministic layer had to be trustworthy before a model was allowed to add to it —
the same ordering ADR-0007 used, for the same reason. A model-authored review would also
break determinism, which is what makes counterfactual and recovery numbers comparable
across runs.

**One overall confidence with a threshold.** Rejected: it cannot distinguish geometry
failure from documentation gaps, and it is what the existing surfaces already do.

**Retraining from the learning report.** Explicitly out of scope. This subsystem analyses
completed executions; the learning report is prose for a human backlog. Anything else
would make an advisory layer into a training loop with no ground truth — and ADR-0008 §9
already records that there is no verified ground truth to train against.

## Honest limits

- **Ownership tables are engineering judgement.** `CONDITION_OWNER`, `MECHANISMS` and the
  rule set encode how this pipeline fails. They are reviewed as code, not measured.
- **Fused stages blur provenance.** On the VLM/EUD lane, Base Feature / Feature
  Recognition / Dimension Assignment publish one IR, so element provenance attributes to
  whichever published. §15 reports exactly this rather than hiding it; ADR-0007 Phase 6
  is the fix.
- **Near-miss classification needs the second reading.** Without ADR-0008 the review can
  check completeness but not absence, and says so as a declared limitation.
- **Corpus cells below `MIN_SAMPLES` are unmeasured, not good or bad.** Inherited from
  `capability.py` and enforced by rendering them grey.
- **Not verified on the live workstation.** Local gates pass (kernel 52 review tests +
  325 kernel, vision 100, API review smoke, trace smoke, FE typecheck/build/containment).
  Deployment and browser verification on a real drawing remain an open gate.

## Related

- [Engineering Review Orchestrator](../pipelines/engineering-review-orchestrator.md) — the design of record
- [ADR-0007: Engineering Trace](0007-engineering-trace-observability.md) ·
  [ADR-0008: Dual-path comparator](0008-dual-reasoning-comparator.md) ·
  [ADR-0006: Engineering-feature IR](0006-engineering-feature-ir.md)
