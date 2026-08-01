---
title: Engineering Review Orchestrator — the post-execution engineering audit
date: 2026-07-29
tags:
  - factory
  - cad
  - observability
  - review
  - hitl
---

# Engineering Review Orchestrator

> **Status:** Built and gated locally. Kernel **52** review tests (+325 kernel, 100 vision),
> API review smoke, trace smoke unchanged, FE `tsc` + `next build` + Inspector containment.
> **Not yet deployed to the workstation and not browser-verified on a live drawing.**
> **Date:** 2026-07-29 · Decided in [ADR-0009](../adr/0009-engineering-review-orchestrator.md) ·
> Extends [ADR-0007](../adr/0007-engineering-trace-observability.md) and
> [ADR-0008](../adr/0008-dual-reasoning-comparator.md).

The Pipeline Inspector tells you what each stage **did**. This tells you what the
execution **means for the part**.

```
Feature Recognition    confidence 0.60          The bolt circle was only partially
Dimension Assignment   confidence 0.50    →     recognised. Because the feature set
                                                remained incomplete, sizes were
                                                assigned without a corresponding
                                                annotation on the sheet. Those
                                                propagated into the emitted model.
                                                The result is geometrically plausible
                                                but must not be released for
                                                manufacturing.
```

Both statements are true. Only one is a design review.

---

## Part 1 — What this is, and what it is not

**It is not a pipeline stage.** It runs *after* the pipeline finishes, reads only what
ADR-0007 and ADR-0008 already persisted, and the pipeline has no knowledge of it. No
stage was modified, wrapped or re-ordered to build this.

| | |
|---|---|
| **Runs** | after the pipeline, from `_finish_trace` — third best-effort block after the report and the dual path |
| **Reads** | `trace/trace.json` · `trace/ir/{sha}.json` · `trace/dual_path.json` · the final IR · the OCR text |
| **Writes** | `trace/engineering_review.json` — nothing else, ever |
| **Calls** | no model, no network, no sidecar |
| **Authority** | none. `verify.py` still rules on geometry; readiness is untouched |

### The five contract rules

!!! danger "Non-negotiable"
    1. **No inference.** Same trace + same IR blobs ⇒ byte-identical document apart from
       the review timestamp. An auditor that hallucinates is not an auditor.
    2. **Advisory only.** It cannot change geometry, readiness or job status (ADR-0007
       rule 3). `BLOCKING` means *a reviewer should not release this*, never *the
       pipeline should have refused*.
    3. **Best-effort.** A failing analyzer costs its own section and records a
       limitation. Observability failure must never look like an engineering verdict.
    4. **Never retrains anything.** It analyses completed executions. The learning
       report is prose for a human backlog.
    5. **Every assertion is labelled and traceable.** No exceptions.

### Epistemic labelling

Every statement carries a `Basis`, and the UI renders it as a chip that is never hidden:

| Basis | Meaning | Example |
|---|---|---|
| `OBSERVED` | the run recorded it | "0 of 2 sheets were read" |
| `VERIFIED` | a deterministic check ran on stored evidence | "no annotation supports `d_h`" |
| `INFERRED` | a conclusion drawn by a stated rule | "the constraint graph is therefore incomplete" |
| `RECOMMENDED` | a proposed action | "confirm the value with the operator" |

Plus a `provenance: list[TraceRef]` pointing at the stage, IR version, element,
artifact, OCR span or rule it came from. **A statement nobody can check is a statement
this subsystem must not make** — that is the whole reason it exists.

---

## Part 2 — Geometry-first trust

One overall confidence answers nothing. *Which* part can be trusted, and *why not*, is
what a design reviewer needs. So trust is eight levels arranged as a **dependency
graph**, and the arrangement is the engineering claim:

```mermaid
flowchart TD
    DI["Drawing Interpretation"] --> GI["Geometry Integrity"]
    GI --> TP["Topology"]
    TP --> FT["Feature Trust"]
    GI --> DT["Dimension Trust"]
    FT --> DT
    TP --> CT["Constraint Trust"]
    FT --> CT
    FT --> MF["Manufacturability"]
    DT --> MF
    CT --> MF
    MF --> AR["Assembly Readiness"]
    CT --> AR
```

**A level can never be rated above the levels that support it.** A dimension measured on
geometry that is already inconsistent is not a trustworthy dimension, however clean the
annotation was. That is enforced as a hard clamp over this graph:

```
effective(L) = min( local(L), min over measured supports S of effective(S) )
capped_by(L) = the support that did the clamping
```

Both numbers survive into the document:

```
Drawing Interpretation   local 100%   eff 100%   [green]
Geometry Integrity       local 100%   eff 100%   [green]
Topology                 local  70%   eff  70%   [amber]
Feature Trust            local  44%   eff  44%   [red]
Dimension Trust          local  50%   eff  44%   [red]   capped by feature_trust
Constraint Trust         local  68%   eff  44%   [red]   capped by feature_trust
Manufacturability        local  55%   eff  44%   [red]   capped by feature_trust
Assembly Readiness       local   0%   eff   0%   [red]
                                      ────────
OVERALL                                    55%
```

Collapsing `local` into `effective` would hide whether a low score is the level's own
fault or an inherited one — the single most useful thing a reviewer needs to know. The
UI draws `local` as a tick mark on the bar so the gap is visible at a glance.

!!! warning "Unobservable is not failure"
    A level nothing in the run could measure is marked `measured=False`, excluded from
    the overall score, and **does not clamp anything downstream**. Scoring a blind spot
    as zero would cascade a missing instrument into a fabricated engineering verdict.
    Same rule as `capability.ExclusionReason.UNOBSERVABLE`, one layer up.

Each metric carries how it was measured, its supporting and contradictory evidence, and
its downstream impact — so a number is never presented without its derivation, the same
discipline ADR-0007 imposes on stage confidence.

---

## Part 3 — Failure propagation

A graph over *stages* would only re-tell the pipeline. This one is over **engineering
conditions**, so it tells the failure story:

```
Missing annotation  →  Unsupported dimension  →  Constraint instability
                    →  Unstable CAD plan      →  Manufacturing risk
```

Three properties make it a diagnosis rather than a diagram:

1. **Every edge states its mechanism.** Declared in `MECHANISMS` and reviewed as code.
   An arrow with no stated reason is a correlation drawn as causation.
2. **Acyclic by construction.** Conditions carry a rank; an edge may only run from lower
   to higher. A module-level assertion enforces it, so a cycle is impossible rather than
   detected later — and "earliest cause" therefore has a meaning.
3. **Only observed conditions are instantiated.** A condition fires when the record
   supports it, with a confidence derived from that record. Nothing is drawn to complete
   a tidy chain.

Edge confidence is `min(source, target) × mechanism prior`, where the prior encodes how
reliably that mechanism transmits — a reading failure *always* starves what follows
(1.0); an incomplete constraint graph *usually* destabilises the plan (0.8).

### Earliest root cause (§2)

The root cause is the **source condition** — the one nothing upstream explains —
attributed to its owning stage in **execution order** derived from the artifact graph,
not presentation order. On the deterministic lane the constraint graph really is built
before the base feature, and attributing "earliest" by the display order would name the
wrong stage on exactly the runs where it matters.

!!! example "Why the narrow definition of an evidence gap matters"
    An early build fired `EVIDENCE_GAP` (owned by Drawing Understanding) whenever any
    element lacked a citation. On a drawing whose annotations had been read perfectly,
    that blamed the reading stage for a *citation* failure committed downstream — and
    disagreed with the ADR-0007 reviewer for the wrong reason. `EVIDENCE_GAP` now fires
    only when the text is genuinely missing or a sheet went unread; otherwise the
    downstream conditions are their own sources. Same lesson as ADR-0007's
    infrastructure/cascade split, one level down.

The ADR-0007 reviewer's own conclusion is carried alongside as `trace_report_stage` with
an explicit `agrees_with_trace_report`. **A disagreement is reported, not resolved** —
the two answer slightly different questions, and knowing they differ is information.

---

## Part 4 — The eighteen sections

| § | Section | What makes it non-obvious |
|---|---|---|
| 1 | Executive summary | status · trust · risk · recommendation, in manufacturing language |
| 2 | Earliest root cause | the condition nothing upstream explains, in execution order |
| 3 | Failure propagation | conditions, not stages; every edge states a mechanism |
| 4 | Geometry-first reasoning | the support graph and its clamp |
| 5 | Mechanical diagnosis | register-checked prose; ML vocabulary is a test failure |
| 6 | Engineering trust | eight metrics, each with evidence for and against |
| 7 | Near-miss detection | four outcomes; completion feeds Feature Trust as partial credit |
| 8 | Artifact provenance | element-level *and* declared-vs-actual artifact flow |
| 9 | Engineering rules | severity · responsible stage · consequence · repair, or it does not ship |
| 10 | Counterfactual | re-scores the ladder; a real number, not an estimate |
| 11 | Recovery | ranked by benefit per second, costed from this run's own timings |
| 12 | Missing information | gated by relevance — a plate is not asked for a thread spec |
| 13 | Capability profile | unmeasured is a labelling worklist, never a weakness |
| 14 | Cross-run heatmap | filters applied to whole reviews before aggregation |
| 15 | Observability review | stages the run could not measure — a pipeline defect, reported |
| 16 | Learning report | prose for a human backlog; retraining is out of scope |
| 17 | Manufacturing risk | structural levels cannot be averaged away by tidy documentation |
| 18 | Engineering verdict | composed, not templated — each paragraph needs its facts |

### §5 — the register rule

The findings panel is the section a design engineer actually reads, and it is governed
by a register rule enforced in the test suite:

```
not   "Vision confidence 0.60"
but   "Chamfer detected but not verified."
```

The confidence is not discarded — it moved into `provenance`, where an engineer who
wants the machine number can find it. `FORBIDDEN_VOCABULARY` bans `confidence`, `vlm`,
`llm`, `ocr`, `inference`, `token`, `prompt`, `neural`, `embedding`, `pipeline`. It does
**not** ban "model" or "geometry" — a CAD model is a mechanical engineering noun, and
banning it would push the prose into circumlocution.

### §7 — four outcomes

| Outcome | Meaning | Completion |
|---|---|---|
| `CORRECT` | present, complete, supported by the drawing | 1.0 |
| `NEAR MISS` | substantially right, with a stated shortfall | partial |
| `INCORRECT` | the drawing communicates it; the model never carried it | 0.0 |
| `UNSUPPORTED` | the model asserts it; nothing on the drawing supports it | 0.0 |

Seven holes of eight is a **near miss** at 0.875, and that number is what Feature Trust
consumes — so a nearly-complete bolt circle depresses trust without collapsing it. Pass
/ fail throws away the most actionable signal in the system: where the pipeline is one
fix from working.

### §8 — provenance, two ways

**Element provenance** answers "where did this come from?" for every item in the model:
created by which stage, at which IR version, backed by what evidence, consumed by whom,
does it reach the emitted solid. That is what turns *"`d_h` looks wrong"* into

```
dimension:d_h   created by  dimension_assignment  (IR_v2)
                evidence    none
                consumers   cad_generation, mechanical_review
                risk        CRITICAL — the drawing owns numbers, and this size
                            was never read off the sheet
```

**Artifact flow** compares the *declared* contract (`STAGE_SPECS`) against what stages
actually recorded. Where they differ, a rerun planned from the declared contract would
be planning against fiction — and that divergence is itself the finding.

### §10 + §11 — one engine, two questions

Because the trust ladder is a pure function, *"what would have happened if this stage had
succeeded?"* has a real answer: neutralise the condition's local score, re-score the
ladder, report the deltas and the re-banded risk.

Blocking violations owned by that stage are relaxed alongside it — a violation raised
against a stage that succeeded would not exist. Holding them fixed was the difference
between a counterfactual that can move the risk band and one that is decorative.

Recovery consumes the same counterfactuals, so **a recommendation can never promise a
gain the analysis does not show**. Blast radius comes from `stage_graph.rerun_plan`;
runtime is the sum of *this run's own* measured stage durations. Ranking is
`gain ÷ seconds`, exposed as `leverage` so the ordering is auditable rather than asserted.

```
1  rerun_stage    Re-run Feature Recognition only
                  ~7 s · trust +3% · risk UNACCEPTABLE → UNACCEPTABLE
2  ask_operator   Confirm the unsupported dimensions with the operator
                  immediate · each confirmed value becomes an explicit human source
```

An operator confirmation is offered even when the unsupported dimension is a
*consequence* rather than a source: it resolves the item whatever caused it, and it is
usually the cheapest option on the list. Excluding it on "fix the cause first" grounds
would hide the best answer.

---

## Part 5 — The UI

A second tab inside the Pipeline Inspector: **PIPELINE** (what each stage did) and
**ENGINEERING REVIEW** (what it means for the part). Separate tabs rather than one long
page because they are read by different people for different reasons, and because the
review is a document with its own argument rather than another diagnostic panel.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ PIPELINE │ ENGINEERING REVIEW                                                │
├──────────────────────────────────────────────────────────────────────────────┤
│ Feature Recognition is the earliest point at which this reconstruction        │
│ departed from the drawing.                                                    │
│  STATUS              TRUST     RISK           BLOCKING   DRAWING             │
│  Reconstructed, not   55%      UNACCEPTABLE      2       plate               │
│  verifiable                                                                   │
│  Recommendation. Reject for manufacturing. …                                  │
├──────────────────────────────────────────────────────────────────────────────┤
│ EARLIEST ROOT CAUSE   Feature Recognition   [OBSERVED]  major                 │
│   issue      The reconstructed shape class or feature count does not match…   │
│   evidence   recorded by the run as feature_count_underfit                    │
│   impact     Everything downstream inherits it: features are located relative  │
│              to the body; where the body class is wrong…                       │
├──────────────────────────────────────────────────────────────────────────────┤
│ FAILURE PROPAGATION        ┌──────────┐    ┌──────────┐    ┌──────────┐       │
│  topology unverified   →   │ feature  │ →  │constraint│ →  │   mfg    │       │
│  ↓ feature not recovered   │ absent   │    │incomplete│    │   risk   │       │
│  ↓ constraint incomplete   └──────────┘    └──────────┘    └──────────┘       │
│  ↓ manufacturing risk      A relationship cannot be established between        │
│                            features that were never recovered.        0.54     │
├──────────────────────────────────────────────────────────────────────────────┤
│ ENGINEERING TRUST — GEOMETRY FIRST                            overall  55%    │
│  Drawing Interpretation ████████████████████ 100%                             │
│  Geometry Integrity     ████████████████████ 100%                             │
│  Topology               ██████████████       70%                              │
│  Feature Trust          █████████            44%                              │
│  Dimension Trust        █████████     ▏      44%   capped by feature trust    │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Executive summary** — status, trust, risk, blocking count, recommendation, and the
  reviewer's own limitations when the record was partial.
- **Failure propagation** — interactive SVG in ranked columns. Selecting a condition
  dims everything off its causal path and reveals each surviving edge's mechanism,
  evidence and confidence. Line weight is propagation confidence. The mechanism is never
  behind a second click.
- **Trust dashboard** — expandable rows; the bar is `effective`, the tick is `local`, and
  a capped row states which level bound it.
- **Provenance explorer** — elements or artifacts, risk-only by default. A hundred
  correctly-sourced dimensions are not the finding; the three unsourced ones are.
- **Findings · rules · counterfactuals · recovery · missing info · capability ·
  observability · risk · verdict** — each with basis chips and provenance.

**Nothing is computed in the browser.** Every score, band, severity and risk arrives from
the kernel, including `trust_bands`. Recomputing any of it is how a debug surface starts
disagreeing with the evaluator — the failure ADR-0008 already had to design around.

The Inspector remains trivially deletable: everything lives inside
`src/components/inspector/`, styled only through `Inspector.module.css`, with no leak
into `globals.css`, `coreClient.ts` or the nav. `tests/unit/inspector_containment.test.mts`
asserts it on every commit. The two read-only backend routes are *not* scaffolding and
are deliberately not removed by `ops/remove-inspector.sh`.

---

## Part 6 — API

```
GET /jobs/{id}/review[?refresh=1]     → the Engineering Review for one run
GET /corpus/review[?drawing_type=&difficulty=&failure_category=
                    &pipeline_sha=&part_family=]
                                      → the cross-run capability heatmap
```

Both read-only, `Cache-Control: no-store`, and tenant-walled through `_load_job` exactly
like the trace routes. `refresh=1` recomputes from the stored record — safe because the
computation is deterministic and reads nothing else. Core BE proxies both under
`/agent/factory/...` with the query allow-list pattern used by the other factory routes.

Corpus filters are applied to **whole reviews before any aggregation**, so a filtered
cell is never a subset of a number computed against a different denominator. Cells below
`MIN_SAMPLES` report `sufficient=False` and render grey — unmeasured, which is a
labelling instruction rather than a bad score.

---

## Part 7 — What shipped

| Layer | Files |
|---|---|
| Types + epistemics | `kernel/factory_kernel/engineering_review/model.py` |
| Input assembly | `…/context.py` |
| Trust ladder (§4, §6) | `…/trust.py` |
| Near miss (§7) | `…/nearmiss.py` |
| Provenance + observability (§8, §15) | `…/provenance.py` |
| Rules + missing information (§9, §12) | `…/rules.py` |
| Mechanical diagnosis (§5) | `…/diagnosis.py` |
| Propagation, root cause, counterfactual (§2, §3, §10) | `…/propagation.py` |
| Recovery (§11) | `…/recovery.py` |
| Capability + learning (§13, §16) | `…/profile.py` |
| Risk (§17) | `…/risk.py` |
| Summary + verdict (§1, §18) | `…/verdict.py` |
| Composition + persistence | `…/orchestrator.py` |
| Cross-run heatmap (§14) | `…/corpus.py` |
| API | `api/main.py` — `_finish_trace` hook, `/jobs/{id}/review`, `/corpus/review` |
| Core BE | `BE/src/routes/factory.ts` |
| Frontend | `components/inspector/{EngineeringReview,PropagationGraph,ProvenanceExplorer}.tsx`, `reviewClient.ts`, `PipelineFlow.tsx` tabs, `Inspector.module.css` |
| Tests | `kernel/tests/test_engineering_review.py` (52) · `api/tests/smoke_review.py` |

---

## Honest limits

- **Ownership and mechanism tables are engineering judgement, not measurement.**
  `CONDITION_OWNER`, `MECHANISMS` and the rule set encode how *this* pipeline fails.
  They are reviewed as code. A wrong mechanism produces a confident wrong story.
- **Fused stages blur element provenance.** On the VLM/EUD lane, Base Feature / Feature
  Recognition / Dimension Assignment publish one IR, so an element attributes to
  whichever stage published — visible in the fixtures as holes credited to Dimension
  Assignment. §15 reports exactly this rather than hiding it; ADR-0007 Phase 6 is the fix.
- **Absence needs the second reading.** Without ADR-0008 the review can check
  completeness but not absence: a missed feature is indistinguishable from a feature
  that was never on the sheet. Degraded mode reports only what it can honestly check and
  declares the limitation.
- **Without IR snapshots there is no attribution.** The review falls back to reading
  evidence from the final model alone — measurable, origin unknown — and says so.
- **The risk band is a projection.** It is `INFERRED` by construction: it projects a
  completed run onto a part that has not been made.
- **No ground truth.** Inherited from ADR-0008 §9 — the near-miss classification measures
  *agreement* between two readings, not correctness. Nothing here changes that.
- **Not verified on the live workstation.** Local gates pass; deployment and browser
  verification at `shinrai.shristyverse.com/factory` remain an open gate.

## Related

- [ADR-0009: Engineering Review Orchestrator](../adr/0009-engineering-review-orchestrator.md)
- [Engineering Trace — stage-attributable observability](engineering-trace-observability.md) ·
  [ADR-0007](../adr/0007-engineering-trace-observability.md)
- [ADR-0008: Dual-path engineering reasoning](../adr/0008-dual-reasoning-comparator.md)
- [Engineering-Drawing Understanding](engineering-feature-understanding.md) ·
  [ADR-0006](../adr/0006-engineering-feature-ir.md)
- [Factory pipeline](factory.md) · [CAD](../architecture/cad.md) · [Evaluation](evaluation.md)
