---
title: Factory benchmarks & eval harnesses
tags:
  - factory
  - evaluation
  - benchmark
---

# Factory benchmarks & eval harnesses

How FACTORY's drawing→CAD pipeline is measured: the official reproducible benchmark
(`factory_bench.py`), the dataset gates (`run_sketch_eval.py`, `run_eval.py`), and the EUD facet
harness (`eud_accuracy.py`) — all under `projects/shinrai/factory/eval/`. Metric definitions live
in [evaluation/metrics](metrics.md); the corpora in [evaluation/datasets](datasets.md); the
pipeline being scored in [pipelines/factory](../pipelines/factory.md).

```mermaid
graph LR
    C[(corpora<br/>golden IR + images)] --> FB[factory_bench.py<br/>official benchmark]
    C --> SE[run_sketch_eval.py<br/>gates ir/ocr/api/hybrid]
    C --> EA[eud_accuracy.py<br/>facet scoring]
    F[(eval/fixtures<br/>5 IR JSONs)] --> RE[run_eval.py<br/>parse + emit smoke]
    FB --> BM[bench_metrics.py<br/>P/R/F1 + outcomes]
    BM --> OUT[per-model JSON +<br/>comparison markdown]
    SE --> API[Factory API :8420<br/>/jobs/from-ir]
```

## `factory_bench.py` — the official benchmark

The reproducible, production-oriented framework: it evaluates one or more VLM models under
**identical conditions** (same prompts, drawings, OCR, metrics) across the **full production
pipeline** (`run_factory_fugu_pipeline`), and reports:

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
(definitions in [metrics](metrics.md#eud-facet-scoring)). Two modes:

```bash
# offline — score already-emitted <stem>.sketchir.json files; no GPU
uv --project api run python eval/eud_accuracy.py --pred-dir <dir-of-sketchir-json>

# live — run extract_sketch_ir_via_eud over every corpus image
FACTORY_GENIUS_URL=... FACTORY_VISION_BACKEND=gemma FACTORY_VISION_MODEL=gemma3:12b \
uv --project api run python eval/eud_accuracy.py --live
```

Measured baseline: **65.8 % overall** on the 14-drawing corpus, image-only, with the `gemma3:12b`
dev stand-in. Known weak facets image-only: `hole_count` 0 %, `primary_op` 10 % — both
OCR-dependent; the EUD-tier eval *with* OCR is not yet measured.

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
