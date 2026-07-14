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

## Status — Phases 1–8 landed (offline-complete)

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

**Phase 6 — reporting + QA gate**

| Module | What it is |
|---|---|
| `shinrai_bench/reporting/report.py` | One section model → **md · json · html** (self-contained, no external deps) |
| — sections | Executive Summary · **Failure Breakdown (model/infra/inconclusive)** · Model Accuracy · Per-Tier · Per-Dataset · Pipeline Stages · Latency · Top Failures · Recommendations |
| — the gate | flags against `evaluation.thresholds`; `evaluation.gate.block_on` picks which violations fail the run → **non-zero exit for CI** (`false_ready`/infra block; quality floors warn) |
| `report` CLI | regenerates a report (and re-gates) from any stored run dir — a report is a pure function of the dir |

**Phase 7 — full pipeline (Factory API client)**

| Module | What it is |
|---|---|
| `shinrai_bench/pipeline/stages/factory.py` | `full` mode = a **pure client** of the Factory API (submit → poll → job dict); the job feeds `pipeline_outcome` + `geometry_honesty` |
| `pipeline.full.job_dir` | replays captured `<id>.job.json` → full mode (incl. **false-ready detection + TRUST gate**) runs on a laptop; live API path is WS-gated |
| mode-aware `build_pipeline` | `offline_pred`=[vision_eud] · `vision_eud`=[ocr,vision_eud] · `full`=[factory] |

Reliability stays orthogonal to quality: **any terminal job = PASS** (the pipeline ran),
and the metrics judge whether the CAD is actually good. A false-ready job → 100% model
success **but the gate blocks the release** (exit 1).

**Phase 8 — migration + release gate**

| Piece | What it is |
|---|---|
| `ops/ws-factory-bench-v2.sh` | the single WS entry point (`preflight · vision · full · capture · gate · report`) that supersedes the v1 one-offs |
| `config/factory-release.yaml` | the release policy = v1 tier gate as config: per-tier quote-ready floors + corpus coverage + zero false-ready |
| `pipeline.full.capture_dir` | saves live WS jobs → replay/re-gate the exact run offline (WS→laptop bridge) |
| `docs/MIGRATION.md` | maps every v1 script/ops call-site → its v2 replacement; v1 scripts carry deprecation banners (kept working) |

### Quickstart

```bash
cd projects/shinrai/factory/benchmark
python -m shinrai_bench preflight                       # validate this machine (exits 1 if a dep is down)
python -m shinrai_bench preflight --no-network          # local checks only (exits 0)
python -m shinrai_bench datasets                        # enumerate enabled datasets via one interface

# an end-to-end run with no GPU (score pre-emitted predictions) → a reproducible experiment dir
# (writes report.md/json/html + metrics.json; exits non-zero if the QA gate blocks):
python -m shinrai_bench run --mode offline_pred --pred-dir <dir-of-*.sketchir.json> --name demo
python -m shinrai_bench report experiments/<run> --format md      # regenerate / re-gate a stored run

# full mode by replaying captured Factory jobs (no GPU) — false-ready jobs block the gate:
python -m shinrai_bench run --mode full --job-dir <dir-of-*.job.json> --only ai_test_pdf

for t in contracts preflight datasets runner metrics reporting full_pipeline migration; do python tests/test_$t.py; done   # 46 offline tests
```

### Running live on the WS (WS-gated)

The offline lanes above run anywhere. The **live** lanes need the WS GPU stack and are
driven by one wrapper (`docs/MIGRATION.md` has the full runbook):

```bash
bash ops/ws-factory-bench-v2.sh preflight            # validate the stack; abort if down
bash ops/ws-factory-bench-v2.sh vision               # Vision→EUD on the golden corpus
bash ops/ws-factory-bench-v2.sh full --limit 3       # full pipeline, smoke
bash ops/ws-factory-bench-v2.sh gate                 # RELEASE gate: coverage + tier floors + zero false-ready (exit 1 = blocked)
bash ops/ws-factory-bench-v2.sh capture              # save jobs → replay/re-gate offline anywhere
```
Preflight aborts before burning GPU if the model/OCR/Factory endpoints are down.

All eight build phases are landed and offline-verified (**46 offline tests**). The one
remaining step is operational, not code: run `ops/ws-factory-bench-v2.sh gate` on the WS
against the live stack to record the measured production baseline. See `docs/ARCHITECTURE.md`
for the full design and `docs/MIGRATION.md` for the v1→v2 cutover.

## Design invariants (never violated)

1. **Infra ≠ model.** A timeout, OCR outage, GPU OOM, or unreachable endpoint is
   *never* counted as a wrong prediction. Accuracy is computed over `PASS` samples only.
2. **Invalid JSON is `JSON_ERROR`,** tracked apart from a wrong-but-well-formed answer.
3. **Config over code.** Paths, URLs, models, ports, timeouts, tolerances, datasets — all in YAML.
4. **Reproducible.** Every run gets a unique experiment dir with a config + git + env snapshot.
5. **On-prem.** The suite talks to the WS model/OCR stack over HTTP; it ships no cloud dependency.
6. **Additive.** The existing `../eval/*` gates keep working; v2 grows alongside and absorbs them.
