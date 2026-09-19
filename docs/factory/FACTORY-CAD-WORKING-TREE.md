# Factory CAD — working tree

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
Sourced from disk · **2026-09-15** (kernel **1543** / vision **947** green, plus `perimeter_holes.py`, `page_triage.py`, `ir_self_consistency.py`, `undeclared_features.py`)

This is the **file map** of the CAD part. Companion: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md) (what the 18 steps *do*). This document is **what every file is**.

Pipeline live code lives under `projects/shinrai/factory/`. CAD also touches Core BE (auth proxy), Factory FE (Sketch viewport), ingest OCR, ops launchers, and eval corpora. Those are listed too.

**Audited against disk 2026-09-14:** every `test_*.py` under `kernel/tests/` and `vision/tests/` is listed, including the Metalman / KS-452 contracts from this week. Phase-0 probe dumps and ops `phase0-box/` remain listed. Unicode customer-golden stubs are the on-disk names (NFC vs NFD can look like two spellings of the same file).

---

# How the CAD tree is laid out

```
SHINRAI/
├── projects/shinrai/factory/          ← THE CAD product (this document’s centre)
│   ├── api/           FastAPI job service :8420
│   ├── vision/        OCR, ink, Pipeline A, VLM, orchestration
│   ├── kernel/        SketchIR, holes, verify, emit SCAD/STEP/DXF
│   ├── render/        OpenSCAD sidecar :8421 → STL + PNG
│   ├── compile/       CadQuery sidecar :8422 → STEP
│   ├── mesh/          optional TRELLIS GLB preview
│   ├── adapters/      compile_verify + mesh_preview clients
│   ├── eval/          goldens, STL gate, Phase-0 A/B, synth
│   ├── benchmark/     shinrai_bench harness
│   ├── datasets/      RAG seed pointer (bulk data lives off-repo)
│   ├── deploy/        factory compose fragment
│   ├── docs/          SketchIR schemas + HTML deepdive
│   └── tests/         one extra VLM-spark test at the factory root
├── projects/shinrai/frontend/         Sketch UI + Three.js STL
├── projects/shinrai/BE/               auth proxy + RFQ cases
├── docs/factory/                      architecture, pipeline, phase0 probes
└── ops/                               bring-up, eval, VLM launchers
```

Trust split (same as the pipeline doc): **OCR owns numbers** (`vision/` + ingest) · **ink owns position** (`engineering_parser/` + `ink_holes.py`) · **models propose topology** (`extract_sketch*.py`) · **kernel decides** (`factory_kernel/`).

---

# `projects/shinrai/factory/` — root

| File | What it does |
|---|---|
| `README.md` | CAD SKU intro, trust model, how to run kernel/vision/api/eval tests |
| `.gitignore` | Ignores `.venv/`, `__pycache__/`, `*.pyc`, `node_modules/`, `dist/`, `.DS_Store` |
| `.pytest_cache/` | **Generated.** Root pytest cache if someone ran pytest from `factory/` |

---

# API — `factory/api/` (`:8420`)

Job mint, background pipeline, artifacts, readiness. Step 3 and steps 16–18 of the pipeline.

| File | What it does |
|---|---|
| `main.py` | FastAPI app: `POST /jobs` (202 + BackgroundTasks), poll GET, PATCH `/ir`, select-part/split, STL/STEP/DXF/SCAD download, `_run_upload_pipeline`, `_finalize_job_from_ir_inplace`, OpenSCAD/CadQuery clients, orphan-job fail on restart |
| `validation.py` | Request/IR validation helpers used by the API |
| `samples.py` | Verified sample catalog for Sketch “Run sample” |
| `corpus.py` | Eval corpus listing for Sketch / eval panel |
| `pyproject.toml` | API package + deps (FastAPI, OpenCV overlay for vision tests) |
| `uv.lock` | Locked API deps |
| `Dockerfile` | Image for `factory:8420` |
| `README.md` | API notes |
| `factory_api.egg-info/` | **Generated** editable-install metadata (`PKG-INFO`, `SOURCES.txt`, `requires.txt`, `top_level.txt`, `dependency_links.txt`) |

## API tests — `factory/api/tests/`

| File | What it proves |
|---|---|
| `test_a_clean_run_keeps_what_its_record_requires.py` | A clean promote does not drop standing notes off the job |
| `test_the_readings_own_notes_survive_reverify.py` | Re-verify keeps the reading’s own notes |
| `test_log_never_kills_a_job.py` | Logging a JA/φ payload cannot 500 the job |
| `test_switch_header.py` | `X-Factory-Switches` is 403 unless overrides allowed |
| `smoke_always_emit.py` | Entities exist → emit under review (not silent no-CAD) |
| `smoke_empty_solid_is_not_ready.py` | Ready-without-STL is not quote_ready |
| `smoke_review.py` | Review/HITL path smoke |
| `smoke_trace.py` | Engineering trace smoke |

Also generated: `api/.pytest_cache/`, `api/**/__pycache__/`.

---

# Vision — `factory/vision/`

Drawing understanding, ink, Pipeline A, VLM, the Fugu orchestrator (`factory_pipeline.py`). Steps 4–15 of the pipeline.

## Orchestration + extract

| File | What it does |
|---|---|
| `factory_pipeline.py` | `run_factory_fugu_pipeline` — OCR → page catalog (lone-page split, padded crops, `[sheet notes]`) → conductor → doc lane → Pipeline A (candidate) → Qwen9B on every drawing → assemble → **child CAD-J** → described/perimeter holes before join → joined verify last → 26B QA |
| `pipeline_a.py` | Deterministic classify + parse + ink + constraint IR. Candidate only — every drawing still reaches Qwen. Confidence is reported, never a skip. |
| `dispatch.py` | Drawing-type classify (PHOTO / VECTOR_PDF / SCANNED_DRAWING) |
| `extract_sketch.py` | VLM extract seam (schema, merge into SketchIR) |
| `extract_hybrid.py` | Hybrid extract path (A + VLM) |
| `extract_sketch_qwen9b.py` | Qwen3.5-9B extract worker (`:8009` / factory-vlm) |
| `extract_sketch_genie.py` | Genie extract lane (eval / non-default) |
| `extract_sketch_ernie.py` | Ernie extract lane (eval / non-default) |
| `factory_designer.py` | 26B designer brief (not CAD numbers) |
| `qa_review.py` | `qa_reverify` — Gemma 26B looks, never edits |
| `task_reverify.py` | Complex-PDF task plan before 26B QA |
| `cad_j_planner.py` | Next-action planner (emit / extract / clarify) |
| `factory_conductor.py` | E4B `:8004` extraction plan `{worker, complexity, family, max_pages}` |
| `factory_ocr.py` | Ingest OCR client + direct rescue 0/90/270. **`language=auto`** — the japan engine TRANSLITERATES Latin into kana lookalikes at high confidence, and a drawing is mostly digits/Ø/R/t, so the server re-reads a non-Japanese page once with the en engine |
| `factory_model_policy.py` | Which model may run (warm 26B, no cold-start genius) |
| `factory_vlm_spark.py` | H200/Spark factory-vlm alias (genius fallback forbidden there) |
| `factory_rag.py` | Optional past-job RAG (reference, never measurements) |
| `qwen_auto_warm.py` | Fire-and-forget Qwen9B prewarm (must not delay 202) |
| `gemma_residency.py` | Probe whether 26B is already warm |
| `gemma12b_auto_warm.py` | Legacy 12B warm (escape hatch, not product genius) |
| `reading_plane.py` | Detect/wait when OCR/VLM plane is down vs “blank drawing” |
| `pixelrag_doc.py` | Qwen markdown fusion (doc lane), + an Unlimited-OCR baseline **where deployed** — `_document_lane_url` short-circuits the `127.0.0.1:1` off-switch with no network call. A page that LOOPED at t=0 gets ONE re-read off greedy (`FACTORY_DOC_LOOP_RETRY_TEMPERATURE`); both looping keeps the old discard |
| `doc_vision_markdown.py` | Doc-lane markdown helpers / page counts |
| `sketchir_grammar.py` | `response_format json_schema` bounded arrays (stops 152-hole lists) |
| `json_repair.py` | Repair truncated VLM JSON |
| `extraction_record.py` | Per-job raw extract traces (`FACTORY_TRACE`) |
| `rescue_log.py` | Durable log of OCR/VLM rescues |
| `callout_reread.py` | Optional callout zoom OCR (default **OFF**) |
| `note_reread.py` | Optional note/handwriting reread |
| `eud.py` | EUD JSON schema / parse (understanding document; not CAD) |
| `extract_eud.py` | VLM → EUD (Gemma E4B vision). Fuses image + OCR + optional GBrain. `FACTORY_EUD=1`, default **OFF**. Never emits geometry |
| `extract_eud_multipass.py` | EUD 5-pass (views → topology → printed dims → handwriting → deterministic assemble). `FACTORY_EUD_MULTIPASS=1`. Fail-soft per pass |
| `eud_to_sketchir.py` | EUD → SketchIR at the trust boundary |
| `drawing_task_plan.py` | Split a complex sheet into QA tasks |
| `view_crops.py` | Per-view crops (default **OFF**) |
| `part_crops.py` | Crop selected ①; shift OCR bboxes into crop coords |
| `page_extents.py` | Per-page overall size (one part vs many) |
| `ir_self_consistency.py` | Makes an answer agree with itself: `<undeclared>.w/.h/.t` is renamed to the ONE entity it can mean (nothing invented); anything left is reported, never placed |
| `undeclared_features.py` | The other half — a feature the model measured, cut and never declared. One small question back for its centre; the first pass's diameter WINS, an id it did not reference is refused, a centre off the part is refused. `FACTORY_LOCATE_UNDECLARED=0` disables |
| `page_triage.py` | **One look per page** — `{kind, parts_drawn, has_dimensions, shape}`. `triage_pages_verdicts` keeps the RAW answer; `drawing_map` / `parts_drawn_map` / `family_map` are its three views. `shape` is asked in the vocabulary of what is DRAWN, not the pipeline's taxonomy, and `other` maps to nothing rather than a guess. — Qwen answers `{kind, parts_drawn, has_dimensions}` so a page whose text cannot classify it is still classified. Sibling of `page_extents.py`, same small-question discipline. Fail-soft to `None`; `FACTORY_PAGE_TRIAGE=0` disables |
| `drawing_region.py` | Drawing-area vs title-block / border. **NOT WIRED and deliberately kept** — a measured record of three ink approaches that all found the title block (density / connectivity / line length are dead ends). The *page-kind* half of its problem was answered by `page_triage.py` instead; the *cropping* half is still open. Do not delete as dead code |
| `vector_pdf.py` | Exact segments + text runs from vector PDFs |
| `reprojection_masks.py` | §6 silhouette mask vs solid shadow |
| `eng_annotations.py` | Engineering annotation harvest |
| `skill.py` | Loads vision skill markdown into prompts |
| `README.md` | Vision package notes |

## Vision skills — `factory/vision/skills/`

| File | What it does |
|---|---|
| `cad_extraction.md` | Prompt skill: SketchIR v2 extract |
| `engineering_understanding.md` | Prompt skill: EUD / mechanical read (used by `extract_eud.py`) |
| `cad_reverify.md` | Prompt skill: 26B QA — mismatches only, never rewrite spec |
| `doc_genius_markdown.md` | Prompt skill: doc markdown fusion |

## Engineering parser (ink + text, no VLM) — `factory/vision/engineering_parser/`

| File | What it does |
|---|---|
| `__init__.py` | Parser package export |
| `geometry_cv.py` | OpenCV geometry: contours, Hough circles, topology; `measure_corner_radii` (arc fit, not a diagonal step); `detect_parts_on_page` — which contour candidates are **peers**: not a text block · not overlapping · comparable size · **side by side, not stacked** |
| `cv_live.py` | Live CV pass used at merge (circles × OCR mm) |
| `cv_stamp.py` | Stamps `cv_circle_count` on the ingest payload |
| `circles.py` | Circle detection helpers |
| `lines.py` | Line density / frames |
| `ink_faces.py` | Thick-line JIS face = the part; inner circular voids = holes |
| `ink_dimensions.py` | Dimension lines + extension lines → `ink_span`, mm/px |
| `ink_loops.py` | Closed ink loops (outline / pockets) |
| `loop_binding.py` | Bind dimensions to loops |
| `hole_symbols.py` | Drawn ring + centre-cross hole marks (`FACTORY_HOLE_SYMBOLS` default OFF) |
| `dimensions.py` | φ / W×H / t= / chains from OCR text |
| `callout_ocr.py` | Callout-shaped OCR |
| `title_block.py` | Title block: material, part no, rev |
| `material_reread.py` | Title-block zoom so `SPHC 3.2t` is not missed |
| `vertical_text.py` | Vertical JA dimension text |
| `view_segment.py` | View frames (front / side / section) |
| `part_family.py` | plate / disk / shaft / L / hopper / tray |
| `bends.py` | Bend spec from forming evidence |
| `sketch_verdict.py` | Printed geometry vs hand sketch (ink-lane advisory) |
| `preprocess.py` | Raster preprocess before CV |
| `ir_from_cv.py` | CV primitives → IR fragments |

## Vision tests — `factory/vision/tests/` (91 files)

Each file is a behavioural contract (filename = the law).

| File | What it proves |
|---|---|
| `test_a_child_page_gets_the_repair_a_job_gets.py` | A joined child gets the same CAD-J a one-page job gets (`Z曲げ` / `L曲げ` stay formed) |
| `test_a_cropped_part_still_reads_its_sheet.py` | A ① crop still sees sheet notes (`穴は13φ` in the white between plates) |
| `test_a_joined_document_is_verified_too.py` | A multi-part join stamps `verify_report` (joined jobs used to ship with none) |
| `test_a_missing_plate_size_is_not_a_failed_job.py` | No plate size → skip ink lanes, still emit (not `status: failed`) |
| `test_one_sheet_can_draw_several_parts.py` | Two parts on one page are two parts even when `page_count == 1` |
| `test_the_pattern_and_the_bore_meet.py` | Perimeter chains on one child + `13 φ` on another are placed before the join |
| `test_the_picker_keeps_both_the_parts_and_their_labels.py` | Picker lists every modelled body, with the page label the operator reads |
| `test_two_parts_side_by_side_are_two_parts.py` | Two ink parts side by side are two crops, not one outline |
| `test_a_dimensioned_hole_is_a_hole.py` | A dimensioned hole becomes a hole feature |
| `test_a_dimension_is_not_a_list_item.py` | A dimension is not harvested as a BOM line |
| `test_a_worse_read_does_not_replace_a_better_one.py` | VLM may not replace a better Pipeline A IR |
| `test_a_better_read_survives_a_working_vlm.py` | The **other** branch: the model FINISHED and read badly. `_keep_the_better_read` is asked in the public wrapper — the only funnel every exit passes — and a joined document is never swapped for one child's plate |
| `test_a_joined_document_is_repaired_too.py` | A join is offered the repair loop, and a repair that costs a body is refused |
| `test_an_answer_that_names_nothing_is_made_to_agree.py` | `<undeclared>.w/.h/.t` renamed only when ONE candidate exists; a bare `h1` never rebound; nothing ever placed |
| `test_a_feature_the_model_dropped_is_asked_for.py` | The guards on the located-feature re-ask: unreferenced id refused, first pass's Ø wins, centre must be inside the part |
| `test_a_looped_page_is_read_again.py` | A looped page is re-read once off greedy; a clean page never is; both looping keeps the old discard |
| `test_the_shape_family_is_asked_of_the_lane_that_can_see.py` | The translation, the three modes (`off`/`fill`/`on`), and that a disagreement is recorded regardless |
| `test_a_child_part_keeps_its_own_trace.py` | A child gets a real recorder under `{job}/children/<part id>/`, never the parent's file; tracing-off stays off |
| `test_the_model_counts_the_parts_too.py` | The part count is kept and recorded; the veto is OFF, downward-only, and never fires on no opinion |
| `test_a_drawing_is_not_read_by_the_japanese_engine_alone.py` | A drawing page scores `cjk_ratio 0.000` → Latin re-read; a JA covering letter scores 1.000 → left alone |
| `test_the_vision_model_always_gets_a_look.py` | No skip-score anywhere: `FACTORY_PIPELINE_A_MIN_CONF`, `skipped_vlm`, `combined_conf` are absent from the source |
| `test_one_look_says_whether_a_page_is_a_drawing.py` | The triage schema, the `form`-that-draws-a-part case, the disable switch, and fail-soft to `None` |
| `test_a_part_of_a_sheet_does_not_replan_the_sheet.py` | A child crop does not re-run the document-level plan |
| `test_the_skill_forbids_a_dimension_with_no_shape.py` | `cad_extraction.md` rule 5 exists, says what to do instead, and every example in the skill obeys it |
| `test_a_stated_outline_reaches_every_route.py` | Stated outline is on A and VLM routes |
| `test_a_rotated_page_is_still_the_same_drawing.py` | 90/270 rescue still reads the same sheet |
| `test_a_station_names_one_axis_and_the_part_the_other.py` | Chain station vs part axis |
| `test_a_laid_out_hole_is_never_silent.py` | A placed hole cannot vanish without a note |
| `test_a_measured_ring_snaps_to_a_stated_size.py` | Ink Ø snaps to n-φ within 15% |
| `test_a_bore_is_not_the_part.py` | Inner circle is a bore, not the outline |
| `test_a_downed_reading_plane_says_so.py` | Plane outage ≠ blank drawing |
| `test_a_hole_dimension_dies_with_its_hole.py` | Dropping a hole drops its Ø dim |
| `test_a_traced_rectangle_is_not_a_star.py` | Outline trace stays a rectangle |
| `test_a_corner_radius_is_applied_symmetrically.py` | R-callout on both matching corners |
| `test_admitted_holes_land_on_the_stated_chain.py` | Admitted holes sit on the dimension chain |
| `test_the_sheet_says_how_big_the_ink_says_which.py` | OCR size × ink which-hole |
| `test_the_frame_is_not_the_part.py` | Drawing border ≠ outline |
| `test_the_part_is_the_heavy_ink.py` | JIS thick face is the part |
| `test_the_ink_outline_steers_the_cv_part.py` | Ink outline ranks over CV guess |
| `test_the_file_states_its_bores.py` | Vector/PDF stated bores are kept |
| `test_the_fallback_route_locates_slots_too.py` | VLM path still finds 長穴 |
| `test_the_repair_runs_on_every_route.py` | Bolt/PCD repair on A and VLM |
| `test_two_part_counters_agree.py` | ① catalog vs modelled count |
| `test_cv_holes_relax_only_with_evidence.py` | Hough cannot invent holes without evidence |
| `test_cv_live.py` | Live CV merge |
| `test_cv_replaces_only_what_it_outranks.py` | CV cannot overwrite higher-rank Ø |
| `test_ink_holes_pipeline.py` | Pixel marks → mm holes |
| `test_ink_faces.py` | Thick-face outline + inner holes |
| `test_ink_dimensions.py` | Dimension-line spans |
| `test_ink_loops.py` | Closed loops |
| `test_slots_are_fitted_from_the_ink.py` | Slots from ink, not circles |
| `test_slots_held_as_holes_are_a_note_not_a_block.py` | Slot-as-hole is a note |
| `test_hole_symbols.py` | Ring + cross symbols |
| `test_circles.py` | Circle detector |
| `test_circle_profile_holes.py` | Circle-profile vs holes |
| `test_geometry_cv.py` | geometry_cv primitives |
| `test_callout_ocr.py` | Callout OCR |
| `test_callout_reread_wiring.py` | Callout reread switch wiring |
| `test_material_reread.py` | Title-block gauge reread |
| `test_vertical_text.py` | Vertical JA dims |
| `test_view_segment.py` | View frames |
| `test_view_crops.py` | View crops |
| `test_view_crops_labels.py` | Crop labels |
| `test_view_crops_wiring.py` | Crops default OFF / header on |
| `test_part_crops.py` | ① crop + bbox shift |
| `test_part_region_on_a_bordered_sheet.py` | Part region inside a frame |
| `test_page_selection.py` | Page catalog / autoselect |
| `test_pipeline_a_keeps_an_honest_ir.py` | A does not invent geometry |
| `test_pipeline_a_extent_binding.py` | Extent from bands/lines, not largest numbers |
| `test_pipeline_spine.py` | Fugu stage order |
| `test_pipeline_sequence.py` | Stage sequence |
| `test_pipeline_characterization.py` | Characterization harness |
| `test_pipeline_reprojection.py` | Silhouette vs mask |
| `test_feature_cap_wiring.py` | Cap on VLM path, not A |
| `test_sketchir_grammar.py` | Bounded JSON schema |
| `test_qwen9b_grammar_wiring.py` | Qwen extract uses grammar |
| `test_qwen_auto_warm_spark.py` | Prewarm does not block 202 |
| `test_best_of_n_wiring.py` | Best-of-N default N=1 |
| `test_side_view_pipeline.py` | Side view → thickness |
| `test_switches_vision.py` | Vision switches honour header |
| `test_vector_pdf.py` | Vector segments |
| `test_v2_extraction.py` | SketchIR v2 paths/add-cut |
| `test_sketch_verdict.py` | Printed vs hand sketch |
| `test_engineering_parser.py` | Parser integration |
| `test_extraction_record.py` | Trace record written |
| `test_rescue_log.py` | Rescue log |
| `test_reprojection_masks.py` | Mask builder |
| `test_pixelrag_selection.py` | When doc lane runs |
| `test_unlimited_ocr_pages.py` | Unlimited-OCR pages |
| `test_multipass_prefix.py` | Multipass prefix |
| `test_fallback_policy.py` | VLM fallback policy |
| `test_hybrid_fallback.py` | Hybrid fallback |
| `test_disk_fallback.py` | Disk/flange fallback |
| `test_p0_fail_closed.py` | Phase-0 fail-closed |
| `test_trace_instrumentation.py` | Trace stages fire |
| `test_gemma12b_auto_warm.py` | 12B warm hatch |
| `test_gemma_residency.py` | 26B warm probe |
| `test_vision_parse.py` | Vision parse helpers |
| `test_semantic_normalize.py` | Semantic normalize |
| `test_model_policy.py` | Model policy / no cold genius |
| `test_eud.py` | EUD (off by default) |
| `test_drawing_task_plan.py` | QA task plan |
| `test_cad_j_planner.py` | CAD-J next-action |
| `test_pitch_reconciliation_runs_on_both_routes.py` | Pitch-as-coordinate on A and VLM |

Also generated: `vision/.pytest_cache/`, `vision/**/__pycache__/`.

---

# Kernel — `factory/kernel/`

SketchIR, holes, verify, emitters. Steps 11–16. Package: `factory_kernel`. Tests need no GPU.

| File | What it does |
|---|---|
| `pyproject.toml` | `factory_kernel` package |
| `uv.lock` | Locked kernel deps |
| `README.md` | Kernel test commands |
| `factory_kernel.egg-info/` | **Generated** by `uv pip install -e`. `PKG-INFO`, `SOURCES.txt`, `requires.txt`, `top_level.txt`, `dependency_links.txt` — not source |

## `factory_kernel/` — CAD kernel modules

| File | What it does |
|---|---|
| `__init__.py` | Package export |
| `ir.py` | SketchIR pydantic models (entities, ops, features, clarify, metadata) |
| `ir_from_constraints.py` | Constraint graph + ink → first SketchIR (family, extrude, holes placed) |
| `constraint_graph.py` | Nodes = linear/Ø/t ; edges = pitch/offset/equal Ø |
| `dimension_binding.py` | Bind printed numbers to outline bands / dimension lines (`ink_span`) |
| `dimension_chain.py` | Chain stations; contradiction = hard clarify (no silent resize) |
| `ocr_alphabet.py` | JA OCR φ alphabet (`の`, `$`, `％` as φ) |
| `hole_pattern.py` | Parse `n-φ`, `2×3-φ`, キリ/リーマ, 長穴, PCD; `solve_hole_centers`; `expand_pattern_features`. `_STATED_HOLE` reads the drawing's own `穴は13φ` / `5φ穴`; **`_STATED_HOLE_EN`** reads the doc lane's translation of it (`**Hole:** 13 φ`) — the ring stays required, `％` does not cross. `stated_hole_count_in_words` reports a prose count (`12 holes … perimeter`) and is deliberately kept OUT of `_expected_feature_count`, which would build it |
| `perimeter_holes.py` | Words + chains that **sum to a side** locate a rectangular perimeter (count is the guard; no partial place) |
| `ink_holes.py` | Pixel circles + mm/px → millimetre holes; snap Ø to callout; drop glyphs < 1 mm |
| `hole_normalize.py` | Centres into plate frame; pitch ≠ X=pitch; `holes_off_plate` |
| `feature_cap.py` | Cap runaway VLM holes vs `n-φ` (152 → 5); `expected_hole_count` |
| `feature_datums.py` | Feature datums / references |
| `merge.py` | OCR numbers win; orient W×H from ink; gauge vs outline height (cube-bug) |
| `resolve.py` | Evidence rank → ResolvedModel; **per-profile `t=`** (no `max()` across a joined 3.2 / 10 sheet); ADD extrudes only |
| `verify.py` | Hard gates: hole count (counted per distinct MISSING feature — a position AND a radius on `h1` is one hole, not two), off-plate, Ø vs material, topology, bend honesty, path. Soft `holes_described_not_placed` when the sheet describes a pattern in words that could not be placed; `described_holes_note` is the wording for holes located by chain rather than by ink |
| `qa_drawing.py` | Deterministic drawing-parity (not 26B) |
| `cad_j_repair.py` | ≤3 repair loops; **perimeter before hole-count**; bend→L is page-local (`_repair_child_page`); `repair_verifies_better`. A JOINED document is offered the same loop (`_repair_joined_document`) with one extra rule a single part never needs — **a repair may not cost a body** |
| `clarify_policy.py` | Hard vs soft clarify; `blocks_geometry`; unknown codes HARD |
| `standing_notes.py` | Notes that survive a clean run, re-derived from the RECORD rather than carried as text (reseated outline, measured R, unread slot, dropped bend, **`holes_placed_from_description`**) |
| `paths.py` | Path geometry; `path_geometry_invalid` fail-closed |
| `page_catalog.py` | Pages = one part or many; `pages_are_one_part`; `combine_page_irs` keeps per-page `ocr_text` and shares `PAGE_TEXT_CAP` via **`_fair_share`** (each page an even share, short pages donate the rest — truncating the concatenation instead let two crops silence pages 2–3). `page_part_id(page, index)` → `page-01`, `page-01b`, so a page drawing two parts offers two selectable entries |
| `page_report.py` | Per-page ledger (unread sheets stay visible). Records **`kind_source`** (`text` / `looked`) — **upgrade-only**, a look can promote a page to `drawing` and never demote one — and **`parts_drawn`**, the model's own count of the parts on that page, recorded and not acted on (the splitter measures ink) |
| `part_catalog.py` | ①②③ labels; `select_part_text`; locate on page |
| `document_context.py` | Material, t=, qty, name; order-form-with-no-geometry |
| `multi_body.py` | Multiple solids side by side (`keep_all_bodies`); sheet ①② catalog outranks contour split |
| `stock_gauge.py` | `SPHC 3.2t` / grade shorthand is thickness, not outline |
| `arc_relief.py` | Corner R from callout |
| `degenerate_arc.py` | Impossible arc → chord instead of crashing emit |
| `view_fusion.py` | Multi-view correspondences |
| `reproject.py` | Silhouette IoU vs ink mask (advisory) |
| `switches.py` | `FACTORY_*` + per-job `X-Factory-Switches` |
| `best_of_n.py` | Pick among N proposals; `never_worse_than_first` |
| `emit_openscad.py` | SketchIR → `model.scad` (`difference()` hole cuts) |
| `emit_cadquery.py` | SketchIR → `build.py` (B-Rep holes, AP242 prelude) |
| `emit_dxf.py` | SketchIR → `profile.dxf` (`HOLES` layer, unfold) |
| `emit_drawing.py` | 2D drawing emit helpers |
| `emit_support.py` | Shared emit (plan_ops, UnsupportedOp fail-closed) |
| `tolerance.py` | Tolerance table from IR |
| `spec_text.py` | JA/EN extracted spec |
| `instruct.py` | Deterministic copilot IR patch (`POST /instruct`) |
| `engineering_ir.py` | Element-level IR + operator edit stamps |
| `cad_workspace.py` | CAD-J workspace (primitives → constraints → features) |
| `concepts.py` | Named mechanical concepts |
| `orchestrator.py` | Kernel-side stage orchestration helpers |
| `semantic_flow.py` | Semantic feature flow |
| `schema_export.py` | Regen `docs/sketchir.schema.json` from `ir.py` |
| `reasoner.py` | Deterministic reasoner notes |
| `comparator.py` | IR/IR compare (eval / dual path) |
| `dual_path.py` | Expected vs actual dual-path record (inspector) |
| `capability.py` | Capability report fragments |
| `artifacts.py` | Artifact presence helpers |
| `trace.py` | Engineering Trace stage recorder (ADR-0007) |
| `trace_store.py` | Trace on-disk store |
| `trace_report.py` | Trace HTML/JSON report |
| `stage_graph.py` | Stage graph for inspector |

## Engineering review subpackage — `factory_kernel/engineering_review/`

HITL / inspector review layer (not the 18-step emit spine). Flag-gated on FE.

| File | What it does |
|---|---|
| `__init__.py` | Package |
| `model.py` | Review model |
| `orchestrator.py` | Review orchestration |
| `diagnosis.py` | Diagnosis |
| `rules.py` | Review rules |
| `risk.py` | Risk |
| `verdict.py` | Verdict |
| `trust.py` | Trust scores |
| `provenance.py` | Provenance |
| `profile.py` | Profile |
| `propagation.py` | Change propagation |
| `recovery.py` | Recovery |
| `nearmiss.py` | Near-miss |
| `context.py` | Review context |
| `corpus.py` | Review corpus |

## Kernel tests — `factory/kernel/tests/` (131 files)

Contract tests. Filename is the law.

**Holes / patterns / slots**

| File | What it proves |
|---|---|
| `test_hole_normalize.py` | Centres on the plate; pitch ≠ coordinate |
| `test_hole_position_source.py` | Position provenance (cv / pattern) |
| `test_ink_holes.py` | Pixel → mm; no scale → no holes |
| `test_feature_cap.py` | Runaway list capped to n-φ |
| `test_pattern_expansion.py` | `2×3-φ` / bolt_circle expand before cap |
| `test_slot_callouts.py` | 長穴 → slot, not circle |
| `test_drill_callout_holes.py` | `n-6.6キリ` without φ |
| `test_two_hole_callouts.py` | Two distinct n-φ callouts |
| `test_one_hole_counter_not_three.py` | Glyph ① is not three holes |
| `test_a_colon_can_be_a_phi.py` | OCR colon as φ |
| `test_phi_misread_alphabet.py` | `の` / `$` as φ |
| `test_a_pcd_is_not_the_circles_bore.py` | PCD ≠ centre bore |
| `test_bolt_circle_angle.py` | Bolt circle start angle |
| `test_a_located_slot_is_not_a_placed_one.py` | Located ≠ placed |
| `test_a_slot_held_as_a_hole_is_a_note.py` | Slot-as-hole note |
| `test_a_countersink_is_a_hole_for_the_count.py` | Countersink counts as a hole |
| `test_an_inner_circle_is_a_bore.py` | Unused inner circle → through-hole |
| `test_a_coordinate_is_not_a_bore.py` | A coordinate number is not Ø |
| `test_a_pitch_bound_as_a_coordinate.py` | 30 mm pitch is not X=30 |
| `test_a_repair_may_not_discard_located_holes.py` | CAD-J cannot drop located holes |
| `test_a_pattern_stated_in_words_is_still_stated.py` | Prose `12 holes` is a standing note, not a row of invented cuts |
| `test_a_perimeter_pattern_stated_in_words_is_placed.py` | Chains that sum to a side + “3 per side, corners empty” locate 12 holes |
| `test_a_page_the_text_cannot_read_is_still_looked_at.py` | The page ledger takes a verdict from the look, records `kind_source`, and only ever upgrades |
| `test_a_hole_measured_twice_is_still_one_hole.py` | A position AND a radius on `h1` is ONE unmodelled feature, not two |
| `test_a_hole_fits_the_material_it_is_cut_in.py` | Ø vs stock thickness |
| `test_a_hole_must_fit_in_the_part.py` | Hole inside outline |
| `test_tolerance_hole_centers.py` | Hole-centre tolerance table |

**Outline / extent / thickness / family**

| File | What it proves |
|---|---|
| `test_an_outline_fits_the_size_it_states.py` | Outline vs labelled W×H |
| `test_a_plate_is_oriented_by_the_drawing.py` | No 660×495 transpose |
| `test_printed_extent_beats_the_guess.py` | Printed W/H outranks guess |
| `test_labelled_overall.py` | Labelled overall |
| `test_parity_reads_the_labelled_overall.py` | Parity uses labelled overall |
| `test_a_stated_size_outranks_a_measured_one.py` | OCR size > ink measure |
| `test_a_labelled_thickness_is_a_thickness.py` | `t=` / `3.2t` is thickness |
| `test_each_part_keeps_its_own_thickness.py` | Combining pages must not `max()` one part’s t= onto every extrude (Metalman 3.2 vs 10) |
| `test_stock_gauge.py` | Gauge table |
| `test_bare_stock_gauge.py` | Bare gauge token |
| `test_a_grade_shorthand_is_a_gauge.py` | SPHC-style shorthand |
| `test_a_count_is_not_a_thickness_and_a_chain_may_be_a_column.py` | Count ≠ t= |
| `test_flat_sheet_is_not_bent.py` | No bend without forming evidence |
| `test_bend_evidence.py` | Bend only with evidence |
| `test_a_formed_part_is_a_section_times_a_length.py` | L/Z = section × `ℓ=` length; gauge stays in the polygon, not the extrude |
| `test_a_part_shown_flat_says_the_drawing_folds_it.py` | Dropping `sheet_bend` on a join is a standing note, not silent |
| `test_form_detector_keeps_drawings.py` | Order form detector does not kill a drawing |
| `test_part_family_brand_bleed.py` | Brand text ≠ family |
| `test_a_date_stamp_is_not_a_twenty_metre_disk.py` | Date ≠ Ø20000 |
| `test_outline_evidence_gate.py` | Outline evidence rank |
| `test_measured_profile.py` | Measured profile |
| `test_a_fitted_profile_satisfies_its_extent.py` | Fitted path vs extent |
| `test_a_profile_may_not_exclude_its_features.py` | Profile cannot exclude its holes |
| `test_profile_is_shape_blind.py` | Profile ops are shape-blind |
| `test_dangling_op_profile.py` | Dangling op/profile |

**Radius / path / repair**

| File | What it proves |
|---|---|
| `test_a_radius_callout_meets_its_arc.py` | R-callout matches arc |
| `test_a_measured_radius_says_it_was_measured.py` | Measured R provenance |
| `test_chain_stations_and_corner_radius.py` | Chain + corner R |
| `test_a_self_crossing_outline_is_rebuilt.py` | Self-crossing rebuilt |
| `test_a_rebuilt_outline_keeps_its_corners.py` | Rebuild keeps corners |
| `test_a_rebuilt_profile_says_so.py` | Rebuild is a standing note |
| `test_path_geometry_invalid.py` | Invalid path fail-closed |
| `test_arc_chord_repair.py` | Impossible arc → chord |
| `test_an_impossible_arc_never_takes_the_job_down.py` | Arc repair does not fail the job |
| `test_degenerate_arc.py` | Degenerate arc |
| `test_arc_relief.py` | Arc relief |
| `test_arc_relief_gets_its_text.py` | Relief reads its callout |
| `test_cad_j_repair.py` | CAD-J loop |
| `test_a_bend_repair_does_not_delete_the_other_parts.py` | Whole-document bend→L must not collapse a 3-part join to one L |

**Pages / parts / document**

| File | What it proves |
|---|---|
| `test_page_catalog.py` | One part vs many pages |
| `test_page_report.py` | Unread pages stay in the report |
| `test_part_catalog.py` | ①②③ catalog |
| `test_a_joined_document_keeps_what_its_pages_read.py` | Join keeps each page’s `ocr_text` (doc-lane `Z曲げ` must survive) |
| `test_every_page_of_a_joined_document_gets_to_speak.py` | Text budget is shared; later pages are not truncated away |
| `test_the_part_list_names_the_parts_that_were_modelled.py` | Picker lists four modelled bodies, not three pages |
| `test_the_doc_lane_states_the_bore_in_english.py` | `**Hole:** 13 φ` is a stated bore when PaddleOCR garbled `穴は13φ` |
| `test_part_catalog_decimals.py` | Decimal part ids |
| `test_part_locate.py` | Locate ① on the page |
| `test_a_numbered_note_is_not_a_part.py` | Note numbering ≠ ① part |
| `test_a_part_can_be_named_in_words.py` | Named part without ① |
| `test_document_context.py` | Material / t= / form-only |
| `test_multi_body.py` | Combined page IRs |
| `test_side_view_depth.py` | Side view = thickness |
| `test_view_fusion.py` | View fusion |
| `test_a_looping_doc_lane_is_not_a_reading.py` | Looped PixelRAG discarded |
| `test_note_reread.py` | Note reread |
| `test_sheet_truth.py` | Sheet truth helpers |

**Dimensions / merge / resolve / verify**

| File | What it proves |
|---|---|
| `test_dimension_binding.py` | Band/line binding |
| `test_dimension_chain.py` | Chains |
| `test_two_chains_crossed_are_not_two_chains_read.py` | Crossing two pitch chains is a laid-out grid (`chain_grid`), not `margin_pitch_chain` locating every hole |
| `test_dimension_target_missing.py` | Unbound target |
| `test_an_unbindable_target_is_not_a_mismatch.py` | Unbindable ≠ mismatch |
| `test_a_number_bound_to_nothing_is_counted_once.py` | Unbound number counted once |
| `test_a_dotted_diameter_target_resolves.py` | Dotted Ø target |
| `test_a_cutout_dimension_resolves.py` | Cutout dim |
| `test_dimension_source_roundtrip.py` | Provenance round-trip |
| `test_every_provenance_is_valid.py` | All sources in the rank table |
| `test_constraint_graph.py` | Graph build |
| `test_merge.py` | OCR wins; cube-bug |
| `test_ir_resolve.py` | resolve() |
| `test_resolve_edge_preference.py` | Edge preference |
| `test_resolve_reprojection_order.py` | Reproject after resolve |
| `test_verify.py` | Verify gates |
| `test_a_degraded_run_does_not_invent_a_mismatch.py` | Degraded ≠ invented mismatch |
| `test_clarify_policy.py` | Hard vs soft |
| `test_standing_notes_come_from_the_record.py` | Standing notes from IR |
| `test_operator_edit_provenance.py` | Operator dims rank 6 |
| `test_rk01_callout_reading.py` | RK01 callout fixture |
| `test_feature_datums.py` | Datums |
| `test_semantic_flow.py` | Semantic flow |
| `test_semantic_features.py` | Semantic features |
| `test_cutouts_and_scrub.py` | Cutouts / scrub |

**Emit / CAD / trace / switches**

| File | What it proves |
|---|---|
| `test_emit_golden.py` | Golden SCAD bytes vs `tests/fixtures/*.scad` |
| `test_emit_manufacturing.py` | SCAD + CadQuery + DXF same holes |
| `test_emit_drawing.py` | Drawing emit |
| `test_ap242_step.py` | AP242 prelude |
| `test_compile_verify.py` | Syntax-check before sidecar |
| `test_sketchir_v2.py` | v2 paths / add-cut |
| `test_schema_export.py` | Schema export |
| `test_engineering_ir.py` | Engineering IR |
| `test_engineering_trace.py` | Trace recorder |
| `test_engineering_review.py` | Review subpackage |
| `test_spec_text.py` | JA/EN spec |
| `test_tolerance.py` | Tolerance table |
| `test_instruct.py` | Copilot patch |
| `test_designer.py` | Designer brief plumbing |
| `test_skill_qa.py` | Skill QA |
| `test_orchestrator.py` | Kernel orchestrator |
| `test_cad_workspace.py` | CAD-J workspace |
| `test_comparator.py` | IR compare |
| `test_capability.py` | Capability |
| `test_reprojection.py` | Reproject score |
| `test_reprojection_gate_mode.py` | Reproject gate mode |
| `test_switches.py` | Switch parsing |
| `test_switches_are_reachable.py` | Switches reachable from pipeline |
| `test_fallback_complexity.py` | Fallback complexity cap |

## Kernel fixtures — `factory/kernel/tests/fixtures/`

Paired IR JSON + expected OpenSCAD for `test_emit_golden.py`. Each stem is two files:

| File | What it is |
|---|---|
| `simple_rect_2d.json` | IR: rectangle plate |
| `simple_rect_2d.scad` | Expected SCAD for that IR |
| `rect_with_hole_2d.json` | IR: plate + one hole |
| `rect_with_hole_2d.scad` | Expected SCAD |
| `rect_two_holes.json` | IR: plate + two holes |
| `rect_two_holes.scad` | Expected SCAD |
| `plate_with_hole.json` | IR: named plate+hole |
| `plate_with_hole.scad` | Expected SCAD |
| `circle_2d.json` | IR: disk 2D |
| `circle_2d.scad` | Expected SCAD |
| `circle_extrude.json` | IR: extruded disk |
| `circle_extrude.scad` | Expected SCAD |
| `polygon_2d.json` | IR: polygon |
| `polygon_2d.scad` | Expected SCAD |
| `wide_plate.json` | IR: wide plate |
| `wide_plate.scad` | Expected SCAD |
| `tall_block.json` | IR: tall block |
| `tall_block.scad` | Expected SCAD |

Also generated: `kernel/.pytest_cache/` (`v/cache/lastfailed`, `nodeids`), `kernel/**/__pycache__/`.

---

# Sidecars — render / compile / mesh / adapters

| Path | Port | What it does |
|---|---|---|
| `render/server.py` | `:8421` | `POST /render` → `xvfb-run openscad` → `preview.png` + `model.stl` |
| `render/Dockerfile` | | OpenSCAD image (GPL isolated here) |
| `render/README.md` | | Render notes |
| `compile/server.py` | `:8422` | `POST /compile` executes CadQuery `build.py` → STEP AP242/AP214 + metrics |
| `compile/Dockerfile` | | CadQuery/OCCT image |
| `compile/README.md` | | Compile notes |
| `mesh/server.py` | | Optional TRELLIS GLB; fail-soft, never blocks quote |
| `mesh/pyproject.toml` | | Mesh package |
| `adapters/compile_verify.py` | | Syntax-check OpenSCAD/Python before calling sidecars |
| `adapters/mesh_preview.py` | | Mesh-preview HTTP client |
| `adapters/README.md` | | Adapter notes |

---

# Eval — `factory/eval/`

Gates, goldens, synth, STL comparison.

| File | What it does |
|---|---|
| `README.md` | How to run eval |
| `run_eval.py` | IR fixtures → parse + emit |
| `run_sketch_eval.py` | Sketch corpus eval |
| `run_vision_golden.py` | Vision golden |
| `run_stl_gate.py` | Customer drawing+STL IoU gate |
| `phase0_ab.py` | Phase-0 A/B (crops × EUD configs); verdicts from records |
| `run_model_pool_eval.py` | Model-pool eval |
| `run_ai_test_eval.py` | AI-test manifest eval |
| `cad_eval.py` | CAD metrics |
| `factory_bench.py` | Bench entry |
| `bench_metrics.py` | Bench metrics |
| `stl_ground_truth.py` | STL as ground truth |
| `stl_holes.py` | Holes from STL. A measurement **instrument**, run ad hoc — nothing imports it by design (`STL-GATE-ON-THE-BOX-2026-09-05.md` §28.3) |
| `sheet_truth.py` | Sheet truth |
| `eud_accuracy.py` | EUD accuracy |
| `eng_metrics_eval.py` | Engineering metrics |
| `hitl_metrics.py` | HITL metrics |
| `capability_report.py` | Capability report |
| `compare_vlm_benchmark.py` | VLM compare |
| `synth_drawings.py` | Synthetic sheets |
| `sketch_synth.py` | Sketch synth |
| `gen_synth_corpus.py` | Generate synth corpus |
| `gen_eng_corpus.py` | Generate eng corpus |
| `gen_robustness.py` | Robustness gen |
| `make_label_stubs.py` | Label stubs for customer PDFs |
| `build_ai_test_manifest.py` | Manifest builder |
| `export_cad_j_traces.py` | Export CAD-J traces |
| `render_run_report.py` | Render a run report |
| `show_trace.py` | Print a job trace |
| `golden-geometry.schema.json` | Golden geometry schema |

## Eval tests — `factory/eval/tests/`

| File | What it proves |
|---|---|
| `test_phase0_ab.py` | Phase-0 A/B harness |
| `test_geometry_honesty.py` | Honesty metrics |
| `test_synth_drawings.py` | Synth drawings |
| `test_build_ai_test_manifest.py` | Manifest builder |
| `test_stl_ground_truth.py` | STL GT |

## Eval fixtures — `factory/eval/fixtures/`

| File | What it is |
|---|---|
| `ja_phi_disk.json` | JA φ-disk IR |
| `ja_plate_t10.json` | JA plate t=10 |
| `ja_thickness_base.json` | JA thickness-base IR |
| `inch_bracket.json` | Inch bracket |
| `triangle_extrude.json` | Triangle extrude |

## Handwritten-sketch corpus — `eval/corpus/handwritten-sketch/`

Verified Sketch “Run sample” fixtures (PNG + IR).

| File | What it is |
|---|---|
| `manifest.json` | Index of sample id → image + IR paths for Sketch “Run sample” |

**Images** (`images/`):

| File | What it is |
|---|---|
| `simple_rect_2d.png` | Rectangle sketch |
| `rect_with_hole_2d.png` | Plate + one hole |
| `rect_two_holes.png` | Plate + two holes |
| `plate_with_hole.png` | Named plate+hole |
| `circle_2d.png` | Disk |
| `circle_extrude.png` | Extruded disk |
| `polygon_2d.png` | Polygon |
| `wide_plate.png` | Wide plate |
| `tall_block.png` | Tall block |
| `triangle_extrude.png` | Triangle extrude |
| `inch_bracket.png` | Inch bracket |
| `ja_phi_disk.png` | JA φ-disk |
| `ja_plate_t10.png` | JA plate t=10 |
| `ja_thickness_base.png` | JA thickness base |

**IR** (`ir/`) — gold SketchIR the emit/sample path must match:

| File | Pairs with |
|---|---|
| `simple_rect_2d.json` | `simple_rect_2d.png` |
| `rect_with_hole_2d.json` | `rect_with_hole_2d.png` |
| `rect_two_holes.json` | `rect_two_holes.png` |
| `plate_with_hole.json` | `plate_with_hole.png` |
| `circle_2d.json` | `circle_2d.png` |
| `circle_extrude.json` | `circle_extrude.png` |
| `polygon_2d.json` | `polygon_2d.png` |
| `wide_plate.json` | `wide_plate.png` |
| `tall_block.json` | `tall_block.png` |
| `triangle_extrude.json` | `triangle_extrude.png` |
| `inch_bracket.json` | `inch_bracket.png` |
| `ja_phi_disk.json` | `ja_phi_disk.png` |
| `ja_plate_t10.json` | `ja_plate_t10.png` |
| `ja_thickness_base.json` | `ja_thickness_base.png` |

## Customer-golden stubs — `eval/corpus/customer-golden/`

Label stubs for real RFQ PDFs (not full CAD goldens).

| File | What it is |
|---|---|
| `README.md` | How the stubs were made / what they are not |
| `manifest.json` | Index of customer-golden stub ids |

`ir-stub/` (on-disk names; JA filenames may look different under NFC vs NFD):

| Stub file |
|---|
| `008-260702-3095-SK-MH-CAD-008_有限会社 秋山特殊鋼_66140001_0001.json` |
| `013-260303-4586-HT-90210001_0001.json` |
| `023-260625-3835-NAM-CAD-製作依頼(注番2253-001).json` |
| `029-260623-8555-SK-2586_0001.json` |
| `029-260629-8570-SK-029_株式会社  インタ－パック_61660001_0001.json` |
| `054-260302-7031-DUY-DUY-88370001_0001.json` |
| `054-260625-7320-MH-CAD-054_株式会社エーケーアイメタル_58510001_0001.json` |
| `074-260302-7013-DUY-074-大富精機-DUY-88250001_0001.json` |
| `074-260702-7131-NAM-CAD-074_大富精機  株式会社_66870001_0001.json` |
| `097-260710-2233-BIN-097-CAD-■発注書送付_RE_ ご相談・お見積もりフォームからのお問い合わせ.json` |
| `143-260302-5738-NGN-HX-87770001_0001.json` |
| `143-260702-6003-CAD-143_熊谷理機工業　株式会社_66390001_0001.json` |
| `162-260701-940-BIN-162-CAD-162_株式会社 ゴガミ　八潮支店_65430001_0001.json` |
| `179-260302-3634-FD-54070001_0001.json` |
| `182-260302-1823-NAM-88280001_0001.json` |
| `192-260302-792-DUY-192-サンエンジニアリング-DUY-RE_ 見積回答.json` |
| `204-260702-5870-SK-KS-204_株式会社  栄精機製作所_65790001_0001.json` |
| `225-260702-100-KS-225_株式会社　シマタカ_66230001_0001.json` |
| `233-260302-9595-HX-87490001_0001.json` |
| `233-260402-9654-NGN-64350001_0001.json` |
| `233-260409-9671-TN-82730001_0001.json` |
| `233-260519-9688-MH-74630001_0001.json` |
| `272-260625-4190-NAM-HX-CAD-272_坪井電機工業　株式会社_58340001_0001.json` |
| `272-260701-4201-HX-CAD-272_坪井電機工業　株式会社_64280001_0001.json` |
| `378-260624-5913-SK-378_日憲興業  株式会社_56480001_0001.json` |

The 029 Interpack stub on disk uses `インタ－パック` (Windows NFD / dash). NFC `インターパック` is the same file.

| File | What it is |
|---|---|
| `eval/corpus/drawing_truth.json` | Drawing-level truth table |

---

# Benchmark — `factory/benchmark/`

Standalone `shinrai_bench` harness (metrics, datasets, runner). Not the live `:8420` path.

| Path | What it does |
|---|---|
| `README.md` | How to run |
| `.gitignore` | Bench-local ignores |
| `pyproject.toml` | Bench package |
| `uv.lock` | Locked bench deps |
| `shinrai_benchmark.egg-info/` | **Generated** editable-install metadata (`PKG-INFO`, `SOURCES.txt`, `requires.txt`, `top_level.txt`, `entry_points.txt`, `dependency_links.txt`) |
| `config/default.yaml` | Default experiment |
| `config/ws.yaml` | Workstation config |
| `config/vlm-compare.yaml` | VLM compare |
| `config/factory-release.yaml` | Release gate config |
| `docs/ARCHITECTURE.md` | Bench architecture |
| `docs/MIGRATION.md` | Migration notes |
| `scripts/download_datasets.py` | Fetch datasets |
| `scripts/compare_models.py` | Compare models |
| `shinrai_bench/__init__.py` | Package |
| `shinrai_bench/__main__.py` | `python -m shinrai_bench` |
| `shinrai_bench/cli.py` | CLI |
| `shinrai_bench/runner.py` | Runner |
| `shinrai_bench/config.py` | Config load |
| `shinrai_bench/experiment.py` | Experiment |
| `shinrai_bench/records.py` | Records |
| `shinrai_bench/status.py` | Status |
| `shinrai_bench/preflight.py` | Preflight |
| `shinrai_bench/health.py` | Health |
| `shinrai_bench/summary.py` | Summary |
| `shinrai_bench/logging_setup.py` | Logging |
| `shinrai_bench/pipeline/__init__.py` | Pipeline package |
| `shinrai_bench/pipeline/base.py` | Pipeline base |
| `shinrai_bench/pipeline/prediction.py` | Prediction records |
| `shinrai_bench/pipeline/product_bridge.py` | Bridge to live factory API |
| `shinrai_bench/pipeline/stages/__init__.py` | Stages package |
| `shinrai_bench/pipeline/stages/factory.py` | Factory stage |
| `shinrai_bench/pipeline/stages/ocr.py` | OCR stage |
| `shinrai_bench/pipeline/stages/vision_eud.py` | EUD stage |
| `shinrai_bench/metrics/__init__.py` | Metrics package |
| `shinrai_bench/metrics/base.py` | Metric base |
| `shinrai_bench/metrics/geometry_honesty.py` | Honesty metric |
| `shinrai_bench/metrics/geometry_prf.py` | Precision/recall |
| `shinrai_bench/metrics/pipeline_outcome.py` | Pipeline outcome |
| `shinrai_bench/metrics/eud_facets.py` | EUD facets |
| `shinrai_bench/metrics/_v1.py` | Legacy v1 metrics |
| `shinrai_bench/datasets/__init__.py` | Datasets package |
| `shinrai_bench/datasets/base.py` | Dataset base |
| `shinrai_bench/datasets/registry.py` | Registry |
| `shinrai_bench/datasets/adapters/__init__.py` | Adapters package |
| `shinrai_bench/datasets/adapters/prepared.py` | Prepared adapter |
| `shinrai_bench/datasets/adapters/factory_ir.py` | Factory IR adapter |
| `shinrai_bench/datasets/adapters/ai_test_manifest.py` | AI-test manifest adapter |
| `shinrai_bench/reporting/__init__.py` | Reporting package |
| `shinrai_bench/reporting/report.py` | Report |
| `shinrai_bench/schemas/sketchir.schema.json` | Copied schema |

## Benchmark tests — `factory/benchmark/tests/`

| File | What it proves |
|---|---|
| `test_full_pipeline.py` | Bench pipeline stages run |
| `test_migration.py` | Migration notes / adapters |
| `test_contracts.py` | Record/schema contracts |
| `test_metrics.py` | Honesty / PRF / outcome metrics |
| `test_preflight.py` | Preflight |
| `test_reporting.py` | Report builder |
| `test_runner.py` | Runner |
| `test_datasets.py` | Dataset registry / adapters |

---

# Other factory packages

| Path | What it does |
|---|---|
| `datasets/README.md` | Points at `/mnt/e/ai/datasets/factory/` (bulk not in git) |
| `datasets/rag-seed-jobs.json` | Seed jobs for factory_rag |
| `deploy/docker-compose.yml` | Factory API + render + compile fragment |
| `docs/sketchir.schema.json` | Exported SketchIR JSON schema |
| `docs/cad-j-reflection.schema.json` | CAD-J reflection schema |
| `docs/PIPELINE-DEEPDIVE.html` | HTML deepdive |
| `tests/test_factory_vlm_spark.py` | Root-level Spark VLM wiring test |

---

# Frontend CAD — `projects/shinrai/frontend/`

Sketch cockpit, viewport, Review. Steps 1 and 18.

## Pages

| File | What it does |
|---|---|
| `src/app/factory/page.tsx` | `/factory` redirect into product shell |
| `src/app/(shell)/[product]/sketch/page.tsx` | **Sketch** — upload, poll, viewport, Review, Generate design |
| `src/app/(shell)/[product]/sketch/[jobId]/trace/page.tsx` | Engineering Trace viewer |
| `src/app/(shell)/[product]/inspector/page.tsx` | Inspector (strangler, `NEXT_PUBLIC_SHINRAI_FACTORY_INSPECTOR`) |
| `src/app/(shell)/[product]/cases/page.tsx` | RFQ cases list |
| `src/app/(shell)/[product]/cases/[caseId]/page.tsx` | Case detail (`job_id` only) |
| `src/app/(shell)/[product]/quotes/page.tsx` | Quotes (downloads when quote_ready) |
| `src/app/(shell)/[product]/drawings/page.tsx` | Redirect to cases |
| `src/app/api/factory/session/route.ts` | Factory session helper route |

## Factory components — `src/components/factory/`

| File | What it does |
|---|---|
| `FactoryCadViewport.tsx` | Three.js `STLLoader` — **the on-screen 3D** (`model.stl`) |
| `FactoryMeshViewer.tsx` | Optional GLB mesh |
| `FactorySketchToolbar.tsx` | Compact toolbar + status |
| `SketchPipelineDock.tsx` | Live extracting/emitting/rendering dock |
| `FactorySpecPanel.tsx` | Extracted spec (labelled dims) |
| `FactoryClarifyPanel.tsx` | Clarify worklist |
| `FactoryReviewPanels.tsx` | Review / Generate design (PATCH `/ir`) |
| `FactoryValidationPanel.tsx` | HITL validate |
| `FactoryToleranceTable.tsx` | Tolerance table |
| `FactoryProvenancePanel.tsx` | Evidence rank / sources |
| `FactoryTracePanel.tsx` | Trace panel |
| `FactoryEvalPanel.tsx` | Eval / corpus run |
| `FactoryRfqCockpit.tsx` | RFQ cockpit (case ↔ job) |
| `FactoryWorkflow.tsx` | Workflow chrome helpers |

## Inspector (debug, flag-gated) — `src/components/inspector/`

| File | What it does |
|---|---|
| `PipelineFlow.tsx` | Pipeline graph on the inspector canvas |
| `pipelineGraph.ts` | Stage graph data for that flow |
| `StageDetail.tsx` | Selected-stage payload |
| `DrawingPane.tsx` | Source-page pane |
| `ProvenanceExplorer.tsx` | Evidence-rank explorer |
| `EngineeringReview.tsx` | Review-layer panel |
| `PropagationGraph.tsx` | Change-propagation graph |
| `IntelligencePanels.tsx` | Intelligence-programme panels |
| `BenchmarkWorkspace.tsx` | Bench workspace |
| `inspectorClient.ts` | Inspector HTTP client |
| `reviewClient.ts` | Review HTTP client |
| `Inspector.module.css` | Inspector layout styles |

## FE libs

| File | What it does |
|---|---|
| `src/lib/coreClient.ts` | `createFactoryJob`, `waitForFactoryJob` (2 s poll, 30 min), STL/STEP URLs via `agentApiBase()` |
| `src/lib/factoryIr.ts` | SketchIR helpers for the Review form |
| `src/lib/factoryPipeline.ts` | Pipeline stage labels for the dock |
| `src/lib/factoryWorkflow.ts` | JA/EN Sketch chrome copy |
| `src/lib/factorySampleSketches.ts` | Sample picker |
| `src/lib/sketchCopilot.ts` | Copilot `POST /instruct` client |

## FE tests

| File | What it proves |
|---|---|
| `tests/unit/factoryIr.test.mts` | IR helpers / Review mapping |
| `tests/unit/factory_proxy_route.test.mts` | Factory proxy route |

---

# Core BE CAD — `projects/shinrai/BE/`

The only public door. Step 2.

| File | What it does |
|---|---|
| `src/routes/factory.ts` | `requireAuth` + factory product + tenant bind; proxy `/jobs`, STL, STEP, parts, instruct, trace |
| `src/routes/factoryCases.ts` | RFQ cases (stores `job_id`, not CAD) |
| `src/routes/factoryIntelligence.ts` | Intelligence programme routes (flag-gated) |
| `src/lib/factoryCases.ts` | Case store |
| `src/lib/factoryCaseSchema.ts` | Case schema |

Intelligence programme (`src/lib/factoryIntelligence/`, flag-gated, not the 18-step emit spine):

| File | What it does |
|---|---|
| `index.ts` | Package export |
| `types.ts` | Programme types |
| `flag.ts` | Feature flag |
| `pipeline.ts` | Programme pipeline |
| `factoryRuntime.ts` | Runtime handle |
| `executor.ts` | Executor |
| `drawing.ts` | Drawing helpers |
| `qa.ts` | QA helpers |
| `search.ts` | Search |
| `reports.ts` | Reports |
| `recipes.ts` | Recipes |
| `recipeSelect.ts` | Recipe select |
| `workspace.ts` | Workspace |
| `memory.ts` | Memory |
| `recovery.ts` | Recovery |

## BE tests

| File | What it proves |
|---|---|
| `tests/unit/factoryCases.test.mts` | RFQ case store |
| `tests/unit/factoryCaseQuoteGate.test.mts` | Quote gate vs case |
| `tests/unit/factory-intelligence-programme-c.test.mts` | Intelligence programme C |
| `tests/factory-intelligence-programme-c.smoke.mjs` | Intelligence smoke |

---

# Repo docs — `docs/factory/`

Architecture and session notes for CAD. **Not runtime.**

## Living / plan-of-record markdown

| File | What it is |
|---|---|
| `FACTORY-END-TO-END-PIPELINE.md` | **Canonical live map** — the 18 steps as `factory_pipeline.py` / `pipeline_a.py` / `api/main.py` run (2026-09-14) |
| `FACTORY-CAD-WORKING-TREE.md` | **This file** |
| `ARCHITECTURE.md` | Factory architecture (trust table; VLM is Qwen9B `:8009`) |
| `ARCHITECTURE-REVIEW-2026-09-10.md` | Architecture review |
| `CAD-ARCHITECTURE-PLAN-2026-09-05.md` | Plan of record (switches, Phase 0) — sequencing, not the live 18-step map |
| `CAD-J-PLAN.md` | CAD-J workspace plan |
| `CAD-IMPROVEMENT-PLAN-2026-08-28.md` | Improvement plan |
| `CAD-IMPROVEMENT-PLAN-STATUS-2026-09-02.md` | Status vs that plan |
| `PIPELINE.md` | **Historical** 2026-07-18 overview (qwen2.5vl:7b). Do not treat as live. |
| `PIPELINE-DEEPDIVE.md` | **Historical** companion to that overview |
| `PRODUCT.md` | Early product notes (OpenSCAD-only v1 — superseded for emit) |
| `ROADMAP.md` | Factory roadmap slice |
| `EUD-PIPELINE.md` | EUD (off by default) |
| `CV-DETECTION-PIPELINE.md` | CV detection |
| `CV-HOLE-DETECTION-2026-09-10.md` | Hole CV notes |
| `LOOP-CANDIDATE-LANE-SPEC-2026-09-05.md` | Loop-candidate spec |
| `MULTI-LEVEL-CANDIDATES-SPEC-2026-09-05.md` | Multi-level candidates |
| `PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md` | Ink-lane diagnosis |
| `PHASE0-BOX-RUN-2026-09-05.md` | Phase-0 box run |
| `STL-RESCORE-2026-09-04.md` | 0/5 customer STL rescore |
| `STL-GATE-ON-THE-BOX-2026-09-05.md` | STL gate 09-05 |
| `STL-GATE-ON-THE-BOX-2026-09-09.md` | STL gate 09-09 |
| `CUSTOMER-STL-PAIRS-REQUEST-2026-09-05.md` | Ask for more STL pairs |
| `THE-READER-IS-AT-6-OF-10-2026-09-10.md` | Reader score snapshot |
| `SESSION-2026-09-10-WHAT-CHANGED.md` | Session delta |
| `GLOBAL-WORKSPACE-PLAN.md` | Workspace plan |
| `MODEL-POOL-10-RESULTS.md` | Model pool results |
| `factory_rag_architecture_notes.md` | RAG notes |
| `factory_eval_results.md` | Eval results |
| `factory_benchmark_framework.md` | Bench framework notes |

## Phase-0 probe dumps (temporary / measurement artifacts)

Not production code. Kept as evidence of box runs. **Every file on disk is listed.**

### `phase0-2026-09-05/` — 69 files

**Probe scripts (what they measured)**

| File | What it does |
|---|---|
| `container_run.py` | Run a drawing through the container pipeline |
| `ink_extent_gate.py` | Extent-from-ink gate |
| `outline_survey.py` | Survey which outline lane wins |
| `dimline_probe.py` | Dimension-line detection probe |
| `dpi_probe.py` | Render-DPI probe |
| `hough_tune.py` | Hough circle parameter sweep |
| `hole_lane_effect.py` | Face vs symbol vs Hough effect |
| `seal_sweep.py` | Thick-face seal sweep |
| `vertical_probe.py` | Vertical text probe |
| `wxh_probe.py` | W×H binding probe |
| `trace_1150.py` | Trace why 1150 bound/unbound |
| `why_pa_loses.py` | Why Pipeline A lost a sheet |
| `why_unbound.py` | Why a number stayed unbound |
| `grammar_probe.py` | JSON-schema grammar probe |
| `ink_survey.py` | Ink-face survey |
| `vector_survey2.py` | Vector-PDF survey |
| `face_floor.py` | Face-area floor |
| `spread_corpus.py` | Spread corpus stats |
| `angle_conc.py` | Angle/concurrency probe |
| `runlen_sweep.py` | Run-length thick-line sweep |
| `reason_tally.py` | Tally pipeline-exit reasons |
| `kernel_sweep.py` | Kernel switch sweep |
| `closure_diag.py` | Outline closure diagnosis |
| `stroke_proto.py` | Stroke-width prototype |
| `fullink_proto.py` | Full-ink outline prototype |
| `sketch_proto.py` | Sketch-outline prototype |
| `loop_candidate_proto.py` | Loop-candidate prototype |
| `loop_gates.py` | Loop-candidate gates |
| `loop_vs_truth.py` | Loop vs labelled truth |
| `tree_proto.py` | Add/cut tree prototype |
| `gate3_bound.py` | Gate-3 bound probe |
| `overlay.py` | Debug overlay renderer |

**JSON results**

| File | What it is |
|---|---|
| `container_run.json` | First container run |
| `container_run_final.json` | Final container run |
| `container_run_callout_fix.json` | After callout fix |
| `container_run_qwen9b_cpu.json` | Qwen9B CPU run |
| `ink_extent_gate.json` | Baseline extent gate |
| `ink_extent_gate_after.json` | After ink-lane change |
| `ink_extent_gate_bare.json` | Bare (no OCR) |
| `ink_extent_gate_callout_fix.json` | After callout fix |
| `ink_extent_gate_dimlines.json` | Dimension-line variant |
| `ink_extent_gate_partner.json` | Partner-sheet variant |
| `ink_extent_gate_production_ocr.json` | Production OCR |
| `ink_extent_gate_vertical.json` | Vertical-text variant |
| `outline_survey.json` | Outline survey results |
| `dimline_probe.json` | Dim-line probe results |
| `dpi_sweep.json` | DPI sweep results |
| `vertical.json` | Vertical probe results |
| `grammar_probe_base.json` | Grammar, no crops |
| `grammar_probe_crops.json` | Grammar with crops |
| `ink_survey.json` | Ink survey results |
| `vector_survey2.json` | Vector survey results |
| `spread_corpus.json` | Corpus spread stats |
| `loop_gates2.json` | Second loop-gate run |
| `gate3_bound2.json` | Bound iteration 2 |
| `gate3_bound3.json` | Bound iteration 3 |
| `gate3_bound4.json` | Bound iteration 4 |
| `gate3_bound5.json` | Bound iteration 5 |
| `complex1-job-ir.json` | Complex-1 job IR snapshot |
| `complex1-vlm-response.json` | Complex-1 VLM raw JSON |

**Diagnostic PNGs (what the ink/CV actually saw)**

| File | What it shows |
|---|---|
| `ring-unsealed-splits-the-annulus.png` | Unsealed ring splits the bore from the disk |
| `ring-thick-mask-dashed-arcs.png` | Thick mask treating dashed arcs as wall |
| `ring-fullink-finds-the-bore.png` | Full-ink lane finds the centre bore |
| `ring-loop-candidate-finds-the-part.png` | Loop-candidate finds the part outline |
| `182-form-border-read-as-the-part.png` | Title-block / form border mistaken for the part |
| `182-drawing-area-swallows-the-part.png` | Drawing-area box swallowing the part |
| `182-recursion-finds-the-plate-and-side-view.png` | Recursion finding plate + side view |
| `complex1-dimension-chains-inside-the-plate.png` | Dimension chains inside the plate |
| `complex1-hole-marks-matched.png` | Hole marks matched on complex-1 |

### `phase0-2026-09-09/` — 10 files (STL gate reports + logs)

| File | What it is |
|---|---|
| `stl_gate_report-20260907-225359.json` | STL gate 07-Sep 22:53 |
| `gate-20260907-225359.log` | That run’s log |
| `stl_gate_report-20260909-082911.json` | STL gate 09-Sep 08:29 |
| `gate-20260909-082911.log` | That run’s log |
| `stl_gate_report-20260909-231743-ocr-alive.json` | After OCR came back |
| `gate-20260909-231743-ocr-alive.log` | That run’s log |
| `stl_gate_report-20260909-234911-all-fixes.json` | All-fixes run |
| `gate-20260909-234911-all-fixes.log` | That run’s log |
| `stl_gate_report-20260910-001503-gauge-fix.json` | Gauge-fix run |
| `gate-20260910-001503-gauge-fix.log` | That run’s log |

### `phase0-2026-09-10/` — 5 files

| File | What it is |
|---|---|
| `stl_gate_report-20260910-074635.json` | Morning STL gate |
| `gate-20260910-074635-two-verdicts.log` | Two-verdict log |
| `gate-20260910-014251-all-fixes.log` | Overnight all-fixes log |
| `stl_gate_report-20260910-201144.json` | Evening STL gate (note lane) |
| `gate-20260910-201144-note-lane.log` | Note-lane log |

---

# Ops CAD scripts — `ops/`

Bring-up, eval, and VLM launchers. One-off `_tmp-*.sh` helpers may still sit in `ops/` from H200 bring-up; probe dumps (`_tmp-*.json` / `.log`) are not kept.

| File | What it does |
|---|---|
| `factory-cad-up.sh` | Start CAD sidecars locally |
| `ws-factory-workflow-verify.sh` | WS workflow verify |
| `ws-factory-sketch-verify.sh` | Sketch verify |
| `ws-factory-pdf-smoke.sh` | PDF smoke |
| `ws-factory-mfg-smoke.sh` | Manufacturing emit smoke |
| `ws-factory-pixelrag-test.sh` | PixelRAG test |
| `ws-factory-pixelrag-tier-eval.sh` | Tier API eval |
| `ws-factory-full-eval.sh` | Full eval |
| `ws-factory-complex-eval.sh` | Complex tier |
| `ws-factory-qwen9b-full-eval.sh` | Qwen9B eval |
| `ws-factory-corpus-e2e.sh` | Corpus e2e |
| `ws-factory-corpus-ingest.sh` | Corpus ingest |
| `ws-factory-datasets-fetch.sh` | Fetch datasets |
| `ws-factory-bench-v2.sh` | Bench v2 |
| `ws-factory-vlm-benchmark.sh` | VLM benchmark |
| `ws-factory-vlm-benchmark-bc.sh` | VLM benchmark BC |
| `ws-factory-vision-abc.sh` | Vision A/B/C |
| `ws-factory-vision-12b.sh` | 12B vision escape hatch |
| `ws-factory-model-pool.sh` | Model pool |
| `ws-factory-ernie-setup.sh` | Ernie setup |
| `ws-factory-genie-setup.sh` | Genie setup |
| `ws-factory-mesh-setup.sh` | Mesh sidecar |
| `ws-factory-mail-orphans.sh` | Mail orphan cleanup |
| `ws-verify-factory-agent.sh` | Factory agent verify |
| `ws-factory-open-design-deploy.sh` | Open Design deploy (historical SKU) |
| `ws-factory-open-design-backup.sh` | Open Design backup |
| `h200-spark-factory-vlm-bringup.sh` | H200 factory-vlm |
| `h200-spark-enable-factory-vision-12b.sh` | Enable 12B on Spark |
| `browser-factory-tier-verify.mjs` | Browser tier gate |
| `laptop-factory-integration-up.sh` | Laptop integration up |
| `laptop-factory-integration-prove.ts` | Laptop prove |
| `laptop-factory-cutover-up.sh` | Cutover up |
| `laptop-factory-cutover-prove.ts` | Cutover prove |
| `phase0-box/factory.env` | Phase-0 box env (no secrets in git if followed) |
| `phase0-box/README.md` | How to run the Phase-0 box gate |
| `phase0-box/compose.override.yml` | Compose override for the box run |
| `phase0-box/run_gate.sh` | STL / Phase-0 gate launcher |
| `phase0-box/start_ocr_ingest.sh` | Start OCR+ingest on the box |
| `phase0-box/start_vlm_native.sh` | Start native VLM on the box |
| `tests/laptop-factory-cad.test.mjs` | Laptop CAD contract tests |
| `tests/laptop-factory-integration.test.mjs` | Laptop Factory integration tests |

---

# Lab-only VLM probes — removed

Nine `ops/_tmp-*.sh` one-offs (`_tmp-factory-vlm-*`, `_tmp-h200-correct.sh`) are gone. Each
said so in its own header — *"Lab-only Factory VLM prove script (H200). Not a product gate."*,
*"One-shot H200 correction"* — and each targeted the H200 through `SHINRAI_SPARK_TOKEN` and a
checkout path (`$HOME/ansh/shinrai/shinrai_new`) that no longer exists. SSH access to that box
has expired; the model plane runs on the GPU box behind the tunnel now
(`ops/shinrai-laptop-plane-up.sh`). Nothing in the repo called them but this table.

The gates that replaced them are real and still here: `ops/tests/laptop-factory-cad.test.mjs`,
`ops/laptop-factory-cutover-prove.ts`, and `ops/phase0-box/run_gate.sh`.

---

# Scratch job dump — removed

`.tmp-latest-job/` was a local Metalman / from-IR dump (PDF, page PNGs, IR, SCAD). It is not shipped and is gitignored. Recreate from a live job dir under `FACTORY_DATA_DIR` if you need those artifacts again.

---

# Generated caches (every CAD pytest run)

These are **temporary bytecode**, not source. They exist on this checkout:

| Path | What it is |
|---|---|
| `factory/.pytest_cache/` | Root pytest cache |
| `factory/api/.pytest_cache/` | API lastfailed / nodeids |
| `factory/kernel/.pytest_cache/` | Kernel lastfailed / nodeids |
| `factory/vision/.pytest_cache/` | Vision lastfailed / nodeids |
| `factory/eval/.pytest_cache/` | Eval lastfailed / nodeids |
| `factory/**/__pycache__/*.pyc` | CPython 3.14 bytecode for every `.py` (e.g. `cad_j_repair.cpython-314.pyc`) |
| `factory/**/tests/__pycache__/*pytest*.pyc` | Pytest-rewritten test bytecode |

`.gitignore` already ignores `__pycache__/` and `*.pyc`; `.pytest_cache` may still show up in `git status` as untracked.

---

# Runtime data (not in this repo tree)

Created when `:8420` runs:

| Path | What it is |
|---|---|
| `FACTORY_DATA_DIR/<32-hex-uuid>/` | Per-job dir: source file, page PNGs, `job.json`, `ir.json`, `model.scad`, `build.py`, `profile.dxf`, `model.stl`, `preview.png`, `model.step`, `trace/` |
| Ingest `:8209` | PaddleOCR-jpn + PDF render |
| Qwen `:8009` / factory-vlm | Extract + PixelRAG |
| E4B `:8004` | Conductor plan only |
| Gemma 26B `:8003` | QA look-only (must already be warm) |

---

# Canvas (Cursor UI, not the product)

`canvases/factory-cad-system-architecture.canvas.tsx` — companion UI for the 18-step architecture (tabs: flow, I/O, models, kernel, emit). Not imported by Sketch.

---

# How this maps to the 18 steps

| Steps | Directories |
|---|---|
| 1 | `frontend/.../sketch/page.tsx`, `coreClient.ts` |
| 2 | `BE/src/routes/factory.ts` |
| 3 | `factory/api/main.py` `POST /jobs` |
| 4 | `api/main.py` `_image_paths_for_job` + ingest render |
| 5 | `vision/factory_ocr.py`, `reading_plane.py`, `engineering_parser/cv_stamp.py` |
| 6 | `kernel/.../page_catalog.py`, `page_report.py`, `multi_body.py`, `vision/factory_pipeline.py` (`_repair_child_page`, `_place_described_holes`) |
| 7 | `vision/factory_conductor.py`, `part_crops.py`, `kernel/.../part_catalog.py`, `document_context.py` |
| 8 | `vision/pixelrag_doc.py`, `doc_vision_markdown.py` |
| 9 | `vision/pipeline_a.py`, `dispatch.py`, `engineering_parser/` |
| 10 | `ink_faces.py`, `ink_dimensions.py`, `hole_symbols.py`, `kernel/.../ink_holes.py`, `vector_pdf.py` |
| 11 | `constraint_graph.py`, `hole_pattern.py`, `perimeter_holes.py`, `ir_from_constraints.py` |
| 12 | `merge.py`, `cv_live.py`, `pipeline_a.py` (verify; then Qwen always) |
| 13 | `extract_sketch*.py`, `sketchir_grammar.py`, `qwen_auto_warm.py` |
| 14 | `feature_cap.py`, `hole_normalize.py`, `merge.py` |
| 15 | `verify.py`, `cad_j_repair.py`, `qa_review.py`, `standing_notes.py` |
| 16 | `emit_openscad.py`, `emit_cadquery.py`, `emit_dxf.py`, `resolve.py` |
| 17 | `render/server.py`, `compile/server.py` |
| 18 | `FactoryCadViewport.tsx`, `api/main.py` readiness |
