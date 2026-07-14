# SHINRAI Benchmark Suite v2 — Complete Guide

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> The one self-contained document: **what was built · what you need to do · how to do it · reference.**
> Location: `projects/shinrai/factory/benchmark/`

---

## Contents

- **Part 1 — What was built** (§1.1 problem · §1.2 idea · §1.3 architecture · §1.4 phases · §1.5 status taxonomy · §1.6 metrics · §1.7 gate · §1.8 modes · §1.9 bugs fixed · §1.10 tests · §1.11 files)
- **Part 2 — What you need to do** (the checklist)
- **Part 3 — How to do it** (§3.1 laptop · §3.2 commit · §3.3 WS setup · §3.4 live baseline · §3.5 CI · §3.6 extending · §3.7 public datasets · §3.8 troubleshooting)
- **Part 4 — Reference** (CLI · config · run-dir layout · doc map)

---

# PART 1 — WHAT WAS BUILT

## 1.1 Why (the problem)

The v1 Factory eval was a set of one-off scripts (`projects/shinrai/factory/eval/*.py`). It had real
defects that made its numbers untrustworthy:

- a job that **timed out** was scored identically to a **wrong answer** (→ 0%),
- an **unparseable** model response was scored as a **wrong prediction**,
- an **OCR/GPU/endpoint outage** was folded into "failed" — infrastructure counted as model failure,
- no health checking (runs died at sample 30 on an outage knowable at second 0),
- no structured logging, no dataset abstraction, results hard to reproduce.

Net effect: you could not tell whether the **model** was weak or the **stack** was broken.

## 1.2 The core idea

> **Reliability and correctness are two different questions, reported separately.**
> *Reliability* = did the pipeline produce a usable output? *Correctness* = was it right?
> An infrastructure failure is **never** counted as a model failure, and a model failure **never**
> silently becomes a "0% accuracy" score.

Every run reports three orthogonal numbers — **model success**, **accuracy**, **infra/inconclusive
failures** — so a broken stack can never depress the measured model accuracy.

## 1.3 Architecture

The pipeline under test:
```
Engineering Drawing → OCR → Pipeline A → VLM → EUD → SketchIR → Verify → CAD
```

The benchmark package (modular; a new model/OCR/dataset/stage/metric is one class + a config entry):
```
benchmark/
├─ shinrai_bench/
│  ├─ config.py            YAML loader (env-interpolation, deep-merge overrides, path resolution)
│  ├─ status.py            the 7-status taxonomy + failure attribution
│  ├─ records.py           SampleResult / StageResult (the structured-log schema)
│  ├─ health.py            HTTP / GPU / disk / schema probes (stdlib only)
│  ├─ preflight.py         typed checks + abort-before-run
│  ├─ experiment.py        unique reproducible run dir + manifest (git sha · env · seed)
│  ├─ logging_setup.py     console logger + JsonlSink (one row per sample)
│  ├─ datasets/            Dataset/Sample/GoldenAdapter + adapters (factory_ir, ai_test_manifest, prepared)
│  ├─ pipeline/            Stage base + stages (ocr, vision_eud, factory) + prediction parse/validate
│  ├─ metrics/             eud_facets, geometry_prf, pipeline_outcome, geometry_honesty (+ _v1 bridge)
│  ├─ summary.py           aggregate a run: model/infra/inconclusive + per-tier/per-dataset + latency
│  ├─ reporting/report.py  md/json/html report + the QA gate (Recommendations, exit code)
│  ├─ runner.py            the orchestrator (preflight → experiment → stages → metrics → report)
│  └─ cli.py               preflight · info · datasets · run · report
├─ config/                 default.yaml + ws.yaml + factory-release.yaml
├─ scripts/                download_datasets.py (public corpora → normalized layout)
├─ tests/                  49 offline tests (8 files)
└─ docs/                   ARCHITECTURE.md · MIGRATION.md
```

## 1.4 What each phase delivered

| Phase | Delivered |
|---|---|
| **1 Foundation** | status taxonomy, record schema, config loader |
| **2 Observability** | preflight (abort-on-fail), health probes, reproducible experiment dir, JSONL sink |
| **3 Datasets** | one `Dataset`/`Sample`/`GoldenAdapter` interface; `factory_ir` · `ai_test_manifest` · `prepared` adapters; CORD/DocLayNet downloader |
| **4 Runner** | stages + typed errors → status, budgets→TIMEOUT, parse→JSON_ERROR, endpoint→INFRA/OCR, infra-only retries, `run` CLI |
| **5 Metrics** | `eud_facets` · `geometry_prf` · `pipeline_outcome` · `geometry_honesty`, dispatched by `golden_kind`, importing the verified v1 math |
| **6 Reporting + gate** | md/json/html report; the QA gate → non-zero exit for CI; `report` CLI re-gates stored runs |
| **7 Full pipeline** | `full` mode = pure client of the Factory API; `job_dir` replay makes it laptop-verifiable |
| **8 Migration** | `ops/ws-factory-bench-v2.sh`, `factory-release.yaml` (tier floors + coverage), job capture, v1 deprecation banners, migration doc |

## 1.5 The status taxonomy (the heart)

Every sample ends in exactly one status; each maps to an *attribution*:

| Status | Meaning | Attribution |
|---|---|---|
| `PASS` | usable prediction produced + scored | ok |
| `MODEL_ERROR` | model reached but returned empty/refusal/garbage | model |
| `JSON_ERROR` | output not valid JSON / failed the EUD schema | model |
| `OCR_ERROR` | OCR/ingest dependency failed | infra |
| `INFRA_ERROR` | endpoint down, 5xx, GPU OOM, network/disk, import fail | infra |
| `TIMEOUT` | exceeded the time budget | inconclusive |
| `SKIPPED` | intentionally not run / missing input | inconclusive |

**Accuracy is measured over model-attributable samples only** (`PASS` + model failures). Infra +
inconclusive are excluded from the denominator and reported as their own headline numbers.

## 1.6 Metrics (dispatched by `golden_kind`)

| Metric | Scores | Applies to |
|---|---|---|
| `eud_facets` | per-facet accuracy (units·view·entity_kinds·entity_count·hole_count·dims·primary_op) | `sketchir` |
| `geometry_prf` | pooled per-feature precision/recall/F1 + macro-F1 | `sketchir` |
| `pipeline_outcome` | geometry-correct (offline) / ready·clarify·verify_fail·wrong_cad (full) | `sketchir`, `expected_geometry` |
| `geometry_honesty` | **false-ready detection** — the TRUST metric | `expected_geometry` (job-driven) |

Metrics import v1's *verified* scoring math (`metrics/_v1.py` → `eval/bench_metrics.py` + `eval/eud_accuracy.py`)
so semantics never drift. Per-sample scores land in `samples.jsonl`; corpus rollups in `metrics.json`.

## 1.7 The QA gate

`reporting/report.py` flags the summary against `evaluation.thresholds` and, per
`evaluation.gate.block_on`, turns violations into a **non-zero exit** (CI-usable):

| Check | Default | Blocks by default? |
|---|---|---|
| `false_ready` (any false-ready CAD) | max 0 | **yes** — release blocker |
| `infra_error_rate` | ≤ 5% | **yes** — results untrustworthy |
| `timeout_rate` | ≤ 15% | warn |
| `facet_accuracy` / `macro_f1` | ≥ 0.60 / 0.50 | warn |
| `tier_ready` (per-tier quote-ready) | — | blocks under `factory-release.yaml` |
| `coverage` (`require_total`) | — | blocks under `factory-release.yaml` |

The **release gate** (`config/factory-release.yaml`) reproduces the v1 tier gate: per-tier floors
(easy 0.80 / standard 0.60 / complex 0.40) + corpus coverage (69) + zero false-ready, all blocking.

## 1.8 Modes

| Mode | Pipeline | Needs GPU? | Use |
|---|---|---|---|
| `offline_pred` | load pre-emitted `<id>.sketchir.json`, score | no | laptop/CI — score VLM predictions captured elsewhere |
| `vision_eud` | OCR → VLM → EUD, score | **yes (WS)** | Vision→EUD accuracy on the golden corpus |
| `full` | submit to the Factory API → job → score | **yes (WS)** OR **no** with `--job-dir` | end-to-end; `job_dir` replays captured jobs offline |

## 1.9 Bugs found & fixed (two review passes)

Reading the code against the *real* data (not just the tests) surfaced five real bugs:

1. 🔴 **Vacuous gate on real data** — metric scoring required a labeled golden, but the real manifest
   has no `expected_geometry`, so `geometry_honesty`/`pipeline_outcome` never ran → false-ready + tier
   checks silently no-op'd. Fixed: score on any prediction *or* job.
2. 🔴 **Output-dir collision on Japanese names** — `図面A`/`部品A` both slugged to one dir → clobbered
   `prediction.json`. Fixed: guaranteed-unique per-sample dirs.
3. 🔴 **`extract_json` brace-counting** — a `}` inside a string + trailing prose broke the parser. Fixed:
   `json.JSONDecoder().raw_decode`.
4. 🟡 **Preflight ignored the Factory API in full mode** — a downed `:8420` passed preflight. Fixed:
   `factory_reachable` check.
5. 🟡 **Stage-selection inconsistency** — `OcrStage.applies()` read the legacy stages list. Fixed.

Plus polish: centralized endpoint resolver, `logging.console` honored, ASCII console output, 6 unused
imports removed, clean `report` error on a bad dir. Two of these bugs would only surface on the *actual
Japanese customer corpus* — which is why reading against real data mattered.

## 1.10 Test coverage

**49 offline tests** across 8 files, all runnable on a laptop with no GPU:

| File | Covers |
|---|---|
| `test_contracts.py` | status taxonomy + record schema |
| `test_preflight.py` | health probes, preflight, experiment dir (incl. collision), JSONL sink, factory check |
| `test_datasets.py` | the adapters against the real 14-sample corpus + fixtures |
| `test_runner.py` | pipeline, retries, status mapping, offline_pred run, JSON parsing |
| `test_metrics.py` | each metric's score/aggregate + runner integration |
| `test_reporting.py` | gate block/warn/configurable, all renderers, round-trip |
| `test_full_pipeline.py` | full mode via job replay, false-ready gate, unlabeled manifest |
| `test_migration.py` | tier floors, coverage gate, capture bridge, release config |

## 1.11 File inventory (for the commit)

- **New (benchmark):** `shinrai_bench/pipeline/stages/factory.py`, `config/factory-release.yaml`,
  `tests/test_full_pipeline.py`, `tests/test_migration.py`, and the docs
  (`START-HERE.md`, `HANDOFF.md`, `PROJECT-GUIDE.md`, `docs/MIGRATION.md`).
- **New (ops):** `ops/ws-factory-bench-v2.sh`.
- **Modified (benchmark):** the runner/metrics/reporting/summary/config/cli/preflight/experiment wiring
  for full mode, the release gate, the bug fixes, and the centralized resolver.
- **Modified (v1 eval scripts, comment-only):** deprecation banners on
  `eval/{run_ai_test_eval,factory_bench,eud_accuracy,compare_vlm_benchmark}.py` — they still run and v2
  imports their math.

---

# PART 2 — WHAT YOU NEED TO DO

Everything doable without the WS GPU is done (49 tests green). The remaining items need your git access,
the WS, or a decision:

| # | Task | Where | Who |
|---|---|---|---|
| 1 | **Commit + push** the changes | your git flow | you (I pushed nothing) |
| 2 | **Install** the suite on the WS | §3.3 | you |
| 3 | **Run the live baseline** (the one real remaining step) | §3.4 | you |
| 4 | Wire the gate into CI / pre-release | §3.5 | you (optional) |
| 5 | Download public datasets | §3.7 | you (optional) |
| 6 | Decide: cut over ops call-sites, delete v1, stricter gate, label the manifest | §3.6 + below | you |

**Decisions (§6):** (a) migrate the old `ops/ws-factory-*` scripts to `ws-factory-bench-v2.sh` and
optionally delete the v1 `eval/*.py` one-offs; (b) whether to promote `facet_accuracy`/`macro_f1` to
hard blockers; (c) whether to add `expected_geometry` to the manifest for full-strength honesty (see
§3.4 note).

---

# PART 3 — HOW TO DO IT

> All commands assume you are in `projects/shinrai/factory/benchmark/` unless noted.

## 3.1 Run it on a laptop (no GPU) — start here

```bash
cd projects/shinrai/factory/benchmark

# validate the machine (local-only; drop --no-network to also probe endpoints)
python -m shinrai_bench preflight --no-network

# see the datasets behind the common interface
python -m shinrai_bench datasets

# a 30-second oracle run (predictions == goldens → all PASS), writes a full experiment dir:
mkdir -p /tmp/preds && for f in ../eval/corpus/handwritten-sketch/ir/*.json; do \
  cp "$f" "/tmp/preds/$(basename "${f%.json}").sketchir.json"; done
python -m shinrai_bench run --mode offline_pred --pred-dir /tmp/preds --name oracle
#   → total=14 PASS=14, facet 1.0, macro-F1 1.0, GATE: PASS
#   → experiments/<ts>__oracle__gemma26b/ has report.md/json/html + metrics.json + samples.jsonl

# regenerate / re-gate that run later, offline:
python -m shinrai_bench report experiments/<run-dir> --format md

# run the tests
for t in contracts preflight datasets runner metrics reporting full_pipeline migration; do
  python tests/test_$t.py
done            # → 49 offline tests
```
(On Windows, use a scratch dir instead of `/tmp`.)

To score **real** VLM predictions: emit one `<sample_id>.sketchir.json` per drawing into a dir (from
whatever produced them) and point `--pred-dir` at it. Missing file → `SKIPPED`; bad JSON → `JSON_ERROR`.

## 3.2 Commit (git — you do this)

```bash
cd <repo root>
# review first
git status
git diff --stat projects/shinrai/factory/benchmark ops/ws-factory-bench-v2.sh

# stage + commit (nothing is pushed by me)
git add projects/shinrai/factory/benchmark ops/ws-factory-bench-v2.sh \
        projects/shinrai/factory/eval/{run_ai_test_eval,factory_bench,eud_accuracy,compare_vlm_benchmark}.py
git commit -m "feat(factory-bench): SHINRAI Benchmark Suite v2 — full pipeline + release gate"
# push wherever you intend
```
`experiments/` and caches are gitignored, so runs never get committed.

## 3.3 Set up on the WS

```bash
# 1. sync the repo to the WS (your normal git flow)
cd /home/dev/projects/shinrai-ws/projects/shinrai/factory/benchmark

# 2. install (core = PyYAML; [live] adds httpx for the HTTP client lanes)
uv pip install -e '.[live]'          # or: python -m venv .venv && .venv/bin/pip install -e '.[live]'

# 3. confirm the customer manifest exists
ls "$FACTORY_AI_TEST_DATASET/manifest.json" || \
  python ../eval/build_ai_test_manifest.py "$FACTORY_AI_TEST_DATASET"

# 4. bring up the stack (your usual): genius :8003, Factory API :8420, Unlimited-OCR :9011
#    config/ws.yaml already points the dataset root at /mnt/e/ai/datasets/factory/ai-test-data
```

## 3.4 Run the live baseline (the remaining step)

One wrapper drives every lane; it preflights first and exits non-zero if the stack is down or the gate blocks:

```bash
bash ops/ws-factory-bench-v2.sh preflight        # abort if genius/OCR/Factory are down
bash ops/ws-factory-bench-v2.sh vision           # Vision→EUD accuracy on the golden corpus
bash ops/ws-factory-bench-v2.sh full --limit 3   # full pipeline smoke (1 per tier)
bash ops/ws-factory-bench-v2.sh gate             # THE RELEASE GATE (full corpus + tier floors + zero false-ready)
bash ops/ws-factory-bench-v2.sh capture          # full run + save jobs for offline replay
```

**Record the baseline:** open `experiments/<run>/report.md` (or `metrics.json`) and copy the headline
numbers — model-success rate, facet accuracy, macro-F1, per-tier quote-ready, false_ready count — into
`STATUS.md` / `AGENTS.md` as the measured v2 baseline.

**Replay anywhere:** the captured jobs let you re-score/re-gate offline with no GPU:
```bash
python -m shinrai_bench run --mode full --job-dir captures/<ts> --only ai_test_pdf \
  --override config/factory-release.yaml
```

> **Note (honesty depth).** The real manifest has no `expected_geometry`, so `geometry_honesty` runs in
> *self-consistency* mode (catches ready-but-missing-STEP / not-quote-ready / low-verify — same as v1,
> and enough for the false-ready gate). To also catch *wrong hole count / bounds / volume*, add
> `expected_geometry` + `expected_family` per sample to the manifest; the metric picks them up automatically.

## 3.5 The gate in CI / pre-release

`ws-factory-bench-v2.sh gate` returns **non-zero** when the release bar isn't met — use it as a gate:
```bash
bash ops/ws-factory-bench-v2.sh gate || { echo "release blocked"; exit 1; }
```
Tune the bar in `config/factory-release.yaml` (tier floors, `require_total`, which checks are `block_on`).
Re-gate a stored run without re-running: `python -m shinrai_bench report <run-dir>` (exits non-zero if it blocks).

## 3.6 Extending (no runner changes needed)

- **New model:** add an entry under `models.registry` in `default.yaml` (label, `url_env`, `default_url`,
  `prompt_version`); run with `--model <key>`.
- **New OCR engine:** add under `ocr_engines.registry`.
- **New dataset:** add under `datasets.registry` with an `adapter` (existing: `factory_ir`,
  `ai_test_manifest`, `prepared`) + `root`; add the key to `datasets.enabled`. A brand-new *format* is a
  new adapter class in `datasets/adapters/` (subclass `Dataset`, implement `_load`, `@register("name")`).
- **New metric:** subclass `Metric` in `metrics/`, set `name` + `golden_kinds`, implement `score`/`aggregate`,
  `@register`, add the name to `evaluation.metrics`.
- **New pipeline stage:** subclass `Stage`, add to `STAGE_REGISTRY` + `MODE_STAGES` in `pipeline/stages/__init__.py`.

## 3.7 Public datasets (optional)

On a **networked** host (needs the `datasets` extra):
```bash
uv pip install -e '.[datasets]'
python scripts/download_datasets.py --only cord --limit 200
# then add "cord" to datasets.enabled and re-run `datasets` / `run`
```
⚠ Verify the first `datasets/<name>/golden.jsonl` — the HuggingFace field extraction for DocLayNet/CORD is
defensive but unverified (no network here). Confirm each license (CORD = CC BY 4.0, DocLayNet = CDLA-Permissive);
NC/research-only sets are internal-eval only, never shipped to client boxes.

## 3.8 Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `preflight` exits 1, `model_reachable`/`factory_reachable` FAIL | the stack is down — start genius `:8003` / Factory `:8420` / OCR `:9011`, or use `--no-network` for local checks |
| a whole run is `INFRA_ERROR` | an endpoint was down but preflight was skipped — run `preflight` first; check `samples.jsonl` `error` fields |
| `GATE: FAIL` exit 1 | expected when the bar isn't met — read the `[BLOCK]` lines in `report.md`; `false_ready > 0` is a release blocker |
| `report <dir>` says "not an experiment dir" | the path has no `metrics.json` — point at an `experiments/<run>/` dir |
| downloader `[FAIL] ... 'datasets' extra` | run on a networked host with `pip install -e '.[datasets]'` |
| high `timeout_rate` | capacity/latency, not correctness — raise `run.budgets_s.*` or reduce load; it's reported separately, never as wrong answers |

---

# PART 4 — REFERENCE

## 4.1 CLI

```
python -m shinrai_bench preflight [--config F] [--override F ...] [--model K] [--ocr K] [--no-network] [--json]
python -m shinrai_bench datasets  [--config F] [--override F ...] [--json]
python -m shinrai_bench run  --mode {offline_pred|vision_eud|full}
     [--pred-dir D] [--job-dir D] [--capture-dir D] [--model K] [--only ds,ds] [--limit N]
     [--name NAME] [--override F ...] [--no-preflight] [--no-gate] [--json]
python -m shinrai_bench report <experiment-dir> [--format md|json|html] [--write] [--no-gate]
python -m shinrai_bench info
```
Exit codes: `0` ok · `1` preflight failed / gate blocked · `2` config or bad-dir error.

## 4.2 Config (layering)

`load_config(default.yaml, ws.yaml, factory-release.yaml, …)` — later layers win; `${ENV}` interpolated
at load; nothing is hardcoded. Key sections: `run.budgets_s` / `run.retries`, `preflight.checks`,
`models.registry` / `ocr_engines.registry`, `pipeline.{mode,offline,full}`, `datasets.{enabled,registry}`,
`evaluation.{tolerances,metrics,thresholds,gate}`, `experiment`, `reporting`, `logging`. Overrides:
`config/ws.yaml` (GPU + dataset roots + capture), `config/factory-release.yaml` (the release policy).

## 4.3 Experiment dir layout

```
experiments/{ts}__{name}__{model}/
├─ config.snapshot.yaml   the effective merged config for this run
├─ manifest.json          run_id · git sha (+dirty) · host · seed · env · selection · gate verdict
├─ samples.jsonl          one structured row per sample (status · attribution · metrics · latency · stages)
├─ outputs/<sample_id>/   per-sample artifacts (prediction.json, …)
├─ metrics.json           the aggregated summary (headline + per-tier + per-dataset + metric rollups)
└─ report.{md,json,html}  the human report + the gate verdict
```
A report is a **pure function of the run dir** — regenerate/re-gate any run later with no live services.

## 4.4 Doc map

| File | Read for |
|---|---|
| **PROJECT-GUIDE.md** (this) | the complete account: what · what-to-do · how |
| `START-HERE.md` | the fast overview + quickstart |
| `HANDOFF.md` | the action checklist |
| `README.md` | feature/status summary |
| `docs/ARCHITECTURE.md` | the full design, the 10 objectives, the phase plan, the *why* |
| `docs/MIGRATION.md` | v1→v2 mapping + the WS runbook |

---

## Bottom line

The suite is built, twice-reviewed, **49-test-green**, and documented. The single remaining step is
operational, not code: **run `ws-factory-bench-v2.sh gate` on the WS** to record the measured baseline
(§3.4). Nothing is committed or pushed — that's yours (§3.2).
