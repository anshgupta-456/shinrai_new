# FACTORY drawing→CAD pipeline

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

> **Canonical now:** [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) — the 18 steps as they run in `factory_pipeline.py` / `pipeline_a.py` / `api/main.py` (updated 2026-09-14). File map: [`FACTORY-CAD-WORKING-TREE.md`](FACTORY-CAD-WORKING-TREE.md).
>
> **This file is historical.** It was the 2026-07-18 architecture write-up (qwen2.5vl:7b, VLM-first merge, no ink hole lane, no page catalog). Do not treat the numbered stages below as what `:8420` does today.

---

## Current stack (one paragraph)

Upload → Core tenant bind → `:8420` 202 + Qwen9B prewarm → 200 DPI pages → PaddleOCR-jpn (+ rescue, reading-plane wait, Hough stamp) → **page catalog** (one part vs many; a lone page can be several parts; padded crops keep sheet notes) → E4B conductor / ① crop → optional PixelRAG → **Pipeline A** (classify + ink outline/mm/px/holes + constraint IR) → skip Qwen if verify+parity ≥ 0.72 and no hard clarify → else Qwen3.5-9B JSON-schema extract → expand/cap/normalize (per-profile thickness; perimeter holes before a hole-count row) → CAD-J + 26B look-only QA → **a joined multi-part document is verified last, on the geometry that ships** → emit OpenSCAD/CadQuery/DXF → STL + STEP → readiness. Trust: **OCR owns numbers, ink owns position, models propose topology, kernel decides.**

---

The remainder of this document is the 2026-07-18 measurement history and is kept as evidence, not as the live map.

---

An engineering **drawing → CAD** pipeline that turns a photographed or scanned mechanical drawing into
a manufacturable solid (STEP/STL) plus a review surface for a human. It is built on one principle:
**deterministic tools own the facts, the vision model owns the interpretation, and the pipeline asks a
human rather than ever silently shipping a wrong part.** On clean/simple drawings it produces correct
CAD; on hard real drawings it reads the geometry well and **fails safe** (it flags what it is unsure of
and asks) rather than guessing. It is a **reliable assistant today, not a proven autonomous CAD
generator for complex real drawings** — see §7 for exactly what is and isn't proven.

---

## 1. The architecture (what actually runs)

```
Real drawing (PDF / PNG / scan)
      │
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 1. INGEST / OCR         PaddleOCR :8829 via ingest sidecar :8209             │
│    → reads the NUMBERS on the drawing (dims, Ø, thickness, callouts)          │
│    → doc-markdown lane (Unlimited-OCR / PixelRAG) for long/complex docs       │
└─────────────────────────────────────────────────────────────────────────────┘
      │  payload{ chunks[], metadata{ ocr_text, ... } }
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 2. PIPELINE A           deterministic parse → constraint graph → SketchIR    │
│    (engineering_parser → constraint_graph → ir_from_constraints)             │
│    → confident (≥ FACTORY_PIPELINE_A_MIN_CONF=0.72)?  finalize, skip the VLM │
│    → NOT confident (the usual case on real drawings)? fall through ↓          │
└─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 2.5 CV CIRCLE DETECTION   engineering_parser/circles.py  (FACTORY_CV_DETECT) │
│    deterministic Hough + candidate verification (edge-support) → the number   │
│    and position of circular features. Stamped into payload metadata.          │
│    TRUST: owns COUNT + POSITION only (topology) — never a number.             │
└─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 3. VISION (VLM)          qwen2.5vl:7b on :8003, one-shot extract_sketch       │
│    → what the part IS (topology, part family) + best-effort geometry          │
│    FACTORY_EUD=0 — the "understand-first EUD" path is OFF (A/B-rejected, §21)  │
└─────────────────────────────────────────────────────────────────────────────┘
      │  loose vision SketchIR
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 4. MERGE                 kernel/merge.py                                      │
│    → OCR numbers OVERRIDE the model's (OCR is the authority for numbers)       │
│    → sheet-thickness harvest, plate-extrude sanitation                        │
│    → FABRICATION GUARD: a thickness OCR never confirmed → tag it (§22)         │
│    → carry the CV circle count/positions onto the IR                          │
└─────────────────────────────────────────────────────────────────────────────┘
      │  merged SketchIR
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 5. VERIFY                kernel/verify.py → VerifyReport(ok, issues, score)   │
│    deterministic gates: topology mismatch · synthetic_dimension (fabrication) │
│    · feature_count_underfit (OCR callouts ∪ CV cross-check) · degraded · …    │
│    → ok:   continue to CAD                                                    │
│    → not:  needs_clarify — ASK THE OPERATOR (the TRUST gate; never wrong CAD) │
└─────────────────────────────────────────────────────────────────────────────┘
      │  final SketchIR
      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ 6. DETERMINISTIC CAD     emit_openscad + emit_cadquery + emit_dxf             │
│    → render :8421 (STL/PNG) · compile :8422 (STEP/DXF + geometry metrics)     │
│    NEVER model-emitted CAD; the solid is built from the verified SketchIR.    │
└─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
   ready (draft / review_required / quote_ready)   —or—   needs_clarify (operator loop)
```

---

## 2. The TRUST model — who owns what (the load-bearing invariant)

Every design decision follows from one split. Violating it is the failure this whole pipeline is built
to prevent (a wrong quote to a customer).

| Concern | Owner | Why |
|---|---|---|
| **Numbers** — every dimension, diameter, thickness, tolerance | **OCR** | Deterministic; cannot hallucinate. A VLM *can* invent a plausible wrong number — measured (`90°`→`"1234567890"`). |
| **Topology** — how many holes/circles, where | **CV detection** (+ VLM) | A count/position is geometry, not a number that drives a quote. Deterministic Hough is near-perfect on clean line-art. |
| **Semantics** — what the part is, which circles form a pattern | **VLM** | The model's genuine strength: understanding, not measuring. |
| **Assembly / patterns from stated pitch·PCD** | **constraint graph** | Deterministic geometry reasoning. |
| **The solid** — SketchIR → STEP/STL | **deterministic CAD** | Never model-emitted; a correct SketchIR always builds correct CAD (measured 100%, §3 of the eval report). |
| **The final say** | **verify + human** | On any uncertainty the pipeline CLARIFIES — it never fabricates a value to fill a gap. |

Three absolute rules the pipeline enforces:
1. **OCR is the only authority for numbers.** The VLM never supplies a number that reaches the CAD.
2. **Never fabricate.** If a value is unknown → produce a clarify, not an invented number.
3. **Never silently drop an uncertain feature.** Unknown hole diameter → clarify, not a deleted hole.

---

## 3. The guards (why it fails safe)

Two deterministic guards, added and measured this cycle, are what turn "the model guessed" into "the
pipeline asked." Both reuse the existing clarify machinery — no new failure surface.

**Fabrication guard** (`merge.flag_fabricated_extrude`, `FACTORY_FABRICATION_GUARD=1`).
A flat-plate thickness is *confirmed* iff a sheet gauge is harvestable **or** the exact value appears in
the OCR text. A thickness backed by neither was invented by the VLM → tagged
`metadata["fabricated_dimensions"]` → `verify` raises `synthetic_dimension` (hard) → operator clarify.
**Measured:** on real drawings, confident "ready" claims that fabricate a dimension dropped **15 → 2**
per 100, at **zero `geometry_ok` cost** (it changes the ready verdict, not the extracted geometry).

**CV cross-check** (`verify` folds the CV circle count into `feature_count_underfit`,
`FACTORY_CV_DETECT=1`). Expected feature count = `max(OCR multi-hole callouts, CV circle count)`. When
the VLM models far fewer than that → `feature_count_underfit` (hard) → clarify. **Measured:** fired on
**10/100** real drawings, catching under-enumeration the VLM would otherwise have shipped (e.g. a
4-bolt flange: CV 11 vs modeled 5). **0/72 false alarms** on the clean corpus.

**Clarify-over-guess everywhere else.** Ambiguous units, radius-vs-diameter, missing hole position,
handwriting conflict, multi-part page, degraded vision — each routes to a specific clarify, never a
silent guess.

---

## 4. Configuration (actual running defaults)

| Flag | Default | Meaning |
|---|---|---|
| `FACTORY_VISION_MODEL` | `qwen2.5vl:7b` | the vision/understanding model (:8003) |
| `FACTORY_VISION_BACKEND` | `gemma` | OpenAI-compatible lane to the model server |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | Pipeline A runs first; `fugu_legacy` skips it |
| `FACTORY_PIPELINE_A_MIN_CONF` | `0.72` | Pipeline A confidence gate (rarely met on real drawings → VLM fallback) |
| `FACTORY_EUD` | `0` (off) | understand-first EUD path — **A/B-rejected (§21), keep off** |
| `FACTORY_CV_DETECT` | `1` (on) | deterministic circle detection + the cross-check |
| `FACTORY_CIRCLE_VERIFY` | `1` (on) | candidate verification (edge-support) |
| `FACTORY_FABRICATION_GUARD` | `1` (on) | flag OCR-unconfirmed thickness → clarify |
| `SHINRAI_OCR_MIN_SIDE` | `0` (off) | OCR upscale floor — **A/B-rejected (§19), keep off** |

Services: model `:8003` · OCR `:8829` · ingest `:8209` · render `:8421` · compile `:8422` · bge-m3 embed
for the RAG reference lane. All on-prem; no tenant data leaves the box.

> **Genius port note.** `:8003` is the genius llama-server itself (`llm-genius:8080` inside the docker
> network). The on-prem appliance also fronts it with an OpenAI-compatible **gateway on `:8090`** — the
> *documented default* of `FACTORY_GENIUS_URL` / `SHINRAI_GENIUS_URL`. The product **bypasses** that
> gateway (it hangs on OpenAI `tool_calls`) and talks to the genius directly at `:8003` /
> `llm-genius:8080`. Same model, two front doors; see `docs/deployment/gpu.md`.

---

## 5. Measured results

### 5.1 Internal corpus (synthetic, 72 drawings — has golden geometry)

| | clean | degraded (poor scans) |
|---|---|---|
| **`geometry_ok`** (final CAD correct) | **86.1%** | **79.2%** |
| facet overall | 97.4% | 96.6% |
| dims / primary_op | 97.2% / 97.2% | 93.1% / 95.8% |
| hole_count | 83.3% | 83.3% |
| infra / timeouts | 0 / 0 | 0 / 0 |

⚠ These are **clean, self-generated drawings of the shapes the pipeline supports**. They prove the
pipeline and CAD are sound; they do **not** predict production on real drawings.

### 5.2 External corpus (ParaCAD, 100 real industrial drawings — Apache-2.0)

| Metric | Result | Reading |
|---|---|---|
| **Circle detection** | **92% found** (vs the raw model's 32%) | real, large gain |
| Exact circle count | 57% | taxonomy-limited (primitive GT vs our feature count) |
| **Silent wrong claims** | **1/100** (was 15) | fails safe |
| Clarifies (asks operator) | 98/100 | fails safe |
| Under-enumeration caught | 10/100 | real catches |
| Infra / crashes | 0/100 | reliable |
| **`geometry_ok`** (CAD correct) | **NOT measurable** | 2D drawings, no golden — the honest gap |

---

## 6. What was tried and REJECTED (measured, not shipped)

The pipeline is as much defined by what it does *not* do. Each was built, measured, and refuted —
usually because it improved a proxy while hurting the real target.

| Approach | Verdict | Why |
|---|---|---|
| Understand-first EUD path (`FACTORY_EUD=1`) | **rejected** | 86.1% → 18.3% `geometry_ok`; 30% empty outputs |
| OCR upscale floor (`SHINRAI_OCR_MIN_SIDE`) | **rejected** | +30pt OCR text recall, **zero** end-to-end gain; broke bbox space |
| Edge-density-adaptive circle threshold | **rejected** | no setting good on both thin + busy drawings |
| Gradient-radial circle verification | **rejected** | +17pt synthetic, **−12pt real** (real anti-aliased rings aren't cleanly radial) |
| CV-hole injection (auto-place missed holes) | **not built** | needs CV exact-count >57%; would inject wrong counts → regress |

---

## 7. What's proven vs unproven — the honest maturity

**Proven (measured on real drawings):**
- It **fails safe** — 1/100 silent wrong claims; 98/100 it asks the operator.
- It **catches its own mistakes** — fabricated dimensions (15→1), under-counted holes (10/100).
- It **reads geometry ~3× better** than the raw model (32%→92% circle detection).
- It is **reliable** — 0 crashes on 100 real drawings.

**Unproven (cannot yet be measured):**
- **Does it output correct CAD from a hard real drawing?** Unknown — real drawings here have no ground
  truth to score against, and on hard drawings the pipeline mostly *clarifies* rather than *generates*.

**Bottom line:** a genuinely good, safe **assistant** today; **not** a proven **autonomous CAD
generator** for complex real drawings. Anyone quoting the 86.1% as production accuracy is misreading a
clean-synthetic number.

---

## 8. What's next — and why each step is gated

The remaining chain to a real-drawing `geometry_ok`, each link measured to be blocked on the one before:

1. **Lift CV exact-count precision** past 57% on real drawings. Two single-filter attempts were refuted
   (§6); the honest finding is this needs a **real labelled corpus** to tune against, because synthetic
   proxies mislead.
2. **Injection** (auto-place the missed holes: position from CV, diameter from OCR) becomes safe only
   *after* (1) — at 57% precision it would inject wrong counts and regress.
3. **Real-drawing `geometry_ok`** can only be *validated* with a labelled real corpus (the customer
   `ai-test-data`, which is WS-only and needs a human to confirm the labels).

Every link is blocked on the same thing: **real drawings with known-correct answers.** No amount of
further code removes that requirement — and shipping past it would be the metric-gaming this project
has repeatedly caught.

---

## 9. Run / reproduce

```bash
# services: model :8003 · OCR :8829 · ingest :8209 · render :8421 · compile :8422
export FACTORY_GENIUS_URL=http://127.0.0.1:8003/v1 \
       FACTORY_VISION_BACKEND=gemma FACTORY_VISION_MODEL=qwen2.5vl:7b \
       FACTORY_CV_DETECT=1 FACTORY_FABRICATION_GUARD=1        # shipped defaults

# one drawing end-to-end
uv --project api run python - <<'PY'
import asyncio, sys; sys.path[:0]=['vision','kernel']
from factory_pipeline import run_factory_fugu_pipeline
r = asyncio.run(run_factory_fugu_pipeline(
    __import__('pathlib').Path('drawing.png'),
    tenant_id='eval', product='factory', ingest_url='http://127.0.0.1:8209'))
ir = r.ir.model_dump() if r.ir else {}
print('ok=', r.ok, 'clarify=', [c['code'] for c in (ir.get('clarify') or [])],
      'cv_circles=', (ir.get('metadata') or {}).get('cv_circle_count'))
PY

# the graded benchmark (needs FACTORY_SYNTH_CORPUS = a gen_synth_corpus.py dir)
cd benchmark && uv --project ../api run --with pyyaml --with httpx \
  python -m shinrai_bench run --mode vision_eud --model local_vl --only synth_sketch --name run1
```

**Gates:** kernel 119 · vision 59 · detector 6 offline tests. mkdocs strict clean.

---

## 10. File map

| File | Role |
|---|---|
| `vision/factory_pipeline.py` | the orchestrator (`run_factory_fugu_pipeline`) + `_stamp_cv_circles` |
| `vision/engineering_parser/circles.py` | deterministic circle detection + verification |
| `vision/engineering_parser/` | deterministic drawing parse (lines, dimensions, part family) — Pipeline A |
| `vision/pipeline_a.py` | deterministic parse → constraint graph → IR |
| `vision/extract_sketch.py` | the one-shot VLM extraction (the live vision path) |
| `kernel/factory_kernel/merge.py` | OCR-override + fabrication guard + CV passthrough |
| `kernel/factory_kernel/verify.py` | deterministic gates + the CV cross-check + clarify routing |
| `kernel/factory_kernel/emit_*.py` | OpenSCAD / CadQuery / DXF emitters (deterministic CAD) |
| `benchmark/` | the v2 evaluation suite (failure attribution, experiments, reports) |
| `docs/CV-DETECTION-PIPELINE.md` | the circle-detection layer in depth |
| `docs/factory_eval_results.md` | the full measurement history (§1–§23) |
