# FACTORY Benchmark Framework

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Status: framework built 2026-07-13 · reproducible, production-oriented, TRUST-preserving.

A rigorous evaluation framework for selecting the production vision model and guiding
architecture work by **measurable engineering performance**, not image-only accuracy. It
evaluates the **complete production pipeline** and reports **per-feature precision/recall/F1**
plus **pipeline outcomes** (ready / clarify / wrong_cad / verify_fail), split by difficulty
and by degradation type.

**TRUST is preserved end-to-end** — the framework measures the VLM as an *engineering
reader*, never a CAD generator. Pipeline A, SketchIR, verification, deterministic CAD
emitters, and the TRUST boundary are unchanged.

---

## Architecture under test (unchanged)

```
Drawing → Pipeline A (candidate SketchIR) → Vision(VLM) → OCR-merge → Verify → CAD
```
The VLM produces the **EUD** (understanding) only; `eud_to_sketchir` crosses the TRUST
boundary; OCR owns numbers; `verify.py` is the authority; CAD is deterministic.

---

## What the framework measures

### Per-feature P / R / F1 (Phase 7) — `eval/bench_metrics.py`
Instead of one accuracy score, TP/FP/FN per feature → precision, recall, F1:
- **geometry**: `entity_kinds`, `holes` (matched by diameter), `dims` (matched by value),
  `extrude` (height)
- **engineering** (from the EUD): `material`, `tolerance`, `intent` (handwritten operation)

Matching uses a relative tolerance (default 2%). Aggregates across the corpus.

### Pipeline outcomes (Phase 2) — `bench_metrics.pipeline_outcome`
Every drawing lands in exactly one bucket:
- **ready** — `result.ok` **and** geometry matches golden (right kinds + hole count + all
  golden numbers present)
- **wrong_cad** — emitted `ok` **but** geometry wrong (the dangerous case — measured, not
  assumed away)
- **clarify** — not ok, has clarify items (the honest HITL path)
- **verify_fail** — not ok, no clarify (verification blocked)

Plus **Pipeline A candidate rate** (fraction where A produced an IR; Qwen still always looks) and
**OCR contribution** (overall-F1 delta with vs without OCR). Pipeline A does **not** reduce VLM
usage: there is no skip-rate.

### Difficulty tiers (Phase 6) & robustness (Phase 8)
- Tier per drawing (`easy`/`standard`/`complex`) from an explicit label or hole-count.
  `ready_by_tier` is reported.
- `eval/gen_robustness.py` emits per-degradation variants (**blur · rotate · lowres ·
  noise · occlusion**) from a clean corpus; benchmark each to get a **degradation curve**.

---

## The runner (Phase 1) — `eval/factory_bench.py`

Evaluates **multiple models under identical conditions** (same prompts, drawings, OCR,
metrics). Because the server holds one VLM at a time, models are run **sequentially** (each
stays loaded). Writes a per-model JSON + a `comparison.md`.

```bash
FACTORY_GENIUS_URL=http://127.0.0.1:11500/v1 FACTORY_VISION_BACKEND=gemma \
FACTORY_EUD=1 FACTORY_PIPELINE_MODE=fugu_legacy \
uv --project api run python eval/factory_bench.py \
   --corpus <geom_dir> --eng-corpus <eng_dir> \
   --models gemma3:12b,qwen2.5vl:7b,qwen2.5vl:32b --mode full \
   --ocr-url http://127.0.0.1:8209 --eng-ocr-url http://127.0.0.1:8829 \
   --out <report_dir>
```

Toggles that compose with the benchmark (all default OFF, gated): `FACTORY_EUD_MULTIPASS`
(staged prompting, Phase 5), `FACTORY_EUD_CONSTRAINTS` (EUD→constraint-graph), `FACTORY_RAG`.

---

## Corpus generators

| Generator | Produces | Phase |
|---|---|---|
| `gen_synth_corpus.py [--degrade]` | parametric plates/disks + ground-truth IR; `--degrade` = poor scan | 6 / 8 |
| `gen_eng_corpus.py` | material + tolerance + handwritten-instruction ground truth | 3 / 7 |
| `gen_robustness.py --base <c> --out <r>` | per-degradation variants (blur/rotate/lowres/noise/occlusion) | 8 |

---

## How this answers the success-criteria questions

| Question | Answered by |
|---|---|
| Which VLM is best for drawing understanding? | `factory_bench --models …` → `comparison.md` macro-F1 + per-feature F1 |
| How much does OCR improve understanding? | OCR-contribution = with-OCR minus without-OCR overall F1 (run both modes) |
| How often does Pipeline A produce a candidate IR? | Pipeline A candidate rate (Qwen still always looks; there is no skip-rate) |
| Does the EUD architecture improve production accuracy? | full-pipeline `ready` + per-feature F1 with `FACTORY_EUD=1` vs legacy |
| Ready vs Clarify vs Wrong-CAD rate for the full pipeline? | `outcomes` block per model |
| Which failure modes remain (handwriting / degraded / docs)? | engineering-layer F1 + `gen_robustness` degradation curve + `clarify_codes` |

---

## Status of the 8 phases

| Phase | Deliverable | Status |
|---|---|---|
| 1 | multi-model benchmark, identical conditions | ✅ `factory_bench.py` |
| 2 | full-pipeline metrics (ready/clarify/wrong_cad/…) | ✅ `bench_metrics.pipeline_outcome` |
| 3 | EUD schema (handwriting/revision/material/tol/conf) | ✅ present in `eud.py` + enricher |
| 4 | converter info-loss (hole Ø / thickness / annotations) | ✅ fixed (see eval doc §9, §15) |
| 5 | staged engineering-reasoning prompting | ✅ `extract_eud_multipass.py` (gated) |
| 6 | expanded, difficulty-separated dataset | ✅ generators + tiering; **real data pending** |
| 7 | per-feature precision/recall/F1 | ✅ `bench_metrics.py` |
| 8 | robustness benchmarks (blur/rotate/…) | ✅ `gen_robustness.py`; runs pending |

**Honest gaps (need resources, not code):** the *numbers* across all models × the full
tiered/robustness corpus need many hours of VLM time (and the server holds one model at a
time); the **real factory corpus** (handwriting, fax, JA drawings) is customer-private; the
production ceiling needs the **Gemma 4 26B**. The framework is built and reproducible — the
remaining work is *running* it at scale and feeding it real data.

---

## Constraints honored
The VLM cannot generate CAD, invent dimensions, override OCR, or bypass verification.
SketchIR remains the contract between AI understanding and deterministic CAD. Every
benchmark addition is gated and defaults OFF; the proven pipeline is never disturbed.
