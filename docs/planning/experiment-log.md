---
title: FACTORY experiment log
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY experiment log

**Living document.** One entry per experiment, appended in run order. Record the
**prediction before the run** — an experiment whose expected outcome is written only
afterwards cannot produce a null result, because a null will be retro-fitted into a
story. Designs live in [experiment designs](factory-experiments.md).

Entry template:

```
## X-NNN · <title>
Date · Status: PLANNED | RUNNING | DONE | ABANDONED
Hypothesis:
Prediction (before running):
Setup: corpus · model · lane · git SHA
Result:
Verdict: CONFIRMED | REFUTED | NULL | INCONCLUSIVE
Decision taken:
```

---

## X-002 · Remote-GPU split topology for FACTORY evaluation
**2026-07-20 · Status: DONE**

- **Hypothesis.** The full pipeline can be evaluated with the VLM on a remote managed
  GPU host and everything else local, without changing what is measured.
- **Prediction.** Feasible; the constraint will be network, not compute.
- **Setup.** `ai-test-data` 68 · Qwen3.5-9B Q4_K_M + mmproj · `qwen9b` lane · H200 via
  `gpurun` broker + SSH tunnel · hybrid gate, local render.
- **Result.** Works. 68 drawings in ~20 min at 175 tok/s. The real constraints were
  neither network nor compute: the broker blocked `-p` and `--network host` (solved by
  running the server natively via `--entrypoint` extraction), and the CUDA backend
  silently fell back to CPU at 2.3 tok/s (L-006).
- **Verdict.** **CONFIRMED**, with two infrastructure lessons.
- **Decision taken.** Adopt as the standard lane for local iteration. Full-topology
  runs (ingest + compile/render + 26B QA) still require the WS.

---

## X-001 · FACTORY pipeline on the 68-drawing customer corpus
**2026-07-20 · Status: DONE**

- **Hypothesis.** Pipeline A + a 9B VLM can produce quote-ready CAD from real
  customer drawings at the tier floors (80/60/40 %).
- **Prediction.** Low ready rate on complex, moderate on easy. *(Recorded honestly:
  the observed 0 % across **all** tiers was worse than predicted.)*
- **Setup.** As X-002. No ingest sidecar, no compile/render, no 26B QA reverify.
- **Result.** 0/68 quote-ready; **0 false-ready**. Two clusters with disjoint clarify
  codes — A: no geometry at all (28, 41 %), B: geometry wrong (37, 54 %). Empty OCR
  text predicted zero entities **28/28**. Multi-page: 92 % empty OCR vs 12 %
  single-page. Of 65 IRs, 33 have zero entities, 27 exactly one, 5 more than one.
- **Verdict.** **REFUTED** for the ready-rate hypothesis. Root cause identified as
  structural: no pixel→geometry lane exists (K-001).
- **Decision taken.** Do not tune the model. Prioritise (1) measurement integrity —
  three harness defects invalidated the document-level numbers (K-002), (2) wiring the
  already-validated CV detector into IR. See [assessment](factory-assessment.md).
- **Caveat.** Non-production lane; document-level metrics invalid. Superseded as a
  baseline by the pending production-lane run.

---

## X-004 · CV geometry injection A/B (E-2)
**2026-07-20 · Status: DONE — hypothesis NOT TESTED (integration blocked)**

- **Hypothesis.** Injecting CV-detected geometry as provenance-tagged proposals cuts
  `no_entities` by ≥20 points while false-ready stays at 0.
- **Prediction (recorded before running).** Large `no_entities` drop, *accompanied by*
  a rise in `dimension_mismatch`/`hole_position` as samples migrate Cluster A → B.
- **Setup.** 68 drawings · `qwen9b` lane · hybrid gate · `FACTORY_CV_GEOMETRY=1` ·
  new `geometry_cv` + `ir_from_cv` modules · CV fallback wired into both Pipeline A
  dead ends · K-019 dimension fix included.
- **Result.**
  - `no_entities` **35 → 35 (no change)**; IRs with ≥1 entity 32 → 33.
  - `part_family=unknown` **42 → 33 (−9)** — attributable to the **K-019** labelled-
    dimension fix, *not* to CV.
  - failures 1 → 0. **false-ready 0 → 0 (PASS).**
  - **CV lane activity in the final IRs: 0 fired, 0 outlines, 0 holes.**
- **Verdict.** **INCONCLUSIVE — the experiment did not test its hypothesis.** The lane
  works in isolation (5/6 dead samples fire when `run_pipeline_a` is called directly,
  detecting outlines where OCR found nothing) but **0/68 of its output survives the
  full pipeline**. *(Dated 2026-07. **Superseded 2026-09-14:** Qwen always looks; there is
  no skip threshold and no skip-score.)* Root cause at the time was **K-021** (now closed): `_finalize_pipeline_a` discarded any
  Pipeline A result that did not skip the VLM, and CV confidence was deliberately
  capped at 0.45 so it *could never* skip the VLM.
- **Decision taken.** Do not claim any CV benefit. The remaining work is the
  **injection step** — merge CV geometry into the VLM's IR as corroborating features
  rather than offering it as an alternative IR. That is the piece the codebase has
  always described parenthetically (`factory_pipeline.py:95`) and never built.
- **Honest note.** The measured deltas in this run are from K-019 plus VLM run-to-run
  variance (hole features moved 138 → 131 → 167 across three runs with no related
  code change — a useful reminder that single-run deltas under ~10 % are noise here,
  which is why **F-025** matters).

## X-005 · Is the CV detector the bottleneck, or do the drawings simply lack holes?
**2026-07-20 · Status: DONE**

- **Question.** CV contributed 1 circle across 68 drawings. Two explanations demand
  opposite responses: **(a)** the detector fails on this distribution, or **(b)** the
  drawings have few holes, making low yield *correct* and retuning a waste.
- **Prediction (before measuring).** Genuinely uncertain — this corpus is largely simple
  handwritten plate memos, so (b) was plausible and would have cancelled the entire
  producer programme.
- **Method.** (1) Count independent hole evidence in each drawing's own OCR text
  (穴/ø/φ/キリ/M-thread). (2) Run the detector at production settings on the eight
  drawings where the VLM claims the *most* holes.
- **Result.**
  - Hole content is real: **25 of 66** drawings mention holes in their own text; the VLM
    claims holes on 27 (131 total).
  - On the eight hole-richest drawings — **83 holes claimed, 9 circles found. Seven of
    eight returned exactly zero.**
  - Detector yield on hole-rich production drawings ≈ **11 %**, vs **92 %** on ParaCAD.
- **Verdict.** **(a) CONFIRMED, (b) REFUTED.** A model hallucinating 8–14 holes on seven
  consecutive drawings whose OCR independently mentions holes is not credible.
- **Decision taken.** Producer improvement becomes P0. **Consumer construction is
  deferred behind it** — including prompt augmentation, which at 11 % recall could
  actively *suppress* correct model detections by asserting absence.
- **Caveat that became a task.** The 83 is VLM-claimed and unverified; 10 of 27
  hole-claiming drawings have no supporting OCR mention. Three sources disagree with no
  arbiter → **golden labels (P0-0) now precede detector tuning**, so we do not tune the
  detector to reproduce hallucinations.

## X-006 · Controlled VLM comparison — Qwen3.5-9B vs Gemma-3-12B (HITL pivot)
**2026-07-22 · Status: RUNNING**

- **Context.** Product pivot to AI-assisted digitization (HITL): the metric of merit
  changes from quote-ready rate to extraction quality / operator edit effort
  ([HITL benchmark spec](../evaluation/hitl-benchmark.md)).
- **Hypothesis.** Remaining extraction limits are pipeline-dominated, not
  model-dominated; swapping the VLM moves extraction metrics by less than the
  document-lane gap does.
- **Prediction (before running the Gemma arm).**
  1. Empty-OCR on multi-page documents stays the binding constraint in BOTH arms —
     no model swap fixes a lane that never reads the pages.
  2. Qwen ≥ Gemma on OCR-assisted extraction on the scanned JA corpus (Qwen-VL
     lineage is document-tuned; Gemma-3's SigLIP encoder is not OCR-specialized).
  3. On clean synthetic golden corpora the two models land within noise of each
     other on entity/dims F1; hole position stays weak for both.
  4. No architecture-driven crash: the qwen9b lane payload works unchanged against
     Gemma under llama-server `--jinja` (audit found no model-specific parsing).
- **Setup.** Both models Q4_K_M on the same H200 via the same llama-server build,
  same flags (`-ngl 999 -c 32768 -np 2 --jinja --metrics`), port 8009 via SSH
  tunnel. Same lane (`FACTORY_VISION_BACKEND=qwen9b`), same doc lane (`qwen9b`),
  same prompts/parsing — served GGUF is the only variable. Corpora: customer 68
  (layer P) + handwritten-sketch 14 / eng-corpus 12 / eval-corpus-large 72 /
  eval-corpus-degraded 18 (layer G). Scorers: `run_ai_test_eval.py`,
  `run_vision_golden.py` + `hitl_metrics.py`.
- **Result.** Full report: [vlm-comparison-2026-07-22](../evaluation/vlm-comparison-2026-07-22.md).
  Customer corpus: Gemma read far more (empty-OCR 12.3 % vs 36.4 %, geometry yield
  76.9 % vs 60.6 %) but fabricated more (`synthetic_dimension` 9 vs 1,
  `dimension_mismatch` 48 vs 33). Golden corpora inverted the picture decisively:
  Qwen macro-F1 0.92–0.99 vs Gemma 0.35–0.55; hole recall 0.98 vs 0.10 (features) /
  0.94 (after circle-entity rescue); dims F1 0.92 vs 0.70; position MAE 6 mm vs
  12–36 mm; edits/drawing 1.3 vs 5.1. Two mechanical Gemma findings: holes emitted
  as circle *entities* (slot convention, rescuable) and `extrude.height: 0`
  rejected fail-closed (17/116 IRs lost).
- **Verdict.** Predictions 1, 3 (weak form), 4 **CONFIRMED**; prediction 2 **HALF
  REFUTED** — Gemma reads scans better while extracting structure worse. Core
  hypothesis (pipeline-dominated limits) **CONFIRMED** for the adopted model:
  ~60 % of blocker mass is extraction-logic/doc-lane/implementation vs ~14 % model
  capability.
- **Decision taken.** Adopt **Qwen3.5-9B** as the extraction VLM. Ship the two
  VLM-agnostic normalizer fixes (circle→hole rescue, height-0 coercion). Schedule
  the Gemma-doc-lane + Qwen-extraction hybrid as the next A/B. Dim+hole pair fix
  remains one deliverable (L-013), now blocking 22 (Qwen) / 42 (Gemma) drawings.
- **Post-fix validation (same day).** K-027 fixes shipped and re-scored against the
  SAVED X-006 predictions (no re-run needed): Qwen byte-identical on every metric
  (+0 promotions fired); Gemma +112 holes promoted — holes F1 0.17→0.95 (large),
  0→0.84 (degraded), macro-F1 0.48→0.84 / 0.35→0.75, edits/drawing 5.1→3.7.
  **Adoption unchanged**: fixed Gemma still trails Qwen on every corpus, with
  2–4× position error and ~3× edit load. The height-0 rescue (17 lost IRs) is
  unit-proven; raw model JSON was not persisted, so it cannot be shown on saved
  predictions — the golden runner should persist raw responses going forward.

## X-007 · Hybrid doc-lane A/B — Gemma reads pages, Qwen extracts structure
**2026-07-22 · Status: RUNNING**

- **Hypothesis.** The two X-006 strengths compose: Gemma's page reading (empty-OCR
  12.3 % vs 36.4 %) feeds Qwen's accurate extraction (fabrication discipline,
  6 mm hole MAE) → more drawings extract without buying yield with invented values.
- **Prediction (before running).**
  1. Geometry yield lands between Qwen-solo (60.6 %) and Gemma-solo (76.9 %),
     closer to Gemma's — the doc lane was Qwen-solo's binding constraint.
  2. Empty-OCR drops to ≈ Gemma-solo's level (~12 %) — it is purely a doc-lane
     property.
  3. Fabrication stays at Qwen levels (`synthetic_dimension` ≤ 2, NOT 9) — the
     extraction VLM owns that behaviour.
  4. `dimension_mismatch` rises somewhat vs Qwen-solo (more text → more claims to
     reconcile); edit-floor mean ends below both single arms.
- **Setup.** Two llama-server jobs on the H200 (Qwen :8009, Gemma :8010, same
  flags), tunnels for both. `FACTORY_QWEN9B_VL_URL/MODEL` → Qwen,
  `FACTORY_QWEN9B_DOC_URL/MODEL` → Gemma. Everything else identical to X-006 arms
  (same corpus, harness, lane, SHA) — the doc-lane model is the only change vs the
  X-006 Qwen arm. *(Topology note: this arm ran with the K-027 normalizer fixes in;
  those measured zero effect on Qwen extractions. All three arms share pre-K-010
  off-plate counting.)*
- **Result.** 68/68 scored, 0 failures.
  1. Geometry yield **69.7 %** — between the solos (60.6 / 76.9) ✅ prediction 1.
  2. Empty-OCR **15.2 %** ≈ Gemma-solo's 12.3 % (vs Qwen-solo 36.4 %) ✅ prediction 2
     — page reading is purely a doc-lane property.
  3. `synthetic_dimension` **3** (Qwen 1 · Gemma 9) — direction confirmed, one over
     the pre-registered ≤2 bound ⚠ prediction 3 (near-miss, honest note).
  4. `dimension_mismatch` rose to 40 (Qwen 33) ✅; **edit-floor 5.44 vs 5.48/5.55 —
     inside noise, NOT a meaningful improvement** ✖ the interesting half of
     prediction 4. Pair-blocked drawings 28 (Qwen 22): more text → more claims to
     reconcile → the dim+hole pair remains the frontier.
  5. Unpredicted: **cheaper than Qwen-solo** — 386 k prompt / 130 k completion
     tokens vs 615 k / 214 k (Gemma's doc pass avoids Qwen's expensive image
     tokenization on every page), same wall clock (27.3 s vs 29.0 s mean).
- **Verdict.** **CONFIRMED (composition works), with the honest caveat that
  composite operator-effort metrics did not move** — coverage and cost improved,
  correctness did not, exactly as the pipeline-dominated attribution predicts.
- **Decision taken.** Hybrid becomes the recommended dev/eval lane (better page
  coverage, Qwen-level fabrication discipline, ~35 % cheaper). Client-topology
  adoption (two co-resident VLMs in the 48 GB budget) is deferred until the
  dim+hole pair fix lands and R-2 labels can measure true accuracy. GPU spend this
  session ≈ 5.5 GPU-h total.

## Planned

| ID | Experiment | Status | Gated on |
|----|-----------|--------|----------|
| **X-003** | [E-1](factory-experiments.md) — does `pixelrag` fix multi-page? | PLANNED | F-001..3 |
| **X-004** | [E-2](factory-experiments.md) — CV geometry injection A/B | PLANNED | X-003 |
| **X-005** | [E-3](factory-experiments.md) — first real-drawing `geometry_ok` | PLANNED | F-013, F-014 |
| **X-006** | [E-4](factory-experiments.md) — VLM comparison | PLANNED | X-005, F-020 |

**Predictions on record** (write the outcome against these, do not revise them):

- **X-003:** partial improvement — `pixelrag` helps text extraction materially but
  cross-page view reconciliation is genuinely unbuilt, so expect residual failure.
- **X-004:** large `no_entities` drop, *accompanied by a rise* in `dimension_mismatch`
  and `hole_position` as samples migrate A→B. That is progress and must be reported
  as such.
- **X-005:** real-drawing `geometry_ok` materially below the 47.6 % synthetic baseline.
- **X-006:** null or small effect — model choice is second-order to the missing lane.
