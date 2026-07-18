---
title: Factory benchmarks & eval harnesses
tags:
  - factory
  - evaluation
  - benchmark
---

# Factory benchmarks & eval harnesses

How FACTORY's drawing→CAD pipeline is measured. **[Benchmark Suite v2](#benchmark-suite-v2) is the
primary QA framework**; the v1 one-off harnesses under `projects/shinrai/factory/eval/` still work
and still own the scoring math, but new work should target v2. Metric definitions live in
[evaluation/metrics](metrics.md); the corpora in [evaluation/datasets](datasets.md); the pipeline
being scored in [pipelines/factory](../pipelines/factory.md).

```mermaid
graph LR
    C[(corpora<br/>golden IR + images)] --> V2[shinrai_bench v2<br/>PRIMARY QA framework]
    V2 --> ST[status taxonomy<br/>infra ≠ model]
    V2 -->|imports| BM[bench_metrics · eud_accuracy<br/>the v1 scoring math]
    V2 --> EXP[experiments/&lt;run&gt;/<br/>report · metrics · samples.jsonl · manifest]
    C -.deprecated.-> FB[factory_bench.py]
    C -.deprecated.-> EA[eud_accuracy.py --live]
    C --> SE[run_sketch_eval.py<br/>gates ir/ocr/api/hybrid]
    F[(eval/fixtures<br/>5 IR JSONs)] --> RE[run_eval.py<br/>parse + emit smoke]
    SE --> API[Factory API :8420<br/>/jobs/from-ir]
```

## Benchmark Suite v2 {#benchmark-suite-v2}

`projects/shinrai/factory/benchmark/` — a **production evaluation framework**, not an ML research
benchmark. Full docs: `benchmark/README.md` · `benchmark/docs/ARCHITECTURE.md` · the v1→v2 map in
`benchmark/docs/MIGRATION.md`.

Its defining property is **failure attribution**: a timeout, OCR outage, GPU OOM or unreachable
endpoint is never counted as a wrong prediction. Each sample lands in one of seven statuses
(`PASS · MODEL_ERROR · TIMEOUT · OCR_ERROR · JSON_ERROR · INFRA_ERROR · SKIPPED`) which map to four
attributions (ok / model / infra / inconclusive); accuracy is computed over model-attributable
samples only, and reliability (`model_success_rate`) is reported separately from correctness
(`facet_accuracy`, `macro_f1`). Under v1, an infra outage silently dragged the percentage down.

!!! info "One source of scoring truth"
    v2 **imports** v1's verified math (`metrics/_v1.py` → `bench_metrics.score_geometry`,
    `eud_accuracy.score_one`) instead of reimplementing it, and drives the *product's own*
    front-ends via `pipeline/product_bridge.py`. Numbers therefore stay continuous with the
    historical report.

```bash
cd projects/shinrai/factory/benchmark
python -m shinrai_bench preflight                 # abort before burning GPU if the stack is down
python -m shinrai_bench run --mode offline_pred --pred-dir <dir> --name demo   # no GPU

# live lanes import the product -> use the product's env, not the suite's venv
uv --project ../api run --with pyyaml --with httpx python -m shinrai_bench run \
   --mode vision_eud --model local_vl --only synth_sketch --name qwen-72

bash ops/ws-factory-bench-v2.sh gate              # WS release gate (exit 1 = blocked)
```

Every run writes `experiments/{ts}__{name}__{model}/` — `report.{md,json,html}` · `metrics.json` ·
`samples.jsonl` (per-sample status/latency/error) · `manifest.json` (git sha + effective config +
env + seed) · `config.snapshot.yaml`. 49 offline tests, no GPU required.

!!! warning "Running it in the wrong environment fails the whole run"
    `uv run python -m shinrai_bench run --mode vision_eud` from the benchmark dir resolves the
    *suite's* venv, which has no `pydantic` → all samples die `INFRA_ERROR: cannot import
    vision/factory_pipeline`. v2 reports that as infra rather than a 0% score, but the run is
    wasted. Use `uv --project ../api run`. Before trusting any with-OCR number, confirm the lane is
    actually live: `docker logs shinrai-ocr | grep -c "POST /ocr"` must increase.

## `factory_bench.py` — v1 benchmark (deprecated)

!!! warning "Superseded by Benchmark Suite v2"
    Kept working for back-compat with existing ops call-sites; it carries a deprecation banner. Its
    scoring math (`bench_metrics.py`) remains the source of truth and is imported by v2. Prefer
    per-model v2 runs + comparing `metrics.json` / `report.*`.

It evaluates one or more VLM models under **identical conditions** (same prompts, drawings, OCR,
metrics) across the **full production pipeline** (`run_factory_fugu_pipeline`), and reports:

- **Per-feature precision / recall / F1** — `entity_kinds`, `holes`, `dims`, `extrude`
  (via `bench_metrics.score_geometry`, tol 0.02; see [metrics](metrics.md#score_geometry)).
- **Pipeline outcomes** — `ready` / `clarify` / `wrong_cad` / `verify_fail`
  ([taxonomy](metrics.md#pipeline_outcome)).
- **Pipeline A skip rate** — fraction handled deterministically with the VLM never called.
- **Difficulty tiers** — results split easy / standard / complex (explicit `meta.tier` label, else
  inferred from golden hole count: ≥4 → complex, ≥1 → standard, else easy).
- An **engineering layer** pass (material / tolerance / handwritten-intent) via
  `score_engineering(eng_gt, eud)` on the `gen_eng_corpus.py` corpus.

Output: one JSON per model plus a comparison markdown table.

!!! info "Trust is preserved end-to-end"
    The model under test only produces the EUD; SketchIR, verify, and CAD emit are the unchanged
    production code, and numbers still come from OCR. The benchmark measures the pipeline as
    shipped, not the model in isolation.

```bash
# each model is loaded separately — the server holds one VLM at a time
FACTORY_GENIUS_URL=... FACTORY_VISION_BACKEND=gemma \
uv --project api run python eval/factory_bench.py \
   --corpus <geom_dir> --eng-corpus <eng_dir> \
   --models gemma3:12b,qwen2.5vl:7b --mode full \
   --ocr-url http://127.0.0.1:8209 --eng-ocr-url http://127.0.0.1:8829 \
   --out <report_dir>
```

`--mode full` runs the whole pipeline; the alternate mode calls `extract_sketch_ir_via_eud`
image-only.

## `run_sketch_eval.py` — dataset gates

Runs the 14-fixture handwritten-sketch dataset (see [datasets](datasets.md#handwritten-sketch))
through four gates, plus an optional TrOCR validation:

| Gate | What it proves |
|---|---|
| `ir` | Ground-truth SketchIR parses + emits OpenSCAD |
| `ocr` | Ingest reads the painted dimension labels on synth sketches |
| `api` | Factory sidecar `POST /jobs/from-ir` → ready + SCAD |
| `hybrid` | Vision + ingest merge (requires the genius VLM on the WS) |
| `--trocr-val` | Paddle OCR reads Zenodo TrOCR val dimension crops (default limit 50); gate `FACTORY_TROCR_MIN_PASS` (default **0.10**) |

```bash
cd projects/shinrai/factory/kernel
uv run python ../eval/run_sketch_eval.py \
  --dataset /mnt/e/ai/datasets/factory/handwritten-sketch
```

## `run_eval.py` — IR fixture smoke (P1/P2 gate)

Parses the **5 IR JSON fixtures** under `eval/fixtures/`, checks expected dimension values
(`_expected.dims`, tolerance 0.5 mm) and OpenSCAD emit. No GPU, seconds to run:

```bash
cd projects/shinrai/factory/kernel && uv run python ../eval/run_eval.py
```

## `eud_accuracy.py` — EUD facet scoring

Scores the EUD → SketchIR path per facet — `units · view · entity_kinds · entity_count ·
hole_count · dims · primary_op` — so weakness is localized, not one opaque number
(definitions in [metrics](metrics.md#eud-facet-scoring)). `score_one` / `FACET_ORDER` are imported
by v2 (`metrics/eud_facets.py`), so this file stays the definition of a facet even though the
`--live` CLI is deprecated in favour of a v2 run.

```bash
# offline — score already-emitted <stem>.sketchir.json files; no GPU
uv --project api run python eval/eud_accuracy.py --pred-dir <dir-of-sketchir-json>

# live — deprecated; equivalent to v2 --mode vision_eud with extractor=product_eud
FACTORY_GENIUS_URL=... FACTORY_VISION_BACKEND=gemma FACTORY_VISION_MODEL=gemma3:12b \
uv --project api run python eval/eud_accuracy.py --live
```

### Measured baselines

**Current — 72 drawings, `qwen2.5vl:7b`, full pipeline + OCR, corrected corpus + metric** (report §20):

| `geometry_ok` | facet overall | dims | primary_op | hole_count | macro-F1 |
|---|---|---|---|---|---|
| **86.1 %** (62/72) | **97.4 %** | 97.2 % | 97.2 % | **83.3 %** | 0.957 |

**Robustness** (same parts, degraded scans — rotation/blur/noise/fade; report §21.2):
`geometry_ok` **79.2 %**, facet **96.6 %**, topology untouched. The pipeline is robust to poor scans.

**Off-default paths / external data** (report §21):

| Test | Result | Note |
|---|---|---|
| `FACTORY_EUD=1` (understand-first) | **rejected** — `geometry_ok` 18.3 % | 30 % of outputs empty; keep `FACTORY_EUD=0` |
| **ParaCAD** (100 real drawings, Apache-2.0) | **32 % circle detection** | real topology gap; `geometry_ok` uncomputable (2D, no thickness) |
| ParaCAD honesty | **84/100 clarify, 73 hard-block** | the clarify TRUST layer works on unseen real drawings |
| ParaCAD confident claims | **15 → 2** after the Phase 3 guard | fabrication defect fixed — see below |

!!! success "Phase 3 fabrication guard — FIXED (report §22)"
    On real drawings ~15 % used to produce a complete "ready" part with **no clarify**, and **15/15
    carried a dimension with no OCR backing** (a fabricated thickness — 2D drawings have none). The
    clarify gates caught *missing/zero/inconsistent* values but not a *confident self-consistent
    fabrication*, because `verify.py`'s guard read `metadata["fabricated_dimensions"]`, populated only
    by the off-by-default constraint path.

    **Fix:** `merge.flag_fabricated_extrude` tags a flat-plate thickness that is backed by *neither* a
    harvested gauge *nor* an OCR number token, so `verify.py`'s existing `synthetic_dimension` gate
    fires on the production path → operator clarify. No IR-schema change; feature-flagged
    `FACTORY_FABRICATION_GUARD` (default on, `0` = rollback). **Measured:** ParaCAD confident
    fabrications **15 → 2**; **zero `geometry_ok` cost** on the clean corpus (the guard changes the
    ready verdict, not the extracted geometry); 8 % false-alarm clarifies on clean decimal gauges OCR
    garbled (`3.2`→`32`). Kernel **117** + vision **53** tests green.

!!! danger "Every number measured before 2026-07-17 is an artifact — do not compare across that line"
    The corpus rendered its text at [8 px instead of 22 px](datasets.md) and the scorer
    [punished the pipeline for reading a dimension correctly](metrics.md#dims-double-counting).
    Fixing both — **with no pipeline change** — moved `geometry_ok` **38.9 % → 86.1 %**.

    | | as published | corrected |
    |---|---|---|
    | `geometry_ok` | 38.9 % (§17) | **86.1 %** |
    | facet overall | 84.8 % (§17) | **97.4 %** |
    | dims | 40.3 % | **97.2 %** |
    | OCR number recall | 53 % | **97 %** |

    Retracted with it: *"the OCR upgrade is the top lever"* (OCR has ~1 pt of headroom, `dims`
    R=0.991) and §12's **47.6 %** "most important number in the report". The gemma-vs-qwen delta
    survives — both sides ran the same configuration.

!!! warning "Facet accuracy is not drawing correctness — quote both"
    Facets score independently; a drawing is correct only if *every* golden number is present. The
    gap is now small (97.4 % facet vs 86.1 % `geometry_ok`) but it is never zero.

!!! danger "Check which path you actually ran — `FACTORY_EUD` defaults to 0"
    `run_factory_fugu_pipeline` routes internally: Pipeline A first, then **`extract_sketch_ir`
    (legacy one-shot)** unless `FACTORY_EUD=1`, which selects the EUD. Report §17–§19 set neither
    flag and were published as EUD results while measuring the legacy path (§20.5). The run manifest
    now captures all 13 path-deciding flags — **read `captured_env` before trusting a label.**

## Other harnesses

| Script | Purpose |
|---|---|
| `eval/cad_eval.py` | Deterministic half only: golden SketchIR → emit → render + compile, check solid volume/bounds |
| `eval/eng_metrics_eval.py` | Phase-4 material / tolerance / handwritten-intent extraction scoring |
| `eval/run_ai_test_eval.py` | Customer-PDF tiers (簡単/普通/複雑) → per-tier ready/needs_clarify/verify_failed |
| `eval/run_model_pool_eval.py` | Sequential model-pool gate on the complex corpus samples |
| `eval/compare_vlm_benchmark.py` | Merges per-backend `ai_test_report*.json` → leaderboard JSON |

Reference result docs: `projects/shinrai/factory/docs/factory_eval_results.md` and
`docs/factory_benchmark_framework.md` (in the factory tree).

## Adjacent gates

- **Ingest OCR gate** — the ingest spine is blessed only when JA char-bigram recall
  ≥ **0.907** end-to-end through the real sidecar (harness
  `projects/shinrai/ingest/eval/ja_eval.py`; definition in
  [metrics](metrics.md#ja-char-bigram-recall)). Factory's OCR lane inherits this quality bar —
  see [services/ingest](../services/ingest.md).
- **GBrain** — retrieval quality for the `FACTORY_RAG` reference lane is covered by GBrain's own
  test suite; see [services/gbrain](../services/gbrain.md) and [api/gbrain](../api/gbrain.md).

## Related

- [evaluation/metrics](metrics.md) — precise metric definitions
- [evaluation/datasets](datasets.md) — the corpora these harnesses consume
- [pipelines/factory](../pipelines/factory.md) · [pipelines/vision](../pipelines/vision.md) — what is being measured
- [services/factory](../services/factory.md) — the `api` gate's target service
