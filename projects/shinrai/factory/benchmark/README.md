# SHINRAI Benchmark Suite v2

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> The primary quality-assurance framework for **SHINRAI Factory** — the AI
> engineering-drawing understanding pipeline
> (Drawing → OCR → Pipeline A → VLM → **EUD** → SketchIR → Verify → CAD).

A **production evaluation framework**, not an ML research benchmark. Its defining property:

> **Infrastructure failures are never counted as model failures, and a model failure never
> silently becomes a "0% accuracy" score.** Every run reports *model success* (was the output
> usable), *accuracy* (was it right), and *infra/inconclusive* failures as three separate
> numbers — so you always know whether the **model** is weak or the **stack** is broken.

Design and rationale: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.
v1 → v2 cutover: **[docs/MIGRATION.md](docs/MIGRATION.md)**.
Measured results live in the report at `docs/factory_eval_results.md` (§17–§19).

## Install

The suite's own deps are deliberately tiny (`PyYAML`, plus `httpx` for live lanes) so it
self-checks on a laptop. **The live lanes import the product**, which needs the product's
environment — run them through the `api` project, not the suite's own venv:

```bash
cd projects/shinrai/factory/benchmark

# offline lanes (no GPU, no product import)
uv run python -m shinrai_bench preflight --no-network

# live lanes — MUST use the product's env or product_bridge fails to import pydantic
uv --project ../api run --with pyyaml --with httpx python -m shinrai_bench run ...
```

!!! warning
    `uv run python -m shinrai_bench run --mode vision_eud` from this directory resolves the
    *suite's* venv, which has no `pydantic` → every sample dies `INFRA_ERROR: cannot import
    vision/factory_pipeline`. The suite reports that honestly rather than as a 0% score, but
    the run is wasted. Use `--project ../api` for anything live.

## Run

```bash
# validate the machine first — exits 1 if a dependency is down, so an outage
# knowable at second 0 never dies at sample 30
python -m shinrai_bench preflight
python -m shinrai_bench datasets            # enumerate corpora behind one interface

# score pre-emitted predictions (no GPU) -> a reproducible experiment dir
python -m shinrai_bench run --mode offline_pred --pred-dir <dir-of-*.sketchir.json> --name demo

# regenerate / re-gate any stored run — a report is a pure function of its dir
python -m shinrai_bench report experiments/<run> --format md

# full mode by replaying captured Factory jobs (no GPU); false-ready jobs block the gate
python -m shinrai_bench run --mode full --job-dir <dir-of-*.job.json> --only ai_test_pdf
```

**Live on the WS** (needs the GPU stack) — one wrapper, runbook in [docs/MIGRATION.md](docs/MIGRATION.md):

```bash
bash ops/ws-factory-bench-v2.sh preflight         # abort before burning GPU if the stack is down
bash ops/ws-factory-bench-v2.sh vision            # Vision→EUD on the golden corpus
bash ops/ws-factory-bench-v2.sh full --limit 3    # full pipeline smoke
bash ops/ws-factory-bench-v2.sh gate              # RELEASE gate (exit 1 = blocked)
bash ops/ws-factory-bench-v2.sh capture           # save jobs → replay/re-gate offline
```

**Tests** — 49 offline, no GPU:

```bash
for t in contracts preflight datasets runner metrics reporting full_pipeline migration; do
  python tests/test_$t.py
done
```

## Modes

| Mode | Stages | Needs |
|---|---|---|
| `offline_pred` | `vision_eud` (loads pre-emitted JSON) | nothing — laptop |
| `vision_eud` | `ocr` → `vision_eud` | VLM (+ ingest, for `product_pipeline`) |
| `full` | `factory` (Factory API client) | Factory API `:8420`, or `--job-dir` to replay |

Extractors (`pipeline.vision.extractor`) select what the `vision_eud` stage drives:
`product_eud` (== v1 `eud_accuracy --live`) · `product_pipeline` (== v1 `--full-pipeline`,
does its own fail-soft OCR) · `raw_vlm` (generic prompt — **not** comparable to the others).

## Design invariants (never violated)

1. **Infra ≠ model.** A timeout, OCR outage, GPU OOM, or unreachable endpoint is *never* a wrong
   prediction. Accuracy is computed over `PASS` + model-failure samples only.
2. **Invalid JSON is `JSON_ERROR`**, tracked apart from a wrong-but-well-formed answer.
3. **One source of scoring truth.** v2 *imports* v1's verified math (`metrics/_v1.py`) rather than
   reimplementing it, so numbers stay continuous with the historical report.
4. **Config over code.** Paths, URLs, models, ports, timeouts, tolerances, datasets — all YAML.
5. **Reproducible.** Every run gets a unique experiment dir + `manifest.json` (git sha, env, seed).
6. **On-prem.** HTTP to the WS model/OCR stack; no cloud dependency.
7. **Additive.** The `../eval/*` gates keep working; v2 absorbs them (deprecation banners, not deletions).

## Layout

```
shinrai_bench/
  status.py          the 7-status taxonomy + failure attribution  <- the heart
  records.py         SampleResult / StageResult (log + report schema)
  config.py          YAML loader (${ENV}, deep-merge, repo-relative)
  health.py          stdlib probes: HTTP · GPU · disk · schema
  preflight.py       typed checks + abort-before-run
  experiment.py      unique run dir + manifest (git sha · env · seed)
  runner.py          preflight → stages (budget + retry) → samples.jsonl + metrics.json
  summary.py         model / infra / inconclusive split, per-tier, latency
  datasets/          Sample · Dataset ABC · registry · adapters
  pipeline/          Stage ABC, typed errors, product_bridge, stages/
  metrics/           eud_facets · geometry_prf · pipeline_outcome · geometry_honesty
  reporting/         one section model → md · json · html + the QA gate
config/              default.yaml · vlm-compare.yaml · factory-release.yaml
tests/               49 offline tests (8 files)
```

## Troubleshooting

| Symptom | Cause |
|---|---|
| `INFRA_ERROR: No module named 'pydantic'` | ran in the suite's venv — use `uv --project ../api run` |
| Every sample `OCR_ERROR` / ingest 422 | `SHINRAI_OCR_URL` needs the **`/ocr` path**, not the bare origin |
| Green run, but OCR never called | check `docker logs shinrai-ocr \| grep -c "POST /ocr"` **before** trusting a number |
| `UnicodeEncodeError` printing `φ` | Windows cp1252 — `PYTHONIOENCODING=utf-8` |
| Preflight exits 1 | a dependency is genuinely down; `--no-network` for local-only checks |

## Known caveats (honest)

- **Any corpus generated before 2026-07-17 is INVALID — regenerate it.** `sketch_synth._load_font`
  silently rendered 8px text instead of the requested 22px on Windows, and produced different images
  per OS from the same seed. Fixed — but every number in `docs/factory_eval_results.md` §1–§19 was
  measured on that corpus **and** the pre-fix metric. **Do not compare across that line** (§20).
- **Read `manifest.json::captured_env` before believing a run's label.**
  `run_factory_fugu_pipeline` routes internally on `FACTORY_EUD` (default `0` = the legacy one-shot,
  NOT the EUD). Report §17–§19 were published as EUD results while running the legacy path — the
  manifest didn't capture that flag. It captures all 13 path-deciding flags now; that is the file's
  entire job.
- **The synthetic corpora are clean and small-canvas.** They stress scale and consistency, not
  real-world noise. `gen_synth_corpus.py --degrade` is the robustness tier; the real fax/handwriting
  tail (customer `ai-test-data`) is founder-gated. **86.1% `geometry_ok` is a clean-synthetic
  number** — the honest figure for real fax/hand-sketch input remains unmeasured.
- **Component-boundary numbers are not pipeline numbers — this cost us three wrong conclusions.**
  An OCR change that lifted text recall 53%→83% delivered **zero** extra correct dimensions
  end-to-end and was rejected by a controlled A/B (§19.6). Another passed its unit tests *and* a live
  probe while silently corrupting bbox coordinate space, because the corpus's single aspect ratio
  hid it (§19.3/§19.5). **Measure end-to-end, and A/B one variable at a time.**
