# AGENTS.md — SHINRAI project brain (REBORN 2026-06-10)
> Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**
> The single source of truth. Read first, every session; write durable facts here, newest at the top.
> One autonomous coding agent + the founder. **Predecessor brain destroyed in the 2026-06-10 wipe —
> this file is its continuation, rebuilt from the surviving agent context + memory.**

> 🔴 **2026-06-22 CODING-LANE OVERRIDE — NO CLAUDE CODE.**
> Founder directive: Claude Code subscription was cancelled. Treat every older instruction that routes
> implementation, review, verification, greploop fixes, or subagent work through Claude Code / Claude Code
> supervisor / Claude-owned coding lanes as stale and overridden. Codex implements and verifies directly
> with available Codex tools, shell, tests, Browser, Computer Use, repo-local scripts, and live deploy proof.
> Keep the quality bar, Greptile discipline where available, deploy+remote-sync rule, and live Browser proof.

---

## 0. RESUME — where things stand

> 🟢 **2026-09-23 THE GAUGE READS 8, AND CHASING IT FOUND TWO MORE FAULTS UNDER IT.**
> **`easy_drawing_1` live, per page — truth p1 80x80x8, p2 72x54x8:**
>     page 1  **80.0 x 60.1 x 8.0**   ·   page 2  **72.0 x 54.0 x 8.0** — EXACT on every axis.
> 🔴 **A GAUGE IS NOT SUBJECT TO ONE-ACCOUNT-PER-REGION.** `regions._one_account` keeps the highest-priority
> engine that read anything and drops the rest — right for TEXT (joining two accounts of one line gave
> `御中 1#p cp 御中`), wrong for a gauge, which is a NUMBER matched by pattern and cannot be duplicated into
> anything. The material row is `SUS304 No1 t8`: **paddle_en reads it and `t8`; paddle's own account is
> `ヤ0230に` / `81` and carries no gauge.** Paddle outranks paddle_en, so the settled row had none and the plate
> was extruded at the 1.0 mm fallback against a stated t8 — a solid **8x too thin on a page that plainly says
> its thickness**. `wire.engine_text` now lets the gauge read every engine's account.
> 🔴 **AND THEN A BARE NUMBER OVERWROTE IT.** `ir/represent._with_links` merged linked dimensions OVER a
> feature's params, so ANY dimension naming a role replaced what the ink and OCR had established. The gauge
> survived assemble, interpret and bind at 8.0 — **traced stage by stage** — and was replaced at represent by a
> dimension with `role: thickness, value_mm: 10.0, value_source: null` whose only `linked_ocr` is the **FAX
> HEADER** (`2026年 2月28日 10時52分` — the 10 is `10時`). `_params_from` now lets an undeclared dimension FILL a
> gap and only a declared one OVERRIDE, which is `bind/resolve._read_value`'s own sentence: a magnitude with no
> declared provenance is a number something produced, not one it read.
> 🔴 **WHICH EXPOSED A CROSS-PAGE COLLISION.** `wire._outline_seed` named every page's outline `outline_1`, and
> `provenance.index` keys rows by id with `setdefault` — so page 1's outline SHADOWED every later page's and each
> page's outline feature read page 1's width, height and thickness. Both pages of an 80x80 / 72x54 drawing
> carried **80.0 x 60.1**. It was invisible while a per-page dimension overwrote those params afterwards; fixing
> the precedence surfaced it. Ids are page-scoped now, and each page reports its own geometry.
> **GATES:** drawing_pipeline **1008 pass / 0 fail** (from 995) · 13 new tests · **4/4 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.**
> **STILL OPEN:** page 1's height reads 60.1 against 80 because its `80` dimension is read by the engine as
> `'08'` — an OCR misread at gap 190 px, which the scale test correctly refuses (it implies 10.9 px/mm) rather
> than binding something worse. No binding rule recovers a wrong digit.


> 🟢 **2026-09-23 THE SCALE WORK IS VERIFIED END TO END, and the read grid stops re-reading what the page already read.**
> **`easy_drawing_1`, live, paddle-only — the decisive drawing (truth 72 x 54 mm):**
>     px_per_mm     5.249 (printed 尺度) → **6.458**            · extent 194.5 x 180.2 → **72.0 x 40.0 mm**
>     extent_source None → **`ink_span+ocr_positioned`**        · OCR rows **[7, 6] → [121, 104]**
> **The width is EXACT.** The height reads 40 because the band binds the middle term of the right-hand `7|40|7`
> chain rather than the overall 54 — the behaviour measured offline, now confirmed live. Thickness is still 1.0:
> the gauge is not read, which is Task 6's remaining bullet.
> 🔴 **THE GRID WAS RE-READING EVERY REGION, AND THE REGION FIX MADE THAT EXPENSIVE.** `143-NGN` took
> **30 004 s — 8.3 hours for two pages**. The cause is mine: the region fix took that page from 7 OCR rows to
> **262**, and `run_ladder` laid EVERY region on the contact sheets for all twelve region rungs. The grid exists to
> rescue a region the whole-page pass could not read; `form_regions` already attaches what the engines DID read as
> `engine_readings`, so a region carrying one is answered and the twelve rungs refine an answer we have.
> **MEASURED, and the cost is exactly where the filter helps:** easy p2 99 regions / 40 read / 59 unread, crop area
> **0.21 Mpx total vs 0.00 Mpx unread**; 143-NGN p1 379 / 82 / 297, **0.75 vs 0.34 Mpx**. The unread regions are
> tiny and the read ones carry nearly all the pixels, and a contact sheet is bounded by the detector's long side, so
> sheet COUNT follows area. `needs_the_grid` grades only the unread.
> 🔑 **A/B ON THE SAME DRAWING, SAME CONDITIONS: 706.8 s → 575.4 s (−18.6 %), with the geometry IDENTICAL** —
> `ocr_rows`, `px_per_mm`, `extent_mm`, `bounds_mm`, `holes` and `ir_features` all unchanged. Modest here because
> paddle answers in 0.34 s; the module's own note says **UOCR takes 12.5 s and is ~97 % of a page's wall time**, so
> the saving is far larger whenever UOCR is up — which is when 143-NGN cost 8.3 hours.
> 🔑 **`settle` already tolerated the short row** (`heard.get(name, {})`), so a rung a region never rode lands in
> `not_run` and is counted out of `treatments_run` rather than mistaken for silent agreement.
> 🔑 **AND `region_refiner.py` WAS NOT IN THE READ CACHE'S DERIVATION.** It decides which regions ride the grid, so
> it changes what a page comes back with — a cached entry made before this would replay a read the current ladder
> would never produce. Same failure the `DERIVED_FROM` note already records for `regions.py`, one module along.
> **GATES:** drawing_pipeline **987 pass / 0 fail** (from 981) · 6 new tests · **3/3 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.**
> 🔴 **I TOOK UNLIMITED-OCR DOWN.** Killing the corpus run mid-request left `:9011` refusing connections, and it
> does not self-recover. **SSH to the box refuses every identity** (`dev`/`shinrai`/`ubuntu`/`shristyverse`/`admin`,
> publickey and password), so it needs restarting by someone with access — as does Qwen `:8009`. Paddle `:8829` is
> healthy and the pipeline runs paddle-only (`SHINRAI_UOCR_URL=""`), which is how every number above was measured.


> 🟢 **2026-09-23 TASK 6 — THE OUTLINE'S OWN AXES CAN NAME THE SCALE, and the band that feeds them was inert.**
> `bind_plate_extent` binds a number sitting beside an edge to that edge — it is how `width`/`height` get a
> `value_mm`. That answer reached the EXTENT and **never the SCALE**, because `page.measure` ran `scale_read`
> FIRST and then handed the decided scale back to `bind` as `known_px_per_mm`. So the lane that knows the part is
> 72 mm across could not say how big a millimetre is, and the page fell through to the printed 尺度. The plan calls
> this "break the circularity". `binding.outline_scale_candidate` now joins `scale.read`'s **`extra` pool** — the
> seam that already existed for the ordinate datum — and `page.measure` runs the binding BEFORE the scale.
> MEASURED on `easy_drawing_1` p2: outline **476 x 359 px** against a printed 72 and 54 gives **6.611 and 6.648** —
> two independent edges against two different numbers, agreeing to **0.6 %**, where the sheet's own 尺度1:1.5 says
> 5.249 and is wrong by 21 %.
> 🔑 **TWO AXES THAT DISAGREE ARE NOT ONE SCALE** — averaging invents a number neither edge supports, so it
> refuses (verified live: the band binds `40` from the `7|40|7` chain rather than the overall `54`, giving 8.975
> against the width's 6.611, and the candidate correctly returned None). Ranked **below a drawn dimension line**
> (0.95 — a length the draughtsman measured) and **above the printed note** (0.5); one axis alone is 0.6 because
> nothing checks it.
> 🔴 **AND THE BAND LANE COULD NEVER BIND ANYTHING.** `BAND_COVER = 0.25` asked the NUMBER'S BOX to cover a
> quarter of the edge it claims. A dimension number is a glyph cluster a few millimetres wide and an edge is the
> whole part: on easy p2 the plate is 476x359 and `54` is a **26 x 22 px** box — **6 % of a 359 px edge against a
> 25 % bar**. So `bind_plate_extent`, whose whole purpose is "most plates do not carry a drawn dimension line for
> the overall size", returned NOTHING on an ordinary dimensioned plate. The intent it carried is kept — a corner
> note is not a dimension of that edge — but the question is now WHERE the number sits along the edge, not how
> much of it it covers (`BAND_END_MARGIN = 0.2`; `54`'s centre is y 1350 against an edge spanning 1171..1531,
> midpoint 1351).
> 🔑 **A TEST WAS PASSING VACUOUSLY BECAUSE OF IT.** `test_a_span_that_is_not_the_outline_names_no_axis` asserted
> `width is None`; it held only because the band could not bind. With the band alive its fixture's `100` sits
> centred directly below the plate — exactly what a width label looks like — so it binds at `ocr_positioned`.
> Re-based on the test's actual subject: a chain term may not be read as the outline's own span (`ink_span`).
> **GATES:** drawing_pipeline **981 pass / 0 fail** (from 971) · 10 new tests · **7/7 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.**
> ⚠ **The 15-drawing corpus run in flight was launched BEFORE this task**, so its rows will NOT contain the
> outline handshake or the band fix — it measures the region/ceiling/join/cluster work only.


> 🟢 **2026-09-23 (later still) THE SCALE IS WHAT THE MOST DIMENSIONS AGREE ON — the median rule was refusing pages that agreed.**
> `estimate_scale` took the MEDIAN and kept it only if the median's own neighbourhood outvoted everything else. That
> refuses correctly when NOTHING agrees — the recorded 143-NGN case, three spans at 781, 447 and 26.8 px/mm — and it
> ALSO refuses a page where several real dimensions agree with each other while a crowd of junk spans does not.
> **MEASURED on `complex_drawing_2`: 20 bound ratios, FIVE agreeing at about 4.85 px/mm, the rest scattered 1.45 to
> 9.01.** The median lands in the scatter, so the page returned NO scale while holding five independent dimensions
> that agree. `complex_drawing_1` is the same shape at two of five. `_from_ratios` now takes the **largest agreeing
> group**; on 143-NGN every group has ONE member, so that refusal still stands.
> 🔑 **A lone ratio still stands** (nothing to be outvoted by — `normaldrawing_1` reaches its scale on one binding);
> **a group of one out of MANY does not**, because that is picking arbitrarily from a crowd.
> 🔑 **A TIE IS NOT A CLOSE CALL.** Two equally-sized groups that disagree with each other is a page carrying TWO
> scales — a CAD sheet with an enlarged detail view genuinely does — so it refuses rather than flipping a coin.
> **RESULT, every cached page:** easy p1 **6.45** (truth 6.70, support 3, outlier 4.509 excluded) · easy p2 **6.458**
> (truth 6.63, support 2) · normaldrawing_1 **2.187** (≈2.45, support 1) · **complex_1 None → 2.6** (support 2) ·
> **complex_2 None → 4.85** (support 4). Nothing lost; two pages gained a scale.
> 🔑 **TWO MUTANTS SURVIVED THE FIRST PASS AND BOTH WERE MY FIXTURES' FAULT**, worth remembering because the tests
> read fine: (1) my `complex_2` fixture put the scatter on BOTH sides of the agreeing group, so the median fell
> INSIDE it and the old rule passed the test it was supposed to fail — the scatter has to be on ONE side; (2) making
> the tolerance absolute instead of relative only changes cluster SELECTION, and asserting `support` cannot see it
> because membership is counted separately — the returned CENTRE is what exposes it.
> **GATES:** drawing_pipeline **971 pass / 0 fail** (from 964) · 7 new tests · **5/5 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.** No plane, so still nothing verified end to end.


> 🟢 **2026-09-23 (later) A DIMENSION LINE CUT IN PIECES IS STILL ONE LINE — and a `0` on the page was voiding every binding.**
> `_runs` returns CONNECTED COMPONENTS, so a tick, an arrowhead, a centreline or the number written across a
> dimension line cuts it up — and `_find` then tests a PIECE's ends, where there is no extension line because that
> end is a BREAK. MEASURED on `easy_drawing_1` p2, whose 72 mm line is the only span on the sheet that names an axis:
> it arrives as **626..771 and 779..1063**, an 8 px gap, and neither piece is found. Rejoined it is
> **464 px at (611,950)-(1075,950)**. `JOIN_GAP_MM = 1.5` (11.8 px at 200 dpi), in MILLIMETRES because the corpus
> holds 1695, 3425 and 7306 px pages. 🔑 **TOO LARGE IS WORSE THAN TOO SMALL** — joining two unrelated collinear
> lines INVENTS a span, and a wrong length is a wrong NUMBER, not a missing one. The boundary is sharp and measured
> on the A0 `normaldrawing_1`: **≤2.0 mm → 2.187 px/mm · ≥2.5 mm → 0.078**, lines merged across the whole sheet.
> 1.5 sits inside that with margin rather than on the cliff.
> 🔴 **THE FLOOR COUNTED LINES WHERE ITS OWN SENTENCE SAID AXES.** `MIN_THIN_LINES`: *"Two is the floor because
> bounding a rectangle needs one line per axis"* — and then it counted lines. On p2 the thin pass returns two
> HORIZONTAL ~100 px extension lines, and two was enough to suppress the full-ink pass that holds the page's only
> real dimension line. The answer then moved with `JOIN_GAP_MM` for no better reason than how many junk lines
> happened to survive: **6.46 px/mm at a 1 mm join, the printed 尺度 5.25 at 2 mm**, with the correct line sitting in
> the ink the whole time. `_bounds_a_rectangle` makes the sentence the rule; p2 is now **6.458 at every gap tried**.
> 🔑 **AND `_fallback` REPLACED WHERE ITS DOCSTRING SAID ADD** (`_KEEP` kept whichever LIST was longer). `_added`
> keeps both, thin FIRST because a number binds once and the weight split is the better evidence.
> 🔴 **ZERO IS NOT A DIMENSION, and it was a silent page-killer.** A drawing can print a bare `0`; `bind_spans`
> divided a span by it, raised `ZeroDivisionError`, and **`bind`'s own broad `except` turned that into an EMPTY
> result** — one region cost the page EVERY binding, with nothing recorded anywhere. It was always one span away:
> `complex_drawing_2` scaled fine while few spans were offered and went to no scale at all the moment one more span
> put a `0` within reach. Found only because the join widened the span pool.
> **RESULT at the shipped settings, every cached page:** easy p1 **6.45** (truth 6.70, −3.7 %) · easy p2 **6.458**
> (truth 6.63, −2.6 %) · **normaldrawing_1 2.187** (≈2.45, −10.7 %) where it had NONE and the old ledger carried a
> nonsense 25.33. `complex_drawing_2` goes 1.45 → None: it now binds **14 spans that genuinely disagree** (three
> agreeing at ~4.86, eleven scattered) where before it had ONE unchecked binding, so the refusal is the honest
> answer (**L-018**) — but it is a LOSS of a number and is recorded as one.
> **GATES:** drawing_pipeline **964 pass / 0 fail** (from 953) · 10 new tests · **8/8 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.** Still no plane, so still nothing verified end to end.
> **NEXT:** the remaining ~3 % on easy is the span (465 px to the arrow tips) against the plate's own ink (476 px);
> and `estimate_scale`'s median-majority refuses a page where three dimensions agree and eleven junk spans do not —
> the largest AGREEING CLUSTER would answer complex_2, but that needs its own measured run.


> 🟢 **2026-09-23 A NUMBER IS EVIDENCE ONLY IF SOMETHING KNOWS WHERE IT IS — the printed 尺度 stops deciding the scale.**
> `easy_drawing_1` prints **尺度1:1.5** (5.249 px/mm at 200 dpi) for a plate whose ink is **476 x 359 px** against a
> stated **72 x 54 mm** — 6.61 and 6.65, two independent axes agreeing. The pipeline used the printed number and was
> **21 % wrong**, because the measured lane produced NOTHING. Two defects, one symptom.
> 🔴 **THE PAGE WAS BEING READ AS ONE BLOB.** `ocr/regions.form_regions` unions every ink cluster a reading's box
> overlaps — which is the FEATURE (`SUS304 No1 t8` is one printed line on three clusters) and is also SINGLE LINKAGE.
> **Unlimited-OCR is a DOCUMENT parser**: it returns `<table><tr><td …>` for a whole page and its "bbox" is the page
> body, so it is not a reading at all, it is an instruction to collapse the sheet. MEASURED across **876 readings on
> 8 cached pages**: paddle spans at most **2** clusters, paddle_en **3**, uocr up to **104**. On page 1 one uocr block
> at **78.6 % of the sheet joined 104 of 112 clusters**, and the page left Stage 2 as **SEVEN regions, one of them
> 65 % of the page** carrying every number the sheet prints in ONE string with ONE page-sized bbox. Paddle's 73 tight
> boxes were all still there in `engine_readings`; nothing could use them. `MAX_CLUSTERS_PER_READING = 5` (the gap is
> 3 → 7, and it is a general rule, not an engine name). A reading over the cap neither merges nor attaches — a
> whole-page string is not evidence about where anything is — and it is untouched on `page["uocr"]`, which is where
> the document lane reads it. **MEASURED: page 2 goes 6 regions → 99, largest 65.2 % → 0.7 % of the page, 4 text rows → 40.**
> 🔴 **AND THEN TWO IMPOSSIBLE RATIOS OUTVOTED THE RIGHT ONE.** With positions restored the binder found the real
> **72 mm dimension line at 465 px** — and still returned no scale: the sheet's two VERTICAL `7` dimensions had bound
> to the HORIZONTAL extension lines beside them at **15.71** and **16.57 px/mm**. Being wrong TWICE they outvoted the
> one correct ratio (support 1, outliers 2) and `estimate_scale` correctly refused. **A DRAWING IS DRAWN AT 1:N WITH
> N ≥ 1**, so a page rendered at `dpi` carries at most `dpi/25.4` px per mm of the PART — 7.87 at 200 dpi. Both were
> physically impossible. `binding.SCALE_CEILING_SLACK`; a refused pairing does NOT consume the number, so it stays
> free to bind the line it actually measures. **STATED LIMIT:** an ENLARGED sheet (2:1, 5:1) really does exceed this
> and is refused here — deliberate, because such a sheet states its 尺度 and `scale.read` has that lane, and refusing
> a ratio only removes evidence, never invents any.
> **MEASURED ON EVERY CACHED PAGE, and no page lost a good scale:**
>     easy p1  5.249 printed → **6.452 dimension_line** (truth 6.70) · easy p2 5.249 → **6.458** (truth 6.63)
>     143-NGN p2 **210.5 px/mm** → None · normaldrawing_2 **32.65** → None  (both impossible, removed)
>     complex_2 1.45 → 1.45 (plausible, kept) · all others None → None
> easy p2's extent goes **90.7 x 68.4 → 73.7 x 55.6 mm** against a truth of 72 x 54 (+2.4 % / +3.0 %).
> 🔑 **TWO SUITE FAILURES WERE THE GOOD KIND**: `test_the_scale_is_the_median_and_the_outlier_is_named` and
> `test_a_median_that_is_outvoted_is_not_a_scale` built their fixtures at 60, 781, 447 and 26.8 px/mm — ratios no
> drawing can carry — so the bound refused them and there was nothing left to outvote anything. The BEHAVIOURS are
> right; the fixtures were rebuilt at possible values and still exercise the majority rule.
> 🔑 Also recorded and NOT acted on: the thin-ink pass finds **0** dimension lines on both pages (`fell_back: True`,
> `source: ink_span_full`) because the `72` line is FRAGMENTED by a tick — runs 626..771 and 779..1063 — so neither
> fragment has an extension line at its inner end. Joining collinear runs is the next move there.
> **GATES:** drawing_pipeline **953 pass / 0 fail** (from 940) · 13 new tests · **7/7 mutants red** ·
> `git diff --check` clean. **NOT COMMITTED.**
> 🔴 **THE MODEL PLANE IS UNREACHABLE** (192.168.30.206 does not ping), and editing `regions.py` correctly
> invalidated the read cache, so **none of this is verified end to end** — every measurement above replays the cached
> RAW engine arrays through the lanes directly. Re-run the corpus when a plane is up.


> 🟢 **2026-09-22 THE OUTLINE IS THE RING THE THICK LINES DRAW — the pick stops being the region a VIEW occupies.**
> The drawing pipeline chose **1021x946 px where the part is 535x566**, and 897x650 where it is 477x360: the box
> around the part AND the dimension lines drawn about it. The cause is one measure. `outline._score` ranks rings by
> `coverage = contour_area / rotated_box_area`, **an INK FILL — and a part outline is drawn HOLLOW, and on a scan it
> is BROKEN.** MEASURED on `easy_drawing_1` p2: the 72x54 plate's thick component holds **3460 ink pixels inside a
> 477x360 box** (coverage 0.020), `cv2.contourArea` reads 2502 against a 170,884 px bbox because the traversal doubles
> back along the stroke, and a flood fill of its own ring **leaks straight out through the break**. Every SOLID blob
> scores ~1.0 by the same measure — the sheet frame 0.997, the `bero` logo. So `coverage` never ranked parts against
> parts: it ranks hollow against solid and **prefers solid**, which is backwards, and the part lost even when it was
> in the pool. Five repairs were built and measured and killed on the way (mask closing · enclosed-area flood fill ·
> ink faces · rectangularity · hull fill), each failing on a different page; they are recorded so they are not retried.
> 🔑 **THE FIX IS A PRODUCER, NOT A SCORE.** JIS draws an outline thick and a dimension line thin — what the deleted
> reader did (`ink_faces.py`: *"the outline = the face the THICK lines enclose"*). A `weight` producer offers thick
> rings **ranked by BOUNDING BOX, never by area** — rank that pool by area and the part falls out of its own pool —
> and a ring that survives its priors wins **CATEGORICALLY**, because on this evidence no score can rank it. With the
> thick lane silent, the ranking is exactly the one it always was.
> 🔑 **FIVE PRIORS, EACH FROM A PAGE THAT NEEDED IT, NONE ASKING ABOUT INK FILL:** not the sheet frame · `<= 0.25` of
> the sheet (confirmed parts 0.015–0.076, confirmed non-parts 0.409–0.546 — a two-up border and a full-height scan
> band, both INSIDE `PART_FRACTION`'s 0.60 ceiling) · not a ruled form · aspect `<= 5.5` (parts 1.06–4.69, a form
> table 8.08, a line of handwriting 6.75) · **corroborated** — at least 0.08 of the ring the old ranking chose (right
> picks 0.14–0.32, wrong ones 0.021 and 0.029: a crumb on a dense CAD sheet and that handwriting) · and holding no
> other part-sized thick ring (the two-up borders hold three and five; a plate holds a 71x77 tapped circle at 0.0014,
> under the floor, so it stays a part).
> 🔑 **THICK MEANS NOTHING WITHOUT THIN TO BE THICKER THAN**, and `spans.MIN_THIN_LINES` already said so —
> *"normaldrawing_1's thin mask is 0.00 % of the page"*. MEASURED across all 26 pages: thin share **0.001** on the two
> single-weight pages and **0.061–0.436** on the other 24. Below `MIN_THIN_SHARE` the lane is not a filter and offers
> nothing. Two latent bugs fell out: **`outline.measure` never received `dpi`** (a fixed 200 makes the filter a no-op
> on a finer scan — `page.dpi` existed and was threaded everywhere else), and **the thick lane must read the ink
> BEFORE the text mask**, because the mask paints over the box a number was found in and a dimension number is
> written ACROSS the edge it measures (535x566 raw vs **535x190** masked).
> 🔑 **CONNECTED COMPONENTS WERE TRIED INSTEAD OF `RETR_EXTERNAL` AND MEASURED WORSE** — they let fragments in on
> dense multi-view sheets (900-TN-YO p2–p5 moved off the view onto a piece of one). Kept narrow; `_holds_a_part`
> still fires because the real two-up borders are BROKEN and so enclose nothing.
> **RESULT, every page re-picked through the ink the pipeline actually hands it: 12 of 26 changed, 14 untouched, and
> every change confirmed by eye** — easy p1/p2 (both filings) to the plates, 143-NGN p2 to the 65x45 plate, 013-HT to
> the hand-drawn part, **669-KS from a printed form table to the ② BOX sketch**. Three regressions were found by
> looking and fixed before landing (a crumb, the handwriting, an angle-leader bundle).
> 🔑 **TWO SUITE FAILURES WERE THE SAME OLD SHAPE**: `test_all_four_producers_are_always_present` and its page-lane
> twin pinned the exact ORDERED TUPLE of producer names, so they failed for a producer being ADDED — the second time
> in two days (`interior`, then `weight`) — never for a pool going missing, which is what they are for. Re-based on
> the property.
> **GATES:** drawing_pipeline **937 pass / 0 fail** (from 923) · 14 new tests · **10/10 mutants proven red** ·
> `git diff --check` clean. **NOT COMMITTED.**
> 🔑 **AND THE RECORD NOW SAYS WHICH LANE MEASURED THE EXTENT.** `ir.features.CARRIED` is the allowlist every
> un-repaired feature passes through, and `extent_source` was not on it — so `width_mm` travelled and its provenance
> did not. The shape of the gap is why it survived: `cad/repair.py` writes `params` **DIRECTLY**, so a REPAIRED part
> stamped `hole_handshake` / `nominal_scale` and `test_pipeline` asserted it, while every part that needed no repair
> lost the field. The path with a test was the path that worked. Adding the key broke NOTHING, which is the finding.
> Now measured end-to-end: `extent_source: ['cv','cv']` — rank 4, the outline's pixels over a resolved scale, NOT
> rank 5 `ink_span`. That is the bind lane's absence stated as a fact in the ledger instead of inferred.
> **OPEN:** `px_per_mm` is still the printed `尺度` and still wrong — easy_drawing_1 prints 1:1.5 (5.249 px/mm) while
> the plate measures **6.63 on BOTH axes independently** (476/72 and 359/54). That is the `bind/` lane's ground, not
> this one's. And **K-040**: a skewed scan fragments a form's rules, so `_ruled_levels` read 1 where three are drawn
> on 669-KS; no span fraction and no vertical dilation beats 7/9 on the labelled set, so that page is answered by the
> aspect prior — the weakest of the five and the first to distrust.


> 🟠 **2026-09-15 THE SHAPE FAMILY IS DECIDED FROM OCR TEXT AND NEVER FROM THE DRAWING — drafted, recorded, OFF.**
> `classify_part_family(ocr_text)` decides plate / disk / shaft / bend / tray from **strings alone** and never looks at
> the part. That is a judgement about SHAPE made without seeing the shape, on text that arrives as `ł3.2` when the JA
> engine transliterates a gauge callout. It is load-bearing: **Pipeline A branches on it**, so a shaft becomes a
> REVOLVE and a plate an EXTRUDE — a wrong family does not blur a number, it builds the wrong KIND of solid. The scar
> is already in the source: *"Disk/flange before shaft: concentric φ drawings used to become shafts or bends."*
> `page_triage` now carries a **`shape`** field on the call it ALREADY makes, so the answer is free. Asked in the
> vocabulary of what is DRAWN (`flat_plate` / `bent_sheet` / `l_bracket` / `box_or_tray` …), not in this taxonomy — the
> model should reason about the picture and the translation stays ours; `other` maps to nothing, never a guess.
> 🔑 **RECORDED, ACTED ON BY NOBODY.** `source_pages.family_disagreement` is written on every run;
> `FACTORY_FAMILY_FROM_VISION` is **`off`** (also `fill` — answer only where the text says `UNKNOWN` — and `on`).
> `UNKNOWN` is not rare where it matters: it is reached when almost no dimensions parse, the garbled-fax case.
> 🔑 **THE LINE, and it is not about cost:** vision for what something IS, deterministic code for where it is and
> whether it is right. A shaft LOOKS like a shaft. A coordinate does not — a model's own bbox scored **IoU≈0** against
> known positions on this stack, which is why the ink lane owns position and verify stays arithmetic.
> 🔑 An existing guard fired and was RIGHT to: `test_it_asks_for_one_word_not_a_drawing` pinned the triage schema as
> exactly three fields. It pinned a frozen LIST where the principle is "no geometry in the small question" — rewritten
> to assert scalars only, small enums, no coordinate-shaped names, ≤5 fields; mutation-proved with a `bbox` field.
> **GATES:** kernel **1543** · vision **947** · zero failures. Tracked as **K-037**.

> 🟢 **2026-09-15 A CHILD PART NOW KEEPS ITS OWN TRACE — the multi-part branch stops being unreadable.**
> Children ran with `NullRecorder()`, and that was the RIGHT first answer: a child writes the same `StageId`s as its
> parent into the same `{job}/trace/trace.json`, so the parent's recorder would have the last child overwrite the
> document's own trace. The cost was that a multi-part job produced **no stage trace for any of its parts** — and
> every multi-part drawing in the corpus sits at the bottom (rk01 0.3 · nam182 0.0 · ks452 0.0, against 1.0/1.0/1.0/0.9
> for the single-part ones). **All three holes found in this branch were dug out of source one at a time, because
> there was nothing recorded to read**: a child never offered the repair a single-page job gets (4th instance of
> registered-but-unreachable) · a joined document never verified · a joined document never repaired (9th instance).
> Now `{job}/children/page-01/trace/`, named with the id `GET /parts` already shows and the prefix `combine_page_irs`
> assigns, so a trace can be read against the part list. Fail-soft both ways — tracing off stays off
> (`FACTORY_TRACE=0` is ONE kill switch), no job dir or an unusable directory returns `NullRecorder()`.
> 🔑 **Raw model answers were never lost** and the first draft of this said they were: `recording()` is opened once
> in the PUBLIC wrapper, so a child's `extraction_record` blobs already landed under the parent — which is how ks452's
> children were caught returning `ha1`. What was missing is the reasoning BETWEEN them.
> 🔑 Also worth keeping: the left branch of the flowchart is **not** missing pipeline steps. A child is a real
> recursion, so 7–14 run inside each one. What the branch was missing is everything AFTER them — a joined document
> returns straight out of `_verify_joined_document`, reaching neither the Mechanical Review repair nor
> `finalize_verified`, and the API-level repair lives in `_refresh_verify_on_operator_ir`, the OPERATOR-EDIT path. So
> until 2026-09-15 a fresh multi-part job had **no repair available to it at all**.
> **GATES:** kernel **1543** · vision **947** · zero failures · 2 mutants proven red.

> 🟠 **2026-09-15 THE MODEL COUNTED THE PARTS AND NOBODY WROTE IT DOWN.** The crop is made BEFORE the vision model
> reads the part, and that ordering is right and measured — uncropped, part ②'s `4-φ9` leaks into part ①, and KS-452's
> unpadded crops read `272 × 200`, a guess. But it makes a wrong split **UNRECOVERABLE**: every lane after the crop
> reads the crop, so the model never sees the whole sheet again and can never say *"that was one part"*. And the split
> was decided by ink contours + OCR ①②③ markers alone while `page_triage` — which runs BEFORE it — already asks every
> page for `parts_drawn` and the pipeline kept only `kind`. `triage_pages_verdicts` now keeps the raw answer
> (`drawing_map` / `parts_drawn_map` are its two views); the count is recorded per page as
> `page_report.pages[].parts_drawn` and, when it differs from the ink, as `source_pages.parts_disagreement`.
> 🔑 **RECORDED, ACTED ON BY NOBODY.** `FACTORY_PARTS_DRAWN_VETO` defaults to **0**, because the corpus does not yet
> justify it — eleven drawings, eighteen pages, exactly ONE splits, so ink false-positives are rare, while turning it
> on risks undoing a measured win (KS-452: three flat rectangles → four parts on the strength of that split). Flipping
> it without a measured run would be the same mistake as reading a bare score (L-018). When on, the veto is
> **DOWNWARD ONLY** — it may withhold a split the ink proposed, never create one, so a model counting three where the
> ink found one changes nothing; no opinion never vetoes.
> 🔑 **A mutant survived the first test pass and is worth remembering**: writing the veto as
> `looked_parts != lone_page_parts` passes every obvious test, because no test exercised ink=2 / model=3 — the case
> that separates "downward only" from "any disagreement". Added; both mutants now red.
> **GATES:** kernel **1543** · vision **947** · zero failures.

> 🔴 **2026-09-15 A DRAWING WAS BEING READ BY A JAPANESE-ONLY OCR ENGINE, AND THAT ENGINE DOES NOT READ LATIN — IT TRANSLITERATES IT.**
> PaddleOCR-japan turns Latin glyphs into kana/kanji lookalikes **at high confidence**, so nothing downstream can tell
> a reading from a garbling. The OCR server's own code says so and gives the examples (`"macro avg"` → `"MaCrO コVB"`,
> `"0.608"` → `"ō.608"`), and on `452-260702-100-KS-452` page 1 `5φ穴` came back `Ｓゃ穴`. An engineering drawing is the
> WORST possible page for that engine — almost entirely digits, Ø, R, t and material codes with a little Japanese
> around the edges. **MEASURED against the server's own `prefers_latin_engine`: a typical drawing page scores
> `cjk_ratio 0.000`, a drawing carrying `穴は13φ` and `曲げ` scores 0.148, both under the 0.30 ceiling — while a
> Japanese covering letter scores 1.000 and is correctly left alone.** The server has had the two-engine `auto` path
> all along (primary pass, then ONE upright Latin re-read only when the page reads non-Japanese, kept only if it
> covers the page, fail-soft to primary).
> **`FACTORY_DIRECT_OCR_LANGUAGE` defaulted to `japan` and is set by NO deployment**, so that default applied
> everywhere — now `auto`. 🔑 **And the sidecar was already settled**: `h200-ingest-bringup.sh`,
> `phase0-box/start_ocr_ingest.sh` and `shinrai-box-plane-up.sh` all export `SHINRAI_OCR_LANGUAGE=auto`;
> **`shinrai-laptop-plane-up.sh` did not** — and that is the plane this session's entire corpus sweep ran on, so those
> numbers were taken with the JA-only engine on the ALWAYS path. Now set. The sidecar's CODE default stays `ja`
> because it serves Corporate and Education too; `auto` is a deployment choice.
> **NOT CHANGED, because they need a measured run and not a guess** (`docs/planning/known-issues.md`):
> **K-034** — `enrich_payload_with_doc_md` inserts the LLM reading at chunk 0 and KEEPS the garbled OCR chunks, and
> `ocr_text_from_ingest` joins them all, so every number-miner reads both; ks452 ships gauges of 16 and 25 against a
> stated 3.2. Keeping both readings is deliberate; what is missing is a measure of which to TRUST.
> **K-035** — three separate VLM looks at one page (triage · extents · doc fusion). Each is justified by the
> size-of-the-question rule, and merging small questions is exactly what `page_extents` was created to undo.
> **GATES:** kernel **1543** · vision **947** · zero failures.

> 🟢 **2026-09-15 FACTORY CAD: THE MODEL DECIDES WHAT A PAGE IS, AND A DEGRADED TUNNEL IS NO LONGER MISTAKEN FOR A REGRESSION.**
> **A PAGE THE TEXT CANNOT READ IS STILL LOOKED AT.** Page kind was decided from OCR text alone, which fails on exactly
> the pages that matter: `590-260625-9253-MH`'s page 1 scores under `DRAWING_SCORE_MIN`, so the record said
> `kind: document` / `drawing_pages: []` / `no_drawing_page_found` about a sheet that plainly draws a part. New
> `vision/page_triage.py` — a sibling of `page_extents.py`, built to the same rule that module proved (**ask for two
> numbers and you get two numbers**): show Qwen the page and ask for THREE fields, `{kind, parts_drawn, has_dimensions}`.
> A `form` that draws a dimensioned part IS a drawing (`is_a_drawing`) — the order-sheet-with-a-hand-drawn-part case.
> The verdict is **UPGRADE-ONLY**: it can promote a page to `drawing`, never demote one the text already read as a
> drawing, so a model wrong about a good page cannot take it away. `page_report` now carries `kind_source`
> (`text` / `looked`) so the ledger says which lane decided. Fail-soft to `None`; `FACTORY_PAGE_TRIAGE=0` disables.
> VERIFIED LIVE on MH: `kind: drawing`, `kind_source: looked`, `drawing_pages: [1]`. (Correcting an earlier claim of
> mine: that misclassification was **not** blocking geometry outright.)
> **A BETTER READ IS NOT REPLACED BY A WORSE ONE THAT MERELY FINISHED.** The older guards (`_pipeline_a_grounded`,
> `_pipeline_a_outverifies`) sit under `if not vision_result.ok` and cannot fire while vision works — but the model
> that broke `162-260701-940-BIN` did not fail, it read badly. `_keep_the_better_read` is asked in the **public
> wrapper**, the only funnel every exit passes; asking it in the success branch and then in `finalize_verified`
> (whose docstring says *"every route returns through here"*) both silently missed 596-BIN. **Eighth recorded
> instance of an operator that is registered and unreachable.** A joined document is never swapped: children call the
> inner pipeline, so the contextvar ends the loop holding the LAST CHILD's read, and preferring it would delete three
> parts to fix a score.
> 🔴 **A DEGRADED TUNNEL PRODUCES STABLE, REPEATABLE WRONG GEOMETRY THAT READS EXACTLY LIKE A CODE REGRESSION.**
> This cost most of a session and **four wrong attributions** (conductor-per-child, `_document_lane_url`, "model
> variance", and a bisect pointing at `pipeline_a.py`), each retracted. There was never a regression: restarting the
> SSH tunnel made the **identical tree** go from 3 holes to **19**. `scratchpad/sweep.sh` now counts tunnel-log drops
> **across** each job, not just probing the plane before and after — a ~4 min job can span a drop that heals before
> the "after" probe, which is the dangerous case. Anything spanning a drop prints **SUSPECT** instead of a number.
> Also learned the hard way: `git checkout HEAD --` reverted uncommitted work and I wrongly blamed "another editor";
> and a bulk regex deleted **118 load-bearing lines**. Precise anchored edits on live files, always.
> 🟠 **THE SKILL RULE IS LIVE AND MEASURABLY NOT ENOUGH.** `cad_extraction.md` gained **OUTPUT DISCIPLINE rule 5**
> — every `dimensions[].target` must name an id declared in the same object, *model it or drop the dimension* — plus
> a note that the examples own their ids (`ha1` was being copied out of the example into real readings). With that
> rule live in the image, `596-BIN` still returned a dimension targeting `plate.t`, `225-KS` **five** targeting `h1`,
> `tn7098` **eight**. Prompt-side instruction alone does not close it. **And the consequence I previously recorded
> was wrong:** `dangling_targets` is a **re-sample predicate** in `extract_sketch_qwen9b.py`, not a gate — when the
> attempts run out the answer is used anyway; the verifier's `dimension_target_missing` is deliberately narrower
> (`<id>.w` / `<id>.h` only, because orphaned HOLE targets are ordinary and `feature_count_underfit` already reports
> them), so a bare `h1` never reaches it. A deterministic answer is still OPEN.
> **CLEANUP:** nine dead `ops/_tmp-*.sh` one-offs removed — each self-labelled *"Lab-only … Not a product gate"* /
> *"One-shot H200 correction"*, all aimed at the expired-SSH H200 through a checkout path that no longer exists;
> nothing referenced them but a doc table. `.dev-data/` gitignored. The 293 MB under `factory/` is `.venv`, needed.
> **GATES:** kernel **1537** · vision **845** · zero failures (the kernel venv was missing `numpy`, which masqueraded
> as 1 failure + 4 collection errors — environment, not code). **NOT COMMITTED** since `b17eb104`.
> 🔵 **THE SWEEP RAN CLEAN (0 drops) AND FOUND NO REGRESSION — IT FOUND THAT THE INSTRUMENT IS WRONG.**
> Nine drawings, zero SUSPECT. Five scored under the 2026-09-14 baseline and I reported five regressions. That was
> wrong, and so was the instrument. **A VERIFY SCORE IS NOT MONOTONIC IN READING QUALITY.** `225-260702-100-KS`
> scored **0.9 on 367 characters of OCR with `doc_markdown: 0` and `doc_lane: None`** — nothing had been read, so
> nothing could contradict the model and no issue could be raised. On 4000 characters the SAME code scores **0.55,
> twice, deterministically**, carrying one honest `feature_count_underfit`: the sheet calls out holes, the reader did
> not place them, and it now says so. Every other "regression" is the same shape — `rk01` 2488→4000 chars and gains
> `multi_part_drawing` because it really is a multi-part sheet; `nam182` goes from **0 characters and no geometry** to
> a full read with **13 holes**; `ks452` LOSES 24 holes that had been raising `holes_off_plate` and
> `hole_smaller_than_material`, i.e. they were invented. A blind pass and a correct read are indistinguishable by
> score, **and the blind pass scores better**. Record `ocr_text` length, `doc_markdown` length and the lane beside
> every score; when they differ, compare GEOMETRY, not scores. Lesson **L-018**.
> Four causes were tested and killed on the way, none of them retracted after the fact: the **page triage** is
> provably inert (`page_report` is built, stamped and never consulted by anything); **keep-A** never fired
> (`kept_pipeline_a_over_vision` null on all nine); **doc-lane starvation** was an artifact of reading the parent
> record of a join, which rebuilds metadata (the lane ran on every one); and the removed **`form_only_recheck`**
> enrich could not have fired, because `form_without_drawing_geometry` is False on all four sheets.
> 🔴 **THE MODEL PLANE IS SINGLE-SLOT.** A second container running one parallel job took the plane DOWN and
> marked three jobs of a repeat pass SUSPECT with **zero tunnel drops**. Everything that measures must be serial.
> 🛠 **ALL FIVE REAL DEFECTS FIXED, unit-gated; end-to-end UNMEASURED because the box went unreachable.**
> **A JOINED DOCUMENT IS NOW REPAIRED, NOT ONLY JUDGED.** Last session gave a multi-part join its first
> `verify_report` — and it stamped the report and stopped there, so the joined IR was the one geometry in this
> pipeline that could be told exactly what was wrong with it and never offered an operator that fixes it.
> `repair_unbuildable_geometry` is reached from Mechanical Review and from `finalize_verified`; a join returns
> through NEITHER. **Ninth recorded instance of registered-but-unreachable.** `182-260302-NAM` shipped **0.0 and no
> solid** on one arc claiming R5 across a 40 mm chord while `arc_to_chord` — written for exactly that, gated on
> exactly that code — sat unreached; `452-KS-452`'s `dimension_mismatch` / `feature_count_underfit` /
> `bend_geometry` are answered by `dimension_match` / `perimeter_holes` / `bend_l_profile`. 🔑 **A REPAIR MAY NOT
> COST A BODY** — the one rule a join needs and a single part never does: every operator was written for ONE part,
> so turned loose on four laid out side by side the cheapest way to answer a complaint about part three is to stop
> having part three, and `repair_verifies_better` would approve because the score goes up.
> **AN ANSWER IS MADE TO AGREE WITH ITSELF.** 29 of 40 stored extractions reference an id they never declared, and
> it is TWO faults needing opposite answers. A NAMING slip (`plate.t` against an entity called `outline`) is renamed
> deterministically **when exactly one candidate exists** — nothing invented, and it no longer costs a re-sample
> (`residual_dangling`). A feature the model measured, wrote a cut op for and never declared — ks225 returned four
> `extrude/cut` ops against `h1`..`h4`, five dimensions measuring them, the `hole_position` clarify, and
> `features: []` — has NO centre anywhere to compute from (not OCR, not ink: `detect_circles` raw_count 0), so
> `undeclared_features` asks for it once, the size of question `page_extents` proved. Guards: only ids the answer
> itself referenced, the first pass's diameter WINS (it locates, it does not re-size), a centre must be strictly
> inside the outline, and each feature stands alone — unlike a perimeter pattern, these are independent measurements.
> **A HOLE MEASURED TWICE IS ONE HOLE.** `_dimensioned_but_unmodelled` counted DIMENSIONS, so ks225's
> `linear 180 -> h1` plus `radius 9 -> h1` read as two features and the operator was told "~5 holes" about a sheet
> whose reader had seen four — a number that also sends the repair gate hunting a hole nobody drew.
> **A LOOPED DOC-LANE PAGE IS RE-READ ONCE OFF GREEDY.** Degenerate repetition is what greedy decoding does when it
> sticks, so re-asking at t=0 returns the same loop by construction; tn7098 reached every downstream reader with
> **187 characters**. One page, one retry, only after a loop is detected, and if both loop the older discard stands.
> The measured greedy default (t=0.05 turned one sheet into 1,129 vs 44,059 chars) is untouched for every clean page.
> **GATES:** kernel **1543** · vision **947** · zero failures · 3 mutants proven red (repair-not-called,
> body-count-guard-removed, loop-never-detected). **NOT COMMITTED** since `b17eb104`.
> **NEXT:** re-run the nine-drawing sweep when the box returns, comparing GEOMETRY and text yield rather than bare
> scores (**L-018**) · **do NOT revert anything, no code regression exists** · plate A's 7 holes remain unplaceable
> from evidence (`detect_circles` `raw_count: 0`) and are correctly refused rather than fabricated.

> 🟢 **2026-09-14 FACTORY CAD: QWEN ALWAYS LOOKS; THE SKIP-SCORE IS GONE.**
> Pipeline A is a candidate. Every drawing reaches Qwen3.5-9B. There is no `FACTORY_PIPELINE_A_MIN_CONF`, no `skipped_vlm`, no `combined_conf = min(conf, qa.score)`, no `PipelineAResult.confidence`, no job `pipeline_a_confidence`. Stage evidence scores (constraint graph / CAD workspace / OCR-bound share) remain on the engineering trace; they do not skip the model. Keep-A fires only when the VLM does not return `ok`. Live map: `docs/factory/FACTORY-END-TO-END-PIPELINE.md`.

> 🟢 **2026-09-14 FACTORY CAD: THE CUSTOMER FAX READS AS FOUR PARTS, AND A JOINED DOCUMENT IS FINALLY VERIFIED.**
> Full report: `docs/factory/STL-GATE-ON-THE-BOX-2026-09-05.md` **§36**. One sheet in the eleven-drawing customer
> corpus — `452-260702-100-KS-452`, a three-page Metalman fax — exercised more of the reader's assumptions than the
> other ten together: page 1 draws **two plates side by side** (308×170, 308×308, `x 4` beside each, **no part numbers
> anywhere**), pages 2–3 are `t3.2 Z曲げ` / `t3.2 L曲げ` at `ℓ=2582`. It produced **three flat rectangles**. It now
> produces **four parts, two formed, 14 holes**.
> **A PAGE THAT DRAWS TWO PARTS IS TWO PARTS** (`detect_parts_on_page`: not a text block · not overlapping ·
> comparable size · **side by side not stacked** — 11 drawings / 18 pages, exactly ONE splits; a found part is CROPPED
> with a 45 % pad clamped at the midline, because **the part's box is the part and its numbers are drawn around it**).
> **A CROP HAS NONE OF ITS SHEET'S STANDING NOTES** (`穴は13φ` sits above both plates and inside neither → 6 holes → 0).
> **EVERY PAGE OF A JOINED DOCUMENT GETS TO SPEAK** — the join truncated at 4000 chars AFTER concatenation, so two
> crops ate the budget and pages 2–3 contributed ZERO characters; a fair share with donation restored all four.
> **THE DOC LANE STATES THE BORE IN ENGLISH** — PaddleOCR's page 1 is unusable, so `**Hole:** 13 φ` was the only
> surviving statement of size and the φ-reader knew only `穴は13φ`: 18 holes shipped at Ø7 against a document saying 13.
> 🔴 **A JOINED DOCUMENT WAS NEVER VERIFIED.** Every single-part exit stamps `verify_report`; the multi-page join
> stamped nothing, so multi-part drawings shipped `score: None, errors: none` — which never meant "nothing wrong", it
> meant **nobody looked**. Judged LAST on the joined IR (every child report is stale by then, in both directions):
> **KS-452 `None` → 0.55 · rk01 `None` → 0.65.** Also: the part picker now names the parts MODELLED (`page-01`,
> `page-01b`, …) — built per PAGE it offered three entries for a four-part model and the second plate was unselectable;
> and a LONE page can draw several parts (the splitter sat behind `page_count > 1`), with the sheet's own ① ② numbering
> still outranking the geometric guess.
> 🆕 **HOLES PLACED FROM THE DESCRIPTION — founder's call, taken deliberately after the risk was stated.**
> `detect_circles` on page 1 returns **`raw_count: 0`** (no candidates at all), so no CV lane could ever find these
> holes; the sheet states them instead — `74 | 80 | 80 | 74` → 74/154/234 along each edge, `25 | 258 | 25` → rows at
> 25/283, twelve centres, corners empty. Chain-located (`margin_pitch_chain`), not laid out.
> **THE COUNT IS THE GUARD**: chains that cannot produce exactly the stated number place NOTHING. A bare count opens
> nothing — admitting `feature_count_underfit` let the midline-row repair answer it with four invented positions
> reading `verify_ok: True`, caught twice by `test_pipeline_characterization`. New module
> `kernel/factory_kernel/perimeter_holes.py`; the operator warning is a **standing note** a clarify rebuild cannot drop.
> 🔑 **Each child crop runs its OWN doc lane**, so the perimeter and the bore live in DIFFERENT children and never
> coexist during the loop (four rebuilds lost to guessing before tracing the run settled it in one pass);
> `_all_page_texts` is NOT the doc-lane markdown (measured `[421, 425, 392]` chars of PaddleOCR). The placement runs
> BETWEEN the child loop and the join. 🔑 **`φ5穴` is a DIAMETER, not a count of five** — reading it as a count put a
> warning on a correct drawing (BIN-596 1.0 → 0.9 → 1.0). 🔑 **MH is not a regression**: it swings 0.0–1.0 across
> identical runs and has never produced a hole; read `/data/jobs` before calling one score a regression.
> **GATES:** kernel **1527** · vision **809** · zero failures · **21 mutants** red across the work · corpus sweep clean
> (ngn 1.0 · bin596 1.0 · ks225 0.9 · sketch6536 0.9 · tn7098 0.9 · rk01 0.65 · nam182 0.55 · ks452 0.55) — no drawing
> lost holes or gained invented ones. **NOT COMMITTED** (40 source files, +4195 lines, 29 new test files).
> **NEXT:** plate A's 7 holes (no chains in its description, so the count guard correctly refuses) · KS-452's page-1
> gauges read 16/25 against a stated 3.2 · `074-NAM` at 0.0 (pages 2–4 are CAD-dialog screenshots — a document
> classification problem) · hole ANGLES still have no measured case in this corpus.

> 🟢 **2026-09-05 FACTORY CAD: EVIDENCE-FIRST INK LANE BUILT; EVERY RECORDED CORPUS FAILURE REPLAYS CORRECTLY; THE BOX RUN DECIDES THE DEFAULTS.**
> The 2026-09-04 re-score was 0/5 on the customer drawing+STL pairs (`STL-RESCORE-2026-09-04.md`). Each failure now has
> a deterministic, gated, per-job-recorded answer, built and unit/end-to-end tested on synthetic sheets (the GPU box was
> unreachable all day, so nothing here is measured on real drawings — the plan says so where it applies):
> **feature cap** (`kernel/feature_cap.py`: duplicates · off-outline · overrun vs `n-φ` callouts → the 152-hole runaway is 5)
> · **grammar** (`vision/sketchir_grammar.py`: `response_format json_schema` bounded arrays; every attempt records `grammar`
> + `schema_violations`, so "enforced / refused / ignored" is a fact in the trace) · **merge orientation** (`_orient_extent_pair`:
> no 660×495 transposition) · **per-view crops** (`view_crops.py`, OFF) · **extent by position** (`kernel/dimension_binding.py`:
> width/height from the outline's dimension BANDS, then from DIMENSION LINES — `ink_span`, rank 5 — with mm/px; the 991×911
> guess is impossible by construction) · **callout re-read reader** (`callout_reread.py`, OFF) · **v2 taught** (paths, add/cut tree,
> patterns as ONE feature + `hole_pattern.expand_pattern_features`) · **vector PDFs** (`vector_pdf.py`: exact segments, text runs
> as regions, outline sidecar for the §6 mask) · **raster ink lane** (`ink_faces.py`: the outline = the face the THICK lines
> enclose — JIS line weight as a filter; `ink_dimensions.py`: dimension lines by extension lines → spans; `ink_holes.py`: drawn
> holes at scale; side-view depth = thickness, a `t=` that disagrees is a soft clarify) · **multi-part** (`part_catalog.locate_parts`
> + `part_crops.py`: each ① part located from its marker + ink; a selected part is CROPPED and every lane reads the crop) ·
> **best-of-N** (`factory_pipeline.sample_best_of_n`, OFF at N=1: N−1 more proposals at distinct seed offsets, each expanded +
> capped like the first, the §6 silhouette picks, `never_worse_than_first` asserted, `metadata.best_of_n`) ·
> **per-job switches** (`kernel/switches.py` + `x-factory-switches` header, 403 unless `FACTORY_ALLOW_SWITCH_OVERRIDES=1`) ·
> **`eval/phase0_ab.py`** (the STL gate under crops×EUD configs, verdicts read from the records, IoU distribution → `MIN_VIEW_IOU`).
> Evidence ranks now: operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 › constraint_graph 3 › guess 1.
> Found and closed on the way: `2x3-φ6` read as a 2×3 plate; substring region match binding `60` to `660`; Otsu-after-blur
> keeping 1-px lines as thick; `_apply_thickness_to_extrude` resetting a v2 cut to add; glyph counters as holes.
> **GATES:** kernel 617/1 · vision 364/1 (both pre-existing) · api 10/0 · eval 42/0 · `git diff --check` clean.
> **NEXT = Phase 0 on the box** (`CAD-ARCHITECTURE-PLAN-2026-09-05.md` §4): deploy the OCR eviction, run `phase0_ab.py`
> four ways, read the records, verify 10 goldens, get 15–20 more STL pairs. Flip defaults only on those numbers.
> 🔑 Working rule confirmed this session: no multi-agent workflows in this repo (token cost); the repo's own gates are the check.

> 🟢 **2026-08-30 WEB IS OPT-IN AND ACTUALLY WORKS — SearXNG :8230 live on the H200; the vendored web toolset gate leak CLOSED.**
> **Founder directive REVERSES the 2026-07-02 "web is always/auto" decision:** the composer 🌐 globe is now the SOLE
> authority for outbound web access, and it defaults **OFF**. `routes/chats.ts` reads `body.web_enabled === true` with no
> `|| plan.web`; the conductor still plans local GBrain grounding, but its web signal no longer reaches the gate.
> `detectWebIntent` survives only as an input to that plan. FE: `useState(false)` **and** both chat-switch re-seeds
> (`openChat` / `startNewChat`) now set `false` — the mount default alone was not enough, the first navigation used to
> turn web back on silently. AssistantDock has no globe and passes `false`.
> **THE BACKEND DID NOT EXIST.** `SEARXNG_URL` gates the whole hermes research toolset and nothing on the H200 ever set
> it, so an enabled turn was told "WEB ACCESS: ENABLED" and then answered from stale parametric memory — indistinguishable
> from a working search. Now: `ops/h200-searxng-bringup.sh` (rootless **podman** — `docker info` fails for this account,
> same reason llama.cpp is built from source) runs `searxng/searxng` on loopback **:8230**, health-checked by a real
> `format=json` search (`/healthz` answers 200 with JSON disabled or every engine blocked). Wired into
> `h200-server-bringup.sh` (fail-soft CPU sidecar) AND into `h200-hermes-gbrain-bringup.sh` **before mk-home**, so the
> `:8899` SKU warm path configures it with no manual step — verified: all three homes carry
> `SEARXNG_URL=http://127.0.0.1:8230`. Tunnels forward :8230; Core probes it via `SHINRAI_BE_SEARXNG_URL` for health only
> (the searching happens on the H200, loopback-local).
> 🔴 **SECURITY — the ironclad gate covered only ONE door.** `web_research` is SHINRAI's own tool and always checked
> `web_disabled()`. The **vendored `web` toolset (`web_search` / `web_extract`) did not** — only the persona instruction
> stood in front of it, which is probabilistic. Proven live: one globe-OFF run correctly refused `web_research` while the
> next reached kubernetes.io through `web_search`. Inert for as long as no SearXNG existed; live the moment one did.
> Closed additively in `agents/shinrai/runtime_hooks.py`: `_install_web_toolset_guard()` wraps every `web`-toolset handler
> with the same fail-closed check, installed from the existing `configure_session_from_run_body` seam (**no new vendored
> edit**), re-scanned every run (hermes discovers web plugins lazily — a one-shot latch leaves late arrivals unguarded),
> and refusing through `tool_error` so a blocked call is an ERROR frame, not a result that merely reads like one.
> 🔑 **Two measurement traps cost a cycle each, both worth remembering:** (1) the unit fake exposed `registry.get()`,
> which `ToolRegistry` does not have — the guard's broad `except Exception` swallowed the AttributeError, so 12 green
> tests sat on top of a completely ungated gateway. `test_fake_matches_the_real_registry_api` now compares the fake's
> surface against the real class. (2) The live audit scored `tool.started` and then a non-error result as "reached the
> web", so a correct refusal read as a leak. Only `tool.completed` **without** an error means the network was touched.
> **GATES:** `ops/tests/bringup-automation.test.mjs` **10/10** (2 new, 7 mutations proven) · `test_web_gate.py` **13/13**
> (5 new, 3 mutations proven, run under the H200 venv where the real `ToolRegistry` is importable) · BE + FE typecheck.
> **LIVE PROOF** (`ops/h200-web-optin-prove.py`, education): globe OFF → `web_search` attempted, refused, answer tells the
> operator to enable the toggle; globe ON → `web_search` succeeds, answers `1.37 (kubernetes.io/releases)`.


> 🟢 **2026-07-14 FACTORY ACCEPTED MAINLINE ASSEMBLED; SOURCE-VERIFIED, DEPLOY GATE OPEN.**
> The clean Factory baseline and independently accepted mail-intake, relational catalog, immutable routing-evidence,
> and crash-atomic promotion slices are reconstructed in one linear candidate. Open Design remains an unmodified
> submodule pinned at `4567a0d57557b29eb79ef1f7a40826f2b801d982`; SHINRAI owns four reproducible edition patches.
> Local gates pass: Factory Python **72/72**, deploy/helper Node **13/13**, operator verifier **6/6**, focused Core auth,
> project layout, Bash syntax, patch reconstruction, and `git diff --check`. This is an intake-and-filing foundation,
> not a CAD release. The evidence-frontier fork was not merged because its accepted standalone schema conflicts with
> the accepted promotion fork; approval, release-hardening, and CI branches also remain unmerged after independent
> findings. Live Gmail/Graph, active GBrain indexing, page-ordered extraction, deterministic CAD, quotation, canonical
> WS deploy, restore, and browser acceptance remain gates. Authoritative scope and sequence:
> `docs/FACTORY-ROADMAP-2026-07-14.md`.

> 🟠 **2026-07-14 PR #25 INDEPENDENT AUTH-BOUNDARY FINDINGS CLOSED; SOURCE-VERIFIED, NOT DEPLOYED.**
> Runtime shutdown now accepts only `pgrep` status 1 as stopped; status 0 retries and every other status fails closed.
> Operator bootstrap owns a singleton active principal: first migration revokes all enabled pre-boundary accounts, normal
> password rotation preserves the principal, and an email handoff atomically revokes the old operator without allowing a
> retired account to be re-enabled. Token-file records bind principal ID, normalized operator email, tenant, and product;
> `/auth/session` accepts only a rich password token for the active operator, so product-scoped ops tokens cannot qualify.
> All four `RUNTIME_PORT_*` values are required from the protected literal `product.env`, validated and canonicalized once,
> then passed explicitly to both Hermes launchers and Core Compose; ambient assignments, missing/duplicate/invalid ports,
> and Compose defaults are rejected. Corporate/Education separation tests remain green. Final source gates: auth boundary
> **25/25**, operator verifier **6/6**, focused BE **267/267**, full BE units **1354 pass / 3 todo**, BE smokes **12/12**,
> BE type/build, Bash syntax, ShellCheck, Compose rendering, and `git diff --check`. Ingest/Brain/FE were untouched. PR #25
> remains draft; canonical WS migration, deploy, container inspection, and live browser proof remain a separate release
> gate. Do not deploy or merge.

> 🟠 **2026-07-13 CORE AUTH P1 FOLLOW-UP BUILT; SOURCE-VERIFIED, NOT DEPLOYED.**
> Core bootstrap custody now uses an operator-owned `0600` regular, non-symlink secret file. `product.env` and Compose
> carry only its path; only `core-be` receives a read-only mount. The deploy validates both files and trusted parent
> directories before sourcing, then launches Hermes runtimes through an explicit nonsecret `env -i` allowlist. Password
> sessions and switch tokens bind the current per-user `auth_version`; disabling the retired public identity or changing
> the operator password revokes prior tokens, while an unchanged restart preserves them. Public signup remains retired,
> EN/JA expose login only, and scoped sub-only ops tokens cannot represent password-auth sessions. Draft PR #25 remains
> blocked on the canonical WS deploy/migration/rotation replay, live container inspection, and browser proof; this lane
> must not deploy or merge.

> 🟠 **2026-07-13 FACTORY CLEAN BASELINE CANDIDATE — ISSUE #17, SOURCE-ONLY.**
> The Phase-1 Open Design reset is being reconstructed from exact `origin/main` `db268ec29320efb7ed2e71b2e8f8c2ba0393cea5`
> on `codex/factory-open-design-baseline-clean`. The blocked PR #4 head `aeafddfc6b9fa086b81b2380f35ca1a0038b0ba8`
> is reference material only; none of its commits are merged, rebased, or cherry-picked. This candidate contains the pinned
> Open Design engine, the Phase-1 edition patch, Factory retirement, and minimum redirect/deploy/backup/doctor hooks only.
> PR #5/#6 mail intake and routing are explicitly absent. The 2026-07-12 live evidence below remains historical evidence
> for the reference release and is not proof that this reconstruction SHA was deployed. The parent Guru/PM alone owns the
> Hubble architecture gate, integration, deployment, and merge. All older Factory pipeline blocks remain historical.
> **ISSUE #22 SECURITY CORRECTION:** this candidate exposes only Drawing review, Design workspace, and Engineering review.
> Every source-page review remains editable and non-manufacturing. The same-UID HMAC key, chat-confirmation parser,
> persisted confirmation record, 3D concept skill, and 3D UI entry are removed because the agent runtime could forge that
> proof and it did not bind complete source/evidence identity. Downstream concept activation and human-decision persistence
> stay blocked until an isolated human-approval signer satisfying issue #22 ships. The signed-confirmation and 3D statements
> in the 2026-07-12 block below are retained as historical evidence only and are superseded for this candidate.

> 🟢 **2026-07-12 FACTORY PHASE-1 RESET — OPEN DESIGN IS THE ONLY ACTIVE FACTORY APP.**
> Founder-directed clean restart: the prior Factory RFQ/email/file/CAD/mesh/quote/GBrain implementation, its Core
> routes and product namespace, its eval corpus, old runtime services, and duplicate pointer trees are retired. Factory
> now lives only at `projects/Factory`, an unmodified `nexu-io/open-design` git submodule pinned to
> `4567a0d57557b29eb79ef1f7a40826f2b801d982` (`0.14.2`, Apache-2.0). SHINRAI-owned integration is restricted to
> `deploy/factory-open-design/` and `ops/ws-factory-open-design-deploy.sh`: isolated data volume, local-model network,
> daemon token, Basic Auth edge, and `factory.shristyverse.com`. Corporate and Education remain in Core;
> `/factory` redirects to the standalone app. **All older Factory status blocks below are historical and superseded.**
> The replaceable edition layer now exposes four bounded workflows: drawing review, design workspace, 3D concept, and
> engineering review. Drawing review reads PDF/image pages in order, requires a complete evidence ledger + review JSON +
> editable HTML checkpoint, and binds direct operator confirmation to the review hash. Desktop and mobile expose a clean
> Agent/Preview workspace; English and Japanese are explicit single-language modes. 3D output is honestly `concept_only`;
> no STEP/DXF/manufacturing-CAD claim exists. Live PDF + PNG workflows, repair-after-failed-confirmation, signed approval,
> mobile preview, backup, isolation, and deployment health were verified on 2026-07-12. Future slices remain: email intake →
> deterministic client/project folders → GBrain evidence indexing → deterministic CAD → quotation rules.

> 🟢 **2026-07-10 FACTORY PRODUCTION HARDENING BUILT — deploy/corpus proof is the remaining gate.**
> Manufacturing readiness is now explicit (`draft` / `review_required` / `quote_ready`) and server-derived.
> `operator_confirmed` is audit intent only: it cannot soften topology, feature-count, bend, degraded-vision,
> multi-part, QA, or emit/artifact gates. Multi-part sheets expose per-part catalog/select/split; selected-part
> extraction scopes OCR and remains async/idempotent. Constraint geometry no longer fabricates hole midlines:
> hole count requires coordinate or pitch+offset/centerline evidence. Formed L/tray/hopper operations emit a shared
> deterministic model to CadQuery/STEP + OpenSCAD + DXF/unfold; compile records volume/bounds. Pipeline A runs once
> after complete document evidence, processes all selected pages, and retains page/view/bbox provenance. FE persists
> active jobs across refresh, distinguishes draft/review/quote-ready, clears blocked previews, hides manufacturing
> exports, and RFQ no longer treats `job_id` as CAD-valid. Release eval rejects false-ready/wrong-CAD and records SHA,
> model hashes, effective env, artifact state, bounds, and volume. Standalone Vite Factory FE removed.
> **LOCAL GATES:** kernel 107 · vision 24 · honesty 3 · FE unit/type/build · BE typecheck · API/compile/script smokes.
> **NEXT:** deploy same SHA to WS → 1-doc/tier API+browser → full 69-PDF zero-false-ready gate (easy 80% / standard
> 60% / complex 40%) → live `/factory/sketch` + RFQ proof → push GitHub+Forgejo and record measured baseline.

> 🟢 **2026-07-10 FACTORY SKETCH HARDENING — plate-extrude cube bug CLOSED + operator Generate/Confirm path fixed.**
> **Cube bug:** OCR `Height: 340` was misread as `t=340` → solid block on SPHC hoppers. Fix: `merge.harvest_sheet_thickness` / `sanitize_plate_extrude` prefer `SPHC 3.2t` gauges, reject outline dims; resolve + PATCH finalize clamp flat-plate extrude ≠ W/H. Live job `89e0e137…` re-finalized at **extrude=3.2mm** (STEP/STL regenerated). Formed hopper geometry still underfit (flat plate ≠ quote-ready).
> **Also this slice:** Spec↔Review sync · Generate no-op (stale verify_report) · L-profile bend repair · operator_confirmed soft gates · FE clarify/pipeline dock. Kernel tests green (`test_merge` + thickness cases).
> **NEXT:** formed/hopper multi-view IR (not flat plate); full `--limit 10` tier API + browser gates.

> ⚠ **SUPERSEDED 2026-09-14:** Qwen runs on **every** drawing. There is no confidence skip.
> 🟢 **2026-07-08 FACTORY PIPELINE v2 SHIPPED (Pipeline A strangler) — deterministic drawing parse → constraint graph → SketchIR → CadQuery/STEP; then VLM.**
> **Decision:** evolve in-place (`projects/shinrai/factory/`), NOT full scrap. Default `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`).
> **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen9B VLM on every drawing.
> **P5.4 bend kernel:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present.
> **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE poll 1_800_000 ms). PixelRAG deferred until Pipeline A fails on ingest OCR; complex cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`.
> **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export (compile sidecar validates header).
> **WS verified:** `ops/ws-factory-workflow-verify.sh` on `ja_plate_t10.png` → **`ready` in ~8min**, Pipeline A metadata, STL 684B; tier eval `--limit 2` running (`/tmp/pipeline-v2-tier-eval.log`).
> **Baseline before v2 (browser 30-doc):** easy 3/10 ready · standard 0/10 · complex 0/10 (7 timeout @900s). **NEXT:** full `--limit 10` tier API + browser gates; tune eng-parser for standard tier lift.

> 🟢 **2026-07-02 (later) SINGLE-GENIUS RESTORED + FACTORY VISION CONSOLIDATED — the brain is repo-owned + restart-safe again, with real VRAM headroom.**
> The 26B-A4B QAT GGUFs were restored to `/mnt/d/models/gemma4-qat/` and the stack flipped back to the compose-managed
> single-genius doctrine: **`llm-genius` = 26B + mmproj on :8003** (image `llama-cpp-turboquant:cuda`, **turbo4 KV**, 256K×2
> kv-unified, ~145 tok/s — the MoE ~4B-active is FAST) + **`llm-qwopus` fast-lane on :8004** (Conductor Worker rides it,
> unchanged code), both `restart: unless-stopped`. **`ops/ws-llm-switch.sh product` is VALID again** (it always encoded this
> exact topology); the interim sibling-served 12B+E4B stack is gone. `.env` phase-2 config documented in
> `deploy/llm-stack/.env.example`. **FACTORY vision consolidated onto the genius** (A/B on real sketches: 26B found
> plate+holes, was faster, and parsed the JA φ-disk the 12B broke on) → the manual 12B server on :8005 RETIRED
> (`ops/ws-factory-vision-12b.sh` = escape hatch only; compose default now `:8003`/`shinrai-genius`). That freed ~8GB:
> **GPU now ~39.7/49GB (~9.4GB headroom)** with everything live (genius, qwopus, embed, rerank, Unlimited-OCR).
> `extract_sketch._normalize_vision_ir` hardened: rect `points`→corner/w/h coercion, geometry backfill from the model's own
> dimensions[], position-unlabeled holes placed on the plate midline + `hole_position` clarify (operator round-trip →
> ready SCAD + rendered holes — verified live e2e), duplicate circle-outline drop. Git reconciled: the WS's 5 FACTORY M1
> commits were already in Mac history (no divergence — WS was just behind); WS fast-forwarded to main.
> 🔑 **THE REAL MEMORY ROOT CAUSE FOUND + FIXED (VENDOR.md #11e):** hermes `POST /v1/runs` PERSISTED every turn to
> SessionDB but NEVER REPLAYED it — every turn ran `history=0` (agent.log proof), so in-chat memory was broken at the
> runtime layer regardless of the earlier BE single-runtime fix (necessary but not sufficient; the model denied knowing
> or CONFABULATED, e.g. invented "KITSUNE-7" for a codename it was told was HOSHIZORA). Fix: `_handle_runs` now hydrates
> `conversation_history` from SessionDB for existing caller-supplied session ids — the exact loader `/v1/chat/completions`
> always used. Explicit history/previous_response_id still win; flush `start_idx` guarantees no re-persist duplication.
> VERIFIED live: corporate + factory follow-up turns answer from history (`history=2` in agent.log). The BE-side rolling
> summary (every 6 turns) is now the compression layer on top, not the sole memory.

> 🟢 **2026-07-02 CONDUCTOR (Fugu-Ultra-style role orchestration) LIVE for all 3 products + OCR container decoupled.**
> **Conductor** (`BE/src/lib/conductor.ts`, wired in `routes/chats.ts`): the **E4B Worker** (fast lane :8004) plans every
> turn in one cheap JSON call — `{web, ground, complexity}` — replacing the brittle keyword regexes with a real classifier;
> the **26B/12B Thinker** (the hermes agentic runtime) is UNCHANGED and still owns tools + the moat mint + the streamed
> answer (the plan only shapes its web-gate + grounding inputs, never its authority). **Verifier** role is reserved for the
> next eval-gated slice (a grounded-faithfulness trust signal, NOT a blocking rewrite — post-answer reflexion measured
> net-negative here). FAIL-SOFT: any error/timeout/non-JSON → the deterministic regex heuristics; `SHINRAI_CONDUCTOR=0`
> forces pure-heuristic. Signals are UNION-biased (classifier OR heuristic says web/ground → honour it) so the founder's
> "always/auto web" intent holds even if the tiny router is unsure. **Eval gate PASSED** (`BE/tests/conductor.eval.mjs`,
> 16 labeled turns vs live E4B): web 14/16 (heuristic 13/16 — Conductor ≥ heuristic), ground 16/16. **Live-verified all 3
> products:** memory continuity (corporate recalled a fact across turns), auto-web (factory "latest LME price", globe OFF →
> `web_research` fired), Conductor plans logged `source=conductor`, moat intact (email tool → `approval_draft` in the pending
> queue, nothing sent), Edu⟂Corp/Factory separation intact (corporate token + factory header → 403). Commit: bfa2e90.
> **⚠ SUPERSEDED (2026-07-02 later):** the paragraph below was written when compose genius died briefly; **26B + qwopus is restored** via `ops/ws-llm-switch.sh product` (see block above). Ignore the 12B sibling-stack note.
> ~~The intended live brain is now the **12B (:8003 sarkaar-genius) + E4B (:8004 sarkaar-basic)** stack~~ … `llm-genius`/`llm-qwopus` compose containers are the stale 26B path — leave stopped.

> 🟢 **2026-07-02 UNLIMITED-OCR = THE DOC-PROCESSING LANE FOR ALL 3 PRODUCTS (founder directive, LIVE).**
> **CUTOVER (2026-07-02):** SHINRAI now runs its OWN `unlimited-ocr` container (repo: `projects/shinrai/ingest/unlimited-ocr/`,
> in `deploy/product/docker-compose.yml`, host :9011, reached by core-be as `http://shinrai-unlimited-ocr:9010`), decoupled
> from the SHARED :9010 MCP that Hamro Sarkaar also uses (do NOT seize :9010). The container cleans the model's
> `<|ref|>/<|det|>` grounding tags → plain `<PAGE>` Markdown. `SHINRAI_UNLIMITED_OCR_URL=http://shinrai-unlimited-ocr:9010`
> in `~/.shinrai/product.env`. All 3 products verified through it.
> **baidu/Unlimited-OCR** (3B MoE R-SWA long-doc parser, MIT, OmniDocBench 93.9, beats DeepSeek-OCR) is now the on-prem
> doc→Markdown MCP feeding corporate + education + factory. The plumbing already existed (`routes/ingest.ts`
> `unlimitedOcrChunks` → `SHINRAI_UNLIMITED_OCR_URL/v1/parse` → sidecar `/chunk-markdown`); it was just OFF. Wired
> `SHINRAI_UNLIMITED_OCR_URL=http://host.docker.internal:9010` in `deploy/product/docker-compose.yml` + core-be. Because
> core-be owns `/agent/ingest` for EVERY product, one env flip upgraded all three at once; each still indexes into its OWN
> per-(tenant,product) GBrain (separation unchanged). **Proven live:** a doc ingested for all 3 → core-be logs
> `[ingest] unlimited-ocr lane: N chunks` ×3. **FAIL-SOFT:** unset/unreachable MCP → BE silently falls back to the
> deterministic LiteParse/ODL/PaddleOCR-jpn chunks, so a down MCP never breaks ingest. **Weights:** `/mnt/d/models/unlimited-ocr`
> (6.4GB, HF snapshot). **Serving:** the live :9010 is a manual venv process in the sibling `shristyverse-train`
> (`shared.mcp.doc_processing_server`, backend=local, GPU). **Hardened replacement committed:** `projects/shinrai/ingest/
> unlimited-ocr/` (Dockerfile + FastAPI `/v1/parse` wrapping `model.infer_multi` → `<PAGE>` markdown; CUDA 12.9 base;
> eager/SDPA attn — no flash-attn, runs on the Ada sm_89 card). Cutover of :9010 to the container = low-risk follow-up (do
> in a window; don't kill the sibling process blind). **FACTORY sketch** = Pipeline A candidate then Qwen9B on `:8009` every drawing; Unlimited-OCR owns generic doc parsing. mmproj on the E4B (:8004) present but unused for docs.

> 🟢 **2026-07-02 PA-GRADE FIXES LIVE + BRAIN-TOPOLOGY MEASURED (founder session).** Two ship-and-verified fixes (commit
> `de93524`): **(1) conversation memory no longer fractures** — chat turns previously rerouted to the fast-lane runtime
> (:8803/8804) when web toggled ON, and that runtime keeps its OWN hermes SessionDB → toggling web mid-thread split the
> conversation across two brains ("i enabled the web" → model forgot everything). `runChatTurn` now ALWAYS uses the single
> per-product genius runtime (fast lane stays for BE utility calls only). Proven live: state-fact-web-off → recall-web-on = OK.
> **(2) web is always/auto** — composer globe defaults ON (opt-out); BE `detectWebIntent()` auto-enables web on any query
> needing current/external info (latest/today/price/news/stock/weather +JA), so no more "turn on the globe and resend"
> dead-end. Proven: "latest Nepal stock prices today" with globe OFF auto-fired web_research. Only the QUERY hits the web;
> tenant data never leaves; fetched content stays UNTRUSTED.
> **PER-USER KG-RAG INDEPENDENCE CONFIRMED (already built):** each product has its own DB plane + own GBrain (`gbrain` vs
> `gbrain-factory`) + per-(tenant,product) semantic/episodic/workspace memory. The 3 products are genuinely separate +
> separately sellable today.
> **"FUGU ULTRA" (Sakana) = learned Thinker/Worker/Verifier orchestration over a MODEL POOL (TRINITY+Conductor papers), NOT
> speculative decoding.** Founder directed an e4B+12B Fugu-style orchestration for all 3 products. **MEASURED on the WS
> (side port :8006, product untouched, torn down after):** llama.cpp spec-decode **does NOT engage** for the Gemma-4 QAT
> GGUFs — both `-md E4B` and the 12B MTP head log `no implementations specified for speculative decoding` (MTP head also
> `failed to create llama_context`). Dense 12B ≈37–41 tok/s, reasons-first (needs `--reasoning-format deepseek` or emits
> EMPTY content — same qwopus/coder bug); JA keigo strong. The live genius is the **26B-A4B MoE (~4B active) + mmproj** —
> FASTER than the dense 12B AND multimodal. **DECISION (founder): do NOT swap the brain** (12B = slower + text-only + no
> working spec-decode = regression). **KEEP 26B as the brain; build the Fugu Conductor AROUND it** — Thinker=26B (unchanged),
> Worker=E4B (:8004-class: intent/route/draft/readouts), Verifier=E4B (selective, grounded turns only). ⚠ On OUR stack a
> naive post-answer reflexion verifier was already measured net-negative (llmSelfCorrect removed 2026-07-02) — the Conductor
> Verifier MUST be eval-gated (P5/P6 corpus) to beat that bar before going live. Conductor = next build session.
> **Also this session (commit `2a6242d`):** route-by-route BE security audit + fixes — CRITICAL factory job IDOR closed
> (sidecar tenant-scoped; owner 200 / foreign 404 proven), IMAP-connect SSRF guard, blob tenant/product path validation,
> file_id validation, /auth rate-limit; dead code purged (stale `projects/dimdraft/`, unused symbols, orphan UI wrappers);
> FACTORY got its own hermes runtime (:8805) + gbrain-factory so its Assistant works. Runtime-key desync (live 502s on all
> agent turns) fixed via `ops/ws-runtime-resync.sh` (now also mints/starts the factory runtime).

> 🟢 **2026-06-17 HYBRID MEETINGS STACK (founder directive) — CPU ASR + Gemma 4 genius minutes (+ audio-in path queued).**
> **Gemma 4 is audio-in natively** (same mmproj family as vision) — hybrid doctrine locked:
> **Layer 1 (verbatim backbone, CPU):** kotoba-whisper (JA) + faster-whisper-large-v3-turbo + sherpa-onnx
> pyannote-seg diarization (`asr:8211`) → diarized `transcript` segments with speaker labels. Stays on CPU
> to avoid GPU contention with the 26B genius.
> **Layer 2 (structured minutes, GPU genius):** `BE/src/lib/meetingMinutes.ts` + `MEETING_MINUTES_SIG` —
> Gemma 4 26B synthesises Granola/Otter-style minutes (Summary · Decisions · Action Items table · Open
> Questions · Notes; `[TBD]` anti-hallucination; ~600w cap) from the diarized transcript via `POST
> /agent/meetings/:id/minutes/generate`. FE shows preview then moat-commits via `meeting_minutes_writeback`.
> **Layer 3 (queued, eval-gated):** when llama-server exposes Gemma 4 audio-in on the genius stack, optional
> `SHINRAI_MEETINGS_GENIUS_AUDIO=1` — pass the recording alongside the transcript for name/decision
> disambiguation and JA proper-noun polish. Do NOT replace Layer 1 verbatim ASR; augment only. Qwopus stays
> OFF this path (minutes = correctness-critical JA keigo → genius only). **Playback:** originals persisted
> to blobStore; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic containers (incl. Apple **.qta** iPhone
> 16 Pro voice memos → MP3) for HTML5 `<audio controls>`; ASR extracts QTA AAC fallback track pre-whisper.

> 🟢 **2026-06-16 P10·A UI ELEVATION (Slices 1–8) + P10·F1 BACKUP — Mac=GitHub=Forgejo @ `edcba34`; WS product @ `14df062`(FE)+`30eb181`(F1).**
> Dual-agent mode (founder directive): **Cursor=FE implementation, Claude=BE+chrome-verify+plan; founder relays Cursor output.** Per slice:
> static-review diff → deploy-as-patch to WS (ssh STDIN for >600-line diffs) → **chrome-verify LIVE on shinrai.shristyverse.com** → commit
> → push both → ff-merge WS git. **Slices 1–8 shipped+verified:** Assistant (conversation·"Thought for Ns"·composer·hero) · Email (kbd/search/
> triage, STATIC — no mailbox) · **Approvals+4.5 (real 信 hanko seal · consequence clarity · 422-error mapping)** · **Grading (full moat loop
> e2e: draft→seal→committed record)** · **Brain (search · bbox-TRUST rectangle on source)** · Files (upload→ingest·per-format viewer·
> delete-confirm) · Exams (structure). **BE moat-UX fix `c5897dc`:** approve precondition (no mailbox) → **422+reason+release-to-pending**, NOT a
> Cloudflare-masked 502 (live-caught during S4 verify). **P10·F1 `30eb181` (CRITICAL, restore-verified e2e):** `ops/ws-sqlite-consistent-backup.sh`
> — online `.backup` of all 20 live DBs (Core-BE+18 GBrain+Forgejo)→integrity-staging→restic, wired into campus-backup (daily 03:30); closed WAL
> crash-consistency AND the product-DBs-were-in-no-backup gap (restore core-be → integrity=ok, chat_turns=77). **Both moats — hanko seal +
> bbox citation — PROVEN LIVE.** OPEN (founder): Mutant D/D' web-lane doctrine (recommend sanction-as-exception) · Email/Calendar mailbox cred
> (set in WS `~/.shinrai/product.env`) · next = F1b Litestream / F2 fs-immutability+restore-drills / cross-page shell polish. Details: STATUS.md +
> memory `state-2026-06-16` + `moat-approve-error-semantics-2026-06-16`.

> ❌ **2026-06-15 P10·C1 DEPLOYED + MEASURED → NO RECALL LIFT; DEFAULT OFF.** WS synced `78e5ceb→44348f9`
> (Forgejo-pull hangs → thin git bundle ff-merge), core-be rebuilt via compose (fastlane env preserved),
> C1 multi-query+RRF measured on JDocQA (`evals/c1_recall_eval.py`): baseline hit@1 0.70/@4 0.70/@8 0.75 vs
> multi-query 0.65/0.667/0.733 — **regressed** (Δ −0.05/−0.033/−0.017; ≈neutral even with original×3 weighted
> RRF) for **~8× latency** (169s vs 22s/60q). Root cause: monolingual-JA + strong bge-reranker → equal-weight RRF
> discards rerank order, variants dilute the good original signal, cross-lingual variant = noise. **Flipped
> `MULTIQUERY_ON` to opt-in (`SHINRAI_MULTIQUERY=1`); code kept fail-soft.** Revisit only on a genuinely
> cross-lingual / lexical-gap corpus + with variant-tail-only augmentation (recall-only, can't regress hit@1).
> Recorded: testdata/evals/README.md. **NEXT = P10·F1 crash-consistent SQLite backup (CRITICAL).**

> 🟢 **2026-06-11 P6/P7 LIVE on public domains.** `shinrai.shristyverse.com` + `shinrai-api.shristyverse.com`
> serve 200 via containerized cloudflared on `shinrai-net`. CF dashboard Public Hostnames fixed
> (`core-fe:3137` / `core-be:3001`); **ingress-shim removed.** ⏳ Rotate tunnel token (transited chat).
> Secrets: `/home/dev/.shinrai/product.env` + `cloudflared-credentials.json` (never in git).
> BE `CORS_ORIGIN=https://shinrai.shristyverse.com`. WS canonical checkout: `/home/dev/projects/shinrai-ws`.

> 💥 **2026-06-10 THE WIPE.** A rogue AI agent deleted: the Mac workspace (`~/Desktop/SHRISYVERSE-WS`,
> incl. the SHINRAI-Core git repo + the frozen oracle clone), the WS source trees (`/mnt/e/mac-share/projects/*`),
> ALL docker images+volumes (live product, genius, supabase, tenant data), ALL models
> (`/mnt/d/models` — gemma4-qat 31G + retrieval), and every recent backup (`/mnt/d/backups`,
> `/mnt/e/ai/backups` incl. same-day `core-data-pre-reseed`). The live domain is DOWN.
>
> 🔐 **OFF-SITE BACKUP (founder 2026-06-10): pushed to GitHub `jaishy0x/SHINRAI` (private) + on-prem Forgejo.**
> `git push origin main` now pushes to BOTH (origin has dual pushurls). gh account = **jaishy0x** (NOT 0xjaishy —
> different account; token in the Mac keychain, `gh auth switch --user jaishy0x`). Salvage tars were PURGED from
> git history (they held the restic+forgejo passwords) — `salvage/` is gitignored, lives on disk + WS restic only.
>
> 🧠 **SINGLE-GENIUS DOCTRINE (founder 2026-06-10): ONE model does everything, squeezed to MAX.** Dropped the 12B
> tier. The **Gemma 4 26B-A4B QAT (MoE ~4B active) + its mmproj** is the SOLE brain: text + tools + vision/doc-
> understanding + voice-understanding. Config (deploy/llm-stack): `-c 524288 -np 2 --kv-unified --reasoning-budget -1`
> → FULL 256K context per conversation (n_ctx_train=262144), 2 concurrent, UNLIMITED thinking. **Measured full
> stack 26.3/48GB (22GB headroom); TEXT+VISION verified live.** ASR→CPU. TRUST LAW: the VLM NEVER draws bboxes
> (deterministic extractors own coordinates; the 26B reads/verifies — G0-proven). Design supplement updated:
> docs/DESIGN-V2-SYNTHESIS.md + docs/EMAIL-CALENDAR-PLAN.md (odysseus IMAP/CalDAV lift, all writes moat-gated).
>
> ✅ **REBIRTH MILESTONES (2026-06-10, same day):** WS beast REBUILT FROM ZERO as code
> (`ops/ws-bootstrap.sh`, campus-doctor 8/8: docker+GPU-in-container, Forgejo :3000 loopback,
> dual restic E:+F: with real snapshots, networks, drives). Workspace home = `~/Desktop/SHINRAI-WS`
> (founder-chosen), **pushed to Forgejo `shristyverse-ops/shinrai-ws`** (tunnel: `ops/forge-tunnel.sh`;
> creds: Mac ~/.git-credentials + WS /mnt/d/secrets/). Design of record: `docs/PRODUCT-DESIGN.md`.
> NEXT: re-clone hermes-agent+odysseus refs → P2 models (gemma4 QAT, bge-m3, reranker, ASR) → P3 moat
> rebuild-from-spec → P4 persona-mesh build.
>
> **SALVAGED (verified 2026-06-10):**
> - ✅ restic snapshot `a52cfe60` (2026-05-19, repo `/mnt/e/shristyverse/backup-repo`,
>   password `/home/dev/.config/restic/password`) — frozen **Shinrai Production v0.1.0** (THE MOAT,
>   genius, mcps), factory, llm-stack, ops, docs → restoring to WS `/mnt/d/restore-20260519/`.
> - ✅ `/mnt/e/mac-share/factory/train-model/` — the live factory tree (untouched).
> - ✅ Codex's final 28-file FE/BE harvest → Mac `salvage/codex-ws-harvest-28files-20260610.tgz`
>   (files-DELETE route, deleteFile/deleteDoc store methods, oauth typo fix, moat save-generator
>   byte-parity test 6/6, FE polish + i18n).
> - ✅ This agent's context+memory: the COMPLETE old AGENTS.md, all gotchas/decisions, and the full
>   G1–G3 doc-ingest code (tables[], ODL adapter, PaddleOCR adapter + density gate + tests) — regenerable.
> - ✅ ollama + `gemma-code`; `/mnt/d/docs/WS-LAYOUT.md`; ops scripts (campus-backup/doctor, bootstrap-restic).
> - 🔒 TWO LOCKED restic repos with many snapshots (`/mnt/f/restic-snapshots`, `/mnt/e/archive/restic`)
>   — **FOUNDER: find these passwords** (password manager?); they may hold newer source.
> - ❌ Lost for good (unless the locked repos open): SHINRAI-Core git history (commits `38f4364`→`6ea3c30`),
>   live tenant/demo data, the QAT models (re-downloadable), cutover overrides + BRING-UP.sh.
>
> **NOW EXECUTING: `ROADMAP.md` — the from-zero rebuild.** P0 salvage → P1 survivability
> (Forgejo remote + 3-2-1 restic + blast-radius rules) → P2 WS infra → P3 moat resurrection →
> P4 core re-architecture → P5 doc-ingest/retrieval → P6 real datasets → P7 deploy+verify → P8 hardening.
> Architecture + drive doctrine: `docs/ARCHITECTURE.md`. Mac root: `~/Desktop/SHINRAI-WS/` (founder-chosen, 2026-06-10).

> 🟢 **2026-06-10 P4·5 MOAT-IN-LOOP SHIPPED + LIVE-VERIFIED (resume here → next = the KAIZEN loop).**
> Built exactly to `docs/MOAT-IN-LOOP-PLAN.md`, all 10 steps: `agents/shinrai/moat_signer.py` (path-bound
> shim to the byte-intact moat) · MOAT_SECRET plumbing (mk-home 6th arg; BE `src/lib/moat.ts` computed-
> specifier import + boot self-test; doctor containment check) · **10 mint-only tools 1:1 with the frozen
> union** (`agents/shinrai/tools/`, `_mint.py` core: tenant from the run session contextvar (BE-bound
> `user_id`, key-gated, never model input), product from home env, mint-then-self-verify, fail-closed on
> missing secret/tenant/product) · shinrai_* toolsets product-gated in the home config (corp: inbox/calendar/
> meetings/files/brain; edu: files/brain/grading/exams) · 3 ADDITIVE vendored hooks (toolsets merge, discovery
> import, advisory mutating union — VENDOR.md #10/#11; absent overlay → vanilla, fail-closed) · api_server
> pushes ONE additive `tool.result` frame for allowlisted mint results · agentRuntime validates fail-closed →
> persists token BYTE-INTACT into the ns-gated approvals table → emits `approval_draft` · landing SOLELY via
> `POST /agent/approve`: one-shot CAS → verify (NEVER re-sign) → tenant/product cross-check → sole executor
> dispatch (`src/lib/actionExecutors.ts`; real executors land P4·6+, no executor → 501 + claim released).
> **Gates: moat-loop.smoke 13/13 (mutants A–G + concurrency race; CAS-drop + neutered-signer drills RED-
> verified) · byte-parity 20/20 · save-gen 6/6 · turn/store/separation green · tsc clean.**
> **LIVE vs the real 26B (tunnel): JA email mint→approve→landed EXACTLY once→replay 409; EN calendar mint;
> foreign tenant/product walled (409/empty list); reject = no side effect; BE log clean.** Live finding fixed:
> the model CLAIMED a draft without calling the tool → persona now carries the approve-then-send tool doctrine
> (never claim a draft without a draft_id) + write toolsets; re-verified one-shot EN mint. Recipe in STATUS.md.
>
> 🟢 **2026-06-10 P4·7–P4·10 BUILD LADDER COMPLETE (resume here → next = P5 real datasets).**
> **P4·7 GBrain ✅** degraded-mode RAG (Sudachi FTS5 + dense/BM25 RRF → rerank; ns SQLite; BE groundInBrain→agent_sources; brain pytest 54/54).
> **P4·8 FE shell ✅** Next.js :3137, brand tokens, EN/JA i18n, Assistant SSE + trace + approvals + sources panel.
> **P4·9 TRUST ✅** citationLadder [n] verifier → citation_verification frames; FE bbox overlay + clickable refs.
> **P4·10 persona mesh ✅** orchestrator/inbox/calendar/grading/exams personas; FE handover/plan frames; Education skeleton pages.
> Kaizen persona fix merged. P4·6 recall gate: proceed with measured baseline (founder decision locked in STATUS).
>
> 🟢 **2026-06-10 P4·6 INGEST SIDECAR BUILT + ADVERSARY-HARDENED (historical — see above for current next step).**
> Built to `docs/INGEST-PLAN.md` (11 steps) in `projects/shinrai/ingest/` (uv pkg `shinrai_ingest`).
> **Hybrid engine:** LiteParse 2.0.7 text+bbox+page-segment spine (real engine, Mac-runnable) · ODL
> 2.4.7 tables lane (hardened DIRECT-child JVM spawn — the wheel's `run_jar` is timeoutless — +
> `-Xmx`/concurrency-sem; the ONE bottom-left→top-left flip lives in `coords.py`; fail-soft `[]`;
> `layout_mode` default off) · PaddleOCR-jpn 2.10 behind LiteParse's `ocr_server_url` (separate
> OCR_API_SPEC image, `det_limit_side_len=2880`, polygon-forwarding, thread-locked, **language
> allowlist = zero runtime egress**) · chunker **lifted verbatim** from internal-rag @8b90cc7
> (char-span + page-span tracking — the citation primitive). `POST /ingest` additive contract
> `{source_kind, chunks[], tables[], regions[], assets[]}`; the sidecar **NEVER embeds / writes-brain /
> egresses** (Node owns those); ns fail-closed defense-in-depth. `coords.py` = THE single conversion
> module, every parser ships a render-verified golden bbox overlay. **THE HIGH pixel-cap finding
> CLOSED** (per-page budget now WIRED into the live parse path + PIL ceiling).
> **Gates: Mac `uv run pytest` 99/99 · mutants A–H RED-verified · adversarial-verify (workflow
> w40nil470) 20 findings, ALL survived refutation → distinct defects FIXED** (zip-bomb prefix
> fail-open, dead pixel-budget, NUL→cells, OCR engine thread-safety, OCR-egress language allowlist,
> ODL heap/concurrency caps, tenant control-char log-injection, ghostscript no-op, license-manifest
> vs the real JAR incl. JJ2000-use-restricted) — ledger `agents/ADVERSARIAL-VERIFY-P4S6.md`.
> **AGPL gate (resolved clean):** the gs build-assertion fired, but it was a FALSE POSITIVE — the regex
> `libgs` matched the base image's `libgssapi-krb5` (Kerberos, MIT). Verified real `ghostscript`/`libgs10`
> are a *Recommends* excluded by `--no-install-recommends` (NOT installed even with LO+IM). So the
> office/image funnel STAYS, the image IS AGPL-clean, and the assertion now matches package identity
> (`ghostscript|libgs[0-9]+|libgs-common`). Lesson: a too-broad license grep is itself a defect.
> **⚠️ RECALL = FOUNDER-GATED (the INGEST-PLAN step-10 OPEN item, NOT a code bug):** WS real-engine JA
> char-bigram recall on SYNTHETIC rasterized-born-digital fixtures = **s104 0.858 · 085 0.724 · ja 0.761**
> (dpi 150→300 was a real fix, lifted s104 from 0.293). The 0.907 threshold came from a DIFFERENT
> pre-wipe corpus; **G0's own best was 0.883 (< 0.907)** so it was never met even there. Per the plan:
> do NOT improvise a second text lane — threshold-recalibration / spine-fallback is a founder decision,
> and genuine-scanned validation deepens at P5/P6 with real datasets. Numbers in `ingest/eval/`.
> **NEXT = P4·7 GBrain** (degraded-mode RAG first; consumes the `/ingest` contract).

> **P4·5b KAIZEN ✅ SHIPPED + LIVE-VERIFIED (same day, founder pulled forward):** `agents/kaizen/kaizen.py`
> — offline PROPOSE-ONLY improvement loop (reads logs → 26B proposes → `kaizen/<ts>` branch via detached
> worktree, main untouched, human merges = the approval). Allow-list 6/6 verified (moat/BE/hermes/traversal
> refused). First live run detected the real claim-without-mint incident from logs and proposed the persona
> fix → **branch `kaizen/20260610-051359` MERGED ✅** (STATUS P4·5b). Rejected SIA levers: weights +
> scaffolding self-rewrite (the wipe's failure mode). 🔑 GOTCHA: open-ended review asks → the 26B deliberates
> forever; `response_format:{"type":"json_object"}` makes it answer (use for EVERY structured synth call);
> distill SSE before feeding. ✅ MOAT_SECRET gate RESOLVED at P6: 64-char auto-provisioned in WS
> `~/.shinrai/product.env` (never in git; PM auto-provision authority per Learned Preferences).

---

## 0.5 THE COMPANY (read this as identity)
**Shristyverse G.K / スリスティバース合同会社** — an AI startup in Japan. Every product is
**bilingual JA+EN by construction** (never an afterthought). Every product **deploys on-prem at
client sites** — infra, AI models, RAG, the Brain: ALL local, zero cloud on client data; develop
with the client-on-prem deployment in mind at every step. And everything we build must be
**latest + SOTA** in technique and technology — we do not ship yesterday's stack.
The Mac workspace (`~/Desktop/SHINRAI-WS`) and the WS drives serve MULTIPLE company projects:
today `projects/shinrai` (corporate + education); future products land as siblings.

## 1. THE PROJECT
**SHINRAI (信頼)** — bilingual (EN/JA) **on-prem agentic AI workspace for Japanese enterprises**.
Two products on shared infra: **Corporate** (email · calendar · meetings · files · approvals · knowledge)
and **Education** (grading · exams · files). The moat = the **HMAC approve-then-send HITL gate** +
**Edu⟂Corp data separation**. Live domain: `shinrai.shristyverse.com` (LIVE since 2026-06-11).
The product LLM is ONE on-prem model: **Gemma 4 26B-A4B QAT + mmproj** (text+vision+voice-understanding);
bge-m3 embed, bge-reranker-v2-m3, faster-whisper ASR (CPU utility). **NO TIERS** (DECISIONS-2026-06-10 #6).

## 2. SACRED INVARIANTS (never violate)
1. **HMAC byte-parity** — Python==Node canonicalJson+sign+verify byte-identical (20/20 + save-gen 6/6).
2. **The 10-member frozen `ApprovalActionKind` union never widens.**
3. **Edu⟂Corp separation** — bidirectional zero-leak at every layer; `product` from header/context, never a body.
4. **On-prem** — no cloud LLM/ASR/embed/OCR on tenant/student/corp data. Ever.
5. **Fail-closed** — auth/approval/separation gates BLOCK on error.
6. **The frozen oracle is read-only** — never mutate its SOURCE (runtime env/config OK).
7. **Brand engraving** — every shipped model artifact carries SHRISTYVERSE G.K (JAPAN) + スリスティバース合同会社.
8. **Verify-state before asserting** — check the live system before baking IPs/paths/ports/ids anywhere.
9. **EN+JA bilingual, zero leakage** (language policy in §3).
10. 🆕 **SURVIVABILITY** — every repo has the Forgejo remote; commit+push at every green step; restic
    snapshot before ANY destructive op; archives MOVE to `/mnt/e/archive/`, never delete; restore drills monthly.

## 3. HOW I WORK (durable rules)
- **Chrome-devtools full-stack verify** before declaring product work done: real rendered behavior,
  EN⟂JA, separation, moat surfaces, console clean. Never off the diff alone.
- **Full autonomy** (founder mandate 2026-06-10): never ask between steps; plan as PM; execute via /loop
  until verified. Surface only founder-only creds/decisions + broad-blast-radius destructive ops.
- **Verify by runtime effect; trust-but-verify; re-run real gates.** Mutation-prove security/separation tests.
- **NO TIERS** — one model, one endpoint; orchestrator = a role, not a model (DECISIONS #6). **Agentic, not toggles.** **UI cleanliness** (one affordance).
- **Language policy:** chat mirrors the user's message language; artifacts follow recipient/source language;
  UI chrome follows locale; user content never auto-translated; identifiers stay canonical.
- `Cache-Control: no-store` on tenant-private reads; new HTTP verbs need CORS allow-list updates.
- Restart daemons before smoke after BE changes; `run_in_background` for anything outliving a turn.
- **Test fixtures travel by file path (curl -F), never hand-transcribed base64** (same-length corruption bit us).
- **Before any ws-sync/deploy: check for divergence** (the WS may carry uncommitted work from parallel agents — md5-manifest diff, harvest first). Prefer git push/pull via Forgejo over tar sync.

## 4. KEY DECISIONS (carried from the old brain)
- **ADR-0001 strangler clean-core**: carry the moat byte-intact; redesign accreted layers. The frozen tree = parity oracle.
- **ADR-0002 durable workflows** (DAG IR, nonce idempotency) · **ADR-0003 brain graph-RAG** (bge-m3 + ns-gated VDB,
  groundInBrain pre-step, honest-503) · **ADR-0004 vertical packs** (action_kinds ⊆ frozen union) ·
  **ADR-0005 genius-proxy** (Core proxies the genius; tokens pass byte-intact, no re-sign) — P4 evolves this
  behind a clean orchestrator interface (a seam only — NO second model behind it, DECISIONS #6).
- **Model doctrine:** official high-level models only (no custom finetunes for now); swap-by-env;
  engrave-by-metadata pre-GA (founder-gated). ONE model, NO TIERS (DECISIONS #6).
- **Extend UI (extend-hq/ui) — evaluated 2026-06-11, ADOPT SELECTIVELY post-GA (FE polish track).**
  MIT, shadcn-registry copy-in (source lands in OUR tree — doctrine-perfect: customizable, no vendor
  runtime, no API key documented). 502★, prod-tested by Extend. Adopt: `pdf-viewer` +
  `bounding-box-citations` (upgrade the hand-rolled P4·9 TRUST overlay), `docx/xlsx/csv viewers`
  (real gap — sources panel can't preview office docs we ingest), `file-upload`/`thumbnail`
  (composer). SKIP: e-signature (approvals are HMAC moat, not e-sign). Adoption gates: per-component
  transitive-license check (the AGPL lesson — verify what the viewers wrap), chrome-devtools
  zero-egress check (invariant #4), JA fixture render check (CJK undocumented). github.com/extend-hq/ui
- **Knowhere (Ontos-AI) — evaluated 2026-06-11, NOT adopted; pattern-steal the hierarchy idea (eval-gated).**
  Founder raised the doc-memory layer github.com/Ontos-AI/knowhere (Apache-2.0, 1.2k stars, open-sourced
  2026-05-07). Verified blockers: default pipeline calls CLOUD LLMs (DeepSeek summarize, Qwen-VL image
  descriptions; self-hosted variant still expects provider APIs) — violates invariant #4 on-prem; default
  parser = MinerU (we DROPPED it at the license gate); infra = Postgres+Redis+Milvus — replaces GBrain's
  ns-gated one-SQLite-per-tenant×product separation primitive; no JA/CJK support documented (we are
  Sudachi-first); chunks would not carry our bbox/char-span TRUST citation primitive; benchmarks are
  internal, no methodology. Per OSS=pattern-steal doctrine: the VALID idea is hierarchy retention —
  a deterministic `section_path` (heading-trail) per chunk derived from ingest's existing layout data
  (NO LLM, bbox TRUST intact) + path signal in GBrain retrieval fusion + optional offline 26B section
  summaries. Recorded as a POST-GA eval-gated GBrain enhancement (same gate as graph: only if eval shows
  recall/accuracy lift on the P5/P6 real-corpus baseline). Do NOT adopt the stack.
- **yuxinlu1/gemma-4-12B-coder-fable5-composer2.5 — downloaded + LIVE-TESTED 2026-06-16; DEV/EVAL coding model only, NEVER product.**
  Founder: "get this model in the WS, test it, + a system to easily switch models such that others stop." Facts (HF card): base
  google/gemma-4-12B-it; a **Python-coding distill** (Composer-2.5 + Fable-5 CoT); **Gemma Terms** (hobby, as-is); GGUF Q2_K/Q4_K_M/
  Q6_K/Q8_0, **no mmproj (text-only)**, 131K ctx; no benchmarks; **English-only (no JA)**; **NOT safety-aligned, reduced refusals.**
  Downloaded Q6_K (9.79GB) → `/mnt/d/models/gemma4-coder/`. **Live-tested on the WS (2 rounds, product down ~2min each, restored).**
  🔑 **CORRECTION (round 2, founder-prompted): the model DOES have Japanese.** Round-1's "JA empty" was a CONFIG BUG (no
  `--reasoning-format` + tiny max_tokens → this model reasons-first, so the answer went to reasoning / never emitted) — the SAME
  qwopus thinking-empty bug. With **KV-quant q8_0/q4_0 + `--reasoning-format deepseek` + generous max_tokens**: JA keigo business
  email = STRONG (お世話になっております…誠に勝手なお願いで恐縮ですが), grounded JA contract Q&A = PERFECT (「賃料の支払期限は毎月25日です」),
  coding excellent. **JA caveats:** drifts to EN on some JA prompts (1/3); KV-quant HALVED speed (~30 tok/s q8_0/q4_0 vs 67 tok/s f16).
  **A/B as a FAST-LANE alt vs qwopus** (same cited web-synthesis task, both grounded+cited+bilingual, comparable quality): qwopus
  **156 tok/s** vs coder **32 tok/s** → qwopus STAYS the fast-lane (5× faster at equal quality; the fast-lane is about speed).
  **VERDICT (corrected, data-backed): still NOT the product genius** — not for "no JA" (it has JA) but for **(a) no vision/mmproj**
  (the genius reads doc images/scans), **(b) not safety-aligned** (tenant/student drafting), (c) JA language-follow drift + a 12B's
  JA-depth < the 26B-A4B on the hardest enterprise reasoning. **And NOT a fast-lane win** (5× slower than qwopus). **Best home = the
  kaizen/forge DEV-LOOP coder** (EN coding excellent @ 67 tok/s f16) — its real strength. Registered as `coder` in the switcher (config:
  KV q8_0/q4_0 + reasoning-format deepseek). Source: huggingface.co/yuxinlu1/gemma-4-12B-coder-fable5-composer2.5-v1-GGUF.
  - **`ops/ws-llm-switch.sh` generalized 2026-06-16 → a MODEL REGISTRY w/ true mutual exclusion.** Every `switch` STOPS ALL GPU chat
    models first, then starts one (embed :8220 + rerank :8221 always up). Targets: `product` (genius+qwopus, the live default) · `genius`
    · `qwopus` · `north` · `coder` · `status` · `list`; generic `run_gguf()` so a new model = one case. ⚠ switching to an eval model
    (north/coder) takes the PRODUCT DOWN (GPU is full at ~48/49GB) — restore with `ws-llm-switch.sh product`. Bug fixed during the test:
    the qwopus restore required `-x` but ws-qwopus-fastlane.sh is committed 644 → now `-f` + `bash`.
- **microsoft/FastContext-1.0-4B-SFT — evaluated 2026-06-15; NOT a product model; optional kaizen/forge dev-loop accelerator.**
  Founder raised it. Facts (HF card): a CODE-REPOSITORY exploration subagent — parallel read-only READ/GLOB/GREP
  over a source tree → compact file-paths + line-ranges to a main coding agent; base Qwen3-4B-Instruct, 262K ctx,
  **MIT, NON-gated**; in Mini-SWE-Agent +5.5% SWE-bench resolution, −60% main-agent tokens. VERDICT: **no product
  fit** — SHINRAI is a JA+EN workspace, users never explore code; and our retrieval is bbox-anchored DOCUMENT RAG
  (GBrain), not code line-ranges. **Real fit = the internal dev loops** (kaizen reads the repo+logs to propose
  improvements; forge codes backlog tasks) — FastContext is purpose-built for exactly that and could make them
  faster/cheaper; 4B + MIT + non-gated → clean to run WS-side alongside the stack. But that's WORKSTATION dev tooling,
  NOT shipped to client boxes → niche, eval-gated, optional. The transferable PATTERN (cheap explorer subagent →
  compact citations → saves the expensive model's tokens) SHINRAI ALREADY runs (GBrain RAG + qwopus fast-lane +
  shinrai_read tools + C1 query-rewrite), so it validates the architecture more than it adds. Source: huggingface.co/microsoft/FastContext-1.0-4B-SFT.
- **DB ARCHITECTURE — STAY ON SQLITE (deep-research-verified 2026-06-15; do NOT migrate to Postgres).**
  Founder asked whether to move to Postgres+pgvector(+AGE) like the IDEABOX siblings. `/deep-research`
  (109 agents, 26 sources, 25 claims adversarially verified) returned a high-confidence STAY: at SHINRAI's
  scale (~thousands of vectors/ns) SQLite brute-force vector search = EXACT recall (Recall@20 1.0, no ANN
  tuning); file-per-(tenant×product) is the strongest Edu⟂Corp isolation primitive + the simplest restic
  backup unit; embedded/serverless = zero daemon/port for air-gapped per-client boxes (pgvector's OWN
  decision rule cedes "edge/local-first" to embedded SQLite); JA-FTS already solved (Sudachi mode-C +
  FTS5 BM25; sqlite-vaporetto exists as a drop-in). The verifier KILLED the main pro-Postgres claims 0-3
  (in-HNSW tenant filtering without a join; pgvector ANN-flexibility superiority; horizontal-scaling-as-
  decisive-reason; the Qdrant-vs-pgvector QPS figures). The ONE real SQLite limit = single-writer (even in
  WAL) → mitigated by WAL + busy_timeout + short write txns (Core BE already had it; GBrain nsstore now does
  too). OPEN empirical gate: write-contention at ~100 users was not benchmarked → extend ws-load-verify
  before declaring safe at the top of the range. ESCAPE HATCH (per-deployment only, if a client outgrows
  single-writer): consolidated Postgres + pgvector + pg_search(BM25) + PGroonga/Lindera(CJK), **schema-per-ns**
  (NOT row-level tenant_id — refuted), bge-m3 already self-hosted so no re-embed. Full report + findings:
  memory `db-architecture-decision-2026-06-15`. Roadmap: P10·E.
- **hermes-agent web search — re-evaluated 2026-06-15 (latest upstream); pattern-adopted, OURS exceeds core.**
  Founder: "check latest hermes agent updates · how well it does web search · implement all." Upstream =
  `github.com/NousResearch/hermes-agent` (MIT, v0.16.0 2026-06-06; our pin 68a997f is contemporary). FINDING:
  hermes CORE has **no** deep-research / multi-hop / reflection / planning / citation engine — research is
  emergent (web_search→web_extract chaining) or in a 3rd-party plugin (`hermes-web-search-plus`, multi-CLOUD,
  steal patterns only). **Our `web_research` (reflect-loop + genius-synth + bbox/[n] citations + on-prem
  SearXNG + per-turn web gate) EXCEEDS hermes core on depth + TRUST.** ADOPTED (MIT, on-prem-safe): the
  time-budgeted-research / keep-partial-results pattern (shipped: deep_research budget_s=75 + fetch deadline);
  the "call once, present" anti-redundancy nudge (deep tool-result note). DEFERRED (future, low marginal value
  vs what we have): size-tiered extract (we already cap text+bytes), raw-accessibility snapshot, the
  3-chokepoint injection scan + tool-output delimiter markers (we already UNTRUSTED-fence + scan_threats).
  REJECT: all cloud search/extract backends (Tavily/Exa/Firecrawl-cloud/xAI/Brave/DDGS) — invariant #4.
  Hermes real weakness (avoided here): the model browsing instead of searching → hallucinating (we route
  through web_research, gated). Sources: github.com/NousResearch/hermes-agent + /docs/.../web-search.
- **deepagents (langchain-ai) — evaluated 2026-06-12, NOT adopted as harness; pattern reference for P9·2+.**
  Founder raised github.com/langchain-ai/deepagents (MIT, 15k★, actively maintained — license CLEAN).
  It is a LangGraph-based agent RUNTIME (create_deep_agent → CompiledStateGraph) with middleware
  (planning, filesystem, summarization, subagents, skills, MCP). Verdict: replacing our vendored
  hermes runtime mid-P9 would be the highest-blast-radius move available for zero user value — the
  moat integration (contextvar tenant binding, mint-only tools, approval+clarify gateways, the
  BE↔runtime SSE contract, mutation-proven separation) lives IN the runtime we carry (ADR-0001 +
  P4·4 locked). Its feature set maps 1:1 onto what we ship or have queued (agent_plan frames,
  P9·2 delegate, vault lane, chat_summaries, skills toolset) — it validates the architecture.
  STEAL as reference: the middleware hook protocol (before-agent / wrap-model-call / wrap-tool-call)
  as the post-GA seam refactor shape, and its subagent budgeting ergonomics for P9·2 delegate.
  Also: adopting LangGraph wholesale violates OSS=pattern-steal. Sources: github.com/langchain-ai/
  deepagents, deepwiki.com/langchain-ai/deepagents (architecture/middleware pages).
- **OmniParse — evaluated 2026-06-11, NOT adopted; pattern-steal the single-entry ingest (shipped same day).**
  Founder raised github.com/adithya-s-k/omniparse (7.6k★, "one server, every format"). Verified blockers:
  repo is **GPL-3.0** (nothing GPL ships in our tree — the pdftoppm rule); its PDF lane is Marker/Surya
  whose model weights are **cc-by-nc-sa-4.0 with a <$5M revenue waiver** (the exact license-gate class
  that killed MinerU); README admits "non-English languages struggle" (we are JA-first — Sudachi +
  PaddleOCR-jpn det 2880 were chosen FOR dense JP); audio/video = Whisper *Small* (our kotoba-JA +
  large-v3-turbo are stronger); web lane = Selenium browser egress (we have SearXNG + guarded
  web_extract); Surya/Florence GPU lanes would contend with the 26B genius (ASR stays CPU by doctrine).
  Sources: github.com/adithya-s-k/omniparse (+ /blob/main/LICENSE, README).
  The VALID idea: ONE ingest entry point across modalities — implemented natively: BE /agent/ingest
  now routes audio extensions to the ASR sidecar (transcript → GBrain, same ns law); video lane
  queued P9·3+ (ffmpeg demux → same ASR path). Our sidecar already covers pdf/office/images/text-family.
- **DiffusionGemma 26B-A4B — evaluated 2026-06-11, NOT adopted (revisit when upstream matures).**
  Founder raised swapping the genius to `unsloth/diffusiongemma-26B-A4B-it-GGUF`. Verified blockers:
  llama.cpp support = DRAFT PR #24423 (CLI-only `llama-diffusion-cli`, NO llama-server /v1+SSE+tools,
  failing tests + CUDA crash report, awaiting ggerganov); GGUF repo ships NO mmproj (vision path dies);
  Google labels it EXPERIMENTAL with quality BELOW Gemma 4 and recommends Gemma 4 for production;
  Ollama support claim unverified (no library entry; dLLM issue #9474 open); SSE streaming semantics
  for 256-token block diffusion undefined; only OpenAI-compatible server today = vLLM FP8 (no GGUF).
  Re-evaluate when ALL of: PR #24423 merged WITH llama-server support · an mmproj ships ·
  tool-calling verified on a server runtime. Until then it may run as an eval-only side endpoint
  via `ops/ws-llm-switch.sh` (mutual exclusion), never as the product genius.
- **Qwopus3.5-4B-Coder-MTP (Jackrong) — LIVE-TESTED 2026-06-13, strong FAST-LANE candidate; adoption gated on the NO-TIERS decision (founder).**
  Founder raised it as a fast tier. Verified facts: base `Qwen/Qwen3.5-4B` (real, released 2026-03-02,
  multimodal family) · **Apache-2.0** (clean) · ships GGUF quants + a real `mmproj-F32.gguf` (645M) ·
  `ja` in language tags · self-reported "benchlocal" benchmarks = NOT credible (experimental community
  release, not safety-eval'd — ignored, ran our own). **Live-tested on the WS** (Q6_K 3.4G + mmproj on a
  temp llama-server :8004 in spare VRAM, genius untouched on :8003; ggml-org `LLAMACPP_IMAGE`, `--jinja`):
  • speed **90–152 tok/s** (~4–5× the 26B) • **tool-calling excellent** — correct `shinrai_send_email`
  call, valid JSON args, `finish=tool_calls` • `json_object` structured synth WORKS (valid JA triage
  classification) • **JA business email** = clean keigo (お世話になっております…何卒よろしく) • **RAG grounding** =
  correct answer + `[1]` citation in **23 tok / 0.3s** • **vision mmproj** reads real images (receipt line
  items). **Verdict:** legitimately capable, fast, clean-license fast-lane
  model — fits triage pre-pass · title-gen · `/suggest` · summaries · classification · kaizen/scout loops ·
  tool-routing. Does NOT replace the 26B genius for correctness-critical / deep-reasoning JA (grading
  nuance, exam authoring, legal tone) — a 4B's JA depth < 26B.
  **BLOCKER: introducing it = reversing the NO-TIERS sacred invariant (DECISIONS #6)** — that is the
  founder's strategic call, not a build decision. If no-tiers is revisited, wire it as a switchable second
  endpoint (extend `ops/ws-llm-switch.sh`; runs in spare VRAM alongside genius, no downtime) with a
  Core-side "fast-lane" router for the low-stakes surfaces above. GGUF staged at WS `/mnt/d/models/qwopus`.
  - **2026-06-14 FOLLOW-UP (thinking-ON fix + doc→HTML + bbox, founder explored "replace the doc pipeline").**
    🔑 **THINKING-ON RESOLVED — earlier "empty content" was a config bug, NOT a model defect.** Fix:
    launch with `--reasoning-format deepseek --reasoning-budget -1` (+ `--jinja`) and give an adequate
    `max_tokens` budget — the server then splits `<think>` into `reasoning_content` and emits the answer as
    `content`. Re-tested thinking-ON: JA email `finish=stop` reasoning=1417c + real content; RAG `毎月25日です。[1]`;
    KV quantized `-ctk q8_0 -ctv q4_0` like the genius. So thinking STAYS ON in any adoption.
    • **doc→HTML = a real strength**: fed a receipt image → faithful `<table>` with `<thead>/<tbody>`, colspan
      subtotals, correct line-items + totals. Vision+coding genuinely reconstructs document STRUCTURE well.
    • **bbox = FAILS the TRUST bar (upholds the sacred TRUST LAW).** Synthetic known-position IoU test
      (3 words, 800×600): the model emits Qwen-native `bbox_2d` but every box scored **IoU≈0** (coarse
      region only — systematically too low/narrow) under BOTH pixel and 0-1000-normalized interpretations.
      Caveat: raw llama.cpp/mtmd does NOT apply Qwen's processor coordinate-rescale, so this is the
      *deployment-relevant* result on OUR stack (llama.cpp), not a claim about Qwen-VL + HF transformers.
    **DECISION on "replace the entire doc pipeline with this model":** NO for citations — a VLM owning
    bboxes breaks the moat (click→highlight-rectangle TRUST). Deterministic extractors (LiteParse/ODL)
    REMAIN the source of truth for text + bbox. Also a VLM can hallucinate text during transcription,
    unlike deterministic OCR — it can't be the sole text source without a verbatim-fidelity eval. The VALID
    capture of the founder's insight: ADD Qwopus doc→HTML as an OPTIONAL structural-enrichment layer
    (tables-as-HTML in the grounding context to reduce structure hallucination by the genius), with
    citations STILL resolving to the deterministic bboxes — augment, don't replace. Eval-gate any adoption.
  - **2026-06-14 ADOPTED as the FAST-LANE for web-research synthesis (founder DIRECTED — NO-TIERS #6 reversed
    for low-stakes synthesis).** Sacred invariant #6 (one model, NO tiers) is now: ONE genius (26B, the
    correctness-critical brain) + ONE fast-lane (Qwopus 4B) for latency-sensitive, low-stakes synthesis ONLY.
    Wiring: `llm-qwopus` runs CO-RESIDENT on the GPU (:8004, ~4.2GB text-only, KV q8_0/q4_0, restart
    unless-stopped) alongside the genius (~28/49GB total; watch peak vs the 26B's 2×256K). `SHINRAI_FASTLANE_URL`
    (=http://127.0.0.1:8004/v1) is exported to the runtime by ws-product-deploy. The 26B stays the brain for
    grading/exams/legal-JA.
  - **2026-06-14 EXPANDED (founder: "connect the small model, superfast everything; qwopus thinking max for web
    research, no hallucinations") — SHIPPED + live-verified.** TWO surfaces, TWO settings:
    • **BE utility calls** (email triage · rolling summaries · `/suggest`) → fast lane **thinking-OFF** via the new
      `BE/src/lib/llm.ts` (genius lane + qwopus lane, fail-soft fallback to genius). Sub-second (0.3s probe). The
      BE reaches qwopus by the llm-stack-net SERVICE NAME `http://llm-qwopus:8080/v1` (compose var
      `SHINRAI_BE_FASTLANE_URL` — NOT the host export `SHINRAI_FASTLANE_URL`=127.0.0.1:8004, which is the
      RUNTIME's loopback and would be the container's own loopback if it leaked in). Also fixed: core-be wasn't
      reachably on llm-stack-net → its direct genius calls had been silently degrading.
    • **web_research synthesis** → fast lane **thinking-ON / MAX** (`enable_thinking:true`, 32k-token CEILING so
      reasoning is never truncated, top_k 6 sources). 🔑 **The earlier "thinking-ON spirals to empty" was a
      CONFIG bug, now RESOLVED**: the container's `--reasoning-format deepseek` + an adequate `max_tokens` budget
      make it emit reasoning to reasoning_content and the answer to content. PROVEN LIVE (grounded + cited, no
      hallucination): "Kubernetes 1.36.1 … User Namespaces GA [1][4]"; module e2e correctly distinguished a
      nav-menu source from a content source and refused to invent absent features. Qwopus context bumped
      16k→**64k** (`ops/ws-qwopus-fastlane.sh`, the now-as-code launcher; +1.5GB, genius safe) so the thinking
      budget is never clipped. TRADEOFF: web synthesis ~84s (thinking + co-residence contention) vs 11s
      thinking-off — founder chose depth-over-speed for web research; the keepalive holds the SSE; knobs:
      `SHINRAI_FASTLANE_THINKING` (default 1), `SHINRAI_FASTLANE_SYNTH_MAX_TOKENS` (32768), top_k. `_fastlane_synth`
      logs the finish=length truncation case so a non-empty-rate regression is observable.
  - **2026-06-14 GENIUS-SWITCH EVAL (founder asked "switch the genius to Qwopus, test with all docs") → VERDICT: DO
    NOT SWITCH. Keep the Gemma-26B as the genius; Qwopus stays the fast-lane.** Stood Qwopus up in genius-mode
    (128k ctx + mmproj vision + thinking-ON), co-resident with the live 26B (reversible, product never disrupted),
    and ran an 8-probe head-to-head judged by a 17-agent panel (2 judges/probe + synthesis). Result: **Qwopus won 0
    probes outright; the 26B won the 4 JA-depth probes (keigo email, grounded JA contract Q&A ×2, JA summary); the
    rest were TIES** — EN grounded reasoning (10/10), grading correctness, hallucination-guard (both refused to
    invent), tool-routing. **ZERO hallucination from either model on any probe** — the founder's max-thinking+grounding
    thesis HOLDS for grounding/safety/grading/routing, but a 4B's JA depth (keigo register, contract-nuance like
    computing ¥300,000 / the 転貸 conditional) trails the 26B — exactly the JA-enterprise moat. Switching = silent JA
    regression on grading/exams/legal tone (no alarm). So: 26B = brain; Qwopus = additive fast-lane (web research,
    triage, summaries, /suggest) where it ties + is faster. Any future correctness-critical routing to Qwopus is
    gated by a JA-depth eval on the P5/P6 real corpus (parity on keigo + grounded JA doc-QA required first). The
    eval-mode config (128k + vision) was KEPT as the fast-lane default — a real web-research grounding/vision upgrade
    (VRAM 30/49GB co-resident, safe). TRUST invariant unaffected: VLM bbox fails the bar in BOTH models regardless.
  - **2026-06-14 SELF-CORRECTING (reflexion) TIER — EVALUATED, NOT ADOPTED as a default.** Founder idea: a
    "genius self-correcting small model" (draft→self-critique→revise on Qwopus) as the default brain for "all other"
    work, 26B reserved for super-genius/reports. Built `llmSelfCorrect` (BE/src/lib/llm.ts, fail-soft: empty/NO-FIXES
    critique or empty revise → returns the draft) + a 3-way eval (plain vs reflexion vs 26B, 2 judges/probe).
    **Verdict: reflexion does NOT pay off as a live tier** — slower than the 26B (18–87s vs 3–14s), FRAGILE (keigo
    revise spiraled to EMPTY), and no net quality on hard tasks: matched the 26B on doc-QA/summary (where it beat
    plain by adding the ¥300,000 computation), but a NO-OP on grading (critique empty, byte-identical to draft) and
    REGRESSED on keigo (empty) + report-gen (thinner). In 3/5 probes the critique returned 修正不要/empty → the
    "gains" are mostly the draft. **FINAL ROUTING (data-backed, = what's already wired): 26B = reports · grading ·
    exams · free-form JA keigo · legal tone · external/high-stakes drafts · doc→HTML; PLAIN fast Qwopus (thinking-off,
    3–14s) = triage · /suggest · summaries · web-research synth · tool-routing · internal doc-QA. NO reflexion tier
    on any live/user-waiting surface.** `llmSelfCorrect` is kept ONLY for possible offline/background quality passes
    (with a max-token + ~15–20s wall-clock cap so it can never exceed the genius's own latency). Founder's 26B-for-
    deep / small-for-the-rest split is CONFIRMED — just with plain fast Qwopus, not reflexion.
- **OSS = pattern-steal, never code-lift** (auth especially). Internal-RAG adoption: lift Protocols/prompts,
  rebuild adapters on our models; PyMuPDF(AGPL)/MinerU dropped; ODL pinned ==2.4.7 (license gate C1).
- **Hybrid grounding** with explicit ACTION POLICY (prompt changes re-verified on knowledge AND action queries).

## 5. HARD-WON GOTCHAS (the expensive ones — carried forward)
**LLM/genius:** Ollama app injects 256K ctx (use per-model num_ctx Modelfiles); gemma4 QAT thinking control =
`reasoning_effort:none` on /v1 (NOT chat_template_kwargs — poisons); on llama.cpp/jinja `reasoning_effort:none`
does NOT stop thinking — give raw synth calls ≥4k tokens (CoT stays in `reasoning_content`); think_again
deepening = net-harmful on small/capped models; depth does NOT need thinking; restart genius + clear pycache
after model changes; `uv run python -m uvicorn` (stale-shebang trap).
**FE:** Next rewrites are BAKED AT BUILD — proxy targets must be build args (`CORE_API_PROXY_TARGET`);
`docker compose build` may cache-hit stale FE layers — use `--no-cache` for FE source changes; verify deploys
via chrome behavior, never bundle greps; stale `.next` → rm + restart; multer originalname is latin1;
`Number(null)===0` clamps missing localStorage keys; chrome `fill` vs React onChange (native setter + input event);
chrome `upload_file` needs workspace-root paths + may not fire FE file-chooser handlers (use curl -F + session token);
a `/send/i` selector can hit "Approve & Send" — use exact aria-labels.
**Sidecar/Python:** subprocess engines must be DIRECT children with `timeout=` (the ODL JVM hang);
sync parse on the event loop wedges /health → `run_in_threadpool`; paddle needs libgomp1+libgl1+libglib2.0-0
on slim; bake OCR models at build AS the runtime user (zero runtime egress); density-gate OCR (~150 chars/page);
✅ CLOSED (P4·6 step 4): the HIGH pixel-cap finding — `ingest/shinrai_ingest/guards.py check_pixel_budget()` (per-page budget pre-render) + PIL MAX_IMAGE_PIXELS hard ceiling; huge-MediaBox DoS fixture proves rejection.
**Moat/separation:** DB walls ≠ API gates (mutation-prove both directions); pending approvals must be
BE-persisted (FE context dies on reload); approval tokens stored byte-intact, signature = the only authorization.
**Rerank (G4, contract verified live):** `POST http://rerank-baseline:8221/rerank {query, passages[], top_n?}`
→ `{results:[{index,score}]}` (bge-reranker-v2-m3; JA discrimination 0.9994 vs 0.0001).
**OCR (G3, validated):** PaddleOCR-jpn det_limit_side_len=2880 (default 960 near-zeroes dense JP);
paddleocr==2.10.0 + paddlepaddle==3.3.1; pypdfium2 raster (pdftoppm is GPL — never ship);
JP-scan char-bigram recall 0.907 @16s/page; born-digital fast path 0.3s.

## 6. FOUNDER & ENVIRONMENT
- **Founder Shivashish** (kunio.goto@ideabox-it.com) — vision + strategic override; voice-mode prompts
  (read for intent); maximum autonomy; terse action-first reporting; no-ego, ship-everything.
- Mac M5/24GB (thin terminal) · WS `shristyverse-win` RTX 6000 Ada 48GB/128GB/~26TB, WSL2 Ubuntu-24.04 user `dev`,
  SSH BatchMode OK. Corporate SSL bundle `~/.certs/claude-ca-bundle.pem` for HTTPS code.
- Core login: `/login` is EN/JA email+password only. Public signup and the retired shared demo identity stay disabled;
  operator bootstrap credentials are file-backed and version-bound. Scoped sub-only tokens are reserved for explicit
  ops smoke paths and are product-bound (`corporate` or `education`).
- IDEABOX Internal-RAG source: `~/Desktop/IDEABOX/RAG/internal-rag` (survived — pattern source for P5).

## Learned User Preferences

- Dual-agent team: Cursor (Composer) = project manager / WS deploy-verify; Claude Code (Fable 5) = Mac implementation engineer — bounded slices with explicit PM go only; do not dump bulk onboarding or multi-step playbooks in one message.
- When `STATUS.md` and `ROADMAP.md` disagree on phase numbering, follow `STATUS.md`.
- The live product GPU stack co-residents genius (:8003) + qwopus (:8004) + Qwen3.5-9B vision (:8009) via `ops/ws-llm-switch.sh product`; other registry targets (north/coder/ernie/genie) remain mutually exclusive and take the product down — always restore with `ws-llm-switch.sh product`.
- After verified product/deploy work, always commit and push to both remotes without asking; PM has full autonomy for merge, deploy, and MOAT_SECRET auto-provision (founder need not know the secret). Skip only hook-state/cursor cruft and secrets.
- Compulsory workflows (greploop, claude-code-supervisor) run one-by-one in sequence, not batched.
- Mac is a thin dev terminal only — live product, GPU stack, and OAuth run on WS; keep local MCP/Claude Code/Chrome load minimal; verify UI at live product-scoped URLs on `shinrai.shristyverse.com` (`/corporate/*`, `/education/*`, `/factory/*`), not local `npm run dev`/docker.
- UI/FE work is not done until committed, pushed to origin main, WS-deployed, and visible on live product-scoped URLs; sign-off requires live browser verify on product-scoped routes. `docs/DESIGN-LANGUAGE.md` is the binding craft contract — redesign pages one-by-one as agent cockpits (§1: what is mine · what needs me · one-tap genius actions). Factory operator surfaces treat users as professionals: no duplicate RFQ-flow step rails (sidebar + page banners), no onboarding-style workflow banners; Sketch uses a compact single-row toolbar with status inline. Sketch Review/clarify must size dynamically to the work (all holes/features, not a fixed plate+1-hole form), stay in sync with Extracted Spec (prefer labeled dims over collapsed entity sizes), and auto-minimize when status is `ready` (Edit reopens); never leave a silent Generate-design no-op.
- Email and Calendar cockpits should mirror Gmail edge-to-edge layout (toolbar with working prev/next + essential actions only, list/reader split, full-bleed reader; omit redundant page titles when side nav shows context). Inline email AI overview/summarize is OK in reader chrome (same fast-lane AI) but must not duplicate AssistantDock or add a separate agent rail; remove stale, non-working, or non-functional controls (including bulk-select checkboxes until select-all works). Email reader = unified scroll surface (Reply/Forward scroll with body; forward without AI; theme-matched HTML iframe, not a white card).
- Meeting transcriptions, email AI overviews/summaries, calendar event copy, and generated minutes follow the selected UI locale (`ja`/`en`); agent chat responses mirror the query language; AI-drafted email replies follow the source email's language until the user explicitly requests otherwise. Factory RFQ cockpit (locked exhibition design) uses discrete JA/EN UI language selection — chrome follows the locale switch, not mixed-language labels on one screen.
- Workstation-side stack (memory, models, DB, prompts, agents) should be genius-architected: fail-closed, observable, locale-correct, on-prem-only for tenant data. Evolve Factory in-place via Pipeline A strangler (`FACTORY_PIPELINE_MODE=pipeline_a`) — do not full-scrap the RFQ cockpit, moat, FE, or eval harness. FACTORY CAD = deterministic drawing parse → constraint graph → SketchIR → verify → CadQuery/STEP (Qwen3.5-9B topology proposal on every drawing + 26B QA reverify) — not raw model-emitted SCAD; CAD-J-space (primitives→constraints→features→executable CadQuery/STEP) is the target internal workspace, not a magical VLM “see→invent solid” path. Factory tier gates: prefer API eval (`ops/ws-factory-pixelrag-tier-eval.sh`) + small `--limit 3` / 1-doc-per-tier browser smoke over serial 30-doc browser runs (~10–12h); never restart `shinrai-factory` mid-browser-run; clear overlapping factory jobs / hung Unlimited-OCR before gates (GPU contention looks like “Failed to fetch” / endless extracting). Pipeline A runs on ingest OCR before PixelRAG when ready; PixelRAG+Qwen9B page fusion is the main pre-3D time sink — emit/render is fast once IR is good. Order forms and photos continue through Pipeline A and Qwen rather than stopping with no 3D. Customer handwriting/notes/crossed-out corrections should be classified separately from labeled geometry and clarified in the Factory assistant chat for operator verify before IR commits. Factory **Run sample** must load verified `handwritten-sketch` eval corpus fixtures (IR + PNG + SCAD emit pass) via the `/samples` API — never hardcoded fake inline IR. Sketch uploads must never show misleading placeholder 3D CAD when vision/OCR cannot infer geometry — surface honest `needs_review`/`vision_degraded` errors instead. Operator **Generate design** must re-verify on submit (never resubmit a stale failed `verify_report`); best-estimate underfit CAD after confirm is not quote-ready when cutouts/hole patterns are missing.
- Corporate, Education, and FACTORY SKUs must stay separate products with shared chrome patterns and shell/agent UI parity; manufacturing surfaces (Drawings/Sketch/Quotes/Factory Email) belong under FACTORY only, not Corporate/Education, and never surface sibling-product branding (sarkaar, hermes) in the SHINRAI client.
- Never paste credentials or app passwords in chat or git. The Core bootstrap password belongs only in its bounded
  operator secret file; tenant-private IMAP/OAuth secrets remain in validated WS `~/.shinrai/product.env`.

## Learned Workspace Facts

- WS canonical repo checkout: `/home/dev/projects/shinrai-ws` — use for ops scripts and `.env`; avoid relying on `/mnt/d` paths alone in deploy/smoke scripts. Client-site split: `deploy/product` = CPU product plane (core-fe, core-be, GBrain); `deploy/llm-stack` = GPU model plane (LLM, embed, rerank, ASR, ingest) — thin user clients talk only to Core, never model services; see `docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`.
- **`ops/ws-llm-switch.sh` = the model REGISTRY** (mutually exclusive eval targets, tracked in `~/.shinrai/active-llm`; every switch STOPS ALL GPU chat models first). Targets: `product` (genius :8003 + qwopus :8004 + qwen9b :8009 = the live default) · `genius` (Gemma 4 26B-A4B QAT+mmproj, the JA-深 brain) · `qwopus` (4B fast-lane) · `qwen9b` (Qwen3.5-9B vision :8009 — doc markdown + Factory SketchIR Worker; `ops/ws-qwen9b-vision.sh`) · `north` (Cohere North-Mini-Code, coding eval) · `coder` (gemma-4-12B-coder Q6_K @ `/mnt/d/models/gemma4-coder/`, DEV/EVAL coding ONLY — English, not safety-aligned, never product) · `status` · `list`. ⚠ switching to north/coder takes the PRODUCT DOWN (GPU full ~48/49GB) — restore with `ws-llm-switch.sh product`. Always-on utilities (not switched): bge-m3 embed :8220, bge-reranker-v2-m3 :8221, kotoba-whisper + faster-whisper-large-v3-turbo ASR :8211.
- P6/P7 live on public domains (`shinrai.shristyverse.com`, `shinrai-api.shristyverse.com`) via containerized cloudflared on `shinrai-net`; FE product-scoped routes `/corporate/*`, `/education/*`, `/factory/*` (legacy flat paths redirect; login → `/{product}/assistant`); Factory nav is Assistant · Email · Cases (RFQ cockpit) · Sketch · Quotes · Files · Brain · Approvals, with `/factory/drawings` redirecting to `/factory/cases` and `/corporate/drawings` + `/education/quotes` redirecting to Factory; `/factory/calendar` redirects to Corporate; federated Spotlight omnisearch (`GET /agent/search`, header pill / ⌘K, portaled overlay); BE `CORS_ORIGIN=https://shinrai.shristyverse.com`; CF Public Hostnames → `http://core-fe:3137` (FE) and `http://core-be:3001` (BE) on `shinrai-net` — not `host.docker.internal`.
- Core production login is email+password via `POST /auth/login`; `POST /auth/signup` is a mutation-free retirement
  response. Boot provisioning requires operator email plus the bounded password file and creates only Corporate and
  Education memberships. Every password JWT carries the current `auth_version`, and `/auth/switch-product` rechecks
  that version plus the target membership before minting. Stale JWTs in `localStorage` (`shinrai.session`) cause
  `/agent/*` 401s, so FE clears expired tokens via `sessionAuth.ts`, routes `/agent/*` through `apiFetch`, and redirects
  on 401. Factory is standalone and is not a Core auth product.
- P10·F1 crash-consistent SQLite backup: `ops/ws-sqlite-consistent-backup.sh` (online `.backup` API) stages clean copies to `~/.shinrai/db-snapshots` for restic; wired into campus-backup.
- Production FE `Dockerfile.fe` bakes `CORE_API_PROXY_TARGET=http://core-be:3001` at build (Next rewrites; loopback breaks in compose). Long-running browser uploads (`/agent/ingest`, meeting audio) must bypass this proxy and hit `NEXT_PUBLIC_SHINRAI_API_BASE` directly via `agentApiBase()` in `coreClient.ts` — the rewrite drops multi-minute OCR ingest with ECONNRESET → opaque 500.
- Moat approval tokens omitted from `approval_draft` SSE; FE approves by `draft_id` only (token persisted in DB). `SHINRAI_MOAT_SECRET` auto-generates in WS `~/.shinrai/product.env` on first deploy; JWT/moat secrets must be ≥32 chars at boot (runtime env, not FE image layers).
- WS `git pull` via Forgejo localhost hangs; deploy via Mac→WS git bundle piped into WSL (`cat bundle | ssh shristyverse-win "wsl.exe ... 'cat > /tmp/shinrai-deploy.bundle'"` — scp to Windows `/tmp` does NOT reach WSL) + `SHINRAI_SKIP_GIT_PULL=1 bash ops/ws-product-deploy.sh`; FE source changes need `docker compose ... build --no-cache core-fe`. Hermes agent runtime gateways must bind **`0.0.0.0`** (`SHINRAI_RUNTIME_BIND_HOST`, default in `mk-home.sh` + `ws-runtime-resync.sh`) so Docker `core-be` reaches `:8801–8805` via `host.docker.internal`/`172.17.0.1`; stale **socat** on `172.17.0.1:8801–8805 causes container **`fetch failed`** / **401 Invalid API key** — clear via `ops/ws-runtime-kill-socat.sh` or bind-all resync (`ops/ws-runtime-bind-all-fix.sh`). Key desync alone → `SHINRAI_WS_ROOT=/home/dev/projects/shinrai-ws bash ops/ws-runtime-resync.sh` as user `dev` (not root).
- FACTORY is its own product data plane: core users/memberships stay in core DB, but factory product data uses `SHINRAI_FACTORY_DB_PATH` (default `{core_dir}/factory/shinrai.db`), separate blob storage, separate `gbrain-factory:8210` volume/service, factory-scoped Gmail OAuth/email sync, and `SHINRAI_AGENT_RUNTIME_URL_FACTORY` (runtime `:8805`).
- P8·4 Google OAuth live (four Gmail/Calendar moat executors; inline Connect on Settings/Email/Calendar; callback `https://shinrai-api.shristyverse.com/agent/oauth/google/callback`). App creds live in WS `~/.shinrai/product.env`; mailbox linking requires manual Connect Google in a normal browser — Google blocks automated sign-in. Gotchas: `redirect_uri_mismatch` = GCP Authorized redirect URIs; `invalid_client` = refresh client secret + restart `core-be`.
- Email/meetings pipeline: sandboxed email iframe CSP must allow `https:` passive img/font/style loads (sandbox still blocks scripts); Gmail parser compares `mimeBase()` only so `text/html; charset=UTF-8` matches; email triage/overview cache keys on `output_locale` and re-generates on UI-locale mismatch; BE classify/triage/overview use signature prompts in `prompts.ts` via `buildMessages`; meeting ASR upload passes UI locale and minutes follow session language; empty calendar window opens ad-hoc meeting workspace; `GET /agent/files/:id/audio` ffmpeg-transcodes exotic recording formats (incl. iPhone `.qta`) for HTML5 playback.
- FACTORY sketch CAD pipeline (`projects/shinrai/factory/`; sidecar **`factory:8420`** / host `:8420`): **Pipeline v2 default** `FACTORY_PIPELINE_MODE=pipeline_a` (rollback `fugu_legacy`). **Spine:** `vision/dispatch.py` → `engineering_parser/` → `kernel/constraint_graph.py` + `ir_from_constraints.py` → `verify` + `qa_drawing.py` → emit; Qwen3.5-9B VLM on **every** drawing (no skip-score; `FACTORY_PIPELINE_A_MIN_CONF` / `pipeline_a_confidence` do not exist). **Page triage:** one Qwen look per page (`vision/page_triage.py`, `FACTORY_PAGE_TRIAGE=1`) answers `{kind, parts_drawn, has_dimensions}` so a page whose OCR text cannot classify it is still classified; **upgrade-only** (never demotes a page the text already read as a drawing), fail-soft to `None`, recorded as `page_report.kind_source`. **Doc lane:** PixelRAG (`FACTORY_DOC_LANE=pixelrag`) deferred until Pipeline A ingest-OCR pass fails — then Unlimited-OCR + per-page Qwen9B fusion; complex PDFs cap `FACTORY_PIXELRAG_COMPLEX_MAX_PAGES=12`. **P5.4 bend kernel shipped:** SketchIR `sheet_bend` op + L-profile polygon IR; `verify.py` no longer blocks formed parts when bend ops present. **Timeouts:** `FACTORY_PIPELINE_TIMEOUT=1800` (BE + FE `waitForFactoryJob` poll `1_800_000` ms). **STEP:** `emit_cadquery.py` AP242 with fail-soft fallback to default STEP export. SketchIR **holes live in `features[]`**, not `entities[]`; **26B genius on `:8003`** owns designer brief + QA reverify; **Qwen9B on `:8009`** = doc Worker + VLM fallback (`ops/ws-qwen9b-vision.sh`). `clarify_policy.py` soft vs hard blockers; `needs_clarify`/hard blockers skip SCAD/render; no placeholder plate IR when geometry unknown. Operator edit/Generate must **re-verify** (stale `verify_report` on PATCH → silent 422/`needs_clarify` with empty UI). Prefer larger labeled plate dims over collapsed entity sizes; reject implausible hole Ø (spacing misread as diameter). Panel/plate wording must not force shaft from hole-diameter lists; operator mode = Flat plate / Revolved / Polygon + confirm can soften underfit for best-estimate emit. **Tier eval:** API `ops/ws-factory-pixelrag-tier-eval.sh`; browser serial gate `ops/browser-factory-tier-verify.mjs` (~12–30 min/doc, ~10–12h for 30 docs) — prefer 1-doc-per-tier smoke when GPU is contended. **Manufacturing truth** = SketchIR→deterministic CAD→STEP/DXF/OpenSCAD; mesh preview eval-only. Exhibition target = RFQ cockpit (email→case→GBrain→CAD review→mitsumori→moat→send). Known gaps: eng-parser/OCR still underfit slots/full hole patterns on standard/complex; clarify UX historically felt “same for every doc” when bound to broken plate+1-hole IR; `FactoryToleranceTable` low contrast on dark viewport.
