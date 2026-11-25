# Factory CAD pipeline — how it works today (2026-10-21)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Written from the live code and the running deployment on `saveenas@192.168.30.206`, checked against a real job on 2026-10-21.
This is the **one-document reference**. The long step-by-step narrative of each stage is still in
[`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) (dated 2026-09-15; its order is still right, §"What changed" below lists where it is not).

---

## 1. In one paragraph

You upload a drawing (PDF or image). **PaddleOCR reads it** (through the ingest sidecar). A vision model **looks at every page** and says what kind of page it is. The **deterministic reader (Pipeline A)** measures the part from ink and numbers and produces a *candidate* model. **The vision model (Qwen3.5-9B) then reads the drawing too — always.** Rules choose between the two reads, the sheet's own printed numbers overwrite whatever either one guessed, holes are laid out from the dimension chains, a verifier checks the result against the drawing, and the kernel writes OpenSCAD / CadQuery. Two sidecars turn those into the on-screen 3D mesh (STL) and the manufacturing solid (STEP, DXF). Anything doubtful becomes a **note for the operator**, never a silent guess.

**Trust law.** OCR owns printed numbers. Ink owns where things sit on the page. Models may *propose* topology. The kernel decides. Missing or conflicting evidence becomes a clarification, not a quiet wrong solid. A model is always emitted (never refuse to generate), and flagged for review when in doubt.

**There is no confidence skip-score.** Pipeline A never decides whether the vision model runs. `FACTORY_PIPELINE_A_MIN_CONF`, `skipped_vlm`, `combined_conf` and `pipeline_a_confidence` do not exist anywhere in the code (searched 2026-10-21; the only hits are two tests that assert they are gone). The numbers called "confidence" that remain are *records*: stage scores on the engineering trace, `evidence_score` on the IR, and the CAD-J "next action" label in `cad_workspace.py` — none of them gates anything.

---

## 2. Where everything runs

```
 LAPTOP (thin client)                          GPU BOX  saveenas@192.168.30.206
 ────────────────────                          ───────────────────────────────────────────────
 Browser → Core FE  :3137  (login, /factory/*)
              │                                 MODELS (llama.cpp, one request at a time)
              ▼                                  :8009  Qwen3.5-9B-vision + mmproj   (3060 12 GB)
 Core BE   :3001  ── /agent/factory/* ──┐                 = vision, QA, designer, conductor, genius
 hermes    :8801/8802/8805              │         :8220  bge-m3 embed │ :8221 bge-reranker  (2060 8 GB)
 gbrain    :8210   ingest :8209 (local) │         :8004  Gemma-4-E4B "fast"
 ASR       :8211                        │        READERS (CPU)
                                        │         :8829  PaddleOCR (balancer → :8830/31/32)
        SSH tunnel (self-healing)       │         :8209  ingest sidecar (LiteParse + ODL tables + OCR)
   127.0.0.1:8420-8422 ◄───────────────┼──────── :9011  Unlimited-OCR (OPT-IN, off by default)
   127.0.0.1:8910 ► :8009 …             │
                                        │        FACTORY (docker, project `temp_data`)
                                        └──────►  :8420  td-api      FastAPI: the pipeline lives here
                                                  :8421  td-render   OpenSCAD → model.stl + preview.png
                                                  :8422  td-compile  CadQuery  → model.step + profile.dxf
```

* Factory runs **on the box**, next to the models: every model/OCR call is loopback (`host.docker.internal:8009/8209/8829`). The laptop only forwards ports 8420–8422.
* Deploy / redeploy from the repo: `SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-factory-on-box.sh` (`--status` = health + wiring check only; `--no-build` = recreate without rebuilding). It backs up the box source and `factory.env` first.
* The box has **one model server, one slot**: Factory processes **one job at a time** (`FACTORY_JOB_CONCURRENCY=1`); a second upload queues. Do not run two jobs in parallel.
* Everything tenant-private stays on-prem. The tunnel carries only the Factory ports and model ports.

---

## 3. A job's life (what the operator sees)

`POST /agent/factory/jobs` (Core BE adds the tenant from the session, never from the body) → Factory API `POST /jobs` → **202** with a job id, status `extracting`. The page polls `GET /jobs/{id}` every ~2 s.

| `status` (lifecycle) | meaning |
|---|---|
| `extracting` | the pipeline (§4) is running in a background task on :8420 — no queue, an API restart fails in-flight jobs |
| `emitting` → `rendering` | SketchIR is final; SCAD/CadQuery are being written and compiled by the sidecars |
| `ready` | a solid exists (STL/STEP/DXF/preview downloadable) — **not the same as quotable** |
| `needs_clarify` | a hard blocker: no trustworthy solid; the operator must answer |
| `failed` | infrastructure or an unrecoverable error |

`readiness` is a separate axis — the **quote claim**: `draft` → `review_required` → `quote_ready`. A job reaches `quote_ready` only when the geometry verifies, every artifact exists, there is no hard clarify, no quote-critical verify code, and the operator has answered every soft note (the **standing notes**, §4.12). The operator confirming the model (`Generate` / `/validate`) answers soft notes only — never a hard one.

Downloads: `/jobs/{id}/stl · step · dxf · preview · scad · cadquery · ir · trace · trace/report · review · parts`.

---

## 4. The pipeline, in order

Orchestrator: `vision/factory_pipeline.py` (`run_factory_fugu_pipeline` → `_run_factory_fugu_pipeline`). Stage ids on the engineering trace: `drawing_understanding → mechanical_understanding → feature_recognition → relationship_constraint → cad_planning → base_feature → dimension_assignment → mechanical_review → cad_generation`.

### 4.1 Render pages
PDF → one PNG per page at 200 DPI (`{name}-pageN.png`); an image is used as-is. Page 1 is the page the ink/CV lanes use. Up to `FACTORY_MAX_SKETCH_PAGES=20`.

### 4.2 Read the text — **PaddleOCR is the first reader**
`ingest_sketch()` posts the file to the ingest sidecar `:8209`, which runs LiteParse (text + boxes), ODL (tables) and PaddleOCR (`:8829`, `language=auto`, orientations 0/90/270). Result: `ocr_text`, positioned `regions`, per-page text. Fallbacks, in order:
1. the sidecar came back empty → **direct OCR rescue** (`ocr_pages_direct_detail`) straight against `:8829`, which also supplies the boxes;
2. nothing read **and** a service is down → wait (bounded) for the reading plane, retry, and if still down say *the plane is down* — not "the drawing has no geometry".

Known weakness (see §9): Paddle drops or misreads some **rotated** numbers and some CJK words (on 074-NAM it reads the vertical `50` as `160` and drops `枚`, `φ`, `長穴`).

### 4.3 Look at every page — page triage
`vision/page_triage.py`: **one small question per page** to Qwen (`FACTORY_PAGE_TRIAGE=1`): `kind` (`drawing | form | photo | software_screen | other`), `parts_drawn`, `has_dimensions`, and the drawn `shape` (flat plate / disk / shaft / bent sheet / L-bracket / tray). Rules:
* **Upgrade-only for "is a drawing"** — the look can rescue a page the text dismissed, never demote a drawing the text recognised. Failure = no opinion.
* `parts_drawn` and `shape` are **recorded only** (`source_pages.parts_disagreement`, `family_disagreement`); they are shown as notes, not acted on (`FACTORY_PARTS_DRAWN_VETO=0`, `FACTORY_FAMILY_FROM_VISION=off`).
* **`software_screen` is acted on** (new 2026-10-21): a page the model sees to be a screenshot of a program's dialog is set aside and never modelled as a part.

### 4.4 Pages, parts and crops
* Pages that state **different parts** → every page is read as a child and joined at the end (§4.10). Pages that are cover letters, or software screens, are dropped from the join (`_drop_pages_that_are_not_parts`) *as long as another page still gives a body*.
* One page drawing **several parts side by side** → `detect_parts_on_page` (ink, not the model) splits and crops each part with padding; the crop becomes "the page" for every later lane.
* Sheets numbered ①②③ → a part catalog; if nobody chose a part, the largest located one is read and the job carries `multi_part_autoselected` until a human picks.
* Each child page runs its **own** doc lane and chains; descriptions and callouts may live in different children.

**4.4a Sheets ruled into panels** (`geometry_cv.detect_panels_on_page`, wired through `_parts_on_page`). When the contour splitter finds no peers, a sheet drawn as several unlike parts side by side and divided by **full-height vertical rules** is split per panel. A line counts as a divider only if it is long, thin, away from the page border and **isolated** (nothing attached to either end — a part's own edge ends in a horizontal edge). Each panel must be wide enough and hold a drawing. The model's own `parts_drawn` can veto (0 or 1 means "one part"; no opinion allows the split), because a wrong split is unrecoverable. Each panel then runs the whole pipeline as a child.

**4.4b The gauge printed inside a panel.** A panel's crop is re-OCR'd on its own, which can garble its title. So each panel also gets the **full-page OCR regions whose centre lies inside its box** (`_text_inside_crop`, using `shift_regions`), and the gauge harvested from only that text is applied to the panel's single flat body (`merge.apply_printed_gauge`) — never over an operator's value, never for a multi-body part. When a part is read **alone** from a sheet that titles several parts with different gauges, `sanitize_plate_extrude` stands down (`_only_gauge_stated`): a sheet with more than one gauge cannot decide one part's.

### 4.5 Document lane — an *enrichment*, not the first read
`hybrid_doc_markdown()` (`FACTORY_DOC_LANE=pixelrag`): Unlimited-OCR markdown **plus** a per-page Qwen "fusion". It runs **only** when needed: OCR is sparse (< 40 chars, < 2 dimensions), there is no outline evidence (fewer than two linear dimensions), or **Pipeline A missed** (`doc_lane enrich reason=pipeline_a_miss`). A looped answer is discarded (one re-read off greedy per page). Unlimited-OCR (`:9011`, CPU, ~50–140 s/page) is **off by default**: the box env points it at a closed port with a 3 s timeout, so it fails fast and the Qwen fusion still runs. Opt in with `SHINRAI_FACTORY_UOCR=1` (deploy) and `SHINRAI_BOX_UOCR=1` (start the server).

### 4.6 Pipeline A — the deterministic candidate
`vision/pipeline_a.py` + `vision/engineering_parser/`:
1. **Parse** OCR into a `DrawingParseResult`: φ / W×H / t= / title / part family (from text) / bends.
2. **Ink evidence** for page 1: the outline from a **vector PDF** if there is one, else the face the **thick strokes** enclose (`ink_faces`), else the **contour** lane (a blob tracer, wrong often enough that it is trusted least; `detect_part_outline(expect_aspect=…)` uses the OCR's stated W:H to pick the right contour).
3. **Dimension lines** (`ink_dimensions`) bind numbers to spans and give a scale (`px_per_mm`); **extent binding** (`dimension_binding.py`) sets width/height from the outline's own dimension bands.
4. **Ink holes** (`ink_holes`): drawn circles measured at that scale, Ø snapped to printed `n-φ` callouts.
5. **Constraint graph → SketchIR** (`ir_from_constraints.py`): evidence ranks — operator 6 › OCR callout = VLM = ink span 5 › OCR positioned = CV 4 › constraint graph 3 › guess 1.
The result is a *candidate IR kept beside* the model's read. It can **never** finish a job on its own.

### 4.7 The vision model reads it — **every drawing**
`extract_sketch_ir()` → Qwen3.5-9B on `:8009`, one-shot with a JSON-schema grammar (`FACTORY_VISION_BACKEND=qwen9b`, thinking off, 4096 tokens). It proposes entities, dimensions, ops, holes and notes. Afterwards the answer is **made self-consistent** (a dimension aimed at an undeclared id is renamed when exactly one entity could be meant; a feature it measured and never declared is asked for once). It does not own diameters or positions — those come from OCR and ink. Optional lanes, off by default: EUD (`FACTORY_EUD`), best-of-N (`FACTORY_BEST_OF_N`).

### 4.8 Choosing between the two reads
* `_keep_the_better_read` (in the public wrapper, so every exit passes it): a *better* earlier read is not replaced by a worse one that merely finished.
* `_pipeline_a_grounded`: when the vision read is **degraded**, keep Pipeline A's IR **only if its extent was positioned by ink** (`ink_faces` / `vector`), never a bare contour.
* `_pipeline_a_outverifies`: Pipeline A's IR also wins over a degraded vision read when it **verifies clean and the vision read does not**. *This is the rule that picked a 143 × 30.4 plate over a correct 306 × 50 on 2026-10-21*, because its shape check was only advisory — see the reprojection gate in §5.
* A joined multi-part document is never swapped.

### 4.9 Assemble — the sheet's own numbers overwrite guesses
In order, on the chosen IR (`kernel/factory_kernel/`):
`expand_pattern_features` (a `4-φ9` callout becomes four holes) → **`cap_features`** (drops duplicates, holes off the outline, and a runaway enumeration the callouts cannot support; never adds or moves) → **merge** (OCR numbers win; sheet thickness harvested from `t=`/gauge text; a flat-plate extrude is clamped to the stated gauge) → **`normalize_holes_in_plate`** (§4.9a) → size note re-read / stock gauge → dimension-chain cross-check on the extents → arc relief on the outline.

**4.9a Hole layout from chains** (`hole_normalize.py`). Holes whose positions carry no evidence (unlabelled, `vlm_proposed`, `midline_default`) are re-laid onto the sheet's own dimension chains: x stations from `margin | pitch | margin`, y rows from the y-tagged numbers, a Cartesian grid marked `chain_grid`. Changed 2026-10-21: the margin row now survives y numbers in the pool; a y chain tagged term by term is completed by one *printed* number; and a grid smaller than the holes the model read never deletes them.

**4.9b Slots from the page** (`engineering_parser/slot_symbols.py`, `FACTORY_SLOT_SYMBOLS`, default on, called from `apply_sheet_corrections`). For a plain one-rectangle plate, every hole already has a position and a diameter. The page then answers one question per hole: is the drawn symbol a **circle** of that diameter or an **obround** of that width and a longer length (0 / 90°)? Each hypothesis is an outline in mm laid on the page and scored by the share of *its own outline* that lands on ink — so centre lines and leaders crossing the symbol cost nothing. A hole becomes a slot only if the best obround scores ≥ 0.85 and beats the circle by ≥ 0.12; otherwise nothing changes. Slots of one width share one whole-mm length (median). Position and width stay with the chain / callout. Recorded in `metadata.slots_from_ink`; the operator note `slots_from_ink_note` derives from it. Stands down (changes nothing) when the plate is not a single rectangle, the page cannot be read, the plate's pixel scale is inconsistent between axes, or neither shape fits.

**4.9c Bent plates** (`vision/bend_look.py`, `kernel/bend_build.py`, `FACTORY_BEND_LOOK`, default on). A bent plate is drawn as a flat plan plus a side view of the flange, and the flange height is a number in the side view the OCR rarely carries. Only for a **single flat plate whose own text names a bend** (`bend_evidence`), the vision model is asked ONE small question (`is_formed`, `flange_height_mm`, `flange_runs_along` = horizontal/vertical edge of the largest view, `bend_angle_deg`), answered under a JSON schema. It builds nothing: `build_flange_bend_ir` validates the facts against the plate (flange ≥ 2 × gauge and ≤ 80 % of the web; known edge; angle in (0, 180]) and builds the L cross-section + `sheet_bend` op the emitters already use (web = the dimension across the flange's edge, length = the edge it runs along). It is accepted only if `bend_geometry` is retired and no *new* error appears. Hooks: the **public wrapper** (`_bend_result`, single parts) and the **child loop** (panels); a joined document is not touched by the wrapper. Features on the flat plate are dropped and counted (`bend_repair_dropped_features`); `metadata.bend_read_by_model` records the facts and the operator note `bend_read_by_model_note` is derived from it. Corner radii and the hole on the flange are read from the other views (§4.9h).

**4.9d The page-to-millimetre mapping** (`engineering_parser/ink_frame.py`). Every lane that judges a drawn symbol needs to know where the part is on the page. `frame_for` returns it from, in order: the part's own contour (confirmed by its edges and refined onto stroke centres), the whole hole pattern matched at once (rings, with the plate's edges as the independent check), then a template search for the plate's rectangle (several near-best candidates are refined and the larger wins a near tie). A drawing is not always to one scale on both axes (measured 4 % short on one plan view), so a frame carries `scale` and `scale_y`. It owns a MAPPING only and returns `None` rather than a doubtful one.

**4.9e Hole sizes** (`hole_sizes.py`, `FACTORY_HOLE_SIZES`). The layout copies a neighbour's diameter onto the holes it adds. The sizes the sheet can mean are the diameters already on the holes plus its callouts; each hole takes the LARGEST candidate ring actually drawn on it. A hole the ink does not settle stays as it was and stays on the "copied diameter" record. 074-DUY strip 1: 4 x Ø7 + 3 x Ø10.

**4.9f A centred column of holes** (`hole_column.py`, `_apply_hole_column`, `FACTORY_HOLE_COLUMN`). A pitch alone centres a hole column on the plate (`pitch_centred`). The drawn dash-dot centre line gives the column's real x; it is used to choose among the sheet's printed numbers (each, and width minus it) and only if clearly nearest. If no printed number is near, the measurement (to 0.5 mm) is used and the holes stay marked `pitch_centred`. 074-DUY strip 2: x 15 -> 9.

**4.9g Corner radii** (`corner_radii.py`, `_apply_corner_radii`, `FACTORY_CORNER_RADII`). For one plain rectangle, each corner is judged against the radii the sheet states (OCR plus what the model read off slanted callouts, `bend_look.ask_callouts`; PROPOSALS only). The arc is laid on the corner, positioned by the plate's two edges, and compared with the stroke centre lines; it must be drawn, the sharp corner must not be, and two radii that fit alike leave the corner square. The rectangle becomes the same closed path a stated corner radius already builds. A plate becoming a path drops losing `plate.w/h` dimensions (as the rectangle's evidence ranking effectively did). Runs from `_read_plate_from_page`, after the bend look has declined to form the part. Small radii the page's resolution cannot tell from a sharp corner are not judged.

**4.9h Bracket details** (`bracket_details.py`, `FACTORY_BRACKET_DETAILS`). A formed part's web corners, flange corners and flange hole are drawn in views the section never reads. The plan view's mapping places the flange's face-on view (same x, found by its two edge rows); corners and the hole are read as above (hole position = a printed distance, or width minus it, where a ring of a stated diameter is drawn). They become `side_cuts` in the IR (`ir.SideCut`: a corner round or hole cut through one face of the extruded section, `xz` = web, `yz` = flange), drawn by both OpenSCAD and CadQuery from one geometry helper (`emit_support.side_cut_solids`), carried through the join, and counted as holes by verify. Which flange edge is free is read from where the corners are rounded; with no rounding it is assumed and noted. A flange along the plan's vertical edge is read by turning the page a quarter; the DXF flat pattern does not carry them.

**4.9i A plate the page contradicts, and holes the model dropped** (`engineering_parser/stated_holes.py`, `_apply_extent_and_stated_holes`, `_complete_stated_holes`, `FACTORY_EXTENT_FROM_INK`). Two checks against the ink, run on a flat plate after the bend look. (1) *Extent*: the contour detector is selective when told the proportions to look for, so the model's extent is tested ("is a plate of this shape drawn?"); if not, the only candidates are the sheet's own printed numbers swapped in for one side, and the one the page supports wins (none or several change nothing). (2) *Stated holes*: each callout's count and diameter (`2-Ø6`, `4-M5`, a lone `Ø30`) is looked for as drawn rings over the whole plate; a tapped hole's ring is a little larger than nominal, so several diameters are tried, and each ring takes the stated diameter that fits it best. Which rectangle on the page IS the plate is decided by these rings (`ink_frame.frame_candidates`: contour, thick-line face, rectangles built from long strokes, template rectangles), never by the edges alone, and a mapping is believed only if (a) a ring is drawn outright, (b) enough rings of the stated sizes are found in it, (c) rings are not tiny in pixels, and — for completing holes the model dropped — (d) one found ring coincides with a hole the model placed. Missing holes are added as `ink_measured`; a replaced extent also replaces the model's holes and drops records about them.

**4.9j Which reader keys** Regions from the ingest sidecar carry their words under `content`; `_positioned_numbers` read only `text`, so no number was ever positioned, no dimension chain was ever found and the lanes that depend on chains (extent cross-check, arc relief) did nothing. Every region reader now accepts either key (test: `test_regions_read_by_content_or_text`).

**4.9k A sheet ruled into STACKED panels** (`geometry_cv._stacked_panels`, called by `detect_panels_on_page` when no vertical rule exists). A faxed order sheet drew two parts one above the other, divided by one slightly slanted hand-ruled line inside the sheet's frame; with only vertical rules recognised it was read as one part and the second part's hole landed on the first. A horizontal rule is accepted only when it is long, drifts little, no tall stroke touches its ends, AND a tall stroke (the sheet's frame, which may lean) stands beyond each end and spans it — the letterhead's underline is isolated too but has no frame beside it. The frame also bounds the panels, so the letterhead is not read as part of the first panel. Tests: `test_a_sheet_ruled_into_stacked_panels_is_read_part_by_part`.

**Known not solved (2026-10-24), recorded in `eval/box_sweep_expect.json` as known gaps:** (a) the hand sketch of five parts — extents are right but the vision model returns no hole positions, hand-drawn notches/chamfers are not modelled; (b) the photographed saddle — R551/R576 arc cut-out unplaced (the OCR misses the rotated numbers) and no reliable plate frame on the skewed photo; (c) the faxed channel/plate sheet — parts now separate, but handwriting is misread (`120` read as `170`, `10φ` as `100`, `4-5φ` as 3 holes) and the ink outline of a hand-drawn plate is polluted by overshooting dimension lines, so neither the extent check nor the ring search can correct it; thickness `44` (the flange height) is taken as the gauge. An extent estimate from drawn proportions was tried and removed because it never fired on the real crop.

### 4.10 Join (multi-part documents)
`combine_page_irs`: parts are laid side by side; **perimeter holes described by the sheet are placed before the join**; the **joined** IR is verified last, and repaired last, but a repair may **not cost a body**.

### 4.11 Mechanical review — verify, then repair
`verify_with_reprojection()` (`kernel/verify.py`): arithmetic (dimensions vs geometry, hole fit, material), family checks, and the **reprojection check** — the solid is projected back into the drawing's view and the silhouette IoU is compared with the drawing (`MIN_VIEW_IOU` 0.85). Then a **repair loop** (`cad_j_repair`: arc-to-chord, L-profile, dimension-match, perimeter holes, bore adoption…) — a repair is accepted only if it verifies better. Two supporting fixes (2026-10-21): the reprojection reference contour is first requested with the **built solid's aspect** (`detect_part_outline(expect_aspect=…)`; a wrong solid finds no matching contour and falls back to the old unhinted read, so it is still refused), and `_holes_over_callout` counts a bare `n-D` token when `D` is a size the sheet already states with a proper callout. A short re-verify pass asks the model once more (QA/designer/conductor are all the same Qwen on this box).

### 4.12 Standing notes → the operator's worklist
`standing_notes.py` re-derives, from the IR's own record, every value the **pipeline chose rather than read**: laid-out holes, inferred P.C.D., capped holes, an unread gauge, **a thickness the sheet and the model disagree on, a thread too big for the thickness** (new), page picks, software-screen pages, unmodelled parts… Soft ones keep the job at `review_required` until the operator confirms; hard ones keep it off quote.

### 4.13 Emit and compile
Three emitters from one SketchIR: `model.scad` (OpenSCAD), `build.py` (CadQuery, AP242 with fallback), `profile.dxf`, plus `ir.json`. `:8421` renders **`model.stl` + `preview.png`**; `:8422` runs CadQuery → **`model.step`** (+ volume/bounds). Realised feature types: holes, counterbore, countersink, slot/obround, pocket. A `thread` feature is **not** realised — a tapped hole is cut as a plain Ø hole at its nominal size when the model lists it as a hole, and the thread callout stays a note.

### 4.14 Readiness and the browser
`_finalize_readiness` sets `readiness` (§3). The Factory pages under `/factory/*` (Sketch, Cases/RFQ, Quotes, Files, Approvals) show the Three.js mesh, the review form (labelled dimensions, holes, clarifications) and the pipeline trace. Approvals that send anything outside go through the HMAC approve-then-send gate; the AI drafts, a human approves.

---

## 5. Switches that matter (box values on 2026-10-21)

Set in `~/temp_data/factory.env` on the box; the deploy script (`ops/shinrai-factory-on-box.sh`) rewrites the model URLs and the lines below on every run. A job can override a *listed* switch with the `x-factory-switches` header only if `FACTORY_ALLOW_SWITCH_OVERRIDES=1`.

| Switch | Box value | Coded default | Meaning |
|---|---|---|---|
| `FACTORY_REPROJECTION_GATE` | **`hard`** | `advisory` | `hard`: a read whose shape fails the drawing check (`reprojection_mismatch`) does **not** verify clean, so it cannot beat the vision read. **Not yet calibrated on the corpus** — see §9 |
| `FACTORY_VERTICAL_REREAD` | *(off)* | off | re-read rotated numbers with the VLM. Tried 2026-10-21 on 074-NAM: no effect on `50`→`160`; left off |
| `FACTORY_VISION_BACKEND` | `qwen9b` | `gemma` (code) | the model that reads drawings; the compose file sets `qwen9b` |
| `SHINRAI_UNLIMITED_OCR_URL` / `FACTORY_UNLIMITED_OCR_TIMEOUT` | `http://127.0.0.1:1` / `3` | — | Unlimited-OCR off (fails fast) |
| `FACTORY_DOC_LANE` | `pixelrag` | `pixelrag` | enrichment lane, §4.5 |
| `FACTORY_PAGE_TRIAGE` | `1` | on | §4.3 |
| `FACTORY_JOB_CONCURRENCY` | `1` | 8 | one job at a time on a single-slot model plane |
| `FACTORY_PIPELINE_MODE` | `pipeline_a` | `pipeline_a` | rollback `fugu_legacy` |
| `FACTORY_VISION_TIMEOUT` / `FACTORY_PIPELINE_TIMEOUT` | 600 / 1800 | | seconds |
| Ink lanes: `FACTORY_INK_FACES`, `_INK_DIMENSIONS`, `_INK_HOLES`, `_EXTENT_BINDING`, `_VECTOR_PDF`, `_PART_CROPS`, `_SIDE_VIEW_DEPTH`, `_MATERIAL_REREAD` | *(unset)* | **on** | evidence lanes; unset keeps the coded default |
| `FACTORY_SLOT_SYMBOLS` | *(unset)* | **on** | §4.9b; `0` switches it off |
| `FACTORY_HOLE_SIZES`, `_HOLE_COLUMN`, `_CORNER_RADII`, `_BRACKET_DETAILS`, `_BEND_LOOK` | *(unset)* | **on** | §4.9c, §4.9e-h; `0` switches each off |
| `FACTORY_CALLOUT_REREAD`, `_HOLE_SYMBOLS`, `_EUD`, `_FAMILY_FROM_VISION`, `_PARTS_DRAWN_VETO` | *(unset)* | **off** | recorded/experimental, not acting |

---

## 6. Which lane wins when they disagree

1. A printed number read by OCR beats a model's number (`merge`), except where OCR is known-bad (rotated text) — then the model's reading stands and a note says so.
2. A position measured from ink beats a position the model guessed; a position from the sheet's dimension chain beats both.
3. A grounded ink extent beats a degraded model read; a clean-verifying deterministic read beats a degraded model read — **and with the hard gate, "clean" includes matching the drawing's silhouette**.
4. A hole count: the model's, capped by the sheet's callouts; never invented from nothing (perimeter patterns need the exact stated count).
5. An operator's typed value beats everything and silences the notes it answers.

---

## 7. What changed since the 2026-09-15 doc

* **Factory runs on the 206 box**, not the laptop (deploy script, tunnel for :8420–8422, wiring check from inside the container).
* **The doc lane is an enrichment** (§4.5); Unlimited-OCR is opt-in.
* **Page triage can say `software_screen`** and the pipeline acts on it (§4.3).
* **Hole layout fixes** (§4.9a), **slots from the page** (§4.9b), **two new standing notes** (§4.12), a **reprojection reference fix** and a **callout-count fix** (§4.11) — all measured on 074-NAM, below.
* The reprojection gate is `hard` on the box (§5).
* The confidence skip-score is gone (§1). The old doc already said so.

---

## 8. Worked example — `074-260702-7131-NAM-CAD-074.pdf` (4 pages)

Page 1: a **306 × 50** flat bar, **3 × M12** holes and **3 × φ12 slots** in two rows, thickness note `SS16 t =2枚` (two pieces). Pages 2–4: screenshots of a CAD program's *Pattern Drawing* dialog (the same bar typed in as parameters).

What went wrong on 2026-10-21 and where each part is fixed:

| Symptom | Cause | Fix |
|---|---|---|
| Plate 143 × 30.4, 6 tiny holes | Paddle read the vertical `50` as `160`; the outline contour lane then found no candidate; Pipeline A guessed from a pitch dimension; its shape check (IoU 0.62) was only advisory, so it "verified clean" and **beat** the model's correct 306 × 50 | gate `hard` on the box |
| Pages 2–4 modelled as three extra bodies + an invalid arc | the screen test read per-page doc-lane text that varies run to run | `software_screen` from the page look (§4.3) |
| 6 holes became 2 | `_end_margin_pitch_row` mixed x and y numbers; the y chain was a coincidence (10+16+24=50); the layout then **deleted** the extra holes | three fixes in `hole_normalize.py` (§4.9a) → holes at x 10/153/296, y 16/40 |
| 2 mm thick | `t =2` read as a gauge (it is `2枚`, a quantity); the model proposed 5; nothing said they disagree, on a plate with M12 threads | `thickness_conflict` and `thread_exceeds_thickness` notes (§4.12) |
| Slots are round | the `長穴` callout is not in Paddle's text, so nothing knows they are slots | `slot_symbols.py` (§4.9b): the page's drawn symbol is matched per hole |
| `reprojection_mismatch` on a correct plate | the reference contour was the dimension-line cluster | the contour is first asked for with the built solid's aspect (§4.11) |
| `hole_count_exceeds_callout` on a correct model | the `φ` was dropped, so `3-φ12長穴` read as a bare `3-12` and the sheet seemed to state only 3 holes | a bare `n-D` counts when `D` is a size the sheet already states (§4.11) |
| `dimension_mismatch` after the holes were fixed | the chain numbers stayed bound as hole *coordinates* | re-typed as carried chain dimensions after the layout (§4.9a) |

**Final result** (job `518c1d0e…`, 192 s): plate **306 × 50**; three round Ø12 holes at y = 40 and **three 12 × 17 vertical slots** at y = 16, all at x = 10 / 153 / 296; no verify error (only `unrealized_feature` for the M12 thread notes); `ready`, `review_required` with the operator notes `thickness_conflict`, `hole_position`, `slot_position`, `software_screen_pages`. Still flagged, not decided: **thickness** (built at 5 mm, sheet says 2) and the slot *length* (17 mm, measured from the symbol).

*Earlier result, kept for the record* (job `929002e1…`, 201 s, UOCR off, gate `hard`): one body, plate **306 × 50**; six Ø12 holes at **x = 10 / 153 / 296, y = 16 / 40** (exactly the sheet's chains); pages 2–4 set aside as software screens; `status ready`, `readiness review_required` with these notes for the operator: `thickness_conflict` (sheet says 2, model built at 5), `hole_position` (laid out from chains, confirm), `software_screen_pages`, `hole_count_exceeds_callout` (the sheet says `3-M12` and `3-φ12長穴`, i.e. 3 + 3, and the counter sees only 3 of φ12), `dimension_mismatch`, and `reprojection_mismatch`.

Still wrong on this job, on purpose left as flags rather than guessed: **thickness** (built at 5 mm, the model's guess — the sheet does not say), the **slots** are round holes, and `reprojection_mismatch` (front IoU 0.59) is a **false alarm on a correct plate**: the silhouette it is compared with comes from the same contour lane that mis-found the outline. That is the cost of running the gate `hard` before it is calibrated (§9.2); it keeps the job at review, it does not stop the model being emitted.

---

## 8b. Worked example 2 — `074-260302-7013-DUY` (three parts on one sheet)

Page 1 is ruled into three panels: a 500 × 18 SS4.5 strip (4 × φ7 + 3 × φ10), a 500 × 30 SS2.3 strip (4 × φ7, R5 corners), and a 420 × 507.3 SS2.3 plate with a 25 mm flange (R10 corners, φ6 in the flange).

| Symptom | Cause | Fix |
|---|---|---|
| one L-shaped solid matching none of them | the contour splitter found 0 parts (unlike sizes are not peers); the sheet was read as one part from garbled text (the date `2/28` became a 228 mm leg) | panel splitter §4.4a |
| strip 1 at 9 mm | the model's own guess stood; the strip's re-OCR garbled `SS4.5` | gauge printed inside the panel §4.4b |
| strip 1 with 3 of 7 holes | a column whose margins and pitch fill the length was read as "two rows" (410 / 490) and the model's edge hole was left behind | margin-pitch column + edge holes (§4.9a) |
| plate flat, `bend_geometry` | the flange is only in the side view | bend look §4.9c |
| strip 1: all holes the same size | the layout copies a neighbour's diameter | hole sizes from the ink §4.9e |
| strip 2: holes centred, no corner radii | a pitch alone centres the column; `R5` is on a slanted leader the OCR cannot read | centre line §4.9f, corner radii §4.9g |
| bracket without its R10 / R20 corners and Ø6 flange hole | they are drawn in the plan and flange views | bracket details §4.9h |
| bracket placed on top of a rounded strip | the join measured a path entity as zero wide | `_x_span` reads path segments |

Result: three parts; strip 1 **4.5 mm, 7 holes at 10 / 90 … 490** (diameters copied from a neighbour — flagged), strip 2 **2.3 mm, 4 × φ7 at 10 / 170 / 330 / 490**, part 3 an **L bracket** (web 507.3, flange 25, 2.3 mm, 420 long). Still open on this sheet: strip 1's φ10 / φ7 split, R5 and R10 corners, the φ6 hole in the flange.

---

## 9. Known weak spots and open items

1. **Rotated numbers.** Paddle misreads some vertical text (`50`→`160`); the vertical re-read lane did not help on this sheet. Everything downstream that uses the OCR's overall size (the contour lane's expected aspect) inherits it. The vision model reads these correctly, which is why the model's read must be allowed to win.
2. **Reprojection gate = `hard` is a box setting, not a calibrated default.** The repo's own rule: calibrate `MIN_VIEW_IOU` on the corpus before making it hard everywhere. Evidence so far is one drawing. A calibration sweep (`ops/ws-factory-pixelrag-tier-eval.sh`, serial, ~hours) is the next step before this becomes the code default.
3c. **Hand-drawn and photographed sheets.** Several-part pencil sketches, photographs of paper and fax pages (the hand-annotated saddle, the five-part sketch, the fax with a bent part) are read by the vision model alone: their outlines are not rectangles, their circles are not rings, and the OCR misses the numbers. The ink lanes decline rather than guess there; arcs, notches, slots and bends on such sheets stay the model's reading, flagged for the operator.
3b. **Resolution limits of the ink lanes.** Corner radii, hole sizes and the centre line are measured from the page, so they are only as exact as its resolution (about 2 px/mm on these sheets): a radius of about 3 mm or less cannot be told from a sharp corner, and two stated radii that fit alike are left alone. The DXF flat pattern of a bracket does not carry its corner rounds or flange hole.
3a. **Bent parts.** Read by one small look (§4.9c), not by OCR: the flange height, the edge and the angle are the model's reading and are flagged as such. In a **joined** document the emitters still form only one folded solid, so a folded part is kept as its L cross-section extruded along its length (`bend_dropped_on_join` says so). Flange holes and corner rounds are read from the other views (§4.9h).
3. **Slots.** Now read from the page's drawn symbol (§4.9b), but only on a **single-rectangle plate** and only with an unambiguous fit; the length is measured (±0.5 mm, rounded to whole mm), not read from the sheet's stroke dimension (`5`). Slots on formed/multi-body parts are not yet judged. M-threads are not realised.
4. **Thickness is ambiguous on this sheet** (`SS16`, `t =2枚`): the pipeline now flags it; the operator has to say what it is.
5. **Run-to-run variation.** The vision model samples (low temperature). The same drawing can differ between runs; the new checks exist so that a bad run is *flagged*, not so that every run is identical.
6. **Unlimited-OCR on CPU is slow** (50–140 s/page) and only matters when Paddle's evidence is thin.
7. **Single model slot.** One job at a time; a second upload waits.
8. The experimental `projects/shinrai/factory/drawing_pipeline/` engine (separate, with its own `jobs/`) is **not** part of this pipeline.

---

## 10. How to check a job yourself

```bash
# health + wiring from inside the container
SHINRAI_MODEL_HOST=saveenas@192.168.30.206 bash ops/shinrai-factory-on-box.sh --status

# a job's record (through the laptop tunnel)
curl http://127.0.0.1:8420/jobs/<id>            # status, readiness, ir, clarify, verify_report
curl http://127.0.0.1:8420/jobs/<id>/trace/report
curl -o p.png http://127.0.0.1:8420/jobs/<id>/preview
```
On the box, a job's files are in the `temp_data_factory-jobs-data` volume (`/data/jobs/<id>` in `td-api`): the source PDF and page PNGs, `ir.json`, `model.scad/.step/.stl`, `profile.dxf`, `trace/` (stage events, IR versions, the raw model answers under `trace/extractions/`) and `children/page-NN/` for each page of a multi-part document.

Tests: `kernel/` 1754 and `vision/` 1127 pass (`PYTHONPATH=kernel;vision;adapters;api python -m pytest vision/tests`).
