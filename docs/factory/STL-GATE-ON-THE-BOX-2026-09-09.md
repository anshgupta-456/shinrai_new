# The STL gate on the box, at 93245f10 — and the day the score went 3/13, then 1/13, for good reasons

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-09** · Box: `saveenas@192.168.30.206` (`iiitd-X299-UD4-Pro`)
Corpus: the 13 customer pairs in `cad_drawings/stl/`
Scored against: the customer STLs themselves, via `stl_ground_truth.compare_multibody`.
`eval/corpus/drawing_truth.json` is a SEPARATE human read of what the sheets say, and the
gate does NOT consult it. The distinction is not pedantic: for `complex_drawing_2` the
sheet states t=2.0mm and the pipeline answered 2.0, while the STL is the FORMED panel at
15.0 — that entry records `stl_matches_sheet: false`. The gate scores it a failure, and on
that fixture the pipeline is right and the comparison is wrong.
Records: `docs/factory/phase0-2026-09-09/` (all three runs, log + report JSON)

> ⚠️ **READ §5 AND §6 BEFORE QUOTING ANY NUMBER HERE.** §0–§4 were written before it was
> discovered that the OCR lane was returning HTTP 500 to every read while reporting itself
> healthy. Their 3/13 was measured with text reading DISABLED. §5 is that discovery, §6 is
> the re-run with OCR alive — which scores **1/13**, lower, because reading the text switched
> on a form-detector that misclassifies this corpus. The sections are kept as written rather
> than edited, so the correction is legible.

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

---

## 6. The gate with the OCR lane alive — 1/13, DOWN from 3/13

Re-run on the same SHA with the only change being that OCR now reads
(`gate_out_20260909-231743`, records alongside). **The score got worse, and that is the
honest headline.** It is also the most useful result of the day, because the mechanism is
specific and sits in one function.

| | PASS | FAIL | NO-CAD |
|---|---|---|---|
| §1 OCR dead | 3 | 7 | 3 |
| §6 OCR alive | **1** | 7 | **5** |

| Fixture | OCR dead | OCR alive | |
|---|---|---|---|
| `3d_4.png` | **PASS** | **NO-CAD** 5.1 s | ▼ `form_only_no_drawing`, `no_entities` |
| `3d_1.png` | **PASS** | **NO-CAD** 50.1 s | ▼ `feature_count_underfit`, `dimension_mismatch` |
| `3d_3_2.png` | FAIL | **NO-CAD** 5.2 s | ▼ `form_only_no_drawing`, `no_entities` |
| `3d_4_1.png` | FAIL | **NO-CAD** 5.1 s | ▼ `form_only_no_drawing`, `no_entities` |
| `normaldrawing_1.pdf` | NO-CAD | **FAIL** 68.9 s | ▲ emits a solid now |
| `normaldrawing_2.pdf` | NO-CAD | **FAIL** 50.3 s | ▲ emits, **4 % volume error** |
| `complex_drawing_1.pdf` | PASS | PASS | — |
| the other six | FAIL | FAIL | — |

### The regression has one cause, and it is not the OCR fix

Three of the four losses are the same clarify pair in ~5.1 s: **`form_only_no_drawing`,
`no_entities`**. That is `form_without_drawing_geometry` in
`kernel/factory_kernel/document_context.py`, the fast-path for a quote/order cover sheet
with nothing to model. With OCR dead it could never fire — no text, no form detected — so
the pipeline modelled the geometry anyway, and `3d_4` passed that way. Reading the text
turned the detector on, and it is wrong about these sheets:

```python
def form_without_drawing_geometry(ocr_text, *, source_path=""):
    kind = infer_doc_kind(ocr_text)
    if kind not in ("order_form", "quote_request"):
        return False
    return score_page_for_drawing(ocr_text) < FORM_GEOMETRY_SCORE_MIN

def score_page_for_drawing(ocr_text):
    ...
    if re.search(r"見積依頼|連絡書", text):
        form_penalty += 3.0
```

**The judgement is text-only.** It never asks whether geometry was actually found — no CV
circle count, no entity count, no ink. And this corpus is precisely the case it mishandles:
these are Japanese fax'd 部品見積依頼書 — parts quotation requests **with the part drawn on
them**. `easy_drawing_1`'s own OCR opens 部品見積依頼書, which scores a 3.0 penalty against
being a drawing. The document is both a form and a drawing; the detector is built as though
those were exclusive.

So the fix is not to revert OCR. It is that a page carrying real geometric evidence must not
be discarded on the strength of its letterhead. `form_only_no_drawing` should require the
absence of geometry, not merely the presence of form words.

`3d_1` is a separate, later failure (50.1 s, `feature_count_underfit`) and is not explained
by this; it needs its own trace.

### What the OCR fix genuinely bought

Both `normaldrawing_*` moved NO-CAD → FAIL: they now produce solids where before there was
nothing. `normaldrawing_2` lands at **4 % volume error on the correct envelope** — "same
envelope, more material, look for a missing cutout" — which is one missing feature away from
passing, and was invisible while the lane was dead.

### Standing

- §1's 3/13 was measured with text reading disabled and is not a baseline.
- §6's 1/13 is the first honest measurement, and it is depressed by one misclassification
  costing three fixtures.
- Neither number should be quoted as the pipeline's accuracy until
  `form_without_drawing_geometry` consults geometry. That is the highest-yield next fix on
  the board — three fixtures, one function.
- The `PathGeometryError` crash from §5 is fixed (`path_geometry_invalid`) but **is not in
  this run** — the run used the image built before it. `easy_drawing_1` still shows the
  crash's empty clarify here; the fix converts that to a stated blocker, and needs a rebuild
  to appear.

---

## 7. All three fixes live — 2/13, and 11/13 now produce a solid

`gate_out_20260909-234911`, image `sha256:5ad283ba`, carrying the OCR repair (§5), the
impossible-arc answer (`path_geometry_invalid`), and the form-detector fix (§6).

| | PASS | FAIL | NO-CAD | **solids emitted** |
|---|---|---|---|---|
| §1 OCR dead *(invalid — no text read)* | 3 | 7 | 3 | 10/13 |
| §6 OCR alive | 1 | 7 | 5 | 8/13 |
| **§7 all fixes** | **2** | 9 | **2** | **11/13** |

Compare against §6, not §1: §1 was measured with text reading disabled and is not a baseline.

### The form-detector fix did what it was predicted to do

All three fixtures it had discarded came back, and the two that could not be scored in
isolation — they share truth STLs, so the pair-based gate cannot run them alone — are
confirmed here:

| Fixture | §6 | §7 | |
|---|---|---|---|
| `3d_4.png` | NO-CAD 5.1 s | **PASS** 30.1 s | recovered outright |
| `3d_4_1.png` | NO-CAD 5.1 s | **FAIL** 30.1 s | emits a solid now |
| `3d_3_2.png` | NO-CAD 5.2 s | **FAIL** 40.1 s | emits a solid now |

The timings are the tell: 5 s was the detector bailing before geometry; 30–40 s is the
pipeline actually reading the drawing.

### The arc fix reports instead of crashing

`easy_drawing_1` is still NO-CAD, and that is correct — the sheet does contain an arc that
cannot exist. What changed is that the operator is now told:

```
clarify: ['hole_position', 'page_autoselected', 'path_geometry_invalid']
```

against `status=failed` with an **empty** clarify list before. Same verdict, opposite value.
It does not move the score and was never going to.

### What is left, and it is one thing

Nine of the thirteen now fail on the same pair — `dimension_mismatch` with
`feature_count_underfit` — and the numbers say where:

| | ours | truth |
|---|---|---|
| `3d_2` / `3d_5` | 3.2 | 45.5 |
| `3d_3_1` / `3d_3_3` | 9.0 | 49.0 |
| `3d_3_2` | 12.0 | 49.0 |
| `complex_drawing_2` | 2.0 | 15.0 |
| `3d_4_1` | 17.0 | 70.0 |
| `normaldrawing_1` | 10.0 | 3.2 |

**Extent is often right while depth is wrong**, and wrong in a specific direction: the
pipeline keeps choosing a sheet gauge (3.2, 9.0, 12.0, 2.0) where the part is a solid body
tens of millimetres thick. `normaldrawing_1` inverts it — 10.0 where truth is 3.2 — so this
is not a constant offset but a wrong *source* for the number. That is the stock/gauge lane,
and it is now the whole game: it is the single blocker on nine fixtures.

`normaldrawing_2` remains the closest miss in the corpus — correct envelope, **4 % volume
error**, "look for a missing cutout." One feature.

### Open, and not explained by anything fixed here

`3d_1.png` went PASS → NO-CAD when the OCR lane came alive (§6) and stays NO-CAD here. It
runs 50.2 s of real work and reports `feature_count_underfit`, `dimension_mismatch` — not the
form detector, not the arc. It is the one regression from reading text that is still
unaccounted for, and it needs its own trace.

**NOTE:** bbox + volume agreement screens; it does not prove identity. Several customer STLs
are assemblies or other parts per `drawing_truth.json`, so a match is not proof the drawn
part was built.

---

## 8. The gauge fix, and what the numbers then admitted: these are not thickness errors

`gate_out_20260910-001503`, image `sha256:e5d78ab4`, adding the bare-stock-gauge read.
**Still 2/13.** The headline did not move, and the reason it did not is the finding.

### The fix itself worked, and is worth keeping

`normaldrawing_1`'s sheet says `材料:3.2t`. OCR returned that line as bare `3.2t` — no line
in the whole read contains 材質, 材料, 板厚 or 厚 — so `_RE_BARE_GAUGE_T`, which wants one
within 40 characters, matched nothing and NO thickness was read. A proposed 11.0 then
snapped to a stock 10.0 and shipped as `thickness_source=sheet_gauge`: a number the drawing
never contained, wearing the label of one that had been read.

| | before | after |
|---|---|---|
| `normaldrawing_1` | 10.0 vs 3.2 — **wrong size/aspect, 212 % off** | **[1150, 550, 3.2] vs [1150, 550, 3.2]** — exact envelope, 64 % volume error |

The envelope is now exactly right and the remaining 64 % is the R551/R576 arc cut this
sheet calls for. A real correctness gain that PASS/FAIL cannot show.

### And then it changed nothing else, which is the answer

| fixture | ours | truth | |
|---|---|---|---|
| `3d_3_2` | [360, 100, **12**] | [360, 100, **49**] | X and Y **exact**; only depth differs |
| `3d_3_1` | [**446**, 100, 9] | [**360**, 100, 49] | ours is LONGER: 446 − 360 = 86 ≈ 49 + 37 |
| `3d_3_3` | [310, 100, 9] | [360, 100, 49] | |
| `3d_2` / `3d_5` | [150, **90**, 3.2] | [171, **90**, 45.5] | Y exact |
| `3d_4_1` | [**70**, 17.0, 15] | [**70**, 150, 9] | X exact |
| `complex_drawing_2` | [531.6, **480**, **2.0**] | [600, **480**, 15] | Y exact; ours Z IS the sheet's `t=2.0mm` |
| `normaldrawing_1` | [1150, 550, 3.2] | [1150, 550, 3.2] | all three exact |
| `normaldrawing_2` | [110, 110, 1.6] | [110, 110, 1.6] | all three exact |

Read down the columns. In every one of these, **one or two axes match exactly**, ours' Z is
a plausible **stock gauge** — 3.2, 9, 12, 2 — and truth's Z is a **formed depth** — 45.5,
49, 15. `3d_3_1` is the clearest: ours is 86 mm LONGER in X than the truth, and 86 ≈ 49 + 37,
which is what two bent flanges take out of a blank.

**The pipeline is emitting the correct FLAT BLANK. The gate is comparing it against the
FORMED part.** These were never thickness errors, and no gauge work could have moved them.
`complex_drawing_2` proves it from the other direction: the sheet states `t=2.0mm`, the
pipeline answered 2.0, and `drawing_truth.json` records `stl_matches_sheet: false` — "STL is
the formed panel". That fixture is scored a failure for being right.

### §7 overcounted, and this corrects it

§7 said nine fixtures were blocked by the gauge lane and called it "the whole game". That was
wrong. Exactly ONE fixture — `normaldrawing_1` — had a gauge misread, and it is fixed. The
rest are a **bend/forming gap**: SketchIR has a `sheet_bend` op and `bend_geometry` clarify,
and this corpus is full of formed sheet parts the pipeline is developing flat and never
folding.

### What the board actually looks like now

1. **Forming.** Six or more fixtures are a flat development scored against a folded part.
   This is the largest remaining block, and it is a capability gap, not a misread.
2. **Missing cuts on parts that are otherwise exactly right.** `normaldrawing_1` at 64 %
   (the R551/R576 arc) and `normaldrawing_2` at **4 %** — correct envelope, one cutout short.
   `normaldrawing_2` is the closest any fixture has come to passing.
3. **`3d_1`** — still NO-CAD, still unexplained, still nothing to do with any of the above.
4. **The gate's own truth.** At least `complex_drawing_2` is scored against a body the
   drawing does not describe. Until the corpus separates flat-blank truths from formed-part
   truths, "N/13" understates the pipeline by an unknown amount — which is the strongest
   argument for finishing `drawing_truth.json` and scoring against it.
