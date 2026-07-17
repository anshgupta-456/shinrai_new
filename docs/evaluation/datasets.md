---
title: Factory eval datasets & corpora
tags:
  - factory
  - evaluation
  - datasets
---

# Factory eval datasets & corpora

The corpora behind the FACTORY eval harnesses: what ships in-repo under
`projects/shinrai/factory/eval/`, what is staged on the workstation under
`/mnt/e/ai/datasets/factory/`, and how each set is generated or sourced. Harnesses:
[evaluation/benchmarks](benchmarks.md); scoring: [evaluation/metrics](metrics.md).

```mermaid
graph TD
    subgraph repo [in-repo · projects/shinrai/factory]
        HS[eval/corpus/handwritten-sketch<br/>14 PNGs + golden IR + manifest]
        FX[eval/fixtures — 5 IR JSONs]
        SCH[eval/golden-geometry.schema.json<br/>docs/sketchir-v1.schema.json]
        RS[datasets/rag-seed-jobs.json]
    end
    subgraph ws [WS · /mnt/e/ai/datasets/factory]
        AT[ai-test-data — 69 customer PDFs<br/>easy 30 · standard 26 · complex 12 · guide 1]
        TR[trocr-engineering — 2000 Zenodo crops]
        SY[generated synth corpora]
    end
    GEN[gen_synth_corpus · gen_eng_corpus<br/>sketch_synth · gen_robustness] --> SY
    HS --> B[benchmarks]
    FX --> B
    AT --> B
    TR --> B
    SY --> B
```

## In-repo corpora

### `eval/corpus/handwritten-sketch` {#handwritten-sketch}

The 14-drawing synthetic, verifiable core corpus, generated from SketchIR fixtures with
handwritten-style dimension callouts (φ, mm, `t=`, 厚=). Layout per sample:

| File | Content |
|---|---|
| `images/<id>.png` | Raster sketch |
| `ir/<id>.json` | Ground-truth SketchIR |
| `manifest.json` | Expected dimensions + OpenSCAD needles (+ OCR hint labels) |

This corpus double-duties as the **demo sample set**: `api/samples.py` loads it (via
`FACTORY_SAMPLES_DIR`, which `api/Dockerfile` pins to the baked-in copy) and the API serves it
through `GET /samples`; the Core BE proxies that as `GET /agent/factory/samples`
(`BE/src/routes/factory.ts` mounted at `/agent`).

### `eval/fixtures`

**5 SketchIR JSON fixtures** with `_expected` dimension blocks — the fast `run_eval.py` parse+emit
gate.

### Golden schemas

| Schema | Path | Validates |
|---|---|---|
| SketchIR v1 | `projects/shinrai/factory/docs/sketchir-v1.schema.json` | The canonical IR (see [architecture/factory](../architecture/factory.md)) |
| Golden geometry | `projects/shinrai/factory/eval/golden-geometry.schema.json` | Golden IR files used by the benchmark corpora |

### `datasets/rag-seed-jobs.json`

RAG seed jobs for the quote-match retrieval lane (`FACTORY_RAG`, reference-only) — see
[services/gbrain](../services/gbrain.md).

## `ai-test-data` — the 69-sample customer corpus

Real Japanese manufacturing PDFs (Shinrai-Factory AIテストデータ), staged to
`/mnt/e/ai/datasets/factory/ai-test-data` with a manifest built by
`eval/build_ai_test_manifest.py`:

| Tier | Dir | Count | Content |
|---|---|---|---|
| easy | `easy/` | 30 | 簡単 — quote-request forms with embedded drawings |
| standard | `standard/` | 26 | 普通 — fax/order hand-sketches |
| complex | `complex/` | 12 | 複雑 — multi-view technical drawings |
| guide | `guide/` | 1 | 図面をもとにした入力例.pdf (input format reference) |

```bash
python3 projects/shinrai/factory/eval/build_ai_test_manifest.py \
  ~/Documents/shristyverse/projects/Shinrai-Factory/AIテストデータ \
  -o /mnt/e/ai/datasets/factory/ai-test-data --copy

# eval (WS — requires genius + ingest up)
cd projects/shinrai/factory/kernel
uv run python ../eval/run_ai_test_eval.py \
  --dataset /mnt/e/ai/datasets/factory/ai-test-data \
  --gate hybrid --tier easy --limit 5
```

!!! note "No golden SketchIR here"
    The customer corpus has no ground-truth IR — `run_ai_test_eval.py` reports per-tier
    `ready` / `needs_clarify` / `verify_failed` with deterministic verify scores, mirroring the
    real engineer workflow (OCR context → vision → verify → OpenSCAD).

## Synthetic generators

All under `projects/shinrai/factory/eval/`; adding eval coverage = drop a golden IR JSON + PNG
into a corpus dir.

| Generator | Produces |
|---|---|
| `sketch_synth.py` | Handwritten-style dimensioned sketch PNGs from SketchIR fixtures (+ `manifest.json` OCR hints) — builds `handwritten-sketch`; the shared renderer for the generators below |
| `gen_synth_corpus.py` | A **larger** parametric corpus (plate, plate+holes, disk, wide plate, thick block families) — 14 drawings is too small to trust a percentage |
| `gen_eng_corpus.py` | Drawings annotated with MATERIAL + TOLERANCE + a HANDWRITTEN instruction, with recorded `eng` ground truth for the engineering-metrics eval |
| `gen_robustness.py` | Per-degradation variants (`clean/blur/rotate/lowres/noise/occlusion`) with unchanged golden IR — measures degradation by type |

!!! danger "FIXED 2026-07-17 — the corpus used to render 8px text, and it invalidated §1–§19"
    `_load_font()` probed three hardcoded font paths (DejaVu, macOS Arial, Liberation) — **all
    Linux/macOS**. On Windows none resolved, so it fell back to `ImageFont.load_default()`, **which
    ignores the `size` argument** and renders PIL's ~8 px bitmap default. Every drawing carried
    **8 px text instead of the requested 22 px**, and the same seed produced a **different corpus per
    operating system**.

    **This was the single most expensive defect in the project's history.** It made OCR look like the
    bottleneck for three report sections. Measured on the same 24 drawings through the live OCR
    server:

    | | 8 px corpus | **16 px (fixed)** |
    |---|---|---|
    | verbatim number recall | 53 % | **97 %** |
    | values carrying a decimal | 33 % | **100 %** |

    Combined with the [metric fix](metrics.md#dims-double-counting) — **and no pipeline change at
    all** — `geometry_ok` went **38.9 % → 86.1 %**. See `docs/factory_eval_results.md` §20.

    **Fixed at the source:** `_load_font` now always uses PIL's bundled scalable font
    (`ImageFont.load_default(size)`), which honours the size, needs no system font, and is identical
    on every platform — and **raises** rather than silently rendering at the wrong scale. Adding a
    Windows path would have left the same trap for the next platform.

    ⚠ **Any corpus generated before 2026-07-17 is invalid — regenerate it.** Numbers measured on it
    (§1–§19) are not comparable to anything after.

!!! note "Canvas is 960×720 — smaller than any real drawing"
    `sketch_synth.CANVAS` is hardcoded `(960, 720)`; a real A4 at 300 dpi is 2480×3508. With the font
    fixed this is no longer an OCR problem (97 % recall at 960×720), but it does mean the corpus
    stresses *scale and consistency*, not real-world resolution. The OCR upscale floor that was built
    for it was rejected by A/B and ships off — see [services/ocr](../services/ocr.md).

## `trocr-engineering` — external OCR stressor

[Zenodo 10.5281/zenodo.17954161](https://doi.org/10.5281/zenodo.17954161) (CC-BY-4.0): 2,000
engineering dimension OCR crops (rotated/noisy). Used to verify the ingest OCR lane reads
dimension strings — not full geometry sketches.

!!! warning "Known gap — real-crop recall ~14 %"
    Measured Paddle recall on the real rotated crops is ~14 % (7/50 on the default val slice).
    The `run_sketch_eval.py` gate is therefore set low on purpose: `FACTORY_TROCR_MIN_PASS`
    defaults to **0.10** (10 %). This is a tracked quality gap, not an accepted end state.

## WS staging

Dataset home on the workstation: **`/mnt/e/ai/datasets/factory/`** (see
`projects/shinrai/factory/datasets/README.md`).

```bash
bash ops/ws-factory-datasets-fetch.sh    # stage datasets on WS
bash ops/ws-factory-sketch-verify.sh     # run all gates
```

Optional/manual: CADSketchNet Dataset-B (801 hand-drawn mechanical sketches, no dimension
labels) — vision-topology smoke only, not wired into automated dimension verification.

## Related

- [evaluation/benchmarks](benchmarks.md) — the harnesses that consume these corpora
- [evaluation/metrics](metrics.md) — how predictions against the goldens are scored
- [services/factory](../services/factory.md) — `FACTORY_SAMPLES_DIR` and the `/samples` lane
- [services/ingest](../services/ingest.md) — the OCR sidecar these sets exercise
