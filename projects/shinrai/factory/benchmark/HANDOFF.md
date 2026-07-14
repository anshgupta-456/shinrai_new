# SHINRAI Benchmark v2 — handoff checklist (what you need to do)

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

**Status:** all 8 build phases are done and **offline-verified (46 tests green)** on this
machine. Everything doable without the WS GPU stack is finished. What's left needs your
git access, the WS, or your decision — that's this list.

---

## 0. TL;DR — the one thing that actually matters

Run the live release gate on the WS to record the production baseline:

```bash
bash ops/ws-factory-bench-v2.sh preflight   # confirms the stack is up (aborts if not)
bash ops/ws-factory-bench-v2.sh gate        # full corpus + tier floors + zero false-ready
```

Everything else below is setup, commit hygiene, and optional polish.

---

## 1. Review & commit (you're driving git — I pushed nothing)

This session changed **20 tracked files** and added **6 new files**. Suggested single commit:

```bash
git add projects/shinrai/factory/benchmark ops/ws-factory-bench-v2.sh \
        projects/shinrai/factory/eval/{run_ai_test_eval,factory_bench,eud_accuracy,compare_vlm_benchmark}.py
git commit -m "feat(factory-bench): SHINRAI Benchmark Suite v2 — full pipeline + release gate"
# then push wherever you intend (I did not touch any remote)
```

What's in it:
- **New:** `shinrai_bench/pipeline/stages/factory.py`, `config/factory-release.yaml`,
  `docs/MIGRATION.md`, `tests/test_full_pipeline.py`, `tests/test_migration.py`,
  `ops/ws-factory-bench-v2.sh`.
- **Modified (benchmark):** the runner/metrics/reporting/summary/config/cli wiring for full
  mode + the release gate, and a centralized service-URL resolver in `config.py`.
- **Modified (v1 eval scripts):** comment-only **deprecation banners** on the 4 main scripts —
  they still run and v2 imports their scoring math, so nothing breaks.

Quick sanity before committing:
```bash
cd projects/shinrai/factory/benchmark
for t in contracts preflight datasets runner metrics reporting full_pipeline migration; do
  python tests/test_$t.py || break
done            # expect: 46 offline tests passed
```

---

## 2. One-time WS setup

On the WS (`/home/dev/projects/shinrai-ws`):

1. **Sync the repo** to the WS (your normal git bundle / pull flow).
2. **Install the package + live extra** (for the HTTP client lanes):
   ```bash
   cd projects/shinrai/factory/benchmark
   uv pip install -e '.[live]'        # or: python -m venv .venv && .venv/bin/pip install -e '.[live]'
   ```
   Core needs only PyYAML; `[live]` adds httpx for the vision/OCR/Factory HTTP calls.
3. **Check `config/ws.yaml`** points at the real dataset root
   (`/mnt/e/ai/datasets/factory/ai-test-data`) and that the customer PDF **manifest exists**:
   ```bash
   ls "$FACTORY_AI_TEST_DATASET/manifest.json" || \
     python projects/shinrai/factory/eval/build_ai_test_manifest.py "$FACTORY_AI_TEST_DATASET"
   ```
4. The stack ports the benchmark expects (all overridable by env): genius `:8003`,
   Factory API `:8420`, Unlimited-OCR `:9011`. Bring them up with your usual
   `ops/ws-llm-switch.sh product` + Factory service.

---

## 3. Run the live lanes + record the baseline

```bash
# 0) preflight — refuses to run (exit 1) if any endpoint is down, before burning GPU
bash ops/ws-factory-bench-v2.sh preflight

# 1) Vision → EUD accuracy on the golden sketch corpus (facet accuracy, macro-F1)
bash ops/ws-factory-bench-v2.sh vision

# 2) full pipeline smoke over the customer PDF tiers (1 per tier first)
bash ops/ws-factory-bench-v2.sh full --limit 3

# 3) THE RELEASE GATE — full corpus, tier floors (0.80/0.60/0.40), zero false-ready.
#    Exit 1 = release blocked. This is the number to record as the baseline.
bash ops/ws-factory-bench-v2.sh gate

# 4) capture the jobs so you (or CI) can re-score / re-gate offline anywhere, no GPU:
bash ops/ws-factory-bench-v2.sh capture
#    → later, on any machine:
#    python -m shinrai_bench run --mode full --job-dir captures/<ts> --only ai_test_pdf \
#      --override config/factory-release.yaml
```

Each run writes a self-contained `experiments/<run>/` dir (config snapshot · manifest ·
`samples.jsonl` · `metrics.json` · `report.md/json/html`). **Record the headline numbers**
(model-success rate, facet accuracy, macro-F1, per-tier quote-ready, false_ready count) into
`STATUS.md` / `AGENTS.md` as the measured v2 baseline — this replaces the ad-hoc v1 numbers.

---

## 4. (Optional) Public datasets — DocLayNet / CORD

Only if you want the public-benchmark coverage. On a **networked** host:

```bash
cd projects/shinrai/factory/benchmark
uv pip install -e '.[datasets]'
python scripts/download_datasets.py --only cord --limit 200   # then add "cord" to datasets.enabled
```

⚠ **Verify on first fetch:** the HuggingFace field-extraction for DocLayNet/CORD in
`scripts/download_datasets.py` is coded defensively but I could not run it here (no network /
`datasets` lib). Eyeball the first `datasets/<name>/golden.jsonl` and adjust the converter if a
field name differs. Also confirm each dataset's **license** before use (CORD = CC BY 4.0,
DocLayNet = CDLA-Permissive) — NC/research-only sets are internal-eval only, never shipped.

---

## 5. Use it as the QA gate (ongoing)

- **CI / pre-release:** `ws-factory-bench-v2.sh gate` returns non-zero when the bar isn't met —
  wire it as a release check. `report <experiment-dir>` re-renders + re-gates a stored run.
- **Tune the bar** in `config/factory-release.yaml` as the model improves (tier floors,
  `require_total`, and which violations are hard blockers via `gate.block_on`).
- **Compare models:** `run --model <key>` per model, then diff their `metrics.json` / `report.md`.

---

## 6. Decisions left to you

1. **Cut over the ops call-sites.** The old `ops/ws-factory-*` scripts still call the v1 eval
   scripts. Migrate them to `ws-factory-bench-v2.sh` at your pace (`docs/MIGRATION.md` maps each
   one), then optionally delete the v1 `eval/*.py` one-offs. I left them working + deprecated.
2. **Promote quality floors to blockers?** Today `facet_accuracy` / `macro_f1` below floor only
   **warn**; `false_ready` + infra + tier + coverage **block**. Add the former to
   `gate.block_on` if you want a stricter gate.
3. **Delete vs keep v1.** v2 imports v1's scoring math (`metrics/_v1.py`), so don't delete
   `eval/bench_metrics.py` or `eval/eud_accuracy.py` unless you first inline that math into v2.

---

## Known caveats (honesty)

- **Verified here (laptop):** preflight, dataset enumeration, offline_pred scoring, all metrics,
  reporting + gate, and full mode via **captured-job replay** — 46 offline tests.
- **NOT yet run (WS-gated):** the live model/OCR/Factory HTTP round-trips. The client code is
  structurally correct and error-mapped, but its first real exercise is step 3 above. If a live
  response shape differs from expectation, preflight/the typed stage errors will surface it as
  `INFRA_ERROR`/`OCR_ERROR` (never a fake model score) — check `samples.jsonl` for the detail.
- **DocLayNet/CORD converters** are unproven (step 4 caveat).
- **Honesty depth depends on manifest labeling.** The real customer manifest
  (`build_ai_test_manifest.py`) has no `expected_geometry`, so `geometry_honesty` runs in
  *self-consistency* mode — it catches ready-but-missing-STEP / not-quote-ready / low-verify
  (same as v1 on the same manifest, and enough for the false-ready gate). To also catch
  *wrong hole count / bounds / volume*, add `expected_geometry`/`expected_family` per sample to
  the manifest; the metric picks them up automatically.
