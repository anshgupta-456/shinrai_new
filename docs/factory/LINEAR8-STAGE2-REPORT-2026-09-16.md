# Linear-8 Stage 2 report — Dual read of the 69 drawings

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Branch: `feat/linear8-pipeline`
Spec: [`LINEAR8-STAGE2-DOCUMENT-2026-09-16.md`](LINEAR8-STAGE2-DOCUMENT-2026-09-16.md)
> **Numbering note.** "Stage 2" here is **[Linear-8](LINEAR-8-PIPELINE-2026-09-16.md)** numbering, which is
> **superseded**. The spec of record is
> **[`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md)**, where this work is
> **part of **Stage 2 READ** — the dual-OCR half; region formation, the 24-treatment grid and consensus are also READ there and are not built**. The full stage mapping is in the LINEAR-8 banner. Build new work from the spec of record.
Code: `projects/shinrai/factory/linear8/linear8/dual_ocr.py`

This is the measured Stage 2 run. Input is Stage 1 page PNGs. Output is two labelled `Read` sets in that PNG's pixels. No merge, no millimetres, no VLM, no CAD.

Unlimited-OCR was the kill switch (`http://127.0.0.1:1`). That is absence, not a fake second engine: `uocr=()`, `engines_answered=("paddle",)` on every drawing.

---

## Callable

```python
from pathlib import Path
from linear8 import dual_read, DualReadStage, raster

stage1 = raster(Path("drawing.pdf"), Path("out/job"))   # RasterResult
result = dual_read(stage1, paddle_url="http://192.168.30.206:8829")
print(result.as_text())
# same thing:
result = DualReadStage(paddle_url="http://192.168.30.206:8829").run(stage1)
```

`DualReadResult` fields: `source`, `sha256` (carried from Stage 1), `pages`, `paddle`, `uocr`, `engines_answered`, `seconds`.

A missing engine is `()`. A blank page that returns `{results: []}` still answered. There is no `ocr_text` field (K-034).

Corpus command used for this report (existing Stage 1 PNGs, not re-rastered):

```bash
cd projects/shinrai/factory/linear8
uv run pytest tests -q
uv run python -m linear8.dual_ocr \
  --from "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage1-recheck" \
  --out  "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage2" \
  --paddle-url "http://192.168.30.206:8829"
```

JSON (gitignored): `.dev-data/linear8/stage2/{easy,standard,complex}/<stem>/reads.json`

---

## Gates

| Gate | Result |
|---|---|
| Unit tests | **18 passed** (7 Stage 1 + 11 Stage 2) |
| Corpus files | **69** (30 easy + 26 standard + 13 complex) |
| Pages posted | **160** (same as Stage 1) |
| Pages answered / `page_errors` | **not on this run** — instrument added after; a re-run prints them |
| `reads.json` per drawing | **69** (under `stage2/`, never next to the Stage 1 PNG) |
| Paddle answered | **69 / 69** (`engines_answered=("paddle",)`) |
| UOCR answered | **0 / 69** — sidecar still kill-switched (Stage 0b) |
| Both / one / none | **0 / 69 / 0** |
| Paddle items | **12 784** |
| Paddle chars | **51 377** |
| UOCR items / chars | **0 / 0** |
| Concatenated `ocr_text` | **none** — field absent on `DualReadResult` and on every `reads.json` |
| Empty drawings (paddle_n=0) | **0** |
| Wall clock | **2815.5 s** (~47 min) |

`stl/` was not walked. Filename-only grouping was not used (L-003): the two-tier twins and the byte-identical `900-… copy.pdf` pair are separate rows.

---

## Totals by tier

| Tier | Files | Pages | Paddle n | Paddle chars | UOCR n | Answered |
|---|---|---|---|---|---|---|
| 簡単 / easy | 30 | 45 | 2 694 | 10 837 | 0 | paddle |
| 普通 / standard | 26 | 83 | 6 779 | 28 485 | 0 | paddle |
| 複雑 / complex | 13 | 32 | 3 311 | 12 055 | 0 | paddle |
| **all** | **69** | **160** | **12 784** | **51 377** | **0** | **one=69** |

**Sparse / dense:**

- fewest: `7098-260302-1668-TN-…` (web form) — 11 items, 30 chars, 1 page
- most: `633-260303-5455-NAM-HX-86870001_0001.pdf` — 2 270 items, 10 562 chars, 21 pages (~610 s)

**Duplicate (same Stage 1 sha256 `1913fa7b…`):** both `複雑/900-260624-TN-YO-57500001_0001.pdf` and its `copy.pdf` returned **684 / 2 382** — same bytes, same read.

---

## What the numbers mean

- **`PADDLE_N` is items, not characters.** A title block line is one item; a `3.2t` callout is another. Do not compare either number to a verify score (L-018).
- **`PADDLE_CHARS` is the yield instrument.** 51 377 characters across 160 pages is a real read. UOCR 0 is recorded as 0, not as a silent skip.
- **One engine answering is a valid Dual read.** It is not the Dual-read *product*. Disagreement needs both. 0b is still required before Stage 3 can pair.
- **Paddle still transliterates Latin at high confidence.** That is why the second engine exists. On this run, KS-452 (easy, 3 pages, 310 items / 1 555 chars) returned `穴は13％` for `穴は13φ`, and gauge-like fragments `ｔ３２こ伸け` / `も32` / `ｔ２、３` against a sheet that states `t3.2`. KS-225 (easy, 85 / 285) matches the one-file demo and is the same class of garble (`J8!`, `4-44+ーL-`, `SUS+W`). Nothing in Stage 2 "fixes" those strings — they stay labelled `paddle`.
- **Per-page fail-soft held.** 160 pages, 0 drawings with `answered=()`. A failed page would have kept the others; it did not have to fire.
- **Serial across drawings, concurrent across engines.** Only Paddle POSTed. Average ~41 s/drawing; the 21-page NAM and 15-page 7349 dominate the clock.

---

## Full printed table (this run)

Exact stdout of `python -m linear8.dual_ocr --from …` on 2026-09-16. Copied from `.dev-data/linear8/stage2/stage2_report.txt`.

```
STAGE 2 DUAL READ
from: D:\Ansh Gupta\downloads\SHINRAI\.dev-data\linear8\stage1-recheck
files=69  pages=160  paddle_n=12784  paddle_chars=51377  uocr_n=0  uocr_chars=0  both=0  one=69  none=0  seconds=2815.5

TIER       PAGES  PADDLE_N  PADDLE_CHARS  UOCR_N  UOCR_CHARS  ANSWERED          FILE
standard       1        59           211       0           0  paddle            013-260303-4586-HT-90210001_0001.pdf
standard       1        23            67       0           0  paddle            023-260625-3835-NAM-CAD-製作依頼(注番2253-001).pdf
standard       3       244           882       0           0  paddle            029-260629-8570-SK-029_株式会社  インタ－パック_61660001_0001.pdf
standard       2       170           612       0           0  paddle            143-260302-5738-NGN-HX-87770001_0001.pdf
standard       9       795          3518       0           0  paddle            192-260302-792-DUY-192-サンエンジニアリング-DUY-RE_ 見積回答.pdf
standard       1        58           197       0           0  paddle            204-260702-5870-SK-KS-204_株式会社  栄精機製作所_65790001_0001.pdf
standard       1        47           150       0           0  paddle            233-260519-9688-MH-74630001_0001.pdf
standard       4       333          1217       0           0  paddle            272-260625-4190-NAM-HX-CAD-272_坪井電機工業　株式会社_58340001_0001.pdf
standard       1        55           237       0           0  paddle            378-260624-5913-SK-378_日憲興業  株式会社_56480001_0001.pdf
standard       1       111           462       0           0  paddle            442-260302-3751-NGN-88510001_0001.pdf
standard       1        23            58       0           0  paddle            442-260303-3756-BIN-442-90080001_0001.pdf
standard       2       191           668       0           0  paddle            492-260702-742-HX-CAD-RE_ 見積依頼の件.pdf
standard       1        52           207       0           0  paddle            5113-260702-372-NAM-CAD-【注文連絡No.pdf
standard       2       119           404       0           0  paddle            590-260106-100-KS-77370001_0001.pdf
standard       3       253           977       0           0  paddle            590-260302-8121-SK-55420001_0001.pdf
standard       2       127           449       0           0  paddle            590-260303-8149-HX-89990001_0001.pdf
standard       1        81           303       0           0  paddle            590-260629-TN-590_汎高圧工業株式会社_83220001_0001.pdf
standard       1       114           491       0           0  paddle            590-260630-DUY-590-汎高圧-FD-CAD-汎高圧工業株式会社_62350001_0001.pdf
standard       2       206           710       0           0  paddle            590-260702-9311-YK-65670001_0001.pdf
standard       1        49           153       0           0  paddle            590-260702-9315-SK-590_汎高圧工業株式会社_66110001_0001.pdf
standard      21      2270         10562       0           0  paddle            633-260303-5455-NAM-HX-86870001_0001.pdf
standard       3       317          1520       0           0  paddle            633-260702-5561-HX-CAD-633_有限会社　飯田製作所_65490001_0001.pdf
standard       1        63           305       0           0  paddle            636-260302-4951－NAM-88690001_0001.pdf
standard       1        95           307       0           0  paddle            692-260302-8245-NGN-55460001_0001.pdf
standard      15       834          3538       0           0  paddle            7349-260625-9593-NAM-HX-CAD-Re_ 見積もり依頼.pdf
standard       2        90           280       0           0  paddle            9423-260702-381-NAM--注文お願いいたします。（KDS什器）.pdf
easy           1        30           131       0           0  paddle            054-260302-7031-DUY-DUY-88370001_0001.pdf
easy           1        26           104       0           0  paddle            054-260625-7320-MH-CAD-054_株式会社エーケーアイメタル_58510001_0001.pdf
easy           1        24           127       0           0  paddle            074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.pdf
easy           4       144           403       0           0  paddle            074-260702-7131-NAM-CAD-074_大富精機  株式会社_66870001_0001.pdf
easy           2       255           944       0           0  paddle            097-260710-2233-BIN-097-CAD-■発注書送付_RE_ ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1        71           241       0           0  paddle            143-260702-6003-CAD-143_熊谷理機工業　株式会社_66390001_0001.pdf
easy           1        44           220       0           0  paddle            162-260701-940-BIN-162-CAD-162_株式会社 ゴガミ　八潮支店_65430001_0001.pdf
easy           2       138           585       0           0  paddle            182-260302-1823-NAM-88280001_0001.pdf
easy           1        85           285       0           0  paddle            225-260702-100-KS-225_株式会社　シマタカ_66230001_0001.pdf
easy           1        39           139       0           0  paddle            233-260402-9654-NGN-64350001_0001.pdf
easy           1        52           156       0           0  paddle            233-260409-9671-TN-82730001_0001.pdf
easy           5       188           699       0           0  paddle            233-260519-9689-TN-YO-69490001_0001.pdf
easy           2       128           502       0           0  paddle            242-260625-3113-BIN-242-CAD-242_須賀電機  株式会社_58120001_0001.pdf
easy           1        53           218       0           0  paddle            242-260625-3114-MH-CAD-242_須賀電機  株式会社_58530001_0001.pdf
easy           1        37           146       0           0  paddle            250-260625-969-BIN-250-CAD-250_鈴木缶機工業株式会社_82640001_0001.pdf
easy           1        28           101       0           0  paddle            407-260624-1798-HX-CAD-407_（株）パウダリング・ジャパン_57970001_0001.pdf
easy           1        76           383       0           0  paddle            409-260702-393-NAM-409_有限会社フュージョン･エム_65630001_0001.pdf
easy           1        63           108       0           0  paddle            4117-260702-1322-NGN-CAD-Re_ 見積回答.pdf
easy           1        41           171       0           0  paddle            432-260624-3030-HX-CAD-432_有限会社　藤原製作所_58030001_0001.pdf
easy           1        51           227       0           0  paddle            442-260624-3902-BIN-442-CAD-442_株式会社 丸共_58090001_0001.pdf
easy           3       310          1555       0           0  paddle            452-260702-100-KS-452_株式会社 メタルマン_65980001_0001.pdf
easy           1        71           233       0           0  paddle            544-260702-2504-BIN-544-CAD-544_有限会社　磐井技研_66550001_0001.pdf
easy           2       161           803       0           0  paddle            570-260302-4566-YK-制作依頼 KN-RK20260227-1.pdf
easy           1        53           207       0           0  paddle            590-260625-9253-MH-590_汎高圧工業株式会社_58670001_0001.pdf
easy           1        64           283       0           0  paddle            596-260702-3147-BIN-596-CAD-596_bero iron works_65800001_0001.pdf
easy           3       293          1224       0           0  paddle            633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
easy           1        42           191       0           0  paddle            636-260302-4948-NGN-88540001_0001.pdf
easy           1        36           120       0           0  paddle            6536-260302-1876-NGN-89790001_0001.pdf
easy           1        11            30       0           0  paddle            7098-260302-1668-TN-ご相談・お見積もりフォームからのお問い合わせ.pdf
easy           1        80           301       0           0  paddle            900-260302-3246-HX-88470001_0001.pdf
complex        1       137           509       0           0  paddle            008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.pdf
complex        3       268           978       0           0  paddle            029-260623-8555-SK-2586_0001.pdf
complex        3       420          1504       0           0  paddle            179-260302-3634-FD-54070001_0001.pdf
complex        1        61           193       0           0  paddle            233-260302-9595-HX-87490001_0001.pdf
complex        1        95           290       0           0  paddle            272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.pdf
complex        1        63           304       0           0  paddle            409-260702-392-NAM-409_有限会社フュージョン･エム_65650001_0001.pdf
complex        1       214           801       0           0  paddle            590-260624-9234-HX-MS-590_汎高圧工業株式会社_82400001_0001.pdf
complex        2       206           710       0           0  paddle            590-260702-9311-YK-65670001_0001.pdf
complex        2       222           948       0           0  paddle            633-260624-5554-HX-CAD-633_有限会社　飯田製作所_57720001_0001.pdf
complex        2       180           811       0           0  paddle            633-260702-DUY-CAD-633_有限会社　飯田製作所_66010001_0001.pdf
complex        1        77           243       0           0  paddle            669-260302-100-KS-89710001_0001.pdf
complex        7       684          2382       0           0  paddle            900-260624-TN-YO-57500001_0001 copy.pdf
complex        7       684          2382       0           0  paddle            900-260624-TN-YO-57500001_0001.pdf
```

Machine copy of the same run:

- `.dev-data/linear8/stage2/stage2_report.txt`
- `.dev-data/linear8/stage2/stage2_manifest.json`

---

## Verdict

Stage 2 did what this increment asked: every one of the 69 Stage 1 page sets was posted to 206 Paddle (`:8829`), every drawing answered, the two texts were never concatenated, and UOCR is an empty column printed as empty.

What is still not Dual-read *product*: Unlimited-OCR (Stage 0b). Until that sidecar answers, there is no disagreement to arbitrate.

Next Linear-8 stage that does not need 0b: **Stage 4 ink**. Next that needs 0b: re-run this corpus with `--uocr-url` pointed at a live `?grounding=true`, then Stage 3.
