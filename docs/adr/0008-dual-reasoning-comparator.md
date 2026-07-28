---
title: "ADR-0008: Dual-path engineering reasoning — independent reasoner, deterministic comparator, coverage"
date: 2026-07-28
tags:
  - adr
  - factory
  - observability
  - reasoning
  - benchmark
---

# ADR-0008: Dual-path engineering reasoning — independent reasoner, deterministic comparator, coverage

- **Status:** Proposed
- **Date:** 2026-07-28
- **Deciders:** Founder / Factory team
- **Extends:** [ADR-0007](0007-engineering-trace-observability.md),
  [ADR-0006](0006-engineering-feature-ir.md)

## Context

ADR-0007 made the pipeline explicable: every stage records what it understood, its
confidence and the basis of that confidence, its assumptions, uncertainties and IR delta.
A deterministic reviewer walks that trace and names the earliest stage that made a wrong
engineering decision.

That reviewer has a **structural ceiling**:

> A critic can only find errors the pipeline left a trace about.

If Feature Recognition never perceived a chamfer, there is no reasoning about a chamfer to
critique. **Silence is invisible to a critic** — and silent omission is Factory's dominant
failure mode (ADR-0006 exists because features were being discarded without trace).

The existing `_check_feature_missed` is a degenerate escape from that ceiling: it builds an
*independent* expectation (OCR feature tokens) and compares it against the IR. It is what
makes the missing-chamfer case detectable at all. The primitive version already earns its
keep, which is the strongest available evidence that the shape is right.

Separately, engineering understanding is currently measured only as pass/fail. `eud_facets`
scores `units · view · entity_kinds · entity_count · hole_count · dims · primary_op`. Chamfer,
thread, counterbore and pattern recall are **unmeasurable — zero by absence** (the open
follow-up recorded in ADR-0006).

## Decision

Add a **second, independent reasoning path** and compare the two interpretations, rather than
critiquing one interpretation from the inside.

```mermaid
flowchart TD
    D[Drawing] --> P[Pipeline Execution]
    D --> R[Independent Mechanical Reasoner]
    P --> IR[Engineering IR]
    R --> EU[ExpectedUnderstanding]
    IR --> C[Deterministic Comparator]
    EU --> C
    C --> DR[Divergence Report + Coverage]
    DR -->|only if divergence| MR[Mechanical Engineering Reviewer]
    MR --> RC[Root Cause Analyzer]
    DR -->|no divergence| RC
    RC --> A[Retry recommendation / HITL]
```

### 1. The reasoner is semantics-only — an architectural invariant

The Independent Mechanical Reasoner **never** knows coordinates, exact dimensions, or CAD
topology, and **never** produces SketchIR. It answers only:

- What kind of part is this?
- What manufacturing process is implied?
- What major features should exist?
- What operations would probably create it?
- What engineering intent does the drawing communicate?

```
Pipeline                        Reasoner
  hole                            "upper mounting hole"
  x = 20                          "clearance hole"
  y = 35                          "likely part of a symmetric bolt pattern"
  diameter = 10
```

It emits `ExpectedUnderstanding` — a type structurally incapable of reaching `resolve()` or
the emitters. **TRUST is preserved by construction, not by discipline**: a reasoner that
cannot express geometry cannot fabricate it, and cannot be quietly promoted to a fallback
generator when the pipeline fails.

### 2. Comparator and Reviewer are hierarchical, not alternatives

They answer different questions and run in sequence:

| Level | Component | Question | Mechanism |
|---|---|---|---|
| 1 | **Comparator** | *What differs?* | purely deterministic, no model |
| 2 | **Reviewer** | *Why did it diverge?* | model, **only when a divergence exists** |

```
Comparator :  Chamfer missing.
Reviewer   :  Feature Recognition considered a chamfer at 0.58;
              rejected because threshold = 0.60.
              → lower the threshold, or route to HITL.
```

Making the Reviewer *conditional on a divergence* is load-bearing: it always answers a
concrete question instead of free-roaming for problems, which shrinks the hallucination
surface and skips the 26B call entirely on clean runs.

### 3. Localization is deterministic — divergence type maps to owning stage

The model produces the second interpretation. It **never judges**. Localization is a table:

| Divergence | Owning stage |
|---|---|
| units · projection · view count | Drawing Understanding |
| part family · manufacturing process · complexity | Mechanical Understanding |
| base profile kind · extrude vs revolve | Base Feature |
| feature in Expected, absent in IR | Feature Recognition |
| feature type mismatch (hole vs counterbore) | Feature Recognition |
| count mismatch | Feature Recognition |
| feature present but dimension unbound | Dimension Assignment |
| bolt circle / symmetry missing | Relationship & Constraint |
| operation order infeasible | CAD Planning |
| IR feature not realised in the solid | CAD Generation |

Earliest by `execution_order` = root cause. This moves the epistemics from *"does a model
think this is wrong"* to *"do two independent readings disagree, and which stage owns that
property"*.

### 4. Coverage — measurable engineering understanding

For every drawing, score concepts rather than pass/fail:

```
Expected            Captured        Coverage
✓ base plate        ✓ base plate
✓ 4 holes           ✓ 4 holes
✓ bolt pattern      ✗               3 / 5 = 60%
✓ chamfer           ✗
✓ symmetry          ✓ symmetry
```

Aggregated across the corpus this becomes a research roadmap:

| Concept | Coverage |
|---|---|
| part family | 99% |
| through holes | 98% |
| bolt patterns | 93% |
| slots | 90% |
| chamfers | 61% |
| fillets | 48% |
| threads | 37% |

Three rules keep the number honest:

- **Coverage is recall, so it ships with a precision companion.** `over_capture` counts
  concepts the pipeline asserted that Expected does not support. Without it the metric is
  gameable — emit every feature type always and score 100%.
- **Two variants, never conflated.** `coverage_vs_expected` needs no labels, so it runs on all
  70 corpus drawings and is the *operational* metric. `coverage_vs_golden` runs on the 25
  labeled drawings and is the *calibration* metric — it tells you how much to trust the first.
- **The concept vocabulary is closed and versioned** (`CONCEPT_VOCAB_V1`). Adding a concept
  changes the denominator and drops historic coverage, so it is a version bump, never a silent
  edit. (The ADR-0006 lesson: metrics must extend in lockstep with the IR, or additive
  detection reads as a regression.)

### 5. Stage Capability Metrics — how capable is each stage?

Coverage says what the pipeline understood. Root cause says where it failed. Neither says
**how capable a given stage is at a given engineering decision**. Capability does:

| Stage | Capability | Success |
|---|---|---|
| Drawing Understanding | projection detection | 99.6% |
| Mechanical Understanding | part family | 96.3% |
| Feature Recognition | through holes | 99.1% |
| Feature Recognition | chamfers | 63.7% |
| Feature Recognition | threads | 36.4% |
| Relationship & Constraint | bolt circle | 82.1% |
| CAD Planning | revolve | 87.3% |

**Coverage and Capability are different measurements and must not be conflated:**

- **Coverage** is end-to-end concept recall — *forgiving* of internal repair. If Feature
  Recognition misses a chamfer and `cad_j_repair` restores it, coverage counts a hit.
- **Capability** is stage-local decision accuracy — *unforgiving*. The same case counts as a
  Feature Recognition miss, which is exactly what you need to know: detection is weak even
  though the pipeline recovered.

Reporting both is what makes repair visible instead of hiding it.

#### Capability needs no new per-stage labels

The naive reading is that capability requires per-stage ground truth, which would be
prohibitive. It does not, because **ADR-0007 already snapshots the Engineering IR after every
stage** (`IR_v1 … IR_vN`, content-addressed, attributed to a producing stage). So:

```
capability(stage S, concept C) =
    given golden asserts C exists,
    was C present in the IR at the moment S finished?
```

Golden (end-state truth) + trace (per-stage snapshots) + the ownership map (§3) yields
stage-local accuracy with **zero additional labeling**. This is only possible because the
trace work landed first.

#### Cascade exclusion — mandatory, or every number is corrupt

A stage starved by a dead dependency must **not** be scored. Without this, an OCR outage
tanks Feature Recognition's capability and the roadmap points at the wrong stage. ADR-0007's
`fault_class` already provides the mechanism: samples where the owning stage was `blocked`,
or whose findings were demoted to `cascade`, are **excluded**, not counted as failures.

Every capability cell therefore reports a triple: **scored / applicable / excluded**.

#### Statistical honesty — the condition for the heatmap being usable

`chamfers 63.7%` from n=3 is noise wearing a number, and a red cell backed by three samples
will misdirect the very roadmap the artifact exists to produce.

- Every cell carries **n**.
- Cells below a minimum n render **grey "insufficient data"** — never a colour.
- Rates are reported with a **Wilson score interval**, not a bare percentage.

On a 70-drawing corpus most cells will start grey. That is the honest state, and it doubles
as a labeling worklist: grey tells you what to label next.

### 6. Difficulty tags — mostly derivable, not hand-authored

Each benchmark drawing carries metadata so results can be sliced:

```yaml
difficulty: { level: complex }
part_family: flange
operations: [extrude, chamfer, pattern]
feature_count: 27
contains: [counterbore, chamfer, slot, bolt_circle]
```

Provenance matters more than the schema:

| Tag | Source |
|---|---|
| `difficulty.level` | **already exists** — tier dirs (`易/普通/複雑`) → easy 30 · standard 26 · complex 13 |
| `part_family`, `operations`, `contains`, `feature_count` | **derived from the verified golden IR** — never hand-authored twice |

This turns `Feature Recognition = 72%` into *"95% on simple machined plates, 74% on flanges,
42% on high-feature-count sheet-metal parts"* — which is actionable.

### 7. Capability Heatmap — capability × difficulty

| Capability | Simple | Medium | Complex |
|---|---|---|---|
| hole detection | 🟢 | 🟢 | 🟢 |
| slot detection | 🟢 | 🟢 | 🟡 |
| chamfer detection | 🟢 | 🟡 | 🔴 |
| thread detection | 🟡 | 🔴 | 🔴 |
| GD&T | 🔴 | 🔴 | 🔴 |

Subject to §5's grey rule: an uncoloured cell means *not enough evidence to judge*, which is
a different and more useful statement than a red one.

#### Runs are only comparable when keyed

*"Which capability regressed after a model swap"* requires run-to-run comparability. Every
capability report is keyed by
`(concept_vocab_version, corpus_version, pipeline_sha, model_id)`. Without it, a vocabulary
bump reads as a regression — the ADR-0006 lockstep lesson, applied to capability.

### 8. Tiered rollout — validate the architecture before the model

| Tier | Reasoner | Hallucination risk | Status |
|---|---|---|---|
| 0 | OCR feature tokens | none | shipped (`_check_feature_missed`) |
| **1** | **Deterministic: OCR inventory + CV primitives** | **none** | this ADR |
| 2 | VLM mechanical reasoner, same Comparator interface | real | after Tier 1 validates |

Tier 1 first, deliberately: it proves the Comparator, the divergence taxonomy and the
ownership mapping **before** introducing a component that can hallucinate. It separates
*"is the architecture correct?"* from *"is the model good?"* — if the comparator is wrong,
adding a VLM only makes debugging harder.

### 9. The blocking constraint: there is no verified ground truth

!!! danger "All 25 golden IRs are `status: unverified`"
    They are pre-filled **labeling templates**, generated by the extraction pipeline they
    would be used to evaluate. Measured across all 25: `part_family` is `?` in 25/25;
    `features` contains only `hole` (97) with **zero** chamfers, threads, counterbores, slots
    or bolt circles; `ops` contains only `extrude`. Their embedded instructions read
    *"Correct every value to match the DRAWING, not the extraction… then set
    `_labeling.status='verified'`."*

    **Chamfer capability cannot be measured against a ground truth containing no chamfers**,
    and scoring the pipeline against its own output is circular.

This does not invalidate the architecture — it sequences it. Two classes of metric, with very
different prerequisites:

| Metric | Needs verified golden? | Runs on | Available |
|---|---|---|---|
| `coverage_vs_expected`, divergence counts, root-cause localisation | **no** — measures *agreement* between two independent readings | all 70 | immediately |
| `coverage_vs_golden`, **all Capability metrics**, the Heatmap | **yes** — measures *correctness* | the labeled subset | after labeling |

So the machinery can be built and exercised now on agreement; every agreement metric upgrades
to an accuracy metric the moment a drawing is verified, with no code change. The labeled set
grows the answer from "the two paths disagree here" to "and this one is right".

**Corollary — the durable asset is the corpus, not the eval code.** Models will be swapped and
this evaluation layer will be rewritten; a corpus with verified, per-stage-attributable ground
truth only compounds. It is currently 0% verified, which makes labeling the highest-leverage
investment in this ADR, ahead of any code in it.

## Consequences

- **Silent omissions become detectable.** The critic ceiling is removed: an independent path
  can assert a feature the pipeline never mentioned.
- **Root cause stops depending on model judgement.** The localization step is a lookup table
  over two typed structures.
- **Comparator + trace together give an actionable cause.** *"Chamfer missing"* (comparator)
  + *"considered at 0.58, threshold 0.60"* (trace) = a threshold fix, not a vague instruction
  to improve a stage.
- **Engineering understanding becomes a measured quantity per concept**, closing ADR-0006's
  outstanding benchmark follow-up and giving research a prioritised target list.
- **Capability metrics turn "Feature Recognition is weak" into "chamfer detection is weak on
  complex parts"** — the roadmap writes itself, and a model swap can be scored per capability
  rather than as a single pass-rate.
- **The CAD generator becomes one component of an evaluation platform.** The diagnosis layer
  outlives any individual model, which is what makes it worth building before more extraction
  work.
- **Costs, added.** Capability requires cascade exclusion to stay honest, minimum-n gating to
  stay non-misleading, and run keying to stay comparable. Skipping any of the three yields
  confident numbers that point the roadmap in the wrong direction — worse than no metric.
- **Costs.** A second reading per drawing (free at Tier 1, one 26B pass at Tier 2). The
  concept vocabulary must be maintained in lockstep with the IR. And the Comparator can only
  see concepts the vocabulary names — an unlisted feature is invisible to it, exactly as
  today.
- **A new failure mode to guard.** At Tier 2, correlated perception: two models on the same
  render fail identically and the Comparator reports *agreement* — false confidence, worse
  than no check. Mitigated by forcing route asymmetry (reasoner reads full-page raster + full
  OCR markdown; pipeline reads cropped regions + constraint graph) and by evidence-binding —
  an unevidenced reasoner claim is a hypothesis, ranked below a cited one, never a root cause.

## Alternatives considered

- **Reviewer-only (ADR-0007 as shipped, extended with a model pass)** — rejected as
  *sufficient*: it cannot escape the critic ceiling. Retained as Level 2, where it is strong.
- **Comparator replacing the Reviewer** — rejected: the Comparator finds *what* diverged and
  is blind to *why*. "Chamfer missing" without "dismissed at 0.58" is not actionable.
- **The reasoner emits SketchIR** — rejected: it would eventually be wired in as a fallback
  generator the first time the pipeline fails, breaking the TRUST law. Structural
  impossibility beats a written rule.
- **Straight to Tier 2** — rejected: a wrong comparator plus a hallucinating reasoner is
  undebuggable. Validate the deterministic machinery first.
- **Coverage without a precision companion** — rejected: trivially gamed by emitting every
  concept.

## Related

- [ADR-0007: Engineering Trace](0007-engineering-trace-observability.md)
- [ADR-0006: Engineering-feature IR](0006-engineering-feature-ir.md)
- [Engineering Trace — design of record](../pipelines/engineering-trace-observability.md)
- [Engineering-Drawing Understanding](../pipelines/engineering-feature-understanding.md)
