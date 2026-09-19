# DRAWING PIPELINE — Stage 4 ASSEMBLE

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-18** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.4 · §4.4a · §4A.1
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)
Plan: [`../superpowers/plans/2026-09-17-stage4-assemble.md`](../superpowers/plans/2026-09-17-stage4-assemble.md)

This is the Stage 4 **working document**. LINEAR-8's "Stage 4 Ink" is **not** this stage — that name was MEASURE, and it is superseded. Here Stage 4 is **ASSEMBLE**: one typed evidence package per document, N parts across M pages, nothing cropped.

Stage 3 MEASURE (`page.measure`) owns every number as a fit residual. Stage 4 does not re-fit. It **labels**, **binds** a consensus OCR scalar onto a linked fit, and **groups** ids. Qwen is not consulted. Dual 69 stays stopped. `:8009` is not called. SAM/M-LSD/ESRGAN files are not downloaded.

---

## Why this stage exists

The old Factory CAD cropped each part and re-ran the pipeline on the crop. That made a wrong split unrecoverable, and it took the standing note `穴は13φ` away from both plates on KS-452 because a sheet note sits inside neither crop.

**A part is a set of ids into one document-level package.** Re-label costs a rebuild, not a re-read. Page notes are sheet-scoped and reachable by every part on that page.

---

## Callable

```python
from drawing_pipeline.evidence import call

# Stage 3 already ran:
pkg = call("evidence.from_measure", document_id="job_1", pages=(
    {"ocr": ocr_regions, "measure": call("page.measure", gray=png, binary=png, ocr_regions=ocr_regions, spans=spans)},
))

# Stage 3 has not run — measure, assemble, then label parts:
pkg = call("evidence.document", document_id="job_1", pages=(
    {"gray": png, "binary": png, "ocr": ocr_regions, "spans": spans, "dpi": 200.0},
))
```

`evidence.document` is `wire` then `parts.assign` (or `parts.relabel` when an operator assignment is passed). `evidence.assemble` still accepts hand-built page dicts (the unit tests). `from_measure` / `wire` are the Stage 3 seam. A typo in the name is `KeyError`.

**`wire` must not appear as a `crop` path.** Cropping a part and re-measuring is forbidden. `page.measure` may crop an *attention hint* internally (Stage 3); Stage 4 never crops a part out of the page.

---

## Data contract

One object per document:

```
{ document_id, pages, parts, bundle_segments, missing_sheets,
  segment_evidence, cross_document_refs, over_split, under_merge,
  handwritten_regions, struck_through_values, annotation_colour_px,
  customer_emphasis_count, boxed_quantities }
```

Each page block always has:

| Key | Missing means |
|---|---|
| `page_id` | minted `page_001` |
| `page_notes` | `()` — standing notes, `scope: "sheet"` |
| `ocr` | `()` |
| `geometry` | `{}` — the Stage 3 pool, plus `outlines` for part seeds |
| `holes` | `()` |
| `scale` | `{}` |
| `spatial` | `()` |
| `links` | `()` |
| `annotations` | `()` — highlighter / red unwrapped from Stage 3's nested dict |
| `page_role` | `"unknown"` until classified from the sheet text (`cover_sheet` / `drawing` / `order_form` / `parametric_template` / …). An explicit role still wins. `parametric_template` is the only role that changes bind |
| `sheet_style` | `None` until freehand records `cad_ink` / `hand_drawn` / `mixed` |

Every item that can be referenced carries `id`. Provenance `mint` / `index` / `resolve` / `drop_unresolvable` are the only id machinery. An unresolvable `geometry_refs` / `linked_ocr` pair drops; a feature with neither does not survive.

### Test 1 bind (this stage, not Stage 3)

Stage 3 may convert `radius_px / px_per_mm` when a **printed scale** exists. It must not write 12 from a nearby `φ12`.

Stage 4 writes `diameter_mm = 12` **only** when a Stage 3 `annotates` link (`leader_line` or `dimension_span`) joins that hole to a consensus `φ12` (or `穴は13φ`). Struck text is not a driving dimension. Proximity without a drawn link does not bind.

### Test 5

Visible circle, unreadable dimension, no link → pixel geometry kept, **no fabricated `diameter_mm`**, `status: proposed`.

---

## Stage 3 wire

`page.measure` returns 22 keys. `from_measure` copies that dict into `geometry`, and:

1. Promotes the picked `outline` into `geometry.outlines` with an id and a bbox from its points, so `parts.assign` can seed.
2. Passes `holes` and flattened `links` through to the page block (assemble already reads them from `geometry`).
3. Leaves `views`, `faces`, `freehand`, `annotations`, `attention`, `learned` on `geometry` — empty collections if Stage 3 found nothing.
4. Does **not** call Qwen, OCR engines, or `page.measure` a second time.

`wire` calls `page.measure` **once per page**, then `from_measure`. Absence of pixels is Stage 3's empty pool, then Stage 4's empty collections. Pages are not cropped.

```
pixels + ocr_regions
        │
        ▼
 page.measure          Stage 3 — fits own numbers
        │
        ▼
 from_measure          Stage 4 — ids, notes, φ bind
        │
        ▼
 parts.assign          Stage 4 — labelling, not a re-run

`evidence.document` is that last three steps as one name.
```

---

## Parts (§4.4a)

Default-**separate**. Union only where the sheet states a link:

| Union evidence | What fires it |
|---|---|
| circled label ①②③ · 品番 · PART NO | nearest outline to that glyph / number |
| ink connectivity | `geometry.connected` pairs |
| view registration | `geometry.view_links` pairs |
| sheet continuation | `SHEET n OF m` / `続き` **and** the same `drawing_no` |
| extent (cross-page only) | same bbox size on **different** pages — **blocked** when gauges differ (`t1.6` vs `t3.2`) |

Same-page outlines of equal size stay two parts (Test 8). Relabel takes the same package and an operator assignment; it must not call `assemble`, `page.measure`, or an OCR engine (Test 11).

Quantity is a part property (`x 4`, `×4`, `2枚`, boxed freehand `quantity_boxes`), assigned to the nearest outline. `勝手違い` sets `handed: true`, `hands: ("R", "L")`, `mirror_axis: "y"`. Four identical plates are one part with quantity 4.

### Bundle (§4A.1)

Pages are split **sequentially** when the seam key changes. The key is `(footer m, page_size, title_block, rotation, dpi, fax sender)`:

| Seam | What splits | `segment_evidence.via` |
|---|---|---|
| footer `n/m` | `1/2` + `2/2` + an extra sheet with no footer → **two** segments (KS-452) | `footer_np` |
| fax header | same `001/001` from two senders → two segments; Metalman `001/002` stays one | `fax_header` |
| geometry | `page_size` / `rotation` / `dpi` discontinuity | `geometry_seam` |
| template | a `title_block` change | `template` |

A fax date `2026/07/02` is **not** a footer. `missing_sheets` records a quoting blocker when `m` is larger than the pages present. An addendum (`先程FAX` / `追加加工`) is `cross_document_refs` with `resolved_to: null`. Over-split and under-merge vs an optional `gold` assignment are reported **separately**.

On `page_role: parametric_template` (stated **or** classified from `φA` / `A×B×t`), ink geometry is `template_geometry` and is **not bound**. Unresolvable `geometry_refs` / `linked_ocr` pairs are dropped by `provenance.drop_unresolvable`.

---

## Named functions

```
evidence.empty_document
evidence.empty_page
provenance.mint
provenance.index
provenance.resolve
provenance.drop_unresolvable
evidence.assemble
evidence.from_measure     ← Stage 3 dict in
evidence.wire             ← pixels in, page.measure then from_measure
evidence.document         ← wire then assign (or relabel)
parts.assign
parts.relabel
```

---

## What Stage 4 does not do

| Later | Why it is not this stage |
|---|---|
| Stage 5 INTERPRET (`semantic/*` plugin table, skills) | answers in references; schema has no coordinate field; model is a named plugin row |
| Stage 6 `ir/relationships.py` | spatial evidence + Qwen proposals |
| Stage 7–9 BUILD / VERIFY / DELIVER | OCCT, DFM, CAM records (`cad/cam.py` is 10d) |
| Dual 69 | measurement, not a code gate |
| Downloading SAM / M-LSD / ESRGAN | operator deploys files; Stage 3 decode stays `()` |

---

## Gates

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_evidence_*.py tests/test_ir_parts.py -q
uv run pytest tests/ -q
```

Must stay green: Test 1 bind, Test 5 no fabricate, Tests 8–11, builder AST has no `crop` name, `wire` of a synthetic circle + `φ12` + span yields `diameter_mm == 12` from the **link**, not from guessing the token. Fax `001/002` is one bundle; a date is not a footer; page-size / rotation / DPI / title-block / sender seams split and name `via`; boxed `quantity=4` reaches the part; highlighter `customer_emphasis` is on the page block; addenda stay unresolved; unresolvable links drop.

Latest gate (2026-09-18 later): drawing_pipeline **243 passed** / 20.58 s.

**#10 funnel (2026-09-18 after assemble closed):** `drawing_pipeline/pipeline.py` is the nine-stage table. RENDER / READ / MEASURE / ASSEMBLE call the modules this tree already has. INTERPRET is now live (`semantic.interpret`); REPRESENT–DELIVER stay empty named. Package pages stay on §4.4 keys (no `gray`). Full suite after Stage 5: **281 passed** / 23.80 s.

Stage 5 working document: [`DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md). Unit-closed; plugin table for the vision look.

Spec completeness that was still open against §4.4 / §4A:

| Leftover | What landed |
|---|---|
| every item carries `page_id` | OCR, holes, page notes, links, annotations |
| `language` on every read | `ja` from CJK, else `und`; stated wins |
| standing notes | `t3.2` and `材質` are sheet-scoped `page_notes` with `穴は` |
| spatial contract | Stage 3 dict unwraps to `relations`; `members` copied from `geometry_refs` |
| `page_role` always classified | empty page is `unknown`; remaining roles (`cover_sheet` / `email_print` / `cam_screenshot` / `spec_table` / `continuation` / `photo`) classified from text |
| title-block quantity | `数量 8` is part quantity |
| same drawing number **+ revision** | `SHEET n OF m` does not union REV A with REV B |
| price annotations | `φ12 円` is not a driving diameter |
| colour covers | unresolvable `covers` drop; highlighter never writes `diameter_mm` |
| Tests 17 / 18 | synthetic KS-452 (5 parts, 2 segments, addendum unresolved) and TN-YO (7 parts, 6 sizes, highlighter on 2, page-7 template) |

Real-PDF Tests 17 / 18 remain a corpus gate (`cad_drawings` KS-452 / TN-YO files are not in this checkout). That is measurement, not a missing producer.
