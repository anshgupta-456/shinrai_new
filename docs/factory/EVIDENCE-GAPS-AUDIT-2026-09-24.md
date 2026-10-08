# Factory CAD — where weak evidence reaches `quote_ready`: problems and solutions

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-24** · Status: **all 45 issues addressed in the working tree (not committed).** The last 14 (and K3's flag) were made WITHOUT a corpus run at the founder's direction — they change which value wins, so a sweep comparing geometry against the last baseline is owed before release.

## Fix status

| Issue | State | What changed |
|---|---|---|
| **A1** finalize erases flags | ✅ fixed | `standing_notes` re-derives `hole_position` (laid-out holes), `pcd_inferred`, `hole_count_overrun`, `gauge_unread`, `material_thickness_conflict`, `thickness_from_size_note`, `chain_sum_mismatch`, `arc_relief_applied`, `multi_body_split`, `pages_modelled` and `multi_part_autoselected` from records on the IR. New records written by `_apply_stock_gauge` (`gauge_unread`), the VLM circle solver (`pcd_inferred`) and `feature_cap` (cumulative `feature_cap_overrun`). The "confirm this value" notes are answered by `metadata.operator_confirmed`; `multi_part_autoselected` is answered only by selecting the part. |
| A1 (found while fixing) | ✅ fixed | `_refresh_verify_on_operator_ir` returned **before verifying** whenever the IR carried any note, because `parse_sketch_ir` reports not-ok for any clarify. So the jobs that had a note reached readiness with no verify report. It now returns early only when the IR will not parse. |
| **G1** part scope on two exits only | ✅ fixed | `_PART_SCOPE` context variable set in the body, stamped in the public wrapper after `_keep_the_better_read` (skipping joined documents); the OCR fallback now passes `autoselected`; `metadata.part_selected_by` records pipeline vs operator. |
| **A2** "do not quote" warnings | ✅ fixed | `holes_described_not_placed`, `slot_length_note`, `hole_position` warnings are copied into the worklist at commit (not when the operator confirmed). |
| **A3** OCR-only model quoted | ✅ fixed | Both OCR-fallback builders write `ocr_only_fallback`; a `vision_degraded` standing note is derived from it, not from the `vision_degraded` flag (the grounded Pipeline A route sets that flag too, and E1 pops it). Answered only by `/validate`. The dead `_QUOTE_CRITICAL_CODES` entries are left in place. |
| **A4** `/validate` forces quote_ready | ✅ fixed | Override removed; `_finalize_readiness(hitl_validated=True)` treats soft notes as answered and nothing else. |
| **A6** stale STL/STEP | ✅ fixed | `model.stl` / `model.step` removed and `step_available` reset before re-render; a failed STEP download clears it; `preview_unavailable:` / `step_compile_unavailable:` errors block quote_ready. |
| **K1** VLM-placed holes silent | ✅ fixed | `standing_notes` reports `vlm_proposed` holes under `hole_position` (kept out of `LAID_OUT_POSITION_SOURCES`, which the repair lane also uses). |
| **B1** inner circle → bore labelled `read` | ✅ fixed | `promote_inner_circles_to_holes(position_source=…)`; the VLM routes pass `vlm_proposed`; a circle concentric with the outline or built by merge from OCR (`ocr_*`) stays `read`. The normalizer drops any `position_source` the model wrote itself, and the circle-diameter back-fill no longer borrows another feature's diameter. |
| **B2** expanded VLM patterns labelled `read` | ✅ fixed | `expand_pattern_features(ocr_text=…)` labels holes `read` only when the printed callouts give the same count and P.C.D. or pitch; otherwise `vlm_proposed` (or `pitch_centred` for a centred row). The pinned test now supplies the printed P.C.D. it assumed. |
| **B3** VLM slots / windows without provenance | ✅ fixed | Semantic features get forced `status: proposed`, `source: vlm`, `position_source: vlm_proposed`; `RectCutoutFeature` gained `position_source` (shared `PositionSource` alias; schema regenerated); `slot_position` reports model-placed slots and windows. |
| **E1** OCR bolt repair turns plates into flanges | ✅ fixed | One helper, `family_for_bolt_repair` / `disk_outline_present`, at all three sites: UNKNOWN becomes `disk` only on a circle outline. An inferred P.C.D. places `callout_layout` holes and keeps its flags; `vision_degraded` is no longer popped. |
| **E2** forced bend repair at commit | ✅ fixed | Skipped when `operator_confirmed`; the flat IR's metadata is kept underneath the rebuilt L; `bend_repair_dropped_features` recorded and reported. Not routed through `repair_verifies_better` yet. |
| **E5** one stray hole re-lays every hole | ✅ fixed | All-outside keeps the old behaviour; otherwise only outside holes that are not `read` / `margin_pitch_chain` / `pitch_centred` are re-laid, and the moved count is reported. |
| **C1** VLM thickness vouches for itself | ✅ fixed | `resolve_authoritative_thickness(trusted_only=True)` in the fabrication guard; the size-note re-read clears the stale flag it supersedes. |
| **C2** VLM `.t` beats OCR gauge at commit | ✅ fixed | Single-body plates prefer the read thickness (operator › ink › OCR callout › sheet gauge) over a proposed one, and always record `thickness_conflict_commit` → `thickness_conflict` note. Joined sheets keep per-part gauges. |
| **C4** designer brief overwrites | ✅ fixed | Fills missing Ø only (recorded as `hole_size_unread`), no truncation of VLM holes, no thickness overwrite when a gauge was read, fabrication guard re-run after fusion. |
| **A5** final verify reads 4000 chars | ✅ fixed | `merge.stamp_ocr_text` keeps `metadata.ocr_text` capped and adds `ocr_text_full` when longer, at every main stamping site (main route, `finalize_verified`, merge, Pipeline A) and for joins (each page's whole text, labelled). `_ocr_text_from_ir_meta` prefers it, and every API reader now goes through it; the joined-document verify reads it too; the bend repair carries it. |
| **K3** doc lane mixed into OCR | ✅ fixed (flag) | The merge records `ocr_only_text`, `text_sources` and `extent_label_source`, and when the OCR and the doc lane state different thicknesses or overall sizes (>5 %) writes `ocr_doclane_conflict` → note. The miners still read both — on a garbled fax the doc lane is the only reader of the hole size — so which stream wins is unchanged; the disagreement is no longer silent. |
| **G6** page-id selections unreadable | ✅ fixed | A `page-NN` / `page-NNb` selection skips the ①②-only text lookup; when the page draws several parts the chosen one is cropped (padded, midline-clamped) and read as a child with its own OCR and the page's text as sheet notes, stamped `part_selected_by: operator`. Not exercised end to end here (needs the OCR plane). |
| **D1** equal-rank disagreement hidden | ✅ fixed (record + note) | `_pick_edge` records `edge_conflicts` when the top rank holds values from different sources >2 % apart; `dimension_source_conflict` note. Which value wins is unchanged. |
| **D6** slot `.w/.h` renamed onto the plate | ✅ fixed | `rebind_attribute_targets` leaves an undeclared root alone when it is cut or has a position attribute. |
| **D7** extent vs scale only a note string | ✅ fixed | `extent_scale_disagreement` note beyond 10 %, not when the scale came from unverified spans. |
| **E3** repairs drop features silently | ✅ fixed | `repair_unbuildable_geometry` records `features_dropped_by_repair` → note. Acceptance itself unchanged. |
| **E4** unrelated operators run on an open gate | ✅ fixed | `repair_ir_from_verify(skip=…)`; the unbuildable path skips `hole_count` / `dimension_match`; `cad_j_repair.applied` records what ran. |
| **E6** cap judges containment on the first rect | ✅ fixed | Containment skipped when several add bodies exist; outside drops recorded as `feature_cap_dropped` → `hole_dropped_by_cap` note (impossible/duplicate drops are not). |
| **E7** equal bolt hole made a "bore" | ✅ fixed | Only a centre the model wrote may be a bore, and it must be larger than the other holes. |
| **C5** bend repair defaults unrecorded | ✅ fixed (partly) | Radius read only from `内R` / `曲げR` / a standalone uppercase `R`; assumed values listed; an assumed gauge is a fabricated dimension; assumed radius/legs → `bend_assumed` note. Z/U-bend decline **not** done (it reverses a measured win — founder call). |
| **A7** round-trips trust the client | ✅ fixed | `restore_machine_provenance` in `_accept_finalize_mutation` (PATCH `/ir`, `/instruct`): an unmoved feature gets its stored `position_source` back, dropped evidence metadata is restored (never the stale verify report). Not in the shared finalize, where `job.ir` can be a previous extraction. |
| **A8** QA outage reads as a pass | ✅ fixed | `qa_review.qa_answered()`; an unanswered QA is recorded `unavailable`, not `consistent: True` (still fail-soft); `qa_mismatch` and required-`qa_unavailable` notes derived from `metadata.qa_reverify`. |
| **G2** join counts parts with no body | ✅ fixed | A page counts only after contributing a body; `parts_without_body` → `part_not_modelled` note; children's evidence records carried into the join; the pipeline's own re-stamp of `pages_modelled` and part count now respects it. |
| **G3** callouts as part markers; unlocated part | ✅ fixed (part) | `_NOT_A_MARKER` rejects `2-φ6`, `2.3`, `1:1`, `2x3`, `4φ9`; an unlocated selected part stamps `part_scope: whole_page` → `part_not_located` note. The notes-list-as-catalog case is not done. |
| **K2** VLM ranks equal to the print | ✅ fixed | `_EVIDENCE_RANK["vlm"] = 4` (below `ocr_callout` / `ink_span`, beside `ocr_positioned` / `cv`). |
| **C3** thinnest t-token wins | ✅ fixed | `sheet_thickness_candidates` tiers material › bare › fallback; `sheet_thickness_candidates` recorded; two gauges in the winning tier → `gauge_conflict` note. |
| **D2** doc-lane overall overwrites silently | ✅ fixed (flag) | When the label is doc-lane-only and overwrote a model size >5 % different → `extent_label_conflict` note. Ranking unchanged (the label is also how 407-HX got its right extent). |
| **D3** hole Ø by list order | ✅ fixed | A later diameter replaces one only with evidence at least as strong. |
| **D4** OCR φ corrects one hole | ✅ fixed | Every hole within the match band of exactly one stated size is snapped; holes matching none → `hole_diameter_unread`. |
| **D5** backfilled extent balloted as `vlm` | ✅ fixed | The normalizer records `extent_backfilled`; the merge ballots it as `extent_guess`. |
| **B4** chain row centred and labelled `read` | ✅ fixed | Labelled `margin_pitch_chain`; outline growth → `outline_grown_from_stated_length` note. |
| **F1** revolve on a plate | ✅ fixed (narrow) | Hard `topology_mismatch` when a revolve meets bend evidence in the text (a formed sheet part cannot be turned). Plate words alone are not the test — flanges carry them. |
| **F2** polygon + extrude = formed | ✅ fixed | `_is_flat_polygon_blank` (polygon extruded ≤ 12 mm, no bend record) lets `bend_geometry` fire in verify and in the API refresh. |
| **F3** family disagreement unread | ✅ fixed (flag) | `part_family_disputed` when the look says formed/round and the built solid is not. The look still changes nothing. |
| **G4** part-count disagreement recorded in one case | ✅ fixed (record) | A lone page the model says draws ≥ 2 parts, where the ink found none, is now recorded. Not acted on. |
| **G5** pages shown to the VLM unrecorded | ✅ fixed (record) | `vision_pages {shown, of, dropped}` observed on every multi-page run. |
| **K4** no evidence metric | ✅ fixed (record) | `metadata.evidence` (text chars, OCR/doc-lane split, located/laid-out/VLM holes, fabricated dims, standing notes, `evidence_score`). Gates nothing until a threshold is measured. |
| **K5** ink/print Ø disagreement a lane note | ✅ fixed | The ink record keeps each hole's size and source (`measured`); an ink-measured hole matching no stated size → `diameter_conflict`. |

Gates after every fix above (final run): kernel **1616** (was 1543), vision **990** (was 963 + 2 async tests that need
`--with pytest-asyncio`), api **36** (was 16), **zero failures, zero skips**, `git diff --check` clean.

Closed in the last pass: **K3** (OCR vs doc-lane disagreement flagged), **G3** notes lists (a numbered block under
注意事項 / 注記 / 備考 / Notes is not a part catalog), **C5** Z/U/hat forms (still built as one L, with a
`bend_form_mismatch` note), **E2** acceptance (the commit-point bend rebuild is kept only when it verifies better —
an L that would lose the sheet's called-out holes is now rejected, as the pipeline's own loop already did).
Not done, by choice: the structural `position_source` default change (every hole-building path is now stamped
explicitly instead), and the dead `_QUOTE_CRITICAL_CODES` entries (harmless — standing notes now block). One existing test
(`test_the_model_counts_the_parts_too`) was adjusted for G4's second recording site; its intent — the disagreement is
recorded whether or not the veto is on — is kept and now checked at both sites.
Mutation checks: the early-return fix and the derived-notes fix were each reverted once and their tests went red.

Found while fixing (not in the original audit): `_refresh_verify_on_operator_ir` skipped verify for any IR carrying a
note (above); the designer's fabrication re-check was first wired with a positional argument that raised `TypeError`
into a silent `except` — caught by its test.

Expected corpus effect: every job with laid-out or VLM-placed holes or windows, an unread or conflicting gauge, a
corrected chain, an inferred P.C.D., a capped runaway, an autoselected part, a multi-part join, a designer-sized hole
or an OCR-only model moves from `quote_ready` to `review_required` until the operator confirms or selects. On the
VLM route that is most jobs with holes. Not yet measured on the corpus.

### Corpus sweep 2026-09-24 — partial (2 of 11), and what it found

The sweep stopped after two drawings when the session ended, and the model plane was down afterwards. Nothing was
SUSPECT (no plane drop during either job).

| Drawing | 2026-09-15 | Now | Geometry against the sheet |
|---|---|---|---|
| bin596 | 1.0 | 1.0, `review_required` | One hole, placed on the midline by the pipeline; `hole_position` now survives to the end (A1), so it no longer ships `quote_ready`. |
| ngn143 | 1.0 | 0.0, `review_required` | 2 pages, 4 parts drawn (㉘ 408×260 panel with 8-φ4.5, φ22.3 and 4 windows · ㉚ L angle 30×94, 20 flange · ㉛ 65×45 plate · ㉜ φ50 disk, 4-φ3.5 on P.C.D. 40). Modelled: the panel outline and gauge right, but 2 ink-measured holes (φ18.92 ≈ the φ22.3, and a φ117.94 that is not on the part) · ㉚ as a **4.5 × 3 L** with its holes deleted (below) · ㉛ right in size and holes, positions `pitch_centred` · ㉜ absent. All six notes are true. The 2026-09-23 run of the same file was wrong differently (8 φ4.5 on a P.C.D. that is not on the panel). |

**E8 — fixed: a bend repair that could not read the legs built an L from the drill sizes.** On ngn143 page 2 the
vision model read the angle as 30 × 94 with three holes. `_infer_bend_meta_from_ocr` found no legs and returned
`None`, and `_repair_bend_to_l_profile` carried on: the constraint graph's no-bend path takes the two largest linears
with no floor, and the only linears left were `3mm` and `4.5mm` from the hole callouts. The part became a 4.5 × 3
section extruded 40, its three holes were deleted, and the repair was accepted because it verified better (E3's
`features_dropped_by_repair` note did fire). Fix: the repair declines when no legs were read; the flat part stays and
`bend_geometry` keeps saying it should be formed. Test `kernel/tests/test_hole_sizes_are_not_legs.py` (reverting
the guard turns it red). The API test of an accepted rebuild had passed on the same defect — its text stated only
`ℓ=500` and an unlabelled height, so the bar's length became a leg — and now states its legs.

**Found on the way, not changed (each changes what the parser reads on every drawing, so each needs a measured run):**

* **P1 — the business-form guard fires on real drawings.** `parse_ocr_dimensions` skips every bare number when
  `_BUSINESS_FORM_RE` matches, and that pattern contains `No\.?` case-insensitively (so `Notes`, `normal`, `none`)
  and `株式会社` / `FAX` (every Japanese title block and every fax header). On ngn143 page 2 it dropped 94, 30, 34 and
  16 and kept only the two `mm`-suffixed drill sizes. A drawing's unlabelled extents survive today only when the doc
  lane happened to write `mm` after them.
* **P2 — a hole size written with `mm` parses as a linear.** `3mm drill` / `4.5mm drill` become linear dimensions,
  which is what made them leg candidates.
* **P3 — `_item_blocks` splits one part's views.** It treats every `### N.` heading as a separate part, so
  `### 1. Main Body (Right View)` and `### 2. Side Profile (Left View)` — two views of one angle — are read as two
  parts and the bend is read from the view that carries no leg dimensions.
* **P4 — ink-measured holes are labelled `read`.** `PositionSource` has no value for a centre measured from the ink;
  the default `read` is used, so φ117.94 (a circle that is not a hole of this part) looks as located as a printed
  coordinate.

Gates after E8: kernel **1619**, vision **990**, api **36**, zero failures, zero skips, `git diff --check` clean.

**Second pass (sweep resumed with E8 in the image).** ngn143 re-run: the angle stays a flat 30 × 94 with all three
holes, `bend_geometry` says it should be formed, nothing dropped; 7 holes (was 4), every note true.

**A1b — fixed: the `gauge_unread` note named a thickness the model was not built at.** ks225 (no gauge anywhere in
44k characters): the vision model proposed `plate.t = 20`, `_apply_stock_gauge` snapped the extrude to the stock 19
and recorded `used: 19`, and the commit (`materialize_dimensions` → `_apply_thickness_to_extrude`) re-applied the
model's own `plate.t`, so the part shipped at 20 under a note saying 19. The note now names the gauge every flat
add-extrude shares (`_built_thickness`), falling back to the record when there is no single one. Test
`kernel/tests/test_the_gauge_note_names_the_built_gauge.py`. **Not changed:** the commit undoing the stock snap is
older than this audit — before A1 the note was erased at the same point, so nobody saw the two disagree. Whether
the snap should survive the commit is a modelling decision.

**G7 — fixed: a covering letter was a missing part, and its errors blocked the job.** rk01 page 1 is the customer's
email (`kind: document`, `drawing_pages: [2]`). When pages state different parts every page is read as a child;
page 1 gave no body, its hard `no_entities` and "business email cover sheet" were copied into the join (so the job
stopped at `needs_clarify`), and G2's `parts_without_body` recorded it, so `part_not_modelled` would have called
the letter a part the model had lost. The copy predates G2; the false note is G2's. `_drop_pages_that_are_not_parts`
leaves out of the join a page the report does not call a drawing and that gave no body, with its clarify, only
while another page gives a body; `metadata.pages_not_parts` records it. Test
`vision/tests/test_a_cover_sheet_is_not_a_missing_part.py`. Measured in the next sweep, not this one (the image
predates it).

**Why drawings finish at 0.0.** `score = max(0, 1 − 0.25 × errors − 0.1 × issues)`, and an unbuildable path returns
0.0 at once — so 0.0 means "about three hard errors" or "no solid". Each zero traced to its cause:

| Drawing | What made it 0.0 | Answer |
|---|---|---|
| nam182 | the model traced page 1's outline as a loop that visits the same three corners three times, with R5 arcs across 40 mm — `path_geometry_invalid`, no solid | **E9 fixed** (below). Replay: 0.0 → **0.55**, outline rebuilt 80 × 80 with the sheet's R5, all 12 holes kept; the error left is the honest `feature_count_underfit` |
| ngn143 | page 1: the model returned **no features** for a panel with 8-φ4.5, φ22.3 and four windows (`feature_count_underfit`, `complex_drawing`) + a Ø117.94 CV circle that is not a hole (`holes_off_plate`) | **K6 fixed** for the circle. The two missing-feature errors are true and stay — the reader did not see them |
| ks452 | the model read page 1's plates as 290 × 145 and 332 × 332 (sheet: 308 × 170, 308 × 308) at t16 / t25 (sheet: 3.2), and page 2's one Z-bar as three plates; the chains that place the 12 perimeter holes sum to 308, so they correctly refuse the wrong plates | **G8 fixed** for the set-aside body's orphaned dimensions (a hard error the pipeline caused). The extents are the reader's |

**E9 — fixed: a self-crossing outline whose overall the model named in the dimension's id.** `_repair_self_crossing_outline`
was written for this very flange (2026-09-12), and reads `outline.w` / `outline.h`. This read wrote
`{"id": "p1_w", "target": "p1_outline"}`, so it found no W × H and declined. It now also takes an overall whose axis
is in the id (`w`, `p1_h`, `width`); a dotted target still wins. And it reads the corner radius from the part's OWN
page (`_own_page_text`, via the join's `[page N]` labels and `pN_` prefixes) — the first rebuild took page 2's R3.
Test `kernel/tests/test_a_named_overall_rebuilds_a_crossed_outline.py` (two mutants red).

**K6 — fixed: a CV circle that runs off the plate became a hole.** `_stamp_cv_holes` checked only the centre. On
ngn143 page 1 the relaxed Hough pass fitted Ø117.94 whose rim passes the 260 edge; it now checks the rim, and records
what it refused as `cv_holes_off_part`. Test `vision/tests/test_a_cv_hole_lies_inside_the_part.py`.

**G8 — fixed: a body the splitter set aside left its dimensions behind.** `split_disjoint_bodies` removed the body's
entity and ops but not the dimensions naming it, so a deliberate, recorded decision surfaced as a hard
`dimension_target_missing`; the join also dropped the child's `multi_body_split` record, so nothing else said a body
had gone. Its dimensions now go with it (`multi_body_split.set_aside_dimensions`) and the join carries the record,
so the standing note appears. Test `kernel/tests/test_a_set_aside_part_takes_its_numbers.py` (two mutants red).

**D8 — fixed: the smallest hole took the smallest printed φ however far off it was measured.** Surfaced by K6 on the
re-run: with the phantom Ø117.94 gone, ngn143's ink-measured Ø18.92 (the φ22.3 hole) was the smallest hole, and
`_apply_ocr_to_ir`'s 2026-08-12 rule "the smallest hole takes `min(stated φ)`" made it Ø4.5. A hole measured at more
than twice the stated φ is now left to the per-hole check (D4), which flags `hole_diameter_unread`. Smaller is still
corrected — the vision model writes `diameter: 1` as a placeholder (`test_merge`). Test
`kernel/tests/test_a_measured_hole_is_not_forced_to_a_far_size.py`.

**tn7098 — no solid at all (`emit_empty`), three fixes.** The sheet is a flat 6 mm plate, 338 × 210 with one corner cut
by two slanted edges, three φ24.5 holes at (65, 160), (65, 60), (285, 145) — which the CV lane placed exactly.
* **F4 — fixed: a loop that crosses between vertices was not "self-crossing".** The model's nine-segment outline closed
  from (338, 80) straight back to (0, 0), cutting the edge at x = 120. `path_revisits_a_vertex` sees only repeated
  vertices, so verify passed it, the rebuild never ran, and the emitter made an empty body. New
  `paths.path_crosses_itself` (vertex revisit OR two non-adjacent edges crossing properly; bounded at 2000 points) is
  now what verify's `outline_self_crossing` and the rebuild's trigger ask. With E9 the loop is rebuilt from the
  model's own `w = 338` / `h = 210`; the holes then sit on the plate.
* **F5 — fixed: a table cell was read as a side view.** `bend_evidence`'s `Side View … Total Height` rule matched the
  doc lane's summary table (`| Thickness | 6 mm | Side view |` above `| Total height | 210 mm |`), so the rebuilt flat
  plate raised `bend_geometry`. Surfaced by A5 (verify reads the whole text now). A `Side View` inside a `| … |` row is
  skipped; mid-line and heading forms still count.
* **G9 — fixed: a numbered list of holes was a parts list.** The doc lane wrote `1. **Top-left hole**` /
  `2. **Bottom-left hole**` / `3. **Right hole**`, and `_count_labeled_parts` made the single plate a three-part sheet
  (`multi_part_drawing`, hard). A numbered line naming a feature item (hole, slot, cutout, notch, tap/thread, view,
  note) is not a part label; a part described by how it is made (`1. 77 ブラケット 曲げ 板金`) still is.
Test `kernel/tests/test_an_outline_can_cross_between_vertices.py`, and two cases in
`test_a_numbered_note_is_not_a_part.py` (three mutants red).
**Not changed:** tn7098 still reports `feature_count_underfit` "~8": the model bound seven chain dimensions (220, 53,
130, 80, 120, 100, 118) to holes `h2`–`h8` it never declared, and `_dimensioned_but_unmodelled` counts each as a hole
seen and not placed. That signal exists to catch a reader that skips holes (complex_drawing_1), so capping it at the
stated count needs a measured decision. `complex_drawing` is true after the rebuild: the cut corner is not modelled.

**Run 3 (E8, E9, G7, G8, K6 in the image):**

| Drawing | Run 2 | Run 3 | What changed |
|---|---|---|---|
| nam182 | 0.0, no solid | **0.55** | outline rebuilt 80 × 80 R5, 12 holes; only `feature_count_underfit` (true) |
| rk01 | 0.9, **needs_clarify** | **0.9, ready** | the cover email no longer blocks the job; one honest `hole_position` |
| ngn143 | 0.0 | 0.0 | the Ø117.94 phantom and `holes_off_plate` gone; four errors remain — three true (`feature_count_underfit`, `complex_drawing`, `bend_geometry` on the flat angle) plus `dimension_mismatch` — D8 not yet in the image |
| tn7098 | not run | 0.0, `emit_empty` | found F4/F5/G9 above (not yet in the image) |

**G10 — fixed: the join moved each part but not the coordinates that locate its features.** `_place_page_ir` shifts a
page's entities and features by `dx` and left every `h1.x` / `win.corner.x` in the part's own frame. On ngn143 that was
three of the six `dimension_mismatch` rows (7 against 443, off by exactly the page offset), and `resolve` — which does
write a cut-out's `corner.x` — would have moved a window back onto the first part. X-coordinate dimensions now move
with their part; lengths and y do not. Test `kernel/tests/test_a_coordinate_moves_with_its_part.py`. Only ngn143 carries
such rows in this corpus.

**D9 — fixed: the CV lane bound the text's hole size to a hole it had measured.** Run 4 showed D8 was not the path:
ngn143's lone hole was still Ø4.5. `_stamp_cv_holes` adds one `d_hole` dimension (the text's size, `8-4.5キリ` → 4.5)
whenever every placed hole is the same size, and `resolve` applies it. With K6 refusing the phantom, "every placed
hole" was the single ink-measured Ø18.92 — so it became 4.5. The dimension is now added only when that shared size IS
the stated one (5 %). Two tests in `vision/tests/test_a_cv_hole_lies_inside_the_part.py` (mutant red). D8 stays as the
same guard on the merge's path.

**Run 4 (live, image with D8/F4/F5/G9/G10):** ngn143 — G10 confirmed: the x-coordinate rows fell from 436 / 438 / 478 mm
off to 8 / 10 (holes the pipeline re-laid, a real disagreement), `dimension_mismatch` 6 → 5 rows; the hole still Ø4.5
(D9, found here, not yet in the image).

**T1 — fixed: the doc lane writes φ in LaTeX, and nothing read it.** Run 4's tn7098 came back `quote_ready`, 1.0 — with
the outline exactly right this time (the model read the cut corner) — and three holes of Ø23.26 / 23.26 / 25.51 against
the sheet's `3-φ24.5`. The doc lane had written that size only as `3-$\phi$24.5` / `**Diameter:** $\phi$24.5`, the
OCR had dropped the symbol (`3-24.5`), so `stated_hole_sizes` returned `[]`: no snap, no `hole_diameter_unread`, a clean
quote of the wrong holes. `merge.normalize_symbols` now turns `\phi` / `\varnothing` / `\emptyset` / `\diameter` / `\O`
/ `⌀` into `φ` (and `\times`, `\pm`) where every doc-lane text enters (`enrich_payload_with_doc_md`) and in
`strip_markup` / `stated_hole_sizes` for stored text. LaTeX φ is in 3 of 11 sweep sheets (tn7098, nam182 × 8,
nam074 × 6). Test `kernel/tests/test_a_latex_phi_is_a_phi.py` (mutant red).

**T2 — fixed: a φ the OCR dropped, restored only when the ink agrees.** Run 5's tn7098 read carried no φ at all — the
doc lane did not write the size that time, and PaddleOCR gave `3-24.5`. The CV lane now reads a bare `N-D` (count 2–50,
size 1–60, not part of a date, address or job number) as a size ONLY when exactly N measured rings lie within 10 % of
D, and only when the sheet states no size the usual way; recorded as `cv_bare_callout_snap`. Test
`vision/tests/test_a_dropped_phi_is_restored_by_the_ink.py` (mutant red).

**D10 — fixed: a CV-measured size matching nothing printed was not reported.** The merge's per-hole check (D4) runs
before the CV lane stamps its rings, so ngn143's Ø18.92 on a sheet stating only 4.5 arrived unremarked. The CV lane now
counts its own stamped holes against the stated sizes into `hole_diameter_unread`, and the join carries that record.
Test in `vision/tests/test_a_cv_hole_lies_inside_the_part.py` (mutant red).

**Run 5 (partial, then stopped for the full-corpus run):** ngn143 — D9 confirmed live: the hole keeps its measured
Ø18.92. tn7098 — this read returned the crossing loop again, F4 + E9 rebuilt it to a real 338 × 210 solid (run 3 had
none), with `outline_rebuilt`; `synthetic_dimension` on the thickness is true (the `(6)` is only in the side view and no
text states it); the holes stayed 23.26 / 23.26 / 25.51 because this text had no φ — T2 above.

**G11 — fixed (found in the full-corpus run, not yet in its image): CAD-dialog screenshots were modelled as parts.**
074-260702-7131-NAM page 1 draws the 306 × 50 plate (its STL is 306 × 50); pages 2–4 are the CAD program's
`パターン作図 (Pattern Drawing)` dialog with the same plate's rectangle, Ø10.3 × 3 at pitch 143 and 17 × 12 slots typed
as parameters. The page triage saw shapes and numbers and called them drawings, and the join modelled a second 306 × 50,
a 10 × 10 block, an obround and a "hole array" extruded as a body — `dimension_target_not_a_rect`,
`dimension_mismatch`, 0.0. `software_screen_pages` names a page whose text shows a window title, buttons or check boxes
(and a page opening with the same heading as one — page 4 shows no button); `_drop_pages_that_are_not_parts` leaves such
pages out even with a body, while another page still gives one; `software_screen_pages` note tells the operator. No false
hit on any other sweep record. Tests in `vision/tests/test_a_cover_sheet_is_not_a_missing_part.py` (two mutants red).

**K7 — fixed (full-corpus run, not yet in its image): CV holes were scaled onto a plate the reader had turned.**
097-260710-2233-BIN page 2 (Slide Plate B) is drawn 120 wide × 250 tall; the model read it 250 × 120. The CV lane
locates rings as fractions of the DRAWN outline (aspect 0.479) and scaled them onto the READ plate, so nine correctly
found holes landed in nonsense positions and one ran off the plate (`holes_off_plate`, 0.3). `_turn_plate_to_drawing`
turns a single rectangular plate (not near-square, holes only) to the drawn orientation when the outline matches it
turned within 10 % and differs as read by > 25 %, swapping hole centres and `.w/.h/.x/.y` targets, and the CV pass is
asked again in that frame (`plate_turned_to_drawing`). Replayed on the page: 120 × 250, all nine holes on the sheet's
2-M8 / 4-φ7 / 3-φ10 positions. Tests `vision/tests/test_the_plate_is_turned_as_it_is_drawn.py` (mutant red). Plate A
(page 1, 120 × 190) still gets no holes — not diagnosable off the box (the in-container pass uses the vector outline
sidecar).

**F6 — fixed (full-corpus run, not yet in its image): 軸 inside another word made a plate a shaft.**
143-260702-6003-CAD is a 45 × 23 × 3 aluminium plate (its STL is 45 × 23) named `軸受ホルダースペーサ` — a
BEARING-holder spacer — for a `2軸剥離試験機`, a 2-AXIS peel tester. Four readers matched a bare `軸`: verify
(`topology_mismatch`, hard), Pipeline A's `classify_part_family` (which decides revolve vs extrude), the reasoner and
the conductor's hint. One kernel pattern, `verify.SHAFT_KANJI`, now serves all four and leaves out 軸受, 軸方向, 軸線,
同軸 and an axis named by a digit or X/Y/Z; 駆動軸, 回転軸, 軸径 and a bare 軸 still read as a shaft. Test
`vision/tests/test_a_bearing_holder_is_not_a_shaft.py` (mutant red).

### Full-corpus sweep (69 files) — first pass, 64 done before the box dropped

| Tier | Files | quote_ready | review_required | other | mean score | zeros |
|---|---|---|---|---|---|---|
| easy | 30 | 7 | 23 | — | 0.56 | 6 |
| normal | 26 | 0 | 24 | 1 needs_clarify, 1 failed (timeout during an OCR drop) | 0.37 | 5 |
| complex | 8 of 13 | 0 | 8 | — | 0.48 | 3 |

**Every `quote_ready` was checked against its sheet: 3 of 7 were FALSE.** 054-MH (779 × 147 × 3), 162-BIN (80 × 150
× 4.5, two slots), 242-MH (Ø137 × 3) and 636-NGN (two notched 12t plates) are right. The three wrong ones, and the
other pipeline bugs the pass found, all fixed:

* **Q1 — a width the model named in the id was never checked (432-HX, false quote_ready).** The part is 90 wide with an
  R30 top and a Ø25 hole; the model traced 52.6 wide, so the Ø25 fell on the traced edge and was never cut. `w = 90` on
  the bare `outline` resolved to the extrude height, the extrude row (same target, matching) marked it a conflicting
  label, and the "disk" family (R30 / φ25) would have made it a warning anyway. `tolerance._named_axis_target` compares
  it as `outline.w`; the disk exemption no longer covers an outline `.w/.h` more than 10 % off. Test
  `kernel/tests/test_a_named_width_is_checked_against_the_outline.py` (two mutants red). Re-verifying all 64 records:
  only 432 gains the error.
* **Q2 — the CV lane deleted a bore it never measured (250-BIN, false quote_ready).** 120 × 70 × 2.3 with 2-φ6 and a
  central φ34.5. The model read the φ34.5; `_stamp_cv_holes` replaced every hole with its rings — the two φ6 plus two
  "φ6" on the bore's rim — and dropped the bore and its dimension. A hole at least twice the largest ring is now kept
  (with its dimensions), and rings inside it are dropped (`cv_kept_larger_holes`). Tests in
  `vision/tests/test_a_cv_hole_lies_inside_the_part.py` (mutant red).
* **Q3 — an uneven bolt circle was laid out evenly and called read (233-9654-NGN, false quote_ready).** `9-φ4.5 PCD56`
  drawn 23° / 45° / 23° apart; expanded at 40° and labelled `read` because count and P.C.D. were printed. When the text
  states two or more angles an even ring of that count cannot have, the holes are `callout_layout` and
  `pcd_angles_uneven` is recorded. Test `kernel/tests/test_an_uneven_bolt_circle_is_not_read.py` (mutant red).
* **S1 — a zero-length segment took the STEP down (233-9689-TN-YO, 179-FD).** Repeated vertices reached the CadQuery
  build as `lineTo` to the point it was already at; OpenCascade refuses a zero-length edge, and both jobs shipped
  `step_compile_unavailable`. `_path_wire_expr` skips a segment shorter than a micron. Test
  `kernel/tests/test_a_segment_that_goes_nowhere_is_not_emitted.py` (mutant red).
* **G12 — a numbered list of POSITIONS was a parts list (tn7098).** `1. Bottom-left: (65, 10)`… — the same holes
  without the word; a numbered label carrying a coordinate pair is not a part. Test in
  `test_a_numbered_note_is_not_a_part.py` (mutant red).
* **F7 — a fit tolerance was a shaft (complex/029-SK).** `軸公差 (Shaft Tolerance): h7`, `H7 (shaft)`: ISO fits call
  every outer feature a shaft. `verify.SHAFT_PATTERN` (one pattern for verify, Pipeline A, the reasoner and the
  conductor) leaves out 軸公差, "shaft tol…" and "(shaft)". Test in `test_a_bearing_holder_is_not_a_shaft.py` (mutant
  red).
* Checked and TRUE, not bugs: normal/378-SK's `multi_part_drawing` (① cover, ② frame, ③ gasket, "①② 14 each");
  most `holes_off_plate` are joined documents whose reader geometry is wrong; the two SUSPECT jobs are OCR-plane drops.

**G11 correction (found on the second pass):** 074-NAM came back unchanged — the screen test read `_all_page_texts`,
which is the parent's PaddleOCR slice of each page, while `Window Title` / `OKボタン` are only in each CHILD's own
doc-lane markdown (the same trap recorded for the perimeter-hole work). `_page_texts_for` now gives it each child's
text plus the parent's slice. Test `test_the_screen_test_reads_each_childs_own_text` (mutant red); needs one more
rebuild to show on the file.

**G11 confirmed live (manual upload, 2026-09-25):** 074-NAM now reads all 4 pages (`source_pages.complete`), sets
pages 2–4 aside as `pages_software_screens`, and builds page 1 as the 306 × 50 × 5 plate with three Ø12 holes and
three Ø12 slots — STEP built, `review_required`, score 0.55. **The 0.55 was a join bug, not the drawing:**
`feature_count_underfit: ~8 called out, 6 modelled` on a sheet calling out exactly six. Both phantom features came
from `combine_page_irs` renaming ids: `_prefix_ref` prefixed the pitch target `h1,h2` once, giving `p1_h1,h2` (a
`h2` that no longer exists), and `names_the_sheet` did not know `p1_thickness` is still the sheet. Each id in a
list is now prefixed, and the page prefix is stripped before the sheet test. Test
`kernel/tests/test_a_joined_pitch_names_both_holes.py` (both mutants red).

**Half of that job was the model repeating one line (2026-09-25).** The same 11-minute run spent ~2 min 45 s on
page 1 and again on page 4 generating `|          |          |          |` until `max_tokens` (36,528 and 28,540
characters). The pipeline itself never looped: each page was read once, in order. `doc_text_looped` never saw it,
correctly, because it skips rules and borders by design. The doc lane now STREAMS each page (`pixelrag_doc._ask_once`) and
stops a reply whose tail repeats (`loop_cut`), only where running on could not change a downstream verdict: a
content-free block is cut back to one copy after 80 lines, a block the loop check counts is stopped only after 8
copies AND once that check already calls it looped (copies kept, so retry-then-discard still fires), and short
numeric lines only after 200. Replayed on the stored reply: stops at line 124 of 917, keeps all 1,228 characters of
real reading, and drops 783 lines with no letter or digit in them. The old whole-request timeout is kept; leaving
the stream closes the connection so the single model slot is freed. Tests
`vision/tests/test_a_repeating_reply_is_stopped.py`; 7 mutants red (never stops, threshold 24, copies 3, verdict
ignored, junk kept, no deadline, not streamed). Live server check (qwen35-9b-vision through the tunnel): a
4000-token reply read for 4 s and then left, and the next request was answered in 0.5 s, so llama-server abandons a
generation when the client goes and the single slot is freed at once.

**250-BIN a third way (2026-09-26, the operator's report: "a centre hole, but it made two different holes
instead, it was a ring").** The manual upload's model returned the φ34.5 as a semantic
`boss` of `params: {diameter: 34.5, height: 2.3}` (the sheet's own gauge). Q2 kept a larger bore only as
`kind: hole` with a plain `diameter`, so the CV rings replaced it again: four φ6, two of them the rings inside the
bore. The same bore has now been read as a hole, left out, and called a boss; the model is not a stable witness
for what it is. Two changes. (1) `promote_flush_bosses_to_holes` (beside `promote_inner_circles_to_holes`, run
in the CV head before the rings): a round boss wholly inside an extruded sheet body, no taller than that body, is
a through hole of the same size ("read" when concentric with the outline), recorded as
`metadata.bosses_read_as_holes` with the operator note `boss_read_as_hole`, which is answered by confirming the
model. (2) `_stamp_cv_holes` keeps a large `boss` as well as a large `hole`, and drops the rings inside it. Only
`boss`: 31 stored readings carry a fillet radius, which read as a round feature would drop a real hole beside a
corner. Store scan: the only 3 boss readings across every stored job and child page are 250-BIN's. Replay of the
upload's stored pre-CV reading through the head, on its own page image: φ34.5 at (60, 35) plus the two φ6 at
(109.4, 61.2) and (10.7, 8.9), with the rings at (53.4, 28.4) and (65.7, 29.5) dropped as inside the bore. Verify
1.0, no issues. Tests `kernel/tests/test_a_flush_boss_is_a_hole.py` and
`vision/tests/test_the_rings_keep_a_bore_by_any_name.py`; 8 mutants red. **Still open:** the read that leaves the
bore out entirely (pass 2) gets four φ6; `hole_count_exceeds_callout` refuses it, but nothing places the bore.
**Found on the way, not changed:** when the CV pass stamps, it keeps only `bore*` ids and large holes. Every other
feature the reader returned (slots, rect cutouts, semantic features) is dropped.

**Wiring (same day).** Uploads now queue: `FACTORY_JOB_CONCURRENCY: 1` in the factory compose (the API default was
8 against a single-slot plane, and a UI upload collided with an API job). Plane-up no longer kills a live
self-healing tunnel loop on a failed health check, because a VPN blip was enough. Killing it left its ssh holding
the four ports, and the replacement loop then failed `bind: Address already in use` every few seconds. It now waits
for the live loop, and clears an orphaned ssh before starting a new one.

**Q3 correction (second pass):** 233-9654-NGN was still `quote_ready`. The expansion had recorded
`pcd_angles_uneven` and laid the ring out as `callout_layout` — then the CV lane's `repair_disk_bolts_from_ocr` ran
after it, re-laid the same ring evenly and stamped it `read`. The repair now applies the same angle test. Test
`vision/tests/test_the_bolt_repair_respects_uneven_angles.py` (mutant red). Confirmed live on the second pass: F6
(143-CAD 0.0 → 0.55) and K7 (097-BIN 0.3 → 0.65, `holes_off_plate` gone).

**Q4 / Q5 — false quote_ready again on the second pass, from a DIFFERENT read of the same sheet.** 250-BIN's reader did
not report the φ34.5 at all this time (so Q2 had nothing to keep) and CV again placed four φ6 against `2-φ6`; 432-HX
was read as a φ25 × 16 disk — the hole, as the part. Two contradictions verify now refuses, whatever the read:
* `hole_count_exceeds_callout` — more holes of a size than that page's counted callouts state (per page in a joined
  document, via `pN_` ids and `[page N]` text: across the whole join identical callouts on different parts collapse
  and under-count). The callout reader now counts a grid prefix: `2×3-φ6` is six, not three (5113-NAM).
* `radius_exceeds_part` — an R the text states larger than the whole modelled part.
Test `kernel/tests/test_a_model_that_contradicts_its_callouts_is_stopped.py` (three mutants red). Scanned over all 98
stored records: 16 flagged, each a real overrun or impossible radius (rk01 models four M5 against `2-M5用皿モミ`,
272-NAM nine M10 against `4-M10`, 7098 an R210 on an 80 mm part…); none of the four correct `quote_ready` sheets is
flagged.

**OPEN DECISION — a multi-page document with any unread page yields no model.** normal/633-260303-5455-NAM is 20
pages; ingest read 14 (7, 13, 16, 17, 19, 20 came back empty), and `if page_count > 1 and not complete: return
_source_pages_stub(...)` returned no geometry at all — in both passes. The vision lane reads page IMAGES and could
have looked at all 20. This contradicts the 2026-09-05 always-emit directive (only "nothing to model" may stop a job),
but it is pinned on purpose by `test_pipeline_sequence.test_partial_document_stops_before_task_planning` ("task
planning must wait for all pages"). Two recorded rules disagree; not changed. The alternative is: stop only when NO
page is read, otherwise model the read pages and keep `source_pages_unread` as a hard standing note naming the
unread pages (review_required, never quote_ready).

**Second pass:** image rebuilt with every fix above plus G11 / K7 / F6; the 5 complex files not yet run and the 12
files the fixes target (plus the two SUSPECT jobs) are run again. First-pass records are kept as `*.pass1.job.json` and
`summary-pass1.json`.

**Checked and left alone, with the measurement:**
* **The dangling-dimension count** (tn7098's "~8"): across the 11 sweep records it decides the expected count on 7, and
  against the sheets it is right or under on 6 (ks225 4 = 4; nam182 15 ≈ 14; ngn143, ks452 under) and over only on
  tn7098. A cap would buy one drawing and cost the signal on the rest.
* **ks452's extents**: the doc lane contradicts itself — plate A "Total Width: 250 mm (25 + 200 + 25)" beside a
  `74 | 80 | 80 | 74` = 308 row, "Total Height 145" beside "16 + 80 + 74 = 170". Two text chains disagree per axis, and
  no positioned chain exists (the fax OCR is unreadable), so there is nothing deterministic to prefer. Reader.
* **bin162 `quote_ready`** was checked against the sheet: 80 × 150 × 4.5 with two 10 × 20 slots on the centreline, 25
  from each end — the model is exact.

**P1 measured — not changed.** The business-form guard fires on **8 of 8** sheets in the sweep (`発注`, `株式会社`,
`No`, `TEL`, `見積`, `有限会社`, `御中`), so the bare-number pass never runs on this corpus. The numbers it drops are
mostly fax/phone/page numbers (4351, 4545, 1175 …) mixed with real ones, so narrowing the guard would feed those into
every extent guess. It stays; the finding is that extents on real sheets come only from labelled numbers, the doc
lane's `mm` values and the vision model.

**Also seen:** ngn143's angle is extruded **5.0** against the sheet's t2.0 — the doc lane labelled two hole spacings
`Top Flange Thickness: 5` / `Web Thickness: 5`, the OCR garbled `t=2.0` to `Ł－２．０`, so no stated gauge competed
and no thickness note fired. tn7098 was not run: its file name is NFD on disk (a Mac-made zip) and the driver's was
NFC; the driver now falls back to the number prefix.

Code paths below are relative to `projects/shinrai/factory/`. Pipeline background:
[`CAD-DRAWING-PIPELINE-FLOWCHARTS.md`](CAD-DRAWING-PIPELINE-FLOWCHARTS.md).

---

## 1. Summary

**The question.** Where can a guess become manufacturing geometry and reach `readiness = quote_ready`
without anyone being told? A "guess" here means any of:

- a value the vision model (Qwen), the doc lane (also Qwen) or the designer brief (Gemma) proposed;
- a default or a piece of arithmetic;
- a value picked by overriding a source that disagreed with it.

**Method.**

1. Five audits ran in parallel, one per angle: VLM → geometry, conflict resolution, repairs, readiness gates, and
   pages/parts/family.
2. Each audit was followed by an independent verifier that tried to disprove every finding against the code.
3. Result: **50 findings, 0 disproved.** 34 were confirmed as stated. 16 were confirmed with corrections to
   mechanism, scope or reach, and those corrections are folded in below.
4. The most important claims were then re-read in the code by hand: the finalize reset (`api/main.py:719`,
   `:1034`), `standing_notes` having no hole branch, the `/validate` override (`api/main.py:2475-2483`) and the API
   bolt repair (`api/main.py:1250-1266`).
5. The 50 findings merge into **40 distinct issues**. Five issues from the earlier review of the "evidence-first
   refactor" proposal are included as K1–K5, for **45 in total**.

**The main result.** One defect makes almost every other flag in the pipeline useless:

> **The API commit point throws away the review list.** Every job — including the first pipeline run — is
> finalized through `_refresh_verify_on_operator_ir`, which replaces the IR's `clarify` list with
> `standing_notes(ir)` plus verify *errors* (`api/main.py:719`, `:840-859`, `:1034-1038`). `standing_notes`
> rebuilds only six things (slot position/length, ink corner radii, re-seated outline, bends dropped on a join,
> holes placed from a description). **Every other flag the pipeline raised about its own guesses is gone before
> readiness is computed** — laid-out hole positions, inferred P.C.D., capped hole runaways, unread gauges,
> corrected dimension chains, autoselected parts, multi-part joins, QA mismatches. A clean verify then gives
> `job.clarify == []` and `_finalize_readiness` returns `QUOTE_READY` (`api/main.py:309-316`).

This is why the fix for the 2026-09-12 80×80 flange (holes laid out on a midline, shipped `quote_ready`) does not
hold: `stamp_complexity_clarify` still raises the flag, and finalize still erases it.

**What it means.** Most of the per-stage honesty machinery already exists; it just never reaches readiness. Fix
**A1** first. Without it, none of the other fixes are visible to the operator, including K1 from the previous
review.

**Expected effect of fixing it.** Fewer false `quote_ready`, more `review_required`, and no change to the geometry
itself. Corpus baselines will move, so compare geometry and review reasons, not verify scores (L-018).

---

## 2. How each issue is written

| Field | Meaning |
|---|---|
| **Severity** | high = a plausible, common path to a wrong quoted part · medium = narrower path or smaller error · low = broken but loud |
| **Reaches quote_ready?** | Whether the verifier traced a path all the way to `QUOTE_READY` with no blocking flag |
| **Problem** | What the code does, with file:line |
| **Example** | A concrete input → wrong result |
| **Solution** | The smallest fix that fits the current architecture |
| **Watch out** | What the fix changes or could break (tests, measured wins) |
| **Found as** | The raw finding ids in the audit record |

---

## 3. Group A — the commit point and readiness gates

### A1 · Finalize erases every flag that `standing_notes` does not rebuild — **high**

- **Reaches quote_ready?** Yes. Traced end to end by four of the five audits independently.
- **Problem.** `_finalize_job_from_ir_inplace` → `_refresh_verify_on_operator_ir` sets
  `out["clarify"] = standing_notes(out)` (`api/main.py:719`), appends only `severity == "error"` verify issues
  (`:840-859`), and the clean branch sets `job.clarify = standing_notes(...)` (`:1034-1038`). `standing_notes`
  (`kernel/factory_kernel/standing_notes.py:57-116`) only looks at `kind == "feature"` slots plus five metadata
  keys. None of the following is rebuilt, so each is erased:

  | Erased code | Raised by | What it was saying |
  |---|---|---|
  | `hole_position` | `stamp_complexity_clarify`, `_normalize_vision_ir`, hole layout | Hole positions were laid out, not measured |
  | `pcd_inferred` | disk builder, `ir_from_constraints` | The pitch circle is 0.8 × OD, not printed |
  | `hole_count_overrun`, `feature_count_overrun` (hard) | `feature_cap` | A runaway was capped; the survivors were chosen by order |
  | `gauge_unread` (hard) | `_apply_stock_gauge` | Thickness is the model's number snapped to stock |
  | `chain_sum_mismatch` (hard) | chain cross-check | The sheet's chain does not add up; width was corrected |
  | `material_thickness_conflict`, `thickness_from_size_note` | Pipeline A, size-note re-read | One thickness source beat another |
  | `extent_aspect_mismatch` | extent binding | Plate aspect disagrees with the drawing |
  | `arc_relief_applied` (hard) | `arc_relief` | A bite was cut into the outline |
  | `multi_body_split` (hard) | `split_disjoint_bodies` | Several bodies; only the largest kept |
  | `multi_part_autoselected`, `pages_modelled` (hard) | part scope, join | A part nobody chose / several parts in one STEP |
  | `op_profile_missing` for a truly missing cut | `_scrub_invalid_geometry` | A cut the model named is not in the solid |
  | `hole_pattern_unresolved` | constraint graph | The pattern could not be solved |
  | `qa_*` mismatches, `qa_unavailable` | Gemma QA | QA disagreed / QA did not run |
  | `vision_degraded` clarify | OCR fallback | The model was built without the vision lane |

- **Example.** An 80 × 80 plate, callout `4-φ9`, no pitch. The holes are laid out on the midline
  (`midline_default`) and `hole_position` is raised. The job emits under review → finalize → the clarify list is
  reset to `[]` (no slots) → verify passes (4 holes = `4-φ9`, all on the plate) → `QUOTE_READY` with four invented
  hole positions.
- **Solution.** Make every one of these a *standing note derived from a record on the IR*, which is the pattern
  the code already uses for slots:
  1. Add a hole branch: any `kind == "hole"` with `position_source ∈ LAID_OUT_POSITION_SOURCES` → `hole_position`.
  2. Producers write records that `standing_notes` reads:
     - `metadata.gauge_unread`: write it whenever the note is returned, not only on a snap.
     - `metadata.feature_cap.dropped_overrun`.
     - `metadata.dimension_chains[].status ∈ {corrected, contradicted}`.
     - `metadata.thickness_conflict`, `metadata.size_note_reread`.
     - `metadata.arc_relief`, `metadata.multi_body_split.set_aside`.
     - `metadata.multi_part_autoselected`, `metadata.pages_modelled` (≥ 2 with `keep_all_bodies`).
     - `ocr_bolt_pcd_source ∈ {0.8od, concentric_ring}` or an `inferred_pcd` pattern → `pcd_inferred`.
     - `metadata.qa_reverify.consistent is False` → `qa_mismatch`.
     - `metadata.vision_degraded` → `vision_degraded`.
     - `metadata.ops_dropped` (scrubbed cut ops whose profile really does not exist) → `op_profile_missing`.
  3. Add API tests next to `api/tests/test_the_readings_own_notes_survive_reverify.py` that push each case through
     `_finalize_job_from_ir_inplace` and assert `review_required`.
- **Watch out.**
  - Do **not** take the shortcut "keep every incoming hard code". The 2026-09-13 measurement recorded in
    `standing_notes.py` shows that keeping `page_autoselected`, `arc_relief_unplaced` and a spurious
    `op_profile_missing` flipped six correct drawings to review. Derive each note from its record, selectively.
  - `kernel/tests/test_standing_notes_come_from_the_record.py::test_a_hole_is_not_a_slot` pins
    `standing_notes(<midline hole>) == []` with the premise "holes have their own machinery". That premise is false
    at the API, so rewrite the test deliberately.
  - Expect every job with laid-out holes, a corrected chain, an unread gauge or an autoselected part to move from
    `quote_ready` to `review_required`. That is intended; measure it on the corpus first.
- **Found as.** vlm-to-geometry-01, evidence-resolution-01, repairs-fabrication-01, readiness-gates-01, readiness-gates-02,
  pages-parts-family-01.

### A2 · Verify warnings that say "do not quote" never gate readiness — **high**

- **Reaches quote_ready?** Yes.
- **Problem.** The refresh copies only `error` issues into clarify (`api/main.py:844`).
  `_quote_critical_verify_codes` counts a warning only if it is in `_QUOTE_CRITICAL_CODES`. These warnings are not:
  - `holes_described_not_placed` (`verify.py:1031-1052`), whose own text says "check the hole pattern before quoting";
  - `slot_length_note` for a slot cut as a round hole (`verify.py:1391-1412`);
  - `hole_position` for `callout_layout` holes (`verify.py:1061-1077`).
- **Example.** KS-452 page 1: the sheet describes 12 perimeter holes in words, PaddleOCR yields no parseable
  `n-φ`, `detect_circles` finds 0, and the VLM places 2. Only the warning fires → `QUOTE_READY` with 2 of 12 holes.
- **Solution.** Add a small `_REVIEW_REQUIRED_WARN_CODES` set, and in the refresh append those warnings to clarify
  so the operator sees *why*. Severity, score and repair lanes stay unchanged.
- **Watch out.** `stated_hole_count_in_words` reads doc-lane-merged text (K-034), so some spurious reviews will
  appear. Blocking without adding the items to clarify would leave the operator an empty worklist, so do both.
- **Found as.** readiness-gates-07.

### A3 · `vision_degraded` never reaches readiness, and four "quote-critical" codes are dead — **high**

- **Reaches quote_ready?** Yes, for any degraded fallback plate or disk with at least one feature.
- **Problem.**
  - `metadata.vision_degraded` only chooses which clarify list is kept (`api/main.py:990-994`). Its clarify item was
    already erased (A1).
  - Verify raises `degraded_*` only for a lone rect or disk with **no** features (`verify.py:177-192`).
  - `_finalize_readiness` reads `metadata.review_notes`, which nothing writes.
  - `vision_degraded`, `qa_unavailable`, `source_pages_unread` and `no_entities` in `_QUOTE_CRITICAL_CODES` can
    never match, because that set is compared only against verify issues, and verify never emits them.
- **Example.** The VLM fails. The OCR fallback builds a plate from the two largest numbers plus callout holes.
  Verify is clean → `QUOTE_READY` for a model built without the vision lane.
- **Solution.** Derive a `vision_degraded` standing note from the flag (A1). Match `_QUOTE_CRITICAL_CODES` against
  `job.clarify` too, or delete the dead entries. Either write `review_notes` or remove the read.
- **Watch out.** The API bolt repair pops `vision_degraded` (see E1). Fix that as well, or this fix is bypassed.
- **Found as.** readiness-gates-03.

### A4 · `POST /validate` forces `QUOTE_READY` past hard verify errors and missing files — **high**

- **Reaches quote_ready?** Yes. It is a direct assignment.
- **Problem.** After finalize, `post_validate` sets `QUOTE_READY` whenever `status == READY`
  (`api/main.py:2475-2483`). This overrides `_finalize_readiness`:
  - quote-critical verify codes such as `feature_count_underfit` (and `reprojection_mismatch` in hard mode);
  - a missing STEP or DXF.

  `validate_job` only requires that no element is still `proposed`, so rejected and deleted elements pass. This
  contradicts the refresh docstring and the 2026-07-10 rule that operator confirmation cannot soften feature-count,
  QA or artifact gates. No test pins the override.
- **Example.** The operator rejects six wrong holes and validates the plate. Verify raises `feature_count_underfit`
  (hard) → `review_required` → `/validate` sets `QUOTE_READY` on a plate with no holes. Or: the compile sidecar is
  down, there is no STEP, and the job is still `QUOTE_READY`.
- **Solution.** Delete the override. Move operator authority into `_finalize_readiness`: when
  `metadata.hitl_validated` is set, ignore soft or element-level clarify items, but still require no quote-critical
  codes and `all(artifact_state.values())`.
- **Watch out.** Deleting the override without moving the softening would leave cleanly validated jobs stuck in
  review.
- **Found as.** readiness-gates-05.

### A5 · The final verify reads only the first 4000 characters, and the doc lane comes first — **high**

- **Reaches quote_ready?** Yes, when the CV circle count does not also expose the missing features.
- **Problem.**
  - The pipeline verifies on the full text but stores `ocr_text[:4000]` (`vision/factory_pipeline.py:4384`,
    `kernel/factory_kernel/merge.py:1055`).
  - At commit the pipeline's report is discarded (`api/main.py:704`), and the readiness verify runs on the truncated
    text.
  - `enrich_payload_with_doc_md` puts the Qwen markdown at chunk 0 (measured 1,129–44,059 characters), and sheet
    notes are appended last.

  So OCR callouts and `穴は13φ`-type notes past character 4000 cannot raise anything.
- **Example.** A 9,000-character doc-lane markdown comes first, and `6-φ13` sits in a later PaddleOCR chunk. The
  pipeline verify raises `feature_count_underfit`, the commit verify does not → `QUOTE_READY` with 2 of 6 holes.
- **Solution.** Persist the full text the pipeline used (for example `trace/ocr_text.txt` or
  `metadata.ocr_text_ref`), and have `_ocr_text_from_ir_meta` prefer it. As a fallback, store a fair share per
  source (OCR / doc lane / sheet notes), as the multi-part join already does.
- **Watch out.** More text gives the verifier more to object to (L-018 in reverse), so some clean jobs will move to
  review. The gauge harvest in sanitize reads the same text and will also change.
- **Found as.** evidence-resolution-05.

### A6 · Leftover STL/STEP files satisfy the artifact gate after a failed re-emit — **medium**

- **Reaches quote_ready?** Yes, on any re-finalize where render or compile fails to overwrite.
- **Problem.**
  - Only `preview.png` is deleted before re-rendering (`api/main.py:1117-1135`).
  - An earlier `model.stl` / `model.step` stay on disk, and `step_available` keeps its old value.
  - `_finalize_readiness` checks only that the files exist (`:256-261`), never `job.errors`.
- **Example.** A PATCH produces an empty add/cut body, or the render sidecar drops. The old STL stays and `emit_empty`
  never fires → the job serves the previous IR's solid as `QUOTE_READY`.
- **Solution.** Unlink `model.stl` and `model.step` and reset `step_available` at the start of CAD generation.
  Refuse `QUOTE_READY` when `job.errors` has `preview_unavailable:` or `step_compile_unavailable:`.
- **Found as.** readiness-gates-11.

### A7 · Operator round-trips trust the client's evidence metadata; a dropped `position_source` becomes `read` — **medium**

- **Reaches quote_ready?** Yes, for a PATCH or instruct body that omits provenance, and for `from-ir` jobs with no
  OCR text.
- **Problem.** PATCH `/ir`, `/instruct` and `/jobs/from-ir` re-verify with the body's metadata (`vision_degraded`,
  `slot_length_unread`, `fabricated_dimensions`, `ocr_text`). Only dimension `source` is restored from the stored job
  (`stamp_operator_dimension_edits`). A hole whose `position_source` the client dropped takes the schema default
  `read` (`ir.py:298-307`). Also, `_finalize_readiness` cannot tell "reprojection not checked" (`None`) from "passed".
- **Solution.**
  1. Before the refresh, restore evidence metadata keys and each feature's `position_source` (by id, when the centre
     is unchanged) from the stored `job.ir`.
  2. Require a non-empty `ocr_text` for `QUOTE_READY`.
  3. Record "reprojection unchecked" as a note.
- **Watch out.** Requiring reprojection for `QUOTE_READY` would block every `from-ir` or sample job. Keep it a note.
  Advisory-mode reprojection reaching `quote_ready` is deliberate until `MIN_VIEW_IOU` is calibrated.
- **Found as.** readiness-gates-10.

### A8 · Gemma QA: an outage is recorded as "consistent", and real mismatches are erased — **medium**

- **Reaches quote_ready?** Yes for real mismatches. Quote-ready on an outage is deliberate (fail-soft), but the
  record lies about it.
- **Problem.**
  - `qa_reverify` returns `[]` on every failure (`vision/qa_review.py:108-185`).
  - The pipeline records that as `{"consistent": True, "count": 0}` (`vision/factory_pipeline.py:1490`).
  - Real mismatches become `qa_*` clarify items, which A1 erases.
  - Mismatch codes are model-chosen and classified by substring, so `qa_thickness_mismatch` is soft.
- **Solution.**
  1. Return `None` on failure and record `{"unavailable": True}`.
  2. Derive a `qa_mismatch` standing note from `metadata.qa_reverify.consistent is False`.
  3. Update both callers (`factory_pipeline.py:1463`, `task_reverify.py:177`).
- **Watch out.** Making an outage block `quote_ready` reverses a documented decision ("a flaky QA can never block a
  good part"). That is a founder call. Recording the outage honestly is not.
- **Found as.** readiness-gates-06.

---

## 4. Group B — provenance labels that say "read" when nothing was read

`HoleFeature.position_source` defaults to `"read"`, the strongest label. So any code that builds a hole and forgets
to stamp a label produces a "measured" hole. That default is the common thread of B2–B4.

### K1 · `vlm_proposed` is not a laid-out source — **high** (from the earlier review)

- **Problem.** `LAID_OUT_POSITION_SOURCES` (`ir.py:324`) omits `vlm_proposed`, so `stamp_complexity_clarify` raises
  nothing for holes whose position only the VLM supplied (measured: 1 of 17 within 2 %).
- **Solution.** Raise `hole_position` for `vlm_proposed` in the A1 hole branch. Keep it out of the set that
  `cad_j_repair.py:126` uses, so repair behaviour does not change.
- **Watch out.** It only helps once A1 exists.

### B1 · The inner-circle → bore promotion labels a VLM centre `read` — **high**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - `promote_inner_circles_to_holes` stamps `position_source: "read"` on any circle entity inside the profile
    (`hole_normalize.py:115-118`), and it runs on both VLM routes.
  - The `vlm_proposed` stamp covers only `features[]` holes (`extract_sketch.py:885-887`), so a hole the model
    emitted as an *entity* skips it.
  - The circle's Ø may be back-filled from the first diameter dimension anywhere in the answer
    (`extract_sketch.py:691-696`).
  - A model-written `position_source` is honoured when the grammar was not enforced (`if not f.get(...)`).
- **Solution.**
  1. Pass a `position_source` into the promotion: `vlm_proposed` on the VLM routes, except circles concentric with
     the outline and merge's `ocr_*` circles.
  2. Force-stamp `vlm_proposed` rather than honouring a model-supplied value.
  3. Limit the diameter back-fill to a lone circle with an untargeted diameter.
- **Watch out.** Exempt concentric bores, or the measured 80 × 80 flange centre-bore win starts raising
  `hole_position` once K1 is fixed.
- **Found as.** vlm-to-geometry-05.

### B2 · Expanded VLM bolt circles and hole arrays default to `read` — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - `expand_pattern_features` stamps no `position_source` (`hole_pattern.py:799-800`), yet count, P.C.D., pitch,
    offset and start angle all come from the model's feature params, unchecked against OCR.
  - The start angle defaults to 0 and is accepted as soon as it fits.
  - The alternate-angle check `_span_matches_a_dimension` accepts the model's own dimensions as corroboration.
  - `test_an_expanded_bolt_circle_stays_read` pins `read`, but its "printed" P.C.D. has no OCR text behind it.
- **Solution.** Pass `ocr_text` into expansion. Stamp `read` only when `parse_hole_pattern(ocr_text)` independently
  gives the same count and P.C.D. (or pitch). Otherwise stamp `vlm_proposed`, or `pitch_centred` for a centred grid.
  Consider only non-model sources in the span check. Update the pinned test to supply the P.C.D. in OCR text.
- **Found as.** vlm-to-geometry-07.

### B3 · VLM slots, pockets and cut-outs carry no provenance and silence the slot gates — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - Semantic features get `setdefault("status", "proposed")`, and nothing downstream reads `status`.
  - No `source` or `position_source` is stamped, and `standing_notes` defaults a missing value to `read`.
  - `RectCutoutFeature` has no provenance field at all.
  - The presence of such a slot or cut-out satisfies the `complex_drawing` slot/cut-out gate (`verify.py:1385`,
    `factory_ocr.py:627-635`). So the model's guess is exactly what unblocks the job: a slot *without* a centre is a
    hard `unrealized_feature`, while one with a guessed centre is silent.
  - `_promote_inner_rects_to_cutouts` turns any VLM rect inside the plate into a through-window.
- **Solution.**
  1. Force `status="proposed"`, `source="vlm"`, and `position_source="vlm_proposed"` when a centre is present.
  2. Add `position_source` to `RectCutoutFeature`, and extend `test_every_provenance_is_valid`.
  3. Raise the soft `slot_position` standing note for `vlm_proposed` slots, obrounds and cut-outs.
- **Watch out.** Do not count `vlm_proposed` slots as "not modelled" in the keyword gate. That re-arms the *hard*
  `complex_drawing` on correct slot sheets (162-BIN, MH). The soft standing note keeps the job off `quote_ready`
  without that.
- **Found as.** vlm-to-geometry-06.

### B4 · A row located along one axis is centred on the other and labelled `read` — **medium**

- **Reaches quote_ready?** Yes for `_holes_from_callouts` rows.
- **Problem.**
  - A margin + pitch chain locates holes along one axis. `_holes_from_callouts` puts the other coordinate at
    `across / 2` and stamps `read` (`ir_from_constraints.py:444-460`).
  - `layout_placeholder_holes_from_pitch_dims` also grows the plate outline to the first `ℓ=` / `長さ` in the text,
    recorded only in `metadata.hole_pitch_layout.grew`, which nothing reads.
- **Example.** A 300 × 120 plate, `4-φ11`, margin 30, pitch 80. The real row is 20 mm from the bottom edge, but it
  is modelled at y = 60 and labelled read.
- **Solution.** Record `metadata.holes_cross_axis_centred` and outline growth
  (`outline_grown_from_stated_length`), and derive standing notes from both. Stamp `margin_pitch_chain`, not `read`,
  in `_holes_from_callouts`.
- **Watch out.** Centring the cross axis is a documented design shared with slots
  (`test_a_located_slot_is_not_a_placed_one`). Flagging every chain row reverses it. Consider flagging only when the
  sheet gives no cross-axis dimension for the row, and measure first.
- **Found as.** repairs-fabrication-07.

---

## 5. Group C — thickness (the number that sets material cost and bend allowance)

### C1 · The fabrication guard accepts the VLM's own thickness as the "authoritative gauge" — **high**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - `resolve_authoritative_thickness` (`merge.py:301-326`) falls back to *any* dimension named `t`, `thickness` or
    `*.t`, whatever its `source`. The VLM always emits one, stamped `vlm`.
  - `flag_fabricated_extrude` returns early when that function finds a value (`merge.py:699-700`), so the model's
    number vouches for the model's extrude and the hard `synthetic_dimension` is never raised.
  - `sanitize_plate_extrude`'s clamp writes it back as `ocr_thickness` / `source: ocr_callout`, i.e. "OCR read this".
  - `_apply_stock_gauge` stays silent when the value is a stock gauge (2.0, 3.2, 1.6 …), and any `gauge_unread` it
    does raise is erased (A1).
- **Example.** A garbled fax with no readable gauge. Qwen returns `plate.t = 6`. Nothing is flagged → quoted at 6 mm
  while the sheet may be 3.2.
- **Solution.**
  1. Add a trusted-only mode that skips dimensions whose source is in `stock_gauge.PROPOSED_SOURCES`, and use it in
     `flag_fabricated_extrude`.
  2. Keep building the extrude from the model's value (always-emit), but set `fabricated_dimensions`.
  3. Stamp any appended dimension with its true source.
- **Watch out.**
  - `_apply_size_note` writes a measured-good re-read as source `vlm` (3d_3_2, t = 9). Give it its own source, and
    recompute the flag after sheet corrections.
  - Unstamped legacy `ocr_thickness` is pinned by `test_merge.py:19-29`.
  - The "any matching digit confirms" tolerance is pinned by `test_merge.py:75-80`, so measure before tightening it.
- **Found as.** vlm-to-geometry-02, evidence-resolution-02.

### C2 · At commit, thickness is chosen by spelling and `max()`, not by evidence, and a disagreement is never hard — **high**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - `materialize_dimensions` runs only at the API commit points (`api/main.py:702`, `:1271`), after the pipeline
    verified. It calls `_apply_thickness_to_extrude` (`resolve.py:679-711`).
  - A dotted `<profile>.t`, which is how the VLM spells thickness, beats the merge's OCR `thickness` regardless of
    source, and the fallback is `max()` over every thickness-like dimension.
  - Verify's `_hard_dim_row` exempts every thickness target (`verify.py:1131-1138`), and sanitize only clamps above
    `max(8t, 25)`.
  - So the pipeline verifies at 3.2 and the job ships at the model's 10.
- **Example.** The sheet says `SPHC 3.2t`, and Qwen says `plate.t = 10` (as on KS-452 page 2). The merge sets 3.2,
  the pipeline verifies 3.2, the commit sets 10, and nothing objects → `QUOTE_READY` at three times the material.
- **Solution.**
  1. When the committed height differs from the harvested gauge (or any `ocr_callout` thickness) by more than about
     5 %, write `metadata.thickness_conflict` and raise a hard `thickness_conflict` that `_hard_dim_row` does not
     exempt.
  2. Rank candidates by `_evidence_rank` rather than spelling or `max()`.
- **Watch out.**
  - Joined documents legitimately carry several gauges (KS-452 has three), and
    `test_each_part_keeps_its_own_thickness.py` pins per-profile values. Scope the override and the conflict to
    single-body IRs, or compare each part only against gauges read on its own page.
  - Compare against the harvest's single best value, not every thickness token, or the `0.25 vs 0.5` noise
    `verify.py:1131` suppresses comes back. This half is the more important one.
- **Found as.** vlm-to-geometry-03, evidence-resolution-03, readiness-gates-08.

### C3 · `best_sheet_thickness` never prefers the material gauge; the thinnest token wins silently — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.** Both branches append to one list and `min()` wins (`merge.py:329-349`). A title-block `SPHC 3.2t`
  has no priority over a bare `肉厚 2.0` or a doc-lane `t=2.3`. The comment "the operator sees the clarify either
  way" (`:396-399`) has no implementation behind it.
- **Solution.** Tier the choice: material/labelled gauges first, then bare `t=`, then the fallback. Always record
  `metadata.sheet_thickness_candidates`. Raise `gauge_conflict` only for single-part jobs, only within the winning
  tier, and only for values that still differ after snapping to stock.
- **Found as.** evidence-resolution-07.

### C4 · The Gemma designer brief overwrites thickness and hole Ø, pads hole counts, and defaults Ø to 7.0 — **high**

- **Reaches quote_ready?** Yes for hole diameters on holes no dimension targets. Thickness is usually undone at
  commit (C2), except on IRs with no thickness dimension.
- **Problem.** For multi-page documents (`FACTORY_DESIGNER` on by default), `apply_designer_fusion` runs *after*
  the merge and the fabrication guard (`vision/factory_designer.py:344-383`). It:
  - sets every extrude to `brief.thickness_mm`;
  - writes one `brief.hole_diameter_mm` onto every hole, so a mixed φ13/φ10 row becomes all φ13;
  - sets implausible Ø to `7.0`, a number from nowhere;
  - pads holes to `brief.hole_count` at `[0, 0]`;
  - truncates the VLM's holes to the brief count.

  None of this carries provenance.
- **Solution.**
  1. Treat the brief as a proposal: express its values as dimensions with source `designer`, ranked below `vlm` and
     added to `PROPOSED_SOURCES`.
  2. Fill a hole's Ø only when it has none, stamp `size_source`, and raise a `hole_size_unread` standing note.
  3. Stop truncating the VLM's holes, and re-run `flag_fabricated_extrude` after fusion.
- **Watch out.** The fusion's padding feeds `recap_after_extent`, a measured fix on RK01-00-002. Removing the pad
  can raise `feature_count_underfit` on jobs that are quote-ready today.
- **Found as.** evidence-resolution-06.

### C5 · The bend repair invents gauge, inner radius, angle and form — **high**

- **Reaches quote_ready?** Yes, on the bend-dict branch whenever a length is stated.
- **Problem.** `_infer_bend_meta_from_ocr` (`cad_j_repair.py:454-487`):
  - defaults thickness to 2.0 when every reader fails;
  - takes the inner radius from the first `R\s*\d` anywhere, case-insensitive, so "for 12", "Diameter 13" and a
    corner R5 all match;
  - always assumes 90°;
  - falls back to the two largest linears for the legs.

  `_repair_bend_to_l_profile` builds one 90° L for every bend, so a `Z曲げ` becomes an L. Only `width` is ever put
  in `fabricated_dimensions`.
- **Example.** KS-452 page 2, `t3.2 Z曲げ ℓ=2582`, is built as a single L and verifies clean.
- **Solution.**
  1. Return the list of defaulted values. The defaulted 2.0 gauge goes into `fabricated_dimensions`, so it becomes a
     hard `synthetic_dimension`.
  2. Record the assumed radius and angle as a standing note (`bend_radius_assumed`), not as hard: most drawings never
     print them.
  3. Match the radius only on uppercase `R`, `内R` or `曲げR`, without `re.I`.
  4. Decline (keep `bend_geometry`) when the text names a multi-bend form (Z曲げ, コ字/U, hat).
- **Watch out.** Declining Z/U reverses the recorded "single-page Z/L pages come back formed" win: the part goes back
  to a flat plate with a hard `bend_geometry`. That is honest, but decide it explicitly.
- **Found as.** repairs-fabrication-02.

---

## 6. Group D — disagreements resolved silently

### K2 · The VLM ranks equal to a printed OCR callout — **high** (from the earlier review)

- **Problem.** `resolve.py:285` has `"vlm": 5`, the same rank as `"ocr_callout": 5`.
- **Solution.** Rank `vlm` below `ocr_callout` and `ink_span`, then run the corpus serially and compare geometry.

### D1 · Between two top-ranked readings the larger wins, and verify hides the loser — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - When readings within 20 % of each other compete, `_pick_edge` returns `max(close)` (`resolve.py:504-515`) and
    records nothing.
  - Verify then suppresses every mismatching tolerance row on a target once any row on that target matches
    (`verify.py:1080-1129`). That rule was written for duplicate OCR labels, not for independent lanes.
- **Example.** A labelled `Overall Width: 1100` (OCR) and the VLM's `plate.w = 1150` → 1150 wins, and the OCR row is
  hidden.
- **Solution.** Record `metadata.edge_conflicts` when the top pool holds distinct values from *different* sources.
  Raise `dimension_source_conflict` only for mismatching rows whose source differs from the matching row's, with a
  tolerance band. Same-source duplicates (φ100 / φ90 on a flange) stay suppressed.
- **Found as.** evidence-resolution-04.

### D2 · A doc-lane "labelled overall" overwrites the plate as an OCR read and leaves the VLM's size off the ballot — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.**
  - `labelled_overall` exists to read the doc lane's `**Total Width:** 1394 mm`, but the merge discards chunk
    sources, stamps the match `ocr_callout`, overwrites the rect unconditionally, and skips `read_w` / `read_h` for
    the VLM's prior size (`merge.py:819-866`).
  - 407-HX measured exactly this kind of section-vs-outline confusion.
- **Solution.** Carry chunk provenance into the merge, and stamp a doc-lane-only label `doc_lane` with its own rank.
  Always put `read_w` / `read_h` on the ballot. Raise `extent_label_conflict` beyond about 5 % against ink or
  positioned bindings instead of overwriting silently.
- **Watch out.** Ranking `doc_lane` below `ink_span` could let a wrong ink span beat a correct label (the 407-HX win).
  Flag the conflict rather than letting rank decide.
- **Found as.** evidence-resolution-09.

### D3 · Hole diameters skip the evidence ranking; the last dimension in the list wins, even over an operator edit — **medium**

- **Reaches quote_ready?** Only when the competing dimensions use the identical target spelling. With the VLM's
  dotted `hN.dia` it surfaces as a hard `dimension_mismatch`.
- **Problem.** Hole Ø is assigned in list order (`resolve.py:424-434`, `:453-472`). The merge appends `ocr_hole_d` =
  the smallest φ in the text, bound to the smallest hole, whatever mix of callouts the sheet has.
- **Solution.** Collect per-hole Ø candidates `(value, id, source)` and choose with `_pick_by_evidence` (operator →
  read → vlm), treating dotted and undotted spellings as the same hole. Bind `ocr_hole_d` only when the sheet has a
  single hole size or the hole already agrees with it.
- **Found as.** evidence-resolution-08.

### D4 · OCR's printed φ corrects only one VLM hole; the rest keep the model's Ø — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.** The merge writes `min(printed φ)` onto the single smallest VLM hole (`merge.py:945-956`). No check ties
  each hole's Ø to a stated callout.
- **Example.** `4-φ10 2-φ13`, and the VLM reads `[12, 12, 12, 12, 13, 13]` → result 1 × Ø10, 3 × Ø12, 2 × Ø13.
- **Solution.** For every hole not within tolerance of a stated size (use `stated_hole_sizes`, which also reads
  `M8` / `キリ`), snap to the unique nearest stated size and add a per-hole `ocr_callout` dimension. Otherwise raise
  `hole_diameter_unread` as a standing note.
- **Watch out.** Sheets whose OCR is unusable (KS-452 page 1) will move to review. That is honest, but baselines shift.
- **Found as.** vlm-to-geometry-11.

### D5 · The "two largest numbers" extent guess re-enters as a VLM reading — **medium**

- **Reaches quote_ready?** Yes, when there is no labelled overall and no rank-5 ink/OCR edge.
- **Problem.**
  - For a bare VLM rect, `_normalize_vision_ir` takes the two largest linears anywhere in the answer, always with the
    larger as the width (`extract_sketch.py:668-677`).
  - The merge then balloted that as `vlm`, rank 5 (`merge.py:838-866`), so the heuristic the OCR lane ranks 1
    (`extent_guess`) now outranks OCR. This is the RK01 "80 × 65 is the hole pitch" failure at a higher rank.
- **Solution.** Record `metadata.extent_backfilled`, ballot those values as `extent_guess` oriented via
  `_orient_extent_pair`, and raise a standing `outline_extent_unread` when W/H rest only on guesses.
- **Watch out.** Do not remove the fallback outright: a bare rect would then fail validation and the job would lose
  all geometry.
- **Found as.** vlm-to-geometry-10.

### D6 · The self-consistency rename moves an undeclared slot's `.w/.h` onto the plate — **high**

- **Reaches quote_ready?** Yes, in the common case where the plate's own extent is matched by another row.
- **Problem.** `rebind_attribute_targets` (`vision/ir_self_consistency.py:117-138`) treats *any* undeclared root
  carrying `.w` / `.h` as a naming slip for the sole rect. An undeclared slot or window is exactly such a root, so its
  size becomes the plate's size (rank-5 `vlm`) and the hard `dimension_target_missing` is silenced. If the rect was
  bare, the plate size is back-filled from the slot's numbers.
- **Solution.** Rename `.w` / `.h` only when the root is not also named by a cut op or by a position attribute
  (`.x`, `.y`, `.center*`). The measured slips (596-BIN, 182-NAM) were `.t` and stay covered.
- **Found as.** vlm-to-geometry-04.

### D7 · Extent-vs-scale disagreements are only note strings — **medium**

- **Reaches quote_ready?** Yes, but only when Pipeline A's IR ships. The VLM route does not carry the binding at all.
- **Problem.** `dimension_binding.py:406-431` records `*_disagrees_with_scale` (5 % up to 2×) and
  `side_view_height_disagrees` as strings that nothing reads. The re-projection gate the comments rely on is advisory
  by default.
- **Solution.** Raise a quote-critical `extent_scale_disagreement` from the record beyond about 10 %, except when the
  scale itself came from unverified spans.
- **Found as.** evidence-resolution-10.

### K3 · Doc-lane markdown is merged into `ocr_text` (K-034) — **high**; K4 · the score rewards reading less (L-018) — **medium**; K5 · a disagreeing ink/OCR Ø is only a note — **medium**

These three are from the earlier review; see that review for detail.

- **K3 solution.** Keep the doc lane in its own field with its own source. Note that D2 and A5 are both
  consequences of K3.
- **K4 solution.** Add an `evidence_score` beside the verify score: OCR characters read, share of holes with a read
  position, VLM-only count.
- **K5 solution.** Turn the note into a `diameter_conflict` standing note, and first check whether the drawing is to
  scale (hand sketches are not).

---

## 7. Group E — repairs that invent or delete geometry

### E1 · The OCR bolt repair turns a plate into a disk, invents a P.C.D. and phase, labels the holes `read` and deletes the flags — **high**

- **Reaches quote_ready?** Yes. Verified at both call sites and confirmed by hand at the API site.
- **Problem.**
  - An `unknown` family is promoted to `disk` from any `n-φ` count ≥ 2: `api/main.py:1254-1256`,
    `vision/factory_pipeline.py:3894-3896`, `vision/pipeline_a.py:712-714`.
  - At the API, the family comes from `metadata.part_family`, which the VLM route never writes. So *every* VLM job
    is "unknown" there, even when the conductor said "plate".
  - `repair_disk_bolts_from_ocr` accepts `disk` with no circle outline (`cv_live.py:202`). With no printed P.C.D. it
    uses **0.8 × width** (`:283-285`) at angle 0.
  - The placed holes carry only `source: ocr_pcd`, which the schema drops, so they default to `read`.
  - It deletes `hole_position`, `hole_pattern_unresolved` and `pcd_inferred` (`:336-341`).
  - The API also pops `vision_degraded` (`api/main.py:1266`).
  - `ocr_bolt_pcd_source = "0.8od"` is read by nothing.
- **Example.** A 150 × 150 plate with corner holes, `4-φ11`, and holes laid out by the VLM. The API repair produces a
  bolt circle at (135,75), (75,135), (15,75), (75,15), labelled read, with no flags → `QUOTE_READY`.
- **Solution.**
  1. Use one shared disk-evidence helper at all three sites: a circle outline entity, disk words, or triage
     `shape == disk`. Never a hole count alone.
  2. When the P.C.D. was inferred, keep `pcd_inferred` as a standing note derived from `ocr_bolt_pcd_source`, and do
     not delete `hole_position`.
  3. Record an assumed phase as a separate note (`bolt_phase_assumed`).
  4. Stop popping `vision_degraded` when the outline came from the OCR fallback.
  5. Record `metadata.bolt_repair_family`.
- **Watch out.**
  - Keep the unknown → disk promotion for real flanges that have a circle outline. JA OCR often leaves the family
    unknown on them (`verify.py:1159`).
  - Stamping `callout_layout` whenever the angle "was not stated" would flag almost every flange, because no parser
    reads angles. Stamp the laid-out label only when the P.C.D. itself was inferred.
- **Found as.** repairs-fabrication-04, readiness-gates-04, pages-parts-family-02, and the correction in
  vlm-to-geometry-08.

### E2 · The API finalize force-applies the bend repair and drops every feature — **high**

- **Reaches quote_ready?** Conditionally: a length must be stated (so no `synthetic_dimension`), and the dropped holes
  must have had no `n-φ` callout.
- **Problem.**
  - At every commit, a flat rect IR on a sheet with bend words is replaced by the constraint-graph L whenever the
    result contains a `sheet_bend` (`api/main.py:733-755`).
  - `repair_verifies_better` is not consulted, and `operator_confirmed` is ignored, although the block 50 lines later
    respects it.
  - The replacement has `features: []` and keeps only a few metadata keys, so the holes, `cv_circle_count` and the
    standing-note records are all lost.
- **Solution.**
  1. Route it through `repair_unbuildable_geometry` / `repair_verifies_better`, and skip it when `operator_confirmed`.
  2. Record `metadata.bend_repair_dropped_features` and raise it as a standing note.
  3. Copy `cv_circle_count` and the standing-note keys into the new IR.
- **Watch out.** Re-measure KS-452 pages 2–3, where this is how single Z/L pages become formed.
- **Found as.** repairs-fabrication-03.

### E3 · The repair acceptance rule has no "may not cost a hole" guard — **medium**

- **Reaches quote_ready?** Yes, when the lost holes had no `n-φ` callout.
- **Problem.**
  - `repair_verifies_better` accepts outright if the result verifies ok or the score rose
    (`vision/factory_pipeline.py:3970-3978`). Features before and after are never compared.
  - The bend repair returns `features: []`, and the perimeter repair replaces all holes.
  - The only loss guard, the body count, covers joined documents only.
- **Example.** A flat plate with 3 located holes and `L曲げ ℓ=500`. The L repair wins on score (0.65 → 0.9) and the
  holes vanish; the only trace is a warning.
- **Solution.** When a repair has fewer holes, or lost a located hole, require it to declare
  `metadata.features_dropped` (raised as a standing note). Apply the "introduced ≤ declared" check even when the
  score rose, for feature-loss codes.
- **Watch out.** A blanket refusal would reject every L repair on a bent part with holes (the recorded KS-452 "two
  formed" result). Declare-and-flag instead.
- **Found as.** repairs-fabrication-05.

### E4 · Once any repairable code opens the gate, `hole_count` and `dimension_match` run too, with no record — **medium**

- **Reaches quote_ready?** Usually not on the first pass (the code that opened the gate often stays). It does after
  the operator clears that blocker and resubmits.
- **Problem.**
  - `repair_ir_from_verify` runs every operator whose trigger is present, including `hole_count` (a midline row) and
    `dimension_match`.
  - `dimension_match` overwrites the first rect with the **two largest linears on the sheet**, on any mismatch, with
    no source or flag (`cad_j_repair.py:43-84`).
  - The loop discards normalize's notes (`:989`) and stamps the same `cad_j_repair` record whatever ran (`:1003`).
- **Solution.** Give the verify-gated entry an allow-list of operators. Record `cad_j_repair.applied` (the operator
  names). Have `dimension_match` stamp `extent_guess` or add to `fabricated_dimensions` when it actually fires. Keep
  the normalize notes.
- **Found as.** repairs-fabrication-06.

### E5 · `normalize_holes_in_plate` re-lays **every** hole when one hole is outside — **medium**

- **Reaches quote_ready?** Yes, through A1.
- **Problem.** If any hole fails the radius-aware containment test, `redistribute_linear_holes` lays *all* holes out
  as an even midline row, including read, chain-located and CV holes (`hole_normalize.py:737-785`). The note counts
  only the outside holes. This is the swap `_repair_hole_count` refuses ("a row of guesses is not worth a located
  hole"), running unguarded in a helper that runs on every route and after every repair round.
- **Solution.** Move only the outside holes. Never move `read`, `margin_pitch_chain` or CV holes; flag them
  `holes_off_plate` instead. Report and record the number actually moved.
- **Found as.** repairs-fabrication-08.

### E6 · `feature_cap` drops holes silently and checks containment against the first rect only — **medium**

- **Reaches quote_ready?** Yes, when the dropped holes had no `n-φ` callout.
- **Problem.**
  - Holes dropped as impossible or outside are recorded only in `metadata.feature_cap`, which nothing reads.
  - `_primary_rect` is the first rect. On an IR with two side-by-side plates, every hole on the second plate is
    "outside" and dropped (`feature_cap.py:370-421`).
- **Solution.** Test containment against every add body, or skip the containment rule when there are several.
  Raise `hole_dropped_by_cap` from the record. Re-run the cap after `split_disjoint_bodies`.
- **Watch out.** `test_feature_cap.py:56-84` asserts `['hole_count_overrun']` exactly. Update it deliberately.
  Duplicate drops are silent by design and correct.
- **Found as.** repairs-fabrication-09.

### E7 · The circle-profile solver can turn an unplaced bolt hole into a centre bore — **medium**

- **Reaches quote_ready?** Only when OCR states no hole count; with a count, E1 overwrites the result.
- **Problem.** Centreless holes on a disk get the filler `[0, 0]`, so they all look "at centre". `max()` then promotes
  the first equal-Ø hole to a bore and places only N − 1 on the ring (`extract_sketch.py:404-407`).
- **Solution.** Exclude filler-centred holes from bore candidacy, and require the bore's Ø to be strictly larger than
  the ring's.
- **Found as.** vlm-to-geometry-08.

---

## 8. Group F — part family and topology

### F1 · A VLM revolve makes verify call the part a shaft, so no topology gate can fire — **medium**

- **Reaches quote_ready?** Unclear. No flag fires; whether the emitters produce something objectionable was not traced.
- **Problem.** `infer_part_family` returns `shaft` for any IR revolve before checking plate wording
  (`verify.py:137-143`). The only topology gate checks shaft-with-plate-extrude. Every plate guard (sanitize, gauge,
  bend, fabrication) skips a revolve.
- **Solution.** Raise a hard `topology_mismatch` when a revolve meets `classify_part_family(ocr_text) ∈ {PLATE, BEND, TRAY}`.
- **Watch out.** Do not key it on `_PLATE_KEYWORDS`. That regex includes フランジ, 板厚 and `t=`, so every correctly
  revolved flange would be flagged. Keep disks exempt.
- **Found as.** vlm-to-geometry-09.

### F2 · "Polygon + extrude" is treated as proof of a formed part and suppresses `bend_geometry` — **medium**

- **Reaches quote_ready?** Yes.
- **Problem.** Any non-rectangular flat blank is an extruded polygon, and three places treat it as "already formed":
  - verify's `_ir_is_flat_rect_solid`;
  - `stamp_drawing_complexity`;
  - the refresh (`api/main.py:826-839`).

  The refresh's bend-repair gate also excludes polygons. A real formed model carries a `sheet_bend` op or
  `metadata.cad_j_bend_repair`, and none of these checks looks for either.
- **Example.** `t3.2 L曲げ`, traced as a 6-point flat polygon extruded 3.2 → quoted as a flat plate.
- **Solution.** Use one predicate everywhere: a `sheet_bend` op, `cad_j_bend_repair`, or a formed family, plus
  polygon + extrude only where the extrude clearly exceeds the gauge (a cross-section, not a blank).
- **Found as.** readiness-gates-09.

### F3 · A text-vs-look family disagreement is recorded and never shown; `FACTORY_FAMILY_FROM_VISION=on` does not change the solid — **medium**

- **Reaches quote_ready?** Yes, narrowly: only when neither the OCR nor the doc lane writes a bend word.
- **Problem.**
  - `_family_with_vision` changes only `ingest_family`, which gates the doc lane. The built solid's family comes from
    text (`classify_part_family`, `ir_from_constraints.py:1453-1459`, `constraint_graph.py:331-336`).
  - `family_disagreement` is read by nothing.
  - It is also page 1's look even after narrowing to another page, and the child observations overwrite each other.
- **Solution.**
  1. Raise a `part_family_disputed` standing note when the look disagrees *and* the built solid matches the text
     side. Measure how often the look disagrees first.
  2. Use the look for the page actually modelled, and key observations by child.
  3. Either wire mode `on` into Pipeline A's family or correct its documentation.
- **Found as.** pages-parts-family-05 (related to K-037).

---

## 9. Group G — pages and parts

### G1 · Part scope is stamped on only two exits — **high**

- **Reaches quote_ready?** Yes, most plausibly through the better-read swap.
- **Problem.** `_stamp_part_scope(..., autoselected=...)` runs only on the degraded-merged and main routes. These
  exits ship an autoselected part with no flag, `parts = []` (the picker empties and `/split` refuses) and no record:
  - `_keep_the_better_read` in the public wrapper;
  - the degenerate-arc route;
  - the grounded Pipeline A route;
  - the OCR fallback (which writes `multi_part_autoselected: False` explicitly).
- **Solution.** Stamp part scope once in the public wrapper after `_keep_the_better_read`, as `_PAGE_REPORT` /
  `_OBSERVED` already are, skipping joined documents. Pass `autoselected` at `factory_pipeline.py:3095`. Record
  `metadata.part_selected_by = pipeline | operator`.
- **Watch out.** This is a prerequisite for the part-scope half of A1.
- **Found as.** pages-parts-family-03.

### G2 · The multi-part join lists parts that have no body and drops the children's evidence — **high**

- **Reaches quote_ready?** Yes (through A1) for empty children and cut-first children.
- **Problem.**
  - `combine_page_irs` appends a page to `modelled` before three "skip this child" branches: no entities, a leading
    cut, or forming-only ops (`page_catalog.py:468-519`).
  - So `pages_modelled` and the part picker list parts with no body. The pipeline re-stamps the same over-count
    (`factory_pipeline.py:2208`, `:2213`).
  - The join builds fresh metadata and drops each child's `vision_degraded`, `slot_length_unread`,
    `corner_radii_from_ink`, `outline_reseated_in_extent` and `multi_body_split`.
- **Solution.**
  1. Count a page only after it contributes a body.
  2. Record `metadata.parts_without_body` and raise `part_not_modelled` from it.
  3. Carry the children's evidence keys forward, and correct the two pipeline counters.
  4. Make `bend_dropped_on_join` say "not built" when no extrude remained.
- **Found as.** pages-parts-family-04.

### G3 · Part markers can anchor on hole callouts; notes lists become part catalogs; an unlocated selected part is read from the whole sheet silently — **medium**

- **Reaches quote_ready?** Yes for (c) on an operator selection. (a) and (b) reach it only through A1.
- **Problem.**
  - (a) `_LABEL_TOKEN` (`part_catalog.py:93`) accepts `2-φ6`, `2.3`, `1:1` as labels 2 or 1 (no `(?!\d)` guard;
    `-` is a separator).
  - (b) `extract_part_catalog` turns any numbered notes list into parts.
  - (c) When a selected part cannot be located, every lane reads the whole sheet with only a trace note
    (`factory_pipeline.py:2542-2546`).
- **Solution.**
  1. Reuse the catalog's `(?!\d)` guard, and reject `-`, `x` or `×` followed by φ or a digit.
  2. Add a block-level notes exclusion (numbered lines under 注意事項 / 備考 / Notes).
  3. Stamp `metadata.part_scope = "whole_page"` and raise `part_not_located` from it.
- **Found as.** pages-parts-family-06.

### G4 · Ink and model part counts are compared in only one narrow case — **medium**

- **Reaches quote_ready?** Likely, when two stacked parts are read as one.
- **Problem.** The comparison runs only when the ink found ≥ 2 parts on a lone page. It never runs when the model
  counts ≥ 2 and the ink finds none, or on any page of a multi-page document, and there the veto cannot act either.
- **Solution.** Record `{page: {ink, looked}}` on every page in both paths, and apply the veto per page in the
  multi-page loop.
- **Watch out.** Turning the model's count into a hard gate makes an unmeasured opinion a readiness rule. Measure the
  disagreement rate first; the design is "record, act on by nobody" until then.
- **Found as.** pages-parts-family-07.

### G5 · Which pages the vision model sees is never recorded, and triage is ignored — **low/medium**

- **Reaches quote_ready?** Unclear. It depends on what the model proposes from the pages it saw.
- **Problem.** By default the designer's `primary_geometry_page` plus the conductor's `max_vision_pages` decide the
  pages. Triage verdicts are not consulted, and dropped drawing pages are not recorded. `_vision_pages` also has a
  latent off-by-one on a leading `<PAGE>`, reachable only with `FACTORY_DESIGNER=0`.
- **Solution.** Record `vision_pages_used` / `vision_pages_dropped`, prefer triage-positive pages, and fix the latent
  split.
- **Found as.** pages-parts-family-08.

### G6 · Page-based part selections (`page-01`, `page-01b`) cannot be read at all — **low** (loud, but it blocks the remedy)

- **Reaches quote_ready?** No. The failure is flagged `part_selection_invalid` and produces no geometry.
- **Problem.**
  - After the page lock, the mechanical stage always calls `select_part_text`, which knows only `part-NN` ids, so
    every page id ends in `part_selection_invalid` with no geometry.
  - `page_from_part_id("page-01b")` returns 1, and nothing re-crops the second part.
  - So `/select-part` and `/split` on a joined document produce stubs. That is the very remedy the multi-part notes
    tell the operator to use.
- **Solution.** Skip `select_part_text` when `page_from_part_id` resolves. For a suffixed id, re-crop the nth part
  on the locked page with `_padded_part_box`, passing the sheet notes. Add end-to-end tests for page-id selection
  and split.
- **Watch out.** Once A1 and G1–G2 are fixed, many jobs will need this remedy, so fix it alongside them.
- **Found as.** pages-parts-family-09.

---

## 10. Recommended order

Each step is small and separately testable. Run the corpus **serially** after each step, watch for tunnel drops,
and compare geometry and review reasons, not verify scores (L-018).

| Step | Fix | Why this order |
|---|---|---|
| 1 | **A1** hole branch + records for the listed codes; **G1** part scope in the wrapper | Nothing else is visible to the operator until the commit point stops erasing flags |
| 2 | **A2, A3, A4, A6** | Small, local changes to the readiness gate itself |
| 3 | **K1, B1, B2, B3** provenance labels; stop defaulting unstamped holes to `read` | Once A1 exists, correct labels turn directly into review items |
| 4 | **E1** bolt repair, **E2** forced bend repair, **E5** normalize | The three repairs that fabricate or move geometry on common inputs |
| 5 | **C1, C2, C4** thickness | Material cost; needs care for multi-gauge joins |
| 6 | **A5** full text at commit, **K3** doc-lane separation | Changes what verify sees, so expect the largest baseline shift |
| 7 | **D1–D7, K2, C3, C5, E3, E4, E6, E7** | Conflict records; each needs a corpus measurement |
| 8 | **F1–F3, G2–G6, A7, A8** | Family, parts and operator round-trips |

**A structural fix worth considering at step 3:** give `HoleFeature.position_source` a default that means "nobody
stamped this" and is treated as laid out, instead of `read`. Every hole-building path that forgets to stamp would
then fail safe. Add the new value to the Literal and to `test_every_provenance_is_valid` at the same time, or every
IR fails validation and ships no geometry (see the `position_source` comment in `ir.py`: `pitch_centred` did
exactly this for a fortnight, measured 2026-09-11).

---

## 11. Relation to the "evidence-first refactor" proposal

That proposal's direction is confirmed by this audit, but its main premise is off. It assumes the pipeline lacks
provenance and flags. In fact most of that machinery exists, and it is **discarded at the last hand-off (A1)**. The
cheapest route to "no VLM-only or guessed geometry at `quote_ready`" is therefore not a new ProposalIR layer:

1. Keep the flags that already exist (A1, A2, A3).
2. Stop labelling guesses as `read` (group B).
3. Stop letting a few repairs invent geometry silently (group E).

A ProposalIR / evidence-score layer can come later, on top of a pipeline whose existing flags actually reach
readiness.

---

## 12. Audit record

- 5 finder agents and 5 refute-first verifier agents; 959 tool calls; about 3.45 M subagent tokens; 29 minutes.
- Raw findings with full verifier reasoning: session task output `wo14v9moy` (not committed).
- Verdicts: 34 confirmed, 16 partially confirmed with corrections, 0 refuted.
- Hand-verified in code for this document: `api/main.py:306-316`, `:712-719`, `:1028-1038`, `:1250-1266`,
  `:2475-2483`, and `standing_notes.py:57-116` (no hole branch).
