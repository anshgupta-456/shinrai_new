# v1 → v2 migration

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

SHINRAI Benchmark Suite **v2** (`projects/shinrai/factory/benchmark/`) supersedes the
v1 one-off eval scripts under `projects/shinrai/factory/eval/`. v2 keeps the same
*scoring math* (it imports v1's `bench_metrics` + `eud_accuracy` — see
`metrics/_v1.py`) but wraps it in a robust, reproducible, config-driven framework that
separates **model failures from infrastructure failures**, structures every run, and
gates releases with a CI exit code.

The v1 scripts still work and are **not deleted** (the WS `ops/ws-factory-*` scripts
may reference them). They carry a deprecation banner pointing here. Cut over ops
call-sites to `ops/ws-factory-bench-v2.sh` at your own pace.

## What moved where

| v1 (kept, deprecated) | v2 replacement |
|---|---|
| `eval/run_ai_test_eval.py --gate api` (PDF tiers → job) | `run --mode full --only ai_test_pdf` (the `factory` stage) |
| `eval/eud_accuracy.py` (facet scoring) | `metrics/eud_facets.py` (same `score_one`, per-run + aggregated) |
| `eval/factory_bench.py` (per-feature P/R/F1) | `metrics/geometry_prf.py` (same `score_geometry`) |
| `eval/run_ai_test_eval.py::geometry_honesty` | `metrics/geometry_honesty.py` (ported verbatim; the TRUST metric) |
| `eval/compare_vlm_benchmark.py` (A/B/C leaderboard) | `run --model <key>` per model → compare `metrics.json` / `report.*` |
| `ops/ws-factory-pixelrag-tier-eval.sh` (the release gate) | `ops/ws-factory-bench-v2.sh gate` (+ `config/factory-release.yaml`) |
| manual `curl …/health` stack checks | `run --mode …` runs **preflight** first (abort-on-fail) |
| ad-hoc `/tmp/...` work dirs, clobbered each run | `experiments/{ts}__{name}__{model}/` (unique, reproducible) |
| final JSON report only | `samples.jsonl` (per-sample) + `metrics.json` + `report.{md,json,html}` |

## The release gate — v1 vs v2

The v1 gate (`ws-factory-pixelrag-tier-eval.sh`) enforced, in inline Python:
corpus coverage (69 PDFs), per-tier quote-ready floors (easy 0.80 / standard 0.60 /
complex 0.40), and **zero false-ready**. v2 encodes all three as config:

```yaml
# config/factory-release.yaml (layer over ws.yaml for the gate run)
evaluation:
  thresholds:
    tier_ready_floors: { easy: 0.80, standard: 0.60, complex: 0.40 }
  gate:
    block_on: ["false_ready", "infra_error_rate", "tier_ready", "coverage"]
    require_total: 69
```

…and the reporting gate turns any violation into a **non-zero exit** (`report.md`
Recommendations show `[BLOCK]`/`[WARN]`). The crucial invariant is unchanged: a
false-ready / wrong-CAD job always fails the gate.

## WS runbook

```bash
# 0) validate the stack (abort before burning GPU if anything is down)
bash ops/ws-factory-bench-v2.sh preflight

# 1) Vision → EUD accuracy on the golden sketch corpus
bash ops/ws-factory-bench-v2.sh vision

# 2) full pipeline over the customer PDF tiers (smoke: 1 per tier)
bash ops/ws-factory-bench-v2.sh full --limit 3

# 3) the RELEASE gate — full corpus, tier floors, zero false-ready (exit 1 = blocked)
bash ops/ws-factory-bench-v2.sh gate

# 4) capture jobs on the WS, then re-score / re-gate anywhere offline (no GPU)
bash ops/ws-factory-bench-v2.sh capture
python -m shinrai_bench run --mode full --job-dir captures/<ts> --only ai_test_pdf \
  --override config/factory-release.yaml
```

Every run writes a self-contained `experiments/<run>/` dir; `report <dir>` re-renders
and re-gates it later with no live services.

## Why cut over

- **Infra ≠ model.** A downed OCR sidecar is `OCR_ERROR` / `INFRA_ERROR`, excluded from
  the accuracy denominator — never a silent 0% that looks like a weak model (v1 W1–W3).
- **Reproducible.** Every run captures git SHA + effective config + env + seed.
- **Observable.** One structured JSONL line per sample; the whole report is a pure
  function of the run dir.
- **Extensible.** New model / OCR / dataset / stage / metric = one class + a config
  entry, no runner rewrite.
