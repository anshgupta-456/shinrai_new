# FACTORY CAD — the Linear-8 pipeline: eight total functions, zero conditions

> # ⛔ SUPERSEDED — DO NOT BUILD TO THIS DOCUMENT
>
> **The spec of record is [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md).**
> Superseded 2026-09-16, the same day, by a second and much longer founder brief. This file is kept for
> its reasoning, **not** as a plan. Everything after that brief — the measured dataset findings, the
> reconciliation with `DATASET_REPORT.md`, and the corrected target — went into the spec of record and
> **is not in here.**
>
> **What this document is missing, and why it matters:**
>
> | Missing here | Consequence of building to this file |
> |---|---|
> | **`cam_records.json` as the primary target** (spec §9.0.3 R1) | you aim at STEP/B-rep, which the corpus's own ground-truth pair shows is the **wrong output** |
> | Dataset reality check + report reconciliation (§9.0, §9.0.3) | you miss 86 % non-square pixels, 61 % non-upright pages, 16 % highlighter |
> | Bundles · freehand sheets · colour · handedness 勝手違い · ordinate dimensioning · parametric templates | you mis-read a large share of the real corpus |
> | §7A runtime spine — determinism · canary · cache · lease | you cannot tell a code regression from a plane change |
>
> **Stage numbers here do not match the spec of record.** The `LINEAR8-STAGE*` documents and the
> `projects/shinrai/factory/linear8/` code use **this file's** numbering, which is why the mapping matters:
>
> | Here (Linear-8, 8 stages) | Spec of record (9 stages) |
> |---|---|
> | 1 Raster | 1 RENDER |
> | 2 Dual read | 2 READ — *dual OCR **plus** region formation, the 24-treatment grid and consensus* |
> | 3 Arbitrate | — folded into READ |
> | 4 Ink | 3 MEASURE |
> | 5 Bind | 4 ASSEMBLE + 5 INTERPRET |
> | 6 Look | 5 INTERPRET |
> | 7 Assemble | 6 REPRESENT |
> | 8 Finish | 7 BUILD · 8 VERIFY · 9 DELIVER |
>
> **What is still worth reading here.** §5's agreement ladder is a *different* mechanism from the spec of
> record's: it shrinks a crop toward the two engines' intersection, snapped to ink components, and proves
> termination on the pixel grid. The spec of record replaced it with a **fixed 24-treatment grid**, because
> both engines are deterministic and re-reading the same pixels spins rather than converges. This is a road
> not taken, kept deliberately — not an earlier draft of the one that was.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Status: **SUPERSEDED — historical design record.**

Founder directive, 2026-09-16, in three amendments, each one tightening the last:

1. *A complete new pipeline for the CAD part; 7–8 steps; no conditional checks; PaddleOCR and
   Unlimited-OCR run together; where their dimensions disagree, focus on that bounding box and loop —
   shrinking it according to the two reads — until they agree; the VLM comes after the dimensions are
   settled; it must run all 69 PDFs.*
2. *In the ink/outline part, OpenCV would be more use than OCR. Cost is not a constraint.*
3. **"I told you: no conditions. It should be a complete no-condition pipeline."**

Draft 2 still contained two loop predicates, an IoU threshold, a value tolerance and a callout filter, and
argued they were acceptable. They are conditions. **This draft has none.** §1 defines exactly what that
claim means and §5 proves the loop still terminates without one.

Contrast: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) (18 steps, five branch points).
Components reused: [`CAD-ARCHITECTURE-PLAN-2026-09-05.md`](CAD-ARCHITECTURE-PLAN-2026-09-05.md) §3–§9.
Defects answered: **K-034**, **K-035**, **K-036**, **K-037**.

---

## 0. BLUF

**Every stage is a total function. Nothing is tested. Everything is computed, scored and selected by
reduction.** There is no `if` that decides whether work happens, no threshold that admits or rejects a
candidate, no cap, no budget, no fallback, no early exit, no second code path, and no loop predicate.

Four ideas make that possible rather than merely aspirational.

**One — absence is an empty set, not a branch.** A down engine returns zero reads. A blank page yields zero
regions. A model that fails contributes zero candidates. Downstream code iterates over what exists;
iterating an empty collection is not a decision. This is what replaces every `if X is None` in the current
pipeline.

**Two — selection is `argmax` over candidates, never a gate.** Three outline lanes do not race and no lane
"wins if present" — all three always run, all three always produce scored candidates, and one reduction
picks. A disputed dimension does not get rejected by a check; it scores low and loses. `argmax` is a
reduction over a set, like `sum`, not a branch in the pipeline's shape.

**Three — the loop is an unrolled ladder, not a `while`.** The founder asked for "loop until they agree".
A `while agree(...)` is a predicate. Instead, every dimension candidate descends a **fixed three-rung
refinement ladder**, identically, whether it agreed at the top or not. §5.4 proves this is *exactly
equivalent* to running to the fixpoint — because the rungs are ink clusters and the snap operation is
idempotent, so any rung past the glyph run is provably a no-op. The semantics the founder asked for are
preserved; the test is deleted.

**Four — the three-way trust law, with no overlap.**

> **OpenCV owns every edge, every span and every rectangle, in pixels.
> OCR owns every scalar.
> The model owns every label.
> Nothing owns two of the three.**

Stage 4 is **100 % OpenCV with no OCR input at all**. Pixels meet millimetres in exactly one place, stage 5.
And CV is what makes the loop terminate: the crop rectangle is not an OCR box, it is the bounding box of
the **ink clusters** those boxes touch (§5.4).

**Honest bounds.** Conditions are removable; *judgement* is not. It does not vanish — it is **concentrated**
into one scoring function whose weights are declared in one place and recorded on every job (§1.3). That is
a real improvement over judgement scattered across eleven thresholds, and it is not the same as having none.
Separately, two prerequisites do not exist (§6), and agreement is corroboration, not truth (§5.7).

---

## 1. "No conditions" — the exact claim

### 1.1 Vocabulary

| Allowed | Why it is not a condition |
|---|---|
| **Total function** — same shape of output for every input | no input takes a different path |
| **Reduction** (`argmax`, `max`, `sum`, `count`) over a candidate set | an aggregation over a collection, not a fork in the program |
| **Iteration** over a collection, including an empty one | zero iterations is not a decision |
| **Unrolled fixed ladder** — exactly K rungs, every time | straight-line code; K copies of the same three lines would be identical |
| **Map / table lookup** with a total domain | every key has a value; there is no "not found" path |
| **Continuous score** in [0, 1] | no cut point |

| Forbidden | Where it was |
|---|---|
| `if` that decides whether a stage or lane runs | doc lane skip · rescue-if-empty · keep-A |
| Threshold that admits or rejects | `IoU ≥ 0.30` · `value tol 0.005` · `looks_like_a_callout` · `DRAWING_SCORE_MIN` |
| Loop predicate | `while not agree` · `while region changed` |
| Cap, budget, limit | `MAX_DISPUTES` · `MAX_ROUNDS` · `BUDGET_S` · `PIXELRAG_COMPLEX_MAX_PAGES` |
| Fallback chain | outline first-hit-wins · qwen-then-uocr · text-family-if-VLM-null |
| Early exit | `_service_unavailable_stub` · join returning before repair |
| Second code path for a shape of input | multi-part child recursion · vector-vs-raster |
| Veto / gate on a computed result | `repair_verifies_better` · "if load-bearing, clarify, else drop" |

### 1.2 What each removed condition became

| Was | Is now |
|---|---|
| `while not agree(A,B)` | **three fixed rungs, always** — §5.4, with equivalence proved |
| `while region changed` | same — the ladder's depth is the ink-cluster hierarchy's depth |
| `if iou >= 0.30: pair` | **bipartite assignment** over the full cost matrix; IoU survives as a continuous weight — §5.3 |
| `if abs(a-b) <= tol: agree` | **continuous agreement score** in [0,1] — §5.3 |
| `if looks_like_a_callout(t)` | **nothing is filtered.** Every text region descends the ladder. `parse_ocr_dimensions` returns an empty list for prose — an absence, not a rejection — §5.2 |
| `if disputed: don't use it` | **weight ≈ 0**, so it loses every `argmax` — §2.3 |
| `if boundary cuts ink: refuse round` | **impossible** — the rung *is* a cluster bbox — §5.6 |
| `if token count changed: refuse` | **impossible** — clusters are the tokens |
| kind-dispute: *grow once, then shrink* | **gone** — the φ glyph is in the same cluster |
| `if repair_verifies_better: keep` | **every repair operator always runs**; `argmax` over {original, repaired₁ … repairedₙ} — stage 8 |
| "a repair may not cost a body" (veto) | **a term in the score**, not a veto |
| `if VLM null: use text family` | the VLM contributes no candidate; `argmax` over what exists |
| `if engine down: fall back` | zero reads; `engines_answered` is a field |
| `if page unrenderable: skip` | zero pages contributed; iteration handles it |

### 1.3 The honest part: judgement is concentrated, not eliminated

Eleven scattered thresholds became **one scoring function**, `score(candidate) → [0,1]`, whose weights are:

```
w_agreement · w_evidence_source · w_iou · w_plausibility · w_body_count · w_span_binding
```

Those weights are judgement. They are tunable and they can be wrong. What has changed is that they live in
**one declared place**, are **recorded on every job**, and — crucially — **cannot skip work**. A wrong
weight produces a worse ranking, never an unexplored path. That distinction is the whole point: a wrong
threshold in the current pipeline means a lane never ran and nobody can tell; a wrong weight here means a
candidate that was computed, scored and recorded lost to another one, and the ledger shows both.

Claiming the weights are not judgement would be dishonest. Claiming they are conditions would also be
wrong. They are the parameters of a total function.

### 1.4 Cost

Not a constraint, by directive. §8.2 still *measures* it — a number we do not have is a number we cannot
reason about — but no measurement ever gates work. §8.2 states the worst case plainly so nobody is
surprised by it.

---

## 2. Where CV ends and OCR begins

### 2.1 What OpenCV owns

| CV owns | How | Why nothing else can |
|---|---|---|
| **Outline polygon** | the closed face **thick** ink encloses (`ink_faces`) — JIS line *weight* as the filter | a model's own bbox scored **IoU ≈ 0** against known positions on this stack |
| **Closure** — hole vs notch | contour topology: is the loop closed? | a topological fact. A model guesses; pixels state |
| **Line type** — outline / dimension / extension / centreline / hatch | stroke width + dash periodicity | JIS *types* its lines: a free typed channel, today used only to find the outline |
| **Dimension-line spans** | arrowhead pairs, extension lines back to what they measure | ±1 px, which at 200 dpi is **±0.127 mm**. No reader is that precise |
| **Which feature a number labels** | the extension lines terminate **on** the feature | a drawn *link*. Position heuristics approximate it; the ink states it |
| **Hole and slot positions** | circular and obround voids inside the face, at the established scale | |
| **Hole axes, symmetry** | centre-line chains | the draughtsman drew the axis |
| **View frames, part boxes** | hatch regions, contour clustering | |
| **Ink clusters** | union-find over components with touching bboxes, iterated to pairwise-disjoint | **the rungs of the ladder — §5.4** |

### 2.2 What OpenCV can never own

| Not CV | Why |
|---|---|
| **The magnitude of any number** | pixels have no unit. `px_per_mm` needs at least one printed number bound to one measured span. There is no CV-only route to absolute size — "to scale" is a claim made in text |
| **Material and gauge** | `SPHC 3.2t` is a string |
| **Process words** | `曲げ`, `キリ`, `リーマ`, `長穴` |
| **Standing notes** | `穴は13φ`, written once for the whole sheet |
| **Identity** | *shaft or disk* — a shaft LOOKS like a shaft; that is the model's job |

### 2.3 Stage 4 takes no OCR input

Draft 1 put `dimension_binding` inside the ink stage. That was wrong: it reads **OCR region bboxes** to
decide which number sits in the width band — an OCR heuristic wearing an ink lane's name.

- **Stage 4 receives rasters and vector segments. No text, no OCR regions, no ledger.** Output is pure
  geometry in **pixels**.
- **Stage 5 is the only place a pixel meets a millimetre.**

Extent candidates are all always produced and scored continuously — **no ranks, no buckets, no cut points**:

| Candidate | Weight contribution |
|---|---|
| **`ink_span`** — a number on a CV-measured dimension line whose extension lines touch both outline edges | highest `w_span_binding`; the drawing states the link |
| `ocr_positioned` — a number in the dimension band | `w_evidence_source` mid |
| `cv_measured` — the outline's pixels at a scale established elsewhere | lower |
| largest-linear | lowest — this produced the 991 × 911 plate |

…each multiplied by its `agreement` score (§5.3). A disputed number's agreement score is near zero, so its
product is near zero and it loses every `argmax`. **That is how "a disputed number never becomes geometry"
is expressed without a test.**

---

## 3. The eight stages

> ⛔ **Superseded.** The spec of record has **nine** stages and a different decomposition — Arbitrate is
> folded into READ, and Finish is split into BUILD / VERIFY / DELIVER. Mapping table in the banner at the
> top of this file. **Do not implement from this table.**


| # | Stage | Input | Output | Models |
|---|---|---|---|---|
| 1 | **Raster** | source | page PNGs @200 dpi, vector segments, manifest | none |
| 2 | **Dual read** | page PNGs | two `Read` sets, boxes in page pixels | Paddle + Unlimited-OCR |
| 3 | **Arbitrate** | two `Read` sets **+ ink clusters** | the **Dimension Ledger** | both OCRs, on crops |
| 4 | **Ink** — *no OCR input* | page PNGs + vector | pure pixel geometry **+ ink clusters** | **none — OpenCV** |
| 5 | **Bind** | ledger + ink geometry | mm geometry, all scored | none |
| 6 | **Look ×2** | page PNG **and** the same page with text masked out, both + settled numbers | two `{kind, shape, parts_drawn, topology}` answers, corroborated — no numbers, no boxes | Qwen3.5-9B `:8009` |
| 7 | **Assemble** | 5 + 6 | SketchIR, N bodies in one IR | none |
| 8 | **Finish** | SketchIR | all repairs scored, best emitted, ledger row | 26B QA (advisory) |

**Stage 4 runs concurrently with stage 2** — it needs no OCR, and stage 3 needs its clusters. The numbering
is data dependency, not wall clock.

---

### Stage 1 — Raster

Render to `page_01.png … page_NN.png` at 200 dpi (the value the ink constants are calibrated against:
`ink_faces.DEFAULT_DPI`, `hole_symbols.DEFAULT_DPI`, `ink_loops.DEFAULT_DPI`). A single image is a one-page
set. **Every** source is rastered; vector segment extraction also runs on every source and returns an empty
list for a raster — an absence, not a branch. Manifest: `(index, path, width_px, height_px, dpi,
vector_segments, rendered)`. An unrenderable page contributes zero pages to the collection.

---

### Stage 2 — Dual read

**Why two.** One engine cannot tell you it is wrong. PaddleOCR-japan does not *read* Latin, it
**transliterates** it, at high confidence — measured on the live engine 2026-09-15, `3.2t` returns as
`3.2ł`, and the `t` of a gauge callout is the extrude height. Unlimited-OCR is generative and can smooth a
number into a plausible neighbour. Neither failure is visible from inside the engine that made it. It is
visible from outside, as **disagreement** — the only cheap signal of OCR error this stack has ever had.

| Engine | Call | Returns |
|---|---|---|
| PaddleOCR-jpn | `POST /ocr`, page PNG, `language=auto`, `orientations=0,90,270` | `{text, bbox, confidence, polygon}` in the input image's pixel space |
| Unlimited-OCR 3B | `POST /v1/parse?grounding=true`, page PNG | `{text, bbox, label, page}` — Stage 0 parser + overlay; live sidecar is §6.2 / 0b |

Both, concurrently, every page, always. Nothing merged, nothing discarded, **each engine's text retained
separately and labelled** — the other half of **K-034**, where the doc-lane markdown is today *concatenated*
into chunk 0 with the garbled OCR and every number-miner reads both with no way to tell them apart.

An engine that errors or is absent returns an empty set. `engines_answered` is a field.

---

### Stage 3 — Arbitrate

§5. Output: the **Dimension Ledger**, the only numeric authority for stages 5, 7 and 8.

---

### Stage 4 — Ink · pure OpenCV, no OCR

All lanes always run; all produce candidates:

1. **Connected components**, then **ink clusters** — union-find over components whose dilated bboxes touch,
   iterated at precompute time until cluster bboxes are **pairwise disjoint**. This is what makes §5.4's
   snap idempotent, and it is the single most load-bearing object in the design. Clusters are typed
   `glyph_run | line | face | void`, and **the `glyph_run` clusters are also the text mask** stage 6's
   second look paints out — the same object, computed once, used twice.
2. **Line extraction + typing** → `outline | dimension | extension | centreline | hatch | leader`.
3. **Faces** — closed thick-ink loops → outline candidates. (Otsu-after-blur once kept 1-px dimension lines
   as "thick"; the filter is line *weight*.)
4. **Vector segments** — a candidate into the same scorer, empty for rasters.
5. **Contours** — a third candidate, always computed.
6. **Measured spans** — arrowhead pairs and extension lines, recording **what each end touches**.
7. **Voids** — circular and obround loops inside the face, plus drawn hole symbols.
8. **Centrelines and symmetry axes.**
9. **View frames and part boxes.**

All in **pixels**. No millimetre is produced here, because none can be. The outline polygon is written as the
§6 silhouette sidecar. Zero outline candidates is an empty set.

---

### Stage 5 — Bind · the one place pixels meet millimetres

`px_per_mm` from stage 4's measured spans × stage 3's scalars. Then extents per body, thickness, hole centres
(pattern-solved and ink-placed candidates both always computed and both scored), slots, bend spec, family
candidate from text.

Every value carries `source`, its continuous `score`, and its `agreement`. Gauge discipline retained: `SPHC
3.2t` is thickness; an outline's `Height: 340` is not. That was the cube bug.

---

### Stage 6 — Look · two looks at the same page, corroborated

Both looks are asked the **same four fields**, with **no numeric and no coordinate field**:

```
{ kind:        drawing | form | document | photo,
  shape:       flat_plate | bent_sheet | l_bracket | disk | shaft | box_or_tray | other,
  parts_drawn: 1 | 2 | 3 | 4 | many,
  topology:    [ { entity: outline|bore|slot|bend|boss, of: <entity id>, op: add|cut } ] }
```

What differs is **what each one sees**:

| | Sees | Also told |
|---|---|---|
| **Look A — annotated** | the full page PNG | the settled ledger as a fact list (`overall 308 × 170 · t 3.2 · bore φ13 · 12 holes stated`) |
| **Look B — ink-only** | the page with **every `glyph_run` cluster painted out** — no numbers, no notes, no title block, no callouts, just drawn geometry | the same fact list |

The mask is **free**: stage 4 already computed the glyph-run clusters as the ladder's rungs (§5.4). Painting
them out is one fill per cluster over a copy of the raster. No new CV, no new pass.

**Why two rather than one masked look.** Masking alone would be a mistake, and it is worth recording why,
because the idea is a good one that fails on this document class for a specific reason: **on a Japanese
engineering drawing the annotation IS geometric evidence, not clutter.**

- `曲げ` is a **word**. On `452-260702-100-KS-452` pages 2 and 3, `Z曲げ` and `L曲げ` are the *only* statement
  that those parts are formed. Blind the model to text and it answers `flat_plate` for a bent part — the
  wrong **kind** of solid, which is the exact failure stage 6 exists to prevent.
- `穴は13φ` is a standing note that says what the circles *are*.
- A leader line plus `4-φ9` is what makes four circles a **hole pattern** rather than four unrelated circles.
  `topology` is partly *told*, not only drawn.
- And since §5.2 filters nothing, "what OCR read" is **all** text — material, part numbers, bend words, the
  title block. Masking it removes the drawing's entire semantic layer.

So neither image is privileged and neither is discarded. **They corroborate each other exactly as the two
OCR engines do** — same doctrine, same continuous score, same reduction:

```
look_agreement = kind_term × shape_term × parts_term × topology_jaccard      # continuous, [0,1]
settled_look   = argmax over { A, B } of  look_agreement × w_evidence_source
```

Cost is not a constraint (§1.4), so running both is simply what we do; there is no condition selecting one.

**What the disagreement buys, and it is the real prize.** A `shape` that both looks agree on with the text
stripped away is grounded in *drawn geometry*. A `shape` only Look A produces is grounded in *a word*. Those
are different kinds of evidence and until now the pipeline could not tell them apart. Concretely:

| A says | B says | Means |
|---|---|---|
| `bent_sheet` | `bent_sheet` | the fold is drawn — strong |
| `bent_sheet` | `flat_plate` | the evidence is the **word** `曲げ`, not the picture. Correct, and now *known* to rest on one OCR token — so it inherits that token's agreement score |
| `flat_plate` | `bent_sheet` | the drawing shows a fold nobody wrote down. Worth an operator's eye |
| disagree on `parts_drawn` | | the ①② markers and the drawn parts do not match — the **K-036** question, with a second opinion |

**It is also the honest test of whether the model is reading the drawing at all.** If Look B collapses across
the corpus — no shape, no topology, nothing without the text — then the model was never doing geometry, it
was doing OCR with extra steps, and stage 6's real contribution is one enum it could have got from a
classifier. That is worth knowing, and nothing in the current pipeline can find it out. §8.4 measures it.

**A risk stated, not assumed away:** a raster with hundreds of white rectangles punched into it is not a
document Qwen was trained on. Look B may degrade for reasons that have nothing to do with the drawing. That
is why it is a **second** look and never a replacement, and why `look_b_null_rate` is a ledger column.

The `page_extents` discipline still holds throughout: *ask for two numbers and you get two numbers; ask for
four labels and you get four labels.* Both calls are schema-enforced by `response_format: json_schema`, and
the existing small-question guard (`test_it_asks_for_one_word_not_a_drawing` — *scalars only, small enums, no
coordinate-shaped names, ≤ 5 fields*) extends to both unchanged.

**Neither look is asked for geometry in millimetres or pixels.** The temptation on a clean ink-only image is
to ask it to trace the outline. It is refused for the reason the whole design rests on: a VLM's own bbox
scored **IoU ≈ 0** against known positions on this stack. A cleaner image does not make a model a measuring
instrument. CV owns position on both images.

**Three calls became two, and both now measure something.** `page_triage`'s question is absorbed.
`page_extents`' is answered by the ledger, corroborated by two engines rather than read by one model.
PixelRAG's markdown fusion existed to recover text Paddle missed — that is the second OCR engine's job now.
**K-035 closes**, and the call that remains is duplicated on purpose, to buy a corroboration signal that did
not previously exist.

A null answer from either look contributes no candidate. Absence, not fallback.

---

### Stage 7 — Assemble

Topology from 6 supplies the *kind* of each entity and op; the ledger supplies every millimetre. Then
pattern expansion, the deterministic feature cap (duplicates · off-outline · overrun vs `n-φ`), hole
normalisation, per-profile thickness, self-consistency.

**The multi-part fork is gone.** Several parts become **N bodies in one IR**, `keep_all_bodies`. No child
pipeline, no `combine_page_irs`, no join, no separate verify-the-join, no separate repair-the-join. That
deletes the path that produced three of the four defects recorded 2026-09-15 (*child never repaired · join
never verified · join never repaired*), and *a repair may not cost a body* stops being a veto and becomes
`w_body_count` in the scorer. Part count is data: stage 4's boxes and stage 6's `parts_drawn` both recorded
(**K-036**).

---

### Stage 8 — Finish · one exit, all repairs scored

Deterministic verify produces a **report**, which is data — every check is arithmetic emitting a code, not a
gate. Then, with no condition anywhere:

> **Every repair operator is applied to the IR, always.** `arc_to_chord`, `dimension_match`,
> `perimeter_holes`, `bend_l_profile`, `hole_count`, and the rest each produce a candidate IR. Each candidate
> is verified and scored. `argmax` over `{original, repaired₁ … repairedₙ}` picks what ships.

This replaces `repair_verifies_better` — a veto that once approved deleting a body because the score went up
— with a score in which body count is a term. It also means **every** operator is reachable from **every**
job, which is the direct answer to *nine recorded instances of an operator that is registered and cannot be
reached*: there is no longer any route by which an operator is not offered.

Then emit `model.scad`, `build.py` → `model.step`, `profile.dxf`, `ir.json`, `model.stl`, `preview.png`; 26B
QA advisory; ledger row (§7.2). Every dimension whose agreement score is low emits a bilingual clarify entry
carrying **both** readings and the rectangle. Whether it blocks quoting is the existing `clarify_policy`
**table** — a total map, not a branch.

---

## 4. Data contracts

```
PageRaster    { index, path, width_px, height_px, dpi, vector_segments[], rendered }
Read          { engine, page, bbox_px, text, confidence|null }
InkCluster    { id, page, bbox_px, component_count, stroke_px,
                kind: glyph_run|line|face|void }   # pairwise disjoint bboxes; glyph_run = the text mask
LookAnswer    { look: "A"|"B", kind, shape, parts_drawn, topology[],
                look_agreement: 0.0–1.0 }          # A sees the page; B sees it with glyph_runs painted out
MeasuredSpan  { id, page, p0_px, p1_px, axis, touches[], arrowheads }
LedgerEntry   { id, page, kind, value, unit, bbox_px,
                agreement: 0.0–1.0,          # continuous, never a boolean
                rung,                        # which of the 3 produced the settled value
                readings[ {engine, text, value, bbox_px, rung} ],   # ALL of them, never pruned
                iou, score, source, flags[] }
```

`readings[]` holds `2 engines × 4 rungs = 8` rows per dimension, always the same count. There is no budget
to prune it for, and a uniform row count is what makes the table comparable across jobs.

---

## 5. The agreement ladder (stage 3)

> ⛔ **Superseded — and this is the section most likely to be built by mistake.**
> The spec of record replaced this mechanism entirely (§2c there): **24 fixed image treatments, run on every
> region every time**, because both engines are deterministic — re-reading the same pixels returns the
> identical answer, so a shrinking ladder **spins rather than converges**. Region identity there comes from
> **ink clusters**, not from an IoU threshold, so there is no pairing step to build.
>
> Kept because the reasoning is sound and the termination proof is real. It is **a road not taken**, not a
> draft of the road that was.


### 5.1 One coordinate space

Both engines' boxes are in the page raster's pixels: stage 1 guarantees the same file, Paddle's `imageprep`
rescales its internal resize back to the caller's space, `orientation.py` un-rotates a rotated pass.
Unlimited-OCR's grounded boxes almost certainly arrive normalised over its `IMAGE_SIZE=1024` resize —
**must be measured, not assumed** (§6.1). This stack has been bitten once: `imageprep`'s own docstring
records that an upscale without a rescale back *"silently corrupts the bbox TRUST spine"*.

### 5.2 Nothing is filtered

Draft 2 gated arbitration behind `looks_like_a_callout`. Deleted. **Every text region from both engines
descends the ladder**, prose included. `parse_ocr_dimensions` returns an empty list for a company name — an
absence, not a rejection — so non-dimensions simply contribute nothing to the ledger while still being
re-read at full resolution. Cost is not a constraint, and the side effect is useful: the title block gets
corroborated for free.

### 5.3 Pair by assignment; agree by score

**No threshold, and no boolean.**

**Pairing** is a full bipartite **assignment** over the cost matrix `1 − IoU(a, b)` between engine-A and
engine-B candidates on a page. Every candidate receives its best available partner; surplus candidates on
either side are recorded with `iou: 0` — which is what "lone" now means, a number, not a category. IoU
survives as a continuous weight into the score.

**Agreement** is continuous:

```
agreement = w_v · value_term  ×  w_k · kind_term  ×  w_p · position_term

value_term    = 1 − |a−b| / max(a,b)        # 1.0 identical, → 0 far apart
kind_term     = 1.0 same kind, else 0.15    # a table lookup over the kind pair, total domain
position_term = IoU
```

A `linear 13` against a `diameter 13` scores low through `kind_term` — which matters, because that pair
decides whether 13 mm is a length or a bore. A number only one engine ever read has `position_term = 0`, so
its agreement is 0 and it survives only on `w_evidence_source` — printed, uncorroborated, and scored as
such. **No cut point decides any of this.**

### 5.4 The ladder — fixed depth, no predicate, provably equal to the fixpoint

**The rung is a CV object.** Define, over stage 4's **pairwise-disjoint ink clusters**:

> **snap(R)** = the bounding box of every ink cluster whose bbox meets R.

Because cluster bboxes are pairwise disjoint by construction, `snap` is **idempotent**: `snap(snap(R)) =
snap(R)`. (Were clusters merely components, the bbox of several could touch a component that the original
did not, and a second application could grow. Making cluster bboxes disjoint at precompute time is exactly
what buys idempotence — which is why §2.1's union-find is load-bearing rather than cosmetic.)

**The ladder, run identically for every candidate pair, agreeing or not:**

```
R₀ = snap( union(box_A, box_B) )

rung 1:   crop ← upscale( page[R₀], 3× ) ;  A₁,B₁ ← paddle(crop) ‖ uocr(crop) ;  R₁ = snap( A₁ ∩ B₁ )
rung 2:   crop ← upscale( page[R₁], 3× ) ;  A₂,B₂ ← paddle(crop) ‖ uocr(crop) ;  R₂ = snap( A₂ ∩ B₂ )
rung 3:   crop ← upscale( page[R₂], 3× ) ;  A₃,B₃ ← paddle(crop) ‖ uocr(crop)

settled = argmax over { (A₀,B₀), (A₁,B₁), (A₂,B₂), (A₃,B₃) } of agreement(·)
```

Straight-line code. Three rungs, always, for everything. No `while`, no counter compared against a limit, no
"did they agree yet". The founder's *"loop until they agree"* is realised by **`argmax` over the whole
ladder**: the rung with the best agreement wins, which is precisely what stopping-on-agreement would have
selected.

**Why three rungs is the ladder's depth and not a cap.** A cap trades cost for quality: raise it, get more.
This does not, and the reason is idempotence. `R₀` is already snapped, so no cluster straddles its edge;
therefore `Rₙ₊₁ ⊆ Rₙ` for all n, and the descent runs through *subsets of clusters*. A dimension callout is
one to three clusters (`4`, `-φ`, `9`, or one run). Once the region is a single cluster, intersecting any
boxes inside it snaps back to **that same cluster** — the fixpoint — and every further rung re-reads an
identical crop and returns an identical answer.

> **Therefore three rungs is exactly equivalent to running to the fixpoint, for every input.** A fourth rung
> is provably a no-op, not a better result. This is a structural constant, like the number of colour channels
> — not a tunable, and not in §7.1's switch table.

### 5.5 Outcomes — a number, not a category

There is no `agreed` / `lone` / `disputed` enum and no rank bucket. The ledger carries `agreement ∈ [0,1]`
and `rung`. §7.2's report bins them for human reading; **the pipeline never does**. A near-zero agreement
score loses every `argmax` in stage 5 and stage 8, which is how a contested number fails to become geometry
with nothing testing it.

**Averaging is forbidden** — not as a check, but because no code path computes a mean. Two wrong readings do
not make a right one, and the midpoint of `60` and `660` is a number nobody printed.

### 5.6 Manufactured agreement — structurally impossible

The danger in the founder's loop: crop tightly enough around `660` and the leading `6` falls outside; both
engines read `60`; they agree; the ledger records the **highest** confidence it can express on a number the
sheet does not state. The loop has measured its own crop, not the drawing.

**The rung is a cluster bounding box, so a crop boundary can only sit in background.** The `6` of `660` is in
the same ink cluster as the rest of it and cannot be outside a rectangle containing them. Draft 2 handled
this with a boundary check; here there is no mechanism to check, because there is no way to express the
cut. Two further cases vanish with it: a crop cannot split one callout into two tokens (clusters *are* the
tokens), and a `kind` dispute needs no grow-then-shrink asymmetry (the φ is in the run).

One residual is **recorded for every entry unconditionally**, never tested: if the settled value equals
neither engine's rung-0 reading, `value_changed_under_crop` is set and `w_plausibility` is reduced. A field
and a weight. §8.4 reads its rate.

### 5.7 What agreement is not

**Corroboration, not truth.** Two engines reading the same clipped digit agree and are both wrong. Two
engines faithfully reading a drawing that states an incorrect dimension agree and reproduce the error. What
the ladder buys is a measure of *how much of the document's text is uncorroborated* — which this stack has
never had, and which **K-034** names as the missing piece (*"Keeping both readings is deliberate; what is
missing is a measure of which to TRUST"*). Precision, not ground truth.

---

## 6. Prerequisites that do not exist

### 6.1 Unlimited-OCR throws its bounding boxes away

`projects/shinrai/ingest/unlimited-ocr/server.py`:
```python
_REF_DET = re.compile(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", re.DOTALL)
_DET     = re.compile(r"<\|det\|>.*?<\|/det\|>", re.DOTALL)
```
The model **emits** grounding and the sidecar deletes it, because its only consumer was Markdown for GBrain
chunking. §5 is built entirely on boxes; without them this degrades to comparing two bags of strings, which
cannot say *which* number disagrees or *where* to crop.

**Required:** `POST /v1/parse?grounding=true` → `{markdown, items:[{text, bbox, label, page}]}`, parsing the
tags instead of deleting them. Additive — the default response is unchanged, so Corporate and Education
ingest are untouched.

**Measure first:** the coordinate space of `<|det|>`. The server resizes to `UOCR_IMAGE_SIZE=1024` before
inference. Boxes in this family are usually normalised over the resized image, but *usually* is not a basis
for a TRUST primitive. First task is a render-verified overlay on a known fixture, as every existing parser
in this tree ships.

### 6.2 The second engine is not running

`deploy/product/.env:31` sets `SHINRAI_UNLIMITED_OCR_URL=http://127.0.0.1:1` — unroutable — so the service
answers nothing and `_document_lane_url` short-circuits it. Compose defaults are `:9010`
(`docker-compose.factory-cad.yml:86`, `docker-compose.yml:123`); it is that `.env` line plus the absent
container that turns it off. Required: the container up (weights `/mnt/d/models/unlimited-ocr`, 6.4 GB),
host publish `:9011`, `.env` pointed at it. Until it answers, every `position_term` is 0 and the run
measures nothing.

### 6.3 Neither is pipeline code

Both are sidecar work, buildable and gateable before a line of Linear-8 exists.

---

## 7. Parameters and records

### 7.1 The full parameter surface

**There is no switch that decides whether work happens.** What remains are the scorer's weights, plus the
mode selector and one eval-only isolator:

| Parameter | Default | Kind |
|---|---|---|
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | new value **`linear8`**; the old pipeline untouched |
| `FACTORY_L8_W_AGREEMENT` | 1.0 | scorer weight |
| `FACTORY_L8_W_EVIDENCE_SOURCE` | 1.0 | scorer weight |
| `FACTORY_L8_W_IOU` | 1.0 | scorer weight |
| `FACTORY_L8_W_PLAUSIBILITY` | 1.0 | scorer weight |
| `FACTORY_L8_W_BODY_COUNT` | 1.0 | scorer weight (replaces the repair veto) |
| `FACTORY_L8_W_SPAN_BINDING` | 1.0 | scorer weight |
| `FACTORY_L8_KIND_MISMATCH` | 0.15 | the `kind_term` lookup value |
| `FACTORY_L8_CROP_UPSCALE` | 3.0 | rung crop magnification |
| `FACTORY_L8_OCR_ENGINES` | `paddle,uocr` | **A/B isolation only**, never a runtime condition |
| `FACTORY_L8_LOOKS` | `A,B` | which looks run — **A/B isolation only**, never a runtime condition |

**Not in this table, deliberately:** the ladder depth (3), which §5.4 proves is a structural constant rather
than a tunable. No caps, no budgets, no thresholds, no tolerances. All weights are recorded per job through
`factory_kernel.switches.switch()`, so a run and its configuration are joined in the record and not by a log
line. **None of these defaults is measured** — §8.4 says which the run should move.

### 7.2 The job ledger row

```
job · tier · file · pages · engines_answered · chars_paddle · chars_uocr ·
dims_total · agreement_mean · agreement_p10 · dims_below_0.5 · rung_hist ·
value_changed_under_crop · ocr_calls ·
look_a_kind · look_a_shape · look_b_kind · look_b_shape · look_agreement · look_b_null_rate ·
parts_ink · parts_look_a · parts_look_b ·
outline_source · scale_source · span_bound_dims ·
repairs_applied · repair_chosen · bodies ·
holes_placed · holes_stated · extent_w · extent_h · thickness ·
verify_score · clarify_codes · stl_bytes · step_bytes · seconds · tunnel_drops
```

`chars_paddle` / `chars_uocr` are mandatory because of **L-018**: *a verify score is not monotonic in reading
quality* — `225-260702-100-KS` scored **0.9 on 367 characters** with nothing read, and **0.55 on 4000
characters** with an honest `feature_count_underfit`. A blind pass and a correct read are indistinguishable
by score, **and the blind pass scores better.** Text yield sits beside every score or the table lies.

`agreement_mean` / `agreement_p10` / `dims_below_0.5` replace the deleted agreed-lone-disputed buckets —
the distribution is reported, the pipeline never bins it. `rung_hist` shows where on the ladder answers
settled; if everything settles at rung 0, the ladder is doing nothing and that is worth knowing.

---

## 8. Running all 69

### 8.1 The corpus — "69" is a file count, not a specification

| Tier | Directory (this machine) | Files | Pages (approx) |
|---|---|---|---|
| 簡単 / easy | `cad_drawings/簡単-20260905T074322Z-1-001/簡単/` | 30 | ~45 |
| 普通 / standard | `cad_drawings/普通-20260905T074324Z-1-001/普通/` | 26 | ~83 |
| 複雑 / complex | `cad_drawings/複雑-20260905T074356Z-1-001/複雑/` | 13 | ~32 |
| **total** | | **69 files · 68 distinct** | **~160** |

28 are multi-page. Page counts are a raw `/Type /Page` scan and approximate; the renderer gives the real one.

Measured here 2026-09-16, reproducing all three recorded lessons:

- **68 distinct content hashes.** `複雑/900-260624-TN-YO-57500001_0001 copy.pdf` is byte-identical to its
  sibling — a duplicate in the tier with the **tightest** gate, exactly **L-005**'s warning.
- **Two filenames appear in two tiers each** — `633-260624-5554-HX-CAD-633_…` (簡単 + 複雑) and
  `590-260702-9311-YK-…` (普通 + 複雑). Filename-only keying drops two real drawings and the report still
  looks valid (**L-003**).
- **The WS corpus is a different shape.** `ops/ws-factory-corpus-e2e.sh` walks four tiers —
  `guide, easy, standard, complex` — and **L-004** records the WS scored count as **68**, the 69th being a
  non-scored input-example guide. A *different* route to 68; do not conflate.

**Before the run:** reconcile against the WS `/mnt/e/ai/datasets/factory/ai-test-data/` manifest by
**`(tier, filename)` + content hash**, and publish scored-vs-total in the report header.

Five drawings have customer STLs (`eval/run_stl_gate.py`); the reading instrument for the rest is
`eval/sheet_truth.py` against `eval/corpus/drawing_truth.json` — and where `stl_matches_sheet: false` the
STL is the **formed** part, so the STL gate scores a correct reading as a failure.

### 8.2 Cost — measured, never used to skip, and stated plainly

Removing the filter (§5.2) and the caps makes the worst case explicit rather than hidden:

```
ocr_calls_per_page  =  2 engines × ( 1 whole-page + 3 rungs × regions )
```

A dense A3 sheet carries on the order of 300 text regions, so ~1,800 small crop reads on that page. **That
is accepted by directive**, it is why `ocr_calls` is a ledger column, and the crops are tiny — each is one
glyph run, not a page — so throughput is bounded by round-trip overhead rather than recognition. If the run
shows this dominating, the honest response is to **batch** the crops into one multipart request, which
changes cost without adding a condition. It is not to reintroduce a cap.

Against today: stage 6 replaces three VLM calls per page with two, and stage 2's second engine is a 3B parse
rather than a per-page 9B markdown fusion — the largest GPU cost in the current pipeline, deleted. Where the
new cost lands is CPU-bound OCR round trips, which is the cheaper resource on this box.

### 8.3 How the run is done

- **Serial. Always.** The model plane is **single-slot**: a second container running one parallel job took
  the plane down and marked three jobs SUSPECT with zero tunnel drops.
- **Count tunnel drops *across* each job, not around it.** A multi-minute job can span a drop that heals
  before the after-probe — the dangerous case. A job spanning a drop prints **SUSPECT**, not a number. A
  degraded tunnel produces *stable, repeatable wrong geometry that reads exactly like a code regression*; it
  once cost most of a session and four wrong attributions.
- **A/B in one sweep**, same tree, same box, same session: `pipeline_a` then `linear8`.
- **Compare geometry and text yield, not bare scores** (L-018).
- **Extend the harness that already walks all 69.** `ops/ws-factory-pixelrag-tier-eval.sh` runs the three
  tiers; `ops/ws-factory-corpus-e2e.sh` is the per-job POST-and-poll loop. The tier eval **already
  hard-requires Unlimited-OCR** — it dies on `unlimited-ocr :9011 down` — a dependency check sitting in the
  gate the whole time the product plane had the service off (§6.2), which is its own small lesson about a
  gate nobody ran. Both need the new ledger columns and the mode A/B; neither needs rewriting.

### 8.4 What the run decides

| Question | Read from |
|---|---|
| **Is the ladder doing anything?** | `rung_hist` — everything at rung 0 means the crops never improved a read |
| Does agreement predict correctness? | `agreement_mean` vs `sheet_truth`; the design rests on this |
| How much text is uncorroborated? | `dims_below_0.5`, `agreement_p10` |
| Is the second engine worth having? | dimensions only UOCR saw |
| Does CV span-binding beat the band heuristic? | `span_bound_dims`, `scale_source`, `outline_source` vs `sheet_truth` |
| Did clusters really kill manufactured agreement? | `value_changed_under_crop` rate, and whether those entries were right |
| What did no-filter + no-cap actually cost? | `ocr_calls`, `seconds` |
| **Is the model reading the drawing, or reading the text?** | `look_b_null_rate` and `look_agreement`. If Look B collapses corpus-wide, stage 6 is a text classifier wearing a vision model's name |
| Which shapes rest on a **word** rather than a picture? | rows where A and B disagree on `shape` — the `曲げ` case, now visible |
| Do the ①② markers match the parts actually drawn? | `parts_ink` vs `parts_look_a` vs `parts_look_b` (**K-036**) |
| Does all-repairs-scored beat repair-if-better? | `repairs_applied` vs `repair_chosen`, bodies retained |
| Better than Pipeline A? | bodies, holes placed vs stated, extent match — **then** score |

**No weight is changed without a number from this run.** Tuning on a hunch is exactly what **L-018** records.

---

## 9. Failure modes

| Failure | Produces | Never |
|---|---|---|
| One engine absent | zero reads, `position_term = 0` everywhere, `engines_answered: 1` | a fallback |
| Both engines absent | zero dims, CV geometry with no scale, honest clarify | an early exit |
| Engines never agree on an extent | agreement ≈ 0, loses `argmax`, clarify with both numbers and the rectangle | an averaged or last-writer value |
| Crop would cut a glyph | **inexpressible** — the rung is a cluster bbox | a high score on a number the sheet does not state |
| Source too low-resolution to improve | all four rungs agree with each other and with rung 0; the ladder is a no-op | rungs spent forever |
| Ladder never converges | `argmax` picks the best of four; agreement stays low | a non-terminating loop |
| No outline from any CV lane | empty candidate set | a guessed shape |
| No printed number anywhere | no `px_per_mm`, no millimetre geometry, recorded | a guessed scale |
| VLM null or bad schema | no candidate from that source | a stalled job |
| VLM wrong about shape | wrong *kind* of solid; verify reports it against the ledger | a wrong *size* — never asked for one |
| Unrenderable page | zero pages contributed | a failed job |
| Degraded tunnel mid-run | job marked **SUSPECT** | a number in the table |

---

## 10. Open questions — for measurement

1. **Unlimited-OCR's `<|det|>` coordinate space.** Blocks §5 entirely. Overlay fixture first (§6.1).
2. **Do ink clusters actually correspond to glyph runs on real faxes?** The whole design rests on it. If the
   binarisation fragments a `660` into three clusters, `snap` still keeps them together only if their dilated
   bboxes touch — so the **dilation radius** is the one CV parameter that matters most, and it is measured,
   not chosen.
3. **Is the ladder a no-op?** `rung_hist`. If everything settles at rung 0, crop re-reading does not help on
   this corpus and the design's cost is unjustified.
4. **Does agreement correlate with correctness?**
5. **Does CV span-binding beat the band heuristic?** If `ink_span` binds few dimensions, arrowhead detection
   is the weak link, not the scorer.
6. **What did no-filter cost in wall clock?** `ocr_calls`, and whether batching is needed.
7. **Does the ink-only look survive at all?** Two ways to fail and they need opposite responses: the model
   genuinely cannot do geometry without text (stage 6 is a text classifier — a finding), or a raster with
   hundreds of white rectangles is out of distribution (a rendering problem — try grey-fill or inpainting
   before concluding anything). `look_b_null_rate` separates them from `look_agreement`.
8. **Does N-bodies-in-one-IR hold** for the four-part KS-452 fax, and does `w_body_count` stop a repair from
   deleting a part the way the old veto had to?

---

## 11. Build order — ⛔ RETIRED, see the spec of record

> **This build order is no longer the plan and must not be executed.**
> The live one is
> [`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md) **§10 Build order**, with
> current progress in its **Implementation status** table.

It was removed rather than corrected because it was **actively misleading**: it carried real progress
markers and real file paths, so the next person to open it would have continued down it. Its **step 4 was
`linear8/arbitrate.py` — the ink-snap ladder** (§5), and the spec of record **deleted that stage**:
arbitration is folded into READ as a fixed 24-treatment grid, and IoU pairing is replaced by ink-cluster
region identity. Building step 4 from here would have implemented a superseded mechanism, on purpose,
with tests pinning it.

**The facts it recorded are preserved**, in the spec of record's Implementation status table:

| | |
|---|---|
| step 0 — UOCR grounding | ✅ done 2026-09-16 · `ingest/unlimited-ocr/grounding.py` · 15/15 |
| step 0b — sidecar up | ❌ blocked — no image, weights absent, no GPU on the dev laptop |
| `linear8/render.py` | ✅ built — maps to spec **Stage 1 RENDER** (partial: missing the §4.1 D2/D3 fields) |
| `linear8/dual_ocr.py` | ✅ built — maps to **part of Stage 2 READ** (the dual-OCR half only) |
| everything after | ❌ renumber from the spec of record before writing it |

The two gates below were good and **carry over** to the spec of record, which restates them:

- **The branch lint.** `linear8/` is checked for `if`/`elif`/ternary/`while`/`break`/`continue` outside a
  declared allowlist. Measured 2026-09-17: **3 nodes, all `if __name__ == "__main__":`**. Keep it.
- **Kernel and vision suites stay at zero failures** (**1543** / **947** as of 2026-09-15 — no expected-red
  in this tree, so any red is new).

---

## 12. What this design does not claim

- **Not that judgement is gone.** §1.3: eleven thresholds became six weights in one recorded place. A wrong
  weight yields a worse ranking; a wrong threshold yielded an unexplored path nobody could see. That is the
  improvement being claimed — not purity.
- Not that the reader will be correct more often. That every number will carry whether it was corroborated
  — the measure **K-034** says is missing — and that the pipeline will have one shape instead of nine.
- Not that agreement is truth (§5.7).
- Not that it is cheaper. §8.2 states the worst case.
- Not that CV can replace OCR. §2.2 lists what pixels can never say.
- It does not touch the moat, tenant binding, Edu⟂Corp separation, or readiness derivation. Stages 1–8 sit
  inside the background worker behind `POST /jobs`.

---

## 13. Flowchart

**There is not one diamond in this chart.** That is the design, and it is checkable: the shape below is the
shape of the code.

Compare with the 18-step chart in [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md), which
branches five times before reaching a solid.

```mermaid
flowchart TD
  START([START: job minted, 202 returned]) --> S1

  S1[1 RASTER · render every source @200dpi · vector extraction always runs, empty for rasters]
  S1 --> DUAL
  S1 --> S4

  subgraph DUAL[2 DUAL READ · both engines · same raster · every page · nothing filtered]
    direction LR
    P[PaddleOCR-jpn /ocr<br/>language=auto · 0/90/270] --- U[Unlimited-OCR /v1/parse<br/>grounding=true]
  end

  S4[4 INK · PURE OpenCV · NO OCR INPUT<br/>components to INK CLUSTERS, bboxes pairwise disjoint<br/>typed lines · faces · vector · contours · measured spans + what they touch<br/>voids · centrelines · part boxes · all lanes always run · pixels only]

  DUAL --> ASSIGN
  S4 -->|ink clusters| LADDER

  subgraph ARB[3 ARBITRATE · straight line · no predicate anywhere]
    direction TB
    ASSIGN[bipartite ASSIGNMENT over 1−IoU · no threshold<br/>every candidate gets its best partner · surplus recorded as IoU 0]
    ASSIGN --> LADDER
    LADDER["rung 1: crop snap-region · upscale 3x · BOTH engines"]
    LADDER --> L2["rung 2: crop snap(A1 ∩ B1) · upscale 3x · BOTH engines"]
    L2 --> L3["rung 3: crop snap(A2 ∩ B2) · upscale 3x · BOTH engines"]
    L3 --> PICK["argmax agreement over rungs 0,1,2,3<br/>agreement = value_term x kind_term x IoU — continuous, no cut point"]
  end

  PICK --> LEDGERDB[(DIMENSION LEDGER<br/>agreement 0..1 · rung · ALL 8 readings · never pruned)]

  LEDGERDB --> S5
  S4 --> S5[5 BIND · the ONLY place pixels meet millimetres<br/>px_per_mm from CV spans x scalars<br/>every candidate scored · argmax · low agreement simply loses]
  S4 -->|glyph_run clusters = the text mask| S6
  S5 --> S6[6 LOOK x2 · SAME question, DIFFERENT image · both given the settled numbers<br/>A: the full page · B: the page with every glyph_run cluster painted out<br/>each returns kind · shape · parts_drawn · topology — NO number, NO bbox<br/>corroborated like the two OCR engines · argmax · a null contributes no candidate]
  S6 --> S7[7 ASSEMBLE · topology x numbers to SketchIR · N bodies in ONE IR<br/>no child recursion · no join · expand · cap · normalize]
  S7 --> S8[8 FINISH · verify produces a REPORT, not a gate<br/>EVERY repair operator applied · each candidate scored · argmax ships<br/>emit SCAD / STEP / DXF / STL / PNG · 26B QA advisory]

  S8 --> OUT{{outputs, always all three}}
  OUT --> G[model.stl on screen · model.step to manufacture]
  OUT --> C[clarify: low-agreement dimensions, BOTH readings + the rectangle]
  OUT --> R[ledger row: chars per engine · agreement distribution · rung_hist · ocr_calls · bodies]

  G --> END([END: operator sees 3D, and how every number was obtained])
  C --> END
  R --> END

  PATCH[operator edits a dimension: PATCH /ir] --> S7
```

**Walk it 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8.** Every stage runs on every document. Every rung runs on every
candidate. Every repair operator runs on every IR. A down engine, a blank page, a null model answer — each
contributes an empty set, and iterating an empty set is not a decision.

**Follow the three arrows out of stage 4** — that is the CV amendment doing all the load-bearing work. Ink
runs on the raster with no OCR input at all and feeds three places from **one** computation:

1. Its **clusters are the ladder's rungs** — which is why stage 3 needs no predicate: `snap` is idempotent
   over disjoint cluster bboxes, so rung 4 is provably identical to rung 3 and three rungs is the fixpoint.
2. Its **measured spans are stage 5's best extent evidence** — a number on a dimension line whose extension
   lines touch both outline edges is the drawing stating the link, not a heuristic inferring it.
3. Its **`glyph_run` clusters are stage 6's text mask** — the second look sees the same page with the words
   painted out, at no extra CV cost.

**Two pairs of readers, one doctrine.** Stage 2 reads the same pixels with two OCR engines and scores their
agreement. Stage 6 asks the same question of two *different images* and scores the agreement of the answers.
Neither pair has a winner by rule; both resolve by `argmax` over a continuous score, and in both cases the
**disagreement is the product** — for OCR it localises a bad number, for the looks it tells you whether a
`shape` rests on a drawn fold or on the word `曲げ`.

**Numbers exist only between `LEDGER` and `LOOK`.** Both looks sit downstream of every millimetre, and
neither is asked for one — nor for a pixel coordinate, however clean the ink-only image is.
