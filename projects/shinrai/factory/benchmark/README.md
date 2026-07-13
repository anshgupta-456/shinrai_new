# SHINRAI Benchmark Suite v2

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> The primary quality-assurance framework for **SHINRAI Factory** — the AI
> engineering-drawing understanding pipeline
> (Drawing → OCR → Pipeline A → VLM → **EUD** → SketchIR → Verify → CAD).

This is a **production evaluation framework**, not an ML research benchmark. It is
built to be **modular, dataset-agnostic, reproducible, and observable**, and — above
all else — to **separate infrastructure failures from model failures** so a report
can answer *"is the model weak, or is the stack broken?"*.

The full design, the analysis of the v1 eval it replaces, the weaknesses it fixes,
the public-dataset integration plan, and the phased rollout are in
**[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — read that first.

## Status — Phases 1–5 landed

**Phase 1 — foundation**

| Module | What it is |
|---|---|
| `shinrai_bench/status.py` | The 7-status reliability taxonomy (`PASS · MODEL_ERROR · TIMEOUT · OCR_ERROR · JSON_ERROR · INFRA_ERROR · SKIPPED`) + failure attribution |
| `shinrai_bench/records.py` | `SampleResult` / `StageResult` — the structured-log + report schema |
| `shinrai_bench/config.py` + `config/default.yaml` | YAML loader (`${ENV}`, deep-merge overrides, repo-relative paths) — nothing hardcoded |

**Phase 2 — observability & safety rails**

| Module | What it is |
|---|---|
| `shinrai_bench/health.py` | stdlib-only probes: HTTP reachability · GPU (`nvidia-smi`) · disk · schema |
| `shinrai_bench/preflight.py` | typed checks + **abort-before-run** so an outage knowable at second 0 never dies at sample 30 |
| `shinrai_bench/experiment.py` | unique, non-clobbering run dir + `manifest.json` (git sha · env · seed) + config snapshot |
| `shinrai_bench/logging_setup.py` | console logger + `JsonlSink` (one structured line per sample) |
| `shinrai_bench/cli.py` · `__main__.py` | `python -m shinrai_bench preflight \| info \| datasets` |
| `shinrai_bench/schemas/sketchir.schema.json` | the EUD/SketchIR envelope that drives `JSON_ERROR` |

**Phase 3 — dataset abstraction**

| Module | What it is |
|---|---|
| `shinrai_bench/datasets/base.py` | `Sample` · `Dataset` ABC · `GoldenAdapter` — every corpus behind one interface |
| `shinrai_bench/datasets/registry.py` | key→adapter registry; `load_enabled` (skip-with-reason on missing data) |
| `shinrai_bench/datasets/adapters/` | `factory_ir` (golden SketchIR), `ai_test_manifest` (customer PDF tiers), `prepared` (public sets) |
| `scripts/download_datasets.py` | CORD + DocLayNet → the normalized `prepared` layout (needs the `datasets` extra) |

**Phase 4 — the runner**

| Module | What it is |
|---|---|
| `shinrai_bench/pipeline/base.py` | `Stage` + typed `StageError`s that map 1:1 to the status taxonomy (infra ≠ model) |
| `shinrai_bench/pipeline/prediction.py` | JSON extraction + envelope validation → `JSON_ERROR` (never a silent wrong answer) |
| `shinrai_bench/pipeline/stages/` | `ocr` + `vision_eud` (offline_pred loads pre-emitted JSON; live calls the VLM) |
| `shinrai_bench/summary.py` | aggregate the run: **model / infra / inconclusive** split, per-tier, latency |
| `shinrai_bench/runner.py` | preflight → experiment → budgeted+retried stages → `samples.jsonl` + `metrics.json` |

**Phase 5 — metrics registry**

| Module | What it is |
|---|---|
| `shinrai_bench/metrics/base.py` + `_v1.py` | Metric ABC + registry (dispatch by `golden_kind`); `_v1` imports v1's **verified** scoring math |
| `metrics/eud_facets.py` | per-facet accuracy (units·view·entity_kinds·entity_count·hole_count·dims·primary_op) |
| `metrics/geometry_prf.py` | pooled per-feature precision / recall / F1 + macro-F1 |
| `metrics/pipeline_outcome.py` | geometry-correct (offline) / lifecycle bucket (full mode) |
| `metrics/geometry_honesty.py` | **false-ready detection** (the TRUST metric; activates in full mode) |

Reliability (status) and correctness (metrics) stay orthogonal: a run reports
`model_success_rate` *and* `facet_accuracy`/`macro_f1` separately, so "the model
produced usable output" is never confused with "the output was right".

### Quickstart

```bash
cd projects/shinrai/factory/benchmark
python -m shinrai_bench preflight                       # validate this machine (exits 1 if a dep is down)
python -m shinrai_bench preflight --no-network          # local checks only (exits 0)
python -m shinrai_bench datasets                        # enumerate enabled datasets via one interface

# an end-to-end run with no GPU (score pre-emitted predictions) → a reproducible experiment dir:
python -m shinrai_bench run --mode offline_pred --pred-dir <dir-of-*.sketchir.json> --name demo

for t in contracts preflight datasets runner metrics; do python tests/test_$t.py; done   # 33 offline tests
```

Later phases (datasets → runner → metrics → reporting → public datasets) are
specified in the architecture doc and tracked there.

## Design invariants (never violated)

1. **Infra ≠ model.** A timeout, OCR outage, GPU OOM, or unreachable endpoint is
   *never* counted as a wrong prediction. Accuracy is computed over `PASS` samples only.
2. **Invalid JSON is `JSON_ERROR`,** tracked apart from a wrong-but-well-formed answer.
3. **Config over code.** Paths, URLs, models, ports, timeouts, tolerances, datasets — all in YAML.
4. **Reproducible.** Every run gets a unique experiment dir with a config + git + env snapshot.
5. **On-prem.** The suite talks to the WS model/OCR stack over HTTP; it ships no cloud dependency.
6. **Additive.** The existing `../eval/*` gates keep working; v2 grows alongside and absorbs them.
