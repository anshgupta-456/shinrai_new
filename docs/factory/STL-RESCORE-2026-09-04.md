# STL ground-truth re-score on HEAD `ecb731d3` — 2026-09-04

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Re-run of the 2026-09-03 run-4 measurement, on the committed and pushed HEAD, with the
same corpus (`D:\stl`, 5 drawing+STL pairs) and the same sampling config — `ATTEMPTS=3`,
`freq_penalty=0.15`, `dim_budget=12`, seeds `1000+attempt`, all repo defaults, so the
knobs did not have to be re-set to reproduce run 4.

Services: genius `:8003` and Qwen3.5-9B VLM `:8009` on the GPU box (192.168.2.69),
PaddleOCR-jpn `:8829`, local ingest `:8209`, gbrain `:8210`, factory API `:8420`
restarted on HEAD. Unlimited-OCR `:9010` was down, as in run 4.

Raw evidence: `scratchpad/rescore/pairs/<name>/` — inputs, job record, every recorded IR
stage, OCR text, repair status, log excerpt, score.

## Result: still 0/5. The score did not move; the DIAGNOSIS did.

| Pair | Extracted | STL truth | JSON repair? | Vision issue? | Final |
|---|---|---|---|---|---|
| complex_drawing_1 | w 495 · h 660 · t 6 — **all three exact** | 495 × 660 × 6 | **yes** (`fix_brackets`) | **no** | NO-CAD `dimension_mismatch` |
| complex_drawing_2 | nothing — no entities | 600 × 480 × 15 | no | **yes** | NO-CAD `multi_part_drawing`, `no_entities` |
| easy_drawing_1 | 72 × 54, **t 8 exact**, 153 features | 186 × 80 × 8 | **yes** (`largest_json_span`, `fix_brackets`) | **partly** — outline wrong, feature count runaway | NO-CAD `holes_off_plate` |
| normaldrawing_1 | **w 1150 exact**, h 765, t 32 | 1150 × 600 × 191 | no | **partly** — width exact, height/thickness wrong | NO-CAD `dimension_mismatch` |
| normaldrawing_2 | 20 × 20, t 2 | 220 × 761.6 × 19.2 | no | **yes** — 97 % off | FAIL wrong size |

The bracket bug reproduced exactly as recorded, on the same drawing, and the repair fired
(`[factory] vision JSON repaired via fix_brackets`). It is no longer costing us readings.
It was never the only thing standing between this corpus and a solid.

## The headline finding: on `complex_drawing_1` the pipeline HAD the right answer and discarded it

Its own final IR carries both of these, targeting the same field:

    w      495.0 -> plate.w        <- correct, matches the customer's STL exactly
    h      660.0 -> plate.h        <- correct
    t        6.0 -> plate.t        <- correct
    ocr_w  991.0 -> plate.w        <- OCR misread
    ocr_h  911.0 -> plate.h        <- OCR misread

and resolves the plate to **991 × 911**. Then `dimension_mismatch` fires — because ten
dimensions disagree with the geometry the resolver just chose over them. The part was read
correctly, and the pipeline reported that correct reading as a defect.

**This refutes the "outline doubling / chain-sum" hypothesis** recorded on 2026-09-03.
That reading rested on 991/495 = 2.002×, but 911/660 = 1.38×, so no single doubling
explains both. The real source is `metadata.source: constraint_graph` — Pipeline A built
a 991 × 911 plate from the OCR text (`991` and `0911` appear verbatim in the OCR dump of
this rotated JA scan), and the VLM's correct reading lost to it downstream.

## Root cause, confirmed by executing the code rather than reading it

`kernel/factory_kernel/resolve.py::_apply_dimensions::_pick_edge`. Its docstring says it
exists so that a *later OCR underfit* cannot overwrite a better labeled size — a real bug,
correctly fixed. But the rule it implements is **"prefer the larger"**, and that is not
the same property. A labeled dimension SMALLER than the entity's current value can
essentially never win: it must clear `best >= current * 1.5` or `best >= current * 0.9`.

Exercised directly on the candidate sets this run produced:

| candidates | entity | picked | truth | |
|---|---|---|---|---|
| labeled 495 vs `ocr_w` 991 | 991 | **991** | 495 | WRONG |
| labeled 660 vs `ocr_h` 911 | 911 | **911** | 660 | WRONG |
| labeled 1150 vs `ocr_w` 57 | 57 | **1150** | 1150 | ok |
| labeled 765 vs `ocr_h` 50 | 50 | **765** | 600 | wrong (for another reason) |

The guard works when OCR under-reads and fails when OCR over-reads, which is exactly the
asymmetry a "bigger is righter" heuristic produces. `normaldrawing_1` is the same rule
getting the right answer, which is why this was not visible before a corpus with both.

## Corrected failure classification

Not "the VLM cannot read drawings":

* **1/5 pure pipeline defect** — `complex_drawing_1`: extraction exact, resolver overrode it.
* **1/5 partial** — `normaldrawing_1`: width exact, height and thickness wrong.
* **3/5 genuine extraction problems** — `complex_drawing_2` (no entities at all),
  `easy_drawing_1` (outline wrong, 153 features), `normaldrawing_2` (97 % off).

Thickness is read correctly wherever it is read at all (6, 8 exact), which is consistent
with run 4's finding and is not a coincidence worth ignoring: the thickness lane is the
one with a dedicated harvest path.

## Evidence gap to close before the next run

**The raw pre-repair model bytes are not persisted.** `json_repair.txt` records that a
repair ran and which rules fired, and `ir_stage0` is the earliest parsed IR, but the exact
broken text is gone. For a lane whose headline bug was one character, that is the wrong
thing not to keep. One-line fix, before the next measurement.

## What this says about the next step

`_pick_edge` is a contained fix with a real regression risk in both directions, and it
needs the golden corpus to land safely — it is the rule that protects `normaldrawing_1`.
It should not be changed by intuition.

It is also precisely what §6 re-projection would have caught: a 991 × 911 plate does not
project onto a 495 × 660 drawing at any IoU. `verify_report.reprojection` was **null** on
every one of these five jobs — the check exists, is tested, and is not wired into this
path. That is §10's work, and this run is the argument for doing it.

---

## Addendum — 2026-09-04: what shipped after the re-score

In the founder's order, each verified against the corpus evidence above and gated on
the three suites (kernel 524 · vision 257 · api/eval 45, each with only its one
pre-existing failure).

1. **Resolver** (`84d10a8e` tests → `3a01593c` fix → operator stamp + `ocr_d1` fix in
   the §10 commit). Geometric dimensions carry `source`; `_pick_edge` ranks by it.
   The regression pair (495 must beat 991; 1150 must keep beating 57) is 5/5. Operator
   provenance is stamped on all three HITL write paths, by diff, never by blanket. The
   design review found and I closed a regression in the unstamped fallback (Ø100 → Ø9).
2. **Raw VLM persistence** (`43fd1738`). Every attempt: raw, repaired, rules, parsed,
   seed/attempt as sent, model/lane/pass. `<job_dir>/trace/extractions/`, no route.
3. **§10 re-projection spine.** `verify_report.reprojection` is non-null wherever the
   page can be read. Front view only, by design. One funnel for all eight verify sites.
   Gate is **advisory by default** (`FACTORY_REPROJECTION_GATE=hard` to block) because
   `MIN_VIEW_IOU` is uncalibrated. The resolver-side scorer exists, is fed, and is
   **off by default** (`FACTORY_EDGE_SCORER=1`).

**Found by the new check on its first run:** `merge.py` assigns the larger of "the two
largest linears" to WIDTH — parts are assumed wider than tall — and overwrites the
entity. A dimension-less 495 × 660 IR became 660 × 495 and scored IoU 0.60. Pinned in
`test_pipeline_reprojection.py`; the merge fix is a separate change.

**Known limit:** the silhouette check is scale-invariant. Aspect and shape, not scale.

### Next: the re-score, twice

The GPU box (`192.168.2.69`) went unreachable from this laptop during the session —
every port, including CPU-side PaddleOCR — so the re-score could not be run on HEAD.
When it is back, run `eval/run_stl_gate.py` on the five pairs **twice**:

    FACTORY_EDGE_SCORER=0   # scorer off — the report describes, nothing arbitrates
    FACTORY_EDGE_SCORER=1   # scorer on  — the ink arbitrates the two guessing branches

and compare per pair: resolved plate, `verify_report.reprojection.min_iou`, and which
branch (if any) the scorer changed. That gives the IoU distribution `MIN_VIEW_IOU` has to
be calibrated from, and the mask-quality evidence that decides whether the scorer earns
its default. Only after that: flip the gate to `hard`, and only at a threshold the
distribution supports — not 0.85 → 0.9 by intuition.

GPU note for that run: only the Qwen3.5-9B VLM on `:8009` is needed. The 26B genius on
`:8003` is optional for Factory (`FACTORY_QA_REQUIRED=0`) and can be released.

---

## Addendum — 2026-09-04 (later): the re-score ran, three times

The box came back. Three passes on HEAD, five pairs each, API restarted from the tree
before each so every pass ran exactly the code it claims:

| pass | config | score | what it isolates |
|---|---|---|---|
| A | scorer off | 0/5 | the shipped resolver + §6 report |
| B | `FACTORY_EDGE_SCORER=1` | 0/5 | whether the ink ever arbitrates |
| C | A + hole-centre fix (`b8e3b0ff`) | 0/5 | the verify defect the first pass exposed |

**The score did not move. Everything under it did.**

**The resolver fix holds on the real drawing.** `complex_drawing_1` resolves to
**495 × 660** in all three passes (`vlm` beats `extent_guess`); it was 991 × 911 before.

**§6 is live and it separates.** Front-view IoU on readable pages: the *correct* plate on
`complex_1` scores **0.78** (its CV outline is 13-cornered at aspect 0.83 against a true
0.75 — the mask, not the part, caps it); the wrong plates score **0.24** (`easy_1`, 72×54
vs 186×80), **0.59** (`normal_1`, 1150×765 vs 1150×600) and **0.62** (`normal_2`, 110×110
vs 220×761.6). On this sample a hard 0.85 would reject the one correct answer; the
advisory default was right, and a threshold near 0.7 is what the distribution suggests
— from n=4, which is not enough to flip the gate on.

**The scorer changed the resolved plate on 0/5.** Provenance decided every edge; the ink
was never asked. Off-by-default cost nothing and would have gained nothing here.

**Two blockers found and one closed.** (1) `tolerance._resolved_value` could not resolve
`hN.center.x/y`, so the ten *correct* hole-position callouts on `complex_1` were ten hard
`dimension_mismatch`es — any drawing that dimensions its holes was NO-CAD by
construction. Fixed test-first (`3f65be63` → `b8e3b0ff`), 528 kernel. (2) After that fix
pass C's `complex_1` still fails — because that run's VLM enumerated **152 holes** in a
4 × 38 grid stepping 20 mm to y = 760 on a 660-tall plate (pass A read 5). The runaway
loop pathology, ignoring `FEATURE_BUDGET=20`, which is a prompt instruction and not a
cap. Flagged, not fixed tonight: a deterministic post-cap belongs with the extraction
work.

**Passes were not comparable, and now they are.** Attempt 0 sent no seed, so three passes
read one drawing's holes three ways at temperature 0.1. Every Qwen9B attempt now carries
`seed = 1000 + attempt`, recorded as sent.

**`normaldrawing_2` was infrastructure.** Its zero-page reads in A and B are a PaddleOCR
`japan` engine on the box throwing `RuntimeError: could not execute a primitive` in the
text detector — first at 19:13 the previous evening after a run of 200s, 24 times since,
12 of its last 21 requests, intermittent per request (pass C got through), while the
separately cached `en` engine answered the same page. A cached predictor that broke once
and stayed broken. `0b6bd727` evicts such an engine and retries once (5 tests). Deploying
it means patching the box's checkout — a different fork, on Ansh's branch, with
`server.py` locally modified — and restarting his process. The patch is at
`/tmp/ocr-evict.patch` on the box and dry-run-applies cleanly; the action itself was
declined by the auto-mode classifier and is left for a human.

### Honest state per pair

| pair | resolved | §6 IoU | what stands in front |
|---|---|---|---|
| complex_1 | **495 × 660 × 6 — correct** | 0.78 | runaway hole enumeration (152 holes) |
| complex_2 | nothing | — | `multi_part_drawing`, no entities — extraction |
| easy_1 | 72 × 54 (wrong) | 0.24 | extraction; §6 flags it correctly |
| normal_1 | 1150 × 765 (height wrong) | 0.59 | extraction; §6 flags it correctly |
| normal_2 | intermittent OCR; 110 × 110 when read | 0.62 | box-side OCR engine, then extraction |

### Next

1. Deploy the OCR eviction on the box (human decision) and rerun `normal_2`.
2. Re-run the five with seeded attempts so passes are comparable; two runs of the same
   config should now be byte-identical per drawing — verify that first.
3. Cap runaway feature enumeration deterministically (extraction-side; not tonight).
4. With ≥10 readable pages scored, calibrate `MIN_VIEW_IOU` from the distribution.

---

## Addendum — 2026-09-05: the cap and the grammar (item 3 above), source-verified

Two changes, both deterministic, both on the one seam every vision lane returns through.
Neither has met the box: the GPU host was unreachable from the laptop for the whole
session, so what follows is what the suites prove, and the one thing only the box can.

**The feature cap** (`kernel/factory_kernel/feature_cap.py`, wired as
`factory_pipeline.cap_vision_result` before merge). Three rules, in order, each recorded
under `metadata.feature_cap`: duplicates collapse; a hole whose centre is outside the
outline in BOTH the corner-origin and centre-origin frame is dropped (skipped entirely
when no hole is inside — then the frame is wrong, not the holes); and when the sheet's own
callouts support N holes and the model produced far more (over `max(N+4, 2N)`), the N
best-supported are kept — inside the outline first, a printed φ next, emission order last —
and the job carries a HARD `hole_count_overrun`. No callout at all: the ceiling is the
prompt's feature budget and the code is `feature_count_overrun`. It never adds, moves or
resizes anything, and a no-op returns the same object.

Replayed against the pass-C shape (495 × 660 plate, 4 × 38 grid to y = 760, `5-φ9`):
152 → 5 holes, 20 dropped as off-plate, 127 as overrun, the plate untouched, `holes_off_plate`
never reached. Through the real pipeline (`test_feature_cap_wiring.py`) the plate comes out
as 660 × 495 — the merge transposition already pinned on 2026-09-04, unchanged by this and
still a separate fix.

**The grammar** (`vision/sketchir_grammar.py`, sent by the Qwen9B lane as
`response_format: json_schema`). A JSON Schema of exactly the document the prompt teaches,
in llama.cpp's convertible subset only (a test asserts no keyword outside it, and that every
object states `additionalProperties`, because llama.cpp and JSON Schema default it
differently). `maxItems` on every array carries the same budgets as the prompt sentence, from
the same environment. Both mini-examples in `cad_extraction.md` validate against it unchanged,
in the property order it declares — llama.cpp enforces declared order, so the schema follows
the examples rather than the other way round.

Fail-soft, measured by test: a 400/422 that names `response_format`/`schema`/`grammar` is
re-sent once as `json_object` on the SAME seed (a refusal is not a sample); any other 400 keeps
its meaning. Every attempt's record now carries `grammar` (the mode as sent) and
`schema_violations` (where the parsed answer departs from it). **That last field is the
box's verdict**: a `json_schema` attempt that comes back with violations means the server did
not sample under the grammar, and the log says so once, loudly. The 152-hole answer is such a
violation by construction (`features: 152 items > maxItems 20`).

**Gates.** kernel 552 passed / 1 failed (`test_parse_ocr_phi_misread_as_o_space`, pre-existing);
vision 293 passed / 3 failed — `test_repair_disk_bolts_center_origin_frame` (pre-existing) and
two `test_view_segment.py` cases that pass under `numpy<2` and fail under numpy 2.5, a
`HoughLinesP` unpacking in an unwired module, not this change. New: 29 kernel + 36 vision.
`git diff --check` clean.

**What only the box can say.** Whether this llama.cpp build compiles the schema. The next
re-score answers it from the record alone: `grammar == "json_schema"` with empty
`schema_violations` on every attempt means it did; `json_object_fallback` means it refused;
violations under `json_schema` means it accepted and ignored. Knobs:
`FACTORY_VLM_JSON_SCHEMA` (`json_schema` · `json_object` · `off`) and `FACTORY_FEATURE_CAP_MAX`
(default = the prompt budget), both in `deploy/product/docker-compose.yml`.

---

## Addendum — 2026-09-05 (later): the merge orientation, and per-view crops behind a flag

**The transposition is closed.** `merge._orient_extent_pair` orients the two largest OCR
linears by the entity the model drew: a pair that matches the entity (either order, 2 %)
keeps the entity's orientation; an unmatched pair on a portrait entity puts the larger
number on the HEIGHT; no entity size at all keeps the old larger-to-width rule. The pinned
test now asserts 495 × 660 stays 495 × 660 and the silhouette check passes it. The overwrite
itself is deliberately unchanged — CV scaling and `_pick_edge`'s "the entity is the guess"
mechanism both depend on it — so the tiny-OCR-overwrites-a-good-entity case
(`normaldrawing_1` without labeled dims) is still open and still needs the corpus.

**Per-view crops are wired, default OFF** (`vision/view_crops.py`, `FACTORY_VIEW_CROPS=1`,
`FACTORY_VIEW_CROPS_MAX=4`). For every page the extractor sees, `view_segment` finds the
views and each becomes a PNG at the page's native resolution under `<job>/view-crops/`,
primary first, appended AFTER the pages in the extractor's image list only — CV, the
re-projection mask, reverify and the part catalog keep reading the pages. Every lane (one-shot,
EUD, four-pass) labels a crop as *"a ZOOMED REGION of the same sheet, not a separate part …
do not list a feature twice"*; `feature_cap`'s duplicate rule stands behind the sentence. A
view covering ≥ 60 % of the page is not cropped (same pixels twice); no OpenCV, an unreadable
page, or a failed crop is a note, never a failure. Each extraction record now carries `pages`
and `crops` separately, so the A/B is attributable per attempt.

**Why OFF.** Unmeasured. The risk to measure is the model enumerating a hole once from the
page and once from the crop in different frames — the cap collapses exact duplicates, not
near ones. The next re-score runs the five pairs with the flag at 0 and at 1.

**Gates.** kernel 557 passed / 1 failed (the pre-existing φ-misread case); vision 309 + 2
passed / 1 failed (`test_repair_disk_bolts_center_origin_frame`, pre-existing) under a
`numpy<2` overlay — the two `test_view_segment` cases that fail under numpy 2.5 pass here.
New: 5 merge orientation, 7 + 4 + 2 view-crop tests. `git diff --check` clean.

---

## Addendum — 2026-09-05 (third): Pipeline A binds the extent to where it is written

**The source of 991 × 911.** Pipeline A's `_plate_dims` took "the two largest linears on
the sheet" as the outline. `kernel/factory_kernel/dimension_binding.py` replaces the
assumption with the sheet's own evidence: the outline `geometry_cv` already finds on the
page, and the OCR regions' bboxes. The width is the largest linear whose text sits in the
horizontal band directly above or below the outline (centred on it within 30 % of its
span, within 35 % of its span beyond the edge); the height is the same in the vertical
band. A number inside the outline is a feature dimension; a number outside both bands is a
table, a title block or another view, and is ignored however large. Either axis can come
back unbound, in which case that axis keeps the old guess and says so: each of `d_w` / `d_h`
now carries its own `source` — `ocr_callout` (a printed W×H), `ocr_positioned` (new, ranked
between callout and guess in the resolver and in `DimensionSource`), or `extent_guess`.
`metadata.extent_binding` records the outline, both bindings with their region ids, and the
band counts. Region bboxes are PDF points; `_units_per_px` converts at the render DPI, and
a bbox that fits neither convention positions nothing. `FACTORY_EXTENT_BINDING` (default on).

Found on the way and closed: `_RE_WXH` matched the `2x3` of `2x3-φ6`, so a sheet whose
first `x` was a hole grid became a 2 × 3 mm plate. A W×H followed by a diameter or thread
mark is a pattern, never an extent.

**The §3.2 re-read has a reader.** `vision/callout_reread.py` hands
`parse_dimensions_with_callout_reread` a reader over the rendered page's pixels through the
direct OCR service, one crop per unresolved callout, and swaps page 1's dimensions for the
merged list. `FACTORY_CALLOUT_REREAD` (default off — every crop is a round trip and the
50-crop gate has not been run on this build).

**Gates.** kernel 571 passed / 1 failed (pre-existing); vision 319 passed / 1 failed
(pre-existing), `numpy<2` overlay. New: 14 binding, 2 Pipeline A end-to-end (the 991 trap
on a real page, and the flag off), 4 re-read. `docs/sketchir.schema.json` regenerated for the
new source. `git diff --check` clean.

**Not measured.** How often a real sheet's OCR regions carry usable bboxes on the box
(the ingest lane does; the direct-OCR rescue path may not), and whether the bands' 30 % /
35 % hold on multi-view JIS sheets. Both are one re-score away: `extent_binding` is in
every Pipeline A IR now.

---

## Addendum — 2026-09-05 (fourth): the extraction lane is taught v2

**Two gaps under the prompt.** SketchIR v2 (paths, ordered add/cut ops, the pattern
features) has been in the kernel since §4 landed, and the model was never asked for it —
worse, it could not have arrived: `_normalize_vision_ir` had no `path` alias, so every path
the model emitted was dropped silently; and a `bolt_circle` / `hole_array` feature was carried
into the IR as a proposal and never became a hole. Both closed:

* the normaliser accepts `path` (and `profile`/`outline`/`loop`) with line/arc segments,
  coerced never invented — an arc without a radius is dropped, a path with no segment left
  is not a path — and keeps `op` on every extrude/revolve (`cut`, `subtract`, `pocket`,
  `through` all mean cut; silence means add, the v1 meaning);
* `hole_pattern.expand_pattern_features` turns a pattern feature into its holes from the
  numbers the model read — a P.C.D around the base profile's centre, a grid through
  `solve_hole_centers` in the BASE profile's frame (the first add-op's entity, so an
  L-bracket's window rect is never mistaken for the outline) — with the same refusals the
  solver already makes (no pitch, does not fit). It expands only when the model did not
  also enumerate the holes, and runs before `feature_cap`, so placed holes are counted
  against the sheet like any others.

**The prompt** (`skills/cad_extraction.md`) now has a v2 section — path outlines, the
feature tree with `op`, patterns as ONE feature — and a third mini-example, an L-bracket
with a through window and a `3-φ6.6 P30` row. That example is pushed through the real
normaliser, parser and both emitters in `test_v2_extraction.py`: a construct the prompt
teaches is a construct the kernel builds. **The grammar** gained `segments` (bounded at 64,
line/arc with `to`, `radius`, `sweep`), `closed`, and an ops budget of 6; the v2 example
conforms to it in the schema's declared key order.

**Gates.** kernel 578 passed / 1 failed (pre-existing); vision 325 passed / 1 failed
(pre-existing), `numpy<2` overlay. New: 7 pattern-expansion, 6 v2 extraction.

**Not measured.** Whether the 9B actually emits paths and pattern features when shown
these instructions, and whether it also enumerates the holes it was told not to (the
`already_enumerated` note in `metadata.pattern_expansion` will say). Both are visible on
the next re-score without any further code.

---

## Addendum — 2026-09-05 (fifth): geometry from the ink, first slice — vector PDFs

**The exact outline exists in the file.** A CAD-exported PDF carries the drawing as paths
and its callouts as positioned text; the pipeline rasterised it and asked a blurred contour
for the outline — the 13-cornered, aspect-0.83 outline that capped a correct part's IoU at
0.78 and kept §6 advisory. `vision/vector_pdf.py` reads page 1's path segments and text runs
through pdfium (`pypdfium2`, already a kernel dependency): segments in page space through
each object's matrix, béziers chorded to their end points, nested objects boxed by their
page bounds rather than mis-placed. `vector_outline` finds the part the way the raster lane
does — connected ink, drop the frame and the noise, keep the largest — on exact segments,
and returns the polygon when the ink chains into one closed loop. A scanned PDF has no
paths, reports `is_drawing = False`, and every caller keeps the raster path.

**Three consumers, no new signatures.** Pipeline A's extent binding takes the exact outline
bbox when there is one. The text runs become ingest-shaped regions (PDF points, top-left) when
the ingest supplied none — a lane that already positioned its text is never second-guessed.
And the polygon is left beside the rendered page as `<page>.png.vector-outline.json`;
`reprojection_masks` reads that sidecar before it reaches for the contour, so the §6 score on
a vector drawing is against the drawing's own ink. `FACTORY_VECTOR_PDF` (default on).

**Found on the way and closed.** `dimensions._match_region` bound a dimension to a region by
plain substring, so the feature dimension `60` took the bbox of the region that read `660`.
Both the exact and the numeric fallback match are now digit-bounded on both sides.

**Gates.** kernel 578 passed / 1 failed (pre-existing); vision 332 passed / 1 failed
(pre-existing), `numpy<2` overlay. New: 7 vector-PDF tests, including Pipeline A end to end
on a hand-written vector PDF (495 × 660 from the exact outline with 991 in the corner, the
sidecar written) and the mask preferring the exact outline over an unreadable raster.

**Not measured.** Which of the customer PDFs are vector at all (the five re-scored pairs
include at least one rotated scan), how CAD exporters nest their form objects in practice
(the `nested_object_boxed` note counts it), and whether dimension leaders on real sheets join
the outline's component and inflate its bbox — the tolerance is 0.4 % of the page.
`metadata.vector_pdf` on every Pipeline A IR reports segments, texts and notes.

---

## Addendum — 2026-09-05 (sixth): Phase 0 as one command

The box, the OCR service and the local ingest/brain services were unreachable, and the
STL corpus is not on this machine, so the Phase-0 run could not happen here. What could
be built is the instrument that makes it one command when it can.

**Per-job switches** (`kernel/factory_kernel/switches.py`). Every switch this week added —
crops, grammar, cap ceiling, extent binding, re-read, vector PDF, EUD, EUD multipass, the
re-projection gate, the edge scorer — now reads a job-scoped override before the
environment. The API takes `x-factory-switches: FACTORY_VIEW_CROPS=1,FACTORY_EUD=1` on the
upload, stores it on the job record (`switches`), and runs that job's pipeline under it.
The header is honoured only when the process runs with `FACTORY_ALLOW_SWITCH_OVERRIDES=1`
and is refused with 403 otherwise — an A/B that silently ran the default config would
report a difference never tested. Names are allow-listed; import-time constants (the Qwen
budgets, the render DPI) are deliberately not on the list, because they cannot change per
job and listing them would promise a control that does not exist.

**The runner** (`eval/phase0_ab.py`) runs the STL gate under the four Phase-0 configs
without an API restart and writes `phase0_report.md`: per config and pair, the verdict,
the resolved plate and its sources, the IoU, the grammar verdict per job (enforced /
ignored / refused, from `schema_violations`), the crops each attempt saw, the cap's drops,
the extent binding, and whether the page was vector; then the grammar totals, the IoU
distribution split by PASS/FAIL, and a suggested `MIN_VIEW_IOU` **only when the two
separate** — with the n, and a refusal to suggest below n = 10.

**Gates.** kernel 591 / 1 (pre-existing); vision 334 / 1 (pre-existing); api 10 / 0
(4 new: refused when disabled, stored when allowed, malformed → 400, the override is
active exactly inside the job's pipeline call and leaks nowhere); eval 42 / 0 (7 new).

**To run it:** start the API with `FACTORY_ALLOW_SWITCH_OVERRIDES=1`, then
`python eval/phase0_ab.py --pairs D:\stl --jobs-dir <FACTORY_DATA_DIR>`.

---

## Addendum — 2026-09-05 (seventh): the raster ink lane, slice one — faces

**The outline a scan states by line weight.** JIS and ISO draw visible edges thick and
everything else — dimension, extension, leader, hatch, centre lines — thin. A
morphological opening at ≈0.35 mm (`FACTORY_INK_THICK_MM`, 3 px at 200 DPI) keeps only the
thick strokes; the connected components of what remains of the background are the faces
of the drawing — the outside, the part's interior, each hole's interior. The largest face
that touches no page edge and does not span the page both ways is the part
(`vision/engineering_parser/ink_faces.py`), and its outer boundary is the outline as a
clean polygon: a leader cannot join it and a feature dimension drawn across the inside
cannot split it, because both are thin. Circular faces inside it are hole candidates in
pixels, for a later scale to bind. This replaces the 13-corner contour for scans in the
extent binder and — through the same sidecar the vector lane writes — in the §6 mask.
Hand sketches drawn at one weight, or an outline that is not watertight, come back `None`
with the reason, and the contour lane runs as before. `FACTORY_INK_FACES` (default on).

**Two things the tests found before the box could.** (1) The 3 × 3 blur before Otsu turns
a one-pixel line into a three-pixel grey band, and on a page with no true black Otsu keeps
the band — a one-weight sketch produced a "thick" outline. The weight filter now sees
strokes at their real width. (2) A wide margin makes the frame's interior 0.77 of the
page — under the area ceiling, and still not a part. Faces spanning > 85 % of both axes
are frames, the contour lane's own rule.

**Gates.** kernel 591 / 1 (pre-existing); vision 343 / 1 (pre-existing), `numpy<2`
overlay. New: 9 ink-faces tests — the busy sheet (thin frame, a leader touching the
outline, a dimension across the inside, dimension rows, text) yields four corners at
aspect 0.75; an L-bracket keeps six; a thick circle inside is one hole candidate; a
one-weight sketch and an open outline are refused with the reason; the face feeds the
§6 mask (right plate IoU > 0.95, transposed plate rejected); Pipeline A binds 495 × 660
against the face with 991 in the margin.

**Not measured.** The thick/thin split on real scans — pen pressure, fax degradation, and
exporters that draw everything at one weight — and whether 0.35 mm is the right cut at
the DPIs the customer sheets arrive in. The sidecar's `source` field says which lane
produced every mask, so the re-score can count faces against contours per drawing.

---

## Addendum — 2026-09-05 (eighth): the raster ink lane, slice two — dimension lines

**A number tied to the span it measures.** A JIS dimension line is a thin line with an
extension line perpendicular at each end. From the ink the weight filter classed as thin,
an opening with a long horizontal kernel leaves the horizontal runs and a long vertical
kernel the vertical ones; a run with a perpendicular run at BOTH ends is a dimension line
(`engineering_parser/ink_dimensions.py`). Text, arrowheads and hatching are shorter than
the kernel or not axis-aligned; a centre line crosses in the middle, not at its ends; a
leader has one end free; the outline's own edges are thick. Each line is a measured span
in pixels. `dimension_binding.bind_spans` gives each line the nearest number written on it;
`estimate_scale` takes the median px/mm and names the numbers whose ratio disagrees
(`outliers`) — an OCR misread on a dimension line is now a fact, not a surprise later.

**Three consequences.** (1) A span whose ends are the outline's edges names its axis by
construction, whatever the number: source `ink_span`, ranked with a printed callout (5) —
the 991 trap inverted, a smaller number on the outline's own line beats a larger one in
the band. (2) With a scale, an unbound axis is MEASURED from the outline's pixels: source
`cv`, side `measured`, so one bound dimension gives the second axis. (3) A bound axis that
disagrees with the pixels at that scale is noted (`height_disagrees_with_scale:911_vs_660`),
not overruled — the silhouette check is the gate on that.

**Two measurement biases fixed rather than tolerated.** A run's pixel count is one more than
its span (a line from 300 to 600 covers 301 pixels and measures 300). And the face
`ink_faces` finds is the stroke's INNER edge while a dimension is drawn to its centreline,
so a measurement from the face was short by one stroke width: the face now measures its own
stroke outward from its four edges and reports `centerline_px_extent`, which is what the
binder measures at — the synthetic 400 px part came out 646 mm before and 660 after.

**Gates.** kernel 596 / 1 (pre-existing); vision 350 / 1 (pre-existing), `numpy<2`
overlay. New: 5 binding (spans, scale, disagreement note), 7 ink-dimension (the busy sheet
yields exactly its three dimension lines — 300, 400 and 150 px — and none of the six
distractors; the inside number that does not match its span is the outlier; one bound span
measures the other axis to within 3 mm; Pipeline A reports both axes as `ink_span` with a
scale of support 2). `docs/sketchir.schema.json` regenerated for `ink_span`.
`FACTORY_INK_DIMENSIONS` (default on).

**Not measured.** Extension lines that stop short of the dimension line on real sheets
(the end tolerance is 1.2 mm), broken-line and diagonal dimensions (a stated recall limit),
and text placed beside rather than above the line on hand sketches. Every span, binding
and outlier is in `metadata.extent_binding` on the Pipeline A IR.

---

## Addendum — 2026-09-05 (ninth): the raster ink lane, slice three — holes at scale

**The holes the sheet drew.** Pipeline A placed holes only from text — a count, a pitch,
an offset, a P.C.D — and on most real sheets the positions are drawn, so the plate came
out with `hole_pattern_unresolved` and no holes, or CAD planning blocked on
`hole_pitch_x_missing`. `ink_faces` finds each hole as a circular face inside the part's
face; `dimension_binding` now knows millimetres per pixel. `kernel/factory_kernel/ink_holes.py`
joins them: centres relative to the outline's centreline box, y flipped to the kernel's
y-up frame, diameters corrected from the stroke's inner edge to its centreline. A printed
`n-φD` is the authority on the diameter when the ink agrees within 15 % (invariant #2); the
count is compared and a mismatch is a `hole_count_mismatch_note` clarify, never a silent
pick. Positions carry `source: cv`.

**Where it sits.** The ink evidence — outline, bound extent, scale, drawn holes — is now
computed BEFORE the constraint stage; `build_constraint_graph(drawn_holes=n)` replaces the
pitch/offset blocks with `hole_positions_from_ink` when the sheet drew what the text did not
tabulate. `ir_from_constraints` uses a solvable text pattern first (the ink is only
compared), else the ink, else the old clarify. `metadata.placed_from` says which.
A scale from the dimension lines is preferred; failing that, the bound extent over the
outline's pixels is the same measurement from the other end. `FACTORY_INK_HOLES` (default on).

**Found by the tests.** A glyph counter (the inside of a `0`) judged after the stroke
correction came out as an 8 mm hole; the inner radius is judged first now (under 2 px is
not a drawn circle).

**Gates.** kernel 605 / 1 (pre-existing); vision 351 / 1 (pre-existing), `numpy<2`
overlay. New: 9 kernel (frame flip, stroke correction, callout authority, disagreement,
no-scale refusal, the graph unblock) and 1 end-to-end: the dimensioned 495 × 660 plate with
two drawn φ40 holes yields both holes at the right millimetre positions, diameter from the
callout, `placed_from = ink`, no unresolved clarify.

**Not measured.** Whether real hole circles survive the weight filter as closed thick
faces (a hole drawn with a thin circle, or a centre-line cross through it, splits the
face), and the 15 % agreement band against real φ callouts. `metadata.ink_holes` carries
the count, the scale and every note on each Pipeline A IR.

---

## Addendum — 2026-09-05 (tenth): the side view's depth is the thickness

**`normaldrawing_1`, addressed.** A 1150 × 600 × 191 block was read as a 1150 × 765 × 32
plate: the width was right, the height came from a chained number, and the thickness from
a `t=32` the OCR produced somewhere — a block's stock gauge, or a misread; the drawing
never said its part was 32 deep. It said 191, in the side view, as a dimension line across
that view. `view_segment` already names the view that shares the primary's rows;
`ink_faces.thick_extent_within` now gives the thick ink inside it (the side view's outline
at its stroke centreline); `bind_plate_extent(side_extent=, side_px=)` binds a horizontal
span across it as the DEPTH (`ink_span`), or measures it at the page's scale (`cv`), and
notes whether the side view's height agrees with the primary's.

**Precedence, stated.** The drawn depth is the thickness. A text gauge that disagrees by
more than 10 % is kept on the record as `thickness_conflict` and raised as a
`material_thickness_conflict` clarify (soft: the solid is built, the operator confirms) —
a stock gauge and a machined thickness are two different numbers, and the drawing of the
part is the one being quoted. The depth travels on the IR as `d_t` with its source, so the
stored-IR path (`materialize_dimensions`) keeps it over an unstamped gauge: a stamped
depth is not subject to the ≤ 50 mm sheet-gauge filter.

**Found on the way.** `_apply_thickness_to_extrude` rebuilt every extrude as a fresh
`ExtrudeOp`, which reset `op` — a v2 cut became an add on any stored-IR round trip with a
thickness label. Only add extrudes take the thickness now, and the op is preserved.

**Gates.** kernel 612 / 1 (pre-existing); vision 353 / 1 (pre-existing), `numpy<2`
overlay. New: 7 kernel (span across the side view, measured depth, wrong-height note,
the 191-vs-32 conflict end to end through the IR and the stored path, cuts left alone), 2
end-to-end: the front view with its dimensions and a 120 px side view beside it yield
495 × 660 with an extrude of 198 mm, `thickness_source = ink_span`, the conflict recorded,
the clarify raised. `FACTORY_SIDE_VIEW_DEPTH` (default on).

**Not measured.** Which view real JIS sheets put beside the front view (a right-side view
in third angle sits to the right; in first angle the left view does — either shares the
rows, which is all this needs), and how often the side view is drawn thick enough to
survive the weight filter. `metadata.extent_binding.depth` says what was found on each
Pipeline A IR.

---

## Addendum — 2026-09-05 (eleventh): multi-part sheets — a part is a region of the page

**`complex_drawing_2`, addressed.** The catalog knew there were parts ① and ② from the
OCR text and the operator could select one, and the selection scoped the TEXT — while
the vision model, the ink lane and the CV pass all kept reading the whole sheet, two
parts at once: `multi_part_drawing, no entities`. `part_catalog.locate_parts` now joins
each `view_segment` ink cluster to the marker it is nearest to (the OCR regions position
every ① glyph), grows a part by the ink that touches it (a tall part's lower dimension row
is far from the marker and adjacent to the part), and gives every catalog entry a
normalised `bbox` — surfaced on `parts[]` whether or not a selection has been made, so
the operator sees where each part is. When a part IS selected, `vision/part_crops.py`
writes its region of the rendered page as its own PNG and moves the OCR regions into the
crop's frame in their own units; the crop becomes the page for every lane — Pipeline A's
faces, dimension lines and holes, the extractor, the CV stamp, the §6 mask. A part whose
marker has no ink near it keeps `bbox: None` and is read as before. Selection stays the
operator's. `FACTORY_PART_CROPS` (default on).

**Gates.** kernel 617 / 1 (pre-existing); vision 358 / 1 (pre-existing), `numpy<2`
overlay. New: 5 kernel (marker ∪ ink, growth, no-marker and no-ink cases, digit ↔ circled
labels, no mutation), 5 vision including two through the real pipeline: a two-part sheet
with no selection returns both parts with located bboxes and stops before extraction;
with `part-02` selected the extractor receives a single image that is the part's crop,
narrower than half the sheet.

**Not measured.** Where real sheets place the marker relative to its part (above is the
convention; a marker inside a balloon on a leader is farther), and whether two parts'
dimension rows interleave closely enough for growth to join the wrong one — the join
tolerance is 3 % of the page. `metadata.part_catalog` on the job carries the bboxes.

---

## Addendum — 2026-09-05 (twelfth): best-of-N, wired — the silhouette picks

**The lever the plan called "Gemini-class on a narrow domain".** `kernel/best_of_n.py` was
complete, tested and had no caller. It now has one: `factory_pipeline.sample_best_of_n`,
on the extraction seam after the first proposal has been expanded and capped. With
`FACTORY_BEST_OF_N = n > 1` the one-shot lane is asked for `n − 1` further proposals at
distinct seed offsets (`extract_sketch_ir(seed_offset=k)` → the Qwen lane sends
`1000 + 100 k + attempt`, recorded as sent; offset 0 is the lane's original seeds), each
goes through the same pattern expansion and cap, each is scored against the page's
silhouette mask — the exact outline from a vector PDF or the thick-line face, via the same
sidecar §6 uses — and `select_best` chooses under its total order: verifies, then IoU,
then the first. `never_worse_than_first` is asserted on every selection; if it ever fails,
the first is kept and the log says so. No mask, no sampling: without the ink there is
nothing deterministic to choose by and the calls would be spent for nothing. EUD does not
sample (its four passes are its sampling). `metadata.best_of_n` records n, the winner, the
reason and every IoU. Default 1 (off): each extra proposal is one more VLM call.

**Gates.** kernel 617 / 1 (pre-existing); vision 364 / 1 (pre-existing), `numpy<2`
overlay; api 10 / 0. New: 5 best-of-N (a transposed first proposal loses to the right
one by silhouette; ties and worse proposals keep the first; no mask → no sampling; a
failing sampler is a missing proposal; through the real pipeline N=3 calls the extractor
at offsets 0, 1, 2 and the winner's metadata says so) + 1 seed-offset test on the lane.

**Not measured.** Whether the 9B's proposals at temperature 0.1 differ enough across
seeds for a second draw to be worth a call — the `ious` list on every job will say.
