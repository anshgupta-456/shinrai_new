# The STL gate on the box, at 93245f10 — 3/13, and the two fixtures it was aimed at did not move

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-09** · Box: `saveenas@192.168.30.206` (`iiitd-X299-UD4-Pro`)
Corpus: the 13 customer pairs in `cad_drawings/stl/`, truth from `eval/corpus/drawing_truth.json`
Records: `docs/factory/phase0-2026-09-09/` (both runs, log + report JSON)

---

## 0. BLUF

The box was moved from a **2026-09-06 snapshot (`a1dddde8`)** to **`93245f10`** — a full-tree sync,
image rebuild and container recreate — and the gate re-run over all 13 pairs.

**3/13 match at tol 2%, up from 2/13.** `NO-CAD` fell 5 → 3. That is a real improvement, but
**not the one the deploy was aimed at**: `easy_drawing_1` and `normaldrawing_1`, the two fixtures
`93245f10` names in its own commit message, are **unchanged — still `NO-CAD`**. The gain came from
`3d_1` and `3d_3_2`, which neither of that commit's two fixes touches.

**Do not attribute the gain to `93245f10`.** The box jumped many commits (Sep 6 → Sep 9), so the
+1 is attributable to that whole range, not to the doc-lane or degenerate-arc fix. Isolating it
needs a run pinned to `f31fa101~1` on the same box, which has not been done.

## 1. Before and after

| Fixture | 2026-09-07 (`a1dddde8`) | 2026-09-09 (`93245f10`) | |
|---|---|---|---|
| `3d_1.png` | NO-CAD | **PASS** | ▲ gained |
| `3d_3_2.png` | NO-CAD | **FAIL** (12.0 vs 49.0 mm) | ▲ emits a solid now, still wrong |
| `3d_2.png` | FAIL | FAIL | — |
| `3d_3_1.png` | FAIL | FAIL | — |
| `3d_3_3.png` | FAIL | FAIL | — |
| `3d_4.png` | PASS | PASS | — |
| `3d_4_1.png` | FAIL | FAIL | — |
| `3d_5.png` | FAIL | FAIL | — |
| `complex_drawing_1.pdf` | PASS | PASS | — |
| `complex_drawing_2.pdf` | FAIL | FAIL | — |
| **`easy_drawing_1.pdf`** | **NO-CAD** | **NO-CAD** | **✗ target, unmoved** |
| **`normaldrawing_1.pdf`** | **NO-CAD** | **NO-CAD** | **✗ target, unmoved** |
| `normaldrawing_2.pdf` | NO-CAD | NO-CAD | — |

| | PASS | FAIL | NO-CAD |
|---|---|---|---|
| 2026-09-07 | 2 | 6 | 5 |
| 2026-09-09 | **3** | 7 | **3** |

## 2. The two targets, in detail

**`easy_drawing_1.pdf` — 5.0 s, `['source_pages_unread', 'no_entities']`.** Byte-identical clarify
set to the baseline. `93245f10` pins `ocr_path` to the chosen page so `_enrich_doc_lane` cannot
re-widen a multi-part split; the commit cites this fixture returning `(no rect)` with
`multi_part_drawing`. **The gate never reproduces that failure mode** — it fails earlier, at
`source_pages_unread`, with no entities read at all. The fix addresses a state this drawing does
not reach on this box, so it could not have helped here. Note the run is 5.0 s: nothing is being
read. Unlimited-OCR is disabled on this box (`FACTORY_UNLIMITED_OCR_URL=http://127.0.0.1:1`), so
the PDF page lane is `FACTORY_DIRECT_OCR_URL` alone — that is the first thing to check, not the
merge logic.

**`normaldrawing_1.pdf` — 61.2 s, `['hole_position', 'gauge_unread', 'synthetic_dimension',
'dimension_mismatch', 'emit_failed', 'manufacturing_emit_failed']`.** Unlike the other two
`NO-CAD`s (5 s each), this one does a minute of real work and then fails at emit. Versus the
baseline the set is the same plus **`gauge_unread`** — so behaviour did change, just not far
enough to produce a solid. The degenerate-arc check moved ahead of the vision-ok gate as intended
(verified present in the image at `vision/factory_pipeline.py:1824`); it is reached and still does
not rescue this sheet, because the failure is `emit_failed`, downstream of the outline decision.

## 3. What ran

Deploy verified before the run, not assumed:

- Source synced to `93245f10`; `factory_pipeline.py`, `extract_sketch.py`, `degenerate_arc.py`,
  `cad_j_repair.py` all hash-match HEAD. Six kernel modules the old snapshot lacked
  (`degenerate_arc`, `arc_relief`, `dimension_chain`, `multi_body`, `page_catalog`, `stock_gauge`)
  are present — without them the container would not have imported.
- `td-api` rebuilt to `sha256:83e427a1`, recreated, healthy in 9 s, both fixes confirmed **inside
  the image**.
- Env confirmed identical to the previous container *before* recreating: vision on native
  `:8009`, `spark_url=""`, UOCR off. A default-substituted Spark URL would have made
  `ensure_factory_vlm_ready` refuse every call.
- Backup of the pre-sync tree: `~/temp_data/factory_src_backup_20260909-082607.tgz`.

Total wall clock ~7 min for 13 pairs; no pair hit the 1500 s timeout.

## 4. Next

1. **Isolate the +1.** Re-run pinned at `f31fa101~1` on this box; without it, "3/13" says nothing
   about which change earned it.
2. **`easy_drawing_1` / `normaldrawing_2` both die in 5 s at `source_pages_unread`.** Same clarify
   pair, same timing — one cause, upstream of geometry. Check the direct-OCR PDF path with UOCR
   disabled before touching the merge or the doc lane.
3. **`normaldrawing_1` is an emit failure, not a read failure.** It reads for a minute. The lever
   is `emit_failed` / `manufacturing_emit_failed`, and `gauge_unread` is new since the baseline.
4. The seven `FAIL`s are dominated by **thickness**: 3.2 vs 45.5, 9.0 vs 49.0, 2.0 vs 15.0, 17.0
   vs 70.0. Extent is often close while depth is far off — a stock/gauge problem, consistent with
   `gauge_unread` appearing above.

**NOTE:** bbox + volume agreement screens; it does not prove identity. And per
`drawing_truth.json`, several customer STLs are assemblies or other parts, so a pair matching is
not by itself proof the drawn part was built.

---

## 5. Correction, same day — the 3/13 above was measured with the OCR lane DEAD

Chasing `easy_drawing_1` down §4's item 2 found the cause, and it invalidates the reading of §1.

**The OCR service at `:8829` returned HTTP 500 on every request.** PaddleOCR's import chain calls
`import setuptools` (`paddle/utils/cpp_extension`), paddlepaddle does not declare it, and a
`uv venv` does not ship it — so `from paddleocr import PaddleOCR` raised
`ModuleNotFoundError: No module named 'setuptools'`. The Dockerfile never noticed because
`python:3.12-slim` ships setuptools by accident; only the host-run server on this box is affected.

**`/health` returned `{"status":"healthy"}` the entire time**, because the paddleocr import is
deferred to first use. Every readiness check in this document, and in `start_ocr_ingest.sh`, passed
against a lane that could not read a single character. That is the reusable lesson: a health check
that does not exercise the engine is not a health check.

So **every number in §1 was produced with zero OCR** — geometry from CV and the VLM alone. It also
explains §4 item 4: thickness and gauge are read from *text*, which is exactly what was missing,
and why `gauge_unread` appeared.

Fixed by adding `setuptools==84.0.0` to `projects/shinrai/ingest/ocr-server/requirements.txt`.
Measured immediately after, on the same rendered page that had returned 500:
**71 items / 376 chars in 8 s**, correct JA — 部品見積依頼書, 自動弁用ー特殊フランジ板, 材質, 数量 1枚.

**What it changes for `easy_drawing_1`** (single-pair re-run, `gate_one_easy1`):

| | OCR dead | OCR working |
|---|---|---|
| wall clock | 5.0 s | **50.1 s** |
| `drawing_understanding` | blocked, confidence **0.0** | **pass, confidence 1.0** — both pages read |
| reached | nothing | mechanical_understanding, feature_recognition, base_feature, dimension_assignment (IR v2), VLM extraction |
| verdict | `needs_clarify` — `source_pages_unread`, `no_entities` | `failed` — **crash**, clarify empty |

It is still `NO-CAD`, but for an entirely different and much later reason:

```
factory_kernel.paths.PathGeometryError: arc radius 5.0 cannot span a chord of 40.0000
  paths.py:57 arc_centre ← arc_points ← path_points ← resolve.py:642
  ← tolerance.py:58 build_tolerance_report ← verify.py:472 ← factory_pipeline.py:262
```

An impossible arc escapes `verify` as an unhandled exception and kills the job — note `clarify: []`,
so the operator is told nothing. This is the inverse of `degenerate_arc.py`, which handles a radius
forced too *large*; nothing handles one too *small*. Two things follow, and they are separable:
`verify` should not be able to crash a job (an impossible arc is a clarify, not a traceback), and
the R5-against-a-40 mm-chord pairing is itself a misread worth tracing.

**§1 is superseded as a measure of the pipeline.** The gate must be re-run with the OCR lane alive
before any number here is quoted; treat 3/13 as the floor with text reading disabled, not as the
current score.
