# SHINRAI Benchmark Suite v2 — Architecture & Implementation Plan

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Author: Lead AI Software Architect · Status: **living document** (updated per phase)

This document is the authoritative design for **SHINRAI Benchmark Suite v2**, the
production quality-assurance framework for the SHINRAI Factory pipeline:

```
Engineering Drawing → OCR → Pipeline A → Vision-Language Model → EUD
                    → SketchIR Converter → Verification → CAD Generation
```

It is deliberately a **production evaluation framework**, not an ML research
benchmark: the priorities are **robustness, maintainability, modularity,
observability, reproducibility, and developer experience** — over squeezing out a
few accuracy points.

---

## 1. Analysis of the existing evaluation code

Three distinct eval bodies exist in the repo today. Only the first is in scope.

### 1a. Factory eval (`projects/shinrai/factory/eval/`) — **the v1 benchmark, in scope**

| File | Lines | Role |
|---|---|---|
| `run_ai_test_eval.py` | 833 | End-to-end tier eval: customer PDF → pipeline → SketchIR → verify → CAD. `hybrid` (in-process) and `api` (HTTP `factory:8420`) gates. Emits `geometry_honesty`, tier summaries, A/B/C across backends. |
| `eud_accuracy.py` | 314 | **The literal "Vision → EUD stage" scorer.** Per-facet pass/fail (`units·view·entity_kinds·entity_count·hole_count·dims·primary_op`). Offline (score pred JSON) or live (run VLM). |
| `factory_bench.py` | 187 | "Official" multi-model bench: per-feature precision/recall/F1 + pipeline outcomes + tiers. |
| `bench_metrics.py` | 196 | Metric engine: `Counts` (TP/FP/FN), `score_geometry`, `score_engineering`, `pipeline_outcome`. |
| `compare_vlm_benchmark.py` | 165 | Leaderboard builder from per-backend report JSON. |
| `run_model_pool_eval.py` | 213 | Sequential model-pool gate over the same rendered pages. |
| `run_eval.py`, `run_sketch_eval.py`, `sketch_synth.py`, `gen_*.py`, `cad_eval.py`, `eng_metrics_eval.py` | — | IR-fixture gate, handwritten-sketch gate, corpus generators, CAD/engineering metrics. |

Corpus: `eval/corpus/handwritten-sketch/{ir,images}` — 14 golden SketchIR JSON +
14 PNGs. The internal customer set (`AIテストデータ`, 簡単/普通/複雑 tiers) is referenced
via a `manifest.json` under a WS dataset path.

**What v1 does well (and v2 must preserve):** the domain scoring is real and
hard-won — facet scoring, per-feature P/R/F1 with relative-tolerance number
matching, pipeline-outcome buckets, difficulty tiers, and especially
`geometry_honesty` / `false_ready` (a "ready" job with wrong geometry is a release
failure). These semantics are an asset; v2 **wraps** them, it does not re-derive them.

### 1b. RAG eval framework (`evaluation/`, untracked, from `evaluation.zip`) — **out of scope, but the template**

A cleanly-engineered, config-driven harness for **text RAG** (FinanceBench / BEIR
SciFact+FiQA / JaQuAD). It explicitly declares *"images / OCR / scanned PDFs /
vision are out of scope."* It is **not** the Vision→EUD benchmark — but its
engineering is the model v2 should follow: a single `config.yaml` (nothing
hardcoded), staged scripts, `${ENV}` interpolation, a `Config` dotted-path
accessor, rotating logs, tenacity retries, per-document metrics, failure
classification, and a multi-section report. v2 reuses these *patterns* (adapted in
`shinrai_bench/config.py`) on the Factory domain.

### 1c. Repo-wide evals (`projects/shinrai/testdata/evals/`) — reference only

`doclaynet_bbox_eval.py`, `jdocqa_trust_eval.py`, `ndl_ocr_eval.py`,
`triage_precision_eval.py`, etc. Useful as public-dataset integration references
(DocLayNet, JDocQA, NDL OCR already have loaders here).

---

## 2. Weaknesses of the v1 benchmark

Each maps to a stated shortcoming, with the code evidence.

| # | Weakness | Evidence in v1 | Consequence |
|---|---|---|---|
| W1 | **Timeouts become 0% scores** | `run_ai_test_eval.eval_sample_api`: if a job never reaches a terminal state within `timeout_s`, `st` stays `"processing"` and the row is scored `ok=False`; `_tier_summary` computes `failed = n − ready − clarify`. | A slow/queued GPU depresses "accuracy". Latency and correctness are conflated. |
| W2 | **Invalid JSON treated as wrong prediction** | `eud_accuracy.run_live` / `factory_bench.bench_model_geometry`: `except Exception → pred = {}`, then `score_one({})` fails every facet. | A malformed model response scores identically to a *confidently wrong* one. "Valid-output rate" is unmeasurable. |
| W3 | **Infra failures mixed with model failures** | Ingest/render/OCR errors become free-text `notes` or collapse to `"failed"` / `Outcome("verify_fail")`. | A down sidecar or OOM looks like a bad model. |
| W4 | **No pre-flight / health checking** | No script probes model/OCR reachability, GPU headroom, schema, or writable dirs before starting. | A 40-minute run dies at sample 30 on an outage that was knowable at second 0. |
| W5 | **No structured logging** | `print(..., file=sys.stderr)` + a final JSON blob; `eud_accuracy` prints an ASCII table. | Runs aren't analyzable after the fact; no per-sample status/latency/gpu/error stream. |
| W6 | **No dataset abstraction** | Three incompatible conventions: `manifest.json samples[]` vs `corpus/{ir,images}` `<stem>.json`/`.png` vs the handwritten set. | Adding a dataset means editing runner code. |
| W7 | **Not reproducible / no experiment tracking** | `work_dir` defaults to `/tmp/factory-ai-test-eval` (overwrites; not even valid on Windows). Only `run_ai_test_eval` captures partial release metadata. | Re-runs clobber; no config/seed/git/env snapshot; can't diff two runs. |
| W8 | **Hardcoded paths & assumptions** | `/tmp/...`, `127.0.0.1:8209/8420/8009/8007/8008`, `CORPUS = HERE/"corpus"/"handwritten-sketch"`, scattered backend-URL map, env + argparse only. | Machine-coupled; brittle; no single config surface. |
| W9 | **Duplication** | Render, ingest, OCR-text extraction, scoring, tier summary, and latency-percentile logic are re-implemented across ≥4 scripts; facet logic is duplicated between `eud_accuracy` and `bench_metrics`. | Fixes must be made in N places; they drift. |
| W10 | **Model/infra/benchmark failures not separated in stats** | Everything collapses to `ready / clarify / failed`. | The headline number is untrustworthy and undiagnostic. |

---

## 3. Target architecture

### 3.1 Principles

1. **Separation of concerns** — dataset, pipeline stage, metric, runner, reporting,
   and config are independent layers behind narrow interfaces.
2. **Open/closed** — a new dataset / model / OCR engine / stage / metric is a new
   *plugin*, registered by key; the runner never changes.
3. **Fail-honest** — every sample terminates in exactly one typed status; infra ≠ model.
4. **Reproducible by construction** — a run is fully reconstructible from its
   experiment dir (config + git + env + per-sample JSONL).
5. **On-prem, degradable** — talks to the WS stack over HTTP; runs in an
   `offline_pred` mode with no GPU for local development and CI.

### 3.2 Layered data flow

```
                    ┌──────────────── config/default.yaml (+ overrides) ───────────────┐
                    │  nothing hardcoded: paths · models · ocr · datasets · budgets     │
                    └───────────────────────────────┬──────────────────────────────────┘
                                                     ▼
  Dataset adapter ──▶  Sample{id, image(s), golden, meta, tier} ──▶  Runner
   (registry key)                                                      │
                                                                       ▼
                                          ┌──── Preflight (health/schema/perms/gpu) ────┐
                                          │      abort_on_fail before any sample runs    │
                                          └───────────────────────┬─────────────────────┘
                                                                  ▼   per sample, budgeted + retried
     Pipeline stages (each returns a typed StageResult):
        OCR ─▶ Vision/EUD ─▶ SketchIR ─▶ Verify ─▶ CAD
         │        │            │           │        │
         └────────┴──── one terminal SampleStatus ──┴────────▶  Metrics (registry)
                                                                  eud_facets · geometry_prf
                                                                  pipeline_outcome · geometry_honesty
                                                                       │
                                                                       ▼
                                    Structured log (JSONL, one row/sample)  +  Experiment dir
                                                                       │
                                                                       ▼
                                    Reporting: overall · per-dataset · per-tier · per-stage
                                    failure breakdown split MODEL / INFRA / INCONCLUSIVE
```

### 3.3 Package layout (target; ✅ = landed in Phase 1)

```
projects/shinrai/factory/benchmark/
├─ README.md                       ✅
├─ pyproject.toml                  ✅  uv package (core = PyYAML; live/report/datasets extras)
├─ .gitignore                      ✅  experiments/ + caches + downloaded datasets
├─ config/
│  ├─ default.yaml                 ✅  base config — single source of truth
│  ├─ ws.yaml                      ✅  WS override (gpu check + dataset roots + capture)
│  ├─ factory-release.yaml         ✅  release-gate policy (tier floors · coverage · block_on)
│  └─ datasets/                    (per-dataset fragments; Phase 3)
├─ shinrai_bench/
│  ├─ __init__.py                  ✅  public surface
│  ├─ __main__.py                  ✅  `python -m shinrai_bench`
│  ├─ cli.py                       ✅  preflight + info commands (run/report grow here)
│  ├─ status.py                    ✅  SampleStatus taxonomy + attribution
│  ├─ records.py                   ✅  SampleResult / StageResult schema
│  ├─ config.py                    ✅  YAML loader (env, deep-merge, paths)
│  ├─ logging_setup.py             ✅  console logger + JsonlSink + read_jsonl
│  ├─ health.py                    ✅  HTTP/GPU/disk/schema probes (stdlib-only)
│  ├─ preflight.py                 ✅  typed checks + abort-on-fail
│  ├─ experiment.py                ✅  unique run dir + manifest + config/git/env snapshot
│  ├─ schemas/sketchir.schema.json ✅  EUD/SketchIR envelope (drives JSON_ERROR)
│  ├─ datasets/
│  │  ├─ base.py                   ✅  Dataset ABC · Sample · GoldenAdapter
│  │  ├─ registry.py               ✅  register / get_dataset / load_enabled
│  │  └─ adapters/                 ✅  factory_ir · ai_test_manifest · prepared
│  ├─ pipeline/
│  │  ├─ base.py                   ✅  Stage · StageContext · typed StageError→status
│  │  ├─ prediction.py             ✅  extract_json + validate → JSON_ERROR
│  │  └─ stages/                   ✅  ocr · vision_eud · factory (full = Factory API client)
│  ├─ summary.py                   ✅  aggregate: model / infra / inconclusive split
│  ├─ metrics/
│  │  ├─ base.py                   ✅  Metric ABC · registry · dispatch by golden_kind
│  │  ├─ _v1.py                    ✅  bridge to the verified v1 scoring math
│  │  └─ eud_facets · geometry_prf · pipeline_outcome · geometry_honesty  ✅
│  ├─ runner.py                    ✅  orchestrator (preflight→experiment→stages→metrics→report)
│  ├─ reporting/report.py          ✅  md · json · html + the QA gate (Recommendations)
│  └─ cli.py                       ✅  preflight · info · datasets · run · report
├─ scripts/download_datasets.py    ✅  CORD + DocLayNet → prepared layout
├─ docs/ARCHITECTURE.md            ✅  this file
└─ tests/                          (offline-safe unit tests; every phase)
```

---

## 4. The reliability model (fixes W1–W3, W10) — `status.py`

Every sample ends in exactly one of seven statuses; each is attributed to a class.

| Status | Attribution | Meaning | Counted in… |
|---|---|---|---|
| `PASS` | ok | valid prediction produced + scored | accuracy numerator/denominator |
| `MODEL_ERROR` | model | reached, but empty/refusal/inference error | model-accuracy denominator (as wrong) |
| `JSON_ERROR` | model | output not valid JSON / EUD schema | model-accuracy denominator (as wrong) + `valid_json_rate` |
| `OCR_ERROR` | infra | OCR/ingest dependency failed | infra-failure rate only |
| `INFRA_ERROR` | infra | endpoint/GPU/network/disk failure | infra-failure rate only |
| `TIMEOUT` | inconclusive | exceeded the time budget | **its own headline rate; excluded from accuracy** |
| `SKIPPED` | inconclusive | intentionally not run | excluded from every denominator |

The report thus always presents three orthogonal numbers instead of one muddy one:
**model accuracy** (over `PASS ∪ MODEL_FAILURES`), **infra-failure rate**
(`OCR_ERROR ∪ INFRA_ERROR`), and **inconclusive rate** (`TIMEOUT ∪ SKIPPED`). A run
with, say, 20% `INFRA_ERROR` is flagged as *untrustworthy* rather than reported as a
weak model.

---

## 5. Dataset abstraction (fixes W6, W8) — `datasets/base.py` (Phase 3)

A single interface every corpus is plugged in behind. Adding a dataset = one adapter
class + a `config/datasets/<name>.yaml` fragment + (optionally) a downloader — **zero
runner changes**.

```python
@dataclass
class Sample:
    sample_id: str
    images: list[Path]                 # rendered page(s) / drawing image(s)
    golden: dict | None                # ground-truth EUD/SketchIR/annotation (None ⇒ unlabeled)
    source: Path | None                # original artifact (PDF) when applicable
    tier: str | None                   # difficulty / split label
    language: str | None
    metadata: dict                     # anything adapter-specific

class Dataset(ABC):                    # the common interface
    name: str
    def __iter__(self) -> Iterator[Sample]: ...
    def __len__(self) -> int: ...
    def splits(self) -> list[str]: ...
    def eval_adapter(self) -> "GoldenAdapter": ...   # normalizes golden → the metric's expected shape
```

`GoldenAdapter` is the seam that lets heterogeneous ground-truth (SketchIR JSON,
DocLayNet COCO boxes, title-block KV) map onto shared metrics without the metric
knowing the dataset. Registry: `datasets.registry.get(key, cfg) -> Dataset`.

---

## 6. Structured logging (fixes W5) — `records.py` + `logging_setup.py`

One JSONL line per sample (`SampleResult.to_row()`), written live to the experiment
dir, plus a console stream. Each row carries exactly the spec'd fields:

```
run_id · dataset · sample_id · model · prompt_version · status · attribution ·
terminal_stage · tier · language · metrics{} · latency_ms{per-stage+total} ·
gpu{mem_used_mb,util_pct} · retries · error · output_path · stages[] · timestamps
```

Because every row is self-contained, the entire report is a pure function of the
JSONL — runs are analyzable, diffable, and replayable with no live services.

---

## 7. Experiment tracking & reproducibility (fixes W7) — `experiment.py` (Phase 2)

Each invocation creates `experiments/{ts}__{name}__{model}/` containing:

```
config.snapshot.yaml     the fully-merged, env-interpolated effective config
manifest.json            run_id · UTC start/end · git sha (dirty flag) · captured env keys ·
                         seed · dataset+model+prompt selection · suite version · host
samples.jsonl            the structured per-sample log (§6)
outputs/<sample_id>/     per-sample artifacts (rendered pages, EUD json, scad, verify report)
metrics.json             aggregated metrics (overall · per-dataset · per-tier · per-stage)
report.md / report.html  the human report (§8)
```

Nothing writes outside its run dir; re-running never clobbers (fixes the `/tmp`
overwrite). Two runs are compared by diffing `metrics.json` / `manifest.json`.

---

## 8. Reporting (fixes W10) — `reporting/report.py` (Phase 6)

Sections: Executive Summary → Status Distribution → Model Accuracy (facets, P/R/F1,
per tier) → **Failure Breakdown (MODEL vs INFRA vs INCONCLUSIVE)** → Pipeline-Stage
Metrics (where each terminal status was decided; Pipeline A candidate rate; OCR
contribution) → Latency (P50/P95/P99 per stage) → Per-Dataset → Top Failures →
Recommendations (auto-flag against `evaluation.thresholds`). The headline always
separates the three failure classes; `false_ready > 0` is called out as a release blocker.

---

## 9. Public dataset integration (Objective 3)

Datasets relevant to engineering-drawing understanding. The internal sets are
primary; public sets extend coverage per task. **Licenses must be re-verified at
integration time** (this table is a research starting point, not legal advice), and
per the repo's license-gate discipline any **NC / research-only** set is for
**internal evaluation only** — never redistributed and never shipped to a client box.

| Dataset | Task it exercises | Source | License (verify) | Integration |
|---|---|---|---|---|
| **AIテストデータ (internal)** | End-to-end drawing→CAD on real customer PDFs, tiered | internal (WS `datasets/factory/ai-test-data`) | proprietary | `ai_test_manifest` adapter (exists) |
| **handwritten-sketch (internal)** | Image → SketchIR (entities/features/ops/dims) | in-repo `eval/corpus` | proprietary | `factory_ir` adapter |
| **DocLayNet** | Title-block / drawing-region localization; layout | HF `ds4sd/DocLayNet` | CDLA-Permissive-1.0 ✅ | `doclaynet` adapter; region-detection metric (loader exists in `testdata/evals`) |
| **SketchGraphs** | 2D parametric sketch primitives + constraints ≈ SketchIR | GitHub `PrincetonLIPS/SketchGraphs` | code MIT; data ex-Onshape (verify) | render sketch→image, score primitive/constraint extraction |
| **DeepCAD** | Sketch-extrude construction sequences ≈ `ops`/extrude | GitHub `ChrisWu1997/DeepCAD` | MIT (verify data terms) | render→image; extrude-height + op-sequence metric |
| **FloorPlanCAD** | Engineering-symbol panoptic spotting | project page / GitHub | research/NC (verify) → internal-eval only | symbol-detection metric |
| **GREC / SESYD** | Symbol recognition in technical drawings | GREC graphics-recognition sets | academic (verify) | symbol-recognition metric |
| **FUNSD** | Title-block field KV extraction | HF `nielsr/funsd` | research-only (verify) → internal-eval only | KV metric on title-block fields |
| **CORD** | Structured KV extraction (title-block analog) | HF `naver-clova-ix/cord-v2` | CC BY 4.0 ✅ | KV metric |
| **NDL OCR / JDocQA** | Japanese dense/vertical OCR + doc QA | NDL / HF | NDL terms / research | JA OCR robustness (loaders exist in `testdata/evals`) |

**Recommended first wave** (permissive + highest signal): DocLayNet (title-block
region), CORD (KV), DeepCAD + SketchGraphs (SketchIR-analog geometry). Automated,
idempotent fetchers land in `scripts/download_datasets.py` (Phase 3), modeled on the
RAG framework's verified HF-download pattern; each writes a `datasets/<name>/download.json`
provenance record and one dataset failing never aborts the others.

---

## 10. Extensibility (Objective 9)

| To add… | You write… | You never touch… |
|---|---|---|
| a vision model | a `models.registry` entry (url/env/prompt) | the runner |
| an OCR engine | an `ocr_engines.registry` entry + (if novel) a `stages/ocr` client branch | metrics, datasets |
| a dataset | one `Dataset` adapter + a config fragment (+ optional downloader) | the runner, metrics |
| a pipeline stage | a `Stage` subclass registered by key | existing stages |
| a metric | a `Metric` subclass registered by key | the runner, datasets |

All wiring is registry-by-key, read from config — the Open/Closed principle applied
to the five axes the task calls out (models · OCR · datasets · stages · metrics).

---

## 11. Key design decisions

- **D1 — New package `factory/benchmark/`, additive; absorb v1 by wrapping.** v1's
  `eval/*` are live ops gates and encode real scoring semantics. Rewriting in place
  is high-blast-radius for zero user value. v2 lives beside `eval/`, reuses its
  metric functions (`bench_metrics`, the facet logic) as libraries, and lets us
  migrate call-sites incrementally. *Alternatives rejected:* rewrite-in-place (risky);
  extend the `evaluation/` RAG dir (wrong domain, would entangle two products).
- **D2 — Config-driven, single YAML, `${ENV}` for machine/secret values.** Directly
  kills W8; the WS-vs-laptop split becomes a `config/ws.yaml` override, not code.
- **D3 — Typed status taxonomy as the core primitive.** The whole "infra ≠ model"
  guarantee (W1–W3, W10) is one enum + attribution table that the runner and report
  are built around, not bolted on.
- **D4 — Stage-based pipeline with per-stage budgets + typed results.** Locates
  *where* a sample died (OCR vs vision vs verify), which is what lets a timeout or an
  OCR outage be attributed correctly instead of collapsing to "failed".
- **D5 — Reproducible experiment dir, never `/tmp`.** Windows-safe, non-clobbering,
  diffable. Repro is a property of the artifact layout, not discipline.
- **D6 — Offline/degraded mode is first-class.** `offline_pred` scores pre-emitted
  JSON with no GPU, so the suite is testable in CI and on a laptop; live lanes run on
  the WS. Honest about environment: this machine can run Phase-1 contracts + unit
  tests; end-to-end runs need the WS.
- **D7 — Retry only infra-class failures.** Retrying a deterministic `MODEL_ERROR`/
  `JSON_ERROR` wastes GPU and hides signal; only `INFRA_ERROR/TIMEOUT/OCR_ERROR` retry.
- **D8 — Preserve TRUST semantics.** `geometry_honesty`/`false_ready` remain
  first-class gate metrics; a "ready" job with wrong geometry always fails the run.

---

## 12. Phased implementation plan

Each phase is independently landable, leaves the suite (and all v1 gates) working,
and ships its own offline-safe unit tests.

- [x] **Phase 1 — Foundation.** Package skeleton; `status.py` (taxonomy),
  `records.py` (schema), `config.py` (loader), `config/default.yaml`, this doc.
- [x] **Phase 2 — Observability & safety rails.** `logging_setup.py` (console + `JsonlSink`),
  `health.py` (HTTP/GPU/disk/schema probes, stdlib-only), `preflight.py` (typed checks +
  abort-on-fail), `experiment.py` (unique run dir + manifest + config/git/env snapshot),
  `schemas/sketchir.schema.json`, `cli.py` + `__main__.py`, `config/ws.yaml`, `pyproject.toml`,
  `.gitignore`. *Deliverable met:* `python -m shinrai_bench preflight` exits **1** when the
  model/OCR endpoints are down (local checks still PASS) and **0** under `--no-network` — with
  no datasets or models needed. Verified + 8 offline tests (`tests/test_preflight.py`).
- [x] **Phase 3 — Dataset abstraction + adapters.** `datasets/base.py` (`Sample` /
  `Dataset` / `GoldenAdapter` + tier/language helpers), `registry.py`
  (register / `get_dataset` / `load_enabled`, skip-with-reason on missing data), and
  adapters `factory_ir` (verified on the real 14-sample corpus), `ai_test_manifest`,
  and `prepared` — the normalized `dataset.json`+`golden.jsonl`+`images/` layout every
  public set downloads into (so one adapter serves DocLayNet/CORD/…). `scripts/download_datasets.py`
  (CORD + DocLayNet → prepared; lazy HF import, per-dataset isolation) + a `datasets` CLI.
  *Deliverable met:* `python -m shinrai_bench datasets` enumerates every enabled dataset
  through one interface (14/14 labeled, tiers, applicable metrics). Verified + 7 offline tests.
- [x] **Phase 4 — Runner + offline_pred/live modes + CLI.** `pipeline/base.py` (Stage +
  typed `StageError`→status), `pipeline/prediction.py` (parse/validate → `JSON_ERROR`),
  `stages/{ocr,vision_eud}`, `summary.py` (model/infra/inconclusive split), `runner.py`,
  and the `run` CLI. Budgets→`TIMEOUT`, parse/schema→`JSON_ERROR`, endpoint→`INFRA_ERROR`/
  `OCR_ERROR`; retries fire on infra-class statuses only. *Deliverable met:*
  `shinrai-bench run --mode offline_pred` over the real 14-sample corpus →
  a full experiment dir (config snapshot · manifest · `samples.jsonl` · per-sample
  prediction · `metrics.json` with the 3-way split). Verified live + 6 offline tests
  (which caught a real terminal-status bug — `SkipSample` was falling through to `PASS`).
- [x] **Phase 5 — Metrics registry.** `metrics/base.py` (Metric ABC · MetricResult ·
  registry · dispatch by `golden_kind`) + `_v1.py` (imports the verified v1 scoring math —
  one source of truth) + `eud_facets` (facet accuracy), `geometry_prf` (pooled P/R/F1),
  `pipeline_outcome` (offline geometry-correct; lifecycle bucket in full mode), and
  `geometry_honesty` (false-ready detection, ported; job-gated → activates in full mode).
  Wired into the runner: PASS samples get per-sample scores (JSONL) + corpus aggregation
  (`metrics.json`). *Verified:* oracle → 1.0 across the board; a 2-mutation run → facet 0.96 /
  macro-F1 0.96 / geometry_ok 0.857, with correct per-facet + pooled TP/FP/FN. 6 offline tests.
- [x] **Phase 6 — Reporting + QA gate.** `reporting/report.py`: one section model rendered
  to **md · json · html** (self-contained, no external deps); Executive Summary · **Failure
  Breakdown (model/infra/inconclusive)** · Model Accuracy · Per-Tier · Per-Dataset · Pipeline
  Stages · Latency · Top Failures · **Recommendations**. The gate flags against
  `evaluation.thresholds`; `evaluation.gate.block_on` decides which violations fail the run
  (default: `false_ready` + `infra_error_rate` block; quality floors warn) → non-zero exit for
  CI. New `report` CLI regenerates from a stored run dir (report = pure function of the dir).
  Verified + 6 offline tests (gate block/warn/configurable, all renderers, round-trip).
- [x] **Phase 7 — Full pipeline (client) + job replay.** `stages/factory.py` — in `full`
  mode the suite is a **pure client of the Factory API** (submit → poll → the whole job dict
  feeds `pipeline_outcome` + `geometry_honesty`), never a reimplementation. A
  `pipeline.full.job_dir` replays captured `<id>.job.json`, so full mode — incl. false-ready
  detection + the TRUST gate — is laptop/CI-verifiable; the live API path is WS-gated.
  Mode-aware `build_pipeline` (offline_pred=`[vision_eud]` · vision_eud=`[ocr,vision_eud]` ·
  full=`[factory]`); a job is scored even with no IR (failed/false-ready). Reliability vs
  quality stays clean: any terminal job = PASS, the metrics judge the CAD. *Verified:* full run
  over a 3-sample factory corpus with one false-ready job → all PASS (100% model success) yet
  **GATE FAIL + exit 1** (release blocked). 3 offline tests + a CLI proof.
  ▶ REMAINING (WS-gated): the first live `--mode full` run against the running Factory stack.
- [x] **Phase 8 — Migration + release gate + docs.** `ops/ws-factory-bench-v2.sh` — the single
  WS entry point (preflight · vision · full · capture · gate · report) that supersedes the v1
  one-offs. The v2 **release gate** encodes the v1 tier gate as config
  (`config/factory-release.yaml`): per-tier quote-ready floors + corpus coverage + zero
  false-ready → non-zero exit. A `capture_dir` bridge saves live WS jobs for offline
  replay/re-gate. The v1 eval scripts carry deprecation banners (kept working; v2 imports their
  math); `docs/MIGRATION.md` maps every v1→v2 call-site. *Verified:* release-gate demo → 100%
  reliability yet GATE FAIL + exit 1 on false-ready + coverage; 46 offline tests; ops + v1
  scripts syntax-clean. ▶ REMAINING (WS-gated): run `ws-factory-bench-v2.sh gate` on the WS to
  record the measured baseline.

---

## 13. Relationship to v1 / migration

v1 scripts remain runnable throughout. v2 imports v1's metric functions rather than
copying them, so there is one source of scoring truth during the transition. Once
Phases 5–6 are green on the WS against the internal corpora, the ops gate scripts
(`ws-factory-*-eval.sh`) are re-pointed at `python -m shinrai_bench run …`, and the
superseded v1 runners are retired in a final, separate cleanup step — never mid-build.
