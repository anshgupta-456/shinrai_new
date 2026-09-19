---
title: CV geometry consumption strategy — architecture evolution
tags:
  - factory
  - architecture
  - planning
---

# CV geometry consumption strategy

**Date:** 2026-07-20 · **Status:** design · **Supersedes the priority order in**
[cv-injection-architecture](cv-injection-architecture.md) (the design there stands; the
sequencing below replaces it).

!!! danger "SUPERSEDED — read the design review first"
    The **roadmap in this document is superseded** by
    [design review 2026-07-20](design-review-2026-07-20.md). Three later measurements
    showed the producer-improvement programme optimises a *second-order* bottleneck:

    - **33 of 66 drawings have no geometry because they have no text** — a perfect hole
      detector helps none of them.
    - Within the other 33, `dimension_mismatch` (28) outranks `hole_position` (21).
    - The detector has **no viable operating point** (15 → 307 → 11 658 circles across
      the threshold sweep), so this is not a tuning problem.

    **The analysis, consumer map and consumption design below remain valid and are the
    reference for that work if a viable positional source ever exists.** The priority
    ordering does not.

This document starts from the settled finding — *CV geometry reaches the final IR and
almost nothing consumes it* — and answers what the pipeline should become.

---

## 0. The premise is architecturally right and empirically hollow

Before designing consumers, I measured what is actually in the pipe. **The result
inverts the plan.**

| Measurement | Value |
|---|---|
| Final IRs carrying `cv_circle_count` at all | **9 of 66** (57 lack the key entirely) |
| Of those 9, values | eight are `0`, one is `1` |
| **Total circles CV contributed across the 68-drawing corpus** | **1** |
| Direct detector run, 41 real rendered pages, production threshold | 6 pages with any circle, **15 circles total** |
| Detector recall on ParaCAD (its tuning corpus) | **92 %** |

So `cv_circles` is a dangling hook, exactly as diagnosed — **but the hook is empty.**
Building consumers first would wire five subsystems to a source that emits roughly one
circle per corpus.

**Why the gap.** The detector's 92 % was measured on ParaCAD: clean, born-digital
industrial CAD line-art. This corpus is scanned handwritten fax memos and photocopies.
`ACCUMULATOR_THRESHOLD=150` is the measured knee **for the tuning distribution**, and it
is far too strict for the deployment one — consistent with **K-020**, where the same
threshold found zero circles on thin-line renders at every radius tested.

### 0.1 Ruling out the alternative explanation

Low yield has two possible causes, and they demand opposite responses:

- **(a) the detector is failing**, or
- **(b) the drawings simply have few holes**, in which case low yield is *correct* and
  retuning would chase noise.

These were separated by measurement. First, hole content is real: **25 of 66 drawings
mention holes in their own OCR text** (穴 / ø / φ / キリ / M-thread), and the VLM claims
holes on 27. Second — the decisive test — CV was run on the eight drawings where the VLM
claims the *most* holes:

| Drawing (VLM hole claim) | 14 | 12 | 12 | 12 | 10 | 8 | 8 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **CV circles found** | 9 | **0** | **0** | **0** | **0** | **0** | **0** | **0** |

**83 holes claimed, 9 circles found — CV detected nothing at all on seven of eight
hole-rich drawings.** Explanation (b) is refuted: a model hallucinating 8–14 holes on
seven consecutive drawings whose OCR text independently mentions holes is not credible.

**Detector yield on hole-rich production drawings is ≈11 %, against 92 % on its tuning
corpus.** That single number is the justification for everything below.

!!! warning "A caveat that itself becomes a P0 task"
    The 83 figure is *VLM-claimed* and unverified — 10 of the 27 hole-claiming drawings
    have **no supporting hole mention in their OCR text**. So we have three sources
    disagreeing (OCR text: 25 · VLM: 27 drawings / 131 holes · CV: 6 pages / 15 circles)
    and **no arbiter**. Retuning the detector against an unverified target risks tuning
    it to reproduce model hallucinations. This is why golden labels are **inside P0**,
    not parallel to it.

> **Revised problem statement.** This is not one bottleneck but two in series:
> a **producer** that does not fire on the real distribution, and **consumers** that do
> not exist. Fixing consumers alone yields nothing. Fixing the producer alone yields
> nothing. The producer must come first, because consumer value is unmeasurable until
> there is data to consume.

This also retires a tempting shortcut: the 57 % exact-count figure that originally
blocked injection is **not the binding constraint** — 57 % precision on drawings where
the detector fires is irrelevant when it fires on 15 % of pages.

---

## 1. Stage-by-stage consumer map

Every stage that could consume CV geometry, what it should take, and why. Stages are
listed in pipeline order.

| Stage | File | Should consume | Why |
|---|---|---|---|
| **Page selection** | `drawing_task_plan.py:151` `_pick_geometry_page` | **Per-page circle count + outline area** | Currently picks the drawing page by *OCR text score*. On a 21-page set with an order form first, a geometry signal is a strictly better selector than a text one — and page choice gates everything downstream |
| **Prompt construction** | `extract_eud.py:85` `_context_blocks` · `extract_eud_multipass.py:56` per-pass `context` | **Counts + relative positions as a labelled context block** | **The hint mechanism already exists.** Adding `## Deterministic circle detection` is one `add(...)` call and zero new plumbing. The one-shot `extract_sketch.py` path has no such hook (its only prior channel is `REDO_USER_TEMPLATE`, repair-pass only) |
| **Engineering Understanding** | `eud.py:75` `EntityProposal` (`extra="allow"`) · `eng_annotations.enrich_eud_from_ocr` | **CV entities appended post-VLM**, with `sources_used["cv"]` provenance | **Highest-value consumer.** `EntityProposal` already allows arbitrary geometric fields, so CV entities need **no schema change**. An `enrich_eud_from_cv` mirrors the existing OCR enricher exactly |
| **EUD → SketchIR** | `eud_to_sketchir.py:348` `_preserve_uncertain_features` · `:292` `_eud_ocr_blob` | **CV position paired with OCR diameter** | Diameter-less holes already land in `_preserve_uncertain_features` — precisely where a CV position + OCR Ø should pair into a real feature |
| **Constraint graph** | `constraint_graph.py` via `_eud_ocr_blob` | **Expected hole count** | A second existing surface: the pseudo-OCR blob can carry a count hint |
| **Merge / injection** | `merge.py:472-500` (template), `:583` (data arrives) | **Unmatched CV holes → features** | The shipped OCR→hole injection template centres holes on the rect *because it has no position source*. CV is that source. Ordering caveat (D8) applies |
| **Repair** | `cad_j_repair.py:117-138` `_repair_hole_count` | **Measured centres instead of a synthetic row** | Fabricates `xs = [margin + step*i]`, `y = h/2`. Also bails when `not holes` (`:98`) — CV would let repair *add* holes the VLM never saw |
| **Normalisation** | `hole_normalize.py:32-44` `redistribute_linear_holes` | **Measured centres instead of the midline** | Its own note admits the guess: *"re-spaced on the plate midline from the drawing hole count"* |
| **Planning** | `cad_j_planner.py:120` | **Real positions** | Literally emits `"position_rule": "edge_offset_or_midline"` — an explicit admission that position is unknown |
| **QA parity** | `qa_drawing.py:36-42` | **Outline aspect ratio** | Compares OCR linears to rect w/h but has **no aspect cross-check**. `PartOutline.aspect` is a drop-in fourth check that catches a transposed or hallucinated plate |
| **Verification** | `verify.py:350` | *(already consumes count)* · **add position parity** | The one existing consumer. Should additionally compare injected positions against CV, and gate `uncorroborated` geometry |
| **Resolve / emit** | `resolve.py:225`, `emit_*.py` | **Nothing** | Correctly downstream: they render whatever centres survive. Fixing positions upstream is what changes their output |

**Five of these stages fabricate a position today** — `cad_j_repair`, `hole_normalize`,
`cad_j_planner`, and two paths in `extract_sketch.py` (`:353` centre-of-rect, `:380-416`
even midline row with an operator-facing "positions were not labeled" clarify). Each is a
consumer waiting for a source.

---

## 2. Consumption strategy

### 2.1 This is not a new doctrine — it is the locked EUD doctrine, unimplemented

The EUD redesign already locked the governing rule:

> *The VLM provides **understanding** (semantics, intent, which-hole-the-arrow-points-to)
> but **never owns coordinates or measured numbers** — those stay deterministic (OCR +
> engineering_parser).*

Today that invariant is **stated but not implemented**: the VLM does own coordinates,
because nothing deterministic supplies them. CV consumption is how the locked decision
becomes real. The same redesign also locked *"enrich, don't flip"* — which is precisely
the right posture here: **CV assists the VLM; it does not replace it.**

### 2.2 The four consumption modes, in increasing risk

1. **Prompt augmentation (lowest risk, no IR mutation).** Tell the model what the
   detector found. Uses `_context_blocks`, already built. The model may then find the
   feature itself — output stays fully model-authored, so no new trust surface.
2. **Geometry priors (low risk).** Steer page selection and planning with CV signals.
   Changes *what is looked at*, never *what is produced*.
3. **EUD enrichment (medium).** Append CV entities to the EUD post-VLM with `cv`
   provenance, letting the existing EUD→SketchIR path convert them. Mirrors
   `enrich_eud_from_ocr`.
4. **Direct IR injection (highest).** Write features into the IR in `merge`. Reserve for
   last; it is the only mode that can fabricate a part.

**Sequence these by risk, and stop early if an earlier mode suffices.** If prompt
augmentation (mode 1) recovers most of the gap, modes 3–4 may never be needed — and mode
1 adds no trust surface whatsoever. That possibility is exactly why E-9 runs first.

### 2.3 Confidence propagation

Three independent quantities, never collapsed into one number:

- **Detector confidence** (per feature) — Hough support; governs whether a feature is
  proposed.
- **Corroboration** (per feature) — does an independent lane agree? Reuse
  `_value_in_ocr` (`merge.py:364`) rather than inventing a test.
- **Lane confidence** (per IR) — CV is a corroborating lane. It does not finish a job
  alone; Qwen always looks.

Carried in `metadata` (free-form, `ir.py:221`), never on the entity schema. **Never in
`fabricated_dimensions`** — that key is wired to a hard blocker.

### 2.4 Conflict resolution

Unchanged from [the injection design](cv-injection-architecture.md): numbers are OCR's,
shape and position are CV's, semantics and type are the VLM's, count is
`max(OCR, CV)`. Disagreement beyond slack is an operator question, never an average.

### 2.5 Verification stays the authority

Structurally, not by policy: consumption happens upstream of `verify`; CV cannot raise
lane confidence; uncorroborated geometry cannot be quote-ready; false-ready = 0 is a
release gate. Every mode above terminates in `verify_sketch_ir`.

---

## 3. Reprioritised roadmap

The producer finding moves detector yield ahead of consumer construction.

### P0 — Critical: make the producer fire, and make yield measurable

| ID | Task | Why now |
|---|---|---|
| **P0-0** | **Golden hole labels on ≥25 real drawings** — count + centres + Ø, two-pass with adjudication | **Now the true first task.** Three sources disagree (OCR 25 · VLM 27/131 · CV 6/15) with no arbiter. Every downstream decision — what threshold, whether the VLM hallucinates, whether a consumer helped — is unverifiable without this. Tuning first risks fitting the detector to hallucinations |
| **P0-1** | **Detector yield study on the real distribution.** Sweep accumulator/Canny/radius/preprocessing against *labelled* scanned drawings | The measured gap is **11 % vs 92 %**. Everything else is worthless without data in the pipe. **No consumer work starts before this reports.** Depends on P0-0 for its target |
| **P0-3** | **Scale anchor + outline in the payload** (CVI-1) | px→mm is arithmetically impossible today; prerequisite for every consumer |
| **P0-4** | **Detect on the drawing page, not page 1** (CVI-2) | 40 % of the corpus is multi-page; CV currently inspects order forms |
| **P0-5** | Single-source `geometry_honesty` (F-002) | Prerequisite for any honesty-reason change |

### P1 — High: cheapest consumers first — **gated on P0, not parallel**

!!! danger "Revised: prompt augmentation must NOT run before the producer is fixed"
    My earlier draft put prompt augmentation first because it is cheap. **At 11 % yield
    that is wrong, and possibly harmful.** Telling a model "the deterministic detector
    found 0 circles" on a drawing that has twelve is not neutral — it is evidence
    *against* the holes the model would otherwise have found, and a well-behaved model
    should defer to it. A low-recall detector used as a prompt hint can **suppress
    correct model detections**.

    Two consequences, both binding:

    1. **P1-1 is gated on P0-1 reaching acceptable recall.** Cheapness does not justify
       running it early.
    2. **When it does ship, the hint must be additive-only** — phrase as *"at least N
       circular features were detected at these positions; there may be more"*, never
       *"N circles were found"* and never an assertion of absence. A recall-limited
       source may add evidence; it must never subtract it.

| ID | Task | Why |
|---|---|---|
| **P1-1** | **Prompt augmentation via `_context_blocks`** (E-9) — *additive-only phrasing, gated on P0-1* | One `add()` line, zero plumbing, **no new trust surface**. Cheapest consumer once the producer has something to say |
| **P1-2** | **Page selection by CV signal** (`drawing_task_plan.py:151`) | Page choice gates everything; a geometry signal beats a text score |
| **P1-3** | **QA aspect parity** (`qa_drawing.py`) | Drop-in fourth check; catches transposed/hallucinated plates |
| **P1-4** | **EUD enrichment** (`enrich_eud_from_cv`) | Mirrors a shipped pattern; `extra="allow"` means no schema change |

### P2 — Medium: IR mutation, once P0/P1 prove the data is good

| ID | Task |
|---|---|
| **P2-1** | Provenance + uncorroborated honesty reason (CVI-4) |
| **P2-2** | Replace fabricated positions in `hole_normalize` and `cad_j_repair` with measured centres |
| **P2-3** | Direct merge injection (CVI-5) — **only if P1 proves insufficient** |
| **P2-4** | Conflict clarifies (CVI-6), registered in `_SOFT_STEMS` |
| **P2-5** | Per-element geometry metrics (F-020); CI gate (F-024); statistics (F-025) |

### P3 — Future

Contribution protocol (A-1) · multi-view reconciliation · doc-lane `pixelrag` evaluation
(E-1) · vision-model comparison · fine-tuning · active learning from operator clarify
answers.

### What changed, and why

- **Consumer construction moved P0 → P1/P2.** Evidence: 1 circle across 68 drawings.
  Wiring five subsystems to that is premature.
- **Detector yield moved into P0.** It was not previously a task at all — the 92 %
  ParaCAD figure was taken as settled and never re-measured on the deployment
  distribution.
- **Prompt augmentation promoted to the first consumer.** It is the cheapest, carries no
  trust surface, and may reduce how much injection is needed.
- **Direct IR injection demoted to P2 and made conditional.** It remains the highest-risk
  change; if cheaper modes suffice it should not ship at all.

---

## 3a. Should the position-fabricating heuristics stay?

Five components fabricate hole positions (K-024). The answer is **keep all five, and
change what feeds them** — not delete them.

| Component | Keep as heuristic? | Should consume CV? | Precondition to replace |
|---|---|---|---|
| `hole_normalize.redistribute_linear_holes` | **Yes — as the fallback** | Yes, as *preferred* source | CV recall ≥60 % on the stratum; CV positions must be **exempt from redistribution** or one bad detection destroys all measured positions |
| `cad_j_repair._repair_hole_count` | **Yes** | Yes — and CV lets it *add* holes it currently cannot (`:98` bails when `not holes`) | Same recall bar + golden validation that added holes are real |
| `cad_j_planner` `position_rule` | Yes | Yes — replace the literal placeholder | CV positions available at plan time |
| `extract_sketch:353` centre-of-rect | **Yes** | Marginal | Single-hole case; low value |
| `extract_sketch:380-416` even midline row | **Yes** — it already flags itself for review | Yes | Recall bar; the operator clarify stays either way |

**Why keep them.** They are the *honest* behaviour when no positional source exists:
deterministic, visible, and self-flagging ("positions were not labeled — placed evenly,
review and adjust"). A heuristic that announces itself is far safer than silence. At 11 %
detector yield they will remain the primary path for most drawings regardless.

**The replacement rule.** CV supersedes a heuristic **per feature**, never per pipeline:
a drawing where CV found 3 of 12 holes should use 3 measured positions and the heuristic
for the rest — with provenance distinguishing them — not choose one source wholesale.

## 4. What to delay, and why

**Vision-model benchmarking (Gemma 4 Vision, Pixtral, Molmo, InternVL, Llama Vision) —
delay.** Four evidence-backed reasons:

1. **No correctness metric on real drawings.** `ai-test-data` has no golden geometry, so
   a comparison ranks by quote-ready rate — gameable and not the objective.
2. **Run-to-run variance swamps the signal.** Hole features moved **138 → 131 → 167**
   across three runs with no related code change. Any plausible inter-model delta is
   inside that band. Until F-025 pins sampling, a comparison reports noise.
3. **The models would be compared blind.** `extract_sketch_ir` receives no OCR, no CV
   (A-5). After P1-1 the model's task changes from *sole geometry source* to *assisted
   proposer* — a different task that could reorder the ranking. Comparing blind models
   answers a question we will not be asking.
4. **The binding constraint may not be the model.** 92 % of multi-page documents yield
   no text under `qwen9b`; the production `pixelrag` lane is untested. If the doc lane is
   the bottleneck, every model scores equally badly.

**Also delay:**

- **Direct IR injection (CVI-5)** until P0-1 shows the detector fires often enough to
  matter and P0-2 provides labels to validate against.
- **Confidence-threshold experiments (E-7)** until golden labels exist — tuning a
  threshold against unlabelled data optimises an unverifiable proxy, and K-020 shows
  synthetic fixtures point the wrong way.
- **Fine-tuning / QLoRA** — unchanged; blocked on golden data.

---

## 5. Experiments

All arms: same corpus, same SHA, pinned sampling, **false-ready reported and required
to stay 0**.

### E-13 · Is the VLM's hole count trustworthy? *(runs with P0-0, arbitrates everything)*
- **Objective.** Establish which of the three sources is right, so later experiments have
  a target.
- **Hypothesis.** The VLM over-claims on drawings whose OCR carries no hole evidence (the
  10 unsupported cases) and under-claims elsewhere; CV under-detects almost everywhere.
- **Method.** Score OCR-text hole mentions, VLM claims and CV detections against the P0-0
  golden labels, per drawing.
- **Metrics.** Precision/recall/F1 per source; per-source error direction (over vs under).
- **Success.** A defensible statement of each source's reliability, per document type.
- **Why it matters.** If the VLM proves reliable on hole *count*, the detector's job
  narrows to *position only* — a far easier target — and the whole producer programme
  shrinks. **This experiment can reduce the scope of P0-1 substantially.**

### E-14 · Scan-quality stratification
- **Objective.** Determine whether detector failure is uniform or concentrated in a
  recoverable subpopulation.
- **Hypothesis.** Yield correlates with scan quality (fax-halftone, JPEG artefacts,
  skew, low contrast, thin strokes), and a preprocessing chain recovers much of it.
- **Method.** Label each drawing by source type (fax memo · photocopy · born-digital
  print · photo) and measure yield per stratum. Then ablate preprocessing: CLAHE
  contrast, deskew, upscale ×2, morphological stroke thickening, adaptive binarise.
- **Metrics.** Recall per stratum, before/after each preprocessing step; runtime cost.
- **Expected outcome.** Fax/halftone documents are the failure concentration; stroke
  thickening + upscale are the highest-yield preprocessing.
- **Stopping criterion.** Stop adding preprocessing when marginal recall gain < 3 points
  or per-page cost exceeds the 2 s budget.

### E-10 · Detector yield characterisation *(gated on P0-0 labels)*
- **Objective.** Establish what the detector actually finds on scanned customer drawings.
- **Hypothesis.** Production `ACCUMULATOR_THRESHOLD=150` is tuned to clean CAD line-art
  and is far too strict for scans; yield rises sharply as it falls, with false positives
  controlled by the existing ring-verification step.
- **Method.** Sweep accumulator × Canny × radius bounds over the rendered pages; score
  against golden labels where available, and report raw yield everywhere else.
  Additionally: preprocessing variants (contrast normalisation, deskew, upscale).
- **Metrics.** Pages-with-detection rate, circles/page, precision & recall vs golden,
  runtime/page.
- **Cost warning (measured).** A threshold sweep over 20 real pages **exceeded 10
  minutes** and was killed. Hough at low accumulator values on full-resolution scans is
  expensive, and cost rises sharply as the threshold falls. Two consequences: (a) the
  sweep must run on downscaled pages or in parallel, and (b) **latency is a first-class
  constraint on the recommended setting**, not an afterthought — a threshold that finds
  every hole but adds seconds per page is not shippable at 68-drawing scale.
- **Success.** A setting reaching ≥60 % of pages with ≥1 detection at ≥70 % precision,
  **within a per-page budget of ≤2 s**.
- **Failure.** No setting exceeds ~30 % page coverage without precision collapse → the
  Hough approach is wrong for this distribution; escalate to a learned detector (P3
  research) rather than continuing to tune.
- **Expected impact.** Decides whether the entire CV programme is viable on this corpus.

### E-9 · Prompt augmentation *(first consumer)*
- **Objective.** Does telling the model what CV found improve the model's own output?
- **Hypothesis.** A labelled context block raises model-native feature recall without
  raising hallucination.
- **Method.** `_context_blocks` gains a CV block; A/B same model, same seed.
- **Metrics.** Model-native hole recall (pre-injection), `no_entities`,
  hallucinated-feature rate, latency.
- **Success.** +10 points recall, no rise in hallucinated features.
- **Failure.** Hallucination rises — the model invents to satisfy the hint. Abandon
  steering; rely on injection.

### E-11 · Consumer-by-consumer ablation
- **Objective.** Attribute benefit per consumer rather than to "CV" as a blob.
- **Method.** Cumulative arms: baseline → +page-selection → +prompt → +EUD enrichment →
  +repair/normalise → +merge injection. Each arm adds exactly one consumer.
- **Metrics.** Full set (entity recall, `no_entities`, hole placement p50/p95 mm,
  dimension accuracy, quote-ready, clarification rate + actionability, false-ready,
  latency).
- **Success.** Each consumer shows a measurable, attributable delta.
- **Failure mode to watch.** A later consumer *undoes* an earlier one — e.g. injection
  positions overwritten by `hole_normalize`'s midline redistribution.

### E-12 · Feature-level confidence
- **Objective.** Does per-feature detector confidence predict correctness against golden?
- **Success.** AUC ≥0.7 → gate injection per feature. **Failure/null** → per-feature
  confidence is decoration; use one global threshold and say so.

### E-5 / E-6 (source and injection ablations) — unchanged, but **gated on E-10**.

---

## 6. Implementation plan

Iteration-sized, each independently verifiable.

| # | Task | Components | Files | Deps | Risk | Measurable outcome |
|---|---|---|---|---|---|---|
| **I-1** | Detector yield harness + sweep | vision | `engineering_parser/circles.py`, new `eval/cv_yield_eval.py` | — | Low | A yield/precision table across settings; a recommended default for scans |
| **I-2** | Golden labels, ≥25 drawings | eval | `eval/golden-geometry.schema.json`, labelling tool | — | Med (label quality) | `geometry_ok` + detector precision computable on real drawings |
| **I-3** | Scale anchor + outline in payload | vision | `factory_pipeline.py` `_stamp_cv_circles`, `geometry_cv.py` | I-1 | Low | px→mm possible; CV metadata on every IR |
| **I-4** | CV-driven page selection | vision | `drawing_task_plan.py:151`, `factory_pipeline.py:519` | I-3 | Low (cost) | Drawing page chosen correctly on multi-page sets |
| **I-5** | Prompt augmentation block | vision | `extract_eud.py:85`, `extract_eud_multipass.py:56` | I-3 | **Very low** | E-9 result; possibly the cheapest win available |
| **I-6** | QA aspect parity | kernel | `qa_drawing.py` | I-3 | Low | Transposed/hallucinated plates caught |
| **I-7** | `enrich_eud_from_cv` | vision | `eng_annotations.py`, `extract_eud*.py`, `eud_to_sketchir.py:348` | I-3, I-5 | Med | CV entities reach SketchIR through the EUD path |
| **I-8** | Provenance + uncorroborated honesty | kernel/eval | `merge.py`, `verify.py`, `geometry_honesty` (after F-002) | I-3 | Med | Uncorroborated geometry cannot be quote-ready |
| **I-9** | Measured centres in repair/normalise | kernel | `cad_j_repair.py:117-138`, `hole_normalize.py:32-44` | I-3, I-8 | **High** — sequencing vs midline redistribution | Fabricated rows replaced by measured positions |
| **I-10** | Direct merge injection | kernel | `merge.py` + new `cv_inject.py` | I-8, I-9, E-11 | **Highest** | Only if E-11 shows P1 consumers insufficient |

---

## 6a. Statistical methodology and stopping criteria

Applies to every producer experiment. Adopted because this corpus has already produced
three false conclusions from single-run deltas.

- **Sample size.** n≈25 labelled drawings gives a 95 % CI of roughly ±0.19 on a
  proportion near 0.5. Report the interval, never the point estimate alone. Differences
  inside overlapping CIs are **not** differences.
- **Paired comparison.** All detector settings run on the *same* drawings; compare paired
  (McNemar for detect/miss, bootstrap for count error). Paired testing is what makes
  n=25 usable.
- **Determinism.** CV is deterministic — no seed variance. Any VLM arm in the same
  experiment must pin sampling, or its noise (measured: hole counts 138 → 131 → 167 with
  no code change) swamps the comparison.
- **Multiple comparisons.** A threshold sweep tests many settings; the best-looking one
  is optimistically biased. Hold out ~20 % of labelled drawings, never touched during
  tuning, and report the chosen setting's performance on that split as the honest number.
- **Stopping criteria.** Stop tuning when either (a) held-out recall ≥60 % at ≥70 %
  precision within the 2 s/page budget, or (b) three consecutive parameter families yield
  < 3 points marginal recall — at which point Hough is the wrong tool for this
  distribution and the decision escalates to a learned detector (P3).
- **Pre-registration.** Write the expected outcome into the [experiment
  log](experiment-log.md) *before* running. Three of this iteration's near-misses were
  caught only because a prediction was on record.

## 7. Outstanding technical debt surfaced by this review

- **TD-A: the detector's tuning corpus does not match its deployment corpus.** 92 % on
  ParaCAD, ~15 circles/41 pages on customer scans. Any threshold "measured at the knee"
  is measured on the wrong distribution.
- **TD-B: `cv_circles` written, merged, persisted, never read.** Dead data on every IR.
- **TD-C: five independent position-fabrication sites** (`cad_j_repair`,
  `hole_normalize`, `cad_j_planner`, two in `extract_sketch`) with no shared policy and
  no shared source.
- **TD-D: the one-shot `extract_sketch` path has no context hook** while the EUD path
  has one — two prompt architectures with different capabilities.
- **TD-E: `qa_drawing` duplicates verify's feature-count logic** while ignoring
  `cv_circle_count`.

---

## 8. How to read the benchmark from here

Three rules, learned the expensive way this iteration:

1. **A component that works in isolation has not been integrated.** Assert the
   fingerprint in the *final persisted artifact* before running a corpus eval.
2. **Deltas under ~10 % on this corpus are noise** (138 → 131 → 167 with no related
   change). Do not attribute them.
3. **Check the producer before building consumers.** The pipe was empty; the plan
   assumed it was full.
