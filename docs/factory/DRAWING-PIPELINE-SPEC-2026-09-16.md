# FACTORY — `drawing_pipeline`: the fresh, simplified, condition-free evidence pipeline

> # ✅ SPEC OF RECORD — build to this document
>
> This governs the Factory drawing-understanding programme. Its predecessor,
> [`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md), is **superseded** and carries a
> banner saying so.
>
> ⚠ **The implementation currently numbers its stages after the superseded document.**
> `projects/shinrai/factory/linear8/` and the `LINEAR8-STAGE*` reports use Linear-8's 8-stage numbering, not
> the 9 stages here. That is a known, recorded divergence — the mapping table is in the LINEAR-8 banner and
> in [`LINEAR8-STAGE2-DOCUMENT`](LINEAR8-STAGE2-DOCUMENT-2026-09-16.md) §Spec of record. **New work is
> numbered from this document.**

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Status: **SPEC OF RECORD.** Build has started — see *Implementation status* below.

## Implementation status (2026-09-17)

Measured outputs for every step live in one ledger:
[`DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md).
**0-band re-run 2026-09-17:** grounding **15 passed**, prove **exit 0** (items=1 on 206), runtime **10 passed**.
**Stage 1 RENDER re-run 2026-09-17:** linear8 **40 passed**; corpus **69 / 160 / 0 empty / 69.0 s**.

**The 0-band is complete.** Rows 0 / 0b / 0c below are gated. Later steps remain partial because they
were started against the superseded Linear-8 numbering.

| Step | State | Note |
|---|---|---|
| **0** — UOCR grounding + overlay fixture | ✅ done | `ingest/unlimited-ocr/grounding.py`, `overlay.py`, `ops/unlimited-ocr-grounding-prove.py` — **15 passed** |
| **0b** — sidecar up, env pointed at it | ✅ **live on 206** | venv uvicorn host `:9011` (CUDA 12.9 image vs driver 12.0 — not docker); `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:9011` and `deploy/product/.env.example` points at `http://shinrai-unlimited-ocr:9010` (never `:1`); compose healthcheck requires `grounding: true`; prove **exit 0**, items=1 |
| **0c** — `runtime/` (§7A) | ✅ done | `projects/shinrai/factory/drawing_pipeline/runtime/` — fingerprint · canary · cache · lease · isolate; **10 passed** including `test_same_input_same_output` (fresh process), canary disagreement → SUSPECT, unknown literal does not null IR, killed run resumes identically |
| **2** — RENDER (`page_renderer.py` + `preprocess.py` + `restore.py`) | ✅ §4.1 / 1b | **re-ran 2026-09-17:** linear8 **40 passed**; corpus **69 / 160 / 0 empty / 69.0 s**. Spec names `page_number` / `image_path`; `page_renderer.py` is the import wrap. Manifest carries `upright_applied`, `page_numbers`, `image_paths`. Restoration undeployed → empty set |
| **3** — `ocr/paddle.py`, `unlimited.py`, `normalize.py` | ⚠ engines live; Dual 69 stale | named `normalize` · `pdftext.from_runs` / `extract_runs` · engine wraps of `linear8.dual_ocr`. Dual 69 still uocr 0/0 |
| **3b** — `ocr/coords.py` | ✅ round-trip | `page → crop → page` identity within 1 px for ×1..×4; `round_trip_rotated` inverts the polygon (±2° / 0°) within 1 px; unknown `space` is KeyError |
| **3c** — `ocr/regions.py` | ✅ cluster identity | three sources (`paddle`, `uocr`, `ink_cluster`); no IoU constant; a missed callout is still a region; `4-`+`φ12` and `4-φ12` are one region |
| **4** — `ocr/consensus.py`, `region_refiner.py`, `treatments.py` | ✅ Test 3 + pixels | 24 named rungs **are images**: page rungs = preprocess variants; region rungs snap-crop × scale × extra; contact sheet is pixels with a 16 px separator; undeployed ESRGAN/SwinIR is the empty set. 48 calls/page. Unresolved disagreement is not promoted |
| **Stage 3** — MEASURE (`geometry/*`) | ✅ unit-closed | `page.measure` always returns 22 keys; millimetres from `px_per_mm` never from a nearby φ. Learned producers empty without weights |
| **Stage 4** — ASSEMBLE (`evidence/*` · `ir/parts.py`) | ✅ unit-closed | §4.4 / §4.4a / §4A: one document-level package, N parts × M pages, nothing cropped. Tests 1, 5, 8–11 plus synthetic 17/18. Real KS-452 / TN-YO PDFs remain a corpus gate. **243 passed** (2026-09-18) |
| **10** — `pipeline.py` | ✅ nine stages live | nine named stages, **189 lines**, branch lint, no `crop`. CLI `python -m drawing_pipeline DRAWING --out JOBDIR`. Sidecar `drawing_pipeline/sidecar.py` + `drawing_pipeline/Dockerfile`. Compose `FACTORY_PIPELINE_MODE` default **`drawing_pipeline`**. **574 passed**, 1 skipped (2026-09-19) |
| **Stage 5** — INTERPRET (`semantic/*`) | ✅ closed | working doc [`DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE5-DOCUMENT-2026-09-18.md). Schema has no coordinate field. Tests 2, 4, 6, 7, 14, 15. Plugin table: empty `FACTORY_INTERPRET_URL` falls back to `PLUGINS["cpu"]` (no CUDA). GPU POST stays opt-in. **343 passed**, 1 skipped (2026-09-18) |
| **Stage 6** — REPRESENT (`ir/*`) | ✅ closed | working doc [`DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE6-DOCUMENT-2026-09-18.md). Features / dimensions / relationships / constraints; coords from Stage 4 ids. Tests 5, 6, 7 mutants + 14, 15. **389 passed**, 1 skipped (2026-09-18) |
| **Stage 7** — BUILD (`cad/*`) | ✅ closed | working doc [`DRAWING-PIPELINE-STAGE7-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE7-DOCUMENT-2026-09-18.md). Solve · standards · sheetmetal · feature tree (§11.1–11.4). Thread = tap-drill cylinder + annotation. GCS move is disagreement. キリ stamps through-drill Ø. アルミ harvests as `AL` |
| **10d** — `cad/cam.py`, the **primary deliverable** | ✅ unit-closed | Test 19: `rectangle XL=306 YL=50` · `circle dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10` · `obround XL=17 YL=12 angle=90 count=3 pitch=143`. No solver, no OCCT, no STEP. `cad.cam` on `FUNCTIONS` |
| **Stage 8** — VERIFY (`cad/validate.py` · `cad/dfm.py`) | ✅ unit-closed | working doc [`DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE8-DOCUMENT-2026-09-18.md). Five named checks; BRepCheck + STEP round-trip on a kept OCCT `shape`; outline extents from the B-rep bbox; mass prefers solid volume; DFM hole-or-slot-to-bend, relief, harvested flanges. CadQuery 2.8.0 + build123d 0.11.1 in the `dev` extra. Status stays `proposed`. **541 passed**, 1 skipped (2026-09-19) |
| **Stage 9** — DELIVER (`cad/deliver.py`) | ✅ unit-closed | working doc [`DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md`](DRAWING-PIPELINE-STAGE9-DOCUMENT-2026-09-18.md). `cam_records` primary (M12→10.3); BOM cut length; AP242 `model.step` / `formed.step` from a kept solid; `flat.dxf` real; `pmi.json` is the resolved rows; per-part files; nest `document.step`; derived `drawing.svg` / `drawing.pdf`; `model.stl` / `preview.png`. **570 passed**, 1 skipped (2026-09-19) |
| **10b** — golden set (§4A classes) | ✅ unit-closed | working doc [`DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md`](DRAWING-PIPELINE-10B-10C-DOCUMENT-2026-09-19.md). Five frozen `pipeline.run` snapshots under `tests/goldens/`: CAD ink · hand-drawn · bundle · multi-part · annotated. Status stays `proposed`. A diff is reviewable, not a skip-score |
| **10c** — every registered operator | ✅ unit-closed | `test_every_registered_operator_is_reached` walks every `FUNCTIONS` table; `cad.dof` is reached from `cad.build`; every `engine.CLASSICAL` producer wins once. Nested imports and `STAGE_FNS` count as reach |
| **11** — Dual 69 A/B vs `pipeline_a` | ❌ measurement | not a unit gate. Dual 69 stays stopped. `:8009` is not killed. Sidecar MODE is wired; Dual 69 is the remaining measurement |

Measured so far: Stage 1 rastered **69 files / 160 pages**; Stage 2 dual read posted those 160 pages with
**paddle 12 784 items / 51 377 chars, uocr 0 / 0** (that run was `absent_by_config` — 0b is now live; Dual
read has not been re-run against the sidecar). **2026-09-17:** Stage 2 READ code is in `drawing_pipeline/ocr/`
as named functions (`FUNCTIONS` dump is the debug list). drawing_pipeline **46 passed**; linear8 **40 passed**.
The 24-treatment ladder is pixels (Stage 1 variant cache + snapped crops), not a name list.
Dual 69 against live `:9011` is still the measurement leftover, not a code gate.

Founder directive: replace the Factory drawing-understanding flow with one simple deterministic evidence
pipeline — eleven fixed stages, dual OCR with consensus refinement, deterministic geometry owning coordinates, Qwen owning
semantics through skills, everything provenance-traced. Standing amendments from the same day, all binding
here: **no conditional checkpoints**, **no conditional loop**, and **cost is not a constraint**.

Preceding design note (background, superseded on structure by this document):
[`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md).
What `:8420` runs today, for contrast: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).

---

## 0. BLUF

The migration survey required by §30 of the directive was run first, against live source. It returned one
large result and three corrections, and those corrections are the reason this document exists before any
code does.

**The large result: most of this pipeline already exists and is proven.** Ink geometry, `InkHoles`,
`px_per_mm`, outline extraction, OCR bbox handling, dimension parsing, the IR, feature normalisation, Qwen
extraction, `verify.py` and all three CAD emitters are present, tested, and correct. §1 locates each one by
file and symbol — **every one of them is reused by import, not rewritten.**

**What is missing falls in two waves.** The first, from the survey itself: orchestration, the consensus
mechanism, a spatial-evidence layer, and eleven skill files. The second was found by **measuring the actual
customer corpus** (§9.0) and is larger: learned and **freehand** geometry producers (86 % of pages are
scanned, and one whole file is hand-drawn), a **colour** channel (16 % of pages carry highlighter that
greyscaling destroys), **bundle segmentation** (16 of 28 multi-page files are stapled bundles, not
documents), the **proper-CAD chain** (constraint solve · K-factor unfold · ISO/JIS tables · re-dimensioning ·
DFM), and the **runtime spine** that makes any of it reproducible (§7A). §1.3 lists both waves.

**Correction 1 — the closed feature union the directive warns about does not exist any more.** §17 says
*"The old closed feature union must NOT be recreated."* It was already opened. `SemanticFeature` in
`kernel/factory_kernel/ir.py:395` carries a free-form `feature_type: str`, `extra="allow"`, and exactly the
status vocabulary §17 asks for. `SemanticDimension` (`:229`) and `Relationship` (`:569`) are the same shape.
Rebuilding them would *lose* working code. The closed union that must never widen is a different object
entirely — the **`ApprovalActionKind` moat union**, sacred invariant #2, which has nothing to do with CAD.

**Correction 2 — §22 contradicts a recorded founder directive.** §22 says *"Only verified/validated
Engineering IR reaches CAD generation."* The standing rule is the opposite: **Factory must always produce a
3D model and flag defects for the human; never refuse to generate.** This document keeps the standing rule:
CAD emission always runs, and *readiness* (`draft` / `review_required` / `quote_ready`) is a derived label,
not a gate in front of the emitters. §4.7–4.9 explains why that is also the condition-free answer.

**Correction 3 — §7 as written is a conditional loop, which the founder has since forbidden.** §7 says
*"If they disagree → REFINE → repeat"*. §24 of the same directive says no conditional pipeline logic, and
the founder has now said no conditional loop at all. **Resolution: a fixed refinement ladder.** Every OCR
region runs the same fixed TREATMENT GRID, every time, whether the engines agreed on the first one or not. Consensus
stops being a loop predicate and becomes a **computed field**. **§2c** specifies the grid and shows why the
loop was never possible: both engines are deterministic, so re-reading the same pixels returns the identical
answer — a loop would **spin, not converge**. §3 audits every other implied branch.

**Correction 4 — the target schema, from the corpus's own ground truth (added after `DATASET_REPORT.md`).**
One document pairs a drawing with **screenshots of the shop's CAM `パターン作図` dialog**, showing what a
human typed to reproduce it. The expected output is therefore **a list of `{primitive, size, rotation,
count, pitch, offset}` records** — not a B-rep, not prose. §4.7–4.9 is re-aimed accordingly: `cam_records.json`
is the **primary** artifact and STEP/flat-DXF/derived-drawing are secondary. The evidence pipeline
(stages 1–6) is unchanged — an outline plus holes with centres, diameters, counts and pitches **is** that
record set. Full reconciliation, including six further corrections, in **§9.0.3**.

Everything else in the directive is adopted as written.

---

## 1. Migration survey (directive §30) — run 2026-09-16 against live source

### 1.1 The eleven locations

| # | Directive asks for | Found at | Key symbols |
|---|---|---|---|
| 1 | ink geometry implementation | `vision/engineering_parser/` | `ink_faces.part_face()` · `thick_ink()` · `thick_kernel_px()` · `ink_dimensions.detect_dimension_lines()` / `DimLine` · `ink_loops.LoopCandidate` / `InnerRegion` · `circles.detect_circles()` / `DetectedCircle` / `CircleParseResult` · `hole_symbols.match_hole_symbols()` / `HoleSymbol` |
| 2 | `InkHoles` | `kernel/factory_kernel/ink_holes.py` | `InkHolePx` (`:38`) · `InkHoles` (`:47`) · `holes_from_ink()` (`:65`) |
| 3 | `px_per_mm` | `kernel/factory_kernel/dimension_binding.py` | `Span` · `SpanBinding` · `ScaleEstimate` · `bind_spans()` (`:181`) · `estimate_scale()` (`:207`) · `positioned_linears()` (`:457`) · also `geometry_cv.resolve_scale()` (`:1759`) |
| 4 | outline extraction | `vision/engineering_parser/geometry_cv.py` + `ink_faces.py` + `vision/vector_pdf.py` | `detect_part_outline()` (`:534`) · `PartOutline` (`:124`) · `extract_cv_geometry()` (`:1682`) · `CVGeometry` (`:183`) · `part_face()` |
| 5 | OCR region / bbox handling | `vision/factory_ocr.py` + `ingest/ocr-server/` | `direct_ocr_items()` · `ocr_pages_direct_detail()` · `ingest_sketch()` · `enrich_payload_with_regions()`; server contract in `ocr-server/formatting.py` = `{text, bbox[x1,y1,x2,y2], confidence, polygon}` **in the input image's pixel space** |
| 6 | dimension parsing | `kernel/factory_kernel/merge.py` + `vision/engineering_parser/dimensions.py` | `parse_ocr_dimensions()` (`:425`) · `OcrDimension` (`:228`) · `ParsedDimension` · `parse_dimensions_from_ocr()` · `harvest_sheet_thickness()` · `corner_radius_mm()` |
| 7 | SketchIR / Engineering IR | `kernel/factory_kernel/ir.py` + `engineering_ir.py` | `SketchIR` (`:610`) · **`SemanticFeature` (`:395`)** · **`SemanticDimension` (`:229`)** · **`Relationship` (`:569`)** · `REALIZED_FEATURE_TYPES` (`:375`) · `STRUCTURAL_FEATURE_TYPES` (`:385`) · `RELATIONSHIP_TYPES` (`:555`) · `parse_sketch_ir()` · `build_envelope()` · `transition()` · `add_element()` · `validated_projection()` |
| 8 | feature normalisation | `kernel/factory_kernel/hole_normalize.py` + `feature_cap.py` | `normalize_holes_in_plate()` (`:737`) · `promote_inner_circles_to_holes()` (`:56`) · `hole_inside_any_outline()` (`:201`) · `holes_off_plate_count()` (`:788`) |
| 9 | Qwen vision extraction | `vision/extract_sketch_qwen9b.py` + `vision/skill.py` | `extract_sketch_ir_qwen9b()` (`:153`) · `DEFAULT_QWEN9B_URL` / `_MODEL` · `grammar_payload_fields()` · `load_skill()` + `FACTORY_SKILLS_DIR` |
| 10 | verification | `kernel/factory_kernel/verify.py` | `verify_sketch_ir()` (`:738`) · `VerifyIssue` (`:86`) · `VerifyReport` (`:94`) |
| 11 | CAD emitters | `kernel/factory_kernel/` | `resolve.py` → `ResolvedModel` · `ResolvedSemanticFeature` · `_evidence_rank()`; `emit_openscad()` · `emit_cadquery()` · `emit_dxf()` |

**Also found, not on the list but required by §3:** page rendering is `api/main.py::_render_pdf_pages_for_job()`
(ingest `/render` sidecar) with `_render_pdf_local()` (pypdfium2) as the dev fallback, at
`FACTORY_SKETCH_RENDER_DPI` = **200** — the DPI every ink constant in the tree is calibrated against
(`ink_faces.DEFAULT_DPI`, `hole_symbols.DEFAULT_DPI`, `ink_loops.DEFAULT_DPI`, `sketch_verdict.DEFAULT_DPI`).
Do not change it.

### 1.2 What the survey proves about §17 / §18 / §20

The directive's open-IR requirements are **already implemented**, field for field:

```python
# kernel/factory_kernel/ir.py:395
class SemanticFeature(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: Literal["feature"] = "feature"
    id: str
    feature_type: str                       # ← OPEN. any manufacturing feature name
    center: Vec2 | None = None
    params: dict[str, Any] = {}
    bbox: list[float] | None = None
    confidence: float | None = None
    source: str | None = None               # ocr | vlm | cv | merge | operator
    status: str = "proposed"                # proposed | verified | modified | rejected | added
    linked_dimensions: list[str] = []
    linked_ocr: list[str] = []
    def realizable(self) -> bool: ...        # emitter can build it — or it survives as data
```

That is §17's schema exactly, including "unknown features must survive": a `feature_type` outside
`REALIZED_FEATURE_TYPES` is carried, not dropped, and `STRUCTURAL_FEATURE_TYPES` records which absences are
real geometry gaps rather than cosmetic. `SemanticDimension` covers §18 (`dim_type` open, `tolerance`,
`linked_ocr`). `Relationship` covers §20 (`type` deliberately loose "kept loose — carry unknowns").

**Therefore `ir/engineering_ir.py` in the directive's module tree is NOT a new file.** It is a thin
re-export plus the evidence-linking helpers that do not exist yet. Writing a parallel IR would fork the
schema the emitters, the verifier, the HITL envelope and 241 existing tests all read.

### 1.3 What genuinely does not exist

| Missing | Why it matters | New file |
|---|---|---|
| **`ConsensusOCR` + refinement ladder** | the directive's central new mechanism (§7). Nothing in the tree compares two engines. The closest thing, `callout_ocr.merge_callout_reads()`, re-reads one engine and records disagreement as a *note* | `ocr/consensus.py`, `ocr/region_refiner.py` |
| **Unlimited-OCR bounding boxes** | the model emits `<\|ref\|>…<\|det\|>` grounding and `ingest/unlimited-ocr/server.py` **deletes it** with two regexes. Without it there is no second positioned reader | sidecar change — §8.1 |
| **Unlimited-OCR running at all** | `deploy/product/.env:31` points it at `http://127.0.0.1:1`, unroutable | deployment — §8.2 |
| **Spatial evidence layer (§13)** | `hole_pattern.py` produces *semantic conclusions* (a pattern). §13 wants *evidence relations* (same radius, collinear, rectangular arrangement) with no conclusion attached | `geometry/spatial.py` |
| **Evidence package models (§14)** | the tree passes a `ValidationResult` and an ad-hoc ingest payload. There is no typed evidence object | `evidence/models.py`, `builder.py`, `provenance.py` |
| **Eleven of fifteen skills (§16)** | `vision/skills/` holds four: `cad_extraction.md`, `cad_reverify.md`, `doc_genius_markdown.md`, `engineering_understanding.md` | `semantic/skills/*.md` |
| **The thin orchestrator** | `factory_pipeline.py` is 4,450 lines with the 18-step tree in it | `pipeline.py` (target: **under 200 lines**) |

**Added after the dataset was measured (§9.0) — none of these existed in the first survey:**

| Missing | Why it matters | New file |
|---|---|---|
| **Learned geometry producers** | SAM masks, M-LSD segments, a JIS symbol detector, layout, restoration — nothing learned contributes geometry today | `geometry/learned/*` (§6.1.1) |
| **Freehand producers** | `452-KS-452` is entirely **hand-drawn**; every current producer assumes CAD ink and JIS line weight | `geometry/freehand.py` (§4A.2) |
| **Colour annotations** | 16 % of pages carry highlighter, 8 % red — all destroyed by greyscale today | `geometry/annotations.py` (§4A.3) |
| **Bundle segmentation** | 16 of 28 multi-page files are stapled bundles, not documents | `ir/parts.py` (§4A.1) |
| **The proper-CAD chain** | no constraint solver, no K-factor unfold, no ISO/JIS tables, no re-dimensioning, no DFM | `cad/*` (§4.7–4.9) |
| **The runtime spine** | no determinism guarantee, no plane fingerprint, no canary, no cache, no lease | `runtime/*` (§7A) |

Everything else is an import.

---

## 2. Trust boundary (directive §2 / §31) — unchanged, restated as law

```
PaddleOCR + Unlimited-OCR   →  recognised TEXT
deterministic geometry      →  COORDINATES and physical geometry evidence
  (vector paths · OpenCV · EDLines/EDCircles · scikit-image · Shapely · SciPy)
Qwen + skills               →  SEMANTIC interpretation
Engineering IR              →  the structured representation
verify.py                   →  final deterministic validity
human approval              →  manufacturing authorisation
```

The second line says **deterministic geometry**, not "OpenCV". OpenCV is one implementation of that rule and
frequently not the best one — §6.0. What the boundary requires is that a coordinate is *computed from the
ink by an exact method whose error is reportable*, never sampled from a model.

**This does not exclude models from the geometry stage — §6.1.1 puts several there deliberately.** The line
is drawn between *proposing* and *measuring*, not between classical and learned:

> **A model may propose a candidate and may direct attention. It may never be the source of a number.**

SAM proposes a mask; a Shapely-refined contour is the outline. M-LSD proposes a segment; a total-least-
squares fit is the line. A detector proposes a symbol box; a deterministic measurement inside it is the
value. Qwen proposes *where to look again*; the same exact fits produce whatever is found there.

**Qwen may never manufacture a coordinate, a dimension, a circle, or any geometry not present in the
evidence.** This is not a style preference: a VLM's own bbox scored **IoU ≈ 0** against known positions on
this stack, which is why the existing architecture put deterministic extractors in front of the model. The
enforcement is structural, not instructional — §7.3.

---

## 3. The conditional audit

The founder's instruction is *no conditional checkpoints and no conditional loop*. The directive's own prose
implies a branch in seven places. Each is resolved below **without** an `if`, using one of three devices:

- **Total function** — always runs, returns an empty/None result when there is nothing to say.
- **Reduction** — `argmax` / `max` over a computed candidate set. An aggregation, not a fork.
- **Fixed grid** — exactly N treatments, unrolled; N copies of the same three lines would be identical.

| § | Directive text implying a branch | Resolution |
|---|---|---|
| 3 | "Accept PNG/JPG/WEBP/PDF… For PDFs: page renderer" | **one** `render()` returning 1..N `Page`s for any input. A PNG is a one-page set. No file-type branch |
| 5 | "When Unlimited has no bbox, associate its text with the region" | `bbox = provided or region` — a default in a total function. Never a fabricated box |
| **7** | **"If they disagree → REFINE → repeat"** | **a fixed grid of 24 image treatments, every region, every time.** Both engines are deterministic, so re-reading the same pixels is a provable no-op — the loop would spin, not converge. Consensus is computed at the end, never tested during — §2c |
| 8 | "use OpenCV initially" for hole detection | OpenCV is **one producer among six**, and its output is refined by an exact fit before it becomes a coordinate. §6.0 / §6.5 |
| 9 | outline priority "1. vector 2. heavy ink 3. opencv" | all **four** producers always run and produce scored candidates; `argmax` selects. `source` records which won. No fallback chain — §6.0 generalises this to every geometry job |
| 11 | "If `px_per_mm` exists: {center_mm, diameter_mm}" | the mm conversion always runs and yields `None` without scale. Optional output, not a branch — and never a fabricated diameter |
| 21 | "If a feature is not sufficiently supported: status = proposed" | `status` is *computed* from evidence for every feature, always. A total function over the evidence set |
| **22** | **"Only verified IR reaches CAD generation"** | **a gate, and it contradicts the standing always-emit-CAD rule.** Emission always runs; `readiness` is a derived label. §4.7–4.9 |

**Two loop predicates that would have survived in a naive reading are gone**: "did they agree yet" and "did
the region change". Neither exists. The only iteration in the pipeline is `for` over a fixed collection —
pages, regions, treatments, candidates — and iterating an empty collection is not a decision.

**A mechanical gate for the claim.** `drawing_pipeline/` is linted for `if` / `elif` / ternary / `while` /
`break` / `continue`, outside a declared allowlist (schema validation, `max`/`argmax` internals, and
`except` handlers). If the claim is worth making it is worth enforcing, not reviewing.

### 3.1 Cost is not a constraint

Founder directive, 2026-09-16. Every "run all of them, always" in this document — 24 treatments on every
region (§2c), every producer classical and learned (§6.0), both VLM looks (§4.5), every repair operator
(§4.7–4.9) — rests on it. **Cost is measured and reported, never used to decide whether work happens.**
Where a number is large it is stated plainly (§9.4) so a run can be planned, and the answer to an expensive
stage is batching (§2c), never a cap.

---

## 4. The nine stages

> ⚠️ **AMENDED 2026-09-22 — the spine is TEN.** A tenth stage, **S5b BIND**, was added between INTERPRET
> and REPRESENT, and `STAGES` in `pipeline.py` names it. The reason is in
> `DRAWING-PIPELINE-V2-2026-09-21.md` §5.1 and §7: binding a read number to a measured span needs both
> lanes, and the four modules that were each doing a quarter of it — `wire._sized`, `scale.py`,
> `ir/features._params`, `represent._link_dims` — could none of them see the other three. The rule below
> is unchanged and BIND obeys it: one verb, one job, runs on every drawing, never skipped.

Fixed sequence. Every stage runs on every drawing. No stage is skipped, no stage returns early.

**Each stage is one verb with one job.** An earlier draft had eleven, and four of them were not stages:
normalising is part of reading, preprocessing is part of rendering, relationships are part of building the
IR — and "verify → CAD" was one line hiding three genuinely different jobs (build the solid, prove it,
ship it). Consolidating the first three and splitting the last gives nine stages that each earn their place.

| # | Stage | Job | Module | Detail |
|---|---|---|---|---|
| 1 | **RENDER** | pixels, upright and square, plus every variant | `page_renderer.py` · `preprocess.py` | §4.1 |
| 2 | **READ** | what the sheet says, agreed by two engines | `ocr/*` | §4.2 |
| 3 | **MEASURE** | where everything is, in pixels then mm | `geometry/*` | §4.3 · §6 |
| 4 | **ASSEMBLE** | one document-level evidence package, N parts × M pages | `evidence/*` · `ir/parts.py` | §4.4 |
| 5 | **INTERPRET** | what it means, in references never coordinates | `semantic/*` | §4.5 |
| 6 | **REPRESENT** | Engineering IR + relationships + constraints | `ir/*` | §4.6 |
| 7 | **BUILD** | solve, feature tree, unfold, standards → the solid | `cad/*` | §4.7–4.9 · §11.1–11.4 |
| 8 | **VERIFY** | prove it matches the drawing and can be made | `verify/*` · `cad/validate.py` · `cad/dfm.py` | §4.7–4.9 · §11.5–11.6 |
| 9 | **DELIVER** | **`cam_records.json`** (primary) · then STEP · flat DXF · derived drawing · BOM, per part | `cad/cam.py` · `cad/deliver.py` | §4.7–4.9 · §11.7 |

> **Anchor note.** The detailed subsections keep their existing numbers — **§6.x** for everything inside
> MEASURE and **§11.x** for everything inside BUILD/VERIFY/DELIVER — because they are cross-referenced
> throughout this document and in the build order. The nine names above are the pipeline; those numbers are
> stable anchors into it.

### 4.1 Stage 1 — RENDER *(pixels, upright and square)*

Every source is rendered to page PNGs at **200 dpi** through the existing
`_render_pdf_pages_for_job()` / `_render_pdf_local()` pair, lifted into `page_renderer.py` unchanged.
Identity is mandatory and travels with every downstream item:

```json
{ "page_id": "page_001", "page_number": 1, "image_path": "…",
  "width_px": 2400, "height_px": 3400, "dpi": 200, "source_file": "…",
  "native_dpi_x": 149.3, "native_dpi_y": 133.9,   // D2/D3 — what the scan actually held
  "pixel_aspect_source": 1.115,                    // >1 means circles were ellipses in the source
  "page_rotate": 270, "upright_applied": true }    // D4
```

**Two rules here exist because of measurement, not taste (§9.0):**

**Render the PAGE, never the embedded image.** 86 % of these scans have **non-square pixels** — median 8.5 %
distortion, a third over 10 %, extremes 0.5× to 2.1×. Extracting the embedded raster hands every downstream
producer an image in which **a drilled hole is an ellipse**, which breaks circle detection, `same_radius`
evidence, and the idea that `px_per_mm` is one number. Rendering the page at a uniform DPI resamples to
**square pixels**, and every producer downstream is then correct by construction. `native_dpi_x/y` is still
recorded, because an 11 % resample is information the fitters should weight, and because a page whose native
resolution is 134 dpi is information-poor no matter what it is rendered at.

**Establish a canonical upright page before any geometry runs.** Only **39 %** of these pages are upright:
71 carry `/Rotate 270`, 19 carry 90, 8 carry 180, and **6 files are mixed within themselves**. `pypdfium2`
honours `/Rotate` — verified on a rotated complex-tier page — but the ingest `/render` sidecar must be
**checked, not assumed**, and a page rendered sideways is not a degraded read, it is a wrong one: the OCR
lane sweeps orientations, the **geometry lane does not**. Sideways, `dimension_binding`'s "the width sits in
the band above or below the outline" is looking along the wrong axis, and §6.9's "a top view shares X" is
false. Orientation is resolved once, here, and recorded — never re-litigated downstream.

**Two pages are photographed on a desk, not scanned** (§9.0.3) — wood grain, perspective, uneven lighting.
Deskew corrects rotation, not **perspective**: a page photographed at an angle has a projective distortion
that makes every measured span wrong by a position-dependent factor. A dewarp producer (four-corner page
detection → homography) runs on every page and is an identity transform on a flat scan.

200 dpi is retained deliberately even though it **upsamples** most pages (median native 148 dpi): every ink
constant in the tree is calibrated at it, and sub-pixel fitting is better served by the finer grid than by
matching the source exactly.

Vector segment extraction (`vision/vector_pdf.py`) **also** runs on every source and returns an empty list
for a raster — an extra evidence channel, never an alternative path.

#### 1b — Preprocess variants *(part of RENDER)*

One reusable component, no drawing-specific variants. Produces a named dict:
`original · gray · clahe · denoised · adaptive · binary · deskewed · upscaled_3x`
**· `restored_esrgan` · `restored_swinir`** — learned restoration (§6.1.1), always produced, **always
additional**. ⚠ **The colour channel is extracted BEFORE any greyscale conversion** (§4A.3): 16 % of pages
carry highlighter and 8 % carry red ink, and greyscaling destroys the customer's own emphasis marks.
`original` therefore stays RGB and is the input to `annotations.py`. The original never stops feeding its own producers, and a candidate found only in a restored
variant is flagged `restored_only`: super-resolution genuinely invents strokes, and a hole that exists only
after ESRGAN is a hypothesis, not a hole.
Computed lazily per name and cached per page, so "every variant always available" costs nothing unused.
The ladder (§5) and the geometry engine (§6) both draw from here — one preprocessing implementation, two
consumers, which is the point of making it a component.

### 4.2 Stage 2 — READ *(two engines must agree)*

#### 2a — Dual OCR

Exactly two engines, fixed. No third is added.

| | Endpoint | Contract |
|---|---|---|
| **OCR-A — PaddleOCR** | `ocr-server` `POST /ocr`, `language=auto`, `orientations=0,90,270` | `{text, bbox[x0,y0,x1,y1], confidence, polygon}` in the **input image's** pixel space |
| **OCR-B — Unlimited-OCR** | `unlimited-ocr` `POST /v1/parse` (+ grounding, §8.1) | `{text, bbox?, label}` |

`language=auto` is retained exactly: the JA engine **transliterates** Latin rather than reading it — measured
on the live engine 2026-09-15, `3.2t` returns as `3.2ł`, and that `t` is the extrude height. Both engines
read the **same** preprocessed variant of the **same** region, which is what makes boxes comparable.

**PaddleOCR's bbox is the primary deterministic text location.** Unlimited-OCR's is used when the grounding
mode supplies it and is **never fabricated**: with no box, the read is associated with the current refinement
region and flagged `bbox_source: "region"`. A reading whose location is the region it was cropped from is
honest; an invented rectangle is not.

#### 2b — Normalise *(comparison needs one spelling)*

A tiny total function with **no engineering meaning in it**. Whitespace · full-width→half-width digits ·
Unicode confusables · `Φ`/`φ`/`⌀`/`Ø` → `φ` · `×`/`x`/`✕` → `×` · Japanese punctuation · `±` spacing.

```
OCR-A "Φ12 ± 0.02"  ─┐
                     ├─→  "φ12 ±0.02"   (equal)
OCR-B "φ12±0.02"    ─┘
```

Per §26, all three forms are preserved on every read and none is thrown away:

```json
{ "original_text": "面取り", "normalized_text": "面取り", "language": "ja" }
```

Nothing is translated before interpretation. `面取り` reaches Qwen as `面取り`.

#### 2c — The consensus ladder *(the central mechanism, made condition-free)*

**Why not loop until they agree?** Because a rung is not an *attempt*, it is a **treatment** — and once the
distinct treatments are exhausted, another pass is a **provable no-op**:

> **Both engines are deterministic.** PaddleOCR is classical inference. Unlimited-OCR runs at
> `temperature=0.0` in the sidecar. **Same pixels in → same characters out, every time.**
> So a loop that keeps re-reading after the treatments run out does not converge — it *spins*, returning
> the identical disagreement forever.

Which means "loop until they agree" and "run every treatment" produce **the same answer**. The difference is
only that the loop cannot tell when it has finished, and the enumerated set always can. That is the real
reason there is no `while` here — not a budget, and not a cap.

**But four was too short, and that was a genuine flaw.** The menu was arbitrarily small. Cost is not a
constraint (§3.1), so the fix is not a loop — it is a **bigger menu**: run the whole treatment space, on
every region, every time.

**The treatment grid — 24 treatments, all always run.**

*Page-level* (one pass over the whole page; every region takes its result from it):

| # | Treatment |
|---|---|
| 1–4 | original · grayscale + CLAHE · denoised · globally deskewed |
| 5–6 | Otsu binarised · Sauvola/adaptive binarised |
| 7–8 | Real-ESRGAN restored · SwinIR restored |

*Region-level* (per crop — this is where **resolution** is bought, and the whole point of the ladder):

| # | Treatment |
|---|---|
| 9–10 | tight crop native · padded crop 25 % native |
| 11–13 | tight crop ×2 · **×3** · ×4 |
| 14–16 | tight ×3 + CLAHE · + Otsu · + Sauvola |
| 17 | tight ×3 + **morphological close** — repairs the broken strokes a fax leaves |
| 18–20 | tight ×3 deskewed · rotated −2° · rotated +2° |
| 21–22 | tight ×3 on the ESRGAN page · on the SwinIR page |
| 23–24 | padded ×3 (context for a clipped leading digit) · inverted polarity |

**24 treatments × 2 engines = 48 readings per region, always the same count.** That uniformity is what makes
a corpus table comparable — a row is never short because a loop exited early.

**And running them all buys something early stopping cannot have: an agreement *profile*.** A loop that
stops at first agreement learns only *that* they agreed once. Running the grid tells you they agreed under
**17 of 24 treatments** — or under 1 of 24. Those are very different facts about the same reading, and only
the second design can tell them apart. A number that survives seventeen independent image treatments is
corroborated in a way a single lucky pass never is, so `agreement_support` becomes a real confidence term
rather than a boolean.

**The cost is affordable because the batching is, and batching needs no condition.** Naively this is
`24 × 2 × N_regions` calls per page — 9,600 on a dense sheet. Instead, for each (treatment, engine) the
region crops are **composited into one contact sheet** with wide separators and sent as a single request;
boxes map back unambiguously by tile. That is **8 page-level + 16 region-level = 24 passes × 2 engines = 48
calls per page**, independent of region count — about **7,700 calls for the whole 160-page corpus.**

**Adding a treatment is additive** — a row in the grid, not a branch, and not "more of the same work". If
someone later finds that a 25th treatment recovers readings the other 24 miss, it joins the grid and every
region gets it. What is *not* possible is trying the same treatment twice and hoping for a different answer.

**Crops never bisect a glyph.** A crop box is snapped outward to the connected ink components it touches
(the same components stage 6 computes anyway, §6.1). This is a property of the crop function, not a check:
a tight crop around `660` that clipped the leading `6` would make both engines read `60` and *agree* — the
one way this mechanism can produce a confident wrong number. Snapping makes that inexpressible.

**Consensus is computed, not tested.** After all 48 readings, the settled text is the `argmax` of an
agreement-weighted vote across treatments — not the first match found:

```json
{ "text": "φ12 ±0.02",
  "consensus": true,
  "treatments_run": 24,
  "agreement_support": 17,        // agreed under 17 of 24 — the profile, not a boolean
  "agreement": 0.94,              // continuous, [0,1]
  "settled_by": ["t13_tight_x3", "t17_morph_close", "t21_esrgan", "…"],
  "dissenting": [ { "treatment": "t9_tight_native",
                    "paddle": "φ12 ±0.02", "uocr": "φI2 ±0.02" } ],
  "final_bbox": [...],            // page coords · ink-snapped cluster bbox — §2d
  "paddle_bbox": [...],           // the detector's own box, kept for provenance
  "uocr_bbox": [...] | null,      // null when grounding supplies none — never fabricated
  "cluster_refs": ["glyph_041", "glyph_042"],
  "region_sources": ["paddle", "uocr", "ink_cluster"] }
```

Nothing is pruned: all 48 readings are retained, and `dissenting` names the treatments under which the
engines disagreed — which is diagnostic in its own right. A region that only agrees under the restored
variants is telling you the source ink is damaged; a region that agrees everywhere *except* the upscaled
crops is telling you the crop is clipping something.

`agreement` is continuous in [0,1] — **no threshold decides anything**. **An unresolved disagreement is
never silently promoted**: it carries `consensus: false`, `agreement_support: 0`, both readings, a near-zero
`agreement`, and it therefore loses every downstream `argmax` without anything rejecting it.

**No safety bound is needed**, because there is no unbounded loop to bound. The grid is the bound, and it is
a bound on *distinct work* rather than on effort — which is the only kind of bound that costs nothing when
cost is not a constraint.

#### 2d — Where a candidate bounding box comes from

A one-line answer — "whatever boxes the engines returned" — leaves the hardest part of a dual-reader design
unstated: if Paddle returns 300 boxes and Unlimited returns 280, *which Paddle box and which Unlimited box
are the same thing?* Matching them by IoU needs a threshold, and a threshold is a condition. The ink removes
the problem.

**Three independent sources contribute candidate boxes, all always:**

| Source | Contributes |
|---|---|
| PaddleOCR whole-page boxes | the primary deterministic text locations |
| Unlimited-OCR whole-page boxes | a second opinion, where grounding supplies one (§8.1) |
| **Ink glyph clusters** (§6.6, Fletcher–Kasturi) | **text neither engine read at all** |

The third source is the one worth having. A callout both engines missed at whole-page resolution still has
glyph components on the page, so it still becomes a candidate region and still descends the ladder — where
the ×3 upscale treatments are exactly what makes a missed callout readable. Without them, the
ladder can only improve reads that already exist.

**Region identity comes from the ink, so no threshold is needed.** Glyph clusters are pairwise disjoint by
construction (§6.6). A candidate box is therefore resolved to *the set of clusters it touches*, and two boxes
that resolve to the same cluster set **are the same region** — a lookup, not a match. Regions are the
connected components of the box↔cluster incidence graph (union-find), and each region's extent is the
bounding box of its clusters.

This settles four things at once:

1. **Pairing is free.** Both engines read the same region crop under every treatment, so their readings are paired by
   construction. Nothing is matched by IoU, and there is no `AGREE_IOU` constant anywhere in this design.
2. **Tokenisation differences vanish.** Paddle returning `4-` and `φ12` as two boxes and Unlimited returning
   `4-φ12` as one resolve to the same clusters, therefore the same region.
3. **`final_bbox` is defined**: the ink-snapped bbox of the region's clusters, **in page coordinates** — not
   an engine's rectangle. The text box is owned by the ink for the same reason every other coordinate is.
   Each engine's own box is retained beside it as `paddle_bbox` / `uocr_bbox` for provenance.
4. **Crops never bisect a glyph** (§4.5), because the crop is derived from whole clusters.

Nothing is filtered. Prose, the title block and company names all descend the ladder, contribute no
dimension, and cost only time.

#### 2e — The coordinate contract

Every region-level treatment crops from the page and upscales, so every engine reply arrives in **crop pixel space** and must
be mapped back:

```
page_xy = crop_origin_px + returned_xy / upscale_factor
```

This is stated as a contract because it is precisely the class of bug this repository has already been bitten
by — `ingest/ocr-server/imageprep.py`'s own docstring records that an upscale without a rescale back
*"silently corrupts the bbox TRUST spine (the citation primitive)"*, and that the two axes must be inverted
independently. Three rules follow, all testable:

- Every box carries the space it is in (`space: "page" | "crop"`) until it is mapped; nothing crosses a
  module boundary in crop space.
- The mapping is round-trip tested on synthetic fixtures: `page → crop → page` must be identity within 1 px
  under every treatment, for every upscale factor, including the deskewed and rotated ones where a rotation is also inverted.
- Rotated-pass boxes are folded back by the existing `ocr-server/orientation.py` machinery, which already
  recomputes the axis-aligned box from the mapped polygon rather than rotating the rectangle — a rotated
  quad's corner *order* changes, and rotating the rectangle instead is wrong.

### 4.3 Stage 3 — MEASURE *(the geometry evidence engine)*

`GeometryEvidenceEngine`, explicitly, per §8 of the directive. **Qwen is not consulted here.**

#### 6.0 "OpenCV" is the doctrine, not the toolbox

The trust boundary says *deterministic geometry owns coordinates*. OpenCV is one implementation of that and
it is **not the best available tool for most of these jobs.** Hough is an accumulator: it quantises centres
and radii to bin resolution, and on a 200 dpi fax that is the difference between Ø12.0 and Ø12.4. Contours
are point arrays with no predicates on them. Neither does sub-pixel work, and neither reports a residual —
so nothing downstream can tell a good fit from a lucky one.

So stage 6 is restructured around one pattern, applied to every geometry job:

> **Many producers, one deterministic refiner, no fallback chain.**
> Every producer for a job **always** runs and contributes candidates to one typed pool. Each candidate is
> then **refined by an exact fit** and scored by its **residual**. Duplicates are merged, and `argmax` over
> the score selects. Which producer won is recorded as `source`; the residual becomes `confidence`.

That keeps the pipeline condition-free (no "if vector use vector, else CV") **and** raises accuracy, because
the detector is only ever a *proposer* — the number that reaches the evidence package comes from a least-
squares fit to the actual ink, not from an accumulator bin. It also means adding a better producer later is
additive: a new entry in a pool, never a new branch.

#### 6.1 The producer matrix

| Job | Producers — all always run | Deterministic refiner → score |
|---|---|---|
| **Components / text-graphics split** | `skimage.measure.label` + `regionprops`; **Fletcher–Kasturi** CC-based text/graphics separation (the classical algorithm for exactly this) | `regionprops` (`area`, `solidity`, `eccentricity`, `orientation`, `euler_number`) |
| **Lines / segments** | `cv2.ximgproc.EdgeDrawing.detectLines()` (**EDLines** — sub-pixel, parameter-light); `cv2.ximgproc.FastLineDetector`; existing `engineering_parser/lines.py` (HoughP); vector paths | total-least-squares line fit → RMS residual |
| **Circles / holes** | **`EdgeDrawing.detectEllipses()` (EDCircles)**; `skimage.measure.ransac` + `CircleModel`; contour + `cv2.fitEllipse`; existing `circles.detect_circles()` (Hough); `hole_symbols.match_hole_symbols()`; `ink_faces` voids | **Taubin algebraic circle fit** (sub-pixel centre + radius) → RMS residual |
| **Arcs** | `EdgeDrawing` arc output; curvature-segmented polylines; vector curves | fit **both** a line and a circle to each segment, keep the lower residual — a reduction, not a test |
| **Outline** | vector paths (`vector_pdf`); heavy-ink face (`ink_faces.part_face`); contour (`geometry_cv.detect_part_outline`); `regionprops` largest solid region | **Shapely**: validity, `simplify` (Douglas–Peucker), `minimum_rotated_rectangle`, area/perimeter → closure + coverage score |
| **Skew / rotation** | `skimage.transform.radon` peak; EDLines orientation histogram | angle agreement between the two → confidence |
| **Corners / vertices** | `skimage.feature.corner_harris` + **`corner_subpix`**; Shapely `simplify` vertices | sub-pixel refinement |
| **Arrowheads** (for scale) | `regionprops` on small components: high `solidity`, elongated, orientation parallel to a detected line; morphological hit-or-miss | orientation agreement with the candidate dimension line |
| **Hatch / section regions** | orientation clustering over EDLines segments (parallel, equally spaced) | spacing variance |
| **Spatial relations** | **Shapely** predicates + **`scipy.spatial.cKDTree`** + 1-D gap clustering | exact geometric predicates, not hand-rolled |

Nothing in the existing tree is deleted — every current detector stays as **one producer among several**,
which is what the migration rule asks for. What changes is that it is no longer the *only* one, and its
output is no longer the final number.

#### 6.1.1 Learned producers — models in the geometry stage

**Founder directive, 2026-09-16: use models in the geometry part freely; cost is not a constraint.** Adopted.
The pool pattern of §6.0 is what makes it safe to do so without touching the trust boundary, because it
already separates *proposing* from *measuring*:

> **A model may propose a candidate and may direct attention. It may never be the source of a number.**

That one line is not a preference. It is the measurement this architecture was built on: on this stack a
vision model's own bounding box scored **IoU ≈ 0** against known positions. What follows from it is not
"no models" — it is "models produce **masks, segments, regions and labels**; an exact fit produces the
**coordinate**." Under that rule every model below is a first-class producer.

| Job | Learned producer | What it contributes | Why it beats the classical producer |
|---|---|---|---|
| **Outline / faces** | **SAM / SAM 2** (Apache-2.0) | a pixel-accurate **mask**, prompted by a point or box inside the part | Otsu+contours fail on a faxed sheet with broken strokes and dimension lines crossing the part; SAM does not. The mask is then contoured, Shapely-refined and scored exactly like any other candidate |
| **Lines / segments** | **M-LSD** (Apache-2.0); **DeepLSD** *(licence to verify)* | segment endpoints on low-contrast and broken ink | learned detectors recover segments through fax dropout that EDLines and Hough lose; DeepLSD is explicitly designed as *deep proposal + classical refinement*, which is this section's pattern already |
| **JIS symbols** | **RT-DETR / PP-YOLOE** via **PaddleDetection** (Apache-2.0) | boxes for arrowheads · φ · R · GD&T frames · datum flags · surface-finish triangles · weld symbols · **the projection-method cone** (§6.9) | template matching breaks on hand-drawn and faxed symbol variants. Detection is the textbook tool, and PaddlePaddle is **already deployed in this stack** — no new runtime family. Training data is synthesisable from the JIS symbol set plus fax-style augmentation |
| **Page layout** | **PP-Structure** layout (Apache-2.0); **Table Transformer** (MIT) | title block · BOM/bend tables · **view frames** | finding the title block by ink heuristics is fragile; layout detection is what these models are for. Frames become §6.9's view registration input |
| **Raster restoration** | **Real-ESRGAN** (BSD-3) · **SwinIR** (Apache-2.0) | additional preprocessing variants (stage 1b) | a restored fax feeds **every** producer, classical and learned alike. The single highest-leverage model use here, because it improves the input rather than the inference |
| **Attention** | **Qwen3.5-9B** (already deployed) | *regions* where a feature looks missing or wrongly marked — §6.1.2 | the one thing no detector can do: notice its own omission |

**Three guards, all structural, none a prompt instruction:**

1. **Every learned candidate is re-fit.** A SAM mask becomes a contour becomes a Shapely polygon becomes a
   scored outline candidate; an M-LSD segment becomes a total-least-squares line fit with a residual; a
   detected symbol box becomes a crop for a deterministic measurement. **The model's own numbers are never
   stored** — only what the fit returns.
2. **`producers` records who found it.** A hole found by EDCircles *and* SAM *and* Hough is strong evidence;
   one found only by a model is recorded as such and carries a lower corroboration weight. §9.3 measures the
   **model-only rate**, which is the number that says whether the learned producers are adding signal or
   adding fiction.
3. **Restoration cannot invent geometry unchallenged.** Super-resolution genuinely hallucinates strokes, so
   restored images are **additional** variants, never replacements: the original always feeds its own
   producers, and a candidate present only in a restored variant is flagged `restored_only` and weighted
   down. A hole that exists only after ESRGAN is a hypothesis, not a hole.

A model that is not deployed contributes an empty candidate set. No branch, no fallback — the same rule as a
down OCR engine.

#### 6.1.2 The attention pass — the one thing only a model can do

A detector cannot notice what it failed to detect. A person looking at the drawing next to our overlay
can, instantly. That is a **perception** task with a **label** answer, which is exactly the safe side of the
trust boundary.

**One fixed pass, always, for every page** — not a loop, not conditional on anything:

1. Render the evidence overlay: the page with every detected hole, outline and span drawn on it.
2. Ask the model two symmetric questions: *where does a feature appear that is not marked*, and *where is
   something marked that is not on the drawing*. It answers with **coarse regions only** — coarse is fine,
   they are crop hints.
3. Run the **same deterministic producers** on those crops at upscale.
4. Whatever the fits return enters the pool and is scored like everything else.

**The model cannot place a hole; it can only say "look here."** A region it flags where no producer then
finds anything yields nothing — the model was wrong, and the record says so. A feature it flags as spurious
is **not deleted**; it is re-measured, and the fit residual decides. Nothing is removed on a model's say-so.

This is the same shape as §4.5's refinement ladder: attention is cheap and approximate, measurement is
expensive and exact, and only the second one is allowed to produce a number. `attention_yield` — how often a
flagged region produces a real fit — is a ledger column, and if it is near zero the pass is dropped without
touching any other stage.

#### 6.2 Library inventory and the licence gate

This repository has a hard rule — **nothing GPL/AGPL ships in the tree** (the `pdftoppm` rule; MinerU was
dropped at exactly this gate; and the ghostscript scare turned out to be a too-broad grep, which is its own
lesson about checking package identity rather than a substring).

| Library | Licence | Used for |
|---|---|---|
| OpenCV (`opencv-python`) | Apache-2.0 | baseline CV, morphology, template matching |
| **`opencv-contrib-python`** — `ximgproc` | Apache-2.0 | **EDLines / EDCircles / FastLineDetector / thinning**. Note: a separate wheel from `opencv-python`, and the two must not both be installed |
| **scikit-image** | BSD-3 | `regionprops`, `skeletonize`, `radon`, `corner_subpix`, RANSAC `CircleModel`/`EllipseModel` |
| **SciPy** | BSD-3 | `cKDTree`, `linear_sum_assignment`, clustering, least squares |
| **Shapely** | BSD-3 | polygon algebra and every spatial predicate |
| NumPy | BSD-3 | everything |
| **pdfplumber / pdfminer.six** | MIT | vector PDF paths — `page.lines`, `page.rects`, `page.curves` |
| `pypdfium2` | BSD-3 (PDFium) | rasterising; already vendored in `api/.venv` |
| `ezdxf` | MIT | native DXF input, if a customer ever sends one |
| scikit-learn | BSD-3 | DBSCAN for pattern/lattice candidates (optional) |
| **SAM / SAM 2** | Apache-2.0 | prompted masks for outline and faces (§6.1.1) |
| **M-LSD** | Apache-2.0 | learned line segments on broken ink |
| DeepLSD | ⚠ **verify before adopting** | deep proposal + classical refinement — the right shape, licence unconfirmed |
| **PaddleDetection** (RT-DETR / PP-YOLOE) | Apache-2.0 | the **JIS symbol detector**; Paddle is already deployed here |
| **PP-Structure layout** · **Table Transformer** | Apache-2.0 · MIT | title block, tables, view frames |
| **Real-ESRGAN** · **SwinIR** | BSD-3 · Apache-2.0 | raster restoration variants (stage 1b) — feeds every producer |
| **CadQuery** (over OCP/OCCT) | Apache-2.0 / OCCT LGPL-2.1-with-exception | B-rep solids, STEP AP242 — **already ships in this tree** |
| **build123d** | Apache-2.0 | same OCCT kernel; sketches, better selectors, assemblies, `ExportSVG`/`ExportDXF` — the second always-running emitter (§11.2) |
| `ezdxf` | MIT | the **flat-pattern DXF** with a `BEND` layer (§11.7), and native DXF input |
| FreeCAD headless | **LGPL-2.1** | ⚠ escape hatch only — mature GCS (planegcs) + TechDraw dimensioned drawings. Permissible for linking but a **founder/legal call** under this repo's no-GPL rule, not a build decision |
| ~~`python-solvespace`~~ | **GPLv3** | ❌ constraint solver — excluded outright. §11.1 builds a small GCS on `scipy.optimize.least_squares` instead |
| ~~potrace / autotrace~~ | **GPL** | ❌ raster→vector tracing. Use `skeletonize` + graph tracing instead |
| ~~PyMuPDF (`fitz`)~~ | **AGPL / commercial** | ❌ not to be introduced here. ⚠ Worth a separate check: `ingest/unlimited-ocr/server.py` already does `import fitz` for its PDF rasterising — that predates this work and is out of scope, but it should be reconciled against the no-GPL rule |

`opencv-contrib-python` is the only genuinely new runtime dependency with any weight. If it cannot be
deployed, EDLines/EDCircles simply contribute no candidates to their pools and the remaining producers carry
the job — an empty collection, not a branch.

#### 6.3 Outline (`geometry/outline.py`)

Four producers, always, then Shapely refines and scores:

```json
{ "outline": { "polygon": [...], "bbox": [...],
               "source": "vector|heavy_ink|contour|regionprops",
               "score": 0.81, "closed": true, "area_px": 812344,
               "candidates": [ ... all four, each scored ... ] } }
```

Scoring is geometric, not heuristic: is the ring **closed** (Shapely validity), what fraction of the heavy
ink does it enclose, and how far does `simplify` move it (a contour that collapses under Douglas–Peucker was
noise). The `minimum_rotated_rectangle` gives the drawn extent and orientation for free.

#### 6.4 Scale (`geometry/scale.py`)

`px_per_mm` from **dimension lines + extension lines + consensus dimension text** — never from the largest
OCR number, never by assuming a dimension is the width. The chain is the existing
`ink_dimensions.detect_dimension_lines()` → `dimension_binding.bind_spans()` → `estimate_scale()`, with two
upgrades feeding it: EDLines gives sub-pixel segment endpoints, and `regionprops`-based arrowhead detection
confirms which segments are *dimension* lines rather than part edges.

🔴 **Ordinate / baseline dimensioning — 25 drawings (16.6 %)** (§9.0.3 R4). One customer dimensions
everything from a **single datum edge** rather than in chains: a column of values all measured from the same
origin, with no chain to sum and no span between neighbours. Every chain-based mechanism here —
`perimeter_holes`' sum-to-a-side, the dimension-span binding of §6.4, the chain reading of §6.8 — silently
finds nothing on these sheets. A distinct producer: detect the common datum (a shared extension line at one
edge), then read each value as an **absolute offset** from it. Hole positions fall straight out, and they map
directly onto the CAM record's `offsetX` / `offsetY` (§9.0.3 R1).

**And the sheet often just states its scale.** `尺度 1:3` / `SCALE 1:2` sits in the title block — measured on
a real complex-tier sheet (§9.0.1) — and gives `px_per_mm = native_dpi / 25.4 × ratio` directly. It is a
printed number, so it is a first-class producer into the same pool, not a fallback. It is also the only scale
source that works on a page with no usable dimension lines at all.

A span whose two extension lines land on the outline's two edges, carrying a consensus number, is the
strongest scale evidence the drawing can offer. Multiple spans are cross-checked against each other and the
agreement becomes the confidence:

```json
{ "scale": { "px_per_mm": 8.42, "source": "dimension_binding",
             "evidence": ["span_003", "ocr_017"], "spans_agreeing": 4,
             "residual_pct": 0.6, "confidence": 0.88 } }
```

Absent evidence yields `px_per_mm: null` — a value, not a branch.

#### 6.5 Drawn holes (`geometry/holes.py`)

First-class and deterministic, never inside Qwen. Six producers feed one pool — EDCircles, RANSAC
`CircleModel`, contour + `fitEllipse`, Hough (`circles.detect_circles()`), hole symbols
(`hole_symbols.match_hole_symbols()`), and `ink_faces` voids — and **every candidate is then re-fit with a
Taubin algebraic circle fit** against the local edge pixels.

That refit is the substantive accuracy change. Hough reports a centre and radius quantised to its
accumulator; Taubin returns a sub-pixel centre and radius **plus an RMS residual**, which becomes the
candidate's confidence and the dedup key. Circularity from the residual also separates a drawn hole from a
rounded corner or a glyph counter without any hand-tuned filter.

```json
{ "id": "ink_hole_001", "type": "circle",
  "center_px": [1204.37, 882.15], "radius_px": 50.62,
  "fit_residual_px": 0.41, "bbox": [...],
  "source": "edcircles|ransac|contour|hough|symbol|void",
  "producers": ["edcircles", "hough"],
  "center_mm": [x,y] | null, "diameter_mm": 12.0 | null }
```

**Three named false-positive and missing-primitive classes the corpus forces** (§9.0.3 R5/R6):

| Class | Why the six producers above get it wrong |
|---|---|
| **印鑑 / 出図 stamps — 28 drawings (18.5 %)** | a round hanko **is a circle**. Every circle producer will find it. Named as its own class with a template/colour/position prior — a generic small-blob filter does not catch a 20 mm stamp |
| **Edge scallops — `semicircular_notch`** | *"a cut on the outline, not inside it."* These producers look for voids **inside** the face and will never see one. Detected on the outline polyline as a concave arc segment |
| **`□101.6×370` square / rectangular cutouts** | *"a rectangular aperture, not a hole — a different primitive."* It is a `square`/`rounded_rect` CAM record, not a circle |
| **Non-uniform bolt circles** — `F010_p01`, 9 holes at mixed 23/45° | PCD solving assumes **equal** division. A `partial_circular` / `non_uniform_angular` pattern needs the angles read, not derived |

**Pixel geometry is always kept.** Millimetres appear only when `px_per_mm` exists. A diameter is never
fabricated from a nearby number — that association is Qwen's job in stage 8, and it must point at the ink.
`producers` records corroboration: a circle two independent detectors found is stronger evidence than one.

#### 6.6 Primitives (`geometry/primitives.py`)

Components (`skimage.measure.label` + `regionprops`, also the glyph mask and the crop-snap source for §5),
lines, arcs, closed contours. `regionprops.euler_number` gives the topological void count of a region
directly — better than walking a contour hierarchy to ask "is this closed and what does it contain".

**Text/graphics separation** is called out explicitly because it is load-bearing in two places — the glyph
clusters that stop §5's crops bisecting a callout, and keeping lettering out of the geometry pool. The
classical algorithm for engineering drawings is **Fletcher–Kasturi**: connected components, size and
aspect filtering against the page's component-size histogram, then collinear grouping into text strings.
Implemented over `regionprops` it is a few dozen lines and is far more principled than a size cutoff.

**Line-vs-arc segmentation** avoids a threshold entirely: each polyline segment gets **both** a line fit and
a circle fit, and the one with the lower residual wins. A reduction, not a test.

#### 6.7 Spatial evidence (`geometry/spatial.py`, **new**)

Relations, not conclusions:
`near · inside · intersects · touches · aligned · collinear · same_radius · same_orientation ·
equal_spacing · rectangular_arrangement · concentric · symmetric_candidate`.

**Shapely owns the predicates** — `contains`, `within`, `intersects`, `touches`, `distance` are exact
geometric operations on real polygons, not hand-rolled point-in-polygon arithmetic.
**`scipy.spatial.cKDTree`** answers neighbourhood queries in O(n log n); a dense sheet has hundreds of
primitives and the naïve all-pairs comparison is the one place this stage could get slow.
**Alignment and equal spacing** are 1-D gap clustering over sorted centre coordinates.
**Symmetry candidates** are principled rather than heuristic: take the outline's principal axes from
`regionprops.orientation` (or PCA), mirror the primitive set about each, and match mirrored to original with
`scipy.optimize.linear_sum_assignment` — the matching cost is the symmetry score.

Four circles of equal radius at the corners of a rectangle are recorded as `same_radius` +
`rectangular_arrangement` + `equal_spacing`. They are **not** called a hole pattern. That word belongs to
stage 8.

#### 6.8 Text ↔ geometry association candidates

`text↔geometry association` is listed as a metric in §9.3, and until now nothing in this document produced
it. It is the link that turns `4-φ12` sitting somewhere on a sheet into *these four circles are Ø12*, and
getting it from proximity alone is how a φ13 note ends up sizing a hole on the other side of the page.

**The drawing states most of these links explicitly, in ink.** Three deterministic producers, all always run,
each emitting a *candidate* link with its own evidence — never a conclusion:

| Producer | The link it finds | Strength |
|---|---|---|
| **Dimension span** | extension lines land on two pieces of geometry; the text sits in the span's own gap | strongest — the drawing draws the association |
| **Leader line** | a thin polyline from a text region's edge to a feature, often with an arrowhead or a dot terminator; traced over the skeletonised thin-ink layer | strong — also drawn |
| **Proximity / containment** | Shapely `distance` and `contains` between the region box and nearby primitives, ranked by distance | weakest — a fallback ranking, used when nothing is drawn |

A leader line is traced, not guessed: skeletonise the thin-ink layer, walk the graph from the component
touching the text box, and record what the far end lands on. That is ordinary graph traversal over a
structure §6.6 already builds.

```json
{ "type": "annotates", "ocr_ref": "ocr_001",
  "geometry_refs": ["ink_hole_001"],
  "via": "leader_line", "path_ref": "line_214", "distance_px": 0.0,
  "confidence": 0.93 }
```

**These are candidates, not decisions.** A text region may carry several, ranked; stage 8 is where Qwen — with
the `relationships` and `dimensions` skills — decides which association is the engineering one, and it does
so by choosing among *these* ids. It cannot invent a link to geometry that does not exist, for the same
reason it cannot invent a coordinate: there is no field for it.

#### 6.9 Views and projection — the difference between an extrusion and a part

Reading one view and extruding it produces a plate. **A part comes from reading the views together**, and the
drawing already contains everything needed to do that deterministically.

**The projection method is drawn on the sheet, and getting it wrong mirrors the part.** JIS B 0001 drawings
are conventionally **third-angle (第三角法)**; ISO/European practice is **first-angle (第一角法)**, and the two
place the top and side views on *opposite* sides of the front view. The sheet states which, with the
truncated-cone symbol in or near the title block. Three producers, always, `argmax`:

| Producer | Evidence |
|---|---|
| symbol template match near the title block | the drawn cone glyph — the drawing saying it outright |
| the OCR text `第三角法` / `第一角法` / `THIRD ANGLE` | consensus text, §4.5 |
| regional prior (JIS sheet → third angle) | a weak default candidate, never an assumption |

`projection_method` is recorded with its source. A wrong answer here is not a blurred number, it is a
mirrored assembly of views, so it is worth three independent producers.

**View registration is axis alignment, not guesswork.** Orthographic views share axes by construction: a top
view sits directly above or below the front view and shares its **X** extent; a side view sits left or right
and shares its **Y** extent. Over the view frames from §6.6, the overlap of extents gives the pairing, and
`projection_method` resolves which member of a pair is *top* versus *bottom*, *right* versus *left*.

**Depth transfer is then arithmetic.** A dimension measured in the side view along the shared axis supplies
the third dimension of the front view's geometry — which is precisely the number a single-view reader has to
invent or leave `UNKNOWN`. Every transferred value keeps the id of the view and the span it came from, so
`source: "view_transfer"` is traceable like any other evidence.

```json
{ "views": [ { "id": "view_front", "bbox": [...], "role": "front" },
             { "id": "view_side",  "bbox": [...], "role": "right",
               "shares_axis_with": "view_front", "axis": "y" } ],
  "projection_method": { "value": "third_angle", "source": "symbol", "confidence": 0.95 },
  "transfers": [ { "from": "view_side", "span": "span_012", "axis": "z", "value_mm": 3.2 } ] }
```

**Honest scope.** Full 3D reconstruction from three views is a solved but heavy classical problem
(**Wesley–Markowsky**: candidate 3D vertices from view correspondence → candidate edges → candidate faces →
the solid). It is the right long-term target and it is **not** what this corpus needs first: these are
sheet-metal fabrication drawings, where the part is a flat blank plus bends, and view registration plus
depth transfer plus the bend interpretation of §11.3 covers them. Wesley–Markowsky is named here as the
successor, not smuggled in as v1.

#### 6.10 Deliberately not used

Learned detectors are **in** as of the 2026-09-16 amendment (§6.1.1). What remains excluded, and why:

| Excluded | Reason |
|---|---|
| **Ultralytics YOLOv8 / v11 · FastSAM** | **AGPL-3.0.** The obvious choice for the symbol detector and it cannot ship here. **YOLOX**, **RT-DETR** and **PP-YOLOE** (all Apache-2.0) do the same job, and PaddleDetection is already in this stack's family |
| **LayoutLMv3 weights** | code is MIT but the **weights are non-commercial** (CC BY-NC-SA). PP-Structure layout and Table Transformer (MIT) replace it |
| **potrace · autotrace** | **GPL.** `skimage.skeletonize` + graph tracing covers the need under BSD |
| **A third OCR engine** (Surya, Tesseract, cloud vision) | forbidden by directive §5. The OCR stack is fixed at Paddle + Unlimited-OCR. Note that this exclusion is about *text recognition* — it does not touch the vision models above, which produce masks and boxes, not characters |
| **Any model as the source of a coordinate** | the one rule that survives the amendment, and the only one backed by a measurement on this stack: **IoU ≈ 0**. Models propose and direct attention; exact fits produce numbers |
| **Cloud anything** | invariant #4 — on-prem only, no tenant drawing leaves the box. Every model named here runs locally |

### 4.4 Stage 4 — ASSEMBLE *(one document-level evidence package)*

**One typed object per document**, holding one block per page. Every item carries `id`, `page_id`, location,
`source`, `confidence` where applicable, and provenance.

Document-level, not page-level, because §4.4a's part assignment is a labelling across pages and a
page-scoped package cannot express a part that spans three sheets. **Nothing is ever cropped out of it** — a
part is a set of ids into this one structure.

**Page notes are first-class**, and they are the measured reason this matters: a standing note written once
for the whole sheet (`穴は13φ`, `t3.2`, the material row) belongs to **every** part on that page. Cropping is
exactly what used to take Ø13 away from both plates on KS-452.

```json
{ "document_id": "job_…", "pages": [ { … one block per page … } ],
  "parts": [ … §4.4a … ] }
```

Each page block:

```json
{ "page_id": "page_001",
  "page_notes": [ { "id": "ocr_002", "text": "穴は13φ", "scope": "sheet" } ],
  "ocr":      [ { "id": "ocr_001", "original_text": "4-φ12", "normalized_text": "4-φ12",
                  "language": "ja", "bbox": [...], "consensus": true, "iterations": 4,
                  "agreement": 0.97, "engines": { "paddle": "4-φ12", "unlimited": "4-φ12" } } ],
  "geometry": { "outline": {...}, "lines": [...], "circles": [...], "arcs": [...], "contours": [...] },
  "holes":    [ { "id": "ink_hole_001", "center_px": [...], "diameter_mm": 12.0 } ],
  "scale":    { "px_per_mm": 8.42, "source": "dimension_binding" },
  "spatial":  [ { "type": "rectangular_arrangement",
                  "members": ["ink_hole_001","…002","…003","…004"] } ],
  "links":    [ { "type": "annotates", "ocr_ref": "ocr_001",
                  "geometry_refs": ["ink_hole_001"], "via": "leader_line",
                  "confidence": 0.93 } ] }
```

Missing evidence is an **empty collection**, never a special case: `{"holes": [], "circles": [], "arcs": []}`.

#### 4.4a — Parts: one document, **N parts across M pages**

The previous draft removed the old child recursion and join (§5.1) and put nothing in their place. This is
what replaces them, and it is a smaller thing than what it replaces.

**Every document is N parts across M pages, where N ≥ 1 and M ≥ 1.** A single part on a single sheet is the
value N=1, M=1 — not a special case, not a different path. There is no "is this multi-part?" question
anywhere in the pipeline.

**The structural change: nothing is cropped.** The old design detected parts, **cropped** the page, and ran a
child pipeline per crop. That is what made a wrong split *unrecoverable* — every lane after the crop read the
crop, so the reader never saw the whole sheet again (**K-036**) — and it is what took the standing note
`穴は13φ` away from both plates on KS-452, because a note written once for the sheet sits inside neither
part's crop. It also produced **three of the four defects recorded on 2026-09-15** (a child never repaired ·
a join never verified · a join never repaired).

Here, evidence is extracted **once, page-global**, and:

> **A part is a labelling over evidence ids — never a re-run on a cropped image.**

Four consequences, all of which delete a class of bug rather than fix an instance:

| Consequence | What it kills |
|---|---|
| Standing notes are page-level evidence available to **every** part on that page | the KS-452 Ø13 loss, by construction |
| Re-labelling is free — change the assignment, rebuild the IR, **re-read nothing** | "a wrong split is unrecoverable" is false here; operator correction costs a rebuild, not a re-extraction |
| One evidence pass, one verify, one repair, N bodies | the child/join asymmetry that hid three registered-but-unreachable operators |
| Qwen still sees the whole page | the model can say "that is one part, not two" and it still has the picture to say it from |

**Assignment is union-find over what the drawing *draws*, with no threshold.** Regions default to
**separate**, and are unioned only where the sheet states a link:

| Union evidence | Source |
|---|---|
| shared explicit part label — ①②③, 品番, PART NO, item number | consensus OCR (§4.5) |
| ink connectivity within a page | region identity (§2d) |
| **orthographic view registration** — shared axis, consistent extents, same gauge | §6.9 |
| explicit sheet continuation — `SHEET 1 OF 3`, `続き`, same drawing number + revision | consensus OCR |
| **footer `n/m` page numbering** — and it may CONTRADICT the PDF's page count (§4A.1) | consensus OCR |
| **fax transmission header** — date · sender · `001/002` | consensus OCR |
| **page geometry seam** — size / rotation / DPI discontinuity | the page manifest |
| **title-block template change** — a different drawing office | layout model (§6.1.1) |

Default-separate is deliberate and it is the safe direction: **N parts modelled separately is recoverable;
one merged blob is not.** Two plates wrongly kept apart still produce two correct solids; two plates wrongly
merged produce one wrong one.

**Gauge is part of identity, and it blocks a union that extents alone would have made.** This is measured,
not assumed — `page_extents.py` records it: *normaldrawing_2's two pages each carry a 110 × 110 plate, part 1
at t1.6 and part 3 at t3.2. On outline alone they are the same part; they are not.*

**Quantity is a part property**, read from the sheet (`x 4`, `2枚`, `QTY`) and carried to the BOM. Four
identical plates are **one part with quantity 4**, not four parts — the shop quotes it that way. Quantities
in this corpus span **1 to 64**.

🔴 **Handedness — 勝手違い, on 20 drawings (13 %)** (§9.0.3 R3). The note means *this part **and its mirror
image**, each at the stated quantity*. It **silently doubles the part count and mirrors every feature**, so
it is a first-class part property, not an annotation:

```json
{ "part_id": "part_A", "quantity": 2, "handed": true,
  "hands": ["R", "L"], "mirror_axis": "y", "evidence": ["ocr_044"] }
```

The mirror is **derived deterministically** from the modelled part, never re-read — and each hand gets its
own flat pattern, because a mirrored blank is not the same blank.

**N parts is a nest, not an assembly.** The repo's own ground truth says so — *"the solids are NESTS, not
other parts"* — so no assembly constraints are inferred between parts unless the drawing states them. Each
part gets its own coordinate origin and its own solid.

```json
{ "parts": [
    { "part_id": "part_A", "label": "①", "quantity": 4,
      "pages": ["page_001"],
      "evidence_refs": { "geometry": ["ink_hole_001", "outline_01"],
                         "ocr": ["ocr_014", "ocr_031"],
                         "page_notes": ["ocr_002"] },
      "union_evidence": ["label:①", "ink_connectivity"] },
    { "part_id": "part_B", "label": "②", "quantity": 2,
      "pages": ["page_002", "page_003"],
      "union_evidence": ["label:②", "view_registration:page_002↔page_003",
                         "sheet_continuation"] } ] }
```

`union_evidence` is mandatory: every merge names the drawn evidence that justified it, so a wrong grouping is
inspectable rather than mysterious. The count `N` and each part's page set are ledger columns, recorded
beside the ink part count and Qwen's `parts_drawn` — the **K-036** disagreement, now with a third opinion and
no destructive consequence either way.

### 4.5 Stage 5 — INTERPRET *(Qwen + skills, references only)*

Qwen receives: the page image · the consensus OCR with bboxes · the geometry evidence · the drawn holes ·
the scale · the spatial evidence · the skills.

Qwen does **not** do OCR, coordinates, circle detection, pixel geometry, or dimension invention.
Qwen **does**: interpret evidence · identify engineering features · associate text with geometry · read
Japanese engineering notes · interpret dimensions, tolerances, threads, GD&T · propose feature relationships.

**Enforcement is structural (§7.3), not a prompt rule.** The response schema exposes **no coordinate field**.
Qwen answers in **references**:

```json
{ "features": [ { "feature_type": "hole_pattern", "count": 4,
                  "geometry_refs": ["ink_hole_001","ink_hole_002","ink_hole_003","ink_hole_004"],
                  "linked_ocr": ["ocr_001"], "confidence": 0.9 } ] }
```

Every id must resolve against the evidence package; an unresolvable reference is dropped at the boundary,
and the coordinates are then read from the evidence, never from the answer. A model that wanted to invent a
position has no field to put it in.

The vision look is a **named plugin table**, not a hardcoded Qwen client. `PLUGINS["qwen"]` is the default
row (`ask` path, model id, URL/model env keys, **`fallback: cpu`**). `PLUGINS["cpu"]` interprets from Stage 4
ids with named skill functions — no CUDA, no POST. `plugins.register(name, spec)` adds or replaces a row.
`FACTORY_INTERPRET_PLUGIN` / `FACTORY_INTERPRET_URL` / `FACTORY_INTERPRET_MODEL` pick the live row without
editing `interpret`. An unknown plugin name is `KeyError`. `openai_compat` is the shared OpenAI-compatible
POST (temperature 0, seed 0, the coordinate-free schema); empty URL or HTTP error runs the cpu fallback.
That module is not imported from `drawing_pipeline/__init__.py` or `ocr/` (0c).

#### 4.5.1 SKU vision compatibility — restore understanding, not model-owned CAD

The former Factory SKU did understand easy drawings such as the NAM 306 × 50
plate. Its `vision/extract_sketch_qwen9b.py` made one whole-page Qwen call with
`vision/skills/cad_extraction.md` and asked for a complete SketchIR. Commit
`97c28535` removed that tree during the from-scratch drawing-pipeline rebuild.
The replacement did **not** preserve an equivalent live route: the first manual
`ja_plate_t10` proof injected OCR, `FACTORY_INTERPRET_URL` remained empty, and
the local sidecar was later started explicitly with `FACTORY_INTERPRET_PLUGIN=cpu`.
That synthetic proof therefore never demonstrated live OCR or live vision.

The old engineering-reading skill is valuable and is reused here as
**interpretation guidance**, not restored as a second CAD pipeline:

1. Paddle Japanese + Paddle Latin + Unlimited-OCR own text and text boxes.
2. Qwen receives the page image, those labelled OCR ids and Stage 4 geometry
   ids. The former SKU checklist teaches plate/shaft/disk, Japanese feature
   vocabulary, title-block exclusion, dimension roles and multi-view fusion.
3. Qwen answers only with resolvable ids and semantic roles. It cannot emit
   manufacturing coordinates, entities or executable ops.
4. Stage 6 resolves selected OCR rows onto measured geometry; Stages 7–9 remain
   the only BUILD / VERIFY / DELIVER path.
5. Empty/down vision continues through the existing CPU reference interpreter.
   A compatibility answer that cannot resolve to Stage 4 evidence is dropped.

This is intentionally **not** a wholesale restoration of
`factory_pipeline.py`, `extract_sketch_qwen9b.py` or the old model-to-SketchIR
authority. It is a bounded proposal lane inside the current funnel.

#### 4.5.2 Live OCR seam found by the NAM regression

The first live NAM rerun exposed a separate Stage 2 wiring defect. Stage 1
converts `linear8.types.PageRaster` into a mutable page dictionary.
`ocr.live.LiveReaders` passed that dictionary back to
`linear8.dual_ocr.parse_paddle` / `parse_uocr`, whose parser contract reads
`page.page_number`. Every HTTP request could succeed and then fail locally with
`AttributeError`; `_send` recorded the error and returned `()`, and the ladder
continued through all treatments. The visible result was the worst possible
combination: minutes of real OCR traffic followed by zero OCR rows.

The boundary must adapt the pipeline dictionary back to the parser's minimal
page contract before parsing. A regression test must pass a real dictionary
through `LiveReaders.read_page` and assert that returned text survives. This
seam is fixed before any SKU-skill compatibility work, because vision cannot
cite OCR ids that Stage 2 silently discarded.

### 4.6 Stage 6 — REPRESENT *(Engineering IR + relationships)*

**Reuse `kernel/factory_kernel/ir.py` (§1.2).** Qwen's references become `SemanticFeature` /
`SemanticDimension` with `geometry_refs` resolved to real coordinates, `linked_ocr` to the consensus
readings, `status` computed from evidence support, and `source` recording the lane. A `feature_type` outside
`REALIZED_FEATURE_TYPES` survives as data with `status: "proposed"` — never discarded (§17, Test 6).

Relationships (§20) become `Relationship` records referencing entity/feature ids, seeded from the spatial
evidence of §6.5 and refined by Qwen's proposals. `RELATIONSHIP_TYPES` is already loose by design.

Dimensions stay **separate** from features (§18), each retaining `source_ocr`, `bbox`, `unit`, `tolerance`.

### 4.7–4.9 Stages 7, 8, 9 — BUILD, VERIFY, DELIVER *(proper CAD)*

`verify.py` remains the final deterministic authority and is reused unchanged: geometry consistency,
dimension consistency, hole count vs callouts, off-outline geometry, invalid dimensions, unrealized
features, missing parameters, IR validity. **Verification never deletes evidence** — an insufficiently
supported feature is demoted to `status: "proposed"` and reported, not removed.

**CAD emission always runs.** This is where this document departs from directive §22, deliberately: the
standing founder rule is that Factory **always produces a 3D model and flags defects for the human, never
refuses to generate**. Gating emission behind verification would also reintroduce exactly the kind of
conditional the rest of this document removes. Readiness (`draft` / `review_required` / `quote_ready`) is a
**derived label**; human approval remains the manufacturing authorisation.

What follows is the part the earlier draft left as one line — *"the existing emit chain, untouched"*. That
chain produces **a solid**. It does not produce **proper CAD**, and the difference is seven things.

#### 11.0a The primary target has a **short** critical path — build it first

Following R1 through has a consequence the build order did not reflect, and it is the most useful thing in
this section:

> **`cam_records.json` depends on stages 1–6 only.** An outline, holes with centres and diameters, slots,
> and patterns with counts and pitches **is** the record set. It needs **no constraint solver, no OCCT, no
> sheet-metal unfold and no STEP writer.**

So the thing the shop actually consumes is reachable long before any of §11.1–11.4 exists. That reorders the
work and de-risks it substantially:

| | Needs | Gives |
|---|---|---|
| **Short path** — stages 1–6 + `cad/cam.py` | OCR, ink, fits, evidence, Qwen | **the primary deliverable**, scorable against the ground-truth pair |
| Long path — §11.1–11.4 | GCS, OCCT, K-factor, ISO tables | STEP, flat pattern, derived drawing — **and the validation that the records are right** |

**This does not make the long path optional.** §11.5's re-dimensioning is what proves the CAM numbers by
building a solid and measuring it back; the flat pattern is what the laser cuts; `dof_remaining` is the only
non-gameable measure of understanding. But it means a failure anywhere in §11.1–11.4 **degrades the output
to unvalidated records rather than to nothing** — which is the same fail-soft shape as every other stage
here, applied to the largest subsystem in the document.

#### 11.0 What "proper CAD" means here, concretely

| Not proper | Proper |
|---|---|
| a picture of a part | **a parametric record set the CAM can execute** — `{primitive, size, angle, count, pitch, offset}` (§9.0.3 R1) |
| a mesh (STL) | a **B-rep** solid with real topology → STEP **AP242**, which is what *validates* those records |
| coordinates baked into geometry | a **constrained parametric sketch**: change a dimension, the model updates |
| one extruded plate | a **feature tree** — profile, extrudes, cuts, bends, in order |
| a formed solid only | the **flat pattern** the laser actually cuts, with correct bend allowance |
| `φ12H7` as the number 12 | **12 +0.018/0**, resolved from ISO 286 |
| "it rendered, so it's fine" | **re-measured** against every stated dimension, and round-tripped through STEP |
| a part that cannot be made | **DFM-checked** against sheet-metal rules, with the violations named |

`OpenSCAD is not a CAD kernel.` It is CSG over meshes and cannot carry topology, tolerances or a feature
tree. It stays exactly where it belongs — the **fast on-screen preview** — and is never the manufacturing
artifact. The manufacturing path is OCCT.

#### 11.1 Constraint solve — the parametric sketch

A drawing does not state coordinates. It states **constraints**: this edge is horizontal, these holes are
concentric with that boss, this pattern is symmetric about the centreline, this distance is 308. The IR
already carries `Relationship` records (§4.6) and the repo already has `constraint_graph.py`. What is missing
is a **solver**, so the sketch is currently a bag of fixed points.

**Build a small 2D GCS on `scipy.optimize.least_squares`** (BSD, ~300 lines, deterministic, unit-testable):
each constraint contributes a residual, the solver minimises them from the evidence positions as the initial
guess. The constraint set an engineering drawing actually states is small and closed:

```
coincident · horizontal · vertical · parallel · perpendicular · tangent ·
equal · concentric · symmetric · distance · diameter · radius · angle
```

Two properties matter more than the solver's sophistication:

- **The ink positions are the initial guess, and the solve is reported as a delta.** If solving moves a hole
  2 mm, that is a disagreement between the drawn position and the stated constraints, and it is *recorded*
  (`solve_residual_mm`, `max_point_move_mm`) rather than silently accepted. A large move means the reading is
  wrong somewhere, and it is the cheapest such signal available.
- **Degrees of freedom are counted.** `dof_remaining` says how under-constrained the sketch is — which is a
  direct, honest measure of how much of the drawing we actually understood, and it belongs in the ledger
  beside the verify score.

Escape hatch, not v1: **FreeCAD headless** (`import FreeCAD`) brings a mature solver (planegcs), a real
feature tree, and TechDraw. It is **LGPL-2.1** — permissible for linking but a founder/legal call under this
repo's no-GPL rule, not a build decision, so it is named and deferred. **SolveSpace's Python bindings are
GPLv3 and are excluded outright.**

#### 11.2 Feature tree on OCCT

`resolve.py` already produces a `ResolvedModel` with an ordered op list and `add`/`cut` modes — that is a
feature tree in all but name. It builds through **CadQuery** (Apache-2.0, over OCP/OCCT).

Add **build123d** (Apache-2.0, same OCCT kernel) as a second, always-running emitter into the same candidate
pattern used everywhere else in this design: both construct, both are validated (§11.5), and the one that
produces a valid solid with better agreement wins. build123d brings sketch objects, better fillet/chamfer
selectors, and assembly support that CadQuery lacks — and because it is the same kernel, a disagreement
between the two is a genuine signal about the IR rather than about the library.

Licence note for the record: OCCT is **LGPL-2.1 with an exception** and reaches us through OCP. CadQuery
already ships in this tree, so the precedent is established; this adds no new licence class.

#### 11.3 Sheet metal — flat pattern with real bend allowance

**This is the single highest-value addition for this customer, and it is arithmetic, not research.** The 69
drawings are Japanese sheet-metal fabrication sheets — `t3.2`, `SPHC`, `Z曲げ`, `L曲げ`. The shop cuts a
**flat blank** and folds it. A pipeline that emits only the formed solid has not produced the deliverable.

The standard formulae, which belong in the kernel as deterministic code:

```
Bend allowance     BA  = (π/180) · A · (R + K·T)
Outside setback    OSSB = (R + T) · tan(A/2)
Bend deduction     BD  = 2·OSSB − BA
Flat length             = Σ flange lengths + Σ BA        (equivalently  Σ outside dims − Σ BD)
```

`A` = bend angle (deg), `R` = inside bend radius, `T` = thickness, `K` = neutral-axis factor. `K` comes from
a **material × R/T table** (mild steel SPCC/SPHC ≈ 0.41 at R≈T, trending to ≈0.45 as R/T grows; aluminium
lower). The table is data, versioned, with its source cited — not constants buried in a function.

This also **resolves a long-running scoring confusion in this repo**: `eval/sheet_truth.py` documents that
several customer STLs are the **formed** part while the pipeline models the **flat blank**, so the STL gate
scores a correct reading as a failure — *"ours' Z is a stock gauge (3.2, 9, 12, 2), the STL's Z is a formed
depth (45.5, 49, 15)"*. With a real unfold the pipeline produces **both**, and each is scored against the
right truth: the formed solid against the STL, the flat pattern against the blank note the sheet carries
(`9t x 100 x 446 = 2枚 黒皮`).

Bend evidence stays where it already lives — `曲げ` in the doc text, bend lines in the ink, flange dimensions
in the views (§6.9's depth transfer). What is new is that it becomes **geometry with a K-factor**, not a
label on a flat rectangle.

#### 11.4 Standards resolution — callouts become tolerances

A number on a drawing is rarely just a number. These are lookups over published tables, deterministic and
cheap, and they are the difference between a model and a *specification*:

| Callout | Standard | Resolves to |
|---|---|---|
| ~~`φ12H7`~~ / ~~`φ20g6`~~ | ~~ISO 286 fits~~ | ⚠ **demoted — exactly ONE explicit tolerance in 151 drawings** (§9.0.3 R7). Keep the table, expect it to fire almost never |
| no tolerance stated | **ISO 2768** / **JIS B 0405** (精級/中級/粗級) | 中級 medium, 6–30 mm → **±0.2** |
| `M8`, `M8×1.25`, `2-M6 深10` | **ISO 261 / 965** | pitch 1.25; **tap drill 6.75 mm**; depth 10; count 2 |
| `2-6.6キリ`, `3-8リーマ` | JIS drill / reamer notation | through-drill 6.6 ×2; reamed 8 ×3 |
| ~~`▽▽▽`, `Ra 3.2`~~ | ~~ISO 1302~~ | ❌ **cut — zero surface-finish symbols placed on geometry** (§9.0.3 R7) |
| ~~`⌖ / ⌭ / ⏥` frames~~ | ~~ISO 1101~~ | ❌ **cut — zero GD&T frames in 151 drawings** (§9.0.3 R7) |

A thread is **not** modelled as a helix — manufacturing CAD represents it as a cylindrical hole at the
tap-drill diameter carrying the thread designation as annotation. Modelling the helix is slower, larger, and
wrong for the purpose.

**Where tolerances go.** STEP **AP242** supports semantic **PMI** (model-based definition). OCCT's PMI
*write* support is partial, so the honest plan is: carry every tolerance in the IR (the existing
`Tolerance` model and `SemanticDimension.tolerance` already exist), write what AP242 accepts, and emit the
remainder in a machine-readable sidecar rather than claiming MBD the file does not contain.

#### 11.5 Validation — proving the CAD matches the drawing

Five checks, all deterministic, all always run:

1. **Topological validity** — OCCT `BRepCheck_Analyzer`; solid is closed, manifold, no self-intersection.
2. **STEP round-trip** — export, re-import, compare volume, bounding box, face and edge counts. This is what
   catches *emitter* bugs, which no amount of checking the in-memory model will.
3. **Re-dimensioning — the strongest check in the pipeline.** Measure the built solid for **every stated
   dimension** and compare against the ledger, within the tolerance §11.4 resolved. This is strictly stronger
   than silhouette IoU, because it is per-dimension and it names which one failed. The repo's existing
   re-projection check (§6 silhouette, `MIN_VIEW_IOU`, advisory) stays as the shape-level companion.
4. **Mass properties** — volume × material density against any stated weight; flat-blank area against any
   stated blank size.
5. **Flat-pattern round-trip** — refold the flat pattern with the same K-factor and compare to the formed
   solid. Unfold and refold must agree, or the bend model is wrong.

Every result is a **number on the record**, not a gate. Emission already happened.

#### 11.6 DFM — can the shop actually make it

Standard sheet-metal rules, as a versioned table rather than scattered `if`s. The repo's `verify.py` already
has two of these (`hole_smaller_than_material`, `holes_off_plate`); this completes the set:

| Rule | Typical bound |
|---|---|
| minimum hole diameter | ≥ **T** (laser) · ≥ 1.2 T (punch) |
| hole to edge | ≥ **2 T** |
| hole or slot to bend | ≥ **2.5 T + R** |
| minimum flange length | ≥ **4 T + R** |
| minimum inside bend radius | ≥ **T** for mild steel (material-dependent) |
| minimum slot width | ≥ **T** |
| bend relief | notch ≥ T wide at an interrupted bend |

Each violation is a named finding with the offending feature id and the numbers, so the operator sees *which
hole* is too close to *which bend* — not a score.

#### 11.7 Deliverables — what the shop actually receives

| Artifact | For | Notes |
|---|---|---|
| **`cam_records.json`** | **the shop's CAM `パターン作図` — the PRIMARY target** | `{primitive, XL, YL, dia, angle, count, pitch, offsetX, offsetY}` per feature, in the dialog's own palette (circle · obround · square · rounded_rect · octagon · hexagon · cross · kidney · teardrop; single · linear · grid · full/partial circular · staggered). **This is what the corpus's one ground-truth pair scores against** — §9.0.3 R1 |
| `model.step` | manufacturing, 3D — **secondary** | AP242, B-rep, from OCCT. Still built, because §11.5 re-dimensions it to validate the numbers the CAM records carry |
| `flat.dxf` | **laser / turret** | the flat blank; bend lines on a dedicated `BEND` layer (shop convention); `ezdxf` |
| `formed.step` + `flat.dxf` pair | quoting and production | both, always — §11.3 |
| `drawing.pdf` / `drawing.svg` | **the derived 2D drawing** | views + the dimensions we read, generated **from the model** |
| `bom.json` | quoting | material, gauge, blank size, quantity, bend count, cut length |
| `model.stl`, `preview.png` | the cockpit | OpenSCAD preview path, unchanged |
| `pmi.json` | tolerances AP242 could not carry | §11.4 |

**Everything above is emitted per part** (§4.4a), because the shop quotes and cuts per part:
`parts/<part_id>/model.step`, `parts/<part_id>/flat.dxf`, and so on. Above them sits one document level:

| Document artifact | Contents |
|---|---|
| `document.bom.json` | one row per part — `part_id`, label, **quantity**, material, gauge, blank size, bend count, cut length. Four identical plates are one row at qty 4 |
| `document.step` | every part placed in its nest layout, for a single-file view. **A nest, not an assembly** — no inter-part constraints are invented |
| `parts.json` | the §4.4a assignment with `union_evidence`, so a grouping can be inspected and corrected |
| `document.drawing.pdf` | the derived drawing, all parts |

**The derived drawing closes the loop, and it is the best verification this pipeline can have.** Regenerate a
dimensioned drawing from the model and compare it to the drawing that came in. If the regenerated sheet says
what the customer's sheet says, the reading was right — and when it differs, the diff points at the exact
dimension rather than at a score. It is also the artifact a human reviewer can check in seconds.

Generation: build123d's `ExportSVG`/`ExportDXF` for projected views; FreeCAD **TechDraw** produces fully
dimensioned sheets if the LGPL question of §11.1 is settled.

---

## 4A. Bundles, hand-drawn sheets, and annotation layers

Three document classes in this corpus break assumptions the nine stages make, and all three were found by
**looking at the drawings** (§9.0), not by reasoning about them. Each gets an addition below. None of them
adds a branch: every addition is another producer, another evidence field, or another skill.

### 4A.1 A multi-page PDF is a **bundle**, not a document

**Measured: 28 of 69 files are multi-page, and 16 of those 28 are internally heterogeneous** — different
page sizes, rotations or scan DPIs *within one file*. One 7-page file carries **6 different page sizes**;
a 21-page file carries 3. That is not one document with several pages. It is an **RFQ bundle**: a covering
mail sheet, N drawing sheets, sometimes an order form, sometimes a photo, sometimes a different supplier's
sheet with a different title-block template entirely.

Rendered and confirmed on `複雑/900-260624-TN-YO`: **seven pages, seven different parts**, page 7 from a
different drawing office.

**Addition — page role, always classified, never branched on:**

```
cover_sheet · drawing · order_form · spec_table · photo · email_print · continuation ·
parametric_template · cam_screenshot · unknown
```

🔴 **`parametric_template` is the one page role that changes what the ink means** (§9.0.3 R2, 6 drawings).
A pre-printed **generic** outline — a disc, a flange, a rib — labelled `φA`, `A × B × t`, with the real
values hand-filled in an adjacent table. The report is blunt about it: *"The geometry on the page is NOT the
geometry of the part. A pixel-level extractor will read the template and get the wrong answer."*

This is the single case where **this document's central doctrine inverts**. Everywhere else the ink owns
geometry and the text owns scalars. Here the drawn outline is evidence of **the template**, and the **table
is the authority**. So the rule is explicit rather than emergent:

> On a `parametric_template` page, ink geometry is recorded as `template_geometry` and is **never** bound to
> a dimension. The part's extents come from the filled table alone; an unfilled variable is a clarify, never
> a measurement.

It is still not a branch — `template_geometry` is a different *field*, populated by the same producers.

One field per page, from the §6.1.1 layout model plus the consensus text. Every page still traverses every
stage — a cover sheet simply yields no geometry, which is an empty collection, not a skip.

**Addition — bundle segmentation evidence.** The same union-find as §4.4a, with four more edge types, all of
which the bundle *states*:

| Evidence | Example from the corpus |
|---|---|
| **footer page numbering `n/m`** | KS-452 pages read `1/2` and `2/2` — **and the file has 3 pages.** Page 3 is a *different transmission* |
| **fax transmission header** | `2026/07/02 THU 9:31 FAX 048-4299397 株式会社メタルマン 001/002` — date, sender and page count, machine-readable |
| **page geometry change** | a size / rotation / DPI discontinuity is a seam between stapled sources |
| **missing sheets** | `F008` is marked "6 of 6" with **2 sheets present**; `F069` numbers pages 01/08 with **7 pages**. A quoting blocker, not a reading problem — reported, never silently quoted around |
| **title-block template change** | a different drawing office; detected as a layout-structure change, not a text change |

**Why it matters more than it looks:** `n/m` contradicting the PDF's own page count is the single clearest
signal that a file holds two jobs, and nothing in the current pipeline reads it.

### 4A.2 Hand-drawn sheets — the geometry producers are calibrated for CAD ink

`簡単/452-260702-100-KS-452` is not a CAD drawing at all. It is a customer **sketching by hand on a fax
cover sheet**: freehand rectangles, hand-drawn hole dots, handwritten chains (`25 258 25`, `74 80 80 74`),
and handwritten gauge notes. Five parts across three pages at three gauges — two parts on page 1, two on
page 2, one on page 3.

Every geometry producer in §6 assumes CAD ink, and two assumptions fail outright:

| Assumption | On a hand sketch |
|---|---|
| **JIS line weight separates outline from dimension lines** (`ink_faces`) | there is no line-weight convention. A freehand outline and a freehand extension line are the same stroke |
| **outlines are closed polylines; holes are circles** | outlines are wobbly and often *not closed*; holes are dots or lopsided ovals |

**Addition — a freehand producer set**, joining the same pool (§6.0), always running:

- **stroke-graph outline** — skeletonise, build the stroke graph, take the largest near-closed cycle with a
  gap-tolerance. Closure is a *score*, not a requirement.
- **dot/blob holes** — small filled or near-filled blobs by `regionprops` (area, solidity, eccentricity),
  not Hough. A hand-drawn hole is often a dot, and Hough will never find it.
- **polyline simplification to intent** — Douglas–Peucker at a coarse tolerance turns a wobbly hand rectangle
  into four segments; the corner count is the evidence that it *was* a rectangle.
- **boxed quantity** — `×4` inside a hand-drawn box is a recurring, learnable pattern and is the **quantity**
  for §4.4a. Detected as a small box containing `×N` / `X N` / `N枚`.

A `sheet_style` field — `cad_ink | hand_drawn | mixed` — is recorded per page from stroke-width variance and
line-straightness statistics. **It is recorded, not branched on**: the freehand producers run on every page
and contribute nothing on a clean CAD sheet, exactly like every other producer that finds nothing.

### 4A.3 Annotation layers — and **colour is evidence we were destroying**

🔴 **Measured: 16 % of pages carry highlighter and 8 % carry red ink, across 8 of the 69 files.** Stage 1
**as first written** converted to greyscale immediately and threw all of it away. §4.1 now extracts the
colour channel *before* any greyscale conversion; this section is why.

On an RFQ, highlighter is not decoration. It is **the customer pointing at what they want** — the single
most valuable annotation on the sheet — and red is almost always a **revision or correction**.

**Addition — colour as its own evidence channel**, extracted before any greyscale conversion:

```json
{ "annotations": [
    { "type": "customer_emphasis", "colour": "yellow", "bbox": [...], "page_id": "page_001",
      "covers": ["ocr_014", "ink_hole_003"] },
    { "type": "revision_marking", "colour": "red", "bbox": [...], "covers": ["ocr_031"] } ] }
```

It is **never merged into the ink** and it **never changes a number**. It does three things: it reaches the
operator, it reaches Qwen as a label (`this dimension is highlighted by the customer`), and it raises the
review priority of whatever it covers. Greyscale variants continue to feed every geometry producer unchanged.

**Addition — price annotations, 18 drawings (12 %).** Handwritten prices on the sheet: a number that must
**never** be parsed as a dimension. Classified by the handwriting layer and excluded from the dimension
candidates — recorded, not filtered away, because it is quoting context the operator wants to see.

**Addition — the handwriting layer** (already specified in §9.0.1, restated here as one of the three
classes): printed-vs-handwritten stroke classification and **strike-through detection**. Measured on
`複雑/179-260302-3634-FD`: handwritten `70` and `51` replacing struck-through printed values, and handwritten
`ミガキ t1.6 レーザー+曲` against a printed `SS400`. A struck printed value must never be driving; a
handwritten correction must reach the operator **as a correction**.

### 4A.4 Cross-document references

KS-452 page 3 carries the handwritten note:

> 先程FAXした内容の穴の追加加工です。よろしくお願いします。
> *"This is additional hole machining for the content I faxed earlier."*

That page **modifies a part defined in a different document**, and the pipeline has no concept for it. The
addition is deliberately minimal and stops short of guessing:

```json
{ "type": "references_prior_document", "page_id": "page_003",
  "evidence": ["ocr_058"], "kind": "addendum",
  "resolved_to": null, "status": "operator_review" }
```

**Recorded, never resolved automatically.** Guessing which prior RFQ a fax refers to is exactly the kind of
inference that produces a confidently wrong quote. The operator is told, and the note is carried verbatim.

### 4A.5 What these three classes add to the ledger

```
page_role · sheet_style · bundle_segments · segment_evidence (footer_np · fax_header · geometry_seam · template) ·
handwritten_regions · struck_through_values · annotation_colour_px · customer_emphasis_count ·
boxed_quantities · cross_document_refs
```

And two acceptance tests on real files — **17** and **18**, listed with the rest in §9.1.

## 5. Module layout, mapped onto the real repository

New code lives in `projects/shinrai/factory/drawing_pipeline/`. **Files marked *(import)* contain no
reimplementation — they re-export or thinly wrap existing proven modules.**

```
projects/shinrai/factory/drawing_pipeline/
    pipeline.py                 NEW  — the nine stages, target < 200 lines, zero branches
    page_renderer.py           (import) api/main.py::_render_pdf_pages_for_job / _render_pdf_local
    preprocess.py               NEW  — one variant cache; borrows ingest/ocr-server/imageprep.py
    ocr/
        paddle.py              (import) factory_ocr.direct_ocr_items / ocr_pages_direct_detail
        unlimited.py           (import + §8.1) factory_ocr.unlimited_ocr_markdown + grounding
        normalize.py            NEW  — §4.4, no engineering meaning
        pdftext.py              NEW  — D5: the PDF's own text layer, exact text + exact boxes,
                                     zero recognition. A third SOURCE, not a third OCR engine
        regions.py              NEW  — §2d candidate formation: 3 sources → union-find over
                                     glyph clusters → disjoint regions. No IoU threshold anywhere
        consensus.py            NEW  — the ladder, §4.5
        region_refiner.py       NEW  — the 24-treatment grid + ink-snapped crop boxes
                                     + contact-sheet batching (48 calls/page, not per region)
        coords.py               NEW  — §2e crop↔page mapping; the ONE conversion module,
                                     round-trip tested (the imageprep lesson)
    geometry/
        engine.py               NEW  — thin composition; runs every producer, refines, scores, dedups
        outline.py             (import + NEW) vector_pdf · ink_faces.part_face ·
                                     geometry_cv.detect_part_outline · regionprops · Shapely scoring
        scale.py               (import + NEW) ink_dimensions · dimension_binding · EDLines endpoints ·
                                     regionprops arrowheads
        primitives.py          (import + NEW) circles · lines.py · ink_loops · EDLines · regionprops ·
                                     Fletcher–Kasturi text/graphics split
        holes.py               (import + NEW) ink_holes.holes_from_ink · hole_symbols · circles ·
                                     EDCircles · RANSAC CircleModel
        fitting.py              NEW  — the refiners: Taubin circle fit · TLS line fit · residuals
        learned/                NEW  — §6.1.1 model producers, all on-prem, all always run
            sam.py              SAM/SAM2 masks → contours → outline candidates
            mlsd.py             learned line segments → TLS refit
            symbols.py          RT-DETR/PP-YOLOE JIS symbol boxes → deterministic measurement
            layout.py           PP-Structure / TATR: title block · tables · view frames
            restore.py          Real-ESRGAN / SwinIR variants (feeds preprocess.py)
            attention.py        §6.1.2 one fixed overlay pass → REGION HINTS only
            handwriting.py      §9.0.1 printed-vs-handwritten strokes + STRIKE-THROUGH detection.
                                     Labels only — values still come from consensus OCR and exact fits
        spatial.py              NEW  — §6.7, Shapely predicates + cKDTree, evidence relations only
        freehand.py             NEW  — §4A.2 stroke-graph outline · dot/blob holes · intent
                                     simplification · boxed-quantity detection · sheet_style
        annotations.py          NEW  — §4A.3 COLOUR channel: highlighter = customer_emphasis,
                                     red = revision_marking. Extracted BEFORE greyscale, never
                                     merged into ink, never changes a number
        links.py                NEW  — §6.8 text↔geometry candidates: dimension spans ·
                                     traced leader lines · proximity ranking
    evidence/
        models.py               NEW  — typed package, §4.4
        builder.py              NEW
        provenance.py           NEW  — id minting + reference resolution
    semantic/
        qwen.py                (import) extract_sketch_qwen9b + a reference-only schema
        skills/                 4 exist in vision/skills/ · 11 NEW
    ir/
        engineering_ir.py      (import) kernel ir.py + engineering_ir.py — NO parallel schema
        relationships.py        NEW  — spatial evidence + Qwen proposals → Relationship[]
        parts.py                NEW  — §4.4a union-find over drawn union-evidence → N parts
                                     across M pages. Labelling only; never crops, never re-reads
    cad/                        §11 — the proper-CAD chain
        solve.py                NEW  — 2D GCS on scipy.least_squares; reports solve delta + dof_remaining
        features.py            (import + NEW) resolve.py feature tree → CadQuery AND build123d
        sheetmetal.py           NEW  — K-factor table · bend allowance · unfold · refold
        standards/
            iso286.py           NEW  — fits → tolerance bands (data table)
            iso2768.py          NEW  — general tolerances (JIS B 0405 中級 …)
            threads.py          NEW  — ISO 261/965 pitch + tap drill; JIS キリ/リーマ
            kfactor.py          NEW  — material × R/T neutral-axis table, sourced
        validate.py             NEW  — BRepCheck · STEP round-trip · RE-DIMENSION · mass props · refold
        dfm.py                  NEW  — sheet-metal manufacturability table (§11.6)
        cam.py                  NEW  — §9.0.3 R1 the PRIMARY target: evidence → CAM parametric
                                     records {primitive, XL/YL/dia, angle, count, pitch, offsets}
                                     Depends on stages 1-6 ONLY — not on solve/OCCT/unfold
        deliver.py              NEW  — STEP · flat DXF · derived drawing · BOM · PMI sidecar
    runtime/                    §7A — stability, not geometry
        fingerprint.py          NEW  — plane fingerprint + model/table versions on every job
        canary.py               NEW  — tiny known fixture before AND after; canary_agrees gates
                                     the job's inclusion in every comparison
        cache.py                NEW  — content-addressed by (content_hash, treatment, engine,
                                     model_version, table_versions) → resumable + honest A/B
        lease.py                NEW  — the single-slot plane lock; a job WAITS, never degrades
        isolate.py              NEW  — per producer / region / page / part error containment
    verify/
        verify.py              (import) kernel verify.py — unchanged
    tests/                      NEW  — §9
```

Wired by `FACTORY_PIPELINE_MODE=drawing_pipeline`, a third value beside `pipeline_a` and `fugu_legacy`.
**The old pipeline is not deleted in this change** — it stays runnable so the corpus A/B is one sweep on one
tree. Removing it is a separate, later decision made on those numbers.

### 5.1 Explicitly not ported

`Pipeline A` · EUD · the doc lane · the PixelRAG decision tree · the VLM fallback tree · the mechanical
understanding branch · the feature-recognition branch · the multi-OCR fallback chains · the page-catalog
child recursion and join. None of it is re-created in a new file.

**What replaces the child recursion and join** is §4.4a: one document-level evidence package, no cropping,
and a part as a *labelling over evidence ids*. The old design's crop-and-recurse is not simplified here — it
is **absent**, and with it the whole class of defect it generated.

---

## 6. Skills (§16)

`vision/skill.py::load_skill()` and `FACTORY_SKILLS_DIR` already provide loading and an A/B disable. Four
skills exist; eleven are new:

```
dimensions · holes · hole_patterns · slots · chamfers · fillets · counterbores ·
countersinks · threads · tolerances · japanese_engineering · views · relationships · manufacturing
      ❌ gd_t · surface_finish  — CUT: zero occurrences in 151 drawings (§9.0.3 R7)
```

Plus four the dataset itself demanded (§9.0.1), all seen on one real sheet:

```
welding             溶接 · 裏側M5N溶接 · weld-stud holes
handedness          勝手違い — mirrors every feature and doubles the part count (20 drawings)
ordinate            baseline dimensioning from one datum, no chain to sum (25 drawings)
flat_pattern        展開 — 38 drawings, 25% of the corpus
parametric_template the drawn outline is NOT the part; the table is (6 drawings)
reference_dimensions  (46) is REFERENCE, never driving — it must not reach the constraint solver
handwriting         customer marker notes, struck-through printed values, handwritten corrections
title_block         番号 · 部品名称 · 材質 · 数量 · 図番 · 尺度 — the cleanest source of part label and quantity
```

**`reference_dimensions.md` is the smallest skill and one of the most consequential.** A parenthesised
dimension is reference-only by JIS/ISO convention. Treated as driving, it **over-constrains the sketch** and
corrupts §11.1's solve — a failure that shows up as a large `solve_residual_mm` with no obvious cause.

Every skill obeys one rule, stated in each file:

> `4-φ12` means four instances of diameter 12. It does **not** mean four holes exist.
> Find the corresponding geometry evidence. Where correspondence cannot be established, say so and preserve
> the uncertainty. Never invent geometry the evidence does not contain.

`japanese_engineering.md` carries the JIS vocabulary — `曲げ`, `キリ`, `リーマ`, `長穴`, `面取り`, `穴`,
`板厚`, `P.C.D`, tolerance and thread notation, vertical text — and states that original Japanese is
preserved, never pre-translated.

---

## 7. Invariants

### 7.1 Provenance is mandatory (§25)

Every semantic conclusion resolves to the original drawing:

```
SemanticFeature → geometry_refs → OCR refs → page_id → bbox → source file
```

A feature with no `geometry_refs` and no `linked_ocr` cannot exist; `evidence/provenance.py` mints every id
and resolves every reference at the package boundary.

### 7.2 Japanese is preserved (§26)

`original_text` · `normalized_text` · `language` on every read. No pre-translation. Horizontal and vertical
JA, mixed JA/EN, full-width numerals, diameter and radius glyphs, tolerance and thread notation, JIS terms.

### 7.3 Qwen cannot invent coordinates

Three independent mechanisms, none of them a prompt instruction:

1. The response schema has **no coordinate field**.
2. Qwen answers in **ids**; ids resolve against the evidence package.
3. An unresolvable id is dropped at the boundary; coordinates are read from the evidence.

Test 7 (§9) is the proof: given misleading visual input and correct deterministic geometry, the final
coordinates must come from the geometry.

---

## 7A. Stability — reproducible, attributable, resumable, bounded

Everything above describes what the pipeline *computes*. This section is about whether you can **trust a
result twice**, and it is written from this repository's own recorded failures rather than from a generic
hardening checklist. Every item below names the failure it prevents.

Stability here means exactly four things:

> **1. Reproducible** — same input, same output, byte-identical.
> **2. Attributable** — a quality change can always be traced to code or to the plane, never guessed.
> **3. Resumable** — a 160-page run survives an interruption without redoing the work.
> **4. Bounded** — one bad producer, page or part cannot take the job.

### 7A.1 Reproducible — because a score that oscillates is not a measurement

**The failure this prevents:** `590-MH` swings **0.0 to 1.0 across identical runs** and has never produced a
hole. A pipeline whose output moves on its own cannot be regression-tested, and every comparison against it
is noise.

| Rule | Why |
|---|---|
| **Every model call is `temperature=0`, fixed seed, fixed `top_k/top_p`** | Qwen's two looks, the doc lane, any learned producer. Unlimited-OCR already runs at 0.0; the VLM must too |
| **Every solver is seeded** — `scipy.least_squares` initial guess is the ink, RANSAC seeded from a content hash | RANSAC unseeded is a slot machine |
| **No wall-clock, no `random`, no dict-iteration order** in any decision | ordering differences silently change `argmax` ties |
| **Ties in `argmax` break deterministically** — by `(score, producer_name, id)` | two candidates at identical score must not alternate between runs |
| **`float` comparisons are rounded to a declared precision** before a tie-break | |

**The gate:** `test_same_input_same_output` — run a fixture job **twice in the same process and once in a
fresh one**, and diff the serialised IR **byte for byte**. Any difference is a bug with a name, not
acceptable variance. This is the test that would have caught MH.

### 7A.2 Attributable — the most expensive failure in this repo's history

**The failure this prevents, verbatim from the record:** *a degraded model tunnel produces **stable,
repeatable wrong geometry that reads exactly like a code regression**.* It cost most of a session and **four
wrong attributions** — a bisect pointed at `pipeline_a.py` when nothing in the code had changed. Restarting
the tunnel took the identical tree from 3 holes to 19.

Three additions, all cheap:

**A plane fingerprint on every job.** Recorded before stage 1 and again after stage 9:

```json
{ "plane": {
    "paddle":  { "up": true, "version": "…", "p50_ms": 41 },
    "uocr":    { "up": true, "version": "…", "p50_ms": 380 },
    "qwen":    { "up": true, "model": "qwen35-9b-vision", "weights_sha": "…" },
    "sam": {...}, "mlsd": {...}, "rtdetr": {...},
    "tunnel_drops_during_job": 0 },
  "pipeline_version": "…", "git_sha": "…",
  "tables": { "kfactor": "v3", "iso286": "v1", "iso2768": "v1" },
  "switches": { … every value, resolved … } }
```

**A canary, before and after every job.** One tiny fixture with a known answer goes through the plane. If
the canary's answer changes, **the plane changed — not the code.** A job whose before- and after-canary
disagree is stamped `SUSPECT` and its numbers are excluded from any comparison. This is the mechanical
version of the lesson, so nobody has to remember it at 2 a.m.

**Drops counted *across* the job, not around it.** A multi-minute job can span a drop that heals before the
after-probe — the dangerous case, and the one that produced the wrong attributions.

> **Rule, stated so it can be pointed at: no quality regression may be attributed to code until the canary
> and the plane fingerprint have been compared.** The repo has paid for this one once already.

### 7A.3 Resumable — evidence is immutable and content-addressed

**The failure this prevents:** a 160-page corpus sweep dies at page 140 and the whole thing is re-run,
burning hours of single-slot plane time and producing a table nobody trusts because it was stitched from two
sessions.

Every expensive result is cached under a key that **fully determines it**:

```
(content_hash_of_the_input_image, treatment_id, engine_id, model_version, table_versions)
```

Because the key contains the model version, a model upgrade **invalidates exactly what it should** and
nothing else. Because evidence is immutable (§4.4 — nothing is cropped, nothing is mutated in place), a
resumed run is identical to an uninterrupted one — which 7A.1's gate can actually verify.

This also makes the A/B honest: running `pipeline_a` and `drawing_pipeline` over the same corpus **shares
the render and OCR cache**, so the comparison is of the parts that differ, not of two different plane moods.

### 7A.4 Bounded blast radius — one failure is one empty collection

**The failures this prevents:** *"one crop that errors must not cost the page the other thirty-nine reads"*
— already learned once. And the sharper one: **a new `position_source` literal made `parse_sketch_ir` return
`ir: null`, so the job shipped no geometry at all.** One unknown enum value destroyed an entire document.

Isolation is per item, at four levels, and a failure is always **recorded, never swallowed**:

| Level | A failure yields | Never |
|---|---|---|
| one producer | an empty candidate list + `producer_errors[]` | a failed page |
| one region / treatment | that reading missing from the 48 + the error recorded | a failed page |
| one page | that page contributing nothing + `page_errors[]` | a failed document |
| **one part** | that part `status: failed` with its reason + **every other part still emitted** | a failed job |

**Unknown values never null the document.** An unrecognised enum, feature type, or literal is carried as
`unknown` with the raw value preserved — which the open `SemanticFeature` / `SemanticDimension` already
support (§1.2). The gate is explicit: `test_an_unknown_literal_does_not_null_the_ir`, mutation-proven by
injecting a value no version of the schema has seen.

**Every external call carries a timeout**, and the timeout is recorded as a result. A timeout is a resource
bound on one call, not a branch in the pipeline: it yields an empty contribution like any other absence.

**Numerical degeneracy produces low confidence, never NaN.** Three near-collinear points fit a circle of
near-infinite radius; the condition number is checked at the fit and the candidate is scored accordingly.
**No NaN or infinity may enter the IR** — gated, because one NaN propagates silently through a solver and
comes out as geometry.

### 7A.5 Reachability — the nine-instance bug class

**Nine recorded instances** of an operator that is registered and cannot be reached: repairs that existed,
were correct, were gated on exactly the right code, and never ran because a route returned early.

§4.7–4.9 removes the routes (one exit, all repairs always applied). The stability addition makes it
**mechanical**:

> `test_every_registered_operator_is_reached` — enumerate the operator registry, and assert each one is
> invoked on at least one fixture. A newly registered operator with no fixture **fails the suite** rather
> than sitting unreachable for a year.

The same shape covers producers: every producer in every §6.1 pool must win `argmax` on at least one fixture,
or be explicitly marked `experimental`. A producer that can never win is dead weight pretending to be depth.

### 7A.6 Serialisation of the single-slot plane

**The failure this prevents:** a second container running one parallel job **took the plane down** and marked
three jobs SUSPECT with zero tunnel drops.

"Remember to run serially" is not a property. The pipeline takes a **plane lease** — a lock held for the
duration of any plane-touching stage — and a job that cannot acquire it **waits**; it does not proceed
degraded. The lease is recorded on the job, so a run can prove it had exclusive use.

### 7A.7 Golden regression

With 7A.1 (byte-identical output) and 7A.3 (content-addressed cache), a golden set becomes possible and
cheap: freeze the full serialised output of **N representative jobs** — one per document class from §4A
(CAD ink, hand-drawn, bundle, multi-part, annotated) — and diff every change against them.

**A diff is not a failure; an unexplained diff is.** The review question is always *"which change caused
this, and is it an improvement?"* — answerable only because the output is deterministic and the plane is
fingerprinted.

### 7A.8 What stability adds to the ledger

```
pipeline_version · git_sha · model_versions · table_versions · switches_resolved ·
plane_fingerprint_before / _after · canary_before / _after · canary_agrees ·
tunnel_drops_during_job · plane_lease_held ·
producer_errors · page_errors · part_failures · timeouts ·
cache_hits / _misses · determinism_check · golden_diff
```

`canary_agrees: false` **excludes the job from every comparison in §9.3** — automatically, not by
remembering. That single field is the difference between a corpus table you can act on and one that cost
four wrong attributions.

## 8. Prerequisites outside the pipeline

### 8.1 Unlimited-OCR discards its bounding boxes

`projects/shinrai/ingest/unlimited-ocr/server.py` strips the model's own grounding:

```python
_REF_DET = re.compile(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", re.DOTALL)
_DET     = re.compile(r"<\|det\|>.*?<\|/det\|>", re.DOTALL)
```

The model **emits** `<|ref|>label<|/ref|><|det|>[box]<|/det|>`; the sidecar deletes it, because its only
consumer so far was Markdown for GBrain chunking. Required: an **additive** `?grounding=true` mode returning
`{markdown, items:[{text, bbox, label, page}]}`. The default response is unchanged, so Corporate and
Education ingest are untouched.

**Measure before building on it:** the coordinate space of `<|det|>`. The server resizes to
`UOCR_IMAGE_SIZE=1024` before inference. Boxes in this family are usually normalised over the resized image,
but *usually* is not a basis for a TRUST primitive — `ocr-server/imageprep.py`'s own docstring records that
an upscale without a rescale back *"silently corrupts the bbox TRUST spine"*. First task is a render-verified
overlay on a known fixture, as every existing parser in this tree already ships.

**This is not a blocker for the whole pipeline.** With no boxes, Unlimited-OCR is still the second *reader*
and the ladder still works — its reads are associated with the refinement region (§4.3). Grounding improves
localisation; it does not gate consensus.

### 8.2 Unlimited-OCR is switched off in this deployment

`deploy/product/.env:31` sets `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:1` — unroutable — so the service
answers nothing and `pixelrag_doc._document_lane_url()` short-circuits it. Compose defaults are `:9010`
(`docker-compose.factory-cad.yml:86`, `docker-compose.yml:123`); host publish is `:9011`. Note that
`ops/ws-factory-pixelrag-tier-eval.sh` **already hard-requires it** — it dies on `unlimited-ocr :9011 down`
— a dependency check that has been in the corpus gate the whole time the product plane had the service off.

Until it answers, every region has one reader, `consensus` is `false` everywhere, and the run measures
nothing about agreement.

---

## 9. Testing

### 9.0 Dataset reality check — **measured against all 69, 2026-09-16**

The spec above was written from the architecture. This section is what the customer's drawings actually
are, measured with `pdfplumber` + `pypdfium2` over all 69 files / 160 pages. **Six findings contradict
assumptions the spec was making**, and each one's consequence is folded back into the section it breaks.

| # | Measured | Consequence |
|---|---|---|
| **D1** | **86 % of pages are scanned raster.** Vector content on 12 %; the **complex tier is 100 % scanned, 0 % vector, 0 % text layer** | the vector-path producer (§6.1) is real but fires on 1 page in 8 and **never** on the hardest tier. Keep it — it is free when present — but nothing may lean on it |
| **D2** | 🔴 **CORRECTED 2026-09-17 — the corpus is FAXES, and we can name the standard.** **71 % of pages are exactly 204 × 98 dpi** (ITU-T Group 3 fax *standard* vertical resolution, 203.2 × 97.8); 14 % are 204 × 196 (G3 *fine*); 11 % are 200 × 200 (a real scanner). **Vertical information floor is 98 dpi**: 1 mm is **8.0 px horizontally but only 3.9 px vertically**. | rendering at 200 dpi is ~1:1 horizontally and a **2× vertical upsample** — it adds no vertical information. **Resolution is anisotropic, so reading quality is too**: a horizontal dimension line is resolved twice as well as a vertical one, and vertical JIS callouts sit at 98 dpi, which is where OCR fails hardest. That is independent support for §4.2's ×3 crop upscale and the 90/270 orientation sweep. Record `native_dpi_x/y` per page. |
| **D3** | 🔴 **85 % of scanned pages have NON-SQUARE pixels, and the distortion is severe, not jitter.** **Median aspect 2.08**; **70 % of pages exceed 50 %** distortion. Trimodal, not continuous — 2.08 (fax standard) / 1.04 (fax fine) / 1.00 (scanner). *(An earlier pass reported median 8.5 % from pdfplumber; that mixed frames — it divides raw `srcsize` by a bbox in ROTATED page space, and 61 % of pages carry `/Rotate`. Re-measured from the image object MATRIX, which gives the true axis mapping.)* | **every drilled hole is a 2:1 ellipse in the source.** Hough/EDCircles look for circles and will miss or mis-size them; `same_radius` is wrong; a single `px_per_mm` is a fiction. **Fix in §4.1: always render the PAGE at a uniform DPI, never use the embedded image** — the rule is unchanged and now better justified. Hole-radius error stays **anisotropic** after resampling, because the vertical pixels were interpolated. |
| **D4** | 🔴 **Only 39 % of pages are upright.** 71 pages carry `/Rotate 270`, 19 carry 90, 8 carry 180. **6 files have mixed rotation across their own pages** | OCR already sweeps orientations — **the geometry lane does not.** A sideways page makes `dimension_binding`'s "band above/below the outline" wrong, and breaks §6.9's "a top view shares X". §4.1 must establish a **canonical upright page** before any geometry runs |
| **D5** | Only **3 files (14 pages)** carry a PDF text layer | small, but those pages get **exact text with exact boxes and no recognition at all**. Worth a producer (§9.0.1) — and note it is *not* a third OCR engine, so directive §5 does not bar it |
| **D7** | 🔴 **16 % of pages carry highlighter, 8 % carry red ink**, across 8 of 69 files | stage 1 as first written greyscaled immediately and **would have destroyed the customer's own emphasis marks** — now fixed in §4.1. Highlighter on an RFQ is the customer pointing at what they want; red is a revision. §4A.3 makes colour its own evidence channel, extracted before greyscale |
| **D8** | 🔴 **16 of 28 multi-page files are internally heterogeneous** (mixed page size / rotation / DPI). One 7-page file has **6 page sizes** and draws **7 different parts**; `452-KS-452` is **entirely hand-drawn** and its footers read `1/2`,`2/2` in a **3-page file** | a multi-page PDF here is an **RFQ bundle**, not a document, and some sheets are freehand sketches rather than CAD ink. §4A.1 and §4A.2 |
| **D6** | Page sizes are non-standard scanner sizes — `610×845pt`, `858×1197pt`, `1173×858pt` — only 31 of 160 are true A3/A4 | paper size can never be used to infer scale. Three pages of one file are **genuinely empty** (no text, no vector, no image) and must contribute empty collections, not errors |

#### 9.0.1 What one real sheet demanded that the spec had not

Rendered `複雑/179-260302-3634-FD-54070001_0001.pdf` page 1 and read it. It is a formed sheet-metal part
(`エアシリンダカバー`, SS400, 数量 1) and it required six things the spec did not yet have:

| Seen on the sheet | Required addition |
|---|---|
| **Handwritten marker notes over the print** — `ミガキ t1.6 レーザー+曲`, `ミガキ t2.3 レーザー`, and handwritten `70` / `51` / `19` **struck through and replacing printed values** | a **handwriting lane**: separate handwritten strokes from printed, and detect **strike-through** on printed values. A crossed-out printed dimension must never become a driving dimension, and a handwritten correction must reach the operator as a correction — not be silently merged. This matches the standing preference that customer handwriting be classified separately and clarified before the IR commits |
| **Parenthesised dimensions** — `(46)`, `(16.5)`, `(28.5)`, `(64)`, `(55)`, `(43.9)` | **`(n)` is a REFERENCE dimension, not a driving one** (JIS/ISO convention). Feeding it to §11.1's constraint solver as driving **over-constrains the sketch** and corrupts the solve. One-line rule in the dimension parser, and a skill note |
| **`尺度 1:3` printed in the title block** | a **printed-scale producer** for `px_per_mm` (§6.4): `native_dpi / 25.4 × ratio`. Direct, printed, and strong — and the spec had no such producer |
| **Four views of one part on one page** — front, two sides, plus `A矢視` (arrow/detail view) | §6.9's view registration is **the normal case here, not an edge case**. `A矢視`-style directed detail views need their own handling: they are a view *of* a feature, not a fourth orthographic projection |
| **Title block as a structured table** — 番号 / 部品名称 / 材質 / 数量 / 適用 / 図番 / 尺度 | PP-Structure or TATR (§6.1.1) gives material, part name, **quantity** and part number as table cells. This is the cleanest source for the §4.4a part label and BOM quantity |
| **`2-C5`, `C40` chamfers · `長穴` slots · `裏側M5N溶接` weld callouts · `4-φ6` weld-stud holes** | the skill set needs **welding** (溶接) and the **C-chamfer** notation; both were missing from §6's list |
| **`SS400` printed vs `ミガキ` handwritten** | a **printed-vs-handwritten material conflict** is surfaced, never resolved silently — the same doctrine as an OCR disagreement |

**New module:** `geometry/learned/handwriting.py` — stroke classification (printed vs handwritten) and
strike-through detection. Both are perception tasks with label answers, so they sit on the safe side of the
trust boundary; the *values* still come from consensus OCR and exact fits.
**New producer:** `ocr/pdftext.py` — the embedded text layer (D5), exact text and exact boxes, contributing
to the consensus pool as a third *source* (not a third recogniser).
**New skills:** `welding.md`, `reference_dimensions.md`, `handwriting.md`, `title_block.md`.

#### 9.0.3 Reconciliation with the independent dataset report (`DATASET_REPORT.md`)

A full human-supervised categorisation of the corpus — **every page of every PDF rendered and inspected, no
sampling** — was supplied after this spec was drafted. It is far more thorough than §9.0's automated
measurement, it **confirms** the structural findings, and it **corrects the design in seven places**, one of
which reframes the entire CAD end.

**The counts reconcile exactly, across two different snapshots.** The report covers
`AIテストデータ-20260914T123453Z-1-001`: **165 pages**, 151 unique, 14 duplicate. §9.0 measured the
`cad_drawings/` export of 2026-09-05: **160 pages** (簡単 45 · 普通 83 · 複雑 32). Per folder the unique
counts agree — 簡単 45, 普通 83 — and 複雑 32 − 7 (the `900-…copy.pdf`) − 2 (`590-…YK`, present in **both**
普通 and 複雑) = **23**, the report's figure. Both numbers are right for their own snapshot; the newer one
holds 5 more pages. **Prefer the report's figures, and cite the snapshot with any number.**

**Independently confirmed:** OCR is mandatory (139/165 pages with no text layer, and exactly **2** real
vector pages — a stronger finding than my 12 %); multi-part sheets ≈14 %; handwriting on ≈40 %; digital
highlight on 20 drawings (my colour measurement said 16 % — the same finding); fax headers; rotated and
180° scans; and page triage before part segmentation.

##### The seven design corrections

| # | Report finding | What it changes here |
|---|---|---|
| **R1** | 🔴 **§2 — the ground-truth pair fixes the target schema.** `図面をもとにした入力例` pairs a drawing with **screenshots of the shop's CAM `パターン作図` dialog**, showing what a human typed to reproduce it: `rectangle XL=306 YL=50`, `circle dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10`, `obround XL=17 YL=12 angle=90 count=3 pitch=143`. **The expected output is a list of `{primitive, size, rotation, count, pitch, offset}` records — not a B-rep and not prose.** | **§4.7–4.9 is re-aimed.** The CAM record set becomes the **primary** deliverable; STEP/B-rep is demoted to secondary. Detailed below |
| **R2** | 🔴 **§5 C2 — parametric order templates, 6 drawings.** A pre-printed *generic* outline (φA, A×B×t) whose real values live in an adjacent table. *"The geometry on the page is NOT the geometry of the part. A pixel-level extractor will read the template and get the wrong answer."* | **the ink-first doctrine produces confidently wrong geometry on these.** Needs `page_role: parametric_template` and a hard rule — when a template is detected, ink geometry is evidence of the **template**, not the part; the **table** is the authority |
| **R3** | **勝手違い (opposite hand) on 20 drawings, 13 %** — *"silently doubles the part count and mirrors every feature"* | **§4.4a has no handedness concept at all.** A 勝手違い note means *this part plus its mirror, each at the stated quantity*. It changes part count, BOM rows and flat patterns |
| **R4** | **Ordinate / baseline dimensioning on 25 drawings, 16.6 %** — one customer's house style, *"a different parsing problem from chained dimensions"* | **§6.4 and §6.8 assume chains and spans.** Ordinate dimensioning measures everything from a single datum and there is no chain to sum. A distinct producer |
| **R5** | **Stamps on 28 drawings, 18.5 %** — 印鑑 / 出図 | **a round hanko stamp is a circle.** §6.5's six hole producers will find it. This is a named false-positive class, not something a generic small-blob filter catches |
| **R6** | **Edge scallops, square/rectangular cutouts, non-uniform bolt circles.** `semicircular_notch` is *"a cut on the outline, not inside it"*; `□101.6×370` is *"a rectangular aperture, not a hole — a different primitive"*; `F010_p01` has 9 holes at mixed 23/45° | §6.5 looks for voids **inside** the outline, and PCD handling assumes **equal** division. Three real gaps |
| **R7** | 🔴 **the report's §6.2 NOT OBSERVED, and its §10.7 "Don't expect machining"** — no pockets, grooves, keyways, bosses or turned parts; **no GD&T frames**; **no surface-finish symbols on geometry**; **no first-angle projection**; exactly **one** explicit ± tolerance in 151 drawings | **several things in §11.4 and §6 are empty classes.** Cut or demote them — an empty class is worse than a gap, because it looks like coverage |

##### R1 in full — the target schema

This is the most consequential item in the report, and this spec had it wrong. §4.7–4.9 builds a constrained
B-rep solid and exports STEP AP242. **That is not what the shop's workflow consumes.** The ground-truth pair
shows the real target: a parametric primitive-and-pattern record list, in the vocabulary of the CAM dialog's
own palettes —

```
primitives : cross · circle · square · rounded_rect · octagon · obround · kidney/arc_slot · teardrop · hexagon
patterns   : single · linear · grid · full_circular · partial_circular · staggered_grid
per record : { primitive, XL, YL, dia, angle, count, pitch, offsetX, offsetY }
```

**What changes:** `cad/deliver.py` gains `cam_records.json` as the **primary** artifact, and it is what §9.3
scores against the ground-truth pair — the one place in this corpus where a machine-checkable expected
answer exists.

**What does not change:** stages 1–6 feed it unaltered. An outline, holes with centres and diameters, slots,
patterns with counts and pitches — that **is** this record set, already. The re-aim is in what stage 9 emits
and what stage 8 is scored on, not in how the drawing is read.

**Nor is the B-rep work wasted.** STEP, the flat pattern and the derived drawing remain — demoted to
secondary — and §11.5's re-dimensioning still validates the very numbers the CAM records carry. A record set
that survives being built into a solid and re-measured is a record set worth sending to a laser.

🔑 **One number in the report validates §11.4 independently.** The M12 tapped holes are entered as
`dia=10.3` — the **tap-drill** diameter, not 12. That is exactly what §11.4's ISO 261/965 resolution
produces, now confirmed against what a real human actually typed.

##### What to remove, per R7

| Remove or demote | Why |
|---|---|
| `gd_t.md` skill · ISO 1101 frames in §11.4 | **zero GD&T frames in 151 drawings** |
| `surface_finish.md` skill · ISO 1302 in §11.4 | **zero surface-finish symbols placed on geometry** |
| ISO 286 fits (`φ12H7`) in §11.4 | **one** explicit tolerance in the entire corpus; tolerancing is otherwise left to the JIS standing note. Keep **ISO 2768 / JIS B 0405 general tolerances**, which is how this corpus actually works |
| first-angle detection (§6.9) | **not observed.** Keep the symbol producer — it is nearly free, and a quoting inbox will eventually see one — but drop the claim that it is load-bearing |
| `pocket` · `keyway` · `boss` · `groove` in the feature vocabularies | not observed. They stay *carryable* through the open `SemanticFeature`, but get no skill and no realiser |

Keep instead, because the report says this is what the corpus is: **展開 flat-pattern development (38
drawings, 25 %)**, **bend + multiple_bends (87 + 45)**, **長穴 slots (29)**, **勝手違い (20)**, and the
Japanese shop vocabulary of the report's §10.2 (quoted below) — キリ · タップ · 長穴 · ザグリ · 皿モミ · 通シ · 深サ ·
曲げ · 展開 · 勝手違い · 等配/等分 · 板厚 · 枚/ケ/台/本 · 2B/HL/ミガキ/黒皮/ボンデ · 第三角法 · 矢視.

##### Smaller additions the report forces

- **Price annotations on 18 drawings, 12 %** — handwritten prices on the sheet. A number that must **never**
  be parsed as a dimension. Classified, not filtered away.
- **Redaction bars (2)**, **pasted notes (1)**, **email and UI screenshots (4)** — further `page_role` values.
- **Photographed on a desk (2 pages)** — wood grain, perspective, uneven lighting. §4.1 has deskew but **no
  perspective correction**; these need dewarping before any geometry runs.
- **Incomplete bundles** — `F008` is marked "6 of 6" with only 2 sheets present; `F069` is numbered 01/08
  with 7 pages. §4A.1 already reads `n/m` footers; it must also **report missing sheets**, which is a
  quoting blocker rather than a reading problem.
- **A question written on the drawing** — `F059_p03`: the supplier highlighted a dimension and wrote *"please
  tell me this dimension"*, proposing 200. Colour plus handwriting plus an unanswered question: surfaced to
  the operator, never silently adopted.
- **Bend direction unstated** on 5 hand-sketched bent parts — §11.3 needs up/down; absent, it is a clarify.
- **Grain direction** noted on all 15 tray sheets — a manufacturing constraint that belongs in the BOM.
- **Quantities span 1 to 64 pieces.**

##### One reporting change

🔴 **Stop reporting per difficulty folder.** The report is explicit: *"the difficulty folders are not
labels… 簡単 contains 3-part sheets with printed isometrics; the hardest page to read sits in 複雑 for
reasons unrelated to its geometry."* They track **estimating effort**, not geometry. §9.3's per-tier tables
therefore measure the shop's pricing intuition rather than the reader. **Report by the report's own clusters
(C0–C9)**, and stratify the test set by its §7 rare cases — a random split strands most of them on one side.

#### 9.0.2 What the measurement did **not** overturn

Stated so the confirmations are as visible as the corrections: the corpus **is** Japanese sheet-metal
fabrication (§11.3 is the right deliverable); multi-view **is** the norm (§6.9 earns its place); scans **are**
noisy and low-resolution, which is precisely the regime where §4.5's ×3 crop upscale and §6.1.1's learned
producers matter most; and the ×3 upscale is now *measured* as necessary rather than assumed — at 148 dpi a
`t3.2` glyph is roughly 10 px tall, which is the exact regime in which PaddleOCR's documented downscale
corruptions (`Ø120 → "20 mm"`) occur.

### 9.1 The nineteen acceptance tests — the definition of done

The directive (§28) named seven. Twelve more were added by the dataset itself (§9.0 / §9.0.3) and by the
document classes in §4A — every one of them pins a case measured on a real customer file, not a fixture.

| # | Input | Must produce |
|---|---|---|
| 1 | circle + `φ12` | one deterministic circle · one OCR dimension · diameter 12 |
| 2 | 4 circles + `4-φ12` | four geometry entities · **one** `hole_pattern` feature · count 4 · Ø12 · `geometry_refs` = the four circles |
| 3 | Paddle `φ12` vs Unlimited `φI2` | **all 24 treatments recorded** · provenance shows `agreement_support` (how many agreed), `settled_by` (which ones) and `dissenting` (which did not) |
| 4 | `面取り` | JA OCR evidence preserved verbatim · chamfer feature via `japanese_engineering` skill · `original_text` intact |
| 5 | visible circles, unreadable dimension | circles preserved with pixel geometry · **no fabricated diameter** · feature stays `proposed` |
| 6 | feature outside the skill set | `SemanticFeature`, `status: "proposed"`, evidence preserved · **never discarded** |
| 7 | misleading visual input, correct deterministic geometry | final coordinates originate from the geometry evidence · never from Qwen |
| **8** | **one page drawing two plates**, `①`/`②`, a standing note `穴は13φ` above both, `x 4` beside one | **two parts**, both carrying Ø13 from the page note · quantity 4 on the labelled one · nothing cropped · `union_evidence` names the labels |
| **9** | **one part across three pages** — front, section, bend table, `SHEET 1 OF 3` | **one part**, `pages: [1,2,3]` · the bend table on page 3 reaches it · `union_evidence` names the continuation and the view registration |
| **10** | two 110 × 110 plates at **t1.6 and t3.2** | **two parts** — the gauge blocks the union that extents alone would have made (the measured `normaldrawing_2` case) |
| **11** | a part wrongly split, then re-labelled by the operator | the rebuild uses the **same evidence** — **zero re-reads, zero OCR calls, zero model calls** |
| **12** | a scan with **non-square pixels** (149 × 134 dpi) containing a true circle | the rendered page is **square-pixel**; the hole fits as a **circle**, not an ellipse; `native_dpi_x/y` recorded (**D3**) |
| **13** | a page with **`/Rotate 270`**, and a file with **mixed rotation across pages** | every page reaches geometry **upright**; `dimension_binding` bands and §6.9 view registration operate on the canonical orientation (**D4**) |
| **14** | a printed dimension **struck through** with a handwritten value beside it | the struck value is **not** a driving dimension; the handwritten value reaches the operator **as a correction**, never silently merged (**§9.0.1**) |
| **15** | `(46)` beside a driving `143` | `(46)` is **reference** — recorded, and **never passed to the constraint solver** |
| **16** | a sheet stating `尺度 1:3` and no usable dimension line | `px_per_mm` still resolves, `source: "printed_scale"` |
| **17** | `452-KS-452` — 3 hand-drawn pages, footers `1/2` `2/2` | **5 parts**, three gauges, quantities 4/4/4/1 from the boxed `×N` · **2 bundle segments** (the `n/m` footer contradicts the 3-page file) · `sheet_style: hand_drawn` · the addendum note recorded, not resolved |
| **18** | `900-624-TN-YO` — 7 pages, 6 page sizes, highlighter on 2 | **7 parts** · page-7 template change recorded · `customer_emphasis` regions preserved with what they cover · colour never merged into ink |
| **19** | 🔑 **the ground-truth pair** — `図面をもとにした入力例` p1 (306×50 bar, 3-M12, 3-Φ12 長穴 @143) | `cam_records.json` reproduces the CAM dialog **field for field**: `rectangle XL=306 YL=50 angle=0` · `circle dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10` · `obround XL=17 YL=12 angle=90 count=3 pitch=143 offsetX=10 offsetY=11`. **The only machine-checkable expected answer in the corpus** — and note `dia=10.3` is the M12 **tap drill**, which §11.4 must resolve |

Tests 3, 5, 6 and 7 are the ones that fail silently if the design drifts. Each ships with a proven mutant:
remove the guard and the test must go red.

### 9.2 Corpus

Japanese CAD drawings · simple plates · plates with holes · hole patterns · slots · threads · counterbores ·
countersinks · chamfers · fillets · GD&T · dense-dimension sheets · multi-view · low-resolution scans ·
rotated text · small text · mixed JA/EN. Seeded from the existing customer corpus
(`cad_drawings/{簡単,普通,複雑}` — 69 files, **68 distinct by content**, ~160 pages) plus synthetic fixtures
for the cases the customer set does not cover.

⚠ **Key by `(tier, filename)` + content hash, never by count.** Measured 2026-09-16: the complex tier holds
a byte-identical duplicate (`900-260624-TN-YO-57500001_0001 copy.pdf`), and two filenames appear in two
tiers each. Lessons **L-003**, **L-004**, **L-005** all fire on this corpus.

### 9.3 Metrics — reported separately, never as one score

```
OCR agreement · OCR character accuracy · dimension accuracy · bbox accuracy ·
circle recall · hole recall · hole precision · outline accuracy · px_per_mm accuracy ·
text↔geometry association · feature recall · feature preservation ·
false geometry · false-ready rate
```

Plus three the multi-producer design makes available for the first time, and which decide whether §6.0 paid
for itself:

- **fit residual distribution** (px) for circles and lines — the honest accuracy of a coordinate, which no
  accumulator-based detector could ever report.
- **producer corroboration rate** — what share of accepted primitives two or more independent producers
  found. A circle only Hough saw is weaker evidence than one EDCircles and RANSAC both found.
- **producer win rate per job** — which producer's candidate survives `argmax`. If EDCircles never wins, the
  contrib dependency is not earning its place; if Hough never wins, it can eventually be retired from the
  pool without any behavioural change, because removing a producer is removing an entry, not a branch.

And three that decide whether the **learned** producers (§6.1.1) earn their place — the whole point of
letting models into the geometry stage is that it is measurable:

- **model-only rate** — share of accepted primitives that *only* a learned producer found. High and correct
  means the models are recovering real geometry the classical detectors miss. High and wrong means fiction.
- **`restored_only` rate and its precision** — the direct measure of super-resolution hallucination.
- **`attention_yield`** — how often a region the model flagged as "something missing here" produces a real
  deterministic fit. Near zero and the attention pass is dropped, touching nothing else.

And the part-assignment measures (§4.4a), reported **per document**, not averaged into a per-part score:

```
parts_found vs parts_true · over-split rate · under-merge rate ·
union_evidence kind distribution (label · ink · view_registration · continuation) ·
page-note reach (parts that received a sheet-level note that applies to them) ·
quantity accuracy · pages_per_part · relabel cost (must be 0 re-reads)
```

**Over-split and under-merge are reported separately and are not symmetric.** Splitting one part into two
yields two correct solids and a BOM row to merge; merging two parts into one yields a solid that does not
exist. The default-separate rule in §4.4a trades the first for the second deliberately, and these two
columns are how that trade is checked rather than assumed.

And the CAD-side measures §11 makes possible — these are what "proper CAD" is scored on, and none of them
exists today:

```
dof_remaining · solve_residual_mm · max_point_move_mm ·
brep_valid_rate · step_roundtrip_delta (volume · bbox · face count) ·
re-dimension pass rate PER DIMENSION · mass-property delta ·
unfold↔refold agreement · flat-blank area vs stated blank ·
DFM violations by rule · tolerance resolution coverage (how many callouts became bands) ·
derived-drawing ↔ source-drawing dimension diff
```

**`dof_remaining` and the per-dimension re-dimension rate are the two to watch.** Degrees of freedom left in
the sketch is a direct, honest measure of how much of the drawing was actually understood — it cannot be
gamed by reading less, which is exactly the failure mode **L-018** records for the verify score. And a
per-dimension pass rate names *which* dimension is wrong, where a single score only says that something is.

Plus, mandatory beside every score: **characters read per engine.** Per **L-018**, a verify score is not
monotonic in reading quality — `225-260702-100-KS` scored **0.9 on 367 characters** having read almost
nothing, and **0.55 on 4000 characters** with an honest `feature_count_underfit`. A blind pass and a correct
read are indistinguishable by score, **and the blind pass scores better.**

🔴 **Score the CAM records first, and report by cluster — not by difficulty folder** (§9.0.3).

The ground-truth pair is **the one place in this corpus with a machine-checkable expected answer**:
`{primitive, XL/YL/dia, angle, count, pitch, offsetX, offsetY}` per feature, as a human actually typed them.
**Exact-match rate per field** against it is a harder and more honest number than any geometry score, and it
is the number the shop's workflow actually cares about.

And 簡単/普通/複雑 track the shop's **estimating effort**, not geometry — *"簡単 contains 3-part sheets with
printed isometrics; the hardest page to read sits in 複雑 for reasons unrelated to its geometry."* A per-tier
table measures pricing intuition. Report by the dataset report's clusters **C0–C9** (flat plates · bent
brackets · hand sketches · tray family · weldments · folded covers · hat sections · parametric templates ·
non-drawing · special forms), and **stratify the test set by its §7 rare cases** — countersink, counterbore,
blind hole, true section, non-uniform bolt circle, photographed page, 180° scan and the rest appear once or
twice each, and a random split strands them all on one side.

### 9.4 How a corpus run is done

Serial by **lease**, not by discipline (§7A.6) — the model plane is **single-slot**; a parallel job takes it
down and marks jobs SUSPECT with zero tunnel drops. A canary runs before and after every job, and
`canary_agrees: false` **excludes that job from the table automatically** (§7A.2). Count tunnel drops *across* each job, not around it: a degraded tunnel produces
stable, repeatable wrong geometry that reads exactly like a code regression.

**Budget for the whole corpus, so nobody is surprised by the treatment grid (§2c):**

| | per page | × 160 pages |
|---|---|---|
| OCR — 24 treatments × 2 engines, **contact-sheet batched** | **48 calls** | ~**7,700** |
| VLM — 2 looks per page (annotated + ink-only) | 2 calls | ~320 |
| Geometry producers, fits, solve, build, verify | CPU | CPU |

The batching is what makes "run every treatment on every region" affordable: unbatched it would be
`24 × 2 × N_regions` — around 9,600 calls on a dense sheet — and batching makes it **independent of region
count** without introducing a single condition. Cost is still never used to skip work (§3.1); it is stated
here so the run can be planned rather than discovered.

---

## 10. Build order

| # | Work | Gate |
|---|---|---|
| 0 | Unlimited-OCR grounding mode + coordinate overlay fixture | render-verified overlay |
| 0b | Container up, `.env:31` pointed at it | a real grounded response |
| 0c | `runtime/` — fingerprint · canary · cache · lease · isolate (§7A) | **built FIRST**: `test_same_input_same_output` (byte-identical, fresh process); canary disagreement marks SUSPECT; an unknown enum does not null the IR; a killed run resumes identically |
| 1 | `evidence/models.py` + `provenance.py` | ids mint, references resolve, unresolvable refs drop |
| 2 | `page_renderer.py`, `preprocess.py` | 200 dpi manifest over all 69; variants cached |
| 3 | `ocr/paddle.py`, `unlimited.py`, `normalize.py` | both engines, same variant, one coordinate space; `Φ12 ± 0.02` ≡ `φ12±0.02` |
| 3b | `ocr/coords.py` | **round trip `page → crop → page` is identity within 1 px** under every treatment and upscale, including the deskewed and rotated ones |
| 3c | `ocr/regions.py` | three sources merge by cluster identity, **no IoU constant in the module**; a callout neither engine read still forms a region from its glyph cluster; `4-`+`φ12` and `4-φ12` resolve to one region |
| 4 | `ocr/consensus.py`, `region_refiner.py` | **Test 3**; **48 readings per region always** (24 treatments × 2 engines); contact-sheet batching keeps it at 48 calls/page regardless of region count; crop never bisects a component |
| 5a | `geometry/fitting.py` — Taubin circle fit, TLS line fit, residuals | fits recover a known synthetic circle to **sub-pixel**; residual rises monotonically with injected noise |
| 5b | `geometry/*` classical producers wired into pools | **Tests 1, 5**; every producer always contributes; outline `argmax` over four always-computed candidates; a missing producer (no `opencv-contrib`) yields an empty contribution, not a branch |
| 5b-ii | `geometry/learned/` — SAM · M-LSD · symbols · layout · restore | every learned candidate is **re-fit** and the model's own numbers are **not stored** (mutation-proven: store them and the test goes red); a model that is not deployed contributes an empty set; `model-only` and `restored_only` are recorded |
| 5b-iii | `geometry/learned/attention.py` | one fixed pass; flagged regions become crops for the **same** deterministic producers; a flagged spurious feature is **re-measured, never deleted**; `attention_yield` recorded |
| 5c | `geometry/spatial.py` — Shapely + cKDTree | relations only; a rectangular set of equal circles yields `same_radius` + `rectangular_arrangement` and **never** the words "hole pattern" |
| 5d | `geometry/links.py` — spans · traced leaders · proximity | a leader line traced from a callout to a circle produces `annotates` with `via: "leader_line"`; a callout with no drawn link produces only a ranked proximity candidate, and says so |
| 6 | `evidence/builder.py` | the §4.4 **document-level** package, one block per page; page notes are sheet-scoped; empty collections where evidence is absent; **no crop path exists in the module** |
| 7 | `semantic/qwen.py` + 11 skills | **Tests 2, 4, 6, 7**; schema carries no coordinate field |
| 8 | `ir/` re-export + `relationships.py` | no parallel schema; existing IR tests stay green |
| 5e | `geometry/annotations.py` — §4A.3 colour | highlighter and red survive to the evidence package with what they cover; **greyscale variants unchanged**; colour never alters a number (mutation-proven) |
| 5f | `geometry/freehand.py` — §4A.2 | **Test 17**; stroke-graph outline on a non-closed hand rectangle; dot-blob holes Hough cannot see; boxed `×4` becomes quantity; `sheet_style` recorded, never branched on |
| 8b | `ir/parts.py` — §4.4a + §4A.1 bundle segmentation | **Tests 8, 9, 10, 11, 17, 18**; a footer `n/m` that contradicts the page count splits the bundle; union only on drawn evidence; **relabel costs 0 re-reads** (mutation-proven: make it re-extract and the test goes red); over-split and under-merge reported separately |
| 9 | `verify/` + existing emitters wired | emission always runs; readiness derived |
| 10 | `pipeline.py` | **✅ nine stages live 2026-09-18** — 189 lines, branch lint, no `crop`; VERIFY writes `verify_report`; DELIVER spreads `cam_records` onto the job |
| 10b | golden set — one job per §4A document class, frozen | a diff is reviewable because the output is deterministic and the plane is fingerprinted |
| 10c | `test_every_registered_operator_is_reached` + every producer wins once | the nine-instance bug class becomes a failing test, not a year of silence |
| 10d | **`cad/cam.py` — the PRIMARY deliverable (§11.0a)** | **✅ Test 19 green 2026-09-18**: `rectangle XL=306 YL=50`, `circle dia=10.3 count=3 pitch=143 offsetX=10 offsetY=-10`, `obround XL=17 YL=12 angle=90 count=3 pitch=143`. Stages 1–6 only — no solver, no OCCT, no STEP |
| 11 | 69-drawing A/B vs `pipeline_a`, serial, **sharing the render+OCR cache** | §9.3 table, per tier |

**Then the proper-CAD chain (§11), in this order — each step is independently measurable and each one is
worth shipping alone:**

| # | Work | Gate | Why this order |
|---|---|---|---|
| 12 | `cad/standards/` — ISO 286 · 2768 · 261/965 · JIS キリ/リーマ | `φ12H7` → `12 +0.018/0`; `M8` → pitch 1.25, tap drill 6.75 | pure data tables, zero geometry risk, immediate value on every drawing |
| 13 | `cad/sheetmetal.py` — K-factor, BA/BD, unfold + refold | unfold↔refold agrees within 0.1 mm on synthetic L and Z profiles; a known `9t × 100 × 446` blank note reproduces | **the actual deliverable for this customer**, and it un-breaks the STL gate's formed-vs-flat scoring confusion |
| 14 | `cad/validate.py` — BRepCheck · STEP round-trip · **re-dimension** | **✅ OCCT 2026-09-19**: CadQuery 2.8.0 + build123d 0.11.1. Solids keep `shape`. Empty solids skip; flag-only means constructed; a shape runs BRepCheck (6 faces / 12 edges on a box) and STEP volume/bbox/face/edge. Outline extents from B-rep bbox. Mass prefers solid volume. Status stays `proposed` | the strongest correctness signal available; numbers on the record, never a gate |
| 15 | `cad/dfm.py` | **✅ unit-closed 2026-09-18**: Ø2 vs T=3.2 is `hole_smaller_than_material`; clean 8 mm hole on 80×80 is silent. Version `2026-09-18` | quoting-relevant, and cheap once §13 exists |
| 16 | `geometry/views.py` — projection symbol · registration · depth transfer | already gated in `tests/test_geometry_views.py` (MEASURE leftover, not BUILD) | removes the single-view extrusion limit |
| 17 | `cad/solve.py` — 2D GCS on scipy | a symmetric hole row solves to symmetric; `dof_remaining` drops as constraints are added; solve delta reported | parametric CAD; also the honest "how much did we understand" measure |
| 18 | `cad/features.py` — build123d as second emitter | both emitters build; disagreement between them is recorded as an IR signal, not a library bug | corroboration on the geometry side, same doctrine as dual OCR |
| 19 | `cad/deliver.py` — flat DXF · derived drawing · BOM · PMI | **✅ leftover 2026-09-19**: `cam_records` primary; `flat.dxf` real; AP242 `model.step` / `formed.step` when a solid exists; `pmi.json` / `bom.json` are the same rows; per-part `parts/<id>/…`; nest `document.step`; derived `drawing.svg` / `drawing.pdf`; `model.stl` / `preview.png`. Golden derived-drawing match remains a corpus gate | **closes the loop** — the shop dialog is the output even when STEP is empty |

Steps 12–15 are independent of the reading pipeline and can be built and gated against synthetic geometry
with no OCR, no model plane and no corpus — so they are the part of this work that cannot be blocked by a
dead tunnel.

Kernel and vision suites must stay at zero failures throughout — **1543** kernel and **947** vision as of
2026-09-15, with no expected-red in this tree, so any red is new.

---

## 11. Out of scope

Not touched by this work: the moat and HMAC approve-then-send · tenant binding and Edu⟂Corp separation ·
Core BE routes and auth · the CAD emitters' internals · the FE cockpit · readiness derivation semantics ·
the `ApprovalActionKind` union (sacred invariant #2 — the closed union that must never widen, and *not* the
CAD feature union, which was already open).

---

## 12. Flowchart

### 12.0 The pipeline in nine numbered steps — what we are actually doing

Before the technical charts: the same nine stages in plain language, in order, with what each one is *for*.
One drawing goes in at the top; a human approves a manufacturable part at the bottom. **Every step runs on
every drawing** — there is no branch between any two of them.

```mermaid
flowchart TB
  IN[/"<b>A CUSTOMER DRAWING ARRIVES</b><br/>a PDF · a fax · a phone photo of a napkin sketch"/]:::io

  IN --> P1["<b>STEP 1 — RENDER</b> · make the pixels trustworthy<br/>———<br/>200 dpi · upright · <b>square pixels</b> · every preprocess variant<br/><i>86% of scans have non-square pixels, so a drilled hole arrives<br/>as an ellipse. Fix it once, here, or every later stage is wrong.</i>"]:::s
  P1 --> P2["<b>STEP 2 — READ</b> · find out what is WRITTEN on it<br/>———<br/>3 engines × 24 treatments = 48+ readings of every region, always<br/><i>They vote. Nothing is pruned, nothing is capped, and a callout<br/>neither engine read still becomes a region from the ink.</i>"]:::s
  P2 --> P3["<b>STEP 3 — MEASURE</b> · find out what is DRAWN on it<br/>———<br/>every producer runs — classical, learned, freehand, colour<br/><i>They only propose. An exact fit owns every number, and the<br/>residual it reports IS the confidence.</i>"]:::s
  P3 --> P4["<b>STEP 4 — ASSEMBLE</b> · put it all in one package, crop nothing<br/>———<br/>N parts across M pages · page_role · sheet_style<br/><i>A note like 穴は13φ is sheet-scoped, so it must reach every part<br/>on that page. That is why nothing is ever cropped.</i>"]:::s
  P4 --> P5["<b>STEP 5 — INTERPRET</b> · work out what it MEANS<br/>———<br/>Qwen + 21 engineering skills, answering in ids<br/><i>The schema has no coordinate field, so a model that wanted to<br/>invent a position has nowhere to put it.</i>"]:::s
  P5 --> P6["<b>STEP 6 — REPRESENT</b> · write it down as engineering<br/>———<br/>open IR · features · dimensions · relationships · constraints<br/><i>Nothing is discarded. A feature we cannot build survives as data,<br/>and (46) is marked reference so it never drives the solver.</i>"]:::s
  P6 --> P7["<b>STEP 7 — BUILD</b> · make the actual solid<br/>———<br/>constraint solve → OCCT feature tree → unfold → standards<br/><i>A real B-rep kernel, twice over (CadQuery and build123d), plus<br/>the flat blank the laser actually cuts.</i>"]:::s
  P7 --> P8["<b>STEP 8 — VERIFY</b> · prove it matches the drawing<br/>———<br/>re-dimension every stated number · STEP round-trip · DFM<br/><i>It demotes to 'proposed' and names the failure. It never deletes<br/>evidence and it never silently passes.</i>"]:::s
  P8 --> P9["<b>STEP 9 — DELIVER</b> · give the shop what it actually uses<br/>———<br/>cam_records.json first · then STEP · flat DXF · drawing · BOM · PMI<br/><i>The CAM record set is the primary artifact and the one thing that<br/>is machine-checkable against the shop's own パターン作図.</i>"]:::s
  P9 --> OUT(["<b>A HUMAN APPROVES IT</b><br/>the only manufacturing authorisation"]):::io

  classDef s fill:#16263a,stroke:#4a7ba7,color:#e3f2fd
  classDef io fill:#0f3d20,stroke:#2e8b57,color:#e8f5e9
```

Said as one sentence per step:

| | step | what we are doing |
|---|---|---|
| 1 | **RENDER** | make the pixels trustworthy — upright, 200 dpi, square |
| 2 | **READ** | find out what is *written* on the sheet, with engines that must agree |
| 3 | **MEASURE** | find out what is *drawn* on the sheet, with an exact fit owning every number |
| 4 | **ASSEMBLE** | gather it into one package covering N parts across M pages, cropping nothing |
| 5 | **INTERPRET** | work out what it *means*, in references rather than coordinates |
| 6 | **REPRESENT** | write it down as engineering, discarding nothing |
| 7 | **BUILD** | make the solid and its flat pattern on a real kernel |
| 8 | **VERIFY** | prove it against every stated dimension and every shop rule |
| 9 | **DELIVER** | hand the shop the CAM records, the STEP, the DXF and the BOM |

The three charts below are the same nine steps at increasing detail: the compact shape, the two mechanisms
that carry the design, and then every box in the implementation.

---

### 12.1 The compact shape

**No decision diamonds.** The shape below is the shape of the code.

```mermaid
flowchart TD
  D([DRAWING · pdf · png · jpg · webp]) --> S1

  subgraph RT["7A RUNTIME ENVELOPE — fingerprint · canary · cache · lease · isolation · determinism"]
    direction TB
    S1["1 RENDER · M pages · upright · SQUARE PIXELS · native_dpi recorded<br/>COLOUR kept before greyscale · every variant incl. learned restoration"]
    S1 --> S2
    S1 --> S3
    S2["2 READ · PaddleOCR + Unlimited-OCR + PDF text layer<br/>regions from ink clusters · 24-TREATMENT GRID, always · consensus COMPUTED"]
    S3["3 MEASURE · every producer always runs — classical AND learned AND freehand<br/>outline · scale · primitives · holes · views · spatial · links<br/>handwriting + strike-through · colour annotations<br/>exact fit owns every number · residual = confidence"]
    S2 --> S4
    S3 --> S4
    S4["4 ASSEMBLE · ONE document-level package · nothing cropped · page notes reach every part<br/>BUNDLE SEGMENTATION: n/m footers · fax headers · geometry seams · templates<br/>N PARTS across M PAGES · page_role · sheet_style"]
    S4 --> S5["5 INTERPRET · Qwen + skills · answers in REFERENCES, never coordinates"]
    S5 --> S6["6 REPRESENT · Engineering IR · open feature_type · nothing discarded<br/>relationships + constraints"]
    S6 --> S7["7 BUILD · constraint solve → feature tree on OCCT<br/>sheet-metal unfold (K-factor) · ISO/JIS standards resolved"]
    S7 --> S8["8 VERIFY · BRepCheck · STEP round-trip · RE-DIMENSION every stated dim<br/>DFM rules · demotes to 'proposed', never deletes"]
    S8 --> S9["9 DELIVER · PRIMARY: cam_records.json — the CAM parametric record set<br/>then per part: STEP · flat DXF · drawing<br/>per document: BOM with quantity · parts.json · PMI"]
  end

  S9 --> REV[operator reviews the result in the cockpit]
  REV --> H([HUMAN APPROVAL · the only manufacturing authorisation])
  REV --> CHK["derived drawing vs the INPUT drawing<br/>— the loop closes here"]
  REV -->|corrects a dimension or a part label| S6
```

**The yellow envelope is not a step** — it is §7A wrapping all nine: a plane fingerprint and a **canary
before and after** every job (a canary disagreement marks the job SUSPECT and excludes it from every
comparison), a content-addressed cache that makes a run **resumable**, a **plane lease** that makes serial
execution structural rather than a habit, per producer/region/page/part **isolation**, and
`temperature=0` + fixed seeds so a rerun is **byte-identical**.

Nine boxes, no diamonds, one direction. The two arrows out of **RENDER** are the only fork, and it is not a
decision — text and geometry are read from the same pixels at the same time, and they meet again at
**ASSEMBLE**.

**The loop closes at `CHK`**, not with a long arrow back to the top: the final artifact is a drawing, and
comparing it against the drawing that came in is the verification that speaks the customer's own language.
**Operator edits re-enter at REPRESENT**, never at the top — re-labelling a part or correcting a dimension
rebuilds from the same evidence with **zero re-reads**.

Two mechanisms are worth their own picture because their internals are where the design actually lives.

**Stage 2 — the consensus ladder (§2c):**

```mermaid
flowchart LR
  R["region<br/>(from ink clusters)"] --> G1["8 PAGE-LEVEL<br/>original · clahe · denoise · deskew<br/>otsu · sauvola · esrgan · swinir"]
  R --> G2["16 REGION-LEVEL<br/>tight/padded · x2 x3 x4 · clahe/otsu/sauvola<br/>morph-close · deskew · +/-2deg · restored · inverted"]
  G1 --> E["BOTH engines<br/>every treatment<br/>24 x 2 = 48 readings"]
  G2 --> E
  E --> P["argmax over an agreement-weighted VOTE<br/>agreement_support = agreed under 17 of 24"]
```

Twenty-four fixed treatments, two engines, **48 readings every time** — no predicate, no cap. Consensus is
the `argmax` of a vote, not a loop exit. Both engines are deterministic, so once the distinct treatments are
exhausted another pass returns the identical answer: **a loop here would spin, not converge.**

**Stage 3 — the producer pool (§6.0):**

```mermaid
flowchart LR
  CL["classical<br/>EDLines · EDCircles · Hough · contours · vector paths"] --> POOL
  LR2["learned<br/>SAM · M-LSD · RT-DETR symbols · layout · restoration"] --> POOL
  AT["attention<br/>one overlay pass → region hints"] --> POOL
  POOL[/"one candidate pool"/] --> FIT["exact fit<br/>Taubin circle · TLS line"] --> SC["residual = confidence<br/>argmax + dedup"]
```

**A model may propose and may direct attention. It may never be the source of a number.**

---

### The complete detailed flowchart

Everything, in one picture. The nine boxes above are this chart with each subgraph collapsed — same nine
stages, same order, no branch between any two of them. Use the compact chart to hold the shape in your head
and this one to check an implementation against.

```mermaid
flowchart TD
  SRC([DRAWING · pdf · png · jpg · webp · existing Factory file])
  SRC --> R1

  subgraph ST1[1 RENDER · pixels, upright and square]
    direction TB
    R1["render the PAGE at uniform 200 dpi · NEVER the embedded image<br/>86% of scans have non-square pixels — rendering resamples them square<br/>so a drilled hole is a CIRCLE, not an ellipse"]
    R1 --> R2["canonical upright · honour /Rotate · only 39% of pages arrive upright<br/>6 files are mixed within themselves · geometry is NOT orientation-aware, so this is settled here"]
    R2 --> R3["page identity: page_id · page_number · w/h_px · dpi<br/>native_dpi_x/y · pixel_aspect_source · page_rotate · upright_applied"]
    R3 --> R4["vector path extraction · ALWAYS runs · empty list for a raster<br/>fires on 12% of pages · 0% of the complex tier"]
    R4 --> R5["preprocess variants, all cached: original · gray · clahe · denoised<br/>adaptive · binary · deskewed · upscaled_3x<br/>+ learned restoration: Real-ESRGAN · SwinIR — ADDITIONAL, never replacements"]
  end

  subgraph ST2[2 READ · two engines must agree]
    direction TB
    T1["OCR-A PaddleOCR /ocr · language=auto · orientations 0,90,270"]
    T2["OCR-B Unlimited-OCR /v1/parse · grounding when available · bbox NEVER fabricated"]
    T3["PDF text layer · exact text + exact boxes · zero recognition<br/>3 files / 14 pages · a third SOURCE, not a third OCR engine"]
    T1 --> T4
    T2 --> T4
    T3 --> T4
    T4["REGION FORMATION · union-find over pairwise-disjoint INK GLYPH CLUSTERS<br/>region identity comes from the ink → NO IoU threshold · pairing is free<br/>a callout neither engine read still forms a region"]
    T4 --> T5["NORMALISE · whitespace · full-width digits · Φ/φ/⌀/Ø → φ · ×/x · JA punctuation<br/>keep original_text + normalized_text + language · NO engineering meaning"]
    T5 --> T6["TREATMENT GRID · 24 fixed treatments, every region, every time<br/>8 page-level: original clahe denoise deskew otsu sauvola esrgan swinir<br/>16 region-level: tight/padded · x2 x3 x4 · binarisations · morph-close · rotations · restored · inverted<br/>24 x 2 engines = 48 READINGS ALWAYS · crops snapped to whole clusters<br/>contact-sheet batching → 48 calls per PAGE, not per region"]
    T6 --> T7["coords.py · page ⇄ crop · the ONE conversion · round-trip tested to 1px"]
    T7 --> T8["agreement 0..1 continuous · agreement_support = agreed under N of 24<br/>settled_by + dissenting recorded · nothing pruned<br/>final_bbox = ink-snapped cluster box in PAGE coords<br/>paddle_bbox + uocr_bbox beside it · unresolved stays unresolved"]
  end
  R5 --> T1
  R5 --> T2
  R5 --> T3

  subgraph ST3[3 MEASURE · exact fits own every number]
    direction TB
    M0["CLASSICAL PRODUCERS · EDLines · EDCircles · FastLineDetector · Hough<br/>contours · vector paths · ink_faces thick-line face · hole symbols · regionprops"]
    M1["LEARNED PRODUCERS · SAM/SAM2 masks · M-LSD segments · RT-DETR JIS symbols<br/>PP-Structure / TATR layout · handwriting + STRIKE-THROUGH classification"]
    M1B["FREEHAND PRODUCERS · stroke-graph outline (closure is a SCORE)<br/>dot/blob holes Hough cannot see · intent simplification · boxed quantity x4<br/>for hand-drawn sheets — KS-452 is entirely freehand"]
    M1C["COLOUR ANNOTATIONS · highlighter = customer_emphasis · red = revision_marking<br/>16% / 8% of pages · NEVER merged into ink · NEVER changes a number"]
    M2["ATTENTION · ONE fixed overlay pass · what is missing / what is spurious<br/>answers COARSE REGIONS ONLY → rerun the SAME deterministic producers there"]
    M0 --> M3
    M1 --> M3
    M1B --> M3
    M2 --> M3
    M3[/"ONE CANDIDATE POOL"/]
    M3 --> M4["EXACT FIT · Taubin sub-pixel circle · total-least-squares line<br/>line-vs-arc by lower residual, not a threshold<br/>RMS residual = confidence · dedup key · model numbers are NEVER stored"]
    M4 --> M5["OUTLINE · vector + heavy ink + contour + regionprops · all four always<br/>Shapely validity · simplify · min_rotated_rect → argmax"]
    M4 --> M6["SCALE px_per_mm · dimension lines + extension lines + arrowheads<br/>+ PRINTED SCALE 尺度 1:3 from the title block · spans cross-checked<br/>no scale → no millimetres, recorded"]
    M4 --> M7["HOLES · circles · slots · obrounds · px ALWAYS · mm only with scale<br/>producers[] records corroboration · restored_only flagged"]
    M4 --> M8["PRIMITIVES · typed lines: outline/dimension/extension/centreline/hatch/leader<br/>components · Fletcher-Kasturi text-graphics split → the glyph clusters"]
    M4 --> M9["VIEWS · projection method 第三角法/第一角法 from symbol + text + prior<br/>view registration by shared axis · DEPTH TRANSFER between views"]
    M4 --> M10["SPATIAL · Shapely predicates + cKDTree + gap clustering + PCA symmetry<br/>same_radius · collinear · rectangular_arrangement — EVIDENCE, never 'hole pattern'"]
    M4 --> M11["LINKS text↔geometry · dimension spans · TRACED leader lines · proximity<br/>ranked CANDIDATES, never decided here"]
  end
  R5 --> M0
  R5 --> M1
  M8 -. glyph clusters .-> T4

  subgraph ST4[4 ASSEMBLE · nothing is ever cropped]
    direction TB
    A0["BUNDLE SEGMENTATION · a multi-page PDF is an RFQ BUNDLE, not a document<br/>16 of 28 multi-page files are heterogeneous · one has 6 page sizes and 7 parts<br/>page_role: cover_sheet / drawing / order_form / photo / email_print"]
    A0 --> A1
    A1["DOCUMENT-LEVEL evidence package · one block per page<br/>every item: id · page_id · location · source · confidence · provenance<br/>missing evidence = empty collection, never a special case"]
    A1 --> A2["PAGE NOTES are sheet-scoped · 穴は13φ · t3.2 · material row<br/>they reach EVERY part on that page — this is why nothing is cropped"]
    A2 --> A3["PARTS · N across M pages · N>=1, M>=1 · no 'is this multi-part?' anywhere<br/>union-find on what the DRAWING DRAWS: labels ①② · ink connectivity<br/>view registration · SHEET 1 OF 3 · GAUGE BLOCKS a union extents would make<br/>default SEPARATE · quantity x4 / 2枚 is a part property"]
    A3 --> A4["a part is a LABELLING over evidence ids · re-labelling costs ZERO re-reads<br/>union_evidence names what justified every merge"]
  end
  T8 --> A0
  M5 --> A1
  M6 --> A1
  M7 --> A1
  M9 --> A1
  M10 --> A1
  M11 --> A1
  M1C --> A1

  subgraph ST5[5 INTERPRET · references, never coordinates]
    direction TB
    Q1["Qwen + SKILLS · page image + consensus OCR + geometry + holes + scale + spatial + links"]
    Q1 --> Q2["skills: dimensions · holes · hole_patterns · slots · chamfers · fillets<br/>counterbores · countersinks · threads · tolerances · views · relationships<br/>manufacturing · welding · reference_dimensions · handwriting · title_block<br/>handedness 勝手違い · ordinate · flat_pattern 展開 · parametric_template<br/>japanese_engineering — NO gd_t / surface_finish: zero in 151 drawings"]
    Q2 --> Q3["answers in IDS: geometry_refs + linked_ocr · schema has NO coordinate field<br/>unresolvable id is dropped at the boundary"]
  end
  A4 --> Q1

  subgraph ST6[6 REPRESENT · nothing is discarded]
    direction TB
    I1["Engineering IR · reuse kernel ir.py · SemanticFeature open feature_type<br/>SemanticDimension open dim_type + tolerance · extra=allow"]
    I1 --> I2["status proposed / verified / modified / rejected / added<br/>a feature outside REALIZED_FEATURE_TYPES survives as DATA"]
    I2 --> I3["RELATIONSHIPS + CONSTRAINTS from spatial evidence + Qwen proposals<br/>concentric · tangent · parallel · symmetric · equal · aligned · pattern"]
    I3 --> I4["parenthesised (46) marked REFERENCE — must never reach the solver as driving<br/>struck-through printed values marked, never driving<br/>handwritten corrections surfaced as corrections"]
  end
  Q3 --> I1

  subgraph ST7[7 BUILD · a real B-rep kernel]
    direction TB
    B1["CONSTRAINT SOLVE · 2D GCS on scipy least_squares · ink positions = initial guess<br/>reports solve_residual_mm · max_point_move_mm · DOF_REMAINING"]
    B1 --> B2["FEATURE TREE on OCCT · CadQuery AND build123d, both always · corroborated<br/>ordered ops · add/cut"]
    B2 --> B3["SHEET METAL · K-factor table by material and R/T<br/>BA = pi/180 · A · (R + K·T) · BD = 2·OSSB − BA<br/>UNFOLD to the flat blank the laser cuts"]
    B3 --> B4["STANDARDS · ISO 286 fits φ12H7 → 12 +0.018/0 · ISO 2768 / JIS B 0405 general<br/>ISO 261/965 threads M8 → pitch 1.25, tap drill 6.75 · JIS キリ/リーマ<br/>ISO 1101 GD&T · ISO 1302 surface finish"]
  end
  I4 --> B1

  subgraph ST8[8 VERIFY · prove it, do not gate on it]
    direction TB
    V1["verify.py · topology · dimension consistency · hole count vs callouts<br/>off-outline geometry · unrealized features · IR validity<br/>DEMOTES to 'proposed' — never deletes evidence"]
    V1 --> V2["BRepCheck_Analyzer · closed · manifold · no self-intersection"]
    V2 --> V3["STEP ROUND-TRIP · export, re-import, compare volume · bbox · face/edge count<br/>this is what catches EMITTER bugs"]
    V3 --> V4["RE-DIMENSION · measure the solid for EVERY stated dimension<br/>within the tolerance the standards resolved — the strongest check, and it NAMES the failure"]
    V4 --> V5["mass properties · §6 silhouette re-projection · unfold↔refold agreement"]
    V5 --> V6["DFM · min hole >= T · hole to edge >= 2T · hole to bend >= 2.5T+R<br/>flange >= 4T+R · min bend radius >= T · bend relief<br/>named violations with feature ids, not a score"]
    V6 --> V7["ALL REPAIR OPERATORS applied · each candidate verified and scored<br/>argmax over original + every repair · body count is a TERM, not a veto"]
  end
  B4 --> V1

  subgraph ST9[9 DELIVER · always emitted]
    direction TB
    D0["PRIMARY · cam_records.json · {primitive, XL/YL/dia, angle, count, pitch, offsetX/Y}<br/>the shop CAM パターン作図 record set — the ONE machine-checkable ground truth<br/>derivable from stages 1-6 alone"]
    D1["PER PART (secondary) · parts/id/model.step AP242 · flat.dxf with bend lines on a BEND layer<br/>drawing.pdf · model.stl + preview.png"]
    D2["PER DOCUMENT · bom.json one row per part WITH QUANTITY<br/>parts.json with union_evidence · document.step = the NEST, not an assembly<br/>pmi.json for tolerances AP242 could not carry"]
    D3["verify_report · dfm findings · clarify items with BOTH readings<br/>readiness draft / review_required / quote_ready — a DERIVED LABEL"]
  end
  V7 --> D0
  V7 --> D1
  V7 --> D2
  V7 --> D3

  D0 --> REV[operator reviews the result in the cockpit]
  D1 --> REV
  D2 --> REV
  D3 --> REV
  REV --> HUM([HUMAN APPROVAL · the only manufacturing authorisation])
  REV --> CHK["derived drawing vs the INPUT drawing · the loop closes here"]
  REV -->|corrects a dimension or a part label| I1
```

**How to read it.** Top to bottom, 1 → 9. Every box runs on every drawing. The only forks are **RENDER →
READ and MEASURE** (the same pixels read two ways, rejoining at ASSEMBLE) and **MEASURE's producer pool**
(many proposers, one refiner). Neither is a decision.

Three edges are worth tracing because they carry the design:

- **`M8 ⇢ T4`** — the glyph clusters found while measuring are what define READ's regions. Text and geometry
  are not two pipelines; the ink partitions both.
- **`M4` is the only path to a number.** Every producer, classical or learned or attention-directed, passes
  through the exact fit. Nothing reaches `A1` without a residual.
- **`REV → I1`** — operator corrections re-enter at REPRESENT, never at the top. The evidence is already
  extracted and is not re-read.

**Nine verbs, in one sentence:**

> **RENDER** the pages upright and square · **READ** them with two engines that must agree ·
> **MEASURE** the ink with every producer there is, letting an exact fit own every number ·
> **ASSEMBLE** one evidence package covering N parts across M pages, cropping nothing ·
> **INTERPRET** it with Qwen through engineering skills, in references not coordinates ·
> **REPRESENT** it in an open IR where nothing is discarded ·
> **BUILD** the constrained solid and its flat pattern on a real B-rep kernel ·
> **VERIFY** it against every stated dimension and every manufacturing rule ·
> **DELIVER** the CAM parametric record set the shop actually consumes — then STEP, flat DXF, a derived
> drawing and a BOM, per part — for a human to approve.

That is the whole pipeline. If a future change cannot be described as one of those nine verbs, it does not
belong in the pipeline.
