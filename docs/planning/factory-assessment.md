---
title: FACTORY technical assessment & execution plan
tags:
  - factory
  - planning
  - assessment
---

# FACTORY technical assessment & execution plan

**Date:** 2026-07-20 · **Author:** Lead AI/ML Architect review · **Basis:** the 68-drawing
[AIテストデータ run](../evaluation/ai-test-run.md), a code trace of the extraction
path, a review of [Benchmark Suite v2](../evaluation/benchmarks.md), and the corpus
inventory in [dataset registry](dataset-registry.md).

This document is opinionated. Where I recommend *not* doing something, the reason is
stated. Companion documents: [engineering backlog](factory-backlog.md),
[experiment designs](factory-experiments.md), [known issues](known-issues.md),
[technical debt](tech-debt.md), [lessons learned](lessons-learned.md).

---

## 0. The one-paragraph verdict

FACTORY's **verification and honesty layer is production-grade and should not be
touched**; its **geometry acquisition layer does not exist yet**. Across 68 real
customer drawings the pipeline produced zero quote-ready parts and — critically —
zero false-ready ones: it failed honestly, every time. The reason it failed is
structural, not tuning: **SketchIR entities are only ever derived from OCR text or a
VLM's JSON, and no code path converts pixels into geometry.** A validated CV circle
detector (92 % recall on ParaCAD) already exists in-tree but was deliberately left
unwired. The highest-value work is therefore not model swaps or prompt engineering —
it is (a) restoring trust in the measurement chain, which currently has three
harness defects that invalidate the document-level numbers, and (b) wiring a real
pixel-geometry lane into IR. Everything else is downstream of those two.

---

## 1. Current state

### 1.1 What is genuinely working — do not disturb

| Capability | Evidence | Assessment |
|---|---|---|
| **Deterministic verification + geometry honesty** | 0 false-ready across 68 drawings; 13 failure reasons scored in `geometry_honesty` | **The moat. Production-grade.** A pipeline that stops honestly is categorically safer than one that emits confident wrong CAD to a shop floor. |
| **Failure attribution in Benchmark v2** | `status.py:28-137`, `counts_toward_model_accuracy` at `summary.py:84` | Genuinely well-built. Infra outages cannot depress the model score. Rare in internal benchmarks; keep it. |
| **CV circle detection** | 32 % → 92 % recall on ParaCAD (`CV-DETECTION-PIPELINE.md:86`) | Validated and **unwired**. This is the single largest piece of already-paid-for engineering sitting idle. |
| **Emit lane** | CadQuery AP242 → STEP, DXF/unfold, OpenSCAD; volume/bounds recorded | Works. Not the bottleneck. Do not invest here. |
| **VLM doc reading (single-page)** | Reads handwritten JA fax memos: `SUS2B t2mm`, `88°`, `×2枚`, 高さ147/幅779 | Better than expected. The 9B is *not* the weak link on single-page documents. |
| **Thickness harvest** | `merge.harvest_sheet_thickness` recovered 2.0/3.0 mm correctly | Works, and notably works where the eval harness reported failure — see §1.3. |
| **Clarify policy fail-closed** | `clarify_policy.is_hard` (`:87`) blocks unknown codes | Correct default. Keep. |

### 1.2 Where engineering effort has already been spent

Substantial ground is already covered and **must not be re-proposed**: kernel P0–P3,
sheet-metal bend (P5.4), CadQuery/STEP/DXF emit (P8.1–8.2), Pipeline A strangler,
CAD-J runtime reflection, six production-hardening slices including false-ready
scoring, and all eight phases of the benchmark framework. There is also an explicit
**rejected-and-measured** list (EUD path, OCR upscale floor, adaptive threshold,
gradient-radial verification, multi-query RRF, reflexion self-correction) — these
were tried, measured, and found net-negative or neutral. Re-proposing them without
new evidence would be waste.

### 1.3 The benchmark result, correctly interpreted

The run produced 0/68 quote-ready, missing all three tier floors (80/60/40 %) by the
full margin. Two clusters, with **disjoint clarify codes** — an unusually clean signal
that they are different problems:

- **Cluster A — no geometry at all: 28 samples (41 %).** `no_entities` (28),
  `source_pages_unread` (22), `form_only_no_drawing` (6). Strongly associated with
  multi-page documents: **92 % of multi-page samples produced empty OCR text and
  zero entities**, vs 12 %/24 % for single-page.
- **Cluster B — geometry attempted but wrong: 37 samples (54 %).**
  `dimension_mismatch` (26), `hole_position` (21), `holes_off_plate` (13),
  `feature_count_underfit` (5).

**Empty OCR text predicted zero entities in 28 of 28 cases, without exception.** That
is the fingerprint of a system with no pixel-geometry lane. Even the successes are
thin: of 65 IRs, 33 have zero entities, 27 have exactly one, only 5 have more than
one. "Working" means *one plate outline*.

!!! danger "Three harness defects invalidate the document-level numbers"
    The reported "`document_context` filled 0/68 on every field" is **an eval-harness
    artefact, not a product defect**. `run_ai_test_eval.py` (a) parses the ingest
    payload captured *before* the pipeline runs (`:294-295`), (b) reads only
    `chunk["content"]` while the doc markdown lands under `chunk["text"]`
    (`:168-169`), and (c) overwrites the pipeline's correctly-populated context with
    the empty one (`:342`). Proof: `sheet_thickness_mm` came out **correct** on the
    same samples, because it travels through `merge_sketch_ir`, which reads
    `content or text`. Any plan built on the 0/68 figure would be built on sand.

---

## 2. Gaps, and why each matters

### G1 — No pixel→geometry lane *(severity: critical)*
Entities come only from OCR regex (`constraint_graph.py:228-244`) or VLM JSON.
`detect_lines` (`lines.py:43-135`) is run-length clustering over 24 sampled rows used
solely to count views; its segments never become entities. `circles.py`'s
`cv2.HoughCircles` is **not imported by `engineering_parser/__init__.py`** and never
called by `parse_drawing_page`; its output writes advisory metadata only, with the
injection step still an unimplemented parenthetical (`factory_pipeline.py:95`).
**Why it matters:** this is the direct cause of the 51 % `no_entities` rate and the
perfect empty-OCR → zero-entity correlation. No amount of prompt or model work fixes
a missing lane. It is also why the system cannot degrade gracefully: without text it
produces *nothing* rather than *approximate geometry*.

### G2 — Measurement chain is not trustworthy *(severity: critical)*
Three harness defects (§1.3), plus `geometry_honesty` **duplicated rather than
imported** (`metrics/geometry_honesty.py:23-94` is a verbatim copy of
`run_ai_test_eval.py:182-258`) — for the most trust-critical metric in the system,
violating the suite's own stated invariant. Plus `require_total: 69` in
`factory-release.yaml:24` against a 68-drawing corpus, which hard-blocks the gate on
coverage.
**Why it matters:** every engineering decision below depends on the benchmark telling
the truth. Two copies of the honesty scorer will drift, and the drift will be silent
and in the direction of the thing you least want to be wrong about.

### G3 — No ground truth on real drawings *(severity: high)*
`ai-test-data` has **no golden SketchIR** (`datasets/README.md:73`); the adapter
yields `golden=None` for every PDF. ParaCAD (100 real industrial drawings,
Apache-2.0) likewise — documented in-tree as "the honest gap".
**Why it matters:** without golden geometry the release gate measures *quote-ready
rate*, not *correctness*. You cannot currently detect a regression that makes CAD
subtly wrong while keeping it "ready" — the exact failure the honesty layer exists to
prevent. Synthetic corpora have golden IR but are printed-text renders, so they do
not exercise the real failure surface.

### G4 — No benchmark history or regression gate *(severity: high)*
No baseline file, no run-to-run diff, no trend store; `experiments/` is gitignored so
results are not even retained. Nothing in `.github/` invokes the gate despite exit
codes being wired. The README itself notes runs before 2026-07-17 are not comparable
— and nothing would have caught that.
**Why it matters:** a benchmark that cannot compare two runs cannot tell you whether
your work helped. That is the whole purpose.

### G5 — Geometry metrics are too coarse *(severity: medium-high)*
Holes are scored as a **bag of diameters with no position term**
(`bench_metrics.py:152`); hole position appears only as a binary 0.5 mm flag inside
honesty. There is **no profile/contour comparison at all** — no IoU, no Hausdorff, no
area error. Bounds and volume are binary tolerance checks.
**Why it matters:** "hole count correct, positions 40 mm off" scores identically to
correct. You cannot measure incremental progress on Cluster B (54 % of the corpus)
with binary metrics — improvements will be invisible and therefore unmanageable.

### G6 — Multi-page and multi-view handling *(severity: high, but see caveat)*
92 % of multi-page samples yielded nothing. 27 of 68 documents are multi-page, up to
21 pages.
**Why it matters:** 37 % of the corpus is currently unaddressable.
!!! warning "Confounded — measure before building"
    This run used the **`qwen9b` doc lane** (a single VLM call), not the production
    **`pixelrag`** lane (Unlimited-OCR + *per-page* fusion). Per-page fusion may
    already handle this. **Do not build a multi-page fix until the production lane is
    measured** — you may be fixing a lane you don't ship.

### G7 — No statistical treatment *(severity: medium)*
No confidence intervals, no repeated-run variance, VLM sampling unpinned. A
`facet_accuracy_floor: 0.60` is applied to n=14, where the 95 % CI spans roughly
±0.25.
**Why it matters:** at that width the gate cannot distinguish a real regression from
sampling noise, so it will either block good work or pass bad work — and you won't
know which.

### G8 — Handwriting accuracy unmeasured *(severity: medium)*
No corpus contains genuine pen strokes; `handwritten-sketch` is synthetic printed
text. The customer corpus is substantially handwritten fax memos.
**Why it matters:** the product's actual input distribution is unrepresented in every
corpus that has ground truth. You are optimising against the wrong distribution.

### G9 — Missing golden fields for formed parts *(severity: medium)*
No corpus carries PCD/hole-pattern or bend-angle golden fields;
`golden-geometry.schema.json` stops at `hole_centers_mm`/`bounds_mm`/`volume_mm3`, and
no generator emits L-profile/bend/hopper/tray ground truth despite the schema
enumerating those families.
**Why it matters:** sheet-metal bend (P5.4) shipped with no way to score it.

---

## 3. Priorities — what to do next

The ordering principle: **restore measurement integrity first, then build the missing
lane, then optimise.** Building on an untrustworthy benchmark is the most expensive
mistake available here.

### P0 · Restore trust in the measurement chain

Nothing below P0 can be evaluated until P0 lands. This is roughly one engineer-week
total and unblocks everything.

#### P0-1 · Fix the eval harness document-context wiring
- **Objective:** the eval must score the text the pipeline actually produced.
- **Why:** three defects (§1.3) make every document-level number meaningless; one of
  them silently overwrites correct product output with empties.
- **Impact:** converts an entire class of reported failures from "unknown" to
  "measured". May move several samples out of clarify with no product change at all.
- **Dependencies:** none.
- **Effort:** 0.5 day.
- **Risks:** low. Risk of *not* doing it: the team spends weeks fixing a parser that
  is not broken.
- **Success:** re-running the corpus yields non-zero fill rates; `sheet_thickness_mm`
  and `document_context.thickness_mm` agree on the samples where merge already
  succeeds.

#### P0-2 · Single-source `geometry_honesty`
- **Objective:** one implementation, imported by both v1 and v2.
- **Why:** two copies of the release-blocking honesty scorer will drift silently.
- **Impact:** eliminates a whole class of "the gate said X but the eval said Y".
- **Dependencies:** none. **Effort:** 0.5 day.
- **Risks:** must extract the pure-dict logic without dragging httpx/factory imports
  into the metrics package — that coupling is why it was copied.
- **Success:** one module; byte-identical scores on a replayed run; import assertion
  in tests.

#### P0-3 · Corpus-size and coverage correctness
- **Objective:** `require_total: 68`; document that "69" counted the guide PDF.
- **Why:** the gate currently hard-blocks on coverage against a corpus that cannot
  reach 69. Also de-duplicate on `(tier, id)` — two genuine same-name-different-tier
  drawings exist and ID-only keying silently drops them.
- **Impact:** the release gate becomes runnable at all. **Effort:** 0.5 day.
- **Success:** `bench-v2 gate` completes and reports 68/68 coverage.

#### P0-4 · Benchmark history + regression baseline
- **Objective:** retain a committed baseline metrics file; add `bench-v2 compare
  <run-a> <run-b>`; stop gitignoring run summaries (keep artifacts out, keep
  `metrics.json` + `manifest.json` in).
- **Why:** you cannot currently answer "did this change help?"
- **Impact:** every subsequent task becomes measurable. This is the force multiplier.
- **Dependencies:** P0-1..3 (baseline must be trustworthy before freezing it).
- **Effort:** 2 days.
- **Risks:** freezing a baseline too early bakes in a bad number — freeze *after* the
  production-lane run (P0-5).
- **Success:** two runs diff to a per-metric delta table with the git SHA of each.

#### P0-5 · Establish the true production-lane baseline
- **Objective:** re-run the 68-drawing corpus on the **`pixelrag`** lane with the
  ingest sidecar and compile/render services up — the topology actually shipped.
- **Why:** the current baseline was measured on `qwen9b` without sidecars. G6
  (multi-page) is confounded by exactly this. **Do not prioritise engineering off a
  non-production lane.**
- **Impact:** either confirms multi-page is a real product gap (→ P1-1 is critical) or
  reveals it as a lane artefact (→ P1-1 drops out entirely). That is a multi-week
  swing in plan, decided by one run.
- **Dependencies:** WS access or a container runtime; P0-1..3.
- **Effort:** 1 day (mostly bring-up).
- **Risks:** GPU contention; do not run overlapping factory jobs.
- **Success:** a committed baseline on the production lane, with the multi-page
  question answered yes/no.

### P1 · Build the missing geometry lane

#### P1-1 · Wire CV detection into IR as a first-class geometry source
- **Objective:** promote `circles.py` (and a real line/contour detector) from advisory
  metadata to actual SketchIR entities and features, behind a confidence gate, with
  provenance recorded per entity.
- **Why:** this is G1, the direct cause of 51 % `no_entities`. The detector already
  exists and already scores 92 % recall. The injection was deferred on 57 % *exact
  count* — but exact count is the wrong bar for a **proposal** lane whose output is
  verified downstream. SHINRAI's architecture is explicitly propose-then-verify; a
  92 %-recall proposal that `verify.py` and the honesty scorer adjudicate is exactly
  the shape the system is built for.
- **Impact:** the largest single available lift. Directly attacks 41 % of the corpus
  and breaks the empty-OCR → zero-entity determinism. Also gives the system graceful
  degradation it currently lacks.
- **Dependencies:** P0 (to measure it); per-element metrics (P2-1) to tune it.
- **Effort:** 2–3 weeks.
- **Risks:** **the real one is false-ready.** Injecting CV-proposed geometry could
  manufacture plausible-but-wrong parts that pass verify. Mitigation is
  non-negotiable: every injected entity carries `source=cv` provenance; honesty
  scoring treats CV-only geometry as requiring corroboration; **the release gate's
  zero-false-ready criterion is absolute and this task fails if it moves off zero.**
- **Success:** `no_entities` rate falls by ≥20 points on the production baseline;
  **false-ready stays exactly 0**; ≥80 % of injected entities corroborated by OCR or
  VLM where both are available.

#### P1-2 · Ground-truth labelling of real drawings
- **Objective:** hand-label golden SketchIR for a stratified subset — 25–30 of the
  customer corpus, and/or ParaCAD (Apache-2.0, publishable).
- **Why:** G3. Without this the gate measures readiness, not correctness, and P1-1's
  central risk (false-ready) cannot be measured at all.
- **Impact:** converts the benchmark from "did it finish?" to "was it right?". This is
  the difference between a demo metric and an engineering metric.
- **Dependencies:** an extended `golden-geometry.schema.json` covering hole patterns
  and bend angles (G9).
- **Effort:** 2–3 weeks including tooling; ~30–60 min per drawing to label.
- **Risks:** label quality. Requires a domain reviewer; two-pass with disagreement
  adjudication. Customer data cannot leave the WS — prefer ParaCAD for anything
  shareable.
- **Success:** ≥25 real drawings with golden geometry; `geometry_ok` computable on
  real drawings for the first time.

#### P1-3 · Multi-page / multi-view handling — **conditional on P0-5**
- **Objective:** per-page doc extraction with view-role classification and cross-view
  reconciliation.
- **Why:** 37 % of the corpus is multi-page. **But** this may already work on
  `pixelrag`.
- **Impact:** potentially large; potentially zero. **Effort:** 2 weeks if needed.
- **Success:** multi-page empty-OCR rate below the single-page rate.
- **Decision rule:** if P0-5 shows multi-page parity on `pixelrag`, **cancel this
  task** and reallocate to P1-1.

### P2 · Make Cluster B measurable, then fix it

#### P2-1 · Per-element geometry metrics
- **Objective:** profile IoU, per-hole position error in mm (distribution, not
  binary), diameter error, feature-count precision/recall.
- **Why:** G5 — Cluster B is 54 % of the corpus and currently unmeasurable at the
  margin. Binary metrics make incremental progress invisible.
- **Impact:** turns the largest cluster from unmanageable into trackable.
- **Dependencies:** P1-2 (needs golden geometry to compare against).
- **Effort:** 1 week. **Success:** run reports p50/p95 hole-position error in mm.

#### P2-2 · `document_context` pattern coverage
- **Objective:** markdown normalisation (strip `|`, `*`, `#`, full-width colon) before
  matching; `_MATERIAL` accepts `SUS2B`/bare `SUS`; `_QTY` accepts JA counters
  (`×2枚`, `2個`, `計2`); labels tolerate separators.
- **Why:** real but **much smaller than the 0/68 headline implied** — most of that was
  the harness. Note thickness is *not* broken.
- **Impact:** removes spurious clarifies; unblocks material/thickness downstream.
- **Dependencies:** P0-1 (else you cannot tell if it worked).
- **Effort:** 2 days + fixtures. **Success:** fill rate measured and non-trivial on
  the production baseline; a real fax-memo fixture in the test suite.

#### P2-3 · Hole placement correctness
- **Objective:** attack `hole_position` (21) + `holes_off_plate` (13).
- **Why:** the dominant Cluster B codes. Note `hole_normalize.py:102-104` returns *all*
  holes as off-plate when no primary rect exists — so this partly reduces to P1-1.
- **Dependencies:** P1-1, P2-1. **Effort:** 1–2 weeks.
- **Success:** p95 hole-position error < 2 mm on the labelled subset.

#### P2-4 · CI regression gate
- **Objective:** run the fast lane (`vision_eud` on golden corpora) per PR; full gate
  nightly on WS.
- **Why:** G4. Effort is wasted if regressions land silently between runs.
- **Dependencies:** P0-4. **Effort:** 3 days.
- **Success:** a PR that regresses facet accuracy beyond CI bounds fails.

### P3 · Deferred — and why

- **Model swaps (Gemma/InternVL/Pixtral/Molmo/Llama-Vision):** the 9B is not the
  bottleneck — it read handwritten fax memos correctly. Swapping models while the
  geometry lane is missing changes nothing structural. **Evaluate only after P1-1**,
  when the VLM is one input among several and there is a real metric to compare on.
  Designs are in [experiments](factory-experiments.md#model-evaluations) ready to run.
- **Fine-tuning / QLoRA on CAD-J:** premature. Fine-tuning without golden data
  (G3) optimises an unmeasured objective. Revisit after P1-2.
- **Multi-agent reasoning, active learning, synthetic-data expansion:** all
  legitimate, all downstream of a working measurement chain.
- **Anything on the rejected-and-measured list** (EUD path, OCR upscale floor,
  adaptive threshold, gradient-radial verification, reflexion): do not revisit without
  new evidence. They were measured and found wanting.

---

## 4. What I explicitly recommend against

- **Do not replace deterministic verification with model judgement.** The 0-false-ready
  result is the single best number in this report and it is produced by the
  deterministic layer. Every proposal lane added must terminate in it.
- **Do not chase the ready-rate directly.** Ready-rate is trivially gameable by
  loosening clarify policy, and the honesty scorer exists to stop exactly that. Chase
  `geometry_ok` against golden data instead — which requires P1-2 first.
- **Do not tune prompts against the current benchmark.** With ±0.25 CIs at n=14 and no
  regression baseline, you cannot distinguish a prompt improvement from noise.
- **Do not build the multi-page fix before P0-5.** It may be a lane artefact.

---

## 5. Decision log for this assessment

| Decision | Rationale |
|---|---|
| Measurement integrity before features | Three harness defects already produced one false conclusion (§1.3). Building on that is the most expensive error available. |
| Wire existing CV rather than build new detection | 92 % recall already validated; the gap is integration, not detection. |
| Reject "57 % exact count" as the blocker for injection | Wrong bar for a proposal lane in a propose-then-verify architecture. Recall matters; exactness is verify's job. |
| Ground truth before model swaps | Cannot compare models without a correctness metric. |
| Multi-page work gated on a measurement | Confounded by lane choice; one run resolves a multi-week question. |
