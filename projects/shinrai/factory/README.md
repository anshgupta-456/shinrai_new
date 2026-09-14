# FACTORY — drawing → SketchIR → CAD (SHINRAI product SKU)

Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**

**FACTORY** is the third SHINRAI product (`/factory/*`), alongside Corporate and Education.
It turns engineering drawings — vector PDFs, scans, hand sketches — into a validated
**SketchIR** and emits deterministic CAD from it: STEP AP242 (CadQuery), DXF, OpenSCAD, plus
a server-rendered preview.

**What actually runs:** [`docs/factory/FACTORY-END-TO-END-PIPELINE.md`](../../../docs/factory/FACTORY-END-TO-END-PIPELINE.md) (18 steps, 2026-09-14).  
**Every file:** [`docs/factory/FACTORY-CAD-WORKING-TREE.md`](../../../docs/factory/FACTORY-CAD-WORKING-TREE.md).  
Architecture plan of record: `docs/factory/CAD-ARCHITECTURE-PLAN-2026-09-05.md`. Measured evidence: `docs/factory/STL-RESCORE-2026-09-04.md`.  
`docs/factory/PIPELINE.md` is the **2026-07-18** write-up and is not the live map.

## Trust model (evidence-first, kernel-owned)

| Layer | Owns | Where |
|---|---|---|
| **Ink** — vector PDF segments; on raster the thick-line part face, dimension lines, drawn holes | the outline polygon, measured spans, mm/px, hole positions | `vision/vector_pdf.py` · `vision/engineering_parser/ink_faces.py`, `ink_dimensions.py` · `kernel/factory_kernel/ink_holes.py` |
| **Text** — ingest OCR (PaddleOCR-jpn) with bbox, rotated orientations, optional full-resolution re-read | printed numbers: φ, R, `t=`, `n-φD`, `W×H` | `vision/engineering_parser/` · `vision/callout_reread.py` |
| **Model** — Qwen3.5-9B under a JSON-schema grammar (per-view crops and the EUD 4-pass optional) | topology proposals only: rects, paths, holes, add/cut intent | `vision/extract_sketch*.py` · `vision/sketchir_grammar.py` · `vision/view_crops.py` |
| **Graph + kernel** — `dimension_binding` · `constraint_graph` · `feature_cap` · `hole_pattern` · `perimeter_holes` · `merge` · `resolve` | numbers bound to positions, ranked evidence, the exact geometry (per-profile `t=`) | `kernel/factory_kernel/` |
| **Verify + emit** — verify · re-projection (silhouette IoU, advisory) · CadQuery/STEP · DXF · OpenSCAD | parity, closure, manufacturing truth | `kernel/factory_kernel/` · `vision/reprojection_masks.py` |

Deterministic extractors own coordinates; OCR owns printed numbers; the model proposes
structure and never draws a bbox; anything missing or conflicting becomes a clarify and the
kernel fails closed. Readiness (`draft` / `review_required` / `quote_ready`) is server-derived.
Every attempt and decision is recorded per job (`vision/extraction_record.py`, `metadata.*`),
so a default only flips on a measurement.

Evidence ranks in `resolve`: operator 6 › OCR callout = VLM = ink span 5 › positioned OCR =
CV 4 › constraint graph 3 › unstamped label 2 › extent guess 1.

## SHINRAI integration

- **FE:** `/factory/sketch` in the product shell (`AppChrome` FACTORY nav)
- **BE:** `POST /agent/factory/jobs` (product header must be `factory`)
- **Sidecar:** `factory:8420` + `factory-render:8421` in `deploy/product/docker-compose.yml`
- **Models:** Qwen3.5-9B VLM (`factory-vlm` alias on Spark, legacy `:8009`); Gemma 26B genius
  (`:8003`) for the designer brief and QA re-verify; PaddleOCR through the ingest sidecar

## Switches

All `FACTORY_*` flags live on the factory service in `deploy/product/docker-compose.yml`; the
full table with defaults is Appendix A of the architecture plan. Per-job overrides for A/B
runs go in the `x-factory-switches` header and are honoured only with
`FACTORY_ALLOW_SWITCH_OVERRIDES=1` (403 otherwise). `FACTORY_PIPELINE_MODE=pipeline_a` is
the default; `fugu_legacy` is the rollback.

## Dev

```bash
# Kernel tests (no GPU, no OpenCV)
cd projects/shinrai/factory/kernel && uv sync && uv run pytest -q

# Vision, API and eval tests (OpenCV lives in the api venv; pytest is overlaid)
cd projects/shinrai/factory && uv run --project api --with pytest python -m pytest -q vision/tests api/tests eval/tests

# IR fixtures → parse + emit
cd projects/shinrai/factory/kernel && uv run python ../eval/run_eval.py

# Regenerate the IR schema after touching kernel/factory_kernel/ir.py
cd projects/shinrai/factory/kernel && uv run python -m factory_kernel.schema_export

# Phase 0 (box-bound): the STL gate under four switch configurations, one report
python projects/shinrai/factory/eval/phase0_ab.py --pairs <drawing+STL pairs> --jobs-dir <FACTORY_DATA_DIR>
```

Laptop gates on 2026-09-05 (historical snapshot): kernel 617 pass / 1, vision 364 / 1, api 10 / 0, eval 42 / 0. Re-run the package pytest commands above for the live count.

Datasets: `/mnt/e/ai/datasets/factory/` — see `datasets/README.md` and `eval/README.md`.

## Layout

| Path | Role |
|------|------|
| `kernel/factory_kernel/` | SketchIR v1/v2, dimension binding, constraint graph, feature cap, patterns, **perimeter holes**, merge, resolve (per-profile thickness), verify, CAD-J, re-projection score, switches, emit (STEP/DXF/SCAD) |
| `vision/` | dispatch, ingest OCR, engineering parser + raster ink lane, vector PDF, VLM lanes (grammar, crops, EUD), pipeline A, part crops, the orchestration seam (`factory_pipeline.py`) |
| `api/` | FastAPI job pipeline `:8420` (per-job switches, part selection, samples) |
| `render/` | OpenSCAD GPL sidecar `:8421` |
| `eval/` | IR fixtures, sketch corpus, the STL gate (`run_stl_gate.py`), Phase-0 A/B (`phase0_ab.py`) |
| `docs/` | `sketchir.schema.json` — generated from `ir.py`, never hand-edited |
