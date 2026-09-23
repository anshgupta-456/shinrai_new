# DRAWING PIPELINE — combined stage ledger

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date opened: **2026-09-17** · Branch: `feat/linear8-pipeline` @ `ffcd0bb1`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §10

This is the **one ledger** every stage dumps into. Later steps append a dated block; they do not open a new report.

Raw logs (gitignored): `.dev-data/drawing_pipeline/combined/stage0/` · `.dev-data/drawing_pipeline/combined/stage1/`

Numbering is the spec of record (0-band + nine pipeline stages + CAD chain 12–19). Linear-8 `LINEAR8-STAGE*` reports stay as source detail for Stages 1–2.

---

## Scoreboard

| Spec # | Work | This ledger | Latest result |
|---|---|---|---|
| **0** | UOCR grounding + overlay | **ran 2026-09-17** | **15 passed** / 3.19 s / exit 0 |
| **0b** | sidecar answers `?grounding=true` | **ran 2026-09-17** | **prove exit 0**, health `grounding: true`, items=1 |
| **0c** | `runtime/` fingerprint · canary · cache · lease · isolate | **ran 2026-09-17** | **10 passed** / 1.02 s / exit 0 |
| **1** | `evidence/models.py` + `provenance.py` | **built 2026-09-17** | ids mint (`ocr_002`); refs resolve; unresolvable drop. Named `evidence.FUNCTIONS` |
| **2 / Stage 1 RENDER** | 200 dpi pages + preprocess | **re-ran 2026-09-17** | linear8 **40 passed** · 0c **10 passed** · corpus **69 / 160 / 0 empty / 69.0 s**. Manifest now has `upright_applied`, `page_numbers`, `image_paths`. Spec names: `page_number` / `image_path` / `page_renderer.py` |
| **3 / Stage 2 READ (dual OCR)** | both engines, same PNG | prior corpus 2026-09-16 | paddle **12 784 / 51 377**; uocr **0 / 0** (pre-sidecar) |
| **3 / 3b / 3c / 4 Stage 2 READ** | named `ocr/*` | **audited + repaired 2026-09-17 12:50** | drawing_pipeline **59 passed** · linear8 **46 passed**. Ladder rungs are pixels (verified on a real page). 6 defects fixed — ladder↔settle seam, absent-rung-as-dissent, literal denominator, lease deadlock (see the audit block). Dual 69 **running now** against live `:9011` |
| 5a–5f | geometry MEASURE | **Stage 3 closed 2026-09-17** | drawing_pipeline geometry pool; `page.measure` 22 keys |
| **6 · 8b / Stage 4 ASSEMBLE** | evidence + Stage 3 wire + §4A.1 | **closed 2026-09-18** | working doc [`DRAWING-PIPELINE-STAGE4-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE4-DOCUMENT-2026-09-18.md). drawing_pipeline **233 passed** / 23.38 s. Role classified from text. Unresolvable links drop. 品番/PART NO union. Fax sender · rotation · DPI seams + `segment_evidence`. Addenda unresolved. Over-split ≠ under-merge. Ledger counters. Real-file Tests 17/18 still a corpus gate. Stages 6–9 ❌ |
| **10** | `pipeline.py` nine-stage funnel | **factory job wired 2026-09-19** | CLI + sidecar `FACTORY_PIPELINE_MODE=drawing_pipeline`. Compose points at `drawing_pipeline/Dockerfile`. `ja_plate_t10` ran: 80×50×10 mm, volume 40000 mm³, STEP/STL/DXF on disk. **574 passed**, 1 skipped. **11** Dual 69 still ❌ |
| **7 / Stage 5 INTERPRET** | Qwen + skills, references only | **closed 2026-09-18 (CPU look)** | Plugin table: `qwen` POSTs only when `FACTORY_INTERPRET_URL` is set; empty URL / HTTP error fall back to `PLUGINS["cpu"]` (named skill functions, no CUDA). Tests 2/4/14/15 run on CPU. GPU `:8009` not taken. **343 passed**, 1 skipped / 18.61 s |
| **8 / Stage 6 REPRESENT** | Engineering IR + relationships | **closed 2026-09-18** | working doc [`DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md). `ir.represent` joins features / dimensions / relationships / constraints. Coords from Stage 4 ids. Tests 5/6/7 mutants + 14/15. **389 passed**, 1 skipped |
| **9 / Stage 7 BUILD** | solve · standards · unfold · feature tree | **closed 2026-09-18** | working doc [`DRAWING-PIPELINE-STAGE7-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE7-DOCUMENT-2026-09-18.md). Tap-drill holes · solved centres · GCS disagreement · 山曲げ/谷曲げ. キリ/リーマ stamp · アルミ→`AL`. `standards: {resolved: []}` |
| **10d** | `cad/cam.py` primary deliverable | **closed 2026-09-18** | Test 19 green: rectangle 306×50 · circle dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10 · obround 17×12 @90 count=3 pitch=143. No solver, no OCCT |
| 12 · 13 · 17 · 18 | standards · sheetmetal · solve · features | **closed in Stage 7** | ISO 2768 / M8 tap 6.75 / K-factor / GCS / fail-soft emitters |
| 14 · 15 / Stage 8 VERIFY | validate · DFM | **OCCT leftover closed 2026-09-19** | working doc [`DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md). BRepCheck + STEP on a kept `shape`; outline bbox; mass from solid volume. CadQuery 2.8.0 · build123d 0.11.1. **541 passed**, 1 skipped |
| 16 | `geometry/views.py` | already gated | MEASURE leftover; `tests/test_geometry_views.py` |
| 19 / Stage 9 DELIVER | `cad/deliver.py` | **leftover closed 2026-09-19** | working doc [`DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md). `cam_records` primary; AP242 `model.step` / nest `document.step`; per-part files; derived drawing; `model.stl` / `preview.png`. **570 passed**, 1 skipped |
| **10b** | golden set, one job per §4A class | **closed 2026-09-19** | working doc [`DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md`](DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md). `tests/goldens/{cad_ink,hand_drawn,bundle,multi_part,annotated}.json`. Status `proposed` |
| **10c** | every registered operator reached | **closed 2026-09-19** | `test_every_registered_operator_is_reached` + every CLASSICAL producer wins once. `cad.dof` from `cad.build` |
| **11** | Dual 69 A/B vs `pipeline_a` | ❌ measurement | not a unit gate. Dual 69 stays stopped |

---

## 2026-09-19 — factory sidecar wired · `ja_plate_t10` shop tree

`FACTORY_PIPELINE_MODE=drawing_pipeline` is the compose/env default. The factory service build is `drawing_pipeline/Dockerfile` (the old `api/Dockerfile` is not in this checkout). CLI: `python -m drawing_pipeline DRAWING --out JOBDIR`. HTTP: `drawing_pipeline.sidecar` (`GET /health`, `POST /jobs`, artifact GETs).

Manual job: `projects/shinrai/factory/drawing_pipeline/jobs/ja_plate_t10`. Outline 80×50×t=10, STEP round-trip volume 40000 mm³, status `proposed`. Live Paddle/UOCR on this laptop were down, so the printed labels were injected as page OCR (cpu INTERPRET, `:8009` not taken). Windows reserved `:8420`; the local sidecar is on `:18420`. Dual 69 stays stopped.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **574 passed**, 1 skipped / 58.75 s / exit 0.

### 2026-09-19 correction — the manual proof did not prove live reading

The `ja_plate_t10` statement above is narrower than it appeared: its OCR rows
were injected and Stage 5 ran on CPU. The former Factory SKU's whole-page Qwen
extractor and `cad_extraction` skill had been removed in `97c28535`; the new
sidecar had no equivalent live vision URL. A real four-page NAM PDF therefore
produced zero dimensions and no solid even though page 1 is a simple 306 × 50
plate.

The first Paddle-connected rerun exposed a second boundary defect:
`pipeline._from_raster` emits page dictionaries, while the reused linear8
Paddle/UOCR parsers require attribute access (`page.page_number`). Successful
engine answers were converted to empty reads after an `AttributeError`, and
the 24-treatment ladder continued fail-soft. This is now a named regression,
not an OCR-quality attribution.

Repair plan:
[`2026-09-19-restore-sku-vision-interpret.md`](../superpowers/plans/2026-09-19-restore-sku-vision-interpret.md).
The old SKU reading checklist is being adapted to Stage 5 references only;
Stages 6–9 remain the current pipeline and model-owned coordinates remain
forbidden.

---

### 2026-09-19 complete-path NAM (`aedb50a0cd41413880fc7996057c3a91`)

Every page completed READ, MEASURE and INTERPRET. Page role no longer
bypasses those stages. Live Paddle was `192.168.30.206:8829` (local `:8829`
is down). OCR recovered `306`, `50`, `16`, `3-M12`, `3-12`. IR has 11
dimensions and one part. Qwen was unreachable at INTERPRET time
(`WinError 10060` ×4), so CPU fallback ran. Dialog pages reused
`outline_1` and the last page hid the sized drawing outline — CAD therefore
built no solid (`no_driving_dimensions` / `no_solid`). DXF was emitted.

Fixes now gated: first-page outline ids win in the provenance index; CPU
`sku_cad_extraction` stamps width/height/thickness roles from Stage 4 sized
outlines; INTERPRET retries a dropped look; pairwise `near`/`inside` stay
out of the Qwen payload.

---

Host: this laptop. Live sidecar: **206** `http://192.168.30.206:9011` (venv uvicorn, not docker — CUDA 12.9 image vs driver 12.0). `:8009` left alone.

### 0 — overlay + parse contract

```
cd projects/shinrai/ingest
uv run pytest tests/test_uocr_grounding.py -v --tb=short
```

Python 3.12.13 · pytest 9.0.3 · **15 passed, 3 warnings, 3.19 s, exit 0**

| Test | Result |
|---|---|
| `test_ref_det_pair_becomes_an_item` | PASSED |
| `test_bare_det_label_then_content` | PASSED |
| `test_malformed_box_contributes_nothing` | PASSED |
| `test_empty_markdown_is_an_empty_set` | PASSED |
| `test_page_index_follows_page_markers` | PASSED |
| `test_norm_999_scales_to_the_page_the_caller_sent` | PASSED |
| `test_quad_polygon_becomes_axis_aligned_bbox` | PASSED |
| `test_clean_markdown_still_strips_tags` | PASSED |
| `test_default_response_has_no_items_key` | PASSED |
| `test_grounding_response_keeps_items_and_clean_markdown` | PASSED |
| `test_overlay_lands_on_known_ink` | PASSED |
| `test_y_flip_does_not_land` | PASSED |
| `test_default_parse_omits_items` | PASSED |
| `test_grounding_query_returns_items` | PASSED |
| `test_health_advertises_grounding` | PASSED |

Warnings: FastAPI `on_event` deprecated; Starlette TestClient/`httpx` deprecation. Not failures.

Log: `.dev-data/drawing_pipeline/combined/stage0/0-pytest.txt`

### 0b — live sidecar

Health first:

```
{"status": "healthy", "model_loaded": true, "grounding": true}
```

Prove:

```
SHINRAI_UNLIMITED_OCR_URL=http://192.168.30.206:9011 python ops/unlimited-ocr-grounding-prove.py
```

```
sidecar: http://192.168.30.206:9011
health: {"status": "healthy", "model_loaded": true, "grounding": true}
ok: default has no items; grounding items=1 model_loaded=True
EXIT=0
```

Wall ~**37 s**. Default `/v1/parse` has **no** `items` key. `?grounding=true` returned **items=1** on the 128×128 prove PNG.

Env (not a live `deploy/product/.env` in this checkout — gitignored):

| File | Value |
|---|---|
| `ops/phase0-box/factory.env` | `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:9011` (never `:1`) |
| `deploy/product/.env.example` | `SHINRAI_UNLIMITED_OCR_URL=http://shinrai-unlimited-ocr:9010` |
| compose healthcheck | `status==healthy` **and** `grounding is True` |

Log: `.dev-data/drawing_pipeline/combined/stage0/0b-prove.txt`

### 0c — runtime spine

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests -v --tb=short
```

Python 3.14.6 · pytest 9.0.3 · **10 passed, 1.02 s, exit 0**

| Test | Result |
|---|---|
| `test_canary_disagreement_marks_suspect` | PASSED |
| `test_matching_canaries_are_not_suspect` | PASSED |
| `test_killed_run_resumes_identically` | PASSED |
| `test_fingerprint_records_a_down_service_as_down_not_omitted` | PASSED |
| `test_cache_key_includes_model_version` | PASSED |
| `test_lease_second_job_waits_never_degrades` | PASSED |
| `test_producer_failure_is_empty_collection_not_a_failed_page` | PASSED |
| `test_same_input_same_output` | PASSED |
| `test_an_unknown_literal_does_not_null_the_ir` | PASSED |
| `test_no_nan_or_infinity_enters_the_ir` | PASSED |

These are the four §10 gates: same input → same output (incl. fresh process), canary disagreement → SUSPECT, unknown literal does not null IR, killed run resumes identically.

Log: `.dev-data/drawing_pipeline/combined/stage0/0c-pytest.txt`

JSON for this 0-band run: `.dev-data/drawing_pipeline/combined/stage0/run-2026-09-17.json`

**0-band verdict:** all three rows green on this run.

---

## Stage 1 RENDER — re-run 2026-09-17

Spec §4.1 + 1b. Implementation: `linear8/render.py` (logic) · `linear8/page_renderer.py` (spec name) · `linear8/preprocess.py` · `linear8/restore.py`. Spec wraps: `drawing_pipeline/page_renderer.py` · `drawing_pipeline/preprocess.py`. Detail report: [`LINEAR8-STAGE1-REPORT-2026-09-16.md`](LINEAR8-STAGE1-REPORT-2026-09-16.md).

```
cd projects/shinrai/factory/linear8
uv run pytest tests -q
uv run python -m linear8 --root ".../cad_drawings" --out ".../.dev-data/linear8/stage1"
```

### Conformance §4.1

| §4.1 field | `PageRaster` | This run |
|---|---|---|
| `page_number` | `page_number` | ✅ spec name (was `index`) |
| `image_path` | `image_path` | ✅ spec name (was `path`) |
| `width_px` · `height_px` · `dpi` | same | ✅ |
| `native_dpi_x` · `native_dpi_y` | same | ✅ |
| `pixel_aspect_source` | same | ✅ |
| `page_rotate` · `upright_applied` | same | ✅ on the 69-file manifest |
| `source_file` | `source_file` | ✅ per page |
| `page_id` (`"page_001"`) | `page_id` | ✅ stored, not derived at each use site |

| Rule | This run |
|---|---|
| Render the PAGE, never the embedded image | ✅ 200 dpi page pixels; 204×98 source stays anisotropic in `native_dpi_*` |
| Canonical upright (`/Rotate`) | ✅ 98 of 160 pages need it; content-level 180° is Stage 2 |
| Vector segments always extracted | ✅ 19 of 160 pages |
| 1b variants: `original`(RGB) · `gray` · `clahe` · `denoised` · `adaptive` · `binary` · `deskewed` · `upscaled_3x` · `dewarped` · `restored_esrgan` · `restored_swinir` | ✅ named; learned restore is additional |
| Learned restore undeployed | ✅ empty ndarray `(0,0)` — §6.1.1, not a gray fallback |

### Closed this pass

1. **Spec identity names.** `PageRaster.page_number` and `PageRaster.image_path`. Manifest writes `page_numbers`, `image_paths`, `upright_applied`.
2. **`page_renderer.py`.** Import wrap of `linear8.render` — no second raster.
3. **Stale 69-file artifacts re-rastered.**

### Gates

| Gate | Result |
|---|---|
| linear8 unit tests | **40 passed** in 1.60 s (`test_render` 6 · `test_corpus` 4 · `test_preprocess` 14 · `test_dual_ocr` 16) |
| drawing_pipeline 0c (must not import linear8) | **10 passed** in 0.75 s |
| Corpus files / pages / empty | **69 / 160 / 0** |
| Vector pages / distinct sha | **19 / 68** |
| Wall | **69.0 s** |
| PNG / `page_01.png` | **160 / 69** |
| Manifest `upright_applied` · `page_numbers` · `image_paths` | **69 / 69** drawings |

`.dev-data/drawing_pipeline/combined/stage1/1-pytest.txt` is an **intermediate** log (23 then 39). The gate that matches this table is **40 passed**. Corpus log: `.dev-data/drawing_pipeline/combined/stage1/corpus-rerun.txt`.

### Scan profile (source image-object matrix)

```
SCAN PROFILE (what the SOURCE held, from the image object matrix)
  pages with an embedded image : 139
  square pixels (within 2%)    : 21  (15%)
  NON-square                   : 118  (85%)  <- a circle was an ELLIPSE in the source
  upright pages (/Rotate == 0) : 62 of 160  (39%)
  native dpi classes:
     204 x 98   dpi     98 pages   71%   ITU-T G3 fax, STANDARD vertical
     204 x 196  dpi     20 pages   14%   ITU-T G3 fax, FINE vertical
     200 x 200  dpi     15 pages   11%   square-pixel scanner
     300 x 300  dpi      2 pages    1%   square-pixel scanner
      72 x 72   dpi      1 pages    1%   square-pixel scanner
     283 x 283  dpi      1 pages    1%   square-pixel scanner
```

Duplicate sha `1913fa7b`: `900-260624-TN-YO-57500001_0001 copy.pdf` == `900-260624-TN-YO-57500001_0001.pdf`. Empty page sets: none.

71 % of pages are **204 × 98 dpi** (ITU-T G3 standard vertical). Another 14 % are G3 fine. Only 11 % came off a square-pixel scanner. Rendering at 200 dpi is ~1:1 horizontally and a 2× vertical upsample — that is why `native_dpi_x/y` is kept.

`stl/` was not walked. Filename-only grouping was not used (L-003): `633-260624-5554-HX-…` and `590-260702-9311-YK-…` appear in two tiers as different files.

### Full printed table (69.0 s run)

```
STAGE 1 RASTER  dpi=200
root: D:\Ansh Gupta\downloads\SHINRAI\cad_drawings
files=69  distinct_sha=68  pages=160  vector_pages=19  empty=0  seconds=69.0

TIER       PAGES  SIZE_PX                      NATIVE_DPI             ROT          SEGS    SEC  SHA8      FILE
standard       1  1695x2339                    204x98                 0               0   0.47  3d972b25  013-260303-4586-HT-90210001_0001.pdf
standard       1  7306x5189                    72x72                  0               0   2.84  4b248e3b  023-260625-3835-NAM-CAD-製作依頼(注番2253-001).pdf
standard       3  3268x2385;3264x2385;3262x2385 204x98;204x98;204x98   270;270;270  0;0;0   1.71  2227466b  029-260629-8570-SK-029_株式会社  インタ－パック_61660001_0001.pdf
standard       2  3425x2385;3400x2385          204x196;204x196        270;270       0;0   1.40  ae1f7f48  143-260302-5738-NGN-HX-87770001_0001.pdf
standard       9  1654x2338;1654x2338;1654x2338;3308x2338;3308x2338;3308x2338;3308x2338;3308x2338;3308x2338 200x200;200x200;200x200;200x200;200x200;200x200;200x200;200x200;200x200 0;0;0;0;0;0;0;0;0 0;0;0;0;0;0;0;0;0   5.24  d8eea49a  192-260302-792-DUY-192-サンエンジニアリング-DUY-RE_ 見積回答.pdf
standard       1  2339x1695                    204x98                 90              0   0.32  bb8f6c11  204-260702-5870-SK-KS-204_株式会社  栄精機製作所_65790001_0001.pdf
standard       1  2333x1695                    204x98                 270             0   0.30  3427d362  233-260519-9688-MH-74630001_0001.pdf
standard       4  1695x2358;1695x2358;1695x2358;2358x1695 204x98;204x98;204x98;204x98 0;0;0;90   0;0;0;0   1.08  b5f7170d  272-260625-4190-NAM-HX-CAD-272_坪井電機工業　株式会社_58340001_0001.pdf
standard       1  2338x1695                    204x196                90              0   0.42  ee5b935d  378-260624-5913-SK-378_日憲興業  株式会社_56480001_0001.pdf
standard       1  2319x1695                    204x98                 270             0   0.32  fd280160  442-260302-3751-NGN-88510001_0001.pdf
standard       1  2323x1695                    204x98                 270             0   0.27  183e0dec  442-260303-3756-BIN-442-90080001_0001.pdf
standard       2  3313x2338;3313x2338          200x200;200x200        0;0           0;0   0.99  42d4adc1  492-260702-742-HX-CAD-RE_ 見積依頼の件.pdf
standard       1  2339x1655                    200x200                0               0   0.35  aeffa574  5113-260702-372-NAM-CAD-【注文連絡No.pdf
standard       2  2358x1695;2358x1695          204x98;204x98          90;90         0;0   0.62  cefbe3b7  590-260106-100-KS-77370001_0001.pdf
standard       3  3325x2385;3325x2385;3325x2385 204x98;204x98;204x98   90;90;90    0;0;0   1.83  31928893  590-260302-8121-SK-55420001_0001.pdf
standard       2  3325x2385;2385x3325          204x98;204x98          90;180        0;0   1.14  a1e789b7  590-260303-8149-HX-89990001_0001.pdf
standard       1  2329x1695                    204x98                 270             0   0.30  f6be70df  590-260629-TN-590_汎高圧工業株式会社_83220001_0001.pdf
standard       1  3325x2385                    204x98                 90              0   0.60  6e7dfdc4  590-260630-DUY-590-汎高圧-FD-CAD-汎高圧工業株式会社_62350001_0001.pdf
standard       2  3325x2385;3325x2385          204x98;204x98          90;90         0;0   1.23  7b926751  590-260702-9311-YK-65670001_0001.pdf
standard       1  2358x1695                    204x98                 90              0   0.33  afcdf6a3  590-260702-9315-SK-590_汎高圧工業株式会社_66110001_0001.pdf
standard      21  2347x1695;2345x1695;2347x1695;2349x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2345x1695;2347x1695;2347x1695;2345x1695;2345x1695;2347x1695 204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98;204x98 270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270;270 0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0   6.07  e1762955  633-260303-5455-NAM-HX-86870001_0001.pdf
standard       3  2345x1695;2345x1695;2345x1695 204x98;204x98;204x98   270;270;270  0;0;0   1.00  5275db7f  633-260702-5561-HX-CAD-633_有限会社　飯田製作所_65490001_0001.pdf
standard       1  1695x2364                    204x196                0               0   0.33  2f60b660  636-260302-4951－NAM-88690001_0001.pdf
standard       1  1695x2358                    204x98                 0               0   0.28  729f55a1  692-260302-8245-NGN-55460001_0001.pdf
standard      15  3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339 0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0;0x0 0;0;0;0;0;0;0;0;0;0;0;0;0;0;0 5410;6135;5210;5360;6158;5233;5416;6143;5229;5413;6131;5209;5413;6134;5208   7.49  41b7f49b  7349-260625-9593-NAM-HX-CAD-Re_ 見積もり依頼.pdf
standard       2  1654x2339;1654x2339          283x283;289x288        90;90         0;0   1.01  83a9de4c  9423-260702-381-NAM--注文お願いいたします。（KDS什器）.pdf
easy           1  1695x2335                    204x196                0               0   0.26  9b07b2e8  054-260302-7031-DUY-DUY-88370001_0001.pdf
easy           1  1695x2331                    204x196                0               0   0.31  4f778edb  054-260625-7320-MH-CAD-054_株式会社エーケーアイメタル_58510001_0001.pdf
easy           1  3329x2385                    204x196                270             0   0.66  09851a45  074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf
easy           4  3325x2385;3325x2385;3325x2385;3325x2385 204x98;0x0;0x0;0x0     270;0;0;0  0;0;0;0   1.54  94de722d  074-260702-7131-NAM-CAD-074_大富精機  株式会社_66870001_0001.pdf
easy           2  3313x2339;3313x2339          300x300;300x300        0;0           0;0   1.24  0b35dc56  097-260710-2233-BIN-097-CAD-■発注書送付_RE_ ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1  3330x2385                    204x196                270             0   0.64  8baefb6f  143-260702-6003-CAD-143_熊谷理機工業　株式会社_66390001_0001.pdf
easy           1  1695x2298                    204x196                0               0   0.27  d1962a80  162-260701-940-BIN-162-CAD-162_株式会社 ゴガミ　八潮支店_65430001_0001.pdf
easy           2  1695x2339;1695x2339          204x98;204x98          0;0           0;0   0.57  ca48cfb7  182-260302-1823-NAM-88280001_0001.pdf
easy           1  2339x1695                    204x98                 270             0   0.34  e5f304cf  225-260702-100-KS-225_株式会社　シマタカ_66230001_0001.pdf
easy           1  2339x1695                    204x98                 270             0   0.32  ffebaffe  233-260402-9654-NGN-64350001_0001.pdf
easy           1  2341x1695                    204x98                 270             0   0.31  d2bcb9ce  233-260409-9671-TN-82730001_0001.pdf
easy           5  2333x1695;2329x1695;2329x1695;2331x1695;2331x1695 204x98;204x98;204x98;204x98;204x98 270;270;270;270;270 0;0;0;0;0   1.35  470b71e5  233-260519-9689-TN-YO-69490001_0001.pdf
easy           2  1695x1145;1695x1137          204x196;204x196        0;0           0;0   0.29  ca998dcd  242-260625-3113-BIN-242-CAD-242_須賀電機  株式会社_58120001_0001.pdf
easy           1  1695x1154                    204x196                0               0   0.15  92630b05  242-260625-3114-MH-CAD-242_須賀電機  株式会社_58530001_0001.pdf
easy           1  2336x1695                    204x196                270             0   0.34  67e9b667  250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf
easy           1  2338x1695                    204x196                90              0   0.31  ea9b26c4  407-260624-1798-HX-CAD-407_（株）パウダリング・ジャパン_57970001_0001.pdf
easy           1  1695x2390                    204x196                0               0   0.33  029a3d8b  409-260702-393-NAM-409_有限会社フュージョン･エム_65630001_0001.pdf
easy           1  1654x2339                    0x0                    0             214   0.20  b21068f0  4117-260702-1322-NGN-CAD-Re_ 見積回答.pdf
easy           1  1695x1443                    204x98                 0               0   0.17  c0046ac6  432-260624-3030-HX-CAD-432_有限会社　藤原製作所_58030001_0001.pdf
easy           1  2319x1695                    204x98                 270             0   0.32  714709cb  442-260624-3902-BIN-442-CAD-442_株式会社 丸共_58090001_0001.pdf
easy           3  1695x2358;1695x2358;1695x2358 204x196;204x196;204x196 180;180;180  0;0;0   0.92  b9908c15  452-260702-100-KS-452_株式会社 メタルマン_65980001_0001.pdf
easy           1  1695x2325                    204x98                 180             0   0.29  3dacbf9f  544-260702-2504-BIN-544-CAD-544_有限会社　磐井技研_66550001_0001.pdf
easy           2  1654x2339;2339x1653          300x299;0x0            0;90       10733;1879   0.79  fc96aa8d  570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf
easy           1  1695x2358                    204x98                 180             0   0.27  1269bb45  590-260625-9253-MH-590_汎高圧工業株式会社_58670001_0001.pdf
easy           1  1695x2315                    204x98                 0               0   0.26  f98de9de  596-260702-3147-BIN-596-CAD-596_bero iron works_65800001_0001.pdf
easy           3  1695x2343;2343x1695;2343x1695 204x98;204x98;204x98   0;270;270   0;0;0   0.87  2a843d07  633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
easy           1  1695x2364                    204x196                0               0   0.28  a6a6dac7  636-260302-4948-NGN-88540001_0001.pdf
easy           1  1695x2339                    204x98                 0               0   0.25  bc07a26a  6536-260302-1876-NGN-89790001_0001.pdf
easy           1  2339x1653                    0x0                    270           634   0.22  5146cb5f  7098-260302-1668-TN-ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1  3282x2385                    204x98                 270             0   0.57  54337186  900-260302-3246-HX-88470001_0001.pdf
complex        1  1695x2347                    204x98                 0               0   0.31  653e8bc0  008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf
complex        3  3328x2369;3328x2369;3328x2369 200x200;200x200;200x200 0;0;0       0;0;0   1.64  0baa4261  029-260623-8555-SK-2586_0001.pdf
complex        3  3258x2385;3258x2385;3254x2385 204x98;204x98;204x98   270;270;270  0;0;0   1.78  a4d6a25e  179-260302-3634-FD-54070001_0001.pdf
complex        1  2337x1695                    204x98                 270             0   0.31  849cb11b  233-260302-9595-HX-87490001_0001.pdf
complex        1  2385x3325                    204x98                 180             0   0.54  0b314787  272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf
complex        1  1695x2390                    204x196                0               0   0.29  85b2142e  409-260702-392-NAM-409_有限会社フュージョン･エム_65650001_0001.pdf
complex        1  2385x3325                    204x98                 180             0   0.57  1812a135  590-260624-9234-HX-MS-590_汎高圧工業株式会社_82400001_0001.pdf
complex        2  3325x2385;3325x2385          204x98;204x98          90;90         0;0   1.28  c765684b  590-260702-9311-YK-65670001_0001.pdf
complex        2  2343x1695;2343x1695          204x98;204x98          270;270       0;0   0.70  07d8d446  633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
complex        2  1695x2341;2343x1695          204x98;204x98          0;270         0;0   0.55  abcce098  633-260702-DUY-CAD-633_有限会社　飯田製作所_66010001_0001.pdf
complex        1  1695x2339                    204x98                 0               0   0.30  ab29976d  669-260302-100-KS-89710001_0001.pdf
complex        7  3280x2385;3278x2385;3292x2385;3278x2385;3284x2385;3294x2385;3288x2385 204x98;204x98;204x98;204x98;204x98;204x98;204x98 270;270;270;270;270;270;270 0;0;0;0;0;0;0   4.02  1913fa7b  900-260624-TN-YO-57500001_0001 copy.pdf
complex        7  3280x2385;3278x2385;3292x2385;3278x2385;3284x2385;3294x2385;3288x2385 204x98;204x98;204x98;204x98;204x98;204x98;204x98 270;270;270;270;270;270;270 0;0;0;0;0;0;0   4.09  1913fa7b  900-260624-TN-YO-57500001_0001.pdf

SCAN PROFILE (what the SOURCE held, from the image object matrix)
  pages with an embedded image : 139
  square pixels (within 2%)    : 21  (15%)
  NON-square                   : 118  (85%)  <- a circle was an ELLIPSE in the source
  upright pages (/Rotate == 0) : 62 of 160  (39%)
  native dpi classes:
     204 x 98   dpi     98 pages   71%   ITU-T G3 fax, STANDARD vertical
     204 x 196  dpi     20 pages   14%   ITU-T G3 fax, FINE vertical
     200 x 200  dpi     15 pages   11%   square-pixel scanner
     300 x 300  dpi      2 pages    1%   square-pixel scanner
      72 x 72   dpi      1 pages    1%   square-pixel scanner
     283 x 283  dpi      1 pages    1%   square-pixel scanner

DUPLICATES (same bytes, different paths):
  D:\Ansh Gupta\downloads\SHINRAI\cad_drawings\複雑-20260905T074356Z-1-001\複雑\900-260624-TN-YO-57500001_0001 copy.pdf == D:\Ansh Gupta\downloads\SHINRAI\cad_drawings\複雑-20260905T074356Z-1-001\複雑\900-260624-TN-YO-57500001_0001.pdf
EMPTY PAGE SETS (unrenderable or missing):
  (none)
```

Machine copy: `.dev-data/linear8/stage1/stage1_report.txt` · `.dev-data/linear8/stage1/stage1_manifest.json`

**Stage 1 verdict:** §4.1 and 1b are complete on this run. Spec field names, `page_renderer.py`, restore variants (empty set without weights), and a fresh 69-file manifest are in. linear8 **40 passed**. Restoration live pixels wait on `FACTORY_ESRGAN_WEIGHTS` / `FACTORY_SWINIR_WEIGHTS` (5b-ii), not Stage 1.

---

## Stage 2 READ — named functions 2026-09-17

Spec §4.2 2a–2e + D5. Dual-OCR HTTP (2a) already lives in `linear8/dual_ocr.py`. The rest of READ is named total functions in `drawing_pipeline/ocr/` so a dump of `FUNCTIONS` is the debug list.

```
cd projects/shinrai/factory/drawing_pipeline
uv sync --extra dev
uv run pytest tests -q
```

Python 3.12.13 · **46 passed** / 1.76 s / exit 0. linear8 still **40 passed**. 0c does not import `paddle` / `unlimited` / `treatments` / linear8 / OpenCV.

| Function | Call | Gate |
|---|---|---|
| `normalize` | `call("normalize", text)` | `Φ12 ± 0.02` ≡ `φ12±0.02` → `φ12 ±0.02`; `面取り` untranslated; `as_text` names every rung |
| `pdftext` / `extract_runs` | `call("pdftext", runs)` · `pdftext.extract_runs(path)` | exact text + exact box, engine=`pdftext`; raster-only PDF → empty set; HELLO text-layer PDF is exact |
| `coords.to_page` / `coords.round_trip` | `call("coords.round_trip", box, origin=…, upscale=…)` | identity within 1 px for ×1..×4; unknown `space` is KeyError |
| `coords.round_trip_rotated` | `call("coords.round_trip_rotated", quad, …)` | rotation inverted on the polygon (±2° / 0°) within 1 px — not the AABB |
| `regions.form` | `call("regions.form", paddle=…, uocr=…, clusters=…)` | three sources; union-find by overlap; missed cluster still a region; `4-`+`φ12` ≡ `4-φ12` |
| `refiner.run_ladder` | `call("refiner.run_ladder", regions, read_page=…, read_sheet=…, variants=…)` | 24 rungs as pixels from Stage 1 `preprocess`; 48 postings; contact sheet is a real image with 16 px white separators; snap does not bisect |
| `refiner.apply` | `call("refiner.apply", "t13_tight_x3", variants=…, box=…, clusters=…)` | page rungs are preprocess variants; region rungs snap-crop × scale × extra; undeployed restore → empty set |
| `consensus.settle` | `call("consensus.settle", readings)` | **Test 3**: agree on t13/t17/t21 → support 3; unresolved → consensus false, support 0, text `""` |
| `paddle` / `uocr` | `ENGINES["paddle"]` → `ocr.paddle:parse_body` | wraps `linear8.dual_ocr.parse_paddle` / `parse_uocr`; **not imported** by `ocr/__init__.py` |

Dispatch: `FUNCTIONS` and `STEPS` / `MAP` are dicts. A typo is KeyError, never a silent skip.

**Not measured:** Dual 69 re-run against live `:9011` (~47 min). That is the remaining Stage 2 *measurement*, not a missing module.

---

## Stage 2 READ (dual OCR half) — recorded 2026-09-16 (not re-run today)

Source: [`LINEAR8-STAGE2-REPORT-2026-09-16.md`](LINEAR8-STAGE2-REPORT-2026-09-16.md)

That run posted the Stage 1 PNGs to Paddle on 206. Unlimited-OCR was still the `:1` kill switch.

| Gate | Record |
|---|---|
| Files / pages | **69 / 160** |
| Paddle answered | **69 / 69** |
| UOCR answered | **0 / 69** |
| Paddle items / chars | **12 784 / 51 377** |
| UOCR items / chars | **0 / 0** |
| Both / one / none | **0 / 69 / 0** |
| Wall | **2815.5 s** (~47 min) |

| Tier | Files | Pages | Paddle n | Paddle chars | UOCR n |
|---|---|---|---|---|---|
| easy | 30 | 45 | 2 694 | 10 837 | 0 |
| standard | 26 | 83 | 6 779 | 28 485 | 0 |
| complex | 13 | 32 | 3 311 | 12 055 | 0 |
| **all** | **69** | **160** | **12 784** | **51 377** | **0** |

**Stale vs this 0b run:** uocr 0/0 is `absent_by_config`. Sidecar is live now. Dual 69-run has **not** been repeated against `:9011`. Artifacts: `.dev-data/linear8/stage2/`

---

---

## Stage 2 READ + 0c runtime — audit and repair 2026-09-17 ~12:50

Six defects, each **proven on the running code before it was touched**, each fixed and pinned by a
test that is **mutation-proved red** against the reverted line. `drawing_pipeline` **59 passed**
(was 46) · `linear8` **46 passed**.

### 1 🔴 `run_ladder` and `settle` did not connect — every region was unresolvable

`run_ladder` emits **48 rows** of `{treatment, engine, text}`. `settle` read only the paired
`{treatment, paddle, uocr}` shape, so the ladder's own output collapsed to 24 rows keyed by
treatment and **every engine text came back empty**. Driving the real producer into the real
consumer, with both engines reading `660` under all 24 rungs:

```
ladder produced 48 readings; row shape = ['engine', 'text', 'treatment']
settle -> text=''  consensus=False  support=0  agreement=0.000  dissenting=24
```

Both halves were green in isolation because each test builds its own shape
(`test_ocr_consensus` hand-builds paired rows; `test_ocr_region_refiner` checks the ladder's).
`_voices` now reads either shape. Pinned: `test_the_ladder_output_can_be_settled`.

### 2 🔴 A rung that never ran was recorded as a disagreement

ESRGAN and SwinIR are undeployed here, so 4 of the 24 rungs produce nothing. A region on which
**every rung that ran agreed unanimously** reported:

```
text='660' consensus=True support=20 agreement=0.833
dissenting=4 -> ['t7_esrgan','t8_swinir','t21_tight_x3_esrgan','t22_tight_x3_swinir']
a dissent row: {'paddle': '', 'uocr': ''}
```

Four phantom disagreements on **every region in the corpus**, and `agreement` capped at 0.833 so a
unanimous reading could never report as unanimous. §4.2 makes dissent diagnostic — *"a region that
only agrees under the restored variants is telling you the source ink is damaged"* — and that
diagnostic is worthless if an absent rung is spelled like a real disagreement. Three outcomes now,
not two: vote · dissent · `not_run`, with `treatments_run` and `treatments_available` beside them.
This is the same defect class as Stage 2's `items_dropped`: **the instrument could not tell
"nothing was there" from "nothing was looked at"**.

### 3 ⚠ The agreement denominator was a literal

`support / 24` and `treatments_run = 24`, where §4.2 promises *"adding a treatment is additive — a
row in the grid, not a branch"*. A 25th rung yielded `agreement = 1.04`, outside the stated [0,1].
Now `len(TREATMENTS)`, and the fraction is of the rungs that actually spoke.

### 4 🔴 A stale plane lease hung every future run, forever, silently

`PlaneLease.acquire` was `while True` with no timeout. `release` runs only on the happy path and on
`__exit__`, so a SIGKILL, power cut or crashed container strands the lock directory — the very case
`test_killed_run_resumes_identically` contemplates. Measured:

```
stale lock from a KILLED run present: True
next run calls acquire() ... -> exit code 124 (never returned)
```

Fixed to **fail loud, not steal**: ordinary contention waits `FACTORY_LEASE_WAIT_S` (12 s) then
raises a `TimeoutError` naming the holder, the age and the remedy. Only a lock older than
`FACTORY_LEASE_STALE_S` (6 h — longer than any real job) is reclaimed. Reclaiming on a short timer
would be *worse* than hanging: the plane is single-slot, and two jobs on it took the plane down on
2026-09-15 with zero tunnel drops. Pinned by four tests including
`test_a_live_lease_is_never_stolen`; the wait now runs on a thread so a regression **fails** the
suite instead of hanging it, which is how the original defect stayed invisible.

### 5 ✅ The last loop is gone — union-find rewritten

`ocr/regions.py:_root` was the one `while` left in either tree. It is now a lazy walk
(`iter(step, sentinel)`) consumed by `takewhile`, with the root taken from `((index,) + chain)[-1]`
so a node that is already its own root is handled by the same total expression rather than a guard.

**I flagged a cost when I reported this and the flag was wrong** — the naive branch-free rewrite
(`accumulate` over the whole forest) would have been O(n²), but a lazy stream is not:

```
random forests: 4000 trials, mismatches vs the while-loop reference: 0
   (representative AND the written-back parent array both identical)
chain of 20000: root=0 in 0.0108s   compressed? True
   all 20000 finds after compression: 0.0859s      <- linear, not quadratic
```

`islice(..., len(parent) + 1)` is a real bound, not decoration: a chain in a forest of N nodes
cannot exceed N links, so a corrupt parent array now terminates with a wrong answer instead of
spinning. `_join_all` cannot build a cycle — this is the same lesson as the lease, applied before
it costs anything.

### 6 🔴 61% of the corpus could not be preprocessed at all

Surfaced by the Stage 1 `_unreadable` message added this morning — before it, this was an opaque
OpenCV error naming no file.

```
stage1 pages: 69 total | ASCII path 27 | NON-ASCII path 42
file exists on disk : True | bytes: 480143
cv2.imread(str(p))    : None  <-- CANNOT READ
cv2.imdecode(fromfile): ok (2347, 1695, 3)
```

`cv2.imread` hands the path to the C++ runtime as a **narrow (ANSI) string on Windows**, so any
non-ASCII character makes it silently return `None`. **42 of the 69 drawings carry Japanese customer
names in their path** (`008_有限会社 秋山特殊鋼_66140001`), so `linear8.preprocess` could not open
61% of the dataset — and with it every variant, the whole 24-treatment ladder and all of Stage 3's
geometry, for those pages.

It hid because **Stage 1 writes page PNGs through PIL `Image.save`, which handles the wide path
correctly**: the raster of all 69 succeeded, and preprocess then could not read what Stage 1 had just
written. `_original` now reads the bytes (`np.fromfile`) and decodes the buffer (`cv2.imdecode`),
which is the same work with no path in it; an empty buffer is mapped away because `imdecode`
*asserts* rather than returning `None`. Production code contains no other `cv2.imread` or
`cv2.imwrite`. Pinned by `test_a_japanese_path_is_readable`, mutation-proved by restoring `imread`.

### What the §2c diagram shows vs what is wired

The 24 rungs are real pixels — verified on a real Japanese-path page, all distinct, correct shapes
(×2/×3/×4, padded 1.5×, rotations shape-preserving), with only the 4 ESRGAN/SwinIR rungs empty
because no weights are deployed, which is the spec's own treatment of an undeployed model.

**What is NOT wired:** `run_ladder(read_page=…, read_sheet=…)` has no production caller — the only
suppliers in the tree are test lambdas, so **no crop has ever been posted to Paddle or
Unlimited-OCR**. `regions.py` consumes `clusters` as a parameter and no module computes glyph
clusters (Fletcher–Kasturi, §6.6 — that is Stage 3 MEASURE, not started), so "region from ink
clusters" has no cluster source. `pdftext.from_runs` exists with no extractor feeding it. There is
no `pipeline.py`. The components of the §2c picture are built and now correct; the dataflow between
them is not assembled.

### Condition-free rule

`isolate.py`'s ternary (`None if not math.isfinite(v) else v`) is a map. With the union-find gone,
**`drawing_pipeline/` is at 0 control-flow nodes in 1,619 lines**; `linear8/` has 3, all
`if __name__ == "__main__"` entry guards. `test_the_module_has_no_loop_left` asserts it on the
source rather than trusting it.

### Mutation proof

| Reverted line | Test |
|---|---|
| `_voices` reads only the paired shape | `test_the_ladder_output_can_be_settled` — RED |
| absent rung → `_record_dissent` | `test_a_rung_that_never_ran_is_not_a_disagreement` — RED |
| `support / 24` | `test_a_rung_that_never_ran_is_not_a_disagreement` — RED |
| `(True, False)` → `_record_absent` | `test_a_real_disagreement_is_still_a_dissent` — RED |
| `_ACQUIRED[False] = _ok` (silent give-up) | `test_a_held_lease_gives_up_loudly_instead_of_hanging` — RED |
| `_STALE[True]` (always reclaim) | `test_a_live_lease_is_never_stolen` — RED |
| `attempts = 10**12` (the original bug) | `test_a_held_lease_gives_up_loudly_instead_of_hanging` — RED |
| root read from the wrong end of the chain | `test_it_matches_the_loop_it_replaced` — RED |
| path compression dropped | `test_it_matches_the_loop_it_replaced` — RED |
| `islice` cycle bound removed | `test_a_corrupt_cycle_terminates_instead_of_spinning` — RED |
| the `while` loop put back | `test_the_module_has_no_loop_left` — RED |
| `cv2.imread` restored in `_original` | `test_a_japanese_path_is_readable` — RED |

*A first mutation pass reported all of these red while actually failing on an unrecognised
`--timeout` flag — `pytest-timeout` is not installed in this venv. The table above is the re-run
without it.*


---

## Stage 2c — the ladder's cost, measured 2026-09-17 evening

**The ladder is correct and is NOT corpus-feasible. The floor is the engine, not the code.**

### What was tried, and what each attempt actually did

| Contact sheet | calls | wall | crops reach the engine at | verdict |
|---|---|---|---|---|
| one row (original) | 48 | **523 s** | 0.05–0.22× — **downscaled** | fast, wrong |
| packed, side ≤ 2880 | 104 | 625 s | 1.00× | correct, 19% slower |
| packed, area ≤ 3.0 Mpx | 198 | 680 s | 1.00× | correct, 30% slower — **reverted** |

Two optimisations in a row made it slower, both from measuring the wrong variable.

### The cost model, finally measured

**1. There is no meaningful fixed per-request cost.** Paddle answers a 100 px image in 0.25 s.
So call count is nearly free and my "fixed overhead" hypothesis was wrong.

**2. The apparent area cliff was an artifact of a blank probe.** At a fixed 1400×1400, with
increasing text:

```
 1 line,    13 chars ->  1.42 s
15 lines,  428 chars ->  7.31 s
30 lines, 1275 chars -> 27.09 s
50 lines, 2721 chars -> 27.24 s   <- identical: a generation cap
```

Unlimited-OCR is a **generative** model and its cost tracks the **text it emits**. A page's text is
fixed, so splitting it across more sheets cannot reduce the work — it only multiplies overhead.
That is exactly what the table above shows: 48 → 104 → 198 calls, 523 → 625 → 680 s.

**3. Neither engine parallelises.** The same request sent N ways:

```
uocr    1 x 27.25 s | 2 -> 54.2 s | 4 -> 108.8 s | 8 -> 180.0 s
paddle  1 x  4.05 s | 2 ->  8.1 s | 4 ->  15.9 s | 8 ->  31.3 s
```

Speedup **1.0× at every level**. Both serialise internally; the only overlap is *between* the two
services. An earlier entry claiming 3.8× overlap was wrong — that figure summed per-call durations,
which include server-side queueing, so it counted waiting as work.

### The floor

Wall time per page = Unlimited-OCR's serialised work = **24 rungs × ~27 s at its generation cap
≈ 650 s**, against 625 s measured. **160 pages ≈ 28 h**, and no client-side change moves it.

### What was kept

The packed layout stays even though it is slower, because it fixes a **correctness** fault: the
single row was 36,723 px long, the server resized it to fit `det_limit_side_len`, and the ×3 rung
delivered a net **0.24× downscale**. The rungs that exist to make a missed callout readable were
making it less readable. Consensus on the test page moved **0 → 3 of 55** across these changes.

### The real options, which are decisions and not code

1. **Fewer UOCR rungs** — Paddle is ~7× cheaper and near-linear; the grid's engine symmetry is what
   costs. This breaks §4.2's uniform 48-reading profile.
2. **A faster or replicated sidecar** — more UOCR instances, or a raised generation cap.
3. **Accept ~28 h** for a one-off corpus pass.


## Empty slots (append here when a stage runs)

### 1 — evidence models + provenance

not run.

### 3c / 4 — regions · consensus

**built 2026-09-17.** `ocr/regions.py` · `region_refiner.py` · `treatments.py` · `consensus.py` · `coords.round_trip_rotated` · `pdftext.extract_runs`. Ladder rungs are pixels (preprocess variants + snapped crops + contact-sheet image). Gates: drawing_pipeline **46 passed**, linear8 **40 passed**. Dual 69 against `:9011` not re-run.

### 5–9 — geometry · evidence package · skills · IR · verify

**Stage 3 MEASURE 5a–5f complete 2026-09-17.** Plan: `docs/superpowers/plans/2026-09-17-stage3-measure.md`.

| Slice | Module | Gate |
|---|---|---|
| 5a | `geometry/fitting.py` Taubin + TLS | sub-pixel recover; residual rises with noise |
| engine | `geometry/engine.py` | two seeds → one circle |
| 5b outline | `geometry/outline.py` | four producers always present |
| 5b holes | `geometry/holes.py` Test 5 | Hough+RANSAC on ink; no `diameter_mm` |
| 5b scale | `geometry/scale.py` Test 16 | `尺度 1:3` → `printed_scale` |
| 5b primitives | `geometry/primitives.py` | line-vs-arc = lower residual |
| 5b-ii | `geometry/learned/` | SAM/M-LSD/symbols/layout/restore/handwriting always present; empty without weights; **model numbers stripped** |
| 5b-iii | `geometry/learned/attention.py` | missing hint re-measured; spurious **not deleted**; `attention_yield` recorded |
| 5c | `geometry/spatial.py` | Shapely `inside` + cKDTree `near`; never `hole_pattern` |
| 5d | `geometry/links.py` | span + skeleton-traced leader; no millimetres |
| 5e | `geometry/annotations.py` | yellow `customer_emphasis`; geometry identity unchanged |
| 5f | `geometry/freehand.py` | gapped outline; blob holes; boxed `×4` quantity; `sheet_style` recorded |
| contrib | `geometry/contrib.py` | missing `ximgproc` → `()`; holes still run |

```
uv run pytest tests/ -q
→ 186 passed / 11.48 s / exit 0
```

**Wired 2026-09-17 (same evening).** `page.measure` is the Stage 3 entry: every producer always runs into one result dict.

| Leftover | What landed |
|---|---|
| one page pool | `geometry/page.py` · `call("page.measure", …)` · **22 keys** always present (`views` · `faces` added) |
| outline argmax | spec producers `vector` / `heavy_ink` / `contour` / `regionprops` (+ learned/attention empty-set); `outline.pick` |
| scale spans | `尺度`/`SCALE 1:N` **and** span+`φ12` → `dimension_binding`; `φ12` without a span still `None` |
| millimetres from scale | `diameter_mm` / `center_mm` / `radius_mm` = `radius_px / px_per_mm` when printed scale exists; a nearby `φ12` does **not** become the diameter |
| FastLineDetector | `contrib.fld` |
| Fletcher–Kasturi | `split.measure` text vs graphics |
| typed lines | `typing.measure` roles: dimension / outline / leader / … |
| slots | elongated `fitEllipse` → `kind: slot`, no `diameter_mm` |
| corners / skew / arrows / hatch / thick-ink voids | named functions, empty when they find nothing |
| `learned.look` | no default `:8009`; unset URL is `()`; tests inject `post=` |
| attention in the pool | `look` → `apply_attention` → new fits merge into `holes`; a spurious hint is re-measured, never deleted |
| hole symbols | `geometry/hole_symbols.py` — plus/cross propose a ring; Taubin owns; no `diameter_mm`; a hollow circle is **not** a plus (`euler_number == 1`) |
| live decode | `geometry/learned/decode.py` — no weights / unknown name / missing runtime → `()`; never `present()` on names outside `weights.KEYS` (attention has no checkpoint) |
| §6.9 views | `geometry/views.py` — symbol + text + JIS prior argmax; registration by extent overlap; depth transfer is pixel arithmetic, `value_mm` stays `None` |
| faces in page keys | `faces.measure` always present; empty when ink finds no thick-line face |

**Still not Stage 3 (operator files, not code gaps):** live SAM/M-LSD/PaddleDetection/ESRGAN **files** (operator deploys them; decode stays empty until then). Spec build **16** was `geometry/views.py`; it is in the MEASURE pool. Dual 69 stays stopped. Qwen is still not consulted for a number.

### 6 / 8b — Stage 4 ASSEMBLE (2026-09-17 late)

Plan: `docs/superpowers/plans/2026-09-17-stage4-assemble.md`. A part is a labelling over ids. Nothing is cropped.

| Slice | Module | Gate |
|---|---|---|
| #1 | `evidence/models.py` | document + page keys always present; missing = empty collection |
| #1 | `evidence/provenance.py` | `ocr_002` mint; resolve; unresolvable feature drops |
| #6 | `evidence/builder.py` | one block per page; sheet-scoped `page_notes`; **no `crop` name in the AST**; Test 1 `φ12` linked → `diameter_mm` 12; Test 5 unreadable → no diameter; struck callout is not driving |
| #8b | `ir/parts.py` | Test 8 two plates both carry `穴は13φ`; Test 9 `SHEET 1 OF 3` one part; Test 10 gauge blocks extent union; Test 11 relabel does not assemble/OCR/measure; footer `1/2` `2/2` + extra page → 2 bundle segments; `勝手違い` is `handed` |

```
uv run pytest tests/ -q
→ 219 passed / 13.94 s / exit 0
```

**Wired 2026-09-18.** Working document: [`DRAWING-PIPELINE-STAGE4-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE4-DOCUMENT-2026-09-18.md).

| Seam | What landed |
|---|---|
| Stage 3 → 4 | `evidence.from_measure` copies a `page.measure` pool and seeds `geometry.outlines`; `evidence.wire` calls `page.measure` **once** per page then assembles |
| Test 1 on pixels | synthetic circle + `φ12` + span → `diameter_mm` 12 from a drawn link, not from the token sitting nearby |
| proximity | `via: proximity` does **not** bind a diameter |
| missing sheets | footer `1/6` + `6/6` on two pages → `missing_sheets` names 2,3,4,5 |
| parametric template | `page_role: parametric_template` stores `template_geometry`; ink is not bound to `φA` |

**§4A.1 remaining (2026-09-18).** `evidence.document` is the public funnel (`wire` then `parts.assign`, or `relabel` when an assignment is passed). Page blocks always carry `annotations`, `page_role`, `sheet_style`. Bundle seams are sequential on `(footer m, page_size, title_block)`: fax `001/002` stays one document; `2026/07/02` is not read as `n/m`; a size or title-block change splits. Boxed freehand `quantity_boxes` set part quantity. Highlighter unwraps from Stage 3's nested annotations dict onto the page.

```
uv run pytest tests/ -q
→ 225 passed / 13.92 s / exit 0
```

**Spec completeness (2026-09-18 later).** `page_role` is classified from the sheet text (explicit still wins). Assemble calls `provenance.drop_unresolvable` on links. 品番 / PART NO labels union. Seam key now includes rotation, DPI and fax sender; `segment_evidence.via` names `footer_np` / `fax_header` / `geometry_seam` / `template`. `勝手違い` carries `mirror_axis: "y"`. Addenda are `cross_document_refs` with `resolved_to: null`. `over_split` and `under_merge` vs optional `gold` are separate fields. Ledger counters (`customer_emphasis_count`, `boxed_quantities`, `struck_through_values`, `handwritten_regions`, `annotation_colour_px`) sit on the package.

```
uv run pytest tests/ -q
→ 233 passed / 23.38 s / exit 0
```

**Spec completeness (2026-09-18 still later).** §4.4 items now carry `page_id`; OCR carries `language`. Standing notes include `t3.2` and `材質`. Spatial unwraps Stage 3's dict into relations with `members`. `数量` is a part quantity. Sheet continuation keys on drawing number **and** revision. A price (`φ12 円`) is not a driving diameter. Unresolvable annotation `covers` drop. Synthetic Tests 17 and 18: KS-452 shape is 5 parts / 2 segments / addendum unresolved; TN-YO shape is 7 parts / highlighter preserved / page-7 template seam.

```
uv run pytest tests/ -q
→ 243 passed / 20.58 s / exit 0
```

Still a corpus gate: spec Tests 17 and 18 on the real KS-452 / TN-YO PDFs (not in this checkout). Stage 4 ASSEMBLE is unit-closed against the spec. Stage 5 INTERPRET is unit-closed: [`DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md). Dual 69 stays stopped. Qwen is still not a coordinate.


### 10 — `pipeline.py` wired 2026-09-18

What was left after Stage 4 closed was the funnel, not more assemble producers. Spec #10 is `pipeline.py`: nine named stages, under 200 lines, zero policy branches, absence an empty collection.

```
uv run pytest tests/test_pipeline.py -q
→ 7 passed / 10.36 s / exit 0

uv run pytest tests/ -q
→ 251 passed / 24.51 s / exit 0
```

The table is `STAGES` / `FUNCTIONS` / `call`. A typo is `KeyError` (`pipeline.crop`). Sequence:

| Stage | Named function | What it actually calls |
|---|---|---|
| 1 RENDER | `pipeline.render` | injected pages keep their pixels; else `page_renderer.raster` + `preprocess` variants + PDF text layer |
| 2 READ | `pipeline.read` | `clusters.ink` → `regions.form` → `refiner.run_ladder` (48) → `consensus.settle` → `normalize`. Injected OCR is kept. A page without gray is isolated; the document continues |
| 3 MEASURE | `pipeline.measure` | `page.measure` once per page (skipped when the pool is already on the page) |
| 4 ASSEMBLE | `pipeline.assemble` | `evidence.document` (wire uses the Stage 3 pool, then `parts.assign` / `relabel`) |
| 5 INTERPRET | `pipeline.interpret` | `semantic.interpret` — injected `ask` or named plugin; empty URL → `features=()` |
| 6–9 | `represent` · `build` · `verify` · `deliver` | `ir.represent` · `cad.build` · `cad.validate` → `verify_report` · `cad.deliver` spreads `cam_records` onto the job |

Package pages do not carry numpy `gray` — that is job-state after RENDER, not a §4.4 key. Test 1 bind still holds through the funnel: injected circle + `φ12` + span → `diameter_mm == 12`.

Not this slice: 10b goldens · 10c every-registered-operator · 11 Dual 69 A/B · sidecar `FACTORY_PIPELINE_MODE=drawing_pipeline` (`factory_pipeline.py` is not in this tree). 10d / Stage 8 / Stage 9 closed 2026-09-18 (see the dated block).

### 7 / Stage 5 INTERPRET — unit-closed 2026-09-18

`pipeline.interpret` calls `semantic.interpret`. Features are id references; the schema has no coordinate field. Ghost ids drop. Struck OCR is not driving; `(46)` is reference.

The vision look is a **plugin table**. `PLUGINS["qwen"]` is the default row (`openai_compat` ask, `qwen35-9b-vision`, `FACTORY_INTERPRET_URL` / `FACTORY_INTERPRET_MODEL`, **`fallback: cpu`**). `PLUGINS["cpu"]` is named skill functions over the Stage 4 package — no CUDA, no POST. Empty URL / HTTP error run the cpu row; they do not take `:8009`. `plugins.register(name, spec)` adds a row. Unknown plugin is `KeyError`. Tests inject `ask` or a fake POST; the GPU look stays opt-in (`FACTORY_INTERPRET_LIVE=1`).

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **343 passed**, 1 skipped / 18.61 s / exit 0. `pipeline.py` 198 lines, no `crop`, no `If`/`IfExp`. 0c: `drawing_pipeline/__init__.py` and `ocr/` do not import `openai_compat`.

Next build: 10b goldens or Dual 69 (measurement). Dual 69 stays stopped until asked. `:8009` is not killed.

### 10b / 10c / 11 — goldens · operator reach · 69 A/B

10b and 10c closed 2026-09-19 (block below). **11** Dual 69 A/B remains measurement.

### 12–19 — proper-CAD chain

Stages 7–9 unit-closed 2026-09-18. Stage 8 OCCT leftover closed 2026-09-19. Stage 9 leftover (per-part · nest · drawing · STL) closed 2026-09-19. Remaining: Dual 69.

---

## 2026-09-19 — Stage 8 in-stage polish

Working doc: [`DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md).

**Re-dimension.** A driving dim with two geometry refs is still a hypot span. One ref now measures the feature: hole/thread `diameter_mm`, outline `width_mm` / `height_mm` (closest to the stated value). Ø10 vs stated φ12 names `d1`. An 80×50 outline vs stated 100 names `d1`.

**Stage 7 bands.** `cad.standards.resolved` is the band. φ12H7 measured 12.15 fails ISO 286 H7 (+0.018/0). Span 12.15 vs `12 精級` fails ±0.1. Both would have passed ISO 2768 中級 ±0.2. No resolved row still uses 中級.

**Mass vs stated blank.** Package `blank_width_mm` / `blank_length_mm` compared to the harvested blank; 90 vs 100 on the 9t×100×446 plate is `ok: False`. Stated `weight_g` is unchanged.

**DFM.** Slots use stated `offset_x_mm` (or centre) against a stated `position_mm` under the same `hole_to_bend` code (≥ 2.5T+R). `cad.sheetmetal` writes `flanges_mm`, so `minimum_flange_length` fires from `cad.build` (10 mm flange vs 4T+R = 16).

OCCT BRepCheck / STEP / B-rep measure still skip. Dual 69 not run. `:8009` not taken. CadQuery / build123d not installed.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **527 passed**, 1 skipped / 34.12 s / exit 0.

---

## 2026-09-19 — 10b goldens · 10c reachability

Working doc: [`DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md`](DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md).

**10c.** `test_every_registered_operator_is_reached` walks every `FUNCTIONS` table. Reach is a named `call("…")`, a module-level alias used in a production function (including `__init__.py`), a nested import that is then invoked, a value in a dispatch dict such as `STAGE_FNS`, or the funnel walker (`STAGES` + `STAGE_FNS`). `cad.dof` is now a key on `cad.build`. `ocr.pdftext` wraps `extract_runs` on the PDF RENDER path. `engine.tag_restored_only` and `ordinate.offsets` run from `page.measure`. `coords.round_trip` / `round_trip_rotated` run from region treatments. `evidence.empty_document` / `empty_page` seed `assemble`. `ir.parse_document` wraps `ir.represent`. Plugin defaults are `register()`d; `ask` looks the name up through `names()`. Every `engine.CLASSICAL` producer wins `argmax` once.

**10b.** Five synthetic `pipeline.run` jobs, injected pages, no live OCR, no Qwen POST, frozen under `tests/goldens/`:

| class | parts | cam_primitives | verify_status |
|---|---|---|---|
| CAD ink | 1 | four `circle` | `proposed` |
| hand-drawn | 1 | none | `proposed` |
| bundle | 1 | none | `proposed` |
| multi-part | 1 | none | `proposed` |
| annotated | 1 | two `circle` | `proposed` |

`verify_checks` is always topology · step_roundtrip · redimension · mass · unfold_roundtrip. `driving_false` is empty on these synthetics. `pipeline_version` is `drawing_pipeline-0c`. A later diff is reviewable; it is not a skip-score.

**11** Dual 69 A/B vs `pipeline_a` is still measurement. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. OCCT / CadQuery / build123d are not installed. Sidecar `FACTORY_PIPELINE_MODE` is not wired.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **535 passed**, 1 skipped / 36.47 s / exit 0. `pipeline.py` 189 lines, no `crop`.

---

## 2026-09-19 — Stage 8 OCCT leftover (install)

Working doc: [`DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md).

CadQuery **2.8.0** and build123d **0.11.1** (OCP 7.9) are in the drawing_pipeline `dev` extra. Both emitters keep `shape` on the solid row. Disagreement comparison drops `shape` so the two kernels are not a false dissent.

**BRepCheck.** Empty solids still skip (`no_solid`). A flag-only `{solid: True}` row still means constructed. A kept shape runs `BRepCheck_Analyzer`: a 10×20×3.2 box is valid, 6 faces, 12 edges.

**STEP round-trip.** CadQuery export/import. Same box: `imported_volume_mm3` 640, `volume_delta_mm3` < 1e-3, 6 faces / 12 edges.

**B-rep re-dimension.** Outline extents come from the bbox, not IR params. An 80×50 IR outline against a 10×20 solid fails. Diameters stay on IR params until the check reads a cut face.

**Mass.** Solid `volume` wins over blank area × thickness. The 9t×100×446 blank is 401400 mm³; the 10×20×3.2 solid is 640 mm³.

`cad.occt` is not a `FUNCTIONS` name. `pipeline.py` is unchanged. Status stays `proposed`. Dual 69 stays stopped. `:8009` is not killed.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **541 passed**, 1 skipped / 65.42 s / exit 0.

---

## 2026-09-19 — Stage 9 leftover (STEP / PMI)

Working doc: [`DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md).

`cad.model_step` already wrote AP242. `cad.deliver` still hard-coded `model.step: ()` and `pmi.json: ()`. Deliver now calls the writer. No job directory → in-memory AP242 text. No solid → `()`, never a zero-byte file. `formed.step` is the same body until Stage 7 forms a bend. `pmi.json` / `bom.json` are the same rows as `pmi` / `bom`. `flat.dxf` was already real.

Named empties remain: `document.step` · `drawing.pdf` · `model.stl` · `preview.png`. Dual 69 stays stopped. `:8009` is not killed.

**Spec row 10** (`pipeline.py`) has no unit leftover. Nine stages already run. Sidecar `FACTORY_PIPELINE_MODE=drawing_pipeline` is deploy (`factory_pipeline.py` is not in this checkout). 10b / 10c / 10d are closed. The next spec row that is still ❌ is **11 Dual 69**.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **555 passed**, 1 skipped / 70.51 s / exit 0.

---

## 2026-09-19 — Stage 9 leftover (per-part · nest · drawing · STL)

Working doc: [`DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md).

The shop path was already live. What remained of §11.7 was the rest of the file tree:

- **Per part.** `artifacts["parts"][<part_id>]` holds `model.step`, `flat.dxf`, `model.stl`, drawings, CAM, BOM. Four identical plates stay one nest instance at qty 4.
- **`document.step`.** `cad.nest_step` places each solid side by side with a 10 mm gap. No mates, not an assembly.
- **Derived drawing.** `cad.drawing` regenerates `drawing.svg` / `drawing.pdf` from the IR (outline, holes, stated dimensions). No solid required. `document.drawing.pdf` is the nest layout.
- **Cockpit.** `cad.model_stl` exports the kept B-rep; `cad.preview` rasters the same 2D marks to PNG.
- **`out_dir`.** Persist `parts/<id>/model.step` and friends. A missing blob is skipped, never a zero-byte file.

`formed.step` is still the flat body until Stage 7 writes `cad["formed"]`. Dual 69 stays stopped. `:8009` is not killed. Sidecar `FACTORY_PIPELINE_MODE` is not wired.

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/ -q
```

Python 3.12 · **570 passed**, 1 skipped / 62.27 s / exit 0.

---

## 2026-09-18 — 10d CAM · Stage 8 VERIFY · Stage 9 DELIVER

Working docs: [`DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md) · [`DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md). Stage 7 leftover cosmetics (キリ stamp, アルミ harvest) landed in the same pass.

**10d `cad.cam`.** Shop dialog palette only: `rectangle` · `circle` · `obround`. Test 19 ground truth is a tuple of records, not a STEP file. `3-M12` on a hole pattern is `dia=10.3` (ISO tap drill), never 12. A hole with no thread callout keeps its measured diameter. `cad.cam` does not call the GCS solver.

**Stage 8 `cad.validate`.** Five named checks always run: topology · step_roundtrip · redimension · mass · unfold_roundtrip. Missing solid/OCCT → `ok: None`, `skipped`. Unfold roundtrip agrees within 0.1 mm on the synthetic L. Status is `proposed`; the word `verified` is not written.

**Stage 8 `cad.dfm`.** Version `2026-09-18`. Ø2 through T=3.2 is `hole_smaller_than_material`. An 8 mm hole centred on an 80×80 plate is silent. Hole-to-bend / relief rules contribute the empty set until a measured case exists.

**Stage 9 `cad.deliver`.** Primary artifact is `cam_records`. BOM carries material + thickness. `artifacts["model.step"]` / `flat.dxf` are `()` without OCCT/ezdxf. `pipeline.deliver` spreads the dict onto the job so `cam_records` sits at the job root.

**Stage 7 cosmetics.** `2-6.6キリ` stamps `diameter_mm=6.6` on the linked hole. `材質 アルミ t3.2` harvests `material=AL`.

```
cd projects/shinrai/factory/drawing_pipeline
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

Python 3.12 · **479 passed**, 1 skipped / 25.44 s / exit 0. `pipeline.py` 189 newlines, 0 `If` / 0 `IfExp`. `cad.crop` is still `KeyError`. CadQuery / build123d / OCCT not installed; emitters stay empty. Dual 69 not run. `:8009` not taken.

---

## How to append the next stage

1. Run the stage’s gate command; capture stdout + exit.
2. Drop raw logs under `.dev-data/drawing_pipeline/combined/<step>/`.
3. Add a dated block above the empty slot, update the scoreboard row, do not open a sibling `*-REPORT-*.md` unless the block would be unreadably large (then link it from here).

---

## 2026-09-18 — Stage 2c audit: three defects found and closed, one estimate retracted

Triggered by "fix any issue if there" while the Stage 2c corpus pass was in flight.

### 1. A corpus page held 42% of the corpus's regions — `MIN_INK_PIXELS`

`378-260624-5913-SK-378_日憲興業 株式会社` page 1 emitted **13,090 ink clusters**
against a corpus median of **78**. Its median cluster area was **2.0 px** and 98%
were under 200 px. Ink fraction is an ordinary 3.62%, so binarisation is fine —
it is a dirty scan and every grain became a region.

The existing speckle floor is a *ratio* to the measured glyph scale
(`STROKE_RATIO = 0.1`), so on small type it lands near a pixel and grains clear
it. Added `MIN_INK_PIXELS = 4`, an **absolute** floor that complements rather
than replaces it: the height rule catches 1-px-tall runs joined by the closing
kernel, the area rule catches isolated grains.

**4 px because 4 px is free.** Swept over all 160 pages:

| area floor | corpus total | pathological page | median page |
|---|---|---|---|
| 0 | 31,017 | 13,090 | 78 |
| **4** | **22,374** | **5,531** | **78 (unchanged)** |
| 9 | 18,358 | 3,165 | 74 ← starts eating real marks |
| 25 | 14,548 | 1,335 | 70 |

Verified live on the box after the change: `13,090 → 5,513`, while
`013-260303` (34), `023-260625` (32) and `029-` (96) are **unchanged**.

### 2. `settle()` discarded 48 readings whenever the engines disagreed

Measured on the live run: page 1 settled **2 regions of 18**, page 2 **1 of 7**.
`consensus: false` is the ordinary outcome, because the engines are not two
spellings of one reader — Paddle is a detector returning every fragment it
localises, UOCR a generative document model reading about a third of the tiles.
On every unsettled region `settle` returned `text: ""` and support 0, so **a
region one engine read identically under 15 of 24 independent treatments was
recorded exactly like a region nobody could read.**

Added per-engine self-consistency — `paddle_text/_support/_ran`,
`uocr_text/_support/_ran` — carried through to the per-page JSON. It **ranks,
it never promotes**: `consensus` still means the engines agreed, and an engine
unanimous with itself while the other is silent still reports `consensus:
false`. Support counts only rungs the engine answered, so confident and merely
quiet are tellable apart.

### 3. A resumable run with nothing resuming it

`ladder_corpus` writes each page as it settles and skips pages already done —
but nothing used that. Two passes ended leaving 2 of 160 pages and, because
stderr was never redirected, **no reason was recorded either time**. Added
`ops`-side `supervise.sh`: restart loop, `-X faulthandler`, stderr to its own
file, exit code and page delta logged per pass, and it stops on a clean pass
that makes no progress rather than spinning.

### Retracted

- **"~628,000 engine calls" for the bad page.** Wrong. The contact sheet batches
  regions into one call per (treatment, engine); extra regions cost **area**,
  not requests — as `test_fax_speckle_is_suppressed_without_losing_real_text`
  already documented, and as the measurements show (18 regions → 70 calls;
  7 regions → 76 calls). The area cost is real and is the same failure already
  recorded against the page frame: 97% CPU for 94 minutes, never reaching the
  engines.
- **"The run is dead."** It was alive; `run.pid` was stale. Worse, the probe I
  started to diagnose it was a *second job on a single-slot model plane*,
  contending with the run it was measuring.
- **"~28 hours for 160 pages"** (in `ladder_corpus`'s docstring). Extrapolated
  from two pages holding 34 and 32 clusters, against a corpus of 31,017. The
  docstring now says to time against the census.

**Gates:** 393 passed, 1 skipped (was 375). 8 mutations proven red — feature
removed, `ran` over all 24 rungs, last-word instead of argmax, profile
unnormalised, corpus fields dropped, floor removed, floor at 1, floor at 9.

---

## 2026-09-18 (later) — Stage 2c made ~2.8× faster; 5.1 days → ~1.8

The corpus pass was projected at **5.1 days**. Founder: "we cannot wait for 5 days."

### Where the time actually went

Not contention, and not a code regression. Measured on the box, one page,
identical work (18 regions, 70 calls):

- PaddleOCR answers a call in **0.34 s**. Unlimited-OCR takes **12.5 s**. UOCR
  was ~97% of wall time.
- UOCR is generative and was running its decoder to `UOCR_MAX_LENGTH`, which was
  the **32,768** default. The log showed it handed a sliver crop with no
  readable text and emitting a hallucinated essay — leaked training text about
  "Ground Truth" and "Rule 2" — repeated with one-word mutations that evade
  `no_repeat_ngram_size=35`. Longest single generation: **21,559 chars**.
- Greedy (`temperature=0.0`) sticking in a loop is the failure mode AGENTS.md
  already documents.

This also explains why it "used to be faster": page time is dominated by how
many of ~70 calls happen to run away, so 365 s vs 675 s on the same page is ~2
extra runaways. **Variance, not a trend.**

### Two changes

1. **`UOCR_MAX_LENGTH=2048`** (env only, no source change to the Stage 0
   server). 675 s → **489 s**, longest generation 21,559 → 1,302 chars.
2. **`UOCR_TREATMENTS`** — UOCR reads 8 rungs; Paddle keeps all 20 because at
   0.34 s it is free. Chosen for spread (baseline, deskew, binarise, pad,
   upscale, upscale+binarise, upscale+deskew, invert) across both families.
   489 s → **245 s**.

| | page 1 | calls | uocr reqs |
|---|---|---|---|
| uncapped, 20 rungs | 675 s | 70 | 41 |
| capped 2048 | 489 s | 70 | 39 |
| **capped + 8 rungs** | **245 s** | **46** | **17** |

`regions=18, consensus=2` in all three — **the answer did not change.**

**Corpus: 7.2 s/cluster × 22,073 = ~44 h ≈ 1.8 days** (was 5.1).

### The trap this nearly walked into

`settle()` keyed dissent on `len(voices) > 0` — "did ANY engine speak". That was
equivalent while both engines read every rung. With UOCR on 8 of 24, each of the
16 Paddle-only rungs would have looked like `("660", "")` and been filed as a
**disagreement** — 16 phantom dissents on every region in the corpus, the exact
fault this module's docstring was already written about, at 4× scale. Predicate
is now `len(voices) == len(ENGINES)`; a rung one engine read is `not_run`, and
its text still counts toward that engine's own profile. Verified live: **136
dissents on page 1, not 288**, `not_run == 16` per region.

**Gates:** 434 passed, 1 skipped. 3 further mutations proven red (settle
predicate reverted; subset ignored; distribute loop desynced from the job list).

---

## 2026-09-18 (later still) — the contact sheet was not a document, so UOCR barely read it

Founder: "fix these issues, everything should be proper." Two open findings:
UOCR reading ~6 of 34 tiles on a contact sheet, and near-zero cross-engine
consensus.

### Read failure, not attribution failure

Measured first, because the two need opposite fixes. Page 1, `t13_tight_x3`:

| engine | raw items | landed in a tile | fell outside | tiles covered |
|---|---|---|---|---|
| paddle | 83 | 81 | 2 | 20/34 |
| uocr | **6** | **6** | **0** | **6/34** |

Every item UOCR returned was attributed correctly. It simply was not reading.

### The layout was the cause

Unlimited-OCR is a generative **document** model, and a shelf-packed collage is
not a document. Same crops, three layouts:

| layout | Mpx | paddle | uocr |
|---|---|---|---|
| shelf (was) | 3.1 | 83 items, 20/34 | **6 items, 6/34** |
| **vertical stack** | 9.9 | 76 items, 20/34 | **85 items, 23/34** |
| vertical, width-grouped | 8.5 | 83 items, 18/34 | 17 items, 13/34 |

One tile per row reads like lines of text and UOCR covers **more tiles than
Paddle**, with Paddle unchanged. Width-grouping to claw back the padding was
tried and is **worse** (13/34) — a sheet of uniformly narrow crops stops looking
like a page. Index order kept.

`contact_sheets` is now a vertical stack. Shelf packing's dead helpers
(`_over`, `_wrap`, `_stay`, `_PLACE`, the `shelf`/`w`/`h` state) are removed.
The worst-case test is rewritten for the transposed weakness: the widest tile
now pads every row (~3.8× the ink on a real page, against shelf's 1.2×), paid
deliberately.

### End to end, cheaper than the isolated probe implied

**270 s vs 245 s — 10%**, not the 3.4× the single-rung probe suggested. The
probe used clusters-only regions (34); the real pipeline merges engine boxes to
18. UOCR rungs answered on the top regions went `3,7,7,7,2,1` → `7,7,8,8,8,8`,
and regions carrying a usable reading went 3 → 5 of 16.

**Corpus: ~7.9 s/cluster → ~2.0 days.**

### Consensus stays at 2 of 18, and that is the honest answer

More reading does not fix it. Paddle garbles the same strings UOCR gets right —
`1332-00110011…` vs `〒332-0011埼玉県川口市元郷2-4-8`, `連絡書2026年ろ月S目NО…` vs
`連絡書2026年3月3日NO`. That is the documented PaddleOCR-japan Latin
transliteration failure, not a coverage problem, so cross-engine agreement
cannot be raised by reading more tiles. The per-engine self-consistency profile
is the answer to "who read it right", which is why it exists.

**Gates:** 456 passed, 1 skipped. Mutations proven red: collage layout restored;
per-sheet `y` reset removed (only after the duplicate line that made the first
attempt a no-op was removed — a mutation that "survives" because it edits dead
code proves nothing).

---

## 2026-09-18 (final) — a third reader, because no single engine reads the page

Founder: "both should extract everything properly without any fail, and as much
as they can."

### PaddleOCR-japan destroys Latin, and `auto` does not save it

AGENTS.md already records that the JA engine transliterates Latin at high
confidence. What was not known is that the existing `language="auto"` path does
not help here, because it decides **per request** from `cjk_ratio`. A page mixing
Japanese prose with Latin fields scores high CJK, so the Latin re-read never
fires. Measured, page 1, same image:

| language | items | phone | postcode |
|---|---|---|---|
| auto | 59 | `TEL048-2229830` | `1332-0011` |
| japan | 59 | `TEL048-2229830` | `1332-0011` |
| **en** | 29 | **`048 - 222 - 9830`** | **`T3320011`** |

`auto` is byte-identical to `japan` — proof the re-read never ran. But `en`
alone loses the Japanese. Neither language is sufficient.

### `paddle_en` as a third reader

Added as a row in `live._WIRE` — same server, same parser, `language="en"`.
PaddleOCR answers in ~1 s against UOCR's ~12.5 s, so both Paddle engines read
**all 24 rungs** and only UOCR is rationed. Page 1: 305 s (from 270), +13%.

**Consensus is now a MAJORITY of the readers that spoke, not unanimity.** With
three readers, one out of its depth would otherwise veto a real agreement. It
reduces exactly to the old rule for two.

### Two things I got wrong, both caught by measuring

1. **`paddle_en` shipped inert.** It ran, answered 29 items a page, and every
   reading was dropped writing the page JSON — because that dict comprehension
   was written `for engine in ("paddle", "uocr")`, a literal that was true when
   written and silently wrong the moment a third engine existed. Now driven by
   `ENGINES`; the test that "checked" it was checking the same literal.
2. **I claimed the Latin engine is silent on Japanese.** It is not — it returns
   `HR` for `見積回答` and `*` for `見積依頼`. The majority rule survives an actively
   wrong reader, not merely an absent one, and the test now says so.

### The support columns sort the readers out, measured

| region | paddle-ja | paddle-en | uocr |
|---|---|---|---|
| `見積依頼` | **10**/24 | 3/24 | 6/8 |
| `NO. 5735` | 3/24 | **6**/24 | 1/8 |
| phone | 3/24 | **8**/24 | 5/8 |

Each engine is most self-consistent exactly where it is competent. That is the
adjudicator working: no engine is trusted globally, each is trusted where it
proves itself rung by rung.

**Gates:** 479 passed, 1 skipped. Mutations red: unanimity restored; one speaker
settles; Latin engine dropped from the grid; `paddle_en` pointed back at the JA
engine; `paddle_en` unbound from its URL; corpus writer back to the literal pair.

---

## 2026-09-19 — sweep for more of the same bug classes

Hunted the failure modes this session kept producing: a literal that was true
when written, code that runs and is discarded, and a test that asserts the same
literal the code does.

### Fixed

- **`_page_text` (region_refiner) — dead, and a trap.** Defined, referenced
  nowhere, and it implements the *superseded, known-wrong* rule: attribute a
  whole-page read to every region its box OVERLAPS. `_attribute`'s own docstring
  records what that cost — a fax header line attributed to every region under
  it, "0 of 55 regions reached consensus". Removed; leaving a wrong
  implementation lying around invites it back.
- **`_median` + `_of` / `_blank` / `_MEDIAN` (clusters) — dead cascade**,
  superseded by `_weighted_median`. Removed.
- **A test that moved with the code it tested.** `calls_per_page` was asserted
  only against `sum(len(engines_for(t)) ...)`, so if `engines_for` broke, both
  sides moved together and it still passed — exactly how the hardcoded
  `("paddle", "uocr")` dropped the Latin engine while its test stayed green.
  Now anchored absolutely at **56** (24×2 Paddle + 8 UOCR) as well. Mutation:
  dropping `paddle_en` from `engines_for` is now caught.

### Found, deliberately NOT changed

- **6 of 25 regions were read by NO engine** — all tiny (1×5 to 24×13 px), all
  proposed by ink alone, two with 0% ink in their final bbox. Readable regions
  start at 10 px tall; unread ones top out at 13 px. Suggestive, but a floor at
  13 px would cut one genuinely readable region, and **25 regions over 2 pages
  is not a sample**. Decide it on the ~22,000 regions the corpus will produce —
  flipping a threshold on 25 is the same mistake as reading a bare score (L-018).
- **Four rungs are permanently dead** — `t7_esrgan`, `t8_swinir`,
  `t21_tight_x3_esrgan`, `t22_tight_x3_swinir`, `not_run` on 25/25 regions.
  They cost no calls (a missing variant skips the post) and `not_run` keeps them
  out of the agreement denominator. Known and correctly handled.
- **`regions.form_regions` takes `paddle` and `uocr` only**, so `paddle_en` does
  not contribute to region formation. Low impact, measured: both Paddle engines
  share a detector and the JA engine returns MORE boxes (59 vs 29), so the
  regions it proposes are a superset.
- **Stage 2a (`linear8.dual_ocr`) has the same Latin gap.** It posts
  `language="auto"` and two engines, so its stored whole-page text carries the
  transliteration garbling. Stage 2c re-reads the pages itself and does not
  consume it, so the running corpus is unaffected — but Stage 2a's own output
  is, and re-running it is a separate call.
- **`REASONS` in `geometry/learned/attention.py`** — a dispatch table defined and
  consulted by nothing. The "registered but unreachable" shape AGENTS.md records
  nine times. Left alone: that is the concurrent lane's file.

### Run health

0 call errors in 198 calls, 0 page errors, clean stderr.
Consensus **5/25 regions (20%)**, up from 11% before the third reader.

**Gates:** 494 passed, 1 skipped.

---

## 2026-09-19 — the rest of the open findings

### 1. THREE corpus runners were grinding the same 160 pages at once

The plane is single slot. Every redeploy this session ran
`setsid nohup ./supervise.sh` unconditionally, so the launches raced and three
runners ended up sharing two engines. The corpus sat at **2/160 for an hour**
and the log showed one healthy run — the contention was invisible from it.

`supervise.sh` now takes an `flock` on itself and a second invocation exits
immediately. Proven: three launches, two logged `REFUSED`, exactly one runner.
Enforced, not left to care.

### 2. `paddle_en` was NOT feeding region formation — and my reason for
   skipping it was wrong

I first argued it contributed nothing, reasoning that both Paddle engines share
a detector so its boxes must be a subset. **Measured, that is false**: page 1
gives 59 JA boxes and 29 Latin boxes, of which only 22 land on a JA box.
**Seven are positions nothing else proposed** — text the JA recogniser dropped
outright rather than garbled. Now a first-class source in `form_regions`
(`SOURCES`, `_SOURCE_ORDER`, one extra ~1 s whole-page call). Live: it is a
source on 14 of 25 regions.

### 3. Stage 2a had the same Latin gap, and its two Paddle engines were indistinguishable

`linear8.dual_ocr` posted `language="auto"` and two engines. Now three, with a
`paddle_en` column in `DualReadResult` (**appended and defaulted** — a defaulted
field cannot precede a non-defaulted one, the same mistake that broke six tests
in this tree earlier).

**A worse bug surfaced doing it:** `_paddle_item` stamps every Read
`engine="paddle"` and every drop `"paddle"`. True while one Paddle engine
existed; silently wrong the moment a second arrived — BOTH recognisers' output
came back labelled `paddle`, and `items_dropped` held two identical
`(1, 'paddle', ...)` rows for two different readers. The stage's whole product
was unattributable. Relabelled in `_engine`, the one place that knows the name,
rather than by changing `parse_paddle`'s signature (which `drawing_pipeline`
imports).

**Two test fakes were racing and nobody knew.** They failed on a GLOBAL call
index (`{1: _raise, 2: _raise}[n["calls"]]`), which was deterministic only
because one engine posted. With two Paddle threads, "call 1" is whichever thread
arrived first. Now counted per engine. Likewise a `threading.Barrier(2)` sized
to a literal: with a third reader it waited alone and timed out, reported as
that ENGINE erroring — a stale test wearing the costume of a real failure. Now
`ENGINE_COUNT`.

⚠ **Stage 2a's stored artifacts predate this** and were produced by two engines.
They need regenerating; that competes with the corpus for the single-slot plane,
so it should wait until the corpus pass finishes.

### Also removed

`_page_text` (dead, and it implemented the discredited overlap-attribution rule),
`_median` + `_of`/`_blank`/`_MEDIAN` (superseded by `_weighted_median`).

### Left alone, on purpose

The speckle floor. 6 of 25 regions were read by nothing, all 1×5..24×13 px — but
readable regions start at 10 px and unread ones reach 13, so a floor there cuts
a real one. **25 regions over 2 pages is not a sample**; decide it on the ~22,000
the corpus will produce.

**Gates:** drawing_pipeline **519 passed**, linear8 **65 passed**, 1 skipped.

---

## 2026-09-19 — full chain re-run on the box: STAGE 1 RECORDED

Stage 2a's stored artifacts were produced by two engines and disagreed with its
code, so the whole chain is being regenerated from source. Everything now runs
**on the box, detached** (`setsid nohup`, engines on localhost) so a VPN drop
cannot touch a run — `run_all.sh`, singleton via `flock`.

### Getting there: two failures worth recording

**The source PDFs were not on the box at all** — only Stage 1's rendered output
had ever been copied there, and the manifest's `/src/...` paths were a container
artifact. The 69 drawings (23 MB) now live at
`/home/saveenas/temp_data/cad_drawings`, shipped as a tar because the tier
directories are CJK-named.

**The first chain run "succeeded" in ONE SECOND having done nothing.**
`pypdfium2` was not installed in the box venv, and `render.py` imports it inside
a `try`, so a missing rasteriser degrades to `pages=0` with **rc=0**. Stage 2a
then read nothing, Stage 2c saw 0 of 0 pages, and my own guard
(`[ "$after" -ge "$total" ]` with `total=0`) logged **DONE**. A chain that
reports completion having processed nothing is the worst possible failure, and
it was my script that did it. Guards added: a zero-page Stage 1 aborts, a
zero-`reads.json` Stage 2a warns, and Stage 2c's completion test requires
`total > 0`.

`pypdfium2` was then installed as **5.13.0**, outside the project's own
`>=4.30,<5` pin and a different major with a changed API. Pinned to **4.30.0**,
the version the suite is green against — rendering a corpus on an untested
rasteriser major would silently change every raster.

### STAGE 1 RESULT — `stage1/stage1-run3`

| | |
|---|---|
| files | **69** (68 distinct sha; 1 duplicate pair, `…YO-57500001_0001 copy.pdf`) |
| pages | **160** |
| vector pages | 19 |
| empty page sets | **0** |
| seconds | **46.3** |
| tiers | easy 30 · standard 26 · complex 13 |

Native DPI distribution, which is why this corpus is hard:

| dpi | pages | share | what it is |
|---|---|---|---|
| 204 × 98 | 98 | **71%** | ITU-T G3 fax, STANDARD vertical |
| 204 × 196 | 20 | 14% | ITU-T G3 fax, FINE vertical |
| 200 × 200 | 15 | 11% | square-pixel scanner |
| 300 × 300 | 2 | 1% | square-pixel scanner |
| 72 × 72 | 1 | 1% | square-pixel scanner |
| 283 × 283 | 1 | 1% | square-pixel scanner |

This reproduces the previously recorded Stage 1 shape exactly (69 files → 160
pages, 71% G3 fax), so the rebuilt corpus is the same input the earlier stages
were measured on.

**Stage 2a is running now** (three engines), Stage 2c chained after it.

---

# STAGE 2 — RESULT, FULL CORPUS (2026-09-22)

Run `stage1-run3` → `stage2a-run3` → `out-run3`, on the box, detached.
Stage 1: 69 files → **160 pages**, 0 empty page sets, 46.3 s.

## Stage 2a — whole-page tri-OCR

**69/69 drawings. 0 page errors. 0 items dropped. All three engines answered on
all 69.**

| engine | reads | chars |
|---|---|---|
| paddle (JA) | 12,784 | 51,384 |
| **paddle_en** | **13,538** | 48,063 |
| uocr | 4,130 | **192,648** |

By tier (reads / chars):

| tier | paddle | paddle_en | uocr |
|---|---|---|---|
| easy | 2,400 / 9,611 | 2,462 / 9,067 | 1,063 / 27,987 |
| standard | 6,573 / 27,775 | 6,800 / 26,298 | 1,902 / 133,864 |
| complex | 3,811 / 13,998 | 4,276 / 12,698 | 1,165 / 30,797 |

**Paddle reproduces the previous two-engine run almost exactly** — 12,784 reads
and 51,384 chars against 12,784 / 51,377 before. Seven characters apart on
51,000: the corpus is deterministic, so differences elsewhere are real.

**UOCR is up ~30% in reads and ~38% in chars** against that run (4,130 / 192,648
vs 3,187 / 139,285). Consistent with the recorded fact that UOCR failures are
transient and any single sweep under-counts — this pass had **zero** errors.

**`paddle_en` is 13,538 reads that did not exist before**, and it out-reads the
Japanese engine. It is the same PaddleOCR server asked for its Latin recogniser,
because the JA engine does not read Latin — it transliterates it.

## Stage 2c — the consensus ladder (2b normalise and 2d regions run inside)

**160/160 pages. 0 page errors. 139 call errors of 18,873 (0.74%). 12.6 h,
283 s/page, one clean pass.**

| | |
|---|---|
| regions | **5,129** |
| cross-engine consensus | **1,338 (26.1%)** |
| regions no engine could read | 1,237 (24.1%) |

| engine | regions with text | chars | rungs answered |
|---|---|---|---|
| paddle | 3,179 | 52,301 | 45,899 |
| **paddle_en** | **3,404** | 48,825 | 47,714 |
| uocr | 3,007 | **322,878** | 10,874 |

UOCR yields **six times the characters** of either Paddle engine from a similar
region count, on a fifth of the rungs — it returns blocks and tables where
Paddle returns fragments. That is the shape of the two readers, not a defect.

By tier:

| tier | pages | regions | consensus | s/page |
|---|---|---|---|---|
| easy | 42 | 698 | 152 (21.8%) | 185 |
| standard | 81 | 2,605 | 718 (27.6%) | 279 |
| complex | 37 | 1,826 | 468 (25.6%) | 404 |

**"Easy" has the LOWEST agreement rate**, which is worth not glossing over: easy
pages carry 16.6 regions each against complex's 49.4, so there is less text and
a single disagreement costs proportionally more. Tier difficulty is about the
GEOMETRY; it was never a claim about the text.

## The support gradient — the actual deliverable

Best per-region self-consistency, over all 5,129 regions:

| support | regions |
|---|---|
| 10+ | **698** |
| 9 | 157 |
| 8 | 162 |
| 7 | 229 |
| 6 | 246 |
| 5 | 282 |
| 4 | 405 |
| 3 | 450 |
| 2 | 465 |
| 1 | 798 |
| 0 | 1,237 |

This is the point of the stage. Only 26.1% of regions reach cross-engine
agreement — because PaddleOCR-japan reliably garbles Latin, so two readers
cannot agree even when one is plainly right. What ranks a reading instead is how
many INDEPENDENT image treatments an engine reproduced it under. A region held
under 10+ treatments is a different fact from one seen once, and **698 regions
clear that bar** with a smooth distribution beneath it.

## What these numbers are NOT

**Consensus is not accuracy.** There is no ground truth in this corpus, so
nothing here measures correctness — only agreement, between engines and between
treatments. A region where all three engines confidently agree on the same wrong
string would score perfectly. Treat 26.1% as an agreement rate, never a score.

**1,237 unread regions (24.1%) are a known open item**, not an engine failure:
sampled earlier they were 1×5..24×13 px specks below any readable size. The ink
floor should be re-decided on these 5,129 regions rather than the 25 available
when it was last looked at.
