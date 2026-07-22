---
title: FACTORY known issues
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY known issues

**Living document.** Add issues as they are found; move to `RESOLVED` with the run or
commit that proved it, rather than deleting. Severity: `S1` blocks release · `S2`
blocks a workstream · `S3` degrades quality · `S4` cosmetic/annoyance.

Last updated: 2026-07-20 (from the [68-drawing run](../evaluation/ai-test-run.md)).

## Open

| ID | Sev | Area | Issue | Evidence | Tracked by |
|----|-----|------|-------|----------|-----------|
| K-001 | S1 | Geometry | **No pixel→geometry lane.** Entities derive only from OCR regex or VLM JSON. `circles.py` HoughCircles is never imported by `engineering_parser/__init__.py`; `detect_lines` segments never become entities | Empty OCR → zero entities in **28/28** samples | F-010, F-011 |
| K-002 | S1 | Eval | **Harness parses pre-pipeline payload**, reads `chunk["content"]` only, and clobbers pipeline doc-context at `run_ai_test_eval.py:342` | `document_context` 0/68 while `sheet_thickness_mm` correct on same samples | F-001 |
| K-003 | S1 | Eval | **No golden geometry for real drawings.** Gate measures quote-ready rate, not correctness | `ai_test_manifest.py:10-14` yields `golden=None` | F-014 |
| K-004 | S2 | Eval | `geometry_honesty` **duplicated** rather than imported — the release-blocking scorer exists in two copies | `metrics/geometry_honesty.py:23-94` vs `run_ai_test_eval.py:182-258` | F-002 |
| K-005 | S2 | Eval | `require_total: 69` vs 68-drawing corpus → gate hard-blocks on coverage | `config/factory-release.yaml:24` | F-003 |
| K-006 | S2 | Doc lane | **Multi-page documents yield no text** (92 % empty OCR) on `qwen9b` lane. *Confounded — production uses `pixelrag`* | 25 multi-page samples | F-005 / E-1 |
| K-007 | S2 | Eval | **No regression tracking.** No baseline, no run-diff; `experiments/` gitignored | No `baseline\|regression\|history` in package | F-004 |
| K-008 | S3 | Metrics | Holes scored as **bag of diameters, no position term**; no profile IoU/Hausdorff anywhere | `bench_metrics.py:152` | F-020 |
| K-009 | S3 | Kernel | `document_context` misses `SUS2B`/bare `SUS`, JA counters (`×2枚`), and breaks on markdown decoration. **Thickness is fine** | Patterns run against real strings | F-021 |
| ~~K-010~~ | S3 | Kernel | ~~`hole_normalize.py` returns **all** holes as off-plate when no primary rect exists~~ **Resolved 2026-07-22**: disk parts check containment against the primary circle; no profile at all → count 0 (missing geometry already raises `no_entities`, it must not double as a phantom placement error). 4 tests added, kernel suite 127 pass | 13 samples (pre-fix) | — |
| K-011 | S3 | Eval | **No statistical treatment.** `facet_accuracy_floor: 0.60` applied at n=14 where 95 % CI ≈ ±0.25 | `default.yaml:232` | F-025 |
| K-012 | S3 | Corpora | **No genuine handwriting** in any ground-truth corpus; `handwritten-sketch` is printed-text renders | `sketch_synth.py:23-27` | F-031 |
| K-013 | S3 | Emit | AP242 falls back to AP214 (0/14) | `factory_eval_results.md:177-196` | F-034 |
| K-014 | S3 | Corpora | No golden fields for **PCD/hole-pattern or bend angle**; formed families unscoreable despite P5.4 shipping | `golden-geometry.schema.json` | F-013 |
| K-015 | S4 | Ops | `no_entities` is appended **on top of** the real reason, masking root cause | `ir.py:340-347` + stub emitters | — |
| K-016 | S4 | Ops | `bench-v2` wrapper usage string omits `images`, `scale`, `compare` modes | `ws-factory-bench-v2.sh:94` | — |
| K-017 | S3 | Eval | Robustness generator exists but **has never been run** | `factory_benchmark_framework.md:112` | F-032 |
| K-018 | S3 | RAG | Factory RAG grounding **unproven** | `factory_eval_results.md` | — |
| K-019 | **S2** | Kernel | **Single dimensions do not parse.** `幅 600` alone yields zero linears; only *paired* forms (`幅 600 高さ 400`, `600 x 400`) are captured. This now blocks the CV lane specifically: CV needs only ONE reference (it measures the aspect from pixels), so a single readable dimension should be enough to build a part — but the parser never surfaces one | `build_constraint_graph('SPHC 3.2t\n幅 600')` → `linears=[]`, `thickness=3.2` | F-021 |
| K-022 | **S1** | Vision | **The CV detector barely fires on the deployment distribution.** Measured on the 68-drawing customer corpus: only **9 of 66** final IRs carry `cv_circle_count` at all, of which eight are `0` and one is `1` — **1 circle total across the corpus**. Direct detector runs on 41 rendered pages found circles on **6 pages (15 circles)**. Its 92 % recall was measured on ParaCAD (clean born-digital CAD line-art); this corpus is scanned handwritten fax memos. `ACCUMULATOR_THRESHOLD=150` is the knee **for the wrong distribution**. **Consumer work is worthless until this is fixed** | 9/66 IRs; 6/41 pages; cf. K-020 | P0-1 / E-10 |
| K-023 | S2 | Vision | **`cv_circles` has zero readers anywhere in the tree.** Written by `_stamp_cv_circles`, carried onto the IR by `merge.py:583-584`, persisted — and never consulted. Only the scalar `cv_circle_count` is read (`verify.py:224-235`). Full hole topology is dead data on every IR | Tree-wide grep | P2-2 |
| K-024 | S2 | Kernel | **Five independent position-fabrication sites with no shared source or policy**: `cad_j_repair.py:117-138` (synthetic evenly-spaced row), `hole_normalize.py:32-44` (midline redistribution), `cad_j_planner.py:120` (`position_rule: edge_offset_or_midline`), `extract_sketch.py:353` (centre-of-rect) and `:380-416` (even midline row + operator clarify). Each guesses because no positional source exists | Code survey | P2-2 |
| K-025 | S3 | Vision | **Hough sweep cost.** A threshold sweep over 20 real pages exceeded **10 minutes** and was killed; cost rises sharply as the accumulator falls. Latency must be a first-class constraint when selecting a detector setting | Measured 2026-07-20 | E-10 |
| K-026 | S2 | Vision | **cv2.imread silently fails on Windows paths containing CJK characters.** Every rendered page under a sample dir with a Japanese filename logs `cv::findDecoder imread_ … can't open/read file` and the CV/engineering-parser lane sees no pixels for that sample. Affects most of the customer corpus on the Windows dev box (filenames carry 会社/kanji). Both X-006 arms equally affected → comparison valid, but absolute CV-lane numbers on Windows are floor values. Fix: read via `np.fromfile` + `cv2.imdecode` | 2026-07-22 Qwen arm log, dozens of warnings | — |
| K-021 | **S1** | Vision | **Pipeline A output is discarded unless it skips the VLM.** `_finalize_pipeline_a` returns `None` when `pa.skipped_vlm` is false (`factory_pipeline.py:378`), and the pipeline then falls through to the VLM whose IR replaces Pipeline A's entirely. A deterministic result that is *correct but not confident enough to bypass the model* is computed and thrown away. This silently nullifies the CV geometry lane: capping CV confidence at 0.45 (so it can never bypass verification — a deliberate safety property) guarantees `skipped_vlm=False`, so the lane fires, produces an outline, and its output is discarded. Measured: 5/6 fire when `run_pipeline_a` is called directly, **0/68 survive to the final IR** through the full pipeline | Direct call fires 5/6; corpus run reports `pipeline_a_cv_fallback=0` on all 68 | F-010 injection step |
| K-020 | S3 | Vision | **Small-hole recall unvalidated.** Hough `ACCUMULATOR_THRESHOLD=150` (measured for 92 % recall on real ParaCAD) finds **zero** circles on thin-line synthetic renders at any radius. Real vs synthetic ink weight differs enough that the threshold cannot be tuned on synthetic fixtures | Radius sweep 28→150 px, all 0 at acc=150; 2/2 at acc=40 | F-020 |

## Resolved

| ID | Area | Issue | Resolved by |
|----|------|-------|-------------|
| K-027 | Vision | `_normalize_vision_ir` did not rescue holes emitted as `circle` entities; `extrude.height: 0` fail-closed the whole IR. Measured cost on Gemma-3 (X-006): hole recall 0.10 vs 0.94 rescued; 17/116 IRs lost | **Resolved 2026-07-22**: circle→hole promotion (positioned circles inside the plate, guarded against op-profiles/duplicates/disks) + height≤0 dropped at the normalizer AND scrubbed to `material_thickness` clarify at the schema boundary. Re-scoring saved X-006 predictions: **Qwen unchanged on every metric; Gemma holes F1 0.17→0.95 (large), macro-F1 0.48→0.84**. Tests: vision 89 pass, kernel 123 pass (1 pre-existing env failure: cadquery absent from eval venv) |
| K-R01 | Ops | llama.cpp silently ran **CPU-only** (2.3 tok/s) while holding a GPU allocation — `libggml-cuda.so` is `dlopen`'d so `ldd llama-server` showed no missing deps | Extract CUDA runtime from the image onto `LD_LIBRARY_PATH`; verify with `ldd libggml-cuda.so`. 2.3 → **175 tok/s**. See [run notes](../evaluation/ai-test-run.md) |
| K-R02 | Corpora | macOS **NFD** filenames made `build_ai_test_manifest.py` silently find zero tiers | NFC-normalise + stage into ASCII tier dirs |
| K-R03 | Corpora | Byte-identical duplicate PDF would have double-counted in the complex tier | Removed; manifest rebuilt to 68 + guide |
| K-R04 | Eval | Report generator deduped on sample ID, dropping the two genuine same-name-different-tier drawings (66/68) | Key on `(tier, id)` in `render_run_report.py` |
