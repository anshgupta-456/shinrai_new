# DRAWING PIPELINE — Stage 6 REPRESENT

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-18** · Branch: `feat/linear8-pipeline`
Spec of record: [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) §1.2 · §4.6 · §7.1 · §17 · §18 · §20 · §9.1 Tests 5, 6, 7, 14, 15
Ledger: [`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md)
Plan: [`../superpowers/plans/2026-09-18-stage6-represent.md`](../superpowers/plans/2026-09-18-stage6-represent.md)

This is the Stage 6 **working document**. LINEAR-8's "Stage 7 Assemble" is this stage under a different number. LINEAR-8's "Stage 6 Look" is **INTERPRET**, already closed. Here Stage 6 is **REPRESENT**: Stage 5 id-references become an open Engineering IR. Coordinates are read from the Stage 4 package. Nothing is discarded.

Stages 1–5 already run on `pipeline.run`. Stage 3 owns every number as a fit residual. Stage 4 owns the document-level package and the Test 1 bind. Stage 5 names engineering features as `geometry_refs` / `linked_ocr` and never writes a bbox. Dual 69 stays stopped. `:8009` is not killed. SAM/M-LSD/ESRGAN files are not downloaded. `cad/cam.py` is 10d — it **depends on this stage**, and is not this stage.

`pipeline.represent` calls `ir.represent`. The IR is `{features, dimensions, relationships}` with coordinates from the Stage 4 package. `parse_document` stays the 0c carrier (an unknown status does not null the IR).

`kernel/factory_kernel/ir.py` is **not in this checkout**. Spec §1.2 says reuse it, do not write a parallel schema. Stage 6 uses the **same field names** as that survey, as plain dicts (`extra=allow` by not stripping unknown keys). When the kernel tree is present this package becomes a re-export plus the evidence-linking helpers. Rebuilding a closed feature union is forbidden (§17).

---

## Why this stage exists

Stage 5 knows that `4-φ12` is one `hole_pattern` citing four hole ids. It does not attach those ids to millimetres or centres. The old Factory CAD let Qwen write `points` and `h1`. Stage 5 structurally forbade that. **Someone still has to put the number on the feature** — by looking up the id in the evidence, never by trusting an answer.

Stage 8 VERIFY and 10d `cam_records.json` both read this IR. A feature that Stage 5 kept as data (`weld_stud_boss`, Test 6) must still be here with `status: "proposed"`. Discarding it here would undo Test 6. Inventing a centre here would undo Test 7.

Operator corrections **re-enter here** (spec flowchart `REV → I1`), never at RENDER. The evidence package is already complete; relabel / a patched dimension rebuilds the IR from the same ids. Zero re-reads. That is the Stage 6 half of Test 11 (Stage 4 already proved relabel does not extract again).

---

## What this stage receives

| Input | Source | Why it is here |
|---|---|---|
| Stage 5 `features[]` | `job["features"]` | named types + id refs + `page_id` + `driving` / `role` already stamped |
| Stage 4 package | `job["package"]` | holes (`id`, `center_px`, `diameter_mm` or its absence), OCR (`id`, `original_text`, `bbox`, `struck`), spatial (`type`, `members`), links, parts, scale |
| operator assignment | `job["assignment"]` / edited `features` | optional; rebuilds IR, does not re-interpret |
| Stage 5 `interpret_errors` | recorded only | never a skip-score |

This stage does **not** receive: a page PNG, a Qwen POST, a part crop, raw paddle/uocr, engine disagreement rows, a coordinate written by Stage 5 (those keys were stripped).

---

## What this stage does / does not

**Does:** resolve `geometry_refs` against the package · copy coordinates and millimetres **from those rows** · split dimensions out of features (§18) · seed `Relationship[]` from spatial evidence and from Stage 5 relationship proposals · stamp `status` from evidence support · carry unknown `feature_type` as data · mark `(46)` REFERENCE and struck text not driving so Stage 7 never solves them as driving.

**Does not:** OCR · fit a circle · bind `φ12` (Stage 4 already did, or refused) · ask Qwen · crop · run GCS / OCCT / unfold · emit CAM records · delete a feature because the type is unknown · write a millimetre that is not already on the evidence id · treat spatial `same_radius` as the words "hole pattern" (Stage 5 already named the pattern).

---

## Data contract

`pipeline.represent` writes `job["ir"]`. Absence of a collection is `()` / `[]`. Shape:

```
{ features: SemanticFeature[],
  dimensions: SemanticDimension[],
  relationships: Relationship[] }
```

`parse_document` today returns `{features, dimensions, relationships, constraints}`. Stage 6 **adds** the other keys; it does not remove `features`. Unknown extra keys on a row survive (`extra=allow`). Absence of a collection is `[]`.

### SemanticFeature (spec §1.2 / §17)

| Field | Rule |
|---|---|
| `kind` | `"feature"` |
| `id` | minted if Stage 5 did not send one |
| `feature_type` | **open string**. Outside `REALIZED_FEATURE_TYPES` is still a row (Test 6) |
| `geometry_refs` | ids that resolved. Unresolvable refs already dropped at Stage 5; resolve again so a rebuilt IR cannot grow ghosts |
| `linked_ocr` | resolved OCR ids |
| `center` / `bbox` / millimetre params | **from the evidence rows those ids name**. Empty if the evidence has none (Test 5: pixel geometry, no fabricated diameter) |
| `source` | `ocr` · `cv` · `vlm` · `cpu` · `merge` · `operator` — the lane that named the feature, not the lane that measured it |
| `status` | `proposed` until Stage 8 verifies. Unknown enum → `unknown` + `raw_status` (0c, already gated) |
| `params` | open dict; never a place to smuggle Stage 5 coordinates |
| `page_id` | from Stage 5 stamp |
| `realizable` | named table lookup on `feature_type`. `False` means "survives as data", not "delete" |

`REALIZED_FEATURE_TYPES` is a **named frozenset**, not a filter. Typical members: `hole` · `hole_pattern` · `slot` · `chamfer` · `fillet` · `counterbore` · `countersink` · `thread` · `cutout` · `bend`. `pocket` / `keyway` / `boss` / `groove` stay carryable with no realiser (§9.0.3). `STRUCTURAL_FEATURE_TYPES` (`outline` · `thickness` · `bend` absences) record geometry gaps; they are also not a delete list.

### SemanticDimension (spec §18)

Dimensions are **not** features. Stage 5 may have emitted `feature_type: "dimension"` / `"correction"`. This stage splits them.

| Field | Rule |
|---|---|
| `kind` | `"dimension"` |
| `id` | minted |
| `dim_type` | **open** (`linear` · `diameter` · `radius` · `reference` · `correction` · …) |
| `source_ocr` | the OCR id |
| `bbox` | the OCR bbox from the package, never from Stage 5 |
| `unit` | from the reading if present; else omitted |
| `tolerance` | only if the OCR already states a band. Do not invent ISO 2768 here (Stage 7 tables) |
| `linked_ocr` / `geometry_refs` | resolved ids |
| `driving` | `False` when Stage 5 `role` is `reference` or `struck` (**Test 15**, **Test 14**) |
| `status` | `proposed` |

A parenthesised `(46)` is REFERENCE. It is recorded. It **must not** be passed to the Stage 7 solver as driving. Marking that here is the whole point; the solver does not exist yet.

### Relationship (spec §20)

| Field | Rule |
|---|---|
| `kind` | `"relationship"` |
| `id` | minted |
| `type` | **open**. `RELATIONSHIP_TYPES` is loose on purpose. Unknown types survive |
| `members` / `geometry_refs` | entity or feature **ids**, never dicts (Stage 3 concentric `members` are `{id, angle_deg}` — unwrap to the id) |
| `source` | `spatial` when seeded from Stage 4; `cpu` / `vlm` when Stage 5 proposed the same pair |
| `status` | `proposed` |

Seeded from `package.pages[].spatial` (`same_radius` · `rectangular_arrangement` · `concentric` · `aligned` · `collinear` · `touches` · `symmetric` · …). Refined by Stage 5 rows whose `feature_type` is a relationship name. Spatial evidence is **not** a hole pattern. A Stage 5 `hole_pattern` stays a SemanticFeature; the `rectangular_arrangement` beside it stays a Relationship.

---

## Callable

```python
from drawing_pipeline.ir import call

ir = call(
    "ir.represent",
    package,                 # Stage 4 evidence.document result
    features=(),             # Stage 5 output
    assignment=None,         # optional operator labelling; does not re-interpret
)
```

`ir.represent` is: index the package → split Stage 5 rows into features / dimensions / relationship proposals → resolve ids → copy coordinates from evidence → merge spatial relationships → stamp status. A typo in the name is `KeyError`.

`pipeline.represent`:

```python
def represent(job):
    from drawing_pipeline.ir import call as ir_call
    return {
        **job,
        "ir": ir_call(
            "ir.represent",
            job.get("package") or {},
            features=job.get("features") or (),
            assignment=job.get("assignment"),
        ),
    }
```

Lazy import. Keep `pipeline.py` under 200 lines, no `crop`, no `If`/`IfExp`. `drawing_pipeline/__init__.py` stays free of the IR table (0c). `ir/parts.py` stays Stage 4 labelling — do not move it here.

Existing `parse_document` / `parse_feature` stay. They are the 0c unknown-literal path. `ir.represent` calls them (or the same status map) so `test_an_unknown_literal_does_not_null_the_ir` stays green.

---

## Status from evidence support

Status is a **named table**, not a policy ladder. Default `proposed`. Stage 8 VERIFY may promote to `verified` or demote back to `proposed`; this stage never deletes.

| Evidence on the resolved ids | `status` |
|---|---|
| unknown `feature_type`, refs resolved | `proposed` (Test 6) |
| hole ids, no `diameter_mm` | `proposed` (Test 5 — pixel geometry only) |
| hole ids, Stage 4 bound `diameter_mm` | `proposed` (bind is not verification) |
| `(46)` / struck | still a row; `driving=False` |
| operator-edited feature | `modified` if the operator said so, else `proposed` |
| status literal the table does not know | `unknown` + `raw_status` (already gated) |

`verified` is **not** written here. That word belongs to Stage 8.

---

## Tests this stage owns

| # | Input | Must produce |
|---|---|---|
| **5** | circles with no readable dimension | features keep pixel geometry · **no fabricated `diameter_mm`** · `status: proposed` |
| **6** | `feature_type` the skill set does not name | the SemanticFeature **survives**, `status: proposed`. Mutant: drop unknown types → red |
| **7** | misleading picture, correct Stage 4 geometry | `center` / `bbox` on the IR come from the evidence id. Mutant: copy a Stage 5 `bbox` onto the feature → red (Stage 5 already strips it; this stage must not re-invent from the look) |
| **14** | struck printed value + handwritten replacement | struck dimension `driving=False` · handwritten is a **correction** dimension, not silently merged |
| **15** | `(46)` beside driving `143` | `(46)` is a SemanticDimension with `driving=False` / `dim_type` reference · **must not** appear in the driving set the solver would read |

Tests 1, 8–11 stay Stage 4. Tests 2, 4 stay Stage 5 (the pattern / chamfer already named); this stage only **attaches evidence coordinates** to those ids. Tests 3, 12, 13, 16 stay READ/MEASURE. Tests 17–18 real PDFs stay a corpus gate. Test 19 is 10d and needs this IR's ids, not a new coordinate.

Test 11's zero-re-read half is already Stage 4. This stage's half: `ir.represent(package, features=edited)` does not call `semantic.interpret`.

Each of 5 / 6 / 7 ships with a proven mutant: remove the guard and the test goes red.

---

## Named functions

```
ir.represent       ← package + Stage 5 features → {features, dimensions, relationships}
ir.features        ← Stage 5 non-dimension rows → SemanticFeature[] with evidence coords
ir.dimensions      ← Stage 5 dimension/correction/reference rows → SemanticDimension[]
ir.relationships   ← spatial evidence ∪ Stage 5 relationship proposals → Relationship[]
ir.parse_document  ← 0c carrier; unknown status does not null the IR
ir.parse_feature   ← status map
provenance.resolve / drop_unresolvable  ← reuse Stage 4
pipeline.represent ← the funnel slot; calls ir.represent
```

`ir/parts.py` is **not** on this list. It is Stage 4 (`parts.assign` / `parts.relabel`).

---

## What Stage 6 does not do

| Later / elsewhere | Why it is not this stage |
|---|---|
| Stage 4 bind of `φ12` | already done; repeating it invents 12 |
| Stage 5 interpret / plugin POST | already done; represent must not call `:8009` or `cpu.ask` |
| Stage 7 GCS / OCCT / K-factor | solver consumes this IR; it does not live here |
| Stage 8 `verify.py` | demotes to `proposed`, never deletes; not this stage |
| 10d `cad/cam.py` | primary deliverable; **depends on 1–6**; next after this stage closes |
| Dual 69 / goldens / sidecar `FACTORY_PIPELINE_MODE` | measurement / deploy, not a code gate here |
| Downloading SAM / M-LSD / ESRGAN | Stage 3 decode stays `()` |
| Killing `:8009` | not required; CPU interpret already fills `features` |
| A closed `feature_type` enum | §17 forbids recreating it |
| Cropping a part | a part is still ids |
| Moving `ir/parts.py` into this stage | labelling is Stage 4 |

---

## Wiring already in place

| Piece | State |
|---|---|
| `pipeline.STAGES` includes `"represent"` | ✅ runs every job |
| `pipeline.represent` | ✅ lazy `ir.represent`; `{features, dimensions, relationships}` |
| `ir/engineering_ir.parse_feature` | ✅ unknown status → `unknown` + `raw_status`; IR is never `null` |
| `ir/engineering_ir.parse_document` | ✅ `{features, dimensions, relationships, constraints}` 0c carrier; absence is `[]` |
| `test_an_unknown_literal_does_not_null_the_ir` | ✅ 0c |
| Stage 4 package (`holes.center_px`, `diameter_mm`, `spatial.members`, OCR bbox) | ✅ |
| Stage 5 `features[]` (ids, `driving`, `role`, no bbox) | ✅ cpu plugin fills them when the GPU URL is empty |
| `provenance.index` / `resolve` / `drop_unresolvable` | ✅ |
| `ir/parts.py` | ✅ Stage 4; do not reopen |
| `ir/relationships.py` | ✅ spatial always + Stage 5 proposals; members unwrap to ids |
| Evidence coordinates copied onto SemanticFeature | ✅ centre / bbox / `diameter_mm` from evidence ids |
| SemanticDimension split | ✅ Tests 14/15; unit/tolerance only when OCR already states them |
| `REALIZED_FEATURE_TYPES` named table (lookup, not filter) | ✅ |
| `STRUCTURAL_FEATURE_TYPES` named table (lookup, not a delete list) | ✅ `outline` · `thickness` |
| Operator `assignment` | ✅ feature-row rebuild or per-id patch; does not interpret |
| `linked_dimensions` | ✅ feature ids of dimensions that cite the same geometry |
| `confidence` | ✅ copied from the evidence id |
| `ir.constraints` | ✅ relationships + driving dimensions; `(46)` / struck never driving |
| `pipeline.represent` → `ir.represent` | ✅ |
| `kernel/factory_kernel/ir.py` | ❌ not in this checkout; do not vendor-fork |

---

## Gates (when build starts)

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_ir_*.py tests/test_unknown_literal_does_not_null_ir.py tests/test_pipeline.py -q
uv run pytest tests/ -q
```

Must stay green: unknown status does not null the IR; Test 6 unknown `feature_type` kept; Test 5 no fabricated diameter; Test 7 centres from evidence ids; Test 14 struck not driving; Test 15 `(46)` not in the driving set **and not a constraint**; `pipeline.crop` still `KeyError`; `pipeline.py` still <200 lines and branch-lint clean; `ir/parts.py` tests (8–11) untouched; 0c still free of `openai_compat` imports.

Current Stage 6 gates (2026-09-18): **73 passed** on `test_ir_*` + `test_pipeline` + 0c + scale lock. Full suite **389 passed**, 1 skipped / 18.63 s.

---

## Build order (this stage only)

1. Named `ir.FUNCTIONS` + `call`. `ir.crop` is `KeyError`. Keep `parse_document` / `parse_feature`.
2. `ir.features`: Stage 5 hole / hole_pattern / chamfer / unknown type → SemanticFeature. Coordinates from package ids. Test 6 + Test 7 mutants.
3. `ir.dimensions`: split dimension / correction / reference. Tests 14 and 15. `(46)` is not driving.
4. `ir.relationships`: spatial members unwrapped to ids ∪ Stage 5 relationship proposals. Unknown `type` kept.
5. `ir.represent` joins the three collections. Test 5: circles without a bind keep pixel geometry and `proposed`.
6. Wire `pipeline.represent` to `ir.represent`. Operator-edited `features` rebuild the IR with no interpret call.

Qwen is still not a coordinate. Next build after this stage is 10d `cad/cam.py` (Test 19) **or** Stage 7 BUILD — spec §11.0a says CAM records depend on 1–6 only, so **10d is the short path**. Do not start either until this document's gates are green.
