# Linear-8 Stage 2 — Dual read

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Branch: `feat/linear8-pipeline`
Prior: [`LINEAR8-STAGE0-REPORT-2026-09-16.md`](LINEAR8-STAGE0-REPORT-2026-09-16.md) · [`LINEAR8-STAGE1-REPORT-2026-09-16.md`](LINEAR8-STAGE1-REPORT-2026-09-16.md)

## Spec of record

**[`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) governs the programme.**
[`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) is its predecessor and is **superseded
on structure**: 9 stages, not 8, and it is the only one carrying the dataset reconciliation (§9.0.3) — the
**CAM parametric record set as the primary target**, colour annotations, freehand producers, bundle
segmentation, parametric templates, and the §7A runtime spine. Build to LINEAR-8 alone and the programme
aims at STEP-as-primary, which §9.0.3 R1 showed is the wrong output.

**Stage numbering in this document is LINEAR-8's, deliberately, and it does not match the spec of record:**

| Here (LINEAR-8) | DRAWING-PIPELINE-SPEC |
|---|---|
| 1 Raster | 1 RENDER |
| **2 Dual read** ← this document | **2 READ** (dual OCR **+ region formation + the 24-treatment grid + consensus**) |
| 3 Arbitrate | — folded into READ |
| 4 Ink | 3 MEASURE |

So this document implements a **deliberately narrower Stage 2** than the spec of record: two full-page reads,
nothing fused. Region formation (§2d), the treatment grid (§2c) and consensus stay out, and land in
Arbitrate. That is a sequencing choice, not a disagreement — two labelled full-page reads is a cleaner first
increment, and the grid is worthless until both engines answer (0b). The deferral is itemised in
*What Stage 2 does not do*.

**When Arbitrate is written it must be written against the spec of record**, which removed IoU-threshold
pairing in favour of ink-cluster region identity (§2d). Do not carry LINEAR-8's pairing forward.

This is the Stage 2 working document. Stage 2 **is built**. Measured run: [`LINEAR8-STAGE2-REPORT-2026-09-16.md`](LINEAR8-STAGE2-REPORT-2026-09-16.md) — 69 files, 160 pages, paddle 12 784 / 51 377, uocr 0 / 0, both=0 one=69 none=0. Input is Stage 1 page PNGs. Output is **two labelled `Read` sets** in the same page-pixel space. No merge, no discard, no millimetres, no VLM, no CAD.

Stage 3 (Arbitrate) reads these two sets. Stage 4 (Ink) does not — it runs on the same PNGs with no OCR input, concurrently.

---

## Why two

One engine cannot tell you it is wrong.

PaddleOCR-japan does not read Latin. It **transliterates** it, at high confidence. Measured on the live engine 2026-09-15: `3.2t` returns as `3.2ł`, and that `t` is the extrude height. Unlimited-OCR is generative and can smooth a number into a plausible neighbour. Neither failure is visible from inside the engine that made it. It is visible from outside, as **disagreement**.

That is the other half of **K-034**. Today the doc-lane markdown is concatenated into chunk 0 with the garbled OCR, and every number-miner reads both with no way to tell them apart. Stage 2 keeps the two texts **separate and labelled**. Agreement is Stage 3's job. Concatenation is not a Stage 2 output.

---

## Callable

```python
from linear8 import dual_read, DualReadStage, raster

stage1 = raster(source, out_dir)                # RasterResult
result = dual_read(stage1)                      # RasterResult in, not a page tuple
print(result.as_text())
# same thing:
result = DualReadStage(paddle_url=..., uocr_url=...).run(stage1)
```

One drawing's **`RasterResult`** in. Two `Read` tuples out. A missing engine is an empty tuple, not a
skipped stage.

**Why `RasterResult` and not `tuple[PageRaster, ...]`.** `PageRaster` carries `index · path · width_px ·
height_px · dpi · vector_segments · rendered` — and **no `source`**. `source` and `sha256` live on
`RasterResult`. A `dual_read(pages)` signature cannot populate `DualReadResult.source`, so it takes the
Stage 1 result whole. `sha256` comes along for free and is the content-addressed cache key a later stage
needs; Stage 2 itself only reads `pages`.

Corpus (after Stage 1 has written the PNGs):

```bash
cd projects/shinrai/factory/linear8
uv run pytest tests/test_dual_ocr.py -q
uv run python -m linear8.dual_ocr \
  --from "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage1" \
  --out  "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage2"
```

JSON and the printed table (gitignored): `.dev-data/linear8/stage2/{easy,standard,complex}/<stem>/reads.json`

---

## Data contract

From the Linear-8 spec §4, one row per detected string:

```
Read { engine, page, bbox_px, text, confidence|null }
```

| Field | Meaning |
|---|---|
| `engine` | `"paddle"` or `"uocr"` — the label K-034 is missing today |
| `page` | Stage 1 1-based index |
| `bbox_px` | `[x0, y0, x1, y1]` in **that page PNG's pixels**, top-left origin |
| `text` | the engine's own string, untranslated, un-normalised |
| `confidence` | Paddle's score; Unlimited-OCR has none → `null` |

```python
Read(
    engine: str,                 # "paddle" | "uocr"
    page: int,                   # 1-based
    bbox_px: tuple[float, float, float, float],
    text: str,
    confidence: float | None,
)

DualReadResult(
    source: Path,                # carried from RasterResult.source
    sha256: str,                 # carried from RasterResult.sha256 — the cache key
    pages: tuple[PageRaster, ...],
    paddle: tuple[Read, ...],    # all pages, labelled paddle
    uocr: tuple[Read, ...],      # all pages, labelled uocr
    engines_answered: tuple[str, ...],  # who returned HTTP success on at least one page
    engine_status: tuple[tuple[str, str], ...],     # (engine, answered|absent_by_config|errored)
    page_errors: tuple[tuple[int, str, str], ...],  # (page, engine, reason) -- the POST failed
    items_dropped: tuple[tuple[int, str, str], ...],# (page, engine, reason) -- the ITEM was unusable
    seconds: float,
)
```

`engines_answered` is who **completed at least one page**, not who found text. A blank page that returns `{results: []}` still answered. A kill-switch URL is absence — that engine's tuple is `()` and `page_errors` stays empty. An HTTP failure records **which** status: `HTTP 500 Internal Server Error at <url>` — a 500 is the engine choking on this page, a 404 a wrong endpoint, a 413 a page too large, and raising the bare URL made all of them the same constant string. A connection refusal or 5xx on a page is a **recorded** failure: that page contributes nothing from that engine, the other pages are kept, and `(page, engine, reason)` lands in `page_errors`, `as_text()`, and `reads.json`. §7A.4: a failure is always recorded, never swallowed.

**An item Stage 2 cannot store is recorded, never merely skipped.** `items_dropped` carries `(page, engine, reason)` for every item an engine RETURNED that did not become a `Read`. This closes the one way this stage could report a clean run having read nothing: a 200 OK whose item schema drifted raises no HTTP error, so `page_errors` stays `0` and `engine_status` stays `answered`, and the only trace was a yield of zero — which is also exactly what a genuinely blank corpus looks like (**L-018**, in the stage that owns yield).

A UOCR item is kept only when `coord_space == "norm_999"`. That is the sidecar's contract: the field names the **source** space (0–999) and the values are already **page pixels**. Missing or any other label means Stage 2 does not know the space, so the item is dropped rather than stored as `bbox_px`. That is the same class of silent bbox corruption `imageprep.py` warns about. It does not convert. It does not guess.

Nothing is merged. The two tuples may overlap, disagree, or one may be empty. Stage 3 pairs them.

---

## Engines

Both, every page, always. Same PNG bytes. Concurrent at the drawing (two HTTP calls per page), serial across drawings (the model plane is single-slot; OCR on 206 is shared).

| Engine | Call | Returns | Coordinate space |
|---|---|---|---|
| **PaddleOCR-jpn** | `POST {FACTORY_DIRECT_OCR_URL}/ocr` multipart `file` + `language=auto` + `orientations=0,90,180,270` | `{results: [{text, bbox, confidence, polygon}]}` | caller image pixels (`rescale_items` after detector fit) |
| **Unlimited-OCR 3B** | `POST {origin}/v1/parse?grounding=true` multipart `file` | `{markdown, items: [{text, bbox, label, page, coord_space}]}` | Stage 0: 0–999 over the PNG, already converted to page px |

`origin` is the sidecar host, with `/v1` or `/v1/parse` stripped if the env already carries them. Stage 2 posts **both engines at once** (`ThreadPoolExecutor(2)`). A base of `http://host:9011/v1` must not become `/v1/v1/parse`.

Paddle's `language=auto` stays. It is the measured JA-primary + one upright Latin re-read when the page reads non-Japanese. Do not set `japan`.

**Orientations are `0,90,180,270` — 180 included.** An earlier draft of this document said `0,90,270` and
justified it with *"without it a JIS vertical `660` comes back `099`"*. That example is wrong for that list:
`660` → `099` is a **180° flip**, not a 90/270 one. Vertical JIS text needs 90/270; an upside-down page
needs 180, and 180 was missing.

It is not academic, and Stage 1 does not cover it. `page.render()` honours `/Rotate`, so the **8 pages that
declare `/Rotate 180`** come out upright — that part is correct, and `get_rotation()` is used only to map
vector segments, not the raster. What Stage 1 does **not** correct is a page whose `/Rotate` is 0 but whose
**content** was scanned upside down. The dataset report names one: `F061_p01`, *"Page scanned 180 degrees
upside down."* Without 180 in the sweep that page gets no correct pass at all.

Two ways to close it and only one belongs to Stage 2: put `180` in the sweep (one form field, four passes
instead of three, and the orientation folding already un-rotates and re-boxes each pass), or give Stage 1 a
content-orientation detector. **Stage 2 takes the form field.** Stage 1 keeps `/Rotate`; Stage 2 covers the
content.

Unlimited-OCR default `/v1/parse` (no `items`) is **not** Stage 2. Corporate and Education stay on that default. Factory Dual read is `?grounding=true` only. Stage 0 already parses tags and maps boxes; Stage 2 does not re-implement that.

Kill switch: `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:1` (live on 206 today) is absence. Do not POST. `uocr=()`, `engines_answered` omits `"uocr"`.

---

## One coordinate space

Stage 1 guarantees the file. Both engines see that PNG.

- Paddle: `imageprep.fit_for_detector` resizes for det 2880, then `rescale_items` maps boxes **back** to the caller. `orientation.py` un-rotates a 90/270 pass before that rescale. The `/ocr` response is already page pixels.
- Unlimited-OCR: boxes are **0–999 over the page the caller sent**, converted with `x / 999 * width` (`grounding.norm_999_to_page_px`). They are not pixels on the internal 1024 resize. `coord_space=norm_999` is how the sidecar says so. Stage 2 **reads that field** and keeps the item only when the label is exactly `norm_999`; any other value or a missing field is dropped. Stage 0 overlay fixture already mutation-proved a Y-flip.

A Stage 2 test that feeds a known PNG and a stubbed engine must assert the box is in **that PNG's** width/height, not in 0–999 and not in 1024.

---

## Absence is an empty collection

| What happened | `paddle` | `uocr` | `engines_answered` | `page_errors` |
|---|---|---|---|---|
| Both HTTP 200 | the reads | the reads | `("paddle", "uocr")` | `()` |
| UOCR down / kill-switch | the reads | `()` | `("paddle",)` | `()` — absence, not a failure |
| Paddle 5xx on every page | `()` | the reads | `("uocr",)` | `(page, "paddle", reason)` per page |
| One page 5xx, others 200 | the other pages | as answered | still the engine | that page + engine + reason |
| Both down | `()` | `()` | `()` | every posted page × engine |
| Page has no text | `()` for that page | `()` for that page | still answered | `()` |

Iterating an empty set is not a decision. Dual read still ran.

---

## What Stage 2 does not do

These belong later, or nowhere:

| Not here | Where |
|---|---|
| Pairing, IoU, agreement, the 3-rung ladder, Dimension Ledger | **Stage 3** Arbitrate |
| 24-treatment grid (CLAHE, ESRGAN, ×3 crops, …) in [`DRAWING-PIPELINE-SPEC`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.2c | **Stage 3**, if at all — Linear-8 Stage 2 is two full-page reads, not a treatment menu |
| Full-width / `Φ`→`φ` normalisation | Stage 3, on copies; Stage 2 keeps `text` as the engine wrote it |
| Concatenating the two strings into one blob | never (K-034) |
| OpenCV, ink clusters, millimetres | Stage 4 / 5 |
| Qwen / Tailscale VLM | Stage 6 |
| Translating `面取り` | never before interpretation |

---

## Two-server wiring (this lab)

Stage 2 does **not** call the Tailscale VLM. OCR stays on 206. Vision (`shinrai` @ `:8443`) is Stage 6.

| Service | Where | Stage 2 uses it |
|---|---|---|
| PaddleOCR | 206 `:8829` — **healthy 2026-09-16** | yes |
| Unlimited-OCR | not up; factory.env `http://127.0.0.1:1` | no — empty set until 0b |
| ingest | 206 `:8209` | no (Stage 2 POSTs the PNG itself) |
| `td-api` | 206 `:8420`, image unchanged | no |
| Gemma `shinrai` | `https://ai-ws.tail6d4e59.ts.net:8443/v1` | no |

A first corpus pass with only Paddle is a valid Dual read: `engines_answered=("paddle",)`, UOCR column empty, printed as such. It is not a fake second engine. It is also not the Dual-read *product* — disagreement needs both.

**0b still required for two engines.** Parser and overlay exist (Stage 0, 15/15). Live sidecar prove `ops/unlimited-ocr-grounding-prove.py` is **exit 2** on this laptop (`:9011` refused) and 206 has the kill switch. Rebuild `shinrai-unlimited-ocr` with `grounding.py` in the image, point `SHINRAI_UNLIMITED_OCR_URL` at it (never `:1`), re-run the prove, then re-run Stage 2.

---

## Concurrent with Stage 4

Linear-8 §3: Stage 4 needs no OCR; Stage 3 needs Stage 4's ink clusters **and** Stage 2's two `Read` sets. Wall clock: 2 ∥ 4 after Stage 1. Data dependency: 3 waits for both.

Do not block Dual read on Ink, or Ink on Dual read.

Build-order note in the spec (§11 row 2 then 3) puts **Ink before Dual read in the source tree** because Stage 3's tests need clusters. Dual read itself has no cluster input. This document does not start Stage 4.

---

## File map

| Path | Responsibility |
|---|---|
| `linear8/types.py` | add `Read`, `DualReadResult` |
| `linear8/dual_ocr.py` | Stage 2 callable + HTTP + corpus printer |
| `linear8/__init__.py` | export `dual_read`, `DualReadStage`, `Read`, `DualReadResult` |
| `tests/test_dual_ocr.py` | stubbed HTTP; boxes in page px; absence → empty; labels preserved |
| `.dev-data/linear8/stage2/` | 69-run output (gitignored) |

HTTP is the only I/O. Do not import Paddle or the Unlimited-OCR torch stack into `linear8/`. Stage 0 `parse_items` is already inside the sidecar; Dual read consumes `items`.

`linear8/` stays a total-function tree: no `if` / `elif` / ternary / `while` / `break` / `continue` outside the declared allowlist (schema validation and `max`). Engine dispatch is a **map** of URL → reader, missing URL → empty tuple.

---

## Gates (to print on the 69)

Stage 1 already measured: **69 files · 68 hashes · 160 pages · 0 empty**. Dual read walks those 160 PNGs, not the PDFs.

| Gate | Pass means |
|---|---|
| Unit tests | stub Paddle + stub UOCR → two labelled sets; one stub 5xx → that set `()` **and** `page_errors`; bbox inside PNG width/height; kill-switch URL never POSTed; UOCR item without `coord_space=norm_999` is not kept |
| Corpus files | **69** (same stems as Stage 1) |
| Pages posted | **160** |
| Posts answered | `posts − page_errors`, where **`posts` = pages × engines actually posted to**. An absent engine posts nothing, so a kill-switched run reports `posts=0`, not full coverage. The earlier `pages_answered` ("pages with no `page_errors` entry") called every page answered when **both** engines were switched off, and called a page unanswered when one engine failed and the other read it fine |
| Items dropped | **0** on a clean run. Non-zero means an engine returned items Stage 2 could not store — a schema drift, or a UOCR box in an unknown coordinate space |
| `page_errors` | **0** on a clean run; a 5xx is a row, never a quieter char count |
| `page_01` has a reads.json | 69 |
| Paddle `engines_answered` | `"paddle"` on every page while `:8829` is up |
| UOCR `engines_answered` | `"uocr"` only after 0b is green; else the column is empty and the report says so |
| Characters | print `paddle_chars` and `uocr_chars` **separately** (L-018: a score without yield is the wrong instrument) |
| Merge | zero — no concatenated `ocr_text` field |
| Empty drawings | allowed; not a failure |

Print per drawing:

```
TIER  PAGES  POSTS  ERR  DROP  PADDLE_N  PADDLE_CHARS  UOCR_N  UOCR_CHARS  ANSWERED  FILE
```

`POSTS` is `answered/attempted` for that drawing. `ERR` and `DROP` are per drawing, so a
sheet that lost a page is visible in its own row and not only in the totals line.

Totals: files, pages, posts, posts_answered, page_errors, items_dropped, engine status counts, paddle items + chars, uocr items + chars, drawings where both answered, where one answered, where none answered, seconds.

Do not compare those counts to a verify score. Dual read does not verify.

---

---

## Code audit — 2026-09-17

Three defects found by reading the built module against this document and spec §4.2,
each proven on the running code before it was fixed, and each pinned by a test that was
**mutation-proved red** against the reverted line.

| # | Defect | Proof | Fix | Pinned by |
|---|---|---|---|---|
| 1 | An item the engine **returned** and Stage 2 could not store was dropped in silence | Fed a 200 OK whose item said `score` instead of `confidence`: `paddle_n=0`, `page_errors=()`, `engine_status=answered`. A totally blind run and a genuinely blank corpus print **identically** — **L-018**, inside the stage that owns yield | `items_dropped: (page, engine, reason)` on the result, in `as_text()`, in `reads.json`, and totalled per drawing in the report | `test_a_schema_drift_is_not_a_blank_corpus` · `test_a_uocr_item_in_an_unknown_space_says_so` |
| 2 | Every HTTP failure recorded the **same constant string** | A 500 and a 404 both recorded `ConnectionError: http://…/ocr`. The status was on `__cause__` and never read, so the `reason` in `(page, engine, reason)` named nothing | `ConnectionError(f"HTTP {code} {reason} at {url}")` | `test_an_http_failure_records_which_status` (drives the real `_http_post`; an earlier draft of this test rebuilt the formatting in its own stub and passed against reverted code) |
| 3 | `pages_answered` counted pages, not posts | With **both** engines switched off, nothing was posted and the report still said `pages_answered=2` of 2. With Paddle reading page 1 and UOCR failing it, that page counted as **un**answered although one engine read it | `posts` = pages × engines actually posted to; `posts_answered = posts − page_errors`. A kill-switched run now reports `posts=0`, not full coverage | `test_coverage_counts_posts_not_pages` |

All three are the same defect class: **the instrument could not tell "nothing was there" from
"nothing was looked at"** — the distinction `engine_status` was added for, applied to items and
to coverage as well as to engines.

Also closed in this pass: the printed row now carries `POSTS ERR DROP` per drawing, so a sheet
that lost a page is visible in its own row and not only in the totals line; the corpus manifest
carries per-drawing `status`.

**Not changed, and deliberately:** this stage still implements the narrower Stage 2 declared at
the top of this document. Spec §4.2's normalisation (2b), 24-treatment grid (2c), ink-cluster
region identity (2d) and crop-space contract (2e) remain out. Two of them will need a `Read`
field this stage does not yet have — §2b's `original_text` / `normalized_text` / `language`
(§26) and §2e's `space: "page" | "crop"` — and neither can be added honestly until the crops
exist. Every box Stage 2 produces today is in page space, which is why the omission is safe now
and must not be forgotten later.


## Verdict

Stage 2 is two labelled full-page reads of the Stage 1 PNG, same pixels, page-pixel boxes, nothing fused. Built: `dual_read` / `DualReadStage` / `dual_read_corpus`, 18/18 tests, 69-run against 206 Paddle. Unlimited-OCR is still the kill switch — `uocr=()` on every drawing. The Dual-read *measurement* of disagreement waits on 0b.

The 2026-09-16 69-run predates `page_errors` / `coord_space` and cannot distinguish a blank page from a dropped one. Re-run the corpus to print `pages_answered` and `page_errors=0`. Until then the measured paddle yield still stands; the instrument is now able to say whether it is complete.

Next Linear-8 stage that does not need 0b: **Stage 4 ink**. Next that needs 0b: re-run Dual read with a live `?grounding=true`, then Stage 3 once both 2 and 4 exist.
