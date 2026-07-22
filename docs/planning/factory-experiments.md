---
title: FACTORY experiment designs & model evaluations
tags:
  - factory
  - planning
  - experiments
---

# FACTORY experiment designs & model evaluations

Experiments backing the [technical assessment](factory-assessment.md). Each is
written so it can be run and adjudicated without further design work. Results are
recorded in the [experiment log](experiment-log.md).

**Standing rule for every experiment here:** *false-ready must remain exactly 0.* Any
result that lifts a headline metric while moving false-ready off zero is a **failure**,
not a trade-off. The deterministic verification layer is not a tuning parameter.

---

## E-1 · Does the production doc lane fix multi-page? *(run first)*

- **Problem.** 92 % of multi-page documents (25 of 68) yielded empty OCR text and zero
  entities on the `qwen9b` lane. Production ships `pixelrag` (Unlimited-OCR + per-page
  fusion), which was not what was measured.
- **Hypothesis.** Per-page fusion substantially closes the multi-page gap; the observed
  failure is largely a lane artefact rather than a product defect.
- **Implementation.** Bring up ingest (`:8209`), Unlimited-OCR (`:9011`),
  compile/render (`:8421`/`:8422`). Run the 68-drawing corpus twice —
  `FACTORY_DOC_LANE=pixelrag` and `=qwen9b` — same SHA, same model, everything else
  fixed. Requires the harness fixes (F-001..3) first or the doc-level numbers repeat
  the earlier artefact.
- **Datasets.** `ai-test-data`, 68 drawings (27 multi-page).
- **Models.** Unlimited-OCR + the current 9B VLM. No model change — that is the point.
- **Metrics.** Empty-OCR rate and zero-entity rate, split single- vs multi-page;
  `no_entities` count; ready-rate; false-ready.
- **Success.** Multi-page empty-OCR rate ≤ 25 % on `pixelrag` (from 92 %).
- **Failure.** Multi-page empty-OCR rate stays > 60 % → confirmed product gap.
- **Expected outcome.** Partial improvement — I expect `pixelrag` to help materially
  but not fully, because per-page fusion addresses *text extraction* while
  view-role reconciliation across pages is genuinely unbuilt.
- **Follow-up.** Success → **cancel F-015**, reallocate two weeks to F-011. Failure →
  F-015 becomes P1. Either way, freeze the `pixelrag` run as the baseline (F-004).

---

## E-2 · Can CV-proposed geometry break the OCR dependency without breaking honesty?

- **Problem.** Empty OCR text predicted zero entities in **28 of 28** cases. Entities
  derive only from OCR regex or VLM JSON; no pixel→geometry path exists. A validated
  Hough circle detector (92 % recall on ParaCAD) sits unwired because *exact count* is
  57 %.
- **Hypothesis.** In a propose-then-verify architecture, recall is the right bar for a
  proposal lane and exactness is verification's job. Injecting CV-detected circles as
  provenance-tagged hole features will cut `no_entities` substantially **while
  false-ready stays at 0**, because `verify.py` + `geometry_honesty` adjudicate every
  proposal.
- **Implementation.**
  1. Call `circles.py` from `parse_drawing_page`; carry `DetectedCircle` → hole
     features with `source="cv"`, `confidence`, and pixel→mm scale provenance.
  2. Corroboration model: a CV-only feature that no OCR dimension or VLM output
     supports is marked `uncorroborated`; honesty treats an IR whose geometry is
     wholly uncorroborated as **not** quote-ready regardless of verify score.
  3. Gate injection on detector confidence; sweep the threshold.
  4. Ablate: OCR-only (control) · OCR+CV · CV-only (empty-OCR samples).
- **Datasets.** `ai-test-data` 68 for `no_entities`/false-ready; ParaCAD 100 for
  detector recall; `synth_sketch` 72 with golden IR for correctness regression.
- **Models.** No new model. Deliberately: this tests whether the *architecture* is the
  bottleneck, with the model held constant.
- **Metrics.** `no_entities` rate (primary); **false-ready (hard gate, must be 0)**;
  hole count P/R; per-hole position error once F-020 lands; corroboration rate;
  `geometry_ok` on synthetic golden as a regression check.
- **Success.** `no_entities` −20 points or more; false-ready = 0; no `geometry_ok`
  regression on synthetic.
- **Failure.** Any false-ready > 0 that the corroboration model cannot remove, **or**
  a synthetic `geometry_ok` regression — either means the proposal lane is
  manufacturing geometry rather than detecting it.
- **Expected outcome.** Large drop in `no_entities`; a rise in `dimension_mismatch`
  and `hole_position` as samples move from Cluster A into Cluster B. **That is
  progress, not regression** — and the reporting must say so explicitly, or the run
  will be misread as a step backwards.
- **Follow-up.** Success → F-011 (contours/outlines) with the same pattern. Failure →
  keep CV advisory-only and escalate corroboration design before retrying.

---

## E-3 · What is the actual correctness of the pipeline on real drawings?

- **Problem.** No real-drawing corpus has golden geometry, so the gate measures
  *quote-ready rate*, never *correctness*. A subtly-wrong-but-ready result is
  currently undetectable — the precise failure the honesty layer exists to prevent.
- **Hypothesis.** Measured `geometry_ok` on real drawings will be **materially lower**
  than the 47.6 % honest baseline on synthetic drawings, because real scans carry
  handwriting, multi-view layout and annotation noise that synthetic renders lack.
- **Implementation.** Extend `golden-geometry.schema.json` (hole patterns/PCD, bend
  angles, formed families). Build a labelling tool that renders the drawing beside an
  IR editor. Label a stratified sample — 25–30 drawings across tiers, prefer ParaCAD
  for anything shareable. Two-pass labelling with disagreement adjudication by a
  domain reviewer; report inter-annotator agreement.
- **Datasets.** ParaCAD (Apache-2.0, publishable) and/or `ai-test-data` (WS-only).
- **Metrics.** `geometry_ok`; facet accuracy; profile IoU; per-hole mm error;
  inter-annotator agreement (a label set nobody agrees on is not ground truth).
- **Success.** ≥25 labelled drawings, agreement ≥0.85, `geometry_ok` computable and
  reported with a confidence interval.
- **Failure.** Agreement < 0.7 → the labelling protocol is underspecified; fix the
  protocol before generating more labels.
- **Expected outcome.** A sobering number that becomes the real baseline.
- **Follow-up.** Unblocks E-4 and F-030 (model comparison). Publish the ParaCAD subset
  if licensing permits — it is a genuine contribution and costs nothing extra.

---

## E-4 · Which VLM is actually best for this task? *(gated on E-3)*

- **Problem.** Model choice is currently unevidenced for the geometry task.
- **Hypothesis.** Model choice is **second-order** relative to the missing geometry
  lane; candidates will differ by less than E-2's architectural change.
- **Implementation.** `bench-v2 compare` across candidates (§ below), OCR held
  constant, same prompts, same seed, pinned sampling. Run **after** E-2 so the VLM is
  one input among several rather than the sole geometry source.
- **Datasets.** Labelled real subset from E-3 + `synth_sketch` 72 golden.
- **Metrics.** `geometry_ok`, facet accuracy, per-hole mm error, JA text fidelity,
  tokens/sec, VRAM, `model_success_rate`, `valid_json_rate`.
- **Success.** A candidate beats the incumbent by more than the bootstrap CI on
  `geometry_ok`.
- **Failure / null.** All candidates within CI → **keep the incumbent** and record that
  model choice is not the lever. A null result here is a valuable, publishable-internally
  finding, not a wasted experiment.
- **Expected outcome.** I expect a null or small effect. State that prediction up front
  so a null is not retro-fitted into a false win.

---

## Model evaluations {#model-evaluations}

Qwen excluded per instruction. All candidates must be self-hostable (invariant #4 —
no cloud inference on tenant data) and licence-clean. Hardware reference: the H200
(143 GB) used for the current baseline; client boxes are RTX 6000 Ada 48 GB, which is
the **real** deployment constraint — a model that only fits the H200 is not shippable.

| Model | Why evaluate | Problem it may solve | Hardware | Expected strengths | Expected weaknesses |
|---|---|---|---|---|---|
| **Gemma 4 Vision (26B-A4B QAT + mmproj)** | Already the SHINRAI genius; on-prem, engraved, JA-deep. Zero new licence/ops surface. | Highest-quality JA reading of handwritten memos; already trusted for correctness-critical JA. MoE ≈4B active so it is fast despite size. | ~28 GB with KV quant; fits 48 GB client box alongside utilities | Strongest JA keigo/domain depth measured in-house; multimodal + tools in one model; no new deployment | Not drawing-specialised; **must not be given bbox authority** — TRUST law, VLM bbox measured ≈1.5 % accuracy |
| **InternVL3 (8B / 38B)** | Consistently strong OCR/document benchmarks; 8B fits client hardware. An InternVL2.5-8B-AWQ path already exists in-tree (`FACTORY_GENIE_VL_*`), so integration is partly paid for. | Dense annotation reading; technical-drawing text at small scale | 8B-AWQ ≈ 10 GB; 38B needs H200-class | Document/chart understanding; existing wiring | CJK handwriting less proven than Gemma; licence terms need re-checking per release |
| **Pixtral 12B** | Apache-2.0 — cleanest licence of the set. Native multi-image input. | **Multi-view/multi-page reconciliation** (E-1's residual gap) — native multi-image is a structural fit for a 21-page drawing set | ~24 GB fp16; fits 48 GB | Genuine multi-image reasoning; permissive licence | Weaker JA than Gemma; larger than InternVL-8B for similar single-page work |
| **Molmo 7B-D** | Trained with **pointing/localisation** supervision — the one candidate with a plausible claim to spatial grounding. | Hole *positions*, not just counts — directly targets Cluster B's dominant codes | ~16 GB | Localisation is its differentiator | **Do not grant bbox authority** without an IoU gate against golden; prior VLM bbox tests failed the TRUST bar decisively. Weak JA expected |
| **Llama 3.2 Vision (11B / 90B)** | Broad ecosystem, well-understood ops | General baseline / control arm | 11B ≈ 22 GB | Tooling maturity, predictable behaviour | Llama Community Licence needs review; JA and document-specialist performance both expected below the field |

**Recommended evaluation order, and why:** Gemma 4 Vision first (it is already
deployed and trusted — if it wins, the change is free), then Pixtral (multi-image is
the one *structural* capability nothing else offers), then Molmo (localisation is the
one *targeted* capability for Cluster B), then InternVL3 and Llama as controls.

!!! warning "The TRUST law constrains every candidate"
    No VLM draws bounding boxes. Deterministic extractors own coordinates; the model
    reads, proposes and verifies. Molmo's pointing ability is interesting **as a
    proposal signal only**, and adopting it as a coordinate source would require
    clearing an IoU gate against golden data that no VLM has yet cleared.

---

## Research ladder

### Immediate (now — 4 weeks): fix what is measurably broken
Harness defects · production-lane baseline · CV geometry injection · golden labelling.
All have known mechanisms and predictable payoff. **No research risk.**

### Medium-term (1–3 months): make the largest cluster tractable
Per-element metrics · multi-view reconciliation (if E-1 confirms) · hole placement ·
structured multi-pass extraction (decompose "read the drawing" into detect-views →
detect-features → read-dimensions → associate, each independently scoreable) ·
statistical rigour in the gate.

### Long-term (3 months+): only once measurement is solid
- **Fine-tuning / QLoRA on CAD-J traces.** Genuinely promising — a small model
  specialised on drawing→IR could beat a general VLM. **Blocked on golden data**;
  fine-tuning against an unmeasured objective optimises noise.
- **Active learning.** Route low-confidence drawings to operator correction, feed
  corrections back as labels. Natural fit — the clarify loop is *already* a human
  correction channel; it simply does not persist its outcomes as training data. Cheap
  once E-3's labelling tooling exists.
- **Synthetic data with genuine handwriting.** Every ground-truth corpus today is
  printed-text renders while the product's real input is handwritten. Closing this
  distribution gap is more valuable than most model work.
- **Multi-agent reasoning** (specialist detect/read/assemble agents with a critic).
  Plausible, expensive, and unjustifiable until single-pass is measured properly.
- **Retrieval over past quotes/drawings** for priors on customer conventions. Real
  long-term value; requires the RAG grounding path to be proven first (currently
  recorded as unproven).

**Explicitly not on the ladder:** anything on the rejected-and-measured list — EUD
path, OCR upscale floor, adaptive threshold, gradient-radial verification, multi-query
RRF, reflexion self-correction. These were tried and measured. Re-running them without
new evidence is how teams spend quarters relearning their own results.
