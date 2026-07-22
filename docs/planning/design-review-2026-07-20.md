---
title: Design review — is the CV programme the right work?
tags:
  - factory
  - architecture
  - planning
  - decision
---

# Design review — is the CV programme the right work?

**Date:** 2026-07-20 · **Type:** principal-architect design review · **Verdict:**
**the current roadmap optimises a second-order bottleneck. Recommend cancelling the
detector-improvement programme and redirecting to the document/text lane.**

This review challenges the roadmap in [cv-consumption-strategy](cv-consumption-strategy.md)
— including the parts I wrote — against three new measurements.

---

## 1. Three measurements that invalidate the current plan

### M-1 · Holes are a second-order blocker. Half the corpus does not need holes at all.

Splitting the 66 scored IRs by what actually blocks them:

| Population | Count | Top blockers |
|---|---:|---|
| **A — no geometry at all** | **33** | **27 have no OCR text whatsoever**; 6 have text but still no geometry |
| **B — geometry present but wrong** | **33** | `dimension_mismatch` **28** · `hole_position` 21 · `holes_off_plate` 16 |

Two consequences, both fatal to the current ordering:

- **A perfect hole detector helps zero of population A.** Those 33 drawings need a
  *dimension* — a scale reference — not holes. My own `geometry_cv` demonstrated this
  precisely: it recovered outlines on 14 of 14 dead drawings and still produced no
  entities, because without one millimetre value there is nothing to scale.
- **Within population B, `dimension_mismatch` (28) outranks `hole_position` (21)** — and
  a drawing whose dimensions disagree is not quote-ready no matter how perfect its holes
  are.

**The CV hole programme addresses, at best, the second-order blocker of half the corpus.**

### M-2 · The detector has no viable operating point. This is not a tuning problem.

Threshold sweep on 41 real customer pages:

| Accumulator | Pages with ≥1 circle | Total circles | Circles/page |
|---:|---:|---:|---:|
| **150** (production) | 6 / 41 | 15 | 0.4 |
| 120 | 15 / 41 | **307** | 20 |
| 90 | 32 / 41 | **1 920** | 60 |
| 60 | 38 / 41 | **6 780** | 178 |
| 40 | 41 / 41 | **11 658** | **284** |

There is no knee. Between 150 and 120 the yield goes from 15 circles to 307; by 40 it is
284 circles *per page* on drawings that have at most a dozen holes. Recall and precision
do not trade off gracefully here — they collapse. The existing ring-verification step,
which held false positives to 0/72 on synthetic data, does not rescue it on scans.

**This is not a mistuned detector. Hough circle detection is the wrong instrument for
photocopied, halftoned, handwritten documents.** A retuning programme would burn weeks
and, by the escalation criterion already written into the plan (three parameter families
yielding < 3 points), would terminate almost immediately.

### M-3 · The real bottleneck is text, and it has never been tested in production config.

27 drawings — **41 % of the corpus** — yield *no OCR text at all*, and 92 % of multi-page
documents are in that set. Every one of them fails for want of a number.

That was measured on the **`qwen9b`** doc lane. The production lane is **`pixelrag`**
(Unlimited-OCR + per-page fusion), which **has never been run against this corpus**.

---

## 1a. The ROI table — measured, not estimated

The question *"what fraction of failures would disappear if this subsystem became
perfect?"* is answerable from the run data. For each drawing I took its blocking clarify
codes, assigned each code an owning subsystem, and counted the drawings whose **entire**
blocker set belongs to one subsystem — those are the drawings that subsystem could
unblock alone.

**One correction was essential first.** `no_entities` is appended *on top of* the real
reason (**K-015**), so counting it as an independent blocker makes every drawing appear
to span two subsystems and drives every ceiling to ~0 %. Removing it and the other two
symptom codes (`degraded_flat_plate`, `topology_mismatch`) reveals the real structure:

| Subsystem | Blocks any | **Sole blocker** | **Ceiling** | Effort | Risk | Status |
|---|---:|---:|---:|---|---|---|
| **Document lane** | 41 | **34** | **52 %** | **~1 day** (already built, never run) | Low | **Never evaluated** |
| Dimension extraction | 28 | 0 | **0 %** | Weeks | Med | Partially built |
| **Hole geometry** | 26 | 2 | **3 %** | Weeks–months | **High** (no operating point) | Built, failing |
| VLM capability | 6 | 0 | 0 % | Months | High | — |
| Formed geometry | 2 | 0 | 0 % | Weeks | Med | Built |

**The document lane has a 52 % ceiling at roughly one day of effort. Hole detection has a
3 % ceiling at weeks of effort with no viable operating point. That is a ~17× difference
in maximum impact and a ~30× difference in ROI.**

### The finding that explains why component-wise work has been failing

**33 of 66 drawings have exactly one real blocker; the other 33 have two or more.** And
critically:

- **Dimension extraction is the sole blocker for _zero_ drawings** despite blocking 28.
  Dimension problems always co-occur with something else — so **fixing dimensions alone
  unblocks nothing measurable.**
- The same is true of hole geometry (sole blocker for 2).

This is why incremental subsystem optimisation has produced no benchmark movement, and it
splits the corpus into two strategies:

| Population | Size | Blocker structure | Correct strategy |
|---|---:|---|---|
| **A** | 33 | **One blocker: the doc lane** | **Fix one subsystem → 34 drawings unblock** |
| **B** | 33 | `dimension_mismatch` **and** `hole_position` together | **Must be fixed as a pair** — either alone yields zero |

**Population B cannot be moved by sequential subsystem work.** Any roadmap that schedules
dimensions and holes as separate efforts will show no benchmark movement until both
land — which is precisely the pattern of the last four investigations.

## 2. Critique of every current recommendation

| Recommendation | Correct? | Verdict |
|---|---|---|
| **P0-0 golden labels before tuning** | **Yes, but re-scoped** | The reasoning (three sources disagree, no arbiter) is sound and I stand by it. But labelling *holes* first serves a second-order problem. **Label dimensions and outlines first**, holes second. Same effort, an order of magnitude more decision value |
| **P0 improve detector yield on the production distribution** | **No — cancel** | Depends on the assumption that low yield is a tuning gap. **M-2 refutes it**: there is no operating point. Depends further on holes mattering most — **M-1 refutes that**. Simpler alternative: stop trying to detect holes deterministically and let the VLM count them (E-13 may confirm it already can) |
| **P1 prompt augmentation, additive-only** | **Correct, and now more attractive** | The additive-only constraint is right and important. With the detector cancelled, this becomes the *only* CV consumer worth building — and it is one `add()` call. But it is still gated on having something to say |
| **P2 direct IR injection remains conditional** | **Correct — and should now be conditional on much more** | Given M-1 and M-2 the trigger conditions are unlikely to be met. Keep the design; do not schedule the work |
| **Heuristics stay, CV replaces per-feature** | **Correct** | Sound and unaffected. The per-feature (not per-pipeline) replacement rule is the right invariant whenever a positional source does arrive |
| **E-13 as highest-priority experiment** | **Valuable, but not highest** | See §3 |

**The load-bearing assumption I got wrong, twice:** that the CV lane's problem was
*integration* (X-004), then *producer yield* (X-005). Both were true and both were
second-order. The first-order problem was always that **41 % of documents produce no text**
— visible in the very first run, in the `source_pages_unread` and empty-OCR counts, and
mis-prioritised because the CV work was already in flight.

---

## 3. Should E-13 be the highest-priority experiment?

**No — but run it second, and it may cancel a large programme.**

**What E-13 enables.** Scoring OCR / CV / VLM hole claims against golden labels
arbitrates the 83-claimed-vs-9-found disagreement. If the VLM's *count* proves reliable,
the responsibility split becomes: **VLM counts, CV positions, deterministic verifies** —
and most of the detector programme evaporates.

**Why it is not first.** It optimises the hole sub-problem, which M-1 shows is
second-order for population B and irrelevant for population A. Its maximum reach is ~21
drawings' worth of `hole_position`, behind `dimension_mismatch` in the same population.

**What is first: E-1.** Run the production `pixelrag` doc lane on the corpus.

| | E-1 (doc lane) | E-13 (hole arbitration) |
|---|---|---|
| Drawings it can affect | **33 (population A) + dimension accuracy in B** | ≤21, behind another blocker |
| Cost | **Config flip + sidecar bring-up (~1 day)** | Labelling effort first (~2 weeks) |
| Decision it settles | Whether 41 % of the corpus is recoverable at all | Which source owns hole count |
| If it succeeds | Population A moves to B; the whole benchmark shifts | Hole positions improve within B |
| If it fails | The doc lane is the ceiling → escalate OCR strategy | Detector work confirmed dead |

**E-1 has higher information value per unit cost by a wide margin, and it is already
built.** It has sat "gated" in the plan for the entire iteration while we built
downstream machinery for a problem behind it.

---

## 4. Should responsibilities be split rather than one subsystem solving everything?

**Yes — and the correct split is not the proposed one.**

The proposal is *VLM counts / CV positions / deterministic verifies*. That is a
reasonable split **for holes**, and it should be adopted if E-13 supports it. But it
answers a second-order question. The split that matters covers the whole pipeline:

| Concern | Owner | Why |
|---|---|---|
| **Text recovery from scans** | **Doc lane (Unlimited-OCR + fusion)** | The actual bottleneck; 41 % of documents produce nothing today |
| **Dimensions / numbers** | **OCR + `document_context`** | Already the authority; the top blocker in population B is dimensional |
| **Scale / frame** | OCR primary, **CV aspect as cross-check** | CV legitimately owns *ratio*; it needs no detector improvement to supply this |
| **Feature count** | **VLM** (pending E-13) | It already claims counts; the detector cannot compete |
| **Feature position** | Deferred — heuristics, with CV per-feature *if* a viable detector ever exists | M-2 says not from Hough |
| **Semantics / intent** | VLM | Locked EUD doctrine |
| **Adjudication** | **Deterministic verify** | Unchanged, non-negotiable |

Note what this buys: **CV's outline and aspect ratio are useful today, with no detector
work at all** — outline recovery already works (14/14 on dead drawings), and aspect is a
free QA cross-check. Those are the CV contributions worth keeping. Hole detection is the
part that does not work and should be dropped.

---

## 5. Simplification opportunities

The strongest engineering move available is **deletion**.

1. **Drop deterministic hole detection from the roadmap.** It does not work on this
   distribution (M-2), it addresses a second-order blocker (M-1), and keeping it alive
   costs a tuning programme, a labelling programme, an injection layer, a provenance
   model, and conflict-resolution rules. **Removing it removes all five.**
2. **Keep CV for outline + aspect only.** Both work today, both are cheap, and neither
   needs the injection machinery — outline feeds scale estimation, aspect feeds a
   four-line QA parity check.
3. **Do not build the provenance/corroboration model yet.** It exists to make injected
   geometry safe. With injection deferred, it is speculative complexity.
4. **Do not build the contribution protocol (A-1) yet.** It generalises a pattern that
   has not yet proved itself once.
5. **Collapse two prompt architectures into one.** `extract_sketch` has no context hook
   while the EUD path does (TD-D). One prompt path is simpler and makes any future
   augmentation land everywhere at once.

Net: the roadmap shrinks from roughly six workstreams to two — **doc lane** and
**dimension accuracy** — plus one cheap QA check.

---

## 6. Experiment triage

### Run immediately
- **E-1 · production `pixelrag` doc lane on the corpus.** Highest information value per
  cost; already built; settles whether 41 % of the corpus is recoverable.
- **E-14 (re-scoped) · scan-quality stratification for *text*, not circles.** Which
  document types yield no text, and does preprocessing recover them?
- **QA aspect parity** — a four-line check using CV output that already exists.

### Run after labels
- **E-13 · source arbitration** — but label **dimensions and outlines first, holes
  second**. May cancel the remaining detector work outright.
- **F-020 per-element metrics**, once golden geometry exists.

### Run after architecture changes
- **E-9 prompt augmentation** — only if a source with acceptable recall exists.
- **E-11 consumer-by-consumer ablation** — only if consumers get built.

### Cancel
- **E-10 detector yield characterisation** — **M-2 already answers it.** There is no
  operating point; further sweeping is confirmation, not information.
- **E-7 confidence-threshold sweep** — same reason; sweeping a detector we are dropping.
- **E-12 feature-level confidence** — presupposes a detector worth gating.
- **E-5 / E-6 CV source and injection ablations** — presuppose a producer.
- **All VLM benchmarking** — unchanged: no correctness metric, run-to-run variance
  (138 → 131 → 167), models compared blind, and the binding constraint is the doc lane.

---

## 7. Revised backlog

### P0 — must happen before anything else

| ID | Task | Rationale | Deps | Success criteria | Exit criteria |
|---|---|---|---|---|---|
| **R-1** | **Run the production `pixelrag` doc lane on all 68 drawings** | **Measured 52 % ceiling — the sole blocker for 34 of 66 drawings — at ~1 day of effort, already built, never evaluated. Highest ROI in the project by ~30×** | ingest + UOCR sidecars | Empty-OCR rate on multi-page drops below 25 % (from 92 %); ≥15 population-A drawings gain entities | If empty-OCR stays > 60 %, the doc lane is the ceiling → escalate to an OCR strategy review, not more CV work |
| **R-1b** | **Collapse symptom codes onto their cause** (K-015) | `no_entities` masking the real reason distorted the ceiling analysis to ~0 % for every subsystem and would distort every future prioritisation the same way. A measurement defect with strategic consequences | — | Each drawing reports its causal blocker; `no_entities` appears only when genuinely no cause is known | — |
| **R-2** | **Golden labels — dimensions + outline first, holes second** — ≥25 drawings | Nothing is verifiable without an arbiter; dimensions are the top blocker in population B | schema extension | ≥25 labelled, inter-annotator agreement ≥0.85 | Agreement < 0.7 → protocol underspecified; fix before labelling more |
| **R-3** | **Fix corpus-size gate + single-source `geometry_honesty`** (F-003, F-002) | The release gate cannot currently pass its own coverage check; the honesty scorer exists in two divergent copies | — | `bench-v2 gate` runs; one honesty implementation | — |
| **R-4** | **Benchmark history + pinned sampling** (F-004, F-025) | Deltas under ~10 % on this corpus are noise (138 → 131 → 167). Without this, every later result is unfalsifiable | R-3 | Two runs diff to a per-metric delta table with CIs | — |

### P1 — high value

| ID | Task | Rationale | Deps | Success criteria |
|---|---|---|---|---|
| **R-5** | **Population-B pair fix: dimensions AND hole position, shipped together** | **Measured: dimension extraction is the sole blocker for _zero_ drawings despite blocking 28.** Fixing it alone unblocks nothing. Population B needs both, so they must be scheduled as one deliverable with one success metric — not as two sequential subsystem efforts | R-1, R-2 | ≥8 population-B drawings reach quote-ready. *Partial credit is explicitly not success* |
| **R-6** | **CV outline → scale estimation for population A** | Outline detection *already works* (14/14). Combined with one OCR dimension it converts dead drawings into parts — and K-019 showed single-dimension parsing was the gap | R-1, R-2 | ≥10 of the 33 population-A drawings gain entities |
| **R-7** | **QA aspect parity check** | Four lines; uses CV output that exists; catches transposed/hallucinated plates | — | Detects ≥1 real mismatch on the corpus |
| **R-8** | **E-13 source arbitration** | May cancel all remaining detector work | R-2 | A defensible per-source reliability statement |

### P2 — conditional

| ID | Task | Condition to start |
|---|---|---|
| **R-9** | Prompt augmentation (additive-only) | A source with ≥60 % recall exists |
| **R-10** | Per-feature CV position replacement in heuristics | E-13 shows CV position is reliable where it fires |
| **R-11** | Direct IR injection | R-9 and R-10 both shipped and measured insufficient |

### P3 — future research

Learned detector for degraded scans (only if E-13 shows position genuinely matters and
Hough is confirmed dead) · contribution protocol (A-1) · multi-view reconciliation ·
handwriting corpus · fine-tuning · active learning from operator clarify answers.

---

## 8. What changed, and what it cost

**Hypotheses disproven this iteration**

| # | Hypothesis | Disproven by |
|---|---|---|
| H1 | The CV lane fails because Pipeline A output is discarded | X-004 — true but not the limiting factor |
| H2 | CV geometry has no consumers, so build consumers | Producer measurement — the pipe was empty (1 circle / 68 drawings) |
| H3 | Low CV yield is a tuning gap on the wrong distribution | **M-2 — no operating point exists; 15 → 307 → 11 658 circles** |
| H4 | Drawings simply lack holes, so low yield is correct | X-005 — 7 of 8 hole-rich drawings returned zero |
| H5 | **Holes are what block quote-ready** | **M-1 — 33 drawings need text, not holes; `dimension_mismatch` outranks `hole_position`** |

**Hypotheses still open**

- Does the production `pixelrag` lane recover the 27 no-text documents? *(R-1)*
- Is the VLM's hole count reliable? *(E-13)*
- Is the VLM's *dimension* reading reliable — the actually-important question? *(R-2/R-5)*

**Lesson.** Four investigations in sequence — integration, producer yield, hole
validity — each correct, each answering a question one level below the real one. The
error was not analytical; it was **prioritisation without a blocker census**. A single
population split (M-1) taken at the start of the iteration would have redirected all of
it. **Before optimising a component, measure what fraction of failures that component
can possibly address.** That number, not the component's own metrics, sets its priority.

---

## 9. Components recommended for deletion

Deletion is the highest-leverage move available. Each of these exists to serve the
cancelled hole-detection programme or is measurably dead weight.

| Component | Recommendation | Justification |
|---|---|---|
| `engineering_parser/circles.py` Hough detector | **Retire from the production path**; keep behind `FACTORY_CV_DETECT=0` default, or delete after R-1 lands | 3 % ceiling, no operating point (M-2). Its only live consumer is `verify.py:350`'s underfit gate, which fires on `max(ocr, cv)` and so is unaffected when cv=0 |
| `_stamp_cv_circles` + `cv_circles` payload/IR keys | **Delete** | Zero readers tree-wide (**K-023**); dead data written to every IR |
| CV **hole** extraction in `geometry_cv.py` (`_holes_within`, `HoleInPart`) | **Delete** | Serves only the cancelled programme |
| CV **outline + aspect** in `geometry_cv.py` | **KEEP** | Works today (14/14 on dead drawings), cheap, feeds scale estimation (R-6) and the QA parity check (R-7) with no detector work |
| `ir_from_cv.py` injection builder | **Keep unbuilt-upon, do not extend** | Correct design; no viable source. Deleting loses the design, keeping it costs nothing |
| `_cv_fallback_ir` in `pipeline_a.py` | **Keep** | Independent of hole detection — it converts dead ends into an answerable clarify using the outline alone |
| Provenance / corroboration model (CVI-4) | **Do not build** | Speculative complexity: it exists to make injected geometry safe, and injection is deferred indefinitely |
| Contribution protocol (A-1) | **Do not build** | Generalises a pattern that has not yet succeeded once |
| `run_ai_test_eval.py` (v1 harness) | **Plan removal after R-4** | Superseded by benchmark v2; duplicated `geometry_honesty` is a live correctness risk (**D-001**). Still the ops call-site, so remove deliberately, not opportunistically |
| E-5 / E-6 / E-7 / E-10 / E-12 experiment designs | **Delete from the plan** | All presuppose a viable deterministic hole detector |

**Net effect:** roughly six planned workstreams collapse to two — document lane and the
population-B pair fix — plus one four-line QA check.
