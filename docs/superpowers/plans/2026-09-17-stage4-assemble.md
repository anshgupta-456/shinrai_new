# Stage 4 ASSEMBLE Implementation Plan

> Stage 3 MEASURE is closed (186 passed). This is spec build **#1 + #6 + #8b**. Do **not** commit unless asked. Do **not** rebuild td-api. Do **not** kill `:8009`. Dual 69 stays stopped. Do **not** download SAM/M-LSD/ESRGAN. Qwen is not consulted.

**Goal:** One typed document-level evidence package. A part is a labelling over ids, never a crop. Unresolvable refs drop. `φ12` binds onto a linked circle here (Test 1). Relabel rebuilds from the same package (Test 11, zero re-reads).

## Spec of record

[`docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md`](../../factory/DRAWING-PIPELINE-SPEC-2026-09-16.md) §4.4 / §4.4a / §4A.1 / §9.1 Tests 1, 5, 8–11.

| Slice | Module | Gate |
|---|---|---|
| #1 | `evidence/models.py` | document + page keys always present; missing = empty collection |
| #1 | `evidence/provenance.py` | ids mint; refs resolve; unresolvable drop |
| #6 | `evidence/builder.py` | one block per page; page notes `scope: sheet`; **no `crop` name in the module**; Test 1 diameter 12; Test 5 no fabricated diameter |
| #8b | `ir/parts.py` | Tests 8, 9, 10, 11; footer `n/m` vs page count splits the bundle; gauge blocks extent union; relabel costs 0 reads |

## Constraints (same as Stage 3)

- Named functions + dict dispatch. Typo is `KeyError`.
- Absence is an empty collection.
- No `if` / `elif` policy ladders.
- A part is ids into the package. Nothing is cropped. Operator relabel never calls OCR, `page.measure`, or `assemble`.
- `diameter_mm` on a hole comes from linked consensus OCR (or stays absent). Pixel→mm from `px_per_mm` may already exist from Stage 3; a nearby `φ12` without a link still does not become 12.
- 0c / ocr packages must not import evidence geometry.

## File map

| Path | Responsibility |
|---|---|
| `drawing_pipeline/evidence/__init__.py` | `FUNCTIONS` / `call` |
| `drawing_pipeline/evidence/models.py` | empty document / empty page |
| `drawing_pipeline/evidence/provenance.py` | mint · index · resolve · drop |
| `drawing_pipeline/evidence/builder.py` | assemble pages + bind linked φ |
| `drawing_pipeline/ir/parts.py` | union-find assign · relabel · bundle segments |
| `tests/test_evidence_*.py` · `tests/test_ir_parts.py` | gates |

Do not start Stage 5 INTERPRET (`semantic/qwen.py`) or `cad/cam.py` in this slice.

## Remaining after the first slice (built 2026-09-18)

| Task | Named function | Gate |
|---|---|---|
| Stage 3 seam | `evidence.from_measure` · `evidence.wire` | `page.measure` once per page; outline seeded; Test 1 on pixels |
| Bind only drawn links | `builder._phi_from_link` | `leader_line` / `dimension_span` only |
| Missing sheets | `parts.assign` → `missing_sheets` | `1/6`+`6/6` on 2 pages records 2–5 |
| Parametric template | `geometry.template_geometry` | no diameter bind |

## Remaining §4A.1 (built 2026-09-18 later)

| Task | Named function | Gate |
|---|---|---|
| Public funnel | `evidence.document` | wire then assign/relabel; `page_role` and `sheet_style` always on the page |
| Fax vs date | `parts._footer_pair` | `001/002` is footer `m=2`; `2026/07/02` is not |
| Geometry / template seams | sequential `_seam_key` | `page_size` or `title_block` change splits the bundle |
| Boxed quantity | `quantity_boxes` → part | boxed `4` is quantity 4 |
| Highlighter | page `annotations` | nested Stage 3 dict unwraps to `customer_emphasis` |

## Remaining spec completeness (built 2026-09-18 later still)

| Task | Where | Gate |
|---|---|---|
| Classify `page_role` | `builder._role_of` | 注文書 → `order_form`; `φ12` → `drawing`; `φA` → `parametric_template` and no bind |
| Drop unresolvable links | `provenance.drop_unresolvable` from assemble | ghost `ocr_ref` / `geometry_refs` leave the page |
| 品番 / PART NO union | `_label_value` | two outlines sharing `AB-1` are one part |
| Fax sender · rotation · DPI | seam key + `segment_evidence.via` | sender change is `fax_header`; rotation/DPI is `geometry_seam` |
| Addendum | `cross_document_refs` | `先程FAX` recorded, `resolved_to: null` |
| Handedness | `mirror_axis: "y"` | 勝手違い still `handed` |
| Over-split ≠ under-merge | `parts.assign(..., gold=)` | gold-1 / assign-2 → `over_split`; extent-union vs gold-2 → `under_merge` |
| Ledger counters | package fields | emphasis count, boxed quantities, struck text, handwriting |

Done as unit gates. **Not** this slice: spec Tests 17 and 18 on the real KS-452 / TN-YO files (corpus). Next programme stage is INTERPRET.

## Remaining spec completeness (built 2026-09-18 still later)

| Task | Where | Gate |
|---|---|---|
| Stamp `page_id` / `language` | `builder._ocr_row` · `_hole_row` · `_note_row` · `_ann_row` | every assembled item carries `page_id`; JA OCR has `language: ja` |
| Gauge / material notes | `NOTE` includes `t\\s*\\d` | `t3.2` and `材質` are sheet-scoped `page_notes` |
| Spatial members | `_spatial` unwraps Stage 3 dict | `rectangular_arrangement.members` = the four hole ids |
| `数量` quantity | `QTY` | title-block `数量 8` → part quantity 8 |
| Revision on continuation | `_sheet_edges` key `(drawing_no, revision)` | REV A / REV B stay two parts |
| Price is not a dimension | `PRICE` blocks bind | `φ12 円` is not a driving diameter |
| Tests 17 / 18 (synthetic) | `test_ir_parts.py` | KS-452 shape: 5 parts, 2 segments; TN-YO shape: 7 parts, highlighter preserved |

Real PDFs remain a corpus gate. Spec #10 `pipeline.py` is now the funnel over stages 1–4 (2026-09-18). Next programme stage is INTERPRET.
