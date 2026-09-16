# Linear-8 Stage 1 report — raster of the 69 drawings

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Branch: `feat/linear8-pipeline`
Spec: [`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) Stage 1
Code: `projects/shinrai/factory/linear8/`

This is the measured Stage 1 run. Input is a drawing file. Output is page PNGs at 200 dpi plus a printed manifest. No OCR, no VLM, no CAD.

---

## Callable

```python
from pathlib import Path
from linear8 import raster, RasterStage

result = raster(Path("drawing.pdf"), Path("out/job"))
print(result.as_text())
# same thing:
result = RasterStage(dpi=200).run(Path("drawing.pdf"), Path("out/job"))
```

`RasterResult` fields: `source`, `pages` (`PageRaster`: index, path, width_px, height_px, dpi, vector_segments, rendered), `seconds`, `sha256`.

A PNG is a one-page set with empty `vector_segments`. A file that cannot render returns `pages=()`.

Corpus command used for this report:

```bash
cd projects/shinrai/factory/linear8
uv run pytest tests -q
uv run python -m linear8 --root "D:/Ansh Gupta/downloads/SHINRAI/cad_drawings" --out "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage1"
```

PNGs and JSON (gitignored): `.dev-data/linear8/stage1/{easy,standard,complex}/<stem>/page_XX.png`

---

## Gates

| Gate | Result |
|---|---|
| Unit tests | **7 passed** (`tests/test_render.py` + `tests/test_corpus.py`) |
| Corpus files | **69** (30 easy + 26 standard + 13 complex) |
| Distinct content hashes | **68** |
| Pages rendered | **160** |
| Pages with vector path segments | **19** |
| Unrenderable / empty page sets | **0** |
| Wall clock | **114.8 s** |
| `page_01.png` present per drawing | 30 + 26 + 13 = **69** |

`stl/` was not walked. Filename-only grouping was not used (L-003): `633-260624-5554-HX-…` and `590-260702-9311-YK-…` appear in two tiers as different files.

---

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

Exact stdout of `python -m linear8` on 2026-09-16. Copied from `.dev-data/linear8/stage1/stage1_report.txt`.

```
STAGE 1 RASTER  dpi=200
root: D:\Ansh Gupta\downloads\SHINRAI\cad_drawings
files=69  distinct_sha=68  pages=160  vector_pages=19  empty=0  seconds=114.8

TIER       PAGES  SIZE_PX                        SEGS    SEC  SHA8      FILE
standard       1  1695x2339                         0   0.75  3d972b25  013-260303-4586-HT-90210001_0001.pdf
standard       1  7306x5189                         0   4.68  4b248e3b  023-260625-3835-NAM-CAD-製作依頼(注番2253-001).pdf
standard       3  3268x2385;3264x2385;3262x2385  0;0;0   2.47  2227466b  029-260629-8570-SK-029_株式会社  インタ－パック_61660001_0001.pdf
standard       2  3425x2385;3400x2385             0;0   2.25  ae1f7f48  143-260302-5738-NGN-HX-87770001_0001.pdf
standard       9  1654x2338;1654x2338;1654x2338;3308x2338;3308x2338;3308x2338;3308x2338;3308x2338;3308x2338 0;0;0;0;0;0;0;0;0   7.92  d8eea49a  192-260302-792-DUY-192-サンエンジニアリング-DUY-RE_ 見積回答.pdf
standard       1  2339x1695                         0   0.44  bb8f6c11  204-260702-5870-SK-KS-204_株式会社  栄精機製作所_65790001_0001.pdf
standard       1  2333x1695                         0   0.51  3427d362  233-260519-9688-MH-74630001_0001.pdf
standard       4  1695x2358;1695x2358;1695x2358;2358x1695 0;0;0;0   1.61  b5f7170d  272-260625-4190-NAM-HX-CAD-272_坪井電機工業　株式会社_58340001_0001.pdf
standard       1  2338x1695                         0   0.58  ee5b935d  378-260624-5913-SK-378_日憲興業  株式会社_56480001_0001.pdf
standard       1  2319x1695                         0   0.43  fd280160  442-260302-3751-NGN-88510001_0001.pdf
standard       1  2323x1695                         0   0.40  183e0dec  442-260303-3756-BIN-442-90080001_0001.pdf
standard       2  3313x2338;3313x2338             0;0   1.47  42d4adc1  492-260702-742-HX-CAD-RE_ 見積依頼の件.pdf
standard       1  2339x1655                         0   0.47  aeffa574  5113-260702-372-NAM-CAD-【注文連絡No.pdf
standard       2  2358x1695;2358x1695             0;0   0.85  cefbe3b7  590-260106-100-KS-77370001_0001.pdf
standard       3  3325x2385;3325x2385;3325x2385  0;0;0   2.76  31928893  590-260302-8121-SK-55420001_0001.pdf
standard       2  3325x2385;2385x3325             0;0   1.70  a1e789b7  590-260303-8149-HX-89990001_0001.pdf
standard       1  2329x1695                         0   0.38  f6be70df  590-260629-TN-590_汎高圧工業株式会社_83220001_0001.pdf
standard       1  3325x2385                         0   0.80  6e7dfdc4  590-260630-DUY-590-汎高圧-FD-CAD-汎高圧工業株式会社_62350001_0001.pdf
standard       2  3325x2385;3325x2385             0;0   2.06  7b926751  590-260702-9311-YK-65670001_0001.pdf
standard       1  2358x1695                         0   0.57  afcdf6a3  590-260702-9315-SK-590_汎高圧工業株式会社_66110001_0001.pdf
standard      21  2347x1695;2345x1695;2347x1695;2349x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2347x1695;2345x1695;2347x1695;2347x1695;2345x1695;2345x1695;2347x1695 0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0   8.98  e1762955  633-260303-5455-NAM-HX-86870001_0001.pdf
standard       3  2345x1695;2345x1695;2345x1695  0;0;0   1.34  5275db7f  633-260702-5561-HX-CAD-633_有限会社　飯田製作所_65490001_0001.pdf
standard       1  1695x2364                         0   0.48  2f60b660  636-260302-4951－NAM-88690001_0001.pdf
standard       1  1695x2358                         0   0.36  729f55a1  692-260302-8245-NGN-55460001_0001.pdf
standard      15  3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339;3309x2339 5410;6135;5210;5360;6158;5233;5416;6143;5229;5413;6131;5209;5413;6134;5208  11.40  41b7f49b  7349-260625-9593-NAM-HX-CAD-Re_ 見積もり依頼.pdf
standard       2  1654x2339;1654x2339             0;0   1.42  83a9de4c  9423-260702-381-NAM--注文お願いいたします。（KDS什器）.pdf
easy           1  1695x2335                         0   0.32  9b07b2e8  054-260302-7031-DUY-DUY-88370001_0001.pdf
easy           1  1695x2331                         0   0.32  4f778edb  054-260625-7320-MH-CAD-054_株式会社エーケーアイメタル_58510001_0001.pdf
easy           1  3329x2385                         0   0.98  09851a45  074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf
easy           4  3325x2385;3325x2385;3325x2385;3325x2385 0;0;0;0   2.38  94de722d  074-260702-7131-NAM-CAD-074_大富精機  株式会社_66870001_0001.pdf
easy           2  3313x2339;3313x2339             0;0   2.29  0b35dc56  097-260710-2233-BIN-097-CAD-■発注書送付_RE_ ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1  3330x2385                         0   1.06  8baefb6f  143-260702-6003-CAD-143_熊谷理機工業　株式会社_66390001_0001.pdf
easy           1  1695x2298                         0   0.42  d1962a80  162-260701-940-BIN-162-CAD-162_株式会社 ゴガミ　八潮支店_65430001_0001.pdf
easy           2  1695x2339;1695x2339             0;0   0.85  ca48cfb7  182-260302-1823-NAM-88280001_0001.pdf
easy           1  2339x1695                         0   0.45  e5f304cf  225-260702-100-KS-225_株式会社　シマタカ_66230001_0001.pdf
easy           1  2339x1695                         0   0.57  ffebaffe  233-260402-9654-NGN-64350001_0001.pdf
easy           1  2341x1695                         0   0.44  d2bcb9ce  233-260409-9671-TN-82730001_0001.pdf
easy           5  2333x1695;2329x1695;2329x1695;2331x1695;2331x1695 0;0;0;0;0   2.49  470b71e5  233-260519-9689-TN-YO-69490001_0001.pdf
easy           2  1695x1145;1695x1137             0;0   0.46  ca998dcd  242-260625-3113-BIN-242-CAD-242_須賀電機  株式会社_58120001_0001.pdf
easy           1  1695x1154                         0   0.37  92630b05  242-260625-3114-MH-CAD-242_須賀電機  株式会社_58530001_0001.pdf
easy           1  2336x1695                         0   0.53  67e9b667  250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf
easy           1  2338x1695                         0   0.48  ea9b26c4  407-260624-1798-HX-CAD-407_（株）パウダリング・ジャパン_57970001_0001.pdf
easy           1  1695x2390                         0   0.52  029a3d8b  409-260702-393-NAM-409_有限会社フュージョン･エム_65630001_0001.pdf
easy           1  1654x2339                       214   0.28  b21068f0  4117-260702-1322-NGN-CAD-Re_ 見積回答.pdf
easy           1  1695x1443                         0   0.26  c0046ac6  432-260624-3030-HX-CAD-432_有限会社　藤原製作所_58030001_0001.pdf
easy           1  2319x1695                         0   0.74  714709cb  442-260624-3902-BIN-442-CAD-442_株式会社 丸共_58090001_0001.pdf
easy           3  1695x2358;1695x2358;1695x2358  0;0;0   1.50  b9908c15  452-260702-100-KS-452_株式会社 メタルマン_65980001_0001.pdf
easy           1  1695x2325                         0   0.45  3dacbf9f  544-260702-2504-BIN-544-CAD-544_有限会社　磐井技研_66550001_0001.pdf
easy           2  1654x2339;2339x1653          10733;1879   1.42  fc96aa8d  570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf
easy           1  1695x2358                         0   0.43  1269bb45  590-260625-9253-MH-590_汎高圧工業株式会社_58670001_0001.pdf
easy           1  1695x2315                         0   0.42  f98de9de  596-260702-3147-BIN-596-CAD-596_bero iron works_65800001_0001.pdf
easy           3  1695x2343;2343x1695;2343x1695  0;0;0   1.63  2a843d07  633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
easy           1  1695x2364                         0   0.46  a6a6dac7  636-260302-4948-NGN-88540001_0001.pdf
easy           1  1695x2339                         0   0.35  bc07a26a  6536-260302-1876-NGN-89790001_0001.pdf
easy           1  2339x1653                       634   0.29  5146cb5f  7098-260302-1668-TN-ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1  3282x2385                         0   0.95  54337186  900-260302-3246-HX-88470001_0001.pdf
complex        1  1695x2347                         0   0.44  653e8bc0  008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf
complex        3  3328x2369;3328x2369;3328x2369  0;0;0   2.56  0baa4261  029-260623-8555-SK-2586_0001.pdf
complex        3  3258x2385;3258x2385;3254x2385  0;0;0   3.68  a4d6a25e  179-260302-3634-FD-54070001_0001.pdf
complex        1  2337x1695                         0   0.61  849cb11b  233-260302-9595-HX-87490001_0001.pdf
complex        1  2385x3325                         0   1.19  0b314787  272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf
complex        1  1695x2390                         0   0.58  85b2142e  409-260702-392-NAM-409_有限会社フュージョン･エム_65650001_0001.pdf
complex        1  2385x3325                         0   0.97  1812a135  590-260624-9234-HX-MS-590_汎高圧工業株式会社_82400001_0001.pdf
complex        2  3325x2385;3325x2385             0;0   2.20  c765684b  590-260702-9311-YK-65670001_0001.pdf
complex        2  2343x1695;2343x1695             0;0   1.54  07d8d446  633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
complex        2  1695x2341;2343x1695             0;0   1.29  abcce098  633-260702-DUY-CAD-633_有限会社　飯田製作所_66010001_0001.pdf
complex        1  1695x2339                         0   0.72  ab29976d  669-260302-100-KS-89710001_0001.pdf
complex        7  3280x2385;3278x2385;3292x2385;3278x2385;3284x2385;3294x2385;3288x2385 0;0;0;0;0;0;0   9.58  1913fa7b  900-260624-TN-YO-57500001_0001 copy.pdf
complex        7  3280x2385;3278x2385;3292x2385;3278x2385;3284x2385;3294x2385;3288x2385 0;0;0;0;0;0;0   8.19  1913fa7b  900-260624-TN-YO-57500001_0001.pdf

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

Stage 1 did what it was asked: every one of the 69 files produced a page set at 200 dpi, none failed, the known duplicate is visible, and scans vs native CAD are separated by `segs`. Next stage in the spec is **Stage 4 ink** (OpenCV, no OCR), because Stage 3's ladder uses those clusters.
