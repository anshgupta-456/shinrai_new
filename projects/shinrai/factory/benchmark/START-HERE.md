# START HERE — SHINRAI Benchmark Suite v2

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> The single read-first file. What this is · how to run it · what was built · what's fixed · where everything lives.

---

## What this is

A **production evaluation framework** for the SHINRAI Factory pipeline
(`Engineering Drawing → OCR → Pipeline A → VLM → EUD → SketchIR → Verify → CAD`).

It replaces the v1 one-off eval scripts (`projects/shinrai/factory/eval/*.py`) with a modular,
config-driven, reproducible suite whose defining property is:

> **Infrastructure failures are never counted as model failures, and a model failure never
> silently becomes a "0% accuracy" score.** A run reports *model success* (was the output
> usable), *accuracy* (was it correct), and *infra/inconclusive* failures as three separate
> numbers — so you always know whether the **model** is weak or the **stack** is broken.

**Status:** all 8 build phases landed + a full cross-phase review. **47 offline tests pass.**
Everything runs on a laptop via captured/pre-emitted data; the live model/OCR/Factory lanes
run on the WS.

---

## How to start (laptop — works today, no GPU)

```bash
cd projects/shinrai/factory/benchmark

# 1. validate the machine (exits 1 if a dependency is down; --no-network for local-only)
python -m shinrai_bench preflight --no-network

# 2. see the datasets wired in behind one interface
python -m shinrai_bench datasets

# 3. score pre-emitted predictions → a full reproducible experiment dir (report + gate)
#    (make a preds dir of <sample_id>.sketchir.json; the goldens work as a perfect "oracle")
python -m shinrai_bench run --mode offline_pred --pred-dir <preds-dir> --name demo

# 4. full pipeline by REPLAYING captured Factory jobs (no GPU) — false-ready jobs block the gate
python -m shinrai_bench run --mode full --job-dir <jobs-dir> --only ai_test_pdf

# 5. (re)generate + re-gate a report from any stored run, later, offline
python -m shinrai_bench report experiments/<run> --format md

# run the whole test suite
for t in contracts preflight datasets runner metrics reporting full_pipeline migration; do
  python tests/test_$t.py
done            # → 47 offline tests
```

A 30-second oracle run you can paste as-is (from `projects/shinrai/factory/benchmark`):
```bash
mkdir -p /tmp/preds && for f in ../eval/corpus/handwritten-sketch/ir/*.json; do \
  cp "$f" "/tmp/preds/$(basename "${f%.json}").sketchir.json"; done
python -m shinrai_bench run --mode offline_pred --pred-dir /tmp/preds --name oracle
# → 14/14 PASS, facet 1.0, macro-F1 1.0, GATE: PASS
```
(On Windows use a scratch dir instead of `/tmp`.)

Each run writes `experiments/{ts}__{name}__{model}/` containing: `config.snapshot.yaml`,
`manifest.json` (git SHA · env · seed), `samples.jsonl` (one structured row per sample),
`outputs/<id>/prediction.json`, `metrics.json`, and `report.{md,json,html}`.

---

## How to start (WS — the live lanes)

Needs the GPU stack (genius `:8003`, Factory API `:8420`, Unlimited-OCR `:9011`). One wrapper:

```bash
bash ops/ws-factory-bench-v2.sh preflight     # abort if the stack is down
bash ops/ws-factory-bench-v2.sh vision        # Vision→EUD accuracy on the golden corpus
bash ops/ws-factory-bench-v2.sh full --limit 3 # full pipeline smoke over the PDF tiers
bash ops/ws-factory-bench-v2.sh gate          # RELEASE gate: coverage + tier floors + zero false-ready (exit 1 = blocked)
bash ops/ws-factory-bench-v2.sh capture       # save jobs → replay/re-gate offline anywhere
```

Full WS setup + the exact steps are in **`HANDOFF.md`** (install, env, recording the baseline).

---

## What was built (the 8 phases)

| Phase | What landed |
|---|---|
| **1 Foundation** | `status.py` (7-status taxonomy + attribution), `records.py` (SampleResult/StageResult), `config.py` (env-interpolating, deep-merge YAML loader) |
| **2 Observability & safety** | `preflight.py` (abort-before-run), `health.py` (HTTP/GPU/disk/schema probes), `experiment.py` (unique reproducible run dir), `logging_setup.py` (JSONL sink) |
| **3 Dataset abstraction** | `datasets/` — one `Dataset`/`Sample`/`GoldenAdapter` interface; adapters `factory_ir`, `ai_test_manifest`, `prepared`; CORD/DocLayNet downloader |
| **4 Runner** | `pipeline/` stages + typed `StageError`→status, `summary.py` (model/infra/inconclusive split), `runner.py`, the `run` CLI; budgets→TIMEOUT, parse→JSON_ERROR, endpoint→INFRA/OCR |
| **5 Metrics** | `metrics/` — `eud_facets`, `geometry_prf`, `pipeline_outcome`, `geometry_honesty` (false-ready), dispatched by `golden_kind`; imports the **verified v1 scoring math** (one source of truth) |
| **6 Reporting + gate** | `reporting/report.py` → md/json/html; the **QA gate** flags against thresholds → non-zero exit for CI; `report` CLI re-gates stored runs |
| **7 Full pipeline** | `stages/factory.py` — `full` mode is a pure client of the Factory API; `job_dir` replay makes it laptop-verifiable |
| **8 Migration** | `ops/ws-factory-bench-v2.sh`, `config/factory-release.yaml` (tier floors + coverage), job `capture_dir`, v1 deprecation banners, `MIGRATION.md` |

---

## Bugs found & fixed (two review passes)

Reading the integration seams against the *real* data (not just the tests) surfaced real issues:

1. **🔴 The release gate was vacuous on real data.** Metric scoring required a labeled golden,
   but the real customer manifest has no `expected_geometry` → `geometry_honesty` +
   `pipeline_outcome` never ran on it → false-ready + tier-ready checks silently no-op'd.
   **Fixed:** score on any prediction *or* job; golden-needing metrics self-skip. Regression test added.
2. **🔴 Output-dir collision on Japanese names.** `sample_output_dir` slugged the id, stripping all
   non-ASCII — so `図面A` / `部品A` (real customer PDF stems) both mapped to one dir and **clobbered each
   other's `prediction.json`**. **Fixed:** guarantee unique dirs per sample. Regression test added.
3. **🔴 `extract_json` brace-counting bug.** A `}` inside a string value + trailing prose broke the
   parser. **Fixed:** use `json.JSONDecoder().raw_decode` (respects strings, ignores trailing text). Test added.
4. **🟡 Preflight didn't check the Factory API in full mode.** Full mode is a client of `:8420`, but
   preflight only probed the VLM/OCR — a downed Factory would pass, then every sample dies `INFRA_ERROR`.
   **Fixed:** added a `factory_reachable` check for full-live mode. Test added.
5. **🟡 Stage-selection inconsistency.** `OcrStage.applies()` read the legacy `pipeline.stages`
   list, which could contradict the mode-driven `build_pipeline`. **Fixed:** gate only on the OCR engine.
6. **🟢 Config honesty + polish.** `run.concurrency` (documented as reserved — sequential is correct
   for the one-VLM GPU), `logging.console` (now honored), several em-dash log lines → ASCII, a centralized
   endpoint resolver, and 6 unused imports removed.

All verified: **49 offline tests + edge-case probes** (empty run, single sample, all-infra run).

---

## Where everything lives (doc map)

| File | Read it for |
|---|---|
| **`START-HERE.md`** (this) | the overview + fastest path to running it |
| **`HANDOFF.md`** | **your action items** — commit, WS setup, recording the live baseline, decisions |
| `README.md` | feature/status summary + quickstart |
| `docs/ARCHITECTURE.md` | the full design, the 10 objectives, the phase plan, and *why* each decision |
| `docs/MIGRATION.md` | v1→v2 mapping, the release-gate parity, the WS runbook |
| `config/default.yaml` | the single source of run configuration (nothing is hardcoded) |
| `config/ws.yaml` · `config/factory-release.yaml` | WS overrides + the release-gate policy |

---

## The one remaining step (not code)

Run `bash ops/ws-factory-bench-v2.sh gate` on the WS against the live stack to record the
measured production baseline. That's the only thing that can't be done off the WS — everything
else is built, reviewed, and test-verified.

> Git: nothing is committed or pushed — that's yours to do (see `HANDOFF.md §1`).
