# Stage 1 — RENDER · the 69 drawings

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16**, updated **2026-09-17** (corpus re-run + spec names) · Branch: `feat/linear8-pipeline`
**Spec: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.1 (Stage 1 RENDER) + 1b.**
Code: `projects/shinrai/factory/linear8/`

> **Numbering.** This is **Stage 1 in both** the spec of record (9 stages) and the superseded
> [`LINEAR-8`](LINEAR-8-PIPELINE-2026-09-16.md) (8 stages) — the two agree here and diverge from Stage 2 on.
> The spec calls it **RENDER**; the callable is still `raster`, imported as `page_renderer.py`. Full mapping in the LINEAR-8 banner.

Input is a drawing file. Output is page PNGs at 200 dpi, a per-page fact record, and a printed manifest.
No OCR, no VLM, no CAD.

---

## Callable

```python
from pathlib import Path
from linear8 import raster, RasterStage, raster_corpus

result = raster(Path("drawing.pdf"), Path("out/job"))     # one drawing  -> RasterResult
print(result.as_text())
report = raster_corpus(Path("cad_drawings"), Path("out"))  # all 69       -> CorpusReport
```

```bash
cd projects/shinrai/factory/linear8
uv run pytest tests -q
uv run python -m linear8.corpus --root ".../cad_drawings" --out ".../.dev-data/linear8/stage1"
```

PNGs and JSON (gitignored): `.dev-data/linear8/stage1/{easy,standard,complex}/<stem>/page_XX.png`
plus `stage1_manifest.json`, which Stage 2 reads.

---

## Conformance to spec §4.1

**The page identity record.** The spec states the required shape; this is what the code emits.

| §4.1 field | `PageRaster` | State |
|---|---|---|
| `page_number` | `page_number` | ✅ spec name (was `index`) |
| `image_path` | `image_path` | ✅ spec name (was `path`) |
| `width_px` · `height_px` · `dpi` | same | ✅ |
| `native_dpi_x` · `native_dpi_y` | same | ✅ |
| `pixel_aspect_source` | same | ✅ |
| `page_rotate` · `upright_applied` | same | ✅ written on the 69-file manifest **2026-09-17 re-run** |
| `source_file` | `source_file` | ✅ per page |
| `page_id` (`"page_001"`) | `page_id` | ✅ stored, not derived at each use site |

A page with no embedded image — a vector sheet — reports `0.0` for the native-dpi fields, **never a
fabricated `1.0`**.

**The rules §4.1 imposes.**

| Rule | State |
|---|---|
| **Render the PAGE, never the embedded image** — so pixels are square | ✅ `page.render(scale=dpi/72)`; verified against a 204 × 98 source |
| **Canonical upright before any geometry** | ✅ `/Rotate` honoured by pypdfium2 (98 of 160 pages need it). Content-level 180° is **deliberately Stage 2's**, via `orientations=0,90,180,270` |
| Vector segment extraction always runs, empty for a raster | ✅ 19 vector pages of 160 |
| 200 dpi retained despite upsampling | ✅ — and now *measured*: it is ~1:1 horizontally, 2× vertically |
| **Dewarp** — four-corner detection → homography | ✅ **built** as the `dewarped` variant — **additional, never a replacement**. Measured **0.00** mean delta against `gray` on real flat scans: the quad is the frame, so the homography is the identity by construction |
| **1b preprocess variants** — `original`(RGB) · `gray` · `clahe` · `denoised` · `adaptive` · `binary` · `deskewed` · `upscaled_3x` · `dewarped` · `restored_esrgan` · `restored_swinir` | ✅ **built** — `linear8/preprocess.py` + `linear8/restore.py`. Learned restore is additional; undeployed model → empty set (§6.1.1), not a gray fallback |
| **Colour extracted before any greyscale** (§4A.3 / D7) | ✅ **built and verified** — `original` stays RGB; `900-624-TN-YO` page 1 reports **92 578 highlighter px / 545 red**, unchanged after every greyscale variant is built |
| Learned restoration (`restored_esrgan`, `restored_swinir`) | ✅ **named and additional**. No weights on this machine → empty array. `FACTORY_ESRGAN_WEIGHTS` / `FACTORY_SWINIR_WEIGHTS` + a runner produce pixels |

**Verdict against the spec: §4.1 and 1b are complete.** `page_renderer.py` is the import wrap of `render.py`. Restoration is on the menu; live super-res waits on weights (empty set until then).

🔴 **One design error found by its own test, worth recording.** `dewarped` first detected the quad from the
**ink mass**. On an engineering drawing the outermost ink is the **border frame**, so warping it to the image
edge stretches every sheet and corrupts every span on it — precisely the failure the variant exists to avoid.
The quad is now the **paper** (bright class after Otsu, morphologically closed so the drawing's own marks do
not punch holes in the sheet). `test_dewarp_is_identity_on_a_flat_scan` is what caught it.

---

A PNG is a one-page set with empty `vector_segments`. A file that cannot render returns `pages=()`.

Corpus command used for this report:

```bash
cd projects/shinrai/factory/linear8
uv run pytest tests -q
uv run python -m linear8 --root "D:/Ansh Gupta/downloads/SHINRAI/cad_drawings" --out "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage1"
```

PNGs and JSON (gitignored): `.dev-data/linear8/stage1/{easy,standard,complex}/<stem>/page_XX.png`

---

## What the source actually held — measured 2026-09-17

Stage 1 now reports the scan profile of the whole corpus, and it changes what we thought the dataset was.

```
SCAN PROFILE (from the image object matrix)
  pages with an embedded image : 139
  square pixels (within 2%)    : 21  (15%)
  NON-square                   : 118  (85%)  <- a circle was an ELLIPSE in the source
  upright pages (/Rotate == 0) : 62 of 160  (39%)
  native dpi classes:
     204 x 98   dpi    98 pages   71%   ITU-T G3 fax, STANDARD vertical
     204 x 196  dpi    20 pages   14%   ITU-T G3 fax, FINE vertical
     200 x 200  dpi    15 pages   11%   square-pixel scanner
     300 x 300  dpi     2 pages    1%   square-pixel scanner
      72 x 72   dpi     1 pages    1%   square-pixel scanner
     283 x 283  dpi     1 pages    1%   square-pixel scanner
```

🔴 **The corpus is faxes, and the standard has a name.** 71 % of pages are exactly **204 × 98 dpi** —
ITU-T Group 3 *standard* vertical resolution (203.2 × 97.8). Another 14 % are G3 *fine*. Only 11 % came off
a square-pixel scanner.

**Resolution is anisotropic, so reading quality is too.** 1 mm is **8.0 px horizontally but only 3.9 px
vertically**. A horizontal dimension line is resolved twice as well as a vertical one, and vertical JIS
callouts sit at 98 dpi — which is where OCR will fail hardest. That is independent support for Stage 2's
×3 crop upscale and its 90/270 orientation sweep.

**Rendering at 200 dpi is ~1:1 horizontally and a 2× vertical upsample.** It adds no vertical information.
The render is still right — it is what makes the pixels square, so a drilled hole is a circle again rather
than a 2:1 ellipse — but the vertical pixels are interpolated, so **hole-radius error stays anisotropic**
downstream. That is why `native_dpi_x/y` is recorded and not discarded.

**This corrects an earlier measurement.** A previous pass reported "median 148 dpi, 8.5 % distortion" from
`pdfplumber`. That mixed frames: it divides raw `srcsize` by a bbox expressed in **rotated** page space, and
61 % of these pages carry `/Rotate`. Re-measured from the image object's **matrix**, which gives the true
axis mapping — verified against `複雑/179-260302-3634-FD` page 1: matrix `a=858.35 d=1172.57`, no rotation
term, so 2432 px spans 858 pt → **204.0 dpi** and 1596 px spans 1173 pt → **98.0 dpi**. Spec §9.0 D2/D3 were
corrected to match.

**One bug found and fixed while printing this.** The dpi classifier checked the fax-fine band before the
square check, so every 200 × 200 scanner page was labelled *"ITU-T G3 fax, FINE vertical"*. 200 × 200 sits
inside that band; 204 × 196 is aspect 1.04 and is not square. Testing square first separates them, and
`test_dpi_label_calls_a_scanner_a_scanner_not_a_fax` pins all four classes.

---

Content-level orientation (a page whose `/Rotate` is 0 but whose scan is upside down, e.g. `F061_p01`) is
**deliberately not Stage 1's** — Stage 2 covers it with `orientations=0,90,180,270`. Stage 1 owns `/Rotate`.

---

## Gates

| Gate | Result |
|---|---|
| Unit tests | **44 passed** (`test_render` 6 · `test_corpus` 4 · `test_preprocess` 14 · `test_dual_ocr` 20) |
| Corpus files | **69** (30 easy + 26 standard + 13 complex) |
| Distinct content hashes | **68** |
| Pages rendered | **160** |
| Pages with vector path segments | **19** |
| Unrenderable / empty page sets | **0** |
| Wall clock | **69.0 s** (2026-09-17 re-run) |
| `page_01.png` present per drawing | **69** |
| Manifest `upright_applied` · `page_numbers` · `image_paths` | **69 / 69** drawings |

`stl/` was not walked. Filename-only grouping was not used (L-003): `633-260624-5554-HX-…` and `590-260702-9311-YK-…` appear in two tiers as different files.

---

---

## Code audit — 2026-09-17

Five defects found by reading the built module against the spec, each with a test that
fails without the fix.

| # | Defect | Why it mattered | Fix | Pinned by |
|---|---|---|---|---|
| 1 | The variant cache handed out **mutable** numpy arrays | §4.1 1b names two consumers — Stage 2's treatment grid and Stage 3's geometry. `pre.get("gray")[0,0] = 7` was proven to poison the cache for the other consumer: wrong geometry, no error, no trace | `array.setflags(write=False)` in `_variant`; a consumer that must mutate calls `.copy()` | `test_a_cached_variant_cannot_be_mutated_by_one_consumer` |
| 2 | Cache sized in **entries** (`maxsize=512`) | Measured **147.6 MB** of variants per real 3258×2385 fax page (`upscaled_3x` alone 69.9 MB). 512 entries ≈ **8 GB** resident — a corpus run OOMs the box | `CACHE_PAGES = 2`; entries derived as `CACHE_PAGES * len(VARIANTS)` | `test_cache_is_sized_in_pages_not_entries` |
| 3 | `cv2.imread` returns `None` instead of raising | The failure surfaced deep inside `cvtColor` as an opaque OpenCV error **naming no file** — §7A.4 says a failure is recorded, never swallowed, and never anonymous | `_decoded` / `_unreadable` raise `OSError` carrying the path | `test_an_unreadable_page_names_the_file` |
| 4 | `page_id` formatted from the same literal in **two** modules | Provenance (§7.1) cites pages by this id. Two independent format strings are one edit away from a silent drift between what Stage 1 wrote and what Stage 2 cites | The manifest carries `page_ids`; `dual_ocr._page_id` **reads** them | round-trip verified: **69 / 69** drawings match |
| 5 | Dead `from pathlib import Path` in `preprocess.py` | — | removed | — |

Re-verified after the later spec-name / restore / manifest pass: **40 tests pass**. The 2026-09-17 corpus re-run is 69 files / 160 pages / 19 vector / 0 empty / **69.0 s**, same duplicate pair.


---

## The content-orientation gap, and the design that failed — 2026-09-17

`/Rotate` is honoured, so a page that **declares** 90/180/270 renders upright; 98 of 160 pages are
corrected that way. What it cannot fix is a page whose `/Rotate` is 0 and whose **content** went into
the fax the wrong way up. The dataset report names one: `F061_p01`, *"Page scanned 180 degrees upside
down."* Stage 2 covers it for READING with its 0/90/180/270 sweep. **Geometry has no equivalent** —
`dimension_binding`'s "band above/below the outline" and §6.9's "a top view shares X" are simply wrong
on a turned sheet — so it has to be settled in Stage 1.

### What was built first, measured, and thrown away

An ink statistic: an upright sheet stacks ink into ROWS (baselines, horizontal dimension lines, a title
block of horizontal rules), so row-profile variance picks the axis; JIS puts the title block
bottom-right, so the corner ink imbalance breaks 0 from 180. Measured against **all 160 rendered pages,
every one already upright**, so the correct answer was known to be 0:

```
axis + polarity : 68 of 160 pages called NOT upright   (42% wrong)
axis alone      : 27 of 160                            (17% wrong)
row/col ratio   : p10 = 0.86 -- a tenth of KNOWN-upright pages score below 1
```

The three highest-margin "180°" pages were rendered and **looked at**: all three upright and perfectly
readable. The reason is worth keeping, because it is a property of this corpus and not of the method:
**these are faxed cover sheets and order forms, which are top-heavy** — a header block at the top and a
blank lower half — so the title-block-bottom-right assumption is inverted on exactly the pages that
dominate the dataset. Flipping the sign moves the errors onto the real JIS drawing sheets. Shipping it
would have corrupted every measured span on 17–42% of the corpus to fix one known page.

### What is built: which orientation can actually be READ

The page is offered to an OCR engine at each of the four rotations, and the winner is the `argmax` of
**confidence-weighted character yield**. On the two pages the ink statistic got wrong:

```
596-BIN   0deg 195 | 90deg 89 | 180deg 92 | 270deg 134   -> 0, by 45%
6536-NGN  0deg  87 | 90deg 45 | 180deg 40 | 270deg  63   -> 0, by 38%
```

Across the four pages it called 180, **recognition is 4/4 and the ink statistic 0/4.**

**This does not cross the trust boundary.** The rule is that a model may propose and may direct
attention, never be the source of a number. Nothing here takes a coordinate from the engine: it votes
among **four discrete frames** by how much of the page it can read, and the frame is then applied by
deterministic rotation. PaddleOCR is classical inference, so the same pixels return the same score —
the same determinism that lets §4.2 enumerate its grid instead of looping. No threshold: one `argmax`,
with a `margin` recorded beside it so a page decided by a hair is distinguishable from one decided by a
mile.

### Shape

`raster(source, out_dir, orient=reader)` · `raster_corpus(root, out, orient=…)` · `--orient-url`.
**With no reader Stage 1 holds no engine, measures nothing, turns nothing and costs nothing** — it
still runs with no plane at all. With one, the saved PNG is the upright page and `content_rotate` /
`content_margin` land on `PageRaster` and in the manifest, so provenance says whether uprightness came
from `/Rotate` or from the content.

Two mutants survived the first pass, both real test gaps now closed: the PDF path's recording was never
exercised (every orientation test used a PNG source), and "costs nothing" was asserted on the *output*
— but a reader invoked with `None` raises, is caught, and returns the identical 0° answer, so *skipped*
and *attempted and failed* were indistinguishable.


## Totals by tier

| Tier | Files | Notes |
|---|---|---|
| 簡単 / easy | 30 | includes KS-452 (3 pages, scan, segs=0) |
| 普通 / standard | 26 | includes 21-page NAM-HX-8687 and vector-heavy 7349 |
| 複雑 / complex | 13 | includes the byte-identical `900-… copy.pdf` pair |

**Duplicate (same sha256 `1913fa7b…`):**
`複雑/900-260624-TN-YO-57500001_0001 copy.pdf`
== `複雑/900-260624-TN-YO-57500001_0001.pdf`

---

## What the numbers mean

- **`pages`** is the renderer count, not a `/Type /Page` scan. Spec guessed ~160; this run is exactly 160.
- **`segs=0`** means the PDF is a scan (one image, no path objects). That is the usual customer fax. Stage 4 OpenCV will read those PNGs.
- **`segs>0`** means native CAD paths were in the file. This run found 19 such pages, mainly:
  - `7349-260625-9593-NAM-HX-CAD-Re_ 見積もり依頼.pdf` — 15 pages, ~5–6k segments each
  - `570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf` — 10733 + 1879
  - `7098-260302-1668-TN-…` — 634
  - `4117-260702-1322-NGN-CAD-Re_ 見積回答.pdf` — 214

---

## Full printed table (this run)

2026-09-17 re-run. Machine copy: `.dev-data/linear8/stage1/stage1_report.txt` and `stage1_manifest.json`.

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

Machine copy of the same run:

- `.dev-data/linear8/stage1/stage1_report.txt`
- `.dev-data/linear8/stage1/stage1_manifest.json`

---

## Verdict

Stage 1 did what it was asked: every one of the 69 files produced a page set at 200 dpi, none failed, the
known duplicate is visible, and scans vs native CAD are separated by `segs`. The page-identity record uses
the spec names (`page_number`, `image_path`, `page_id`) and reports **what the source actually held** — which is how the
corpus turned out to be faxes at 204 × 98 dpi.

**Stage 1 is complete against §4.1 and 1b.** Spec field names, `page_renderer.py`, restore variants, and a fresh 69-file manifest are in. linear8 **40 passed**. Restoration without weights is the empty set, by spec.

Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md).
