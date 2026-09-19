# The STL gate on the box — 0/5, and the one correct read is blocked by a guess

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Corpus: the five customer pairs, restored to `cad_drawings/stl/stl/`
Truth reads back exactly as `CAD-ARCHITECTURE-PLAN-2026-09-05.md` §1.1, so it is the same
corpus as the 2026-09-04 re-score.

> **Superseded 2026-09-14.** Qwen runs on every drawing. The confidence skip this report
> measured no longer exists, and the skip-score it recorded (`combined_conf`,
> `pipeline_a_confidence`, `FACTORY_PIPELINE_A_MIN_CONF`) is gone too. Live map:
> [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).

---

## 0. BLUF

`eval/run_stl_gate.py` on the box, VLM live: **0/5, every one `NO-CAD`** — no solid emitted,
so nothing to score. That is not five reading failures. On **`complex_drawing_1` the plate is
read exactly right — 495 × 660 × 6 against a truth of 495 × 660 × 6** — and it is refused
because **none of its holes were placed**: the IR carries `features = 0`, and the truth's
holes remove 16,726 mm³ from the solid. The pipeline is declining to emit a hole-less plate
for a drawing that dimensions nine holes. **That refusal is correct.**

> **Correction (same day).** This document first attributed the block to an `extent_guess`
> pair (2162.5 × 2370) that the resolver had already discarded by rank. That was wrong, and
> §3 now shows the tolerance rows that settle it: `plate.w` and `plate.h` both match, so the
> guess rows are excluded by `verify`'s existing `conflicting_ids` logic exactly as designed
> and never reach the hard check. **There is no mismatch-vs-rank bug.** The nine failing rows
> are the hole-position dimensions, `unresolved` because there is no hole to resolve them
> against.

---

## 1. The run

| | |
|---|---|
| VLM down (free) | 5/5 `NO-CAD`, 68 s total, every one `vision_degraded` |
| VLM live (GPU) | 5/5 `NO-CAD`, 93 s total, allocation released on exit |

The VLM changes the clarify codes on 3 of 5, so it is being reached; it does not produce a
solid on any. GPU quota was down to **0.1 h** — the run was scripted to release the
allocation on exit even if the connection dropped.

**Configuration caveat:** this ran without the ingest, render, compile and mesh sidecars —
the API was brought up ad hoc for Phase 0. Those are downstream of the blocker below (every
job stopped at `needs_clarify`, before emit), so they do not explain the result, but this is
not the full production stack and should not be quoted as the production gate.

## 2. What each job actually produced

| pair | plate read | truth | clarify |
|---|---|---|---|
| complex_1 | **495.0 × 660.0** | **495 × 660 × 6** | `hole_position`, `dimension_mismatch` |
| easy_1 | 282 × 230 | 186 × 80 × 8 | `vision_degraded`, `dimension_mismatch` |
| normal_1 | *(no rect)* | 1150 × 600 × 191 | `material`, `dimension_mismatch` |
| normal_2 | 110 × 110 | 220 × 762 × 19 | `hole_position`, `dimension_mismatch` |
| complex_2 | *(no entities)* | 600 × 480 × 15 | `multi_part_drawing`, `no_entities` |

`dimension_mismatch` on four of five.

## 3. The blocker, exactly

`build_tolerance_report` on `complex_drawing_1`'s stored IR — the fifteen rows that decide it:

```
ok=True   w              plate.w   delta=0.0     match      <- correct, and it matches
ok=True   h              plate.h   delta=0.0     match      <- correct, and it matches
ok=True   t              plate.t   delta=0.0     match      <- correct, and it matches
ok=False  d1..d9         h1..h9    delta=None    unresolved <- NINE hole positions, no holes
ok=False  ocr_w          plate.w   delta=1667.5  mismatch   <- extent_guess, EXCLUDED below
ok=False  ocr_h          plate.h   delta=1710.0  mismatch   <- extent_guess, EXCLUDED below
ok=True   extrude_height plate     delta=0.0     extrude
```

The two `extent_guess` rows come from `merge.py`, which emits the two largest linear numbers
on the sheet as plate extents (here 2162.5 × 2370). They do **not** block: their targets
`plate.w` / `plate.h` are in `matched_targets`, so `verify`'s `conflicting_ids` set excludes
them before the hard check — the mechanism works, and the 991 × 911 lesson its comment
records is already learned.

What blocks is **`d1`–`d9`: nine hole-position dimensions whose targets `h1`–`h9` do not
exist**, because the IR has `entities = [rect]`, **`features = 0`** and a single `extrude
add`. `build_tolerance_report` marks them `unresolved`, `_hard_dim_row` treats an unresolved
row as hard, and nine of them raise `dimension_mismatch` ⇒ no emit ⇒ `NO-CAD`.

**The model read the plate and placed none of its holes.** A 495 × 660 × 6 plate with no
holes is 1,960,200 mm³; the customer's part is 1,943,474 mm³. Emitting it would have been a
wrong solid that passed a bbox check and failed on volume — so the refusal is the fail-closed
design working, not a defect.

## 4. What this changes

* **The 0/5 is not 0/5 readings.** One drawing has its extent read exactly, in all three
  dimensions. What it lacks is features: nine holes are dimensioned and none is modelled.
  That is a much better position than "cannot read the drawing", and it is only visible
  because the ground truth arrived.
* **It may also be a regression.** On 2026-09-04 `complex_1` *emitted* 495 × 660 × 6. It now
  clarifies instead. If this week's stricter gates converted a correct emit into a refusal,
  that is worth confirming — the refusal is safer, but it is not progress.

## 5. What to do next — and what NOT to do

**Do not "fix" the mismatch gate.** It is doing its job: it stopped a hole-less plate from
being emitted for a part that has holes, which is precisely the false-ready this project
gates against. Loosening it would buy a PASS on bbox and a failure on volume.

The real question is upstream: **why did nine VLM hole positions produce zero features?**
`complex_1` is the drawing whose 152-hole runaway the feature cap was built for; it now
places none. Both extremes are the same gap — nothing binds a hole position to a hole. The
metadata carries no `feature_cap` record on this job, so the holes were not capped away;
they were never created.

That is the next measurement, and it is CPU-only: replay this IR through the normaliser and
the hole lanes and find where nine positions become zero features. Only after that is it
worth spending GPU on another gate run.

---

## 6. Answered: nine hole positions became zero features because there were never any

The raw VLM response for `complex_drawing_1` is archived at
`phase0-2026-09-05/complex1-vlm-response.json`. In full, the model returned:

* `entities`: one `rect`, 495 × 660 — **exactly right**
* `dimensions`: the three plate dims, then `d1`..`d9` targeting **`h1`..`h9`**
* **no `features` key at all**
* its own `clarify`: `hole_position — "Hole positions estimated — review."`

So it was never 9 → 0. **The model dimensioned nine holes it never created**, referencing
targets absent from its own output — and the attempt recorded `grammar = json_schema` with
`schema_violations = []`.

### 6.1 Why the grammar passed it

A JSON Schema constrains *shape*. "This string must equal an `id` defined elsewhere in the
same document" is a **cross-field** constraint, which no JSON Schema can express — so a
response can be perfectly conformant and still refer to nothing. The bounded arrays that
fixed the 152-hole runaway cannot catch the opposite failure.

### 6.2 What shipped

**`sketchir_grammar.dangling_targets(doc)`** — a referential-integrity check beside
`violations()`, deliberately separate because the two answer different questions. Every
qwen9b attempt now records it, with or without a grammar, since it is a property of the
answer rather than of the serving build. A test pins the case that proves they are
independent: **zero schema violations, nine dangling references.**

**`verify._dimensioned_but_unmodelled(ir)`** — dimensions whose target names no entity or
feature now count toward `expected_features`, beside the OCR callout counter and the CV
circle counter. It is the same evidence from a third source: the reader's own dimensions.

On the real IR the refusal now reads **`feature_count_underfit`** — *"Drawing calls out ~9
holes/features but only 0 were modeled"* — instead of only `dimension_mismatch`, *"9
dimension(s) do not match resolved geometry."*

**Behaviour is unchanged and deliberately so.** Both codes are hard, so the job still
refuses, exactly as it should: a hole-less 495 × 660 × 6 plate is 1,960,200 mm³ against the
customer's 1,943,474. What changes is that the operator is told the true reason, and
"N features seen, M modelled" becomes a number the corpus can be measured on.

**Gates:** kernel **620 passed / 1 pre-existing failure** (+3 tests); grammar suite 29 passed
(+4). A mutation guard pins that a correct flat plate, and a plate whose holes *were* placed,
both stay silent.

### 6.3 Still open

Why the reader skips the holes at all. It self-reports `hole_position` — it knows it is
guessing — and the ink-hole lane (`ink_holes.holes_from_ink`) exists to place them from the
drawing at a recovered scale. On this job it placed none. That is the next question, and it
is CPU-only.

---

## 7. Why the ink-hole lane placed none: it never ran

Traced on `complex_drawing_1`'s own page, stage by stage:

```
page 2385 x 3325   sketch verdict = mixed (spread 0.133)
part_face  -> None    notes: faces=244 · no_part_face · below_band(best=0.00289)
dim_lines  -> 0       notes: thin_runs_h=16 · thin_runs_v=0
```

`pipeline_a` gates the lane on the face — `if face is not None and ink_holes_enabled()` —
so **the hole lane was never invoked.** It did not fail to place holes; it was not asked.

The drawing says why. `complex_drawing_1` is a **hand-drawn fax** (SDR-SGA, 101 底板 (A)),
one line weight throughout, and its dimension chains — 44.5, 120, 112.5, 105, 62.5 — are
drawn **inside** the plate outline. The interior is cut into **244** background regions, the
largest 0.00289 of the page against a 0.012 floor. Picture:
`phase0-2026-09-05/complex1-dimension-chains-inside-the-plate.png`.

The loop lane built the same day does not rescue it either: its best candidates are
1186 × 196 (aspect 6.05) and 229 × 688, against a true aspect of 495/660 = 0.75.

### 7.1 The full causal chain, end to end

1. Hand-drawn fax, one weight, dimension chains **inside** the outline.
2. `part_face` → fragmented, `below_band` → **None**.
3. `ink_holes` gated on the face → **never runs**, and (before this change) **records nothing**.
4. `ink_dimensions` → 0 spans (`thin_runs_v=0`) → no scale from that lane either.
5. So the only hole evidence is the reader's — and it emitted nine positions with no features.
6. `verify` → 9 dimensioned, 0 modelled → refuse. **Correctly.**

### 7.2 What shipped

`pipeline_a` now returns an `InkHoles` carrying **`skipped_no_ink_face`** instead of `None`
when the face is missing. Verified on the real page: the record reads
`{'count': 0, 'notes': ['skipped_no_ink_face']}` where it previously said nothing at all.

Additive and behaviour-neutral — `drawn_holes` still counts zero — but a drawing that loses
its holes now says which lane dropped them and why. A synthetic fixture pins the state
(a one-weight outline with a dimension chain across it: contour finds a blob, `part_face`
finds no face).

### 7.3 What this does NOT fix

The hole lane is **coupled to a face measured at 41 % coverage on printed drawings and 30 %
overall** (`PHASE0-BOX-RUN-2026-09-05.md` §3, `PHASE2-INK-LANE-DIAGNOSIS` §4.2). Every
drawing where the face fails loses hole placement with it. Decoupling the two — placing holes
from circle detection within *any* boundary candidate, not only a thick-line face — is the
next real change, and it is the same dependency as everything else on this page: without
verified outlines there is no way to tell a better placement from a luckier one.

---

## 8. Hole placement decoupled from `part_face` — the lane now runs 4× more often and places one more hole set

`pipeline_a` no longer gates hole placement on the thick-line face. By the time the hole
block is reached, `outline_bbox` is **whichever** boundary was found — vector ink, the face,
or the contour — because the function has already returned when there was none. So a frame
never needed the face. The face now decides only **where the circles come from**:

| | frame | circles | recorded as |
|---|---|---|---|
| face found | its centreline bbox | the face's own hole candidates | `source=ink_face` |
| no face | the boundary that *was* found | `circles.detect_circles` (Hough) | `source=cv_circles` |

Provenance is recorded on every run, because a hole placed from an enclosed face and one
placed from a Hough circle are not the same evidence.

### 8.1 Measured on the corpus, page 1, with the live OCR

| | files | placed holes |
|---|---|---|
| `source=cv_circles` (no face) | 49 | **1** |
| `source=ink_face` | 16 | **0** |
| lane not reached (no boundary at all) | 4 | — |

**The lane now runs on 65 of 69 files, against 16 before.** It places holes on **one** more
drawing.

### 8.2 Read that honestly

The decoupling is structurally right — hole placement is no longer hostage to a lane
measured at 41 % on printed drawings — and it is worth one drawing. **The binding constraint
was never the gate.** Two things dominate downstream of it:

* **No scale.** `holes_from_ink` needs mm/px, and it comes from a bound extent or a
  dimension span — `≥2 spans` exist on 45 % of the corpus, and the extent binds far less
  often than that.
* **No circles.** `detect_circles` finds **zero** on `complex_drawing_1` at every radius
  window from 0.010 down to 0.002 of the page. Not a size cut-off — nothing at all.

And the sharpest number in the table is the second row: where a face **is** found, the
original path also places **zero** holes on all 16. The hole lane is not contributing on
this corpus with or without the decoupling.

**Not tuned.** Four Hough parameters would probably make circles appear on `complex_1`, and
there is no hole ground truth to say whether they were the right circles — the STL gives a
bbox and a volume, not hole positions. That is the same pattern that produced four doubled
numbers and 0/5 today, so the knobs were left alone.

**Gates:** vision+api+eval **459 passed / 3 pre-existing failures**; a mutation guard pins
that where a face exists the record still reads `source=ink_face`, so the change cannot
silently swap the stronger evidence for the weaker.

---

## 9. The Hough parameters, tuned against the STL — and the answer is that no setting works

Tuning needs an objective, and there is one hiding in the ground truth. **`complex_drawing_1`
is a flat plate at 99.1 % of its bounding box**, so the 16,726 mm³ missing from 1,960,200 is
what the holes removed: at t = 6 the drawing must carry **2,788 mm² of hole**. As a fraction
of the plate that is **0.853 %** — *scale-free*, so a detector can be scored against it with
no mm/px at all.

Only this pair supports the objective. The other four fill 1.5 – 61 % of their bbox, so their
deficit is shape, not holes. **n = 1**, and that is stated where the numbers are.

### 9.1 The sweep

`accumulator_threshold` is a **cliff, not a slope** (min_r 0.003, canny 50, support 0.6):

| acc | circles inside the plate | hole area / plate area |
|---|---|---|
| ≥ 105 | **0** | — |
| 100 | 5–6 | 0.21–0.24 |
| 95 | 13–15 | 0.63–0.67 |
| **90** | **29–37** | **1.77–1.92** |
| 85 | 54–72 | 3.7–4.0 |
| 70 | 124–174 | 11.6–12.5 |
| 60 | 241–264 | 18.2–22.3 |
| 30 | 431–468 | 48.1–55.2 |

Target: **0.00853**. The nearest non-zero setting overshoots by **24×**, and by acc = 90 the
circles cover **1.9 times the whole plate**.

### 9.2 The coincidence the objective caught

At acc = 90 the count is **37** — squarely inside the 35–50 holes the budget implies. A
count-only check would have called that a win and shipped it.

The radii say otherwise:

```
n=37   diameters 193 · 345 · 495 · 743 · 902 px   (min · p25 · median · p75 · max)
an M10 hole on this page is about 41 px across
hole-sized (25-60 px) among them: 0
```

**Not one detected circle is hole-sized.** They are large spurious rings — arrowheads, text,
dashed construction arcs — and their matching the expected *count* was chance. The area
objective is the only thing that separated the two.

### 9.3 Verdict

**The Hough lane cannot be tuned into finding this drawing's holes.** At every setting it
returns either nothing or large spurious circles; it never returns a 41 px hole. That is not
a threshold that needs moving — it is a detector that is not seeing the feature, on a faint
one-weight fax where a hole is a small broken ring.

The defaults are therefore **left unchanged**. Lowering the accumulator to make circles
appear would place dozens of holes of the wrong size and the wrong position into a
manufacturing IR, and the `verify` volume check would then be comparing a wrong solid
against a right one.

Instrument archived at `phase0-2026-09-05/hough_tune.py` — it takes a page and a plate and
scores any detector against the STL's own volume deficit, which is reusable for whatever
replaces Hough.

---

## 10. The template matcher — 32 holes against a budget of 35.5

Looking at `complex_drawing_1` at full resolution settles what the two existing lanes are up
against: **a hole is drawn as a small ring with a centre-mark cross through it**, about 20 px
across. That defeats both by construction —

* **Hough** sees a faint, small, broken ring (§9: nothing, or hundreds of large spurious ones);
* **the enclosed-region lane** sees no round face at all, because the centre cross **quarters
  the ring's interior** into four arcs.

The symbol is a stereotype, so `vision/engineering_parser/hole_symbols.py` matches it
directly: a ring-plus-cross template, normalised cross-correlation over the ink, swept across
radii 0.75–2.0 mm, non-max suppressed. Switch `FACTORY_HOLE_SYMBOLS`, **default off**.

### 10.1 Scored against the STL's own volume deficit

| lane | holes found inside the plate | vs the 35.5 M10-equivalents the STL implies |
|---|---|---|
| Hough @ default (acc 150) | 0 | 0 % |
| Hough @ acc 90 | 37, none hole-sized (193–902 px) | area 1.9× the whole plate |
| **hole-mark matcher** | **32** | **90 % of the 2,788 mm² budget** |

Picture: `phase0-2026-09-05/complex1-hole-marks-matched.png` — on a 700 × 500 crop carrying
five holes it finds **5 of 5**, with one false positive on the `M10` callout text.

**This is the first time today that a lane's output has agreed with ground truth.**

### 10.2 The known weakness, pinned rather than tuned away

Callout text does match, marginally: the `M10` label scored **0.570** against real marks at
0.579–0.686, and on a synthetic fixture text scores 0.553 against a 0.55 threshold. **Score
alone does not separate a hole mark from text.** Raising the threshold until the fixture
passes would be tuning on a synthetic, so instead the test asserts what is actually reliable
— **every real mark outscores the text** — which is the property a caller with a callout
count (`9-Ø4.5` promises nine) can use to take the best N.

### 10.3 TRUST

The lane owns **position and count only**. The drawn ring is a legible symbol, not Ø10, so
`radius_px` says where a hole is and how well it matched — never how big it is. The diameter
stays with the printed callout, as everywhere else in this pipeline. A test asserts the
record carries no diameter at all.

### 10.4 Honest bounds

**n = 1.** `complex_drawing_1` is the only pair of the five that is a flat plate, so it is the
only one whose volume deficit is hole area. 90 % agreement on one drawing is a reason to keep
going, not a result. The other four cannot score this lane at all, and hole *positions* —
which is what the goldens would give and the STL cannot — remain unmeasured.

**Wired but off.** `pipeline_a` prefers the matcher over Hough when
`FACTORY_HOLE_SYMBOLS=1`, records `source=hole_symbols`, and keeps the Hough path otherwise.
Nothing changes until the switch is flipped, and flipping it should wait for a corpus that
can score positions.

---

## 11. Switch on, gate re-run — 0/5 unchanged, and the reason recontextualises the whole day

`FACTORY_HOLE_SYMBOLS=1` on the box, all the new lanes shipped, VLM live, gate re-run
(93 s, allocation released on exit):

```
NO-CAD  complex_drawing_1   hole_position · feature_count_underfit · dimension_mismatch
NO-CAD  complex_drawing_2   multi_part_drawing · no_entities
NO-CAD  easy_drawing_1      vision_degraded · dimension_mismatch
NO-CAD  normaldrawing_1     material · dimension_mismatch
NO-CAD  normaldrawing_2     hole_position · feature_count_underfit · dimension_mismatch
=== 0/5 ===
```

One thing did change, and it is mine: **`feature_count_underfit` now appears** on the two
drawings whose readers dimensioned holes they never placed (§6). The truthful reason is
live on the box.

### 11.1 Why the switch could not have helped

Inspecting all five job records:

```
complex_drawing_1   extent_binding=False   ink/pipeline_a metadata keys: []
complex_drawing_2   extent_binding=False   []
easy_drawing_1      extent_binding=False   []
normaldrawing_1     extent_binding=False   []
normaldrawing_2     extent_binding=False   []
```

`extent_binding` is stamped in exactly one place — `ir_from_constraints.py:271`, on the IR
**Pipeline A's constraint path builds**. It is absent on every pair. The surviving IR is the
**VLM's**, and its metadata is all `cv_*` / `fugu` / `hybrid`.

**So the ink lane's output never reaches the emitted part on these drawings.** Not the face,
not the dimension spans, not the holes, not the loop candidates, and not the hole-mark
matcher. They all feed `ir_from_constraints`, whose IR loses to the model's on this path.

### 11.2 What that means for today

Every lane-level improvement measured today — the sketch verdict, the frame and table guards,
multi-level candidates, linear binding, the decoupled hole lane, the hole-mark matcher at
90 % of the STL budget — is real, tested, and **on a path these five drawings do not take**.
That is why four structural fixes doubled a bound rate and the STL gate never moved.

It also explains the shape of the whole day: the lanes were measured against each other
(`ink_faces` coverage, bound rate, candidate IoU) because those were the only numbers
available. The gate was the first measurement of the thing that actually ships, and it says
the two are not connected on this corpus.

### 11.3 The next question, and it is not another lane

**Under what conditions does Pipeline A's IR survive, and why does it lose on all five?**
The trace shows Pipeline A running — `drawing_understanding`, `relationship_constraint`
0.78, `cad_planning` 0.78 — and then an `extraction lane=qwen9b`, after which the model's IR
is what is stored. `FACTORY_PIPELINE_A_MIN_CONF` is 0.72 and the recorded confidences are
0.78, which is *above* it, so the fallback condition is worth reading rather than assumed.

That is CPU work on the stored traces, and it gates everything else: until the ink lane's IR
can win, improving the ink lane cannot move the gate.

---

## 12. Why Pipeline A's IR loses: **because it is worse**

`_finalize_pipeline_a` uses Pipeline A's IR only when `pa.skipped_vlm`, and
`run_pipeline_a` sets that flag only when **all three** hold:

```python
combined_conf = min(conf, qa.score)
if report.ok and qa.ok and combined_conf >= MIN_CONF:   # MIN_CONF = 0.72
```

Replaying Pipeline A on all five pairs with the live OCR (`why_pa_loses.py`, CPU-only):

| pair | conf | verify.ok | Pipeline A's plate | truth |
|---|---|---|---|---|
| complex_drawing_1 | **0.78** | None | **190 × 1110** | 495 × 660 |
| complex_drawing_2 | 0.70 | False (`synthetic_dimension`) | 101.6 × 370 | 600 × 480 |
| easy_drawing_1 | 0.40 | None | *no entities* | 186 × 80 |
| normaldrawing_1 | **0.81** | None | **57 × 50** | 1150 × 600 |
| normaldrawing_2 | **0.78** | None | **6 × 20** | 220 × 762 |

### 12.1 The confidence gate is not the reason

Three of the five clear `MIN_CONF` comfortably — 0.78, 0.81, 0.78 against 0.72. The
confidence was never what held them back, so the hypothesis in §11.3 was wrong.

### 12.2 Pipeline A's geometry is wrong on every pair

That is the reason, and it is not subtle. On `complex_drawing_1` the model read
**495 × 660 exactly**; Pipeline A read **190 × 1110**. On `normaldrawing_2` the truth is
220 × 762 and Pipeline A produced a **6 × 20** plate — a thickness and a small callout
mistaken for the outline. Not one pair has a plate within range of its truth, and features
are **0** on all five.

**So the gate is doing its job.** It declines an IR that is worse than the model's, which is
exactly what a fail-closed gate is for.

### 12.3 This corrects §11

§11 reported that the ink lane's output "never reaches the emitted part" and framed it as
plumbing — as though good evidence were being discarded on the way to the emitter. That
framing was wrong. The ink lane's evidence does not reach the part **because the IR built
from it is wrong**, and the gate correctly prefers the model's.

The two statements have opposite implications. Plumbing would mean the day's lane work was
already good and merely disconnected; this means the lane work has to make the extents
*right* before any of it can matter. The chain is visible in today's own measurements:

```
no thick-line face (70 % of printed drawings)
  -> no dimension BANDS to bind against
     -> the extent falls back to a weak guess
        -> a wrong plate (190 x 1110 for a 495 x 660 part)
           -> verify / confidence decline it
              -> the model's IR wins, and it is the better one here
```

### 12.4 What follows

The ink lane is worth improving — it is the only lane that could bind an extent to the
drawing's own geometry rather than to the largest numbers on the sheet. But the target is
**extent correctness on the five pairs**, which is now directly measurable against the STL
bbox, and is a far tighter gate than the coverage and bound-rate numbers this work has been
steering by all day.

That measurement needs no GPU and no goldens: the STL gives W × H, and Pipeline A's plate is
in the record. It is the first honest scoreboard this lane has had.

---

## 13. The ink lane, scored on extent: **0/5**, errors 68–97 %

The first scoreboard this lane has had that measures it against the part rather than against
itself. Ground truth is free — the customer's solid has a bounding box — and the check is
orientation-independent, both pairs sorted descending, exactly as `stl_ground_truth.compare`
does it. No GPU, no goldens; OCR from the live service. Instrument:
`phase0-2026-09-05/ink_extent_gate.py`, ~2 minutes for all five.

| pair | ink lane's plate | truth | error | face | spans | extent source |
|---|---|---|---|---|---|---|
| complex_drawing_1 | 1110 × 190 | 660 × 495 | **68.2 %** | no | 0 | `extent_guess`, `ocr_positioned` |
| complex_drawing_2 | 370 × 102 | 600 × 480 | **78.8 %** | no | 8 | `ocr_callout` |
| easy_drawing_1 | *(no plate)* | 186 × 80 | — | **yes** | 1 | — |
| normaldrawing_1 | 57 × 50 | 1150 × 600 | **95.0 %** | **yes** | 0 | `ocr_callout` |
| normaldrawing_2 | 20 × 6 | 762 × 220 | **97.4 %** | no | 0 | `ocr_callout` |

**0/5 within the 2 % tolerance. Faces on 2/5. Two or more dimension spans on 1/5.**

### 13.1 The failure is not missing evidence — it is the wrong evidence chosen

This is what the source column is for, and it changes where the work should go.

* **Three of the five bind at `ocr_callout`** — evidence rank **5**, the highest a printed
  number can have — and are still **79 %, 95 % and 97 %** wrong. The extent is not falling
  back to a guess on those; it is confidently binding the *wrong printed number*. On
  `normaldrawing_2` a 762 × 220 part comes out **20 × 6**, which is a thickness and a small
  callout promoted to the outline.
* **`complex_drawing_2` has eight dimension spans** — the richest ink evidence of the five —
  and is still 78.8 % wrong.
* **A face does not rescue it.** The two pages where `part_face` succeeds produce *no plate at
  all* and a 95 % error. Face coverage, the number this work has optimised all day, does not
  predict extent correctness on these pairs.

### 13.2 What that retires

Every proxy this lane has been steered by — `part_face` coverage (30 % → 41 %), loop-candidate
counts, bound rate (1 → 2 → 4 → 5 of 39) — is now measurable against the thing that decides
whether the IR can win, and the answer is 0/5. The proxies were not wrong to build; they were
wrong to steer by, and this table is the replacement.

### 13.3 The next question the table asks

Not "why is there no evidence" but **"why does a rank-5 printed callout bind to the wrong
number?"** That is `dimension_binding` / `resolve` territory — which number on the sheet is
the outline — and it is now a five-row regression with an exact expected answer, runnable in
two minutes without a GPU.

---

## 14. The callout binding, fixed — the rank is now honest; the number is not yet right

§13 asked why a rank-5 `ocr_callout` binds the wrong number. The answer is in
`_wxh_callout`: it returns the **first** `W×H` in a flat OCR blob, guarded only against a
*following* hole mark (`2x3-φ6`). Reading what it actually matched on the failing pairs:

| pair | matched | in the text | what it really is |
|---|---|---|---|
| normaldrawing_1 | `57× 50` | `… 1150 - 57× 50×l80` | a **stock section**, and the sheet's own **1150** is right beside it |
| normaldrawing_2 | `6× 20` | `… I6× 20メ2 …` | a section again — OCR read the second `×` as the katakana **メ** |
| complex_drawing_2 | `101.6×370` | `2-口101.6×370` | **two lengths of box section**, count-prefixed |

All three are stock callouts, not outlines. Two guards, each in the same shape as the
`2x3-φ6` one already there and each pinned to a measured failure:

* **a third dimension term after the pair** (`57×50×180`) — `×`, `メ` or `*` followed by a
  digit, or by `l`/`I`, because OCR reads the 1 of `180` as a letter often enough;
* **a count or JIS section mark before it** (`2-`, `口`, `□`).

Verified on the exact strings that failed, and a mutation guard keeps the case the matcher
exists for: `495 x 660`, `186 x 80 mm`, and the first valid outline winning over stock
callouts that follow it. Kernel **625 passed / 1 pre-existing failure** (+5 tests).

### 14.1 What it changed, and what it did not

| pair | source before | source after | extent |
|---|---|---|---|
| complex_drawing_2 | `ocr_callout` | `extent_guess` | 370 × 102, unchanged |
| normaldrawing_1 | `ocr_callout` | `extent_guess` | 57 × 50, unchanged |
| normaldrawing_2 | `ocr_callout` | `extent_guess`, `ocr_positioned` | 20 × 6, unchanged |

**The gate is still 0/5, errors 68–97 %.** Rejecting the false callout drops each of them
through to the fallback, which takes the largest linears the constraint graph knows about —
and on these three that lands on the *same* numbers.

That is a real improvement and a small one, and it is worth being exact about which:

* **The evidence rank is now honest.** A wrong answer at `ocr_callout` (5) outranks the
  positioned reading *and* the model; the same wrong answer at `extent_guess` (1) loses to
  anything better that turns up. The lane no longer claims a printed statement it does not
  have — which is the property the whole ranked-evidence design rests on.
* **The extent is no better.** Nothing here made a number right; it stopped one from being
  falsely confident.

### 14.2 What the table now points at

The fallback. `graph.linear_values()` does not appear to carry `1150` on
`normaldrawing_1` — the sheet's own width, plainly present in the OCR text — or the run
would not settle on 57 × 50. So the next question is **why the true extent is missing from
the constraint graph's linears**, which is a different lane from the one just fixed and,
like this one, now has an exact five-row expected answer.

---

## 15. Why 1150 is missing from the graph's linears: a fallback that runs only when nothing else did

Traced stage by stage on `normaldrawing_1` (`phase0-2026-09-05/trace_1150.py`):

```
1) OCR       item text '1150', bbox [3617,4301,3819,4394]   — read perfectly
   biggest numeric OCR texts: 1150, 576, 551, 475, 100, 30, 8
2) parsed dimensions: 3   values [57.0, 50.0, 3.0]          — 1150 GONE
3) constraint graph                                          — never sees it
```

The loss is at **parsing**, not the graph. `parse_dimensions_from_ocr` delegates entirely to
`merge.parse_ocr_dimensions(ocr_text)` — text-only; regions merely attach a bbox afterwards
— and that function ends with:

```python
if not dims and not _BUSINESS_FORM_RE.search(normalized):
    for m in _RE_BARE_NUMBER.finditer(normalized):   # bare numbers
```

**Bare numbers are swept only when nothing labelled was found at all.** On this sheet the
spurious stock callout `57×50×180` matched the W×H pattern, so `dims` was non-empty and the
sweep never ran — discarding 1150, 576, 551 and 475. `57` and `50` survived *because they
came from the stock callout*, and the lane then bound them as the extent.

**The guard is backwards for the numbers that matter.** On an engineering drawing the
extents are bare numbers beside a dimension line; the labelled callouts are diameters, radii
and gauges. A sheet that carries any φ or t at all — that is, every real drawing — can never
reach its own extents through this path.

### 15.1 Removing `not dims` was tried, measured, and reverted

| pair | before | after removing the guard |
|---|---|---|
| normaldrawing_1 | 57 × 50, **95.0 %** | **1150 × 475, 20.8 %** — the true width, recovered |
| normaldrawing_2 | 20 × 6, 97.4 % | 70 × 1, **99.5 %** — a bare `1` became an extent |
| complex_1, complex_2 | 68.2 %, 78.8 % | unchanged |

It also broke `test_workspace_publishes_evidence_before_emit`: on `120 x 80 t=10` the sweep
re-adds the `10` that the thickness pattern already consumed, giving a fourth "linear".

So the one-line flip is **not** the fix, and it is reverted. What it proves is that the true
extent is reachable — 95 % → 21 % on the pair that motivated this — and what any real fix
must do:

1. **skip spans a labelled pattern already matched**, so a thickness is not re-read as a
   linear;
2. **floor implausible extents**, so a bare `1` cannot be an outline;
3. **be scored on `ink_extent_gate.py` before it lands** — five rows, two minutes, no GPU.

The reasoning and both measured numbers are recorded in `merge.py` beside the guard, so the
next attempt starts from the evidence rather than from the same one-line idea.

---

## 16. The bare-number sweep, done properly — and the pair it "regresses" was never winnable

§15.1 named three conditions any real fix had to meet. All three are now met in
`merge.parse_ocr_dimensions`, and the result is scored rather than argued.

### 16.1 What was built

1. **Consumed spans.** Every one of the seven labelled patterns (φ, R, `t=`, material gauge,
   bare gauge, unit-linear, W×H) now records the character span it matched. The bare sweep
   skips any number overlapping a recorded span, so a thickness cannot be re-read as a
   linear. `120 x 80 t=10` stays **three** dimensions — the exact break that forced the
   revert.
2. **A floor.** `MIN_BARE_LINEAR_MM = 3.0`. A bare `1` or `2` is a quantity, an item index
   or a note number, not an outline. The smallest true extent across the five customer
   pairs is 80 mm.
3. **The `if not dims` guard is gone.** The sweep now runs on every sheet that is not a
   business form. The business-form guard stays untouched: a quotation's numbers are dates,
   quantities and phone numbers.

### 16.2 Scored on `ink_extent_gate.py` before landing

| pair | before | after | truth |
|---|---|---|---|
| complex_drawing_1 | 68.2 % | 68.2 % — unchanged | 660 × 495 |
| complex_drawing_2 | 78.8 % | 78.8 % — unchanged | — |
| easydrawing_1 | no plate | no plate | — |
| **normaldrawing_1** | 57 × 50, **95.0 %** | **1150 × 475, 20.8 %** | 1150 × 600 |
| normaldrawing_2 | 20 × 6, 97.4 % | 2018 × 70, 165.0 % | 762 × 220 |

**The gate is still 0/5** — 20.8 % is nowhere near the 2 % bar. But `normaldrawing_1`'s true
width, 1150, is now *in the IR*, read from the drawing, where before it was discarded at
parse time. That is the difference between a lane that cannot reach the answer and one that
reaches it and then binds the wrong partner.

### 16.3 normaldrawing_2's regression is not evidence against the sweep

Probed directly: **762 and 220 do not appear anywhere in that page's OCR.** The largest bare
numbers on the sheet are `2018, 702, 70, 30, 20, 6, 5, 3`, and `2018` sits inside garbled
text — `王?ı5 I6. 2018 30 20`. (`702` is plausibly `762` misread by one digit, which is its
own finding, but it is not `762`.)

So on that pair the sweep is choosing among numbers that never contained the answer: 97.4 %
wrong and 165.0 % wrong are the same failure, differently expressed. **It is an OCR quality
problem, not a binding problem**, and no change at this layer can fix it. Tuning the sweep
until this row looks better would be tuning on noise.

The honest summary: the sweep fixes the pair where the evidence exists and cannot help the
pair where it does not.

### 16.4 Gates

| suite | result | the failures |
|---|---|---|
| kernel | **629 / 1** | pre-existing `test_parse_ocr_phi_misread_as_o_space` |
| vision | **417 / 3** | pre-existing: `test_repair_disk_bolts_center_origin_frame` + 2 Spark-GPU warm tests |
| api | **10 / 0** | — |
| eval | **42 / 0** | — |
| `git diff --check` | clean | — |

The `cv_live` failure was proven independent of this change twice over: it fails identically
with `merge.py` at HEAD, and the value it asserts on (`ocr_bolt_pcd_source`) is derived by
`kernel/hole_pattern.py`'s own `_PCD` regex, in a module that imports nothing from `merge`.

Four new tests pin the behaviour, each named for the measurement that motivated it:
`test_bare_extents_survive_a_labelled_callout_on_the_same_sheet` (the 1150 case),
`test_a_number_a_labelled_pattern_already_read_is_not_read_again` (the double-count),
`test_a_bare_one_is_not_a_part_dimension` (the floor), and
`test_a_business_form_is_still_not_swept_for_geometry` (the guard that stays).

### 16.5 What this does and does not move

It does **not** move the STL gate. Extent error on the best pair is still 20.8 %, and
`complex_drawing_1` — the one pair whose plate is read exactly right — is still blocked on
hole placement (§6, §7). What it removes is a structural blindness: before this, no drawing
carrying a φ or a `t=` could reach its own extents through the OCR path at all.

The remaining extent error on `normaldrawing_1` is a **partner** problem — 1150 is now
present and correctly chosen as the long axis, but 475 is bound as the short one against a
truth of 600. That is `bind_plate_extent` choosing among the bare numbers now available to
it, and it is the next thing worth measuring.

### 16.6 Two things the gate run surfaced that were not the sweep

**A test fixture that the floor made obsolete.**
`test_a_corrupted_read_that_still_parses_is_only_caught_by_confidence` pinned the finding
that a corrupted OCR read which still *parses* can only be caught by confidence, using
`"1 2D mm"` (a mangled `Ø120`) → linear 1.0 + linear 2.0. `MIN_BARE_LINEAR_MM` floors both,
so that string now parses to nothing. **The floor is right and the fixture moved** — to
`"12D mm"` → linear 12.0, which is a *stronger* case: 12 mm is a plausible dimension, so
nothing downstream can reject it on magnitude either. The reason is recorded in the test's
own docstring so the change is not mistaken later for a weakened assertion.

**A cv2 major-version portability bug, found by accident.**
`cv2.HoughLinesP` returns `(N, 1, 4)` on OpenCV 4 and `(N, 4)` on OpenCV 5. The factory pins
`opencv-python-headless==4.11.0.86`, but an ad-hoc test environment resolved 5.0.0 and
**14 vision tests failed** — including all four `sketch_verdict` tests, which returned
`unknown` with `notes=["error:IndexError"]`. The module's fail-soft `except Exception` turned
a hard incompatibility into a **silent downgrade**: every page would have read as "unknown"
rather than raising. `sketch_verdict.angle_spread` now reshapes instead of indexing
`[:, 0, :]`, which reads both layouts.

Two more sites carry the same assumption and are **left alone** — they are pre-existing, out
of this change's scope, and correct under the pinned version — but they are recorded here so
an OpenCV 5 upgrade knows where to look:

| file | line | form |
|---|---|---|
| `vision/engineering_parser/view_segment.py` | ~413 | `x1s, y1s, x2s, y2s = seg[0]` |
| `vision/engineering_parser/circles.py` | ~208 | `for x, y, r in found[0]` |

**Lesson for the fail-soft convention.** These lanes catch broadly so that a proposal never
breaks a job, which is right. But a caught exception that always fires is indistinguishable
from a lane that found nothing, and the whole point of `available` (in `hole_symbols`,
`ink_loops`) was to keep those apart. `sketch_verdict` has no such flag: `unknown` means both
"this page is ambiguous" and "this lane is broken". Worth a follow-up.

---

## 17. The partner binding on normaldrawing_1 — three stacked defects, and one of them was the corpus

§16.5 named the remaining error a *partner* problem: 1150 was present and correctly chosen
as the long axis, but 475 was bound as the short one. That premise was half right. Reading
the page found **three** defects stacked on top of each other, and the "partner" was only
the last of them.

### 17.1 The outline was not the part

`part_face` picks the largest enclosed face in a size band. On this sheet it picked the
**dimension block below the plate** — the empty box that the `100|475|475|100` row, the
`1150` row and their extension lines enclose:

| candidate | area frac | boundary weight | aspect | what it is |
|---|---|---|---|---|
| 148 | **0.0419** | 0.508 mm | 4.55 | the dimension block — **chosen** |
| 82 | 0.0381 | **0.711 mm** | 2.24 | the plate |

**Area systematically favours annotation over geometry**: a dimension block is empty by
construction, while a part's interior is eaten by holes, centre lines and leaders. The
plate lost by 10 % of area — and the width still came out as 1150, purely because the block
happens to span exactly the part's width. A correct number from a wrong outline.

The fix is the drawing's own convention. **JIS draws a visible outline heavy (0.5–0.7 mm)
and dimension, extension and leader lines thin (~0.25 mm)**, and that separation survives
this scan intact. `part_face` now measures the stroke width of the ink that BOUNDS each
candidate — dilate the face, subtract it, read the distance transform where that ring meets
raw ink — and **weight leads, with area only breaking ties among faces of the same weight**.
The existing `_stroke_width` could not do this job: it samples four edge midpoints of the
already-opened mask, and the opening normalises exactly the difference being measured.

Measured on all five pairs: **one changed, from wrong to right.** complex_1, complex_2 and
normal_2 still find no face at all; easy_1 is byte-identical (its two candidates are drawn
at the same weight, so area decides, as before).

### 17.2 The overall width was outside the band

With the plate as the outline, `1150` sits **0.67 of the plate's height below it** — outside
`MAX_GAP = 0.35` — so the lane bound the chain term `475` instead. But 1150 sits at
cx 0.509 against a plate centre of 0.507: **0.5 % off centre**, while every number that must
*not* be caught out there is 46–105 % off.

Centring alone is not enough, and the repo's own fixture proves it: `test_..._not_from_magnitude`
carries a `far` value of 911, dead centre vertically, 0.48 beyond the right edge, and it
exists to be rejected. No gap-plus-centring rule can admit 1150 and reject 911.

What separates them is the **stack**. A drawing puts the overall dimension outside the chain
that details it, so an outer row exists only where an inner one does. On normal_1 the
`100|475|475|100` row sits 0.19 below the plate and 1150 at 0.67 below — same side, further
out. The fixture's 911 has nothing between it and the part. So: a far row is admitted only
when it is essentially centred (`FAR_CENTER_TOL = 0.10`), within `FAR_GAP = 1.00`, **and the
same side already carries a near row**. Both cases now come out right, and the near band is
untouched.

### 17.3 The height bound a Ø13

The plate's real height dimensions — 550 on the left, 215 and 200 in the chains — are
**rotated text the OCR never returns**. What the height band did contain was `13`, from a
handwritten `Ø13` whose Ø the OCR dropped and §16's bare-number sweep then admitted as a
linear. The lane bound the plate's height as **13 mm**.

Two changes, both narrow:

* **A scale needs one length and the pixels it spans.** Three of the five sheets bind no
  dimension LINE at all, so `scale` was `None` and the "measure the other axis" path never
  ran. A bound axis plus the outline's own pixels is the same measurement from the other
  end; it is recorded as `cv`, below any number actually read.
* **A gross disagreement is not a disagreement.** The existing check already *noticed*
  this — `height_disagrees_with_scale:13.0_vs_515.9` — and only wrote a note, by design:
  reads are not overruled. But 13 against 516 is a factor of 40, which is not a claim about
  a value; it is evidence the value dimensions something else. Beyond
  `GROSS_SCALE_FACTOR = 2.0` the axis now falls back to the measurement. Ordinary
  disagreement still stands and is still only recorded — pinned by its own test.

### 17.4 What it measures

| pair | before | after | truth |
|---|---|---|---|
| **normaldrawing_1** | 57 × 50 → 1150 × 475 (**95.0 % → 20.8 %**) | **1150 × 516, 14.0 %** | 1150 × 600 |
| complex_drawing_1 | 68.2 % | **65.3 %** | 660 × 495 |
| complex_drawing_2 | 78.8 % | 78.8 % | 600 × 480 |
| normaldrawing_2 | 165.0 % | **90.2 %** | 762 × 220 |
| easy_drawing_1 | no plate | no plate | 186 × 80 |

Three pairs improved, none regressed. **The gate is still 0/5** — 14 % is not 2 %.

### 17.5 Why 14 % is close to the floor for this pair: the STL is not this drawing's part

The drawing states **材料 3.2t** — a 3.2 mm plate — and its own dimensions give 1150 × 550.
The STL says:

```
normaldrawing_1   bounds = [1150.0, 600.0, 191.0]   volume = 2,030,493 mm3
                  bbox fill = 0.015
```

**A flat plate cannot fill 1.5 % of its bounding box**, and 3.2 appears nowhere in those
bounds — the solid is 191 mm deep. Compare complex_drawing_1, a genuine pair: bounds
[660, 495, **6**], fill **0.991**, against a drawing of a 6 mm plate. The handwritten note at
the foot of normaldrawing_1 (`[ 57×50×100 -3本`, `L 57×40 -1本` — three channels and one
angle) says what the extra depth is: **the STL is an assembly or a formed part, not the
blank this sheet dimensions.**

So the honest target for this pair is the **drawing's** 1150 × 550, and against that the lane
now reads 1150 × 516 — **6.2 % under, not 14 %**. Of the corpus, only complex_1 and easy_1
have STLs whose bounding box is a flat plate's at all; the gate's 2 % bar is only meaningful
on those two.

### 17.6 The 6.2 % that is left, and why it was not chased

The remaining error has one cause and it is visible on the page: the **4-ピアス leader line
crosses the plate's top-left corner**, severing the corner from the enclosed face and taking
~99 px off its top. At the 0.35 mm opening the face is 1237 px tall (→ 516 mm); at 0.76 mm
the leader is gone, the face is whole at 1339 px (→ 555 mm, within 1 % of the drawn 550).

The obvious lever — raise the global opening kernel — is the one
`PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md` already measured and refuted; a heavier filter
destroys faces on lighter sheets. Healing a severed face is a real piece of work and a
separate change, so it is recorded here rather than guessed at.

### 17.7 Gates

| suite | result | the failures |
|---|---|---|
| kernel | **635 / 1** | pre-existing `test_parse_ocr_phi_misread_as_o_space` |
| vision | **420 / 3** | pre-existing `repair_disk_bolts_center_origin_frame` + 2 Spark-GPU warm tests |
| api | **10 / 0** | — |
| eval | **42 / 0** | — |

Nine new tests, each named for the measurement behind it: the outer row of a stack; a far
number with no row between it and the part; an outer row on the wrong side; a scale from one
bound axis; a callout that cannot be its own axis; an ordinary disagreement that still
stands; the heavier boundary winning over a larger lighter one; same-weight faces still
decided by area; and a single candidate never being weighed.

---

## 18. ALWAYS EMIT, NEVER CLAIM — the pipeline now always produces a model

**Founder directive, 2026-09-05.** The pipeline must always produce 3D CAD. No stage may
stop it. What it cannot resolve it POINTS OUT, for the human in the loop to settle.

### 18.1 Why the old behaviour was wrong

§0 of this report: **0/5, every one `NO-CAD`**. Five customer jobs, and five operators
handed a clarify list with **no geometry to check it against**. A blocked job gives a human
nothing to correct — no starting point, no way to see whether the reading was close, no
model to edit. A flawed solid that states its own defects is strictly more useful, because
the operator was going to review the geometry either way.

The rule this replaces was recorded as *"sketch uploads must never show misleading
placeholder 3D CAD when vision/OCR cannot infer geometry — surface honest `needs_review`
instead"*. That rule was right about exactly one thing: an **empty** solid presented as a
draft. A flawed solid that names what is wrong with it is not a placeholder.

### 18.2 The shape of the change: the enum split was already right

The repo already separated the two questions, and the defect was that one answer was being
used for both:

| | means | under the directive |
|---|---|---|
| `JobStatus` | lifecycle — did the work run | always runs to **`ready`** |
| `JobReadiness` | manufacturing confidence | **`review_required`** while anything is open |

A blocked job used to short-circuit the **lifecycle** to `needs_clarify`, which is what
killed the geometry. Now the lifecycle always completes and **readiness carries the
honesty**. `quote_ready` additionally requires `job.clarify` to be empty — so a model can
never be *claimed* manufacturable while a worklist stands.

### 18.3 The three gates that were opened

| where | was | now |
|---|---|---|
| `vision/pipeline_a.py` | an unresolved workspace returned an IR with **no entities** | the run continues to Base Feature; the workspace's codes ride along as the worklist |
| `vision/factory_pipeline.py` | a blocking code returned before the emit path — no SCAD, no STEP, no preview | verify still runs and its report is **kept on the model**, then the run carries on to emit |
| `api/main.py` | `if not hitl_emittable and review_block: return` | the HITL-emittable path became the default; the operator corrects a model instead of unblocking its generation |

### 18.4 The one refusal that survives

`clarify_policy.NO_GEOMETRY_CODES` — `no_entities`, `invalid_ir`, `emit_failed`,
`emit_empty`, `extrude_height`. **No directive can model a part from nothing**, and an empty
solid shown as a draft is the misleading placeholder the old rule was right about.

This is deliberately **not** the same set as `api.main._HITL_HARD_CODES`, and the difference
is load-bearing. That set asks *what can an operator's sign-off not wave away* — a fabricated
dimension belongs there, since no amount of clicking makes an invented number a reading. The
new set asks the narrower *is there a solid to build at all*, and a fabricated dimension
answers **yes**. `synthetic_dimension` was initially in both, which would have refused **4 of
the 5 customer pairs** — caught by the probe below before it landed.

### 18.5 What it does, measured

Deterministic lane only (no VLM, no GPU), the same five pairs as §0:

| pair | entities | SCAD | plate w × h × t | worklist |
|---|---|---|---|---|
| complex_drawing_1 | 1 | OK | 190 × 229 × 3.8 | `synthetic_dimension` |
| complex_drawing_2 | 1 | OK | 370 × 102 × 2.0 | `synthetic_dimension` |
| easy_drawing_1 | — | no IR | — | `pipeline_a_no_ir` |
| normaldrawing_1 | 1 | OK | 1150 × 516 × 10.3 | `synthetic_dimension` |
| normaldrawing_2 | 1 | OK | 70 × 75 × 1.4 | `synthetic_dimension` |

**A solid is built for 4 of 5, against 0 of 5 before.** `easy_drawing_1` yields no IR from
the deterministic lane; in production that is not the end of the run — `factory_pipeline`
falls through to PixelRAG enrichment, a retry, and then the VLM, none of which this probe
exercises (GPU quota spent).

The numbers in that table are, of course, still mostly wrong — §17.4 measures how wrong. That
is the point of the change rather than an argument against it: **the operator can now see the
190 × 229 and fix it**, where before they saw nothing at all.

### 18.6 Proven through the real app

`api/tests/smoke_always_emit.py`, end to end through `/jobs/from-ir` (no OCR, no GPU, no
VLM), **13/13**:

```
[1] a HARD blocker still produces a model
      status=ready readiness=review_required clarify=['feature_count_underfit']
```

...plus: never `quote_ready`; the defect named in the worklist; a clean job unaffected; an
empty IR still refused; and `FACTORY_ALWAYS_EMIT=0` restoring the old behaviour.

One finding while writing it, worth keeping: the first version of the smoke *injected* a
clarify code and it vanished. `/jobs/from-ir` re-derives clarify from verify on every
operator-submitted IR (`_refresh_verify_on_operator_ir`) — which is correct, an operator must
not be able to hand the pipeline its own clarify list. The test premise was wrong, not the
code, so the fixture now earns a **real** blocker: OCR promising four holes against an IR
modelling one.

### 18.7 A regression the §10 goldens caught

The first cut of this change fell straight through the blocking branch, and
`test_pipeline_characterization` failed with `verify_ok: None` and `verify_issues: []`
against a golden expecting `False` and `['feature_count_underfit']`.

That file's own docstring says *"if the refactor changes an output, that is a finding, not a
test to update"*, and it was right: falling through had **dropped the verify report from the
model**. Under this directive that is the worst possible thing to lose — the verify findings
*are* the operator's worklist. The blocking branch now always runs verify and keeps the
report on the IR before carrying on to emit.

### 18.8 Gates

| suite | result | the failures |
|---|---|---|
| kernel | **642 / 1** | pre-existing `test_parse_ocr_phi_misread_as_o_space` |
| vision | **420 / 3** | pre-existing `repair_disk_bolts_center_origin_frame` + 2 Spark-GPU warm tests |
| api | **10 / 0** + smoke **13 / 13** | — |
| eval | **42 / 0** | — |

Seven new policy tests pin the boundary: a hard blocker still permits a model; a fabricated
dimension is flagged not refused; only the absence of geometry refuses; the two sets answer
different questions; the default is on; the switch is registered; and every no-geometry code
is also hard.

---

## 19. The dimensions were never missing — they were upside-down

§17.3 concluded that normaldrawing_1's height dimensions are "rotated text the OCR never
returns", and sent the height binding to a measurement off the pixels instead. That was
wrong, and the way it was wrong is the most useful thing found in this whole report.

### 19.1 Following the face problem to somewhere better

The step after §18 was "3 of 5 drawings find no part face". It went:

1. **The failing pages do not fragment and are not small — the outline LEAKS.** The
   background component covers 0.91–0.97 of the page and contains the part's interior; on
   normaldrawing_1, which works, it is 0.80.
2. **Sealing does not fix it.** `phase0-2026-09-05/seal_sweep.py`, closing radius 0 → 2 mm:
   the aspect never converges (complex_1 runs 0.443 → 0.916 → 0.307 → 1.205), complex_2 and
   normaldrawing_2 find no face at any radius, and `bg frac` stays above 0.87 throughout.
   Worse, **easy_drawing_1's "working" face is wrong too** — aspect 0.953 against a truth
   of 2.325. The ink lane finds the correct part on **1 of 5** drawings.
3. **Looking at the drawing explained it.** complex_drawing_1 is a faint fax with **no line
   weight hierarchy at all** — the outline is drawn the same weight as the dimension lines —
   and dimension chains run through the part. The premise the whole ink-face lane rests on
   does not hold on this corpus.

And then, checking whether the extents were at least *readable*: **they are not read at all.**
660, 495, 600, 480, 762, 220 — none present in the OCR text of their own drawings.

### 19.2 The cause, and the thing it explains

The extents are on **vertical** dimension lines, written as rotated text, and the OCR reads
that rotation the wrong way round. The regions are found, with correct boxes:

| detected | box | h/w | rotated 180° |
|---|---|---|---|
| `099` | (2136,1683)–(2188,1798) | 2.2 | **`660`** |
| `991` | (1223,1537)–(1278,1646) | 2.0 | — |
| `0911` | | 3.0 | — |

**`991` and `911` — the values the 2026-09-04 re-score blamed for a 495 × 660 part reading
as 991 × 911 — are vertical dimensions read upside-down.** They were never noise. Measured
across the corpus (`phase0-2026-09-05/vertical_probe.py`, `vertical.json`):

```
normaldrawing_1   'OGG' -> '550'   'ISć' -> '551'   '00ż' -> '200'   '９ＴＧ' -> '215'
complex_drawing_1 '099' -> '660'
easy_drawing_1 / normaldrawing_2 — no tall regions at all
```

`550` is the plate height §17.3 wrote off as unreadable.

### 19.3 The rule that decides a replacement

A rotation must not be applied blindly: `'991' → '-'` would **lose** a value. So a rotated
read replaces the original **only when it is a plausible dimension and the original is
not** — and the discriminator is a drafting fact rather than a threshold:

> **A dimension is never written with a leading zero.**

That is exactly what separates `099` from `660`, which are otherwise both well-formed
digits. On the measured corpus the rule accepts every correct recovery and refuses every
one that would have lost a value.

One thing the code made clear on the way in: `parse_dimensions_from_ocr` takes its VALUES
from the whole-page string and uses regions only to attach a bbox afterwards, so correcting
a region alone changes nothing — `660` has to be in the text. `rewrite_ocr_text` replaces
each token in place (preserving order and spacing, which other readers key on) and appends
only when the original token cannot be found.

### 19.4 What it measures

| pair | before | after |
|---|---|---|
| **normaldrawing_1** | 1150 × 516, 14.0%, source `cv` | **1150 × 550, 8.3%, source `ocr_positioned`** |
| complex_drawing_1 | 65.3% | 65.3% |
| complex_drawing_2 | 78.8% | 78.8% |
| normaldrawing_2 | 90.2% | 90.2% |
| easy_drawing_1 | no plate | no plate |

**1150 × 550 is exactly what the drawing states.** Against the drawing's own dimensions the
error is now **zero** — the residual 8.3% is entirely the STL/drawing mismatch of §17.5
(that STL is 1150 × 600 × 191, an assembly, not this 3.2 t blank). And the source moved from
`cv` (a measurement off the pixels, rank 4) to `ocr_positioned` (a number that was READ,
rank 5). **This is the first pair the pipeline reads correctly.**

complex_drawing_1 is unchanged because it has no part face, so `bind_plate_extent` never
runs: its recovered `660` is in the text with nowhere to bind. That is §19.1's problem, not
this one.

### 19.5 Default ON

Flipped on the only ground truth that exists: one pair decisively better, four unchanged,
none regressed, and the accept rule is conservative by construction. The cost is one OCR
round trip per tall region, capped at `MAX_REREADS = 40`; `FACTORY_VERTICAL_REREAD=0`
reverses it. The corpus is five pairs — that is thin, and it is why the switch exists.

### 19.6 Gates

| suite | result |
|---|---|
| vision | **441 / 3** (+21 new) — pre-existing only |
| kernel | **642 / 1** — pre-existing only |
| api | **10 / 0** |
| eval | **42 / 0** |

---

## 20. CORRECTION — §19 was measured against a harness defect, not a pipeline defect

**§19 is wrong and this section supersedes it.** The vertical re-read it describes solves a
problem that existed only in the measuring instrument.

### 20.1 What was wrong

`factory_ocr.DIRECT_OCR_ORIENTATIONS` defaults to **`"0,90,270"`**, and `direct_ocr_text`
sends it on every call. **`ink_extent_gate.py` and every probe in `phase0-2026-09-05/` sent
`language` alone.** With that parameter restored, the OCR reads rotated text correctly by
itself:

| token | probe (no orientations) | production (`0,90,270`) |
|---|---|---|
| `660` (complex_1) | not read — comes back `099` | **read** |
| `550` (normal_1) | not read | **read** |
| `215`, `200` (normal_1) | not read | **read** |

Every recovery §19 credits to `vertical_text` was already available. Re-scored with the
harness fixed, the extent gate is **byte-identical with the lane on and off**. The module is
kept, tested, and now defaults **OFF**; it earns its place only against an OCR endpoint that
cannot be told to try orientations.

### 20.2 What the honest numbers are

Every extent-gate figure in §13–§19 was measured against an OCR configured worse than the
product's. Re-run with `orientations="0,90,270"`:

| pair | §19 claimed | **production OCR** |
|---|---|---|
| complex_drawing_1 | 65.3% | 65.3% |
| complex_drawing_2 | 78.8% | 78.8% |
| easy_drawing_1 | no plate | no plate |
| **normaldrawing_1** | **8.3%** (1150 × 550) | **95.6%** (51 × 40) |
| **normaldrawing_2** | 90.2% | **99.1%** (20 × 2) |

**The headline result of §19 does not survive.** `1150 × 550` was an artifact of a degraded
OCR returning 30 regions, four of which this lane happened to curate. Production returns 42
regions — including the correct 550, 215 and 200 — and the binding then picks **51 × 40**
from a stock-angle callout (`L 57×40`, §15's failure mode in a new disguise).

### 20.3 The finding that replaces it

**The extent binding gets WORSE when handed more, and more correct, OCR.** 30 regions → 14%
error; 42 regions including the true height → 96% error. That is not a reading problem and
no OCR change will fix it: `bind_plate_extent` is being out-voted by callouts as the region
count rises, and the `_wxh_callout` guard added in §17.2 does not catch `L 57×40` because
production's OCR tokenises it differently.

That is the defect worth chasing, and it was invisible for as long as the gate ran against a
thinner OCR.

### 20.4 What this says about the method

Three things, recorded because the error was cheap to make and expensive to believe:

1. **A harness must be configured like the product it measures.** The gate was written to be
   independent of the API, and in gaining that independence it silently dropped a parameter
   the API always sends.
2. **The lane looked like it worked.** It recovered exactly the numbers a human could see on
   the page, with a principled accept rule and 21 passing tests. None of that was evidence
   that the pipeline needed it.
3. **The check that caught it was asking where the numbers come from.** Nothing in the test
   suite could have — every test was consistent with the harness, and the harness was wrong.

`ink_extent_gate.py` now sends the production orientations and says why in a comment, so the
next reading of this corpus starts from what the product actually sees.

---

## 21. The five drawings through the real container — 0/5 → 4/5, and two defects only this run could find

Everything before §20 was measured in-process against a hand-built harness. This is the
`shinrai-factory-cad` stack: `POST /jobs` with the PDF, poll, read back what the operator
sees. API, always-emit gates, deterministic lane, **compile** and **render** sidecars all
real; VLM, ingest, Spark and Unlimited-OCR down, so the vision fallback cannot run.

Rebuilt from today's tree with `FACTORY_DIRECT_OCR_URL=http://host.docker.internal:8829/ocr`
and `FACTORY_DIRECT_OCR_ORIENTATIONS=0,90,270` — both now wired in
`deploy/product/docker-compose.factory-cad.yml`, empty by default.

### 21.1 First run: 0/5, and it contradicted the in-process claim

| pair | status | result |
|---|---|---|
| complex_1, complex_2, easy_1 | **failed** in ~5 s | `pipeline_failed: Server disconnected without sending a response.` |
| normaldrawing_1, normaldrawing_2 | **needs_clarify** | an IR with a real plate, and **no artifacts at all** |

§18 claimed "0/5 → 4/5 build a solid" from an in-process probe. The container said **0/5**.

### 21.2 Defect one — a fail-soft path that was not fail-soft

`_render_pdf_pages_for_job` catches `(ConnectError, ConnectTimeout, ReadError)`. The ingest
sidecar is down; for two drawings that raised `ConnectError` and fell back to local
pypdfium2, and for the other three it raised **`RemoteProtocolError`**, which went straight
past the fallback and killed the job.

Now `except httpx.TransportError` — the base class. Every transport failure means the same
thing here (the sidecar did not answer), which is what the docstring already promised.

The error message named neither the call nor the line, so the traceback is now logged; that
alone cost two container rebuilds to find.

### 21.3 Defect two — always-emit never reached the path users use

The upload path promotes to CAD only through one condition, and it required verify to pass
**and no clarify at all**:

```python
if job.ir and vr.get("ok") and not job.clarify and not job.blocking_clarify_codes:
    await _finalize_job_from_ir_inplace(...)
```

`_finalize_job_from_ir_inplace` is where §18 implemented always-emit — so **every job with an
open question still stopped with no geometry.** `/jobs/from-ir` got the directive; `/jobs`
did not.

**And the smoke passed 13/13 because it tested `/jobs/from-ir`.** The path that was easy to
test was tested; the path users actually use was not. That is the whole lesson of this
section, and it is the same shape as §20: the instrument agreed with itself.

### 21.4 Second run: 4/5 with a full artifact set

| pair | status | readiness | plate w × h × t | artifacts | worklist |
|---|---|---|---|---|---|
| complex_drawing_1 | **ready** | review_required | **660** × 350 | scad·stl·step·dxf | dimension_mismatch, degraded_flat_plate |
| complex_drawing_2 | needs_clarify | review_required | — | — | **multi_part_drawing, no_entities** |
| easy_drawing_1 | **ready** | review_required | 282 × 230 × 8 | scad·stl·step·dxf | dimension_mismatch |
| normaldrawing_1 | **ready** | review_required | 576 × 551 | scad·stl·step·dxf | dimension_mismatch |
| normaldrawing_2 | **ready** | review_required | 702 × 94 × 2 | scad·stl·step·dxf | dimension_mismatch |

**4/5 emit SCAD, STL, STEP and DXF.** Not one is `quote_ready`; every one carries a named
defect. The fifth is refused **correctly** — `no_entities` is in `NO_GEOMETRY_CODES`, so the
honest boundary of §18.4 is doing its job on a real drawing rather than a fixture.

`complex_drawing_1` reads its width as **660, exactly right** (truth 660 × 495).

### 21.5 What it does not show

Accuracy. None of these would pass the 2 % gate: 576 × 551 for a part the drawing dimensions
1150 × 550, 282 × 230 for a 186 × 80 part. The directive was never about accuracy — it is
about the operator having a model and a defect list instead of a refusal — and that part is
now true on the real path. The VLM was down throughout, so the vision fallback is still
unmeasured.

### 21.6 Gates

api **10/0**, always-emit smoke **13/13**, and the run above. Artifacts and the runner are in
`phase0-2026-09-05/container_run.py` and `container_run.json`.

---

## 22. Accuracy: the first customer drawing read correctly, end to end

`normaldrawing_1` now comes out of the real container as **1150 × 550 × 3.2** — every
dimension exactly as the sheet states — with SCAD, STL, STEP and DXF. It is the first
drawing in this corpus the pipeline reads right.

Five defects were fixed to get there, each found by measuring rather than reasoning.

### 22.1 The direct-OCR rescue threw away every bounding box

`direct_ocr_text` returned `"\n".join(text)`. A job rescued by direct OCR therefore reached
the pipeline with words and **no positioned regions at all** — so `positioned_linears`
yielded nothing, `bind_plate_extent` had no candidates, and the extent fell back to the two
largest linears on the sheet. That is where normaldrawing_1's **576 × 551** came from: the
R576 and R551 radii.

**Every positional lane in this report was dead in production**, because the boxes never
arrived. `ocr_pages_direct_detail` now returns text and regions; the rescue stamps both.

### 22.2 A confidence gate discarded the only real reading

Pipeline A is kept only if `pa.skipped_vlm` — that is, only if its confidence cleared
`FACTORY_PIPELINE_A_MIN_CONF`. That gate has exactly one job: decide whether a VLM call is
worth making. When the VLM then fails, it has thrown away the sheet's only deterministic
reading in favour of whatever a degraded lane can assemble.

Now a degraded VLM falls back to Pipeline A's result — but only when that result is
**grounded**, and both halves of that word are measured:

* the extent came from `ocr_positioned` or `ink_span`, not a callout. Admitting
  `ocr_callout` replaced normaldrawing_2's 702 × 94 with the `20×2` of a stock note.
* the outline came from `ink_faces` or `vector`, not the `contour` blob-tracing fallback.
  Admitting `contour` replaced complex_drawing_1's correct **660** with 190 × 229.

### 22.3 A W×H callout no longer wins by default

`_plate_dims` took the callout and **returned** — the positioned binding was consulted only
when no `W×H` existed anywhere in the text. Not a comparison; a race the callout always won,
which is why better OCR made the answer worse: it reads more of a sheet's handwritten stock
notes. A callout that reads like an outline statement (a label, a material, a gauge beside
it) still wins; a bare one that contradicts the bands by more than a factor no longer does.

### 22.4 The gauge is legible, but only to a crop

`材 料：3.2t` never appears in a whole-page read **at any resolution** — measured at 200,
300 and 400 dpi. Raising the global DPI is not the answer and makes things worse:
complex_drawing_1 loses its `660` at 300, and normaldrawing_1 fails outright at 400
(14612 × 10378). What the page-level pass lacks is not pixels but PROPORTION.

Cropped to its own title block and enlarged 4×, the same service returns `3,21`.
`material_reread` finds the block by its FURNITURE — `量：3枚`, `備考` — because the material
line itself comes back `178：係`, label and gauge together, unrecognisable. The gauge is then
read by `harvest_sheet_thickness` first, and only failing that by a bare-number fallback
that accepts **decimals which land on a stock gauge**: 3.2 is stock, the `3` of `3枚` is not
(6.7 % away, outside the 4 % snap), and `No1` is an integer and refused outright.

Measured on all five: **2 correct (easy_drawing_1 8.0, matching its STL exactly;
normaldrawing_1 3.2), 3 abstained, 0 wrong.**

### 22.5 Two interaction bugs the end-to-end run caught

**The gauge undid the callout fix.** The first wiring appended `t=3.2` to `ocr_text` — and
`_wxh_has_outline_context` reads a 40-character window for exactly that pattern. The
appended token manufactured outline context for the stock-note callout, and the plate went
straight back to 51 × 40. The gauge is now threaded as a VALUE through
`ir_from_constraints` → `_plate_ir_from_graph` → `_plate_dims`.

**The crop landed nowhere in the container.** `_units_per_px(image_path)` measures the
convention from the UPLOADED file — a PDF, so 72/200 — while the direct-OCR regions are in
the RENDERED PAGE's pixels. The boxes were scaled by 2.78 and the crop missed the sheet.
Both re-read lanes now measure the convention from `selected_pages[0]`, the page the OCR
actually read. Locally this was invisible: the harness passes the PNG.

### 22.6 Where accuracy stands

| pair | the drawing states | emitted | |
|---|---|---|---|
| **normaldrawing_1** | **1150 × 550 × 3.2** | **1150 × 550 × 3.2** | **exact** |
| complex_drawing_1 | 660 × 495 × 6 | **660** × 350 | width exact |
| easy_drawing_1 | 186 × 80 × **8** | 282 × 230 × **8** | gauge exact |
| normaldrawing_2 | 762 × 220 | 702 × 94 × 2 | wrong |
| complex_drawing_2 | 600 × 480 | refused | `multi_part_drawing`, `no_entities` |

4/5 emit SCAD + STL + STEP + DXF; none is `quote_ready`; each carries its defects.

**This is not "good accuracy" yet** — one drawing of five is right. What changed is that the
readings are now GROUNDED: the numbers that are right are right because they were read from
where they sit on the page, and the ones that are wrong are wrong for reasons that are
visible in the record rather than lost in a fallback.

The remaining errors have one shared cause, already diagnosed in §19.1: **the ink-face lane
finds the correct part on 1 of 5 sheets**, because this corpus is faint faxes with no line
weight hierarchy. complex_drawing_1 and normaldrawing_2 have no face, so they have no
positions, so nothing above can help them.

### 22.7 Gates

kernel **646 / 1** · vision **453 / 3** (+12) · eval **42 / 0** · api **10 / 0** — every
failure pre-existing. Runner and results: `phase0-2026-09-05/container_run*.json`.

---

## 23. The outline lane: three premises measured, none good enough to build on

§22.6 named the blocker — the ink-face lane finds the correct part on 1 of 5 sheets — and
the obvious next move is a lane built on a different premise. Before building one,
`phase0-2026-09-05/outline_survey.py` measured three against the customer solids. Scoring is
the outline's ASPECT against the STL's, which is scale-free and so tests the SHAPE without
depending on any number being read.

| pair | truth | A face | B spans | C ruled | ruled lines found |
|---|---|---|---|---|---|
| complex_drawing_1 | 1.333 | — | — | 2.476 | 13 h, 16 v |
| complex_drawing_2 | 1.250 | — | **1.414** | 0.920 | 26 h, 17 v |
| easy_drawing_1 | 2.325 | 0.953 | — | 0.826 | 27 h, 14 v |
| normaldrawing_1 | 1.917 | 2.237 | — | 1.618 | 21 h, 11 v |
| normaldrawing_2 | 3.462 | — | — | — | 2 h, 3 v |

**A: 0/5 · B: 1/5 · C: 0/5.** None of them is a foundation.

### 23.1 What the numbers say about each

**A — the largest face thick strokes enclose.** Fails for the reason §19.1 established: no
line-weight hierarchy on a fax. Note it scores 0/5 even though it produces the *correct
extent* on normaldrawing_1 — see §23.2.

**B — the rectangle the outermost dimension lines bound.** The most principled of the three:
a dimension's extension lines terminate ON the part's edges, so two perpendicular spans
bound it by construction. It is right where it fires, and it barely fires —
`detect_dimension_lines` returns 0 spans on three of five sheets and 1 on a fourth. **B is
blocked by the span DETECTOR, not by its premise**, which makes it the most tractable target
here rather than a dead end.

**C — the largest rectangle whose four sides are inked.** There is plenty of structure to
work with — 13–27 horizontal and 11–17 vertical ruled lines on four of five sheets — and the
rectangle it picks is still wrong. On a drawing whose dimension chains are themselves long
ruled lines, "biggest inked rectangle" describes a dimension frame at least as often as a
part. normaldrawing_2 has almost no long lines at all (2 h, 3 v).

### 23.2 A flaw in this survey, stated because it changes one row

normaldrawing_1's truth aspect here is 1.917, from an STL of 1150 × 600. §17.5 established
that this STL is **not the part the drawing dimensions** — it is 191 mm deep with a 1.5 %
bounding-box fill, against a 3.2 t sheet. The drawing states 1150 × 550, an aspect of 2.09,
and lane A proposes 2.237 — 7 % off the DRAWING and 17 % off the STL. So A's failure on that
row is partly an artefact of scoring against the wrong solid.

That does not rescue the result: A is still wrong on the other four.

### 23.3 Why this stops here rather than continuing

Five pairs, and two of them (§17.5, §21.4) have STLs that do not describe their drawing. That
is not enough ground truth to choose between outline premises, let alone tune one — and this
session already produced one lane, `vertical_text` (§19, §20), that was principled, tested,
and solving a problem that did not exist. Building a fourth premise against this corpus is
the same bet with a bigger stake.

**What would unblock it:** the 15–20 verified drawing+STL pairs of
`CUSTOMER-STL-PAIRS-REQUEST-2026-09-05.md`, which is drafted and waiting. With that corpus,
premise B is the one to pursue — its premise is sound and only its detector is weak, which
is a bounded problem with a clear success measure.

---

## 24. `detect_dimension_lines`: the premise was sound, the input was empty

§23 found premise B — the rectangle the outermost dimension lines bound — right where it
fires and firing almost nowhere. This is why.

### 24.1 The lane was handed a blank image

The detector searches the ink that `ink_faces.thick_ink` classed as THIN. That is the same
weight split §19.1 showed does not exist on a fax, and the numbers are stark
(`phase0-2026-09-05/dimline_probe.py`):

| pair | ink % of page | **thin %** | dims from thin | dims from full ink |
|---|---|---|---|---|
| **normaldrawing_1** | 4.69 % | **0.00 %** | 0 | 35 x, 47 y |
| complex_drawing_1 | 3.69 % | 0.19 % | 0 | 31 x, 24 y |
| normaldrawing_2 | 2.33 % | 0.26 % | 0 | 6 x, 5 y |
| complex_drawing_2 | 5.59 % | 0.93 % | 1 x, 7 y | 107 x, 78 y |
| easy_drawing_1 | 3.98 % | 1.32 % | 1 x, 0 y | 11 x, 16 y |

**normaldrawing_1's thin mask is 0.00 % of the page.** The lane was not failing to find
dimension lines; it was being handed an empty image and correctly finding nothing in it.

### 24.2 The fallback, and the guard it needed

When the thin pass returns fewer than `MIN_THIN_LINES` (2 — one per axis is the minimum
that can bound a rectangle), the same logic runs again on all the ink. It can only ever
ADD, because it runs only where the current lane returns nothing.

That immediately breaks something real, and the repo already had a test for it:
`test_thick_outline_edges_are_never_dimension_lines`. A rectangle's four edges each have a
perpendicular run at both ends, so on full ink the part's own outline reads as four
dimension lines.

The discriminator is the drafting convention, and it is visible in this file's own fixture:
**an extension line CROSSES its dimension line; a part's corner terminates at it.** The
width dimension sits at y=640 with extension lines spanning 610–660 — crossed. The part's
top edge at y=200 has sides spanning 200–600 — they reach it and go one way only. So the
full-ink pass requires crossing (`_crosses`), while the thin pass keeps `_touches` exactly
as it was: a drawing whose weights do separate behaves identically to before.

### 24.3 What it measures

| pair | before | after | mask |
|---|---|---|---|
| complex_drawing_1 | 0 x, 0 y | **12 x, 14 y** | fallback |
| complex_drawing_2 | 1 x, 7 y | 1 x, 7 y | thin (unchanged) |
| easy_drawing_1 | 1 x, 0 y | **7 x, 6 y** | fallback |
| normaldrawing_1 | 0 x, 0 y | **13 x, 16 y** | fallback |
| normaldrawing_2 | 0 x, 0 y | **1 x, 1 y** | fallback |

**Pages with a span on BOTH axes: 1/5 → 5/5.** The crossing requirement cuts the raw counts
(31 → 12, 35 → 13) while keeping both axes everywhere, which is what a stricter and more
principled test should do.

### 24.4 What is NOT yet measured

**The end-to-end effect.** The host OCR service went down mid-session and has not come back,
so neither `ink_extent_gate.py` nor the container run could be re-run. Spans feed
`bind_spans` → scale → extent, and more spans could yield a worse scale as easily as a
better one — §20 is the standing reminder that a lane which looks right and measures
nothing is the failure mode of this work.

So this section claims exactly one thing: **the detector now has input to work on, on 5
sheets instead of 1.** Whether that improves the extent is the next measurement, and it is
blocked on the OCR service rather than on the code.

### 24.5 Gates

vision **457 / 3** (+4 tests) · kernel **646 / 1** — every failure pre-existing. The new
tests pin the fax case, the part-edge refusal under the fallback, that a well-weighted
drawing never reaches the fallback, and that a page of nothing but a rectangle still yields
nothing.

---

## 25. The dimension-line fix, measured: capability restored, accuracy unchanged

§24 landed the full-ink fallback with the end-to-end effect unmeasured, because the OCR
service was down. It came back; here is what it does.

### 25.1 The first run made things worse, and said why

| pair | before §24 | with the fallback |
|---|---|---|
| complex_drawing_1 | 65.3 % | **44.1 %** |
| **normaldrawing_1** | **8.3 %** (1150 × 550) | **71.7 %** (475 × 170) |

The exact risk §24.4 named. The trace is unambiguous:

```
width : 475.0  source='ink_span_full'
height: 169.6  source='cv'   notes: height_rejected_vs_scale:550.0_vs_169.6
```

A fallback span bound the chain term `475` to a span whose ends matched the outline's
edges, overruling the band's correct 1150 — and the scale that followed then made §17.3's
gross-disagreement gate throw away the correct 550 as well. **One weak span cost both axes.**

### 25.2 Ranking was not enough — the assignment never reaches the resolver

The obvious fix, giving fallback spans a lower `_EVIDENCE_RANK`, changed nothing: the
span-edge rule in `bind_plate_extent` **assigns** `width`/`height` directly, and an
assignment never reaches the resolver where rank would have had its say. Demoting the
source alone took normaldrawing_1 from wrong to *no plate at all*.

So the power is now split at the point of use:

* an unverified span may **fill** an axis, never **replace** what a band read;
* it may set the **scale** only when neither axis was read — which is complex_drawing_1's
  case, and is what its 44.1 % came from.

### 25.3 What it actually measures

Extent gate, and the container end to end:

| pair | extent gate | container plate |
|---|---|---|
| complex_drawing_1 | 65.3 % | 660 × 350 |
| complex_drawing_2 | 78.8 % | refused (`multi_part_drawing`, `no_entities`) |
| easy_drawing_1 | no plate | 282 × 230 × 8 |
| **normaldrawing_1** | **8.3 %** | **1150 × 550 × 3.2** |
| normaldrawing_2 | 86.8 % | 702 × 94 × 2 |

**4/5 emit SCAD + STL + STEP + DXF — identical to before §24.** The dimension-line fix is
**neutral end to end**: it regresses nothing and improves nothing yet.

That is the honest verdict, and it is worth stating plainly rather than dressing up. What
§24 bought is capability, not accuracy: spans exist on 5 sheets instead of 1, and premise B
of §23 — the one premise whose logic was sound and whose detector was starved — now has
input. Whether that premise pays is the next question, and it needs the corpus §23.3 asks
for, not another pass over these five.

Cost noted: normaldrawing_1's job went from ~80 s to 122 s, and its record grew enough that
polling `GET /jobs/{id}` can exceed a 60 s read timeout. That is the trace carrying 80-odd
spans; the runner now retries a slow poll instead of treating it as a failed job.

### 25.4 A detour worth recording

The container read 0/5 for one run, and none of it was the code: the OCR service came back
from its outage bound only to `192.168.2.69`, so `host.docker.internal:8829` — reachable
from the container earlier the same day — no longer was. The direct-OCR rescue failed
instantly, silently, into its own fail-soft `except`, and every job lost its regions. The
fix was the container's URL, not a line of Python.

Twice now (§21.2, here) a lane's fail-soft silence has cost a debugging cycle. Fail-soft is
right — a rescue that raises turns a degraded job into a failed one — but the note it
leaves needs to say which endpoint and which error, not nothing at all.

### 25.5 Gates

vision **457 / 3** (+4) · kernel **646 / 1** · eval **42 / 0** · api **10 / 0** — every
failure pre-existing.

---

## 26. A rescue that gives up now says which endpoint and which error

Twice in one day a fail-soft rescue returned its empty value in silence and cost a
debugging cycle:

* **§21.2** — the ingest sidecar accepted the connection and dropped it, raising
  `RemoteProtocolError` past a catch that listed three other transport errors. Three of five
  drawings died in ~5 s with *"Server disconnected without sending a response"* and no
  indication which call had made it. Two container rebuilds to find.
* **§25.4** — the OCR service came back from an outage bound only to `192.168.2.69`, so
  `host.docker.internal:8829`, reachable from the container earlier the same day, no longer
  was. Every job silently lost its regions and the container read **0/5**. The fix was one
  URL.

Catching broadly is right here — a rescue that raises turns a degraded job into a failed
one. Returning in silence is not.

### 26.1 What it does

`vision/rescue_log.py`. `note_rescue_failure(lane, endpoint, exc)` reports the first of each
distinct `(lane, endpoint, error type)` in full and counts the repeats, reporting again at
10, 100 and 1000. So a page whose forty crops all fail costs two lines, not forty —
`material_reread` and `callout_reread` issue one call per region, which is why a bare
`print` was not enough.

Reproducing §25.4's exact failure now gives:

```
[factory] direct_ocr: giving up on http://host.docker.internal:8829/ocr
          — ConnectError: [Errno 11001] getaddrinfo failed
```

`rescue_failures()` returns the same as data, for a caller that wants it on the job record.

### 26.2 Where it is wired

| lane | what was silent |
|---|---|
| `factory_ocr.direct_ocr_text` / `direct_ocr_items` | the direct-OCR rescue — §25.4's failure |
| `factory_ocr` Unlimited-OCR and Qwen doc lanes | both doc lanes |
| `callout_reread.ocr_crop_reader` | one call per callout |
| `vertical_text.rotated_crop_reader` | one call per tall region |
| `material_reread.zoomed_crop_reader` | the title-block re-read |
| all three crop readers | the page they could not even open |

The healthy path is unchanged and stays quiet: with the working URL the same call returns
145 chars and 42 regions with `rescue_failures() == []`.

### 26.3 The one property that matters most

**The reporter can never become the failure.** It runs inside an `except`, so if it raised
it would take down the job the catch exists to protect — its own body is wrapped, and a test
passes it an exception whose `__str__` raises to prove it.

### 26.4 Gates

vision **466 / 3** (+9 tests) · kernel **646 / 1** · eval **42 / 0** · api **10 / 0** —
every failure pre-existing.

---

## 27. The real Qwen3.5-9B, on the H200's CPU — and the STL gate opens: 1/5

The vision lane had never been exercised. It now has been, with the **approved weights**,
and `complex_drawing_1` comes out **exactly right**.

### 27.1 A correction: the server was reachable all along

Every "the box is unreachable" statement earlier in this report was wrong. `ssh h200`
failed only because the config lives at `~/.ssh/config.txt`, not `~/.ssh/config` — and
`192.168.2.69`, the host this report has been calling "the LAN OCR machine", **is**
`hcd-dept-h200`. The OCR was running on the server the whole time.

On it, already: `Qwen3.5-9B-Q4_K_M.gguf` (5.68 GB), `mmproj-F16.gguf`, `~/llamacpp/llama-server`,
`~/cudalibs`, `gpurun` — 128 cores and 1 TB of RAM.

### 27.2 Why CPU, and `ops/h200-start-qwen9b-cpu.sh`

`gpurun --status`: **0.1 GPU-h remaining** of a 90 GPU-h weekly quota. The existing
`h200-start-qwen9b-8009.sh` runs under `gpurun`, so with the budget spent the vision lane
has nowhere to go — and the tempting alternative, running the model on the laptop, is worse
in every way: that machine has no NVIDIA GPU at all.

So the same approved weights, on the CPU of the machine that already holds them. Each
difference from the GPU script is deliberate: no `gpurun` (a CPU run must not hold or bill
an allocation), `-ngl 0` rather than asking for 999 and being refused, `--host` because the
Factory container runs on another machine, and — the one that matters — **the GPU script's
"no usable GPU found" assertion is inverted**. There it is fatal, because it means an
allocation is quietly serving from CPU at ~60× the cost. Here it is simply true.

Measured: healthy in 9 s, ~286 tok/s prefill, **94 s for one vision call** on a
4015-token prompt. Timeouts were set from that: `FACTORY_VISION_TIMEOUT` 300 → 1800,
`FACTORY_PIPELINE_TIMEOUT` 1800 → 5400.

### 27.3 Two gates stood between the model and the pipeline

**The model was live and the pipeline still never called it.** The first run finished in
four minutes with the server logging nothing, and the job record explained it:
`vision_degraded: True`, `pipeline_a_preferred_over_degraded_vlm: True` — §22.2's fallback
was catching a VLM that had never been tried.

`extract_sketch_qwen9b` asks `ensure_factory_vlm_ready()` first, and that returns
`spark_token_missing` whenever a Spark base URL is set. Its own docstring says a legacy
non-Spark URL like `:8009` should return `spark_ensure_skipped` — but only when the base URL
is **unset**, and the compose could not express that:

```yaml
FACTORY_SPARK_URL: ${FACTORY_SPARK_URL:-http://host.docker.internal:8900}
```

`${VAR:-default}` substitutes the default for an EMPTY value as well as an unset one, so
**Spark could never be turned off by configuration**. It has to be, because the same weights
also run behind a plain llama-server. Changed to `${VAR-default}`; the gate then returns
`(True, 'spark_ensure_skipped')` and the call goes out.

### 27.4 What the VLM does, against the STL

| pair | without VLM | **with Qwen3.5-9B** | STL truth | error |
|---|---|---|---|---|
| **complex_drawing_1** | 660 × 350 | **660 × 495 × 6** | 660 × 495 × 6 | **0.0 % — EXACT** |
| easy_drawing_1 | 282 × 230 × 8 | 72 × 54 × 8 | 186 × 80 × 8 | 61.3 % (was 187 %) |
| normaldrawing_1 | 1150 × 550 × 3.2 | 1150 × 550 × 3.2 | *see §17.5* | exact vs the drawing |
| normaldrawing_2 | 702 × 94 | 110 × 110 × 2 | 762 × 220 | 89.6 % (was 57 %) |
| complex_drawing_2 | refused | refused | 600 × 480 | — |

**The STL gate is 1/5, from 0/5.** Two pairs improved — one of them to nothing — one
regressed, one held, one still refuses.

That the pair which passes is `complex_drawing_1` is not luck: §21 established it is the
only sheet in this corpus whose STL is a flat plate at all (bbox fill 0.991), and §19.1
established it is one of the four the deterministic lane cannot read, having no part face.
It is exactly the case the VLM exists for, and the VLM got it exactly right — including the
6 mm gauge.

normaldrawing_1 is unchanged because §22.2's preference keeps Pipeline A's grounded read,
which is already what the drawing states.

### 27.5 What this does not settle

`normaldrawing_2` got worse, and one pair moving each way on a corpus of five is not a
verdict on the VLM — it is two data points. §23.3 stands.

And this is CPU inference: 160–250 s per job against the H200's GPU, which is the
configuration the product ships. Nothing here measures production latency.

---

## 28. Why the drawings are not "proper": holes are invented, and now we can prove it

The extent is sometimes right (§27: complex_drawing_1 exact). The holes never are. This
section is the measured answer to why, and it ends with the instrument that was missing.

### 28.1 The holes in every emitted model are synthetic

Read the coordinates the pipeline actually produced (§27's run):

| pair | plate | holes emitted | what the numbers are |
|---|---|---|---|
| easy_drawing_1 | 72 × 54 | 4 at `y=27.0`, `x=8, 26.7, 45.3, 64` | **y is exactly height/2; x is evenly spaced** |
| normaldrawing_1 | 1150 × 550 | 1 at `x=575.0` | **exactly width/2** |
| normaldrawing_2 | 110 × 110 | 1 at `(351, 47)` | **outside the plate** |
| complex_drawing_1 | 495 × 660 | **0** | 8 hole dimensions reference features that do not exist |

Those are not readings. Three separate fallbacks invent them:

* `extract_sketch.py:541` — *"place them evenly along the plate midline"*
* `cad_j_repair.py:116` — *"a single row of N holes centered along plate midline"*
* `hole_normalize.py:70,96` — even midline spacing, and snapping off-plate holes onto it

**Nothing is hidden or wrongly hardcoded**: each is deliberate, documented, and raises a
`hole_position` clarify. And every job above carries its defect — `feature_count_underfit`,
`holes_off_plate`, `dimension_mismatch`. The pipeline is not lying about what it produced.
It simply cannot do better, and the reason is §28.2.

### 28.2 No lane can read a hole on this corpus — measured, not assumed

| lane | result |
|---|---|
| `circles.detect_circles` (Hough) | **0 circles** on all five sheets |
| `hole_symbols` (template match) | over-detects 3–13× (33/23/117 against ~19/4/9) |
| `hole_symbols` score threshold | **no gap**: at the true count the score step is 0.003–0.015, inside the noise |
| `hole_symbols` best-N vs truth | **2 of 17** and 7 of 21 within 5 % of the plate; median miss 8–11 % |
| `ink_holes` | needs a part face; four of five sheets have none (§19.1) |
| callout counts `n-φD` | **0 on four of five** — the OCR returns a bare `M10`, never its handwritten `3-` |
| zoomed callout re-read | recovers the `4-` on one of two M10 regions |
| **Qwen3.5-9B** | reads the sheet's overall extents EXACTLY (§27) and cannot place a hole: asked for a list it argues with itself — *"Actually, let's go zone by zone"*, *"Wait — let's read dimensions from bottom up"* — and never lands one |

That is every hole lane this pipeline has. The extent is a global property a VLM can see at
a glance; a hole position is a local measurement none of these lanes can make on a faint fax.

### 28.3 The instrument that was missing: `eval/stl_holes.py`

Every lane above was **unfalsifiable** until now — judgeable only by whether its output
looked plausible, which is how this project twice built something principled that did
nothing (§19→§20).

The customer's own solid knows. On a plate, facets whose normals are perpendicular to the
thickness axis are its walls: the outer boundary plus one closed loop per bore. Cluster
those, drop the outline, and the rest is a hole list.

```
complex_drawing_1   plate 495x660x6    17 holes   d=10.5 and d=8.5
easy_drawing_1      plate 186x80x8     21 holes   d=5.0, 8.5, 5.2, 3.0
complex_drawing_2 / normaldrawing_1 / normaldrawing_2   refused: not_plate_like
```

**10.5 mm is the drill for M10 and 8.5 mm the drill for M8** — exactly the callouts on
complex_drawing_1's sheet. This is real ground truth, and it arrives with the right refusal
built in: the three solids §21 showed are not flat plates (bbox fill 0.015–0.141) are
declined rather than mis-measured.

It is what turned "hole_symbols over-detects" into "hole_symbols best-N is 2 of 17".

### 28.4 What would actually work, and what would not

**Not** another pass over these five. Every available lane is now measured and refuted, and
tuning one against 2 valid pairs is the §20 mistake with more steps.

The untested lane with a real premise is the one §24 just unblocked: **hole positions sit at
dimension-chain junctions**, and dimension spans now exist on 5/5 sheets instead of 1/5.
normaldrawing_1's chain reads `100 | 475 | 475 | 100` across and `550 / 200 / 50` down — the
hole centres are at those intersections. That is a geometric construction from evidence the
detector now supplies, and `stl_holes.py` can finally score it.

It needs the corpus of §23.3 to be worth building: two plate-like pairs cannot validate a
hole lane any more than five could choose an outline premise.

---

## 29. The gate was scoring the reader against the wrong solids — and the reader was being thrown away

2026-09-07, GPU quota reset, Qwen3.5-9B on an H200 GPU at ~0.5 s a call instead of 94 s
on CPU. Two findings, either of which alone would have explained "0/5".

### 29.1 Three of the five STLs are not the part on the sheet

§28 ended by asking for more pairs. Before asking again, I read the five drawings.

| sheet | what the DRAWING says | the STL | what the STL actually is |
|---|---|---|---|
| complex_drawing_1 | 495 × 660 × t6 | 660 × 495 × 6 | **the part** ✅ |
| complex_drawing_2 | 500 × 480 × t2.0 (+3 brackets) | 600 × 480 × 15 | the **formed** panel |
| easy_drawing_1 | 80 × 80 × t8 (sheet 1/6), 72 × 54 × t8 (sheet 6/6) | 186 × 80 × 8 | a part on one of the **four sheets we were never sent** |
| normaldrawing_1 | 1150 × 551 × 3.2t | 1150 × 600 × 191 | the **welded assembly** — this plate plus the `[ 57×50×100 ×3` and `L 57×40 ×1` written at the foot of the sheet |
| normaldrawing_2 | ① 110 × 110 × t1.6 … ⑤ 角パイプ 16×16×**760** | 761.6 × 220 × 19.2 | the **packed run** — the 761.6 is part ⑤'s 760 mm tube |

Only complex_drawing_1 is a flat plate whose solid is the drawn part. **A correct reading
of the other four scores as a failure against those solids**, which is what the STL gate
has been reporting since 2026-09-04. `eval/corpus/drawing_truth.json` is now the answer
key — what the sheets say, read off them — and `stl_ground_truth` stays the gate only
where `stl_matches_sheet` is true.

Against that key the Qwen3.5-9B reads **6 of 7 pages exactly**: 495 × 660 × 6, 80 × 80 × 8,
72 × 54 × 8, 1150 × 551 × 3.2, 110 × 110 × 1.6, 90 × 90 × 1.6, and complex_drawing_2's
panel at 500 × 490 × 2.0 against a printed 480.

### 29.2 The pipeline was discarding that reading, three ways

Every sheet still came out wrong end to end — **0 of 7 pages** — because the reading never
survived to the model.

**The default backend is `gemma`,** which is not running. `FACTORY_VISION_BACKEND` defaults
to the 26B in code and to `qwen9b` only in the compose file, so an in-process or
differently-configured run silently never called the vision model at all.

**A dangling reference annihilated the whole reading.** `SketchIR.validate_references`
raises on an op naming a profile that does not exist, and the model — asked for a JSON
graph — occasionally names `bc1` or `cutout1` in `ops` without declaring it. easy_drawing_1
and complex_drawing_2 were lost entirely to that, and the OCR guess shipped in their place
(282 × 80 for an 80 × 80 flange). `_scrub_invalid_geometry` now binds an **add** to the one
profile it can only have meant and drops it when that is a guess. A **cut** is never
rebound: its profile is the shape being removed, so binding it to the body it came out of
subtracts the part from itself — which is exactly how complex_drawing_2's two window
cutouts turned a 500 × 480 panel into nothing.

**A rank-1 guess overwrote a rank-5 reading.** `merge._apply_ocr_to_ir` wrote "the two
largest linears on the sheet" straight into the rect. The resolver ranks `extent_guess` at
the bottom for exactly this reason, but the degraded path never reaches the resolver, so
the overwrite was final. complex_drawing_1 arrived carrying `plate.w = 495 (vlm)` and
`plate.h = 660 (vlm)` and shipped **2370 × 2162.5** — two OCR misreads of `(237)` and
`62.5`. The merge now asks the same rank table before writing, and puts the reading on the
ballot when the caller declares where it came from.

**Result, same corpus, against what the drawings say:**

```
                       before        after
complex_drawing_1   2370 x 2162.5   660 x 495   EXACT
complex_drawing_2   (no geometry)   100 x 100   a bracket, not the panel
easy_drawing_1 p0     282 x 80       80 x 80    EXACT
easy_drawing_1 p1   (no geometry)    72 x 54    EXACT
normaldrawing_1     1150 x 576      1150 x 550  0.2 % (sheet prints 551)
normaldrawing_2 p0   2018 x 702      110 x 110  EXACT
normaldrawing_2 p1     70 x 32       130 x 130  a VLM misread of 20|70|20
                    ---------       ---------
                        0 / 7           5 / 7
```

and **7 of 7 pages now emit a solid**: complex_drawing_1 at 660 × 495 × 6, volume
1,960,200 mm³ — the plate exactly.

### 29.3 Holes: the bolt circle is a reading; the rest are refuted

The model had already read easy_drawing_1's bolt circle exactly — `{pcd: 85, count: 4,
hole_dia: 8}`, linked to the sheet's own `P.C.D85` — and `expand_pattern_features` refused
it as `bolt_circle_outside`, correctly: at the model's default start angle of 0° those
holes land at x = ±42.5 on a plate 40 wide. At 45° they land at ±30.05 — and the sheet
prints **60.1** twice, which is that span. A start angle is rarely dimensioned; the span
across the pattern almost always is. So a circle that does not fit is retried half a pitch
round and accepted **only if a printed dimension reproduces its span**. Four correct tapped
holes, no number invented, and the note says why: `bc1:start_angle=45_from_span_60.1`.

Every other hole lane on complex_drawing_1 is now refuted with the §28 instrument:

| lane | result |
|---|---|
| dash-dot centreline intersections | 7/10 columns — against a **7.3/10 null** from random lines of the same count |
| `hole_symbols` best-N (§28) | 2 of 17 |
| Qwen3.5-9B, plate frame given, chains explained, 2 prompts × 2 seeds | **1 of 17**, median miss 27 % of the short side |

So the positions this pipeline supplies on such a sheet are placeholders, and
`HoleFeature.position_source` now says so — `read`, `midline_default` or `snapped` —
through the IR, the STEP and the FE, instead of only in a clarify beside them. The message
changed with it: not "hole positions estimated — review" but "N hole(s) are called for but
the drawing does not locate them … PLACEHOLDERS, not readings".

### 29.4 A sheet with several parts now produces one of them, named

Two branches used to return no geometry rather than choose: a labeled multi-part sheet, and
`finalize_verified` handing two side-by-side parts to an emitter that unions them
(normaldrawing_2's 120 × 110 solid, which is neither part). Both now produce the **largest**
part — the sheet's primary subject, and the reason marker order is the wrong tiebreak:
on complex_drawing_2 it puts a 100 mm bracket ahead of the 500 × 480 panel. `multi_body`
splits on geometry, keeping genuinely multi-solid parts together: a boss is *contained* by
the face it stands on, while two parts a reader stacked on the origin are not.

### 29.5 What is still wrong

* **complex_drawing_2's main panel is in no catalog** — the ①②③ markers are on the
  brackets and the panel carries none, so "largest labeled part" cannot reach it.
* **normaldrawing_2 sheet 2 reads 130 × 130** where the chain is 20 | 70 | 20 = 110. The
  chain is on the sheet and its sum contradicts the overall; nothing cross-checks that yet.
* **Hole positions on a handwritten fax remain unreadable** by any lane measured. That is
  a finding, not a gap to tune: the honest output is the plate, the callout list, and a
  clarify saying so.

**Gates:** kernel 664/1 (the one pre-existing `test_parse_ocr_phi_misread_as_o_space`) ·
vision 466/3 (all three pre-existing, verified against a clean worktree at HEAD) ·
7/7 solids emitted.

---

## 30. The chain cross-check — and the last two extents

§29.5 listed three things still wrong. Two of them are now closed, and the extent gate
against what the drawings say reads **7 of 7**.

### 30.1 A drawing states every overall twice

Once as the overall, once as a run of segments that adds up to it. Nothing here was
reading the second one. `kernel/factory_kernel/dimension_chain.py` does.

The hard part is not summing — it is knowing which numbers are a chain. Collinear numbers
are ordinary on a busy sheet and most mean nothing together: complex_drawing_1's shared
rows sum to 158, 375, 2513, 285 and 71. Take a sum on faith and the reading gets **worse**
— that sheet's 495 is correct today and a naive rule would replace it with 375.

So a run has to earn the name. On a real chain the label for segment *vᵢ* sits between the
two ticks bounding it, so consecutive labels stand (*vᵢ* + *vᵢ₊₁*)/2 mm apart. Fit one
scale to the run and that law holds or it does not:

| run | residual | |
|---|---|---|
| normaldrawing_1 `100 \| 475 \| 475 \| 100` = 1150 | **0.002** | real |
| normaldrawing_2 sheet 1 `20 \| 70 \| 20` = 110 | **0.036** | real |
| normaldrawing_2 sheet 2 `20 \| 70 \| 20` = 110 | **0.163** | real |
| complex_drawing_1 `135 \| 8 \| 2370` | 13.7 | coincidence |
| normaldrawing_2 `20 \| 30 \| 20 \| 2018` | 116 | coincidence |

Two guards decide what a valid chain may then do. It may **never overrule a number the
sheet prints** — complex_drawing_2 prints 500 *and* carries a `50 | 500 | 51` chain
summing to 601, and both are readings, so that is a finding and not an edit. And it may
not correct across an implausible ratio, which keeps complex_drawing_1's 210.8 interior
chain away from its 495 outline.

Measured across the seven pages: **one correction proposed, and it is the right one** —
normaldrawing_2 sheet 2 from 130 to 110, which is what that sheet says. Two extents
confirmed, and the other four left alone. Zero false corrections. A corrected edge parks
the superseded reading (target cleared, id suffixed) rather than deleting it, and the new
value enters as `chain_sum`, ranked beside a read callout because it is several readings
plus a geometric proof that they are consecutive segments of one span.

### 30.2 A decimal dimension is not a numbered part

complex_drawing_2 was still modelling a 100 × 100 bracket. The catalog reported **six
parts** on a sheet whose parts carry no numbers at all: the item-marker pattern
`\d{1,2}[.)、]` was matching the dimensions **31.65, 36.75, 55.1, 45.1 and 12.7** as
"31." + title "65", and the pipeline then scoped its read to one of those fragments. A
catalog entry looks the same however it was produced, so the answer looked like a part.

`(?!\d)` after the separator, plus a rule that a numbered item needs a name and not just
more digits, is the whole fix. Circled numerals need no such guard — nothing else on a
drawing is written with them, and normaldrawing_2's ①②③ are untouched. complex_drawing_2
now reads the whole sheet and comes out at **500 × 480 × 2.0**, exactly what it states.

Alongside it: a multi-part sheet only scopes to a part the ink lane can actually **locate**
on the page. Labels matched in text but placed nowhere mean the whole sheet is read, which
is the honest reading when we cannot point at the thing we would otherwise model instead.

### 30.3 Where the extents stand

| page | emitted solid | the sheet | |
|---|---|---|---|
| complex_drawing_1 | 660 × 495 × 6 | 495 × 660 × t6 | exact |
| complex_drawing_2 | 500 × 480 × 2.0 | 500 × 480 × t2.0 | exact |
| easy_drawing_1 1/6 | 80 × 80 × 8 | 80 × 80 × t8 | exact |
| easy_drawing_1 6/6 | 72 × 54 × 8 | 72 × 54 × t8 | exact |
| normaldrawing_1 | 1150 × 550 × 3.2 | 1150 × 551 × 3.2t | 0.2 % |
| normaldrawing_2 sheet 1 | 110 × 110 × 1.6 | 110 × 110 × t1.6 | exact |
| normaldrawing_2 sheet 2 | 110 × 110 × 3.0 | 110 × 110 × t3.2 | extent exact, gauge 6 % low |

**7 of 7 within 2 %, six of them exact**, from 0 of 7 at the start of the day. All seven
emit a solid. complex_drawing_1's is 660 × 495 × 6 at 1,960,200 mm³ — the plate exactly,
and it is the one pair whose customer STL is the drawn part.

### 30.4 Still open

* **normaldrawing_2 sheet 2's gauge** reads 3.0 where the sheet says t3.2. The OCR has a
  bare `3` there; a stock-gauge snap would fix it and would need to be measured before it
  is trusted, since 3.0 is a real thickness in other materials.
* **Hole positions on a handwritten fax** remain unreadable by every lane measured (§29.3).
  Unchanged, and still a finding rather than a gap to tune.
* The corpus is still 5 drawings. Every number here is measured on 7 pages.

### 30.5 Every invented position now says so

§29.3 gave holes a `position_source`, and it was covering the wrong sites. The three
fallbacks it stamped are not where most placeholder centres come from: `read` was still
being reported for the vision model's own guesses and for two kernel injections.

* **`vlm_proposed`** is new, stamped in `_normalize_vision_ir` — the one normalizer every
  vision lane shares. A centre that arrived in the model's answer is a proposal, and the
  measurement says how good: 1 hole of 17 within 2 % on complex_drawing_1, and on
  normaldrawing_1 a single hole returned at that plate's exact centre.
* **`merge`'s injected hole** — "vision missed the hole but OCR found φ" — puts it in the
  middle of the plate. The diameter there is a reading; the position never was.
* **`factory_ocr`'s fallback hole** and **`factory_designer`'s count padding** likewise.

`read` now means what it says: a printed coordinate, a chain, a pattern expanded from a
printed P.C.D, or a circle measured off the page by CV. On the current corpus that leaves
easy_drawing_1's four bolt-circle holes as the only `read` positions the pipeline claims —
which is exactly the number the evidence supports.

**Gates:** kernel 680/1 (the one pre-existing `test_parse_ocr_phi_misread_as_o_space`) ·
vision 466/3 (all pre-existing) · api 10/0 · eval 42/0 · 7/7 solids.

---

## 31. Correction: the STLs are nests, and the envelope is essentially solved

`610a38c0` (akaksingh, same day, independently) split every customer solid into connected
bodies. It corrects §29.1 in one important respect and confirms it in the rest.

**§29.1 was wrong about easy_drawing_1.** I wrote that its STL "belongs to one of the four
sheets of that six-part quotation we were never sent". It does not. Split, it is **two
bodies: 80 × 80 × 8 and 72 × 54 × 8** — exactly the two sheets we hold. A whole-file
bounding box against a nest can never match one drawing, and that is what made it look
like a different part.

| solid | bodies |
|---|---|
| complex_drawing_1 | 1 — 660 × 495 × 6 |
| complex_drawing_2 | 1 — 600 × 480 × 15 (the formed panel) |
| easy_drawing_1 | **2** — 80 × 80 × 8, 72 × 54 × 8 |
| normaldrawing_1 | **5** — 1150 × 550 × 3.2, 1150 × 51 × 40, 3 × (100 × 57 × 50) |
| normaldrawing_2 | **4** — 761.6 × 90 × 17.6, 110 × 110 × 3.2, 110 × 110 × 1.6, 12.9 × 12.9 × 3.2 |

The rest of §29.1 holds and sharpens: normaldrawing_1's extra bodies are exactly the
`[ 57×50×100 ×3` and `L 57×40 ×1` written at the foot of its own sheet, and
normaldrawing_2's are its parts ①③④ and part ⑤'s 760 mm tube. Only complex_drawing_2's
solid is still a different object — the formed panel, 15 mm deep, against a flat 2.0 mm
sheet. `drawing_truth.json` is corrected accordingly, including **normaldrawing_1's height:
550, not 551** — the 551 printed on that sheet is the R551 arc label, and the customer's
own plate body settles it.

### 31.1 The real scoreboard

Scoring our seven solids against the body each matches best (`compare_multibody`):

| page | dimensional error | volume error | |
|---|---|---|---|
| complex_drawing_1 | **0.00 %** | 0.86 % | **PASS** |
| easy_drawing_1 1/6 | **0.00 %** | 4.13 % | same envelope, more material |
| easy_drawing_1 6/6 | **0.00 %** | 3.44 % | same envelope, more material |
| normaldrawing_1 | **0.00 %** | 63.59 % | same envelope, more material |
| normaldrawing_2 s1 | **0.00 %** | 4.33 % | same envelope, more material |
| normaldrawing_2 s2 | 6.25 % | 14.80 % | gauge 3.0 vs 3.2 |
| complex_drawing_2 | 86.67 % | 21.48 % | flat 2.0 vs formed 15.0 |

**Five of seven at 0.00 % on the bounding box, against the customer's own solids.**
(An earlier draft of this line said six; the table above is the count. The two that
miss are normaldrawing_2 sheet 2's gauge at 6.25 % and complex_drawing_2's flat-vs-
formed 86.67 %.) The
envelope is essentially solved. Every remaining failure is one of two things, and neither
is the extent:

* **Material we did not remove.** Four pages carry "same envelope, more material" — the
  holes and cutouts are missing. normaldrawing_1's **63.59 %** is the single largest defect
  in the pipeline: its R551/R576 arc, the whole reason that part is a saddle, is not cut.
  That is a bigger and far more tractable target than hole positions.
* **Two readings we get wrong**: normaldrawing_2 sheet 2's gauge (3.0 for a printed t3.2),
  and complex_drawing_2, where we model the flat blank and the customer machined the
  formed panel — arguably not an error at all, but the two are not comparable as solids.

That reframes the next work. Hole *positions* on a handwritten fax remain unreadable
(§29.3, unchanged). But **the arc cut on normaldrawing_1 is dimensioned, printed, and
worth 64 % of that part's volume** — it is read as `R 551` and `R 576` with 30° and 45°
angles on a sheet whose extents we already read exactly.

**Gates on the merge:** kernel 685/1 (the one pre-existing failure) · eval 49/0.

---

## 32. The arc is cut — the pipeline's largest single defect, closed

§31.1 named it: normaldrawing_1's R551/R576 arc is **63.59 % of that part's volume** and
was not cut at all. It is now, and the emitted solid **passes** against the customer's own
plate body at **0.00 % bbox and 0.79 % volume**.

### 32.1 What the sheet says, and what nearly went wrong

The arc is placed by a dimension stack on the part's right reading **551 then 215**, top
to bottom. That is how a draughtsman places a centre that is not on the part: the first
segment is the radius, the rest is the distance from the arc's lowest point to the far
edge. Their sum, 766, is the centre's height above the bottom — and the plate is only 550
tall. **A stack that overshoots the part is measuring from a centre off it**, and that is
the signature `arc_relief` looks for.

Three things had to be got right, and each was decided by measurement:

**Which radius.** The sheet prints R551 *and* R576, 25 mm apart. The vision model picks
**576 on every prompt and every seed** — while reading the centre (575, 766) exactly
right. Rendered and scored: R551 passes at 0.79 % volume, **R576 fails at 7.74 %**. The
stack decides, because 766 − 551 = 215 is printed on the sheet and 766 − 576 = 190 is not.

**Which stack.** normaldrawing_1 has *two* columns whose top element is 551: the true one
at the part's right edge, and a false one mid-sheet where the R551 leader text happens to
share an x with the 100 and 50 that dimension the hole rows. Both overshoot the part, so
overshoot alone cannot separate them — and the first version of this took the false one and
placed the arc 65 mm too deep. **The chain law separates them.** Consecutive labels of a
real stack stand (vᵢ+vᵢ₊₁)/2 mm apart, which puts the true stack at 2.379 page units per mm
against the **2.414 that the sheet's own confirmed `100|475|475|100` chain establishes** —
1.4 %. The false one demands 2.906 and then 2.32 for its two gaps and agrees with nothing.
The instrument built in §30 for the extents turned out to be what makes the arc readable.

**A circular cut, not an arc in the outline.** The model returns the outline as a closed
path with one arc spanning the full 1150 chord — which is *why* it needs a radius of at
least 575, and why `paths.arc_centre` rejects it outright: *"arc radius 551.0 cannot span a
chord of 1150.0"*. The arc's ends are not the plate's corners; they are where it crosses
the top edge, at x = 68 and 1082. A circle subtracted from the rectangle puts them there
without anyone having to state them.

### 32.2 It cannot be required to see an R

The OCR splits the full-width `Ｒ` of `Ｒ 576` from its number into separate tokens, and
reads the `R` of `R 551` as a bare hyphen. A rule that *insisted* on a radius callout would
have found **neither** of the two radii printed on that sheet. So a callout corroborates
(and ranks a candidate above one without) but is never required, and `Ｒ`/`ｒ` are folded
to ASCII before matching.

### 32.3 Measured across the corpus

On the five sheets with cached OCR: **the arc is found on the one sheet that has one, with
zero false positives on the other four.** Each refusal names its reason — a stack summing
*inside* the part is an ordinary dimension; one whose own gaps cannot agree on a scale is
not a stack; a radius that would take the whole edge away is not a relief.

When a radius *is* printed and cannot be placed, the job says so (`arc_relief_unplaced`)
rather than silently shipping a rectangle. On a part like this that is most of the material.

It is wired into `apply_sheet_corrections` alongside the chain cross-check, so all three
finalize paths get both — including the grounded-Pipeline-A branch, which reached neither
before and is **the branch normaldrawing_1 takes.**

**Gates:** kernel 694/1 (the one pre-existing failure) · vision 466/3 (all pre-existing).

⚠ The H200 went unreachable mid-session (`ssh` and both services time out), so §32 is
verified on **cached OCR** plus the local render sidecar and the customer's STL. The
full seven-page pipeline re-run is owed when the box is back.

---

## 33. The owed run: all seven pages, live

The H200 came back and §32's owed re-run is done — same code, live OCR and live
Qwen3.5-9B, nothing cached.

**Extent against what the drawings say: 7/7, every one at 0.0 %.**

```
complex_drawing_1  p0   660 x 495      exact
complex_drawing_2  p0   500 x 480      exact
easy_drawing_1     p0    80 x  80      exact
easy_drawing_1     p1    72 x  54      exact
normaldrawing_1    p0  1150 x 550      exact
normaldrawing_2    p0   110 x 110      exact
normaldrawing_2    p1   110 x 110      exact
```

normaldrawing_1 reaching 0.0 % is partly §31's correction landing: its truth is 550, not
the 551 printed on the sheet, and the customer's own plate body settled it.

**Against the customer's solids, body-matched: 2/7 PASS, 5/7 at 0.00 % bbox.**

| page | dim | volume | |
|---|---|---|---|
| complex_drawing_1 | 0.00 % | 0.86 % | **PASS** |
| **normaldrawing_1** | **0.00 %** | **0.79 %** | **PASS** — was 63.59 % |
| easy_drawing_1 1/6 | 0.00 % | 4.13 % | missing cutouts |
| easy_drawing_1 6/6 | 0.00 % | 3.44 % | missing cutouts |
| normaldrawing_2 s1 | 0.00 % | 4.33 % | missing cutouts |
| normaldrawing_2 s2 | 6.25 % | 14.80 % | gauge 3.0 vs t3.2 |
| complex_drawing_2 | 86.67 % | 21.48 % | flat 2.0 vs formed 15.0 |

The saddle is cut in the live pipeline: `entities` carries `plate_relief` as a Ø1102
circle, `ops` carries its cut at 3.2, `metadata.arc_relief` records
`{radius 551, centre (575, 766), stack [551, 215]}`, and the job says *"A R551 arc is cut
out of the top edge, its centre 766 mm from the bottom — read from the stack 551 + 215
beside the part."* Volume 2,023,977 → **1,246,982** against a truth of 1,237,256.

**A correction to §31.1.** That section's summary line said "six of seven at 0.00 % on the
bounding box". It is **five** — the table beneath it was right and the sentence was not.
The two that miss the envelope are normaldrawing_2 sheet 2 (gauge) and complex_drawing_2
(flat blank vs formed panel). Corrected in place.

**What is left, in order of what it costs:**

1. **complex_drawing_2, 86.67 %** — we model the flat 2.0 mm blank, the customer machined
   the 15 mm formed panel. Not a misreading; the two are not comparable as solids until
   the pipeline folds.
2. **normaldrawing_2 sheet 2's gauge**, 3.0 against a printed t3.2 — the OCR has a bare
   `3` there.
3. **The missing cutouts, 3–4 % each** — holes on sheets where positions remain unreadable
   (§29.3), now the smallest error class rather than the largest.

**Gates:** kernel 694/1 · vision 466/3 · api 10/0 · eval 49/0 — all four failures
pre-existing. 7/7 solids.

---

## 34. The gauge, and where these numbers actually come from

### 34.1 A thickness nobody read is a thickness a mill rolls

normaldrawing_2 sheet 2 read 3.0 against a printed `t3.2`. The sheet states
`ミガキ t3.2にて`; the OCR returns **`も32`** — the `t` read as a kana, the handwritten
decimal gone — and re-reading that crop at 4×, 6× and 8× returns `亡321`, `32にこ` and
`tう.`. **The decimal is not in the ink to recover.** So `harvest_sheet_thickness`
correctly returns `None` — and `resolve_authoritative_thickness` then fell back to a
thickness dimension carried on the IR, which on that page is the vision model's **3.0**: a
number printed nowhere on the drawing, rolled by no mill, shipped as the part's thickness
with no clarify against it.

`kernel/factory_kernel/stock_gauge.py` closes it, and the rule is about stock rather than
about this sheet: **a thickness that was PROPOSED rather than read, and that is not a JIS
stock gauge, becomes the nearest stock gauge and the job says so.** Both halves gate it —
a drawing that *states* 3.0 means 3.0 and is untouched, and a proposal that is already
stock is a no-op, which is every other page in the corpus. The tolerance is wider than
`material_reread`'s 4 % on purpose: that one corrects digits it actually read, where a
large move would invent a different number; this one chooses between stock for a value
that carried no digit-level authority at all. 3.0 → 3.2 is 6.7 %.

The gauge table moved to the kernel and `material_reread` now imports it, so the two uses —
correcting a number that *was* read, and choosing stock for one that never was — share one
list.

**normaldrawing_2 sheet 2 is now 110 × 110 × 3.2**, and the per-page envelope score goes
**5/7 → 6/7 at 0.00 %**. Its volume error rises 14.80 % → 22.45 %, which is the error moving
to where it belongs: with the envelope right, what remains is the corner cut and holes we
do not model.

### 34.2 Where these numbers are measured — and the gap that hid in it

Asked directly, so stated precisely. Of everything reported above:

| stage | runs where |
|---|---|
| pipeline logic (kernel, vision, `run_factory_fugu_pipeline`) | **in-process on the laptop**, under `uv run` |
| OCR (PaddleOCR) | **H200**, `192.168.2.69:8829` |
| VLM (Qwen3.5-9B) | **H200 GPU**, `192.168.2.69:8009` |
| SCAD → STL render | laptop Docker, `127.0.0.1:8421` |
| STEP / DXF compile | laptop Docker, `127.0.0.1:8422` |
| **the product API (`shinrai-factory`, :8420)** | **was not in the loop at all** |

That last row is the gap. Every number in §29–§33 came from calling the pipeline directly
with one page at a time. The API container was up, and its logs showed only its own
healthchecks. Worse, it was running an image built before any of this work — no
`arc_relief.py`, no `stock_gauge.py`. This matters because §29.2's first defect was
*exactly* an in-process-versus-container difference: `FACTORY_VISION_BACKEND` defaults to
`gemma` in code and to `qwen9b` only in compose.

Rebuilt and re-run through the real API, whole PDFs, five pairs:

```
                    API status   plate emitted        body-matched
complex_drawing_1   ready        495 x 660 x 6.0      PASS  0.00% / 0.86%
normaldrawing_1     ready       1150 x 550 x 3.2      PASS  0.00% / 0.79%   <- ents=2: plate + arc relief
complex_drawing_2   ready        500 x 480 x 2.0      FAIL  86.67%  (flat vs formed)
easy_drawing_1      ready         72 x  54 x 8.0      FAIL  51.73%
normaldrawing_2     ready        110 x 110 x 2.0      FAIL  25.00%
```

**5/5 produce SCAD, STL, STEP and DXF**, all `ready` / `review_required`, and the arc is cut
through the product path — `ents=2` on normaldrawing_1 is the plate plus its relief circle.

But **2/5 at 0.00 % through the API against 6/7 per page.** The two that diverge are the two
multi-page, multi-part PDFs, and the difference is page and part selection: fed the whole
document the reader mixes pages, and easy_drawing_1 comes back with `holes_off_plate` and a
fragmented solid where the single page came back clean. **The per-page numbers are not what
the product produces on the same corpus**, and the honest headline is the API's.

### 34.3 Next

1. **Multi-page selection** — the gap in §34.2, and now the largest one. A two-page PDF
   should be two parts, not one part built from both pages' dimensions.
2. **complex_drawing_2** — flat blank against a formed panel; not a misreading until the
   pipeline folds.
3. **Missing cutouts** — corner cuts and holes, 3–22 % of volume where the envelope is right.

**Gates:** kernel 703/1 · vision 466/3 (all pre-existing).

---

## 35. Multi-page selection: a page is a part, unless the pages say otherwise

§34.3 named this the largest remaining gap. Everything downstream of extraction treats an
IR as ONE part, and the extractor was handed every page of a document at once — so a
multi-page RFQ produced a part built from two different parts' dimensions.

The test is the drawing's: **two pages stating the same overall are two views of one part
and belong together; two stating different overalls are different parts.** The pipeline now
scopes every lane — OCR text, regions, CV page, vision images — to one page when they
disagree, names the others, and cannot be quote-ready while it says so.

### 35.1 Three wrong answers on the way, two of which looked right

**The per-page text.** `_page_texts_from_ocr` splits on `<PAGE>` markers and, with none,
hands the whole document back once per page. The direct-OCR rescue emits no markers, so
both pages arrived holding identical text — and identical texts always agree. The regions
carry a real page number (`direct OCR rescue: 716 chars, 134 regions (2 page(s))`), so they
are the better source; the marker split stays as the fallback.

**The material grade.** Both of easy_drawing_1's sheets say `SUS304`, so **304** was each
page's largest number and the pages agreed on a 304 mm part. Grades now go through the
shared `strip_commercial_tokens` — which also had to be tightened, because `A\d{2,4}\s?`
ate the `A 100` of `25A 100-200`.

**The letterhead.** The two sheets share a footer whose fax number the OCR returns as a
bare `4729`, no `TEL` prefix to anchor a strip on, so 4729 was the largest number on both.
Dropping what every page has in common fixes that and **breaks the opposite case**, because
a two-view part's shared overall is common to every page in exactly the same way: it called
a plan and its section two parts.

Text statistics cannot do this job. A letterhead number and a shared overall are the same
shape.

### 35.2 What does work: a focused read

`vision/page_extents.py` asks one question per page — overall width, height and gauge —
under a strict schema. `extract_sketch_ir_qwen9b` returns **no entities at all** on
easy_drawing_1's first page, the page the decision turns on; the focused question reads
that same page as 80 × 80 × 8 and its sibling as 72 × 54 × 8, and was exact on all seven
customer pages. Asked for a graph the model has many ways to produce something the schema
rejects; asked for three numbers it answers three numbers.

**Thickness is part of the size.** normaldrawing_2's two pages each carry a 110 × 110 plate —
part ① at t1.6 and part ③ at t3.2. On outline alone they are the same part, and they are
not. Two views of one part state the same gauge, so including it separates that case
without touching the other.

Measured on the drawings:

```
easy_drawing_1    (80, 80, 8)      vs (72, 54, 8)      -> different parts
normaldrawing_2   (110, 110, 1.6)  vs (110, 110, 3.2)  -> different parts
the same page twice                                    -> one part
```

Fail-soft throughout: a page that cannot be read abstains rather than voting for a second
part, and with the lane down every page abstains — the document stays whole, which is the
behaviour that predates this.

### 35.3 What is verified, and what is not

**Verified:** kernel 714/1 and vision 470/3 (all four pre-existing); the page decision on
the real drawings, above; and through the API, **easy_drawing_1 now returns a clean
80 × 80 × 8** where it returned a fragmented 72 × 54 carrying `holes_off_plate` at 51.7 %
dimensional error.

**Not verified:** a clean five-pair API run. Two attempts were spoiled — the first because
`--force-recreate` killed jobs mid-flight (leaving one reporting 8804 s still `extracting`,
which is an artefact of the restart and not a measurement), and the second because **the
H200 became unreachable again mid-run**, exactly as in §32. `ssh` and both services time
out. The numbers from those two runs are not reported here because they measure the
interruption, not the code. That run is owed when the box is back.

### 35.4 What a total outage looks like, and an inconsistency in it

The spoiled run of §35.3 is worthless as a measurement of the code, but it is a clean
observation of one thing: what the product does when **both** readers are gone. Every job
failed on `All connection attempts failed`, and they did not fail the same way:

```
complex_drawing_1   failed        errors=[ingest_failed, qwen9b_vision_failed]
complex_drawing_2   failed        errors=[ingest_failed, qwen9b_vision_failed]
normaldrawing_1     failed        errors=[ingest_failed, qwen9b_vision_failed]
easy_drawing_1      needs_clarify clarify=[source_pages_unread, no_entities]
normaldrawing_2     needs_clarify clarify=[source_pages_unread, no_entities]
```

Three came back `failed` with raw exception strings; two came back `needs_clarify` with
codes an operator can read. Same root cause, two different surfaces.

**`failed` may well be the honest answer here** — with no OCR and no VLM nothing was read,
and emitting a solid from nothing would be invention, which the always-emit rule was never
meant to license. But the split is not a decision anybody made: it falls out of which lane
happened to raise first. The two-page documents reached the `source_pages_unread` gate and
returned a clarify; the single-page ones propagated the transport error.

Worth settling deliberately: one outcome for "nothing could be read", with operator-facing
codes rather than `All connection attempts failed`. Not fixed here — it cannot be verified
while the box is down, and guessing at it blind is how §29's defects got in.

## 36. The customer fax: four parts on three pages, and the holes nobody measured

The drawings in §§27–35 were the five STL pairs. This section is the eleven-drawing
customer corpus, and one sheet in it — `452-260702-100-KS-452`, a three-page Metalman fax
— exercised more of the reader's assumptions than the other ten together. Everything below
was measured on it between 2026-09-13 and 2026-09-14.

What it draws: page 1 carries **two plates side by side**, 308 × 170 and 308 × 308, with
`x 4` written beside each and **no part numbers anywhere**. Pages 2 and 3 are `t3.2 Z曲げ`
and `t3.2 L曲げ`, each `ℓ=2582` long. Five parts on three sheets, at three gauges.

What it produced at the start of this work: **three flat rectangles**, one per page.

### 36.1 A page that draws two parts is two parts

`pages_are_one_part` splits a DOCUMENT by page. Nothing split a PAGE by part, and the part
catalogue is marker-driven — it joins a circled numeral to the ink nearest it — so a sheet
that numbers nothing had nothing to catalogue. Page 1 came back as one plate, and **both
plates' dimension chains were bound to it**, which is what produced a tidy 3 × 2 grid of
holes on a sheet that draws seven in a perimeter.

`detect_parts_on_page` (`vision/engineering_parser/geometry_cv.py`) asks the same contour
candidates a different question: which of you are PEERS? Four rules, each with a case
behind it — not a block of text (a letterhead is the biggest clean rectangle on a fax, and
what gives it away is ink standing inside its own border); not overlapping (a candidate
containing another is a frame); comparable in size; and **side by side, not stacked**,
because two views of one part are drawn vertically aligned and two parts are laid out
across the sheet.

On KS-452 page 1: `candidates=5 shapes=3 not_text=2 parts=2`.

Swept over the eleven drawings, **18 pages: exactly one splits**, and it is this page. The
stacked rule alone accounts for three of the four would-be false splits, all on `074-NAM`
pages 2–4, which are screenshots of a CAD dialog whose panels are otherwise perfect part
candidates.

A found part is **cropped** before it is read, and the crop is padded toward the page by
45 % of the part's width — clamped at the midline between two parts, so padding can never
swallow the neighbour and undo the split. Without the pad both plates came back
`272 × 200`, a guess, from crops containing neither the `25|258|25` across nor the
`74|80|80|74` below: **a part's bounding box is the part, and its numbers are drawn in the
white around it.**

### 36.2 A crop has none of its sheet's standing notes

The material, the gauge and the hole size are written once, off to the side, for every part
on the page. `穴は13φ` sits above both of KS-452's plates and inside neither crop, so
splitting the page took the hole size away from both and the sheet came back with **no
holes at all** — 6 → 0.

`_run_factory_fugu_pipeline` now takes `sheet_text`, and a cropped part reads its own
ingest text joined with its sheet's notes. Scoped to split pages only: a whole page already
has its own notes.

### 36.3 Every page of a joined document gets to speak

`combine_page_irs` builds fresh metadata, so **every page's `ocr_text` was dropped** and the
joined IR reached the rest of the pipeline with zero characters of text — blind to the
bend, the gauge, the material, every callout. Page 2 read alone carries 1286 characters
including `Z-bend (Z曲げ)` and forms correctly; the same page inside its own document
contributed that text to nothing, and three folded parts shipped flat.

Fixing that exposed the next layer. The join was truncated to 4000 characters **after**
concatenation, so once page 1 split in two, its two verbose crops consumed the entire
budget:

```
page marks: ['[page 1]', '[page 1]']        # pages 2 and 3 contributed NOTHING
'穴': False      'Hole:': False
```

First-come-first-served is the wrong rule for a shared budget. `_fair_share` gives each
page an even share and lets a page needing less donate the remainder, so short pages are
never trimmed and no page is cut out. Measured after:

```
page marks: ['[page 1]', '[page 1]', '[page 2]', '[page 3]']
993 / 992 / 992 / 991 chars
'Hole:' True   '13 φ' True   '曲げ' True   't3.2' True
```

### 36.4 The doc lane states the bore in English

PaddleOCR's read of page 1 is unusable — `t2.3 L曲げ（黒皮でok）50.3 5φ穴` comes back as
`ｔ２、３ 一面け（窯皮てøk / 5o3 Ｓゃ穴` — so the only surviving statement of the hole size on
that sheet is the doc lane's own summary line:

```
*   **Hole:** 13 φ (13mm diameter)
```

`_STATED_HOLE` reads `穴は13φ`, `穴：φ13` and `5φ穴`. It did not read that, because the
anchor word is `Hole:` and not `穴は` — so **eighteen holes shipped at Ø7 against a document
that says 13 in plain words.** This is the same lesson `_SLOT_W_LABEL` already carried for
slots ("the doc lane writes `**Slot Width:** 10 mm`"): the doc lane TRANSLATES, and a reader
that knows only the drawing's spelling goes blind exactly when the drawing's own text is
too damaged to read.

The φ ring stays required and the `％` tolerance is deliberately **not** extended to the
English label: `％` was measured as direct-OCR damage to a handwritten ring after 穴は, and
a label the doc lane typed carries no such damage — while `Hole: 13%` would otherwise read
as a 13 mm bore.

### 36.5 A joined document was never verified

Every single-part exit from the pipeline stamps `metadata.verify_report`. The multi-page
join — `return parse_sketch_ir(combined)` — stamped nothing. So the drawings that most need
checking, the ones carrying four parts at three gauges, were the ones that shipped with no
report at all:

```
verify_report present: False | score: None | errors: none
```

`errors: none` there does not mean "nothing wrong". It means nobody looked. Asked directly,
the same joined IR answers at once:

```
feature_count_underfit: ~18 holes called out, 2 modelled   [error]
dimension_mismatch:     3 dimensions do not match geometry [warn]
score 0.55
```

**The report must be the one that judged the geometry.** Each child page IS verified inside
its own run, so aggregating those reports was the obvious move and it is wrong:
`_repair_child_page` reforms the child afterwards and `normalize_holes_in_plate` moves the
holes again after the join, so every child report is stale by the time the document exists,
in both directions. The only honest thing to judge is the joined IR, last, once it is final.
Judged against the document's own recorded `metadata.ocr_text`, so a report citing "~18
holes" can be checked against the text stored beside it. No re-projection is attached —
there is no single page to project four parts onto, and `reprojection: None` already means
"never projected", which is honest rather than a silent pass.

Two jobs gained a report: **KS-452 `None` → 0.55** and **rk01 `None` → 0.65** (naming
`multi_part_drawing`).

### 36.6 The part list did not name the parts

The document models four parts — `p1_plate`, `p1b_plate`, `p2_l_profile`, `p3_l_profile` —
and the picker offered three: `page-01`, `page-02`, `page-03`. Page 1's two plates collapsed
into one entry because the list was built per PAGE, and **the second plate was not
selectable at all**.

`combine_page_irs` already keeps two parts off one page apart everywhere else — it prefixes
their ids `p1_` and `p1b_` precisely so the second does not overwrite the first. The part
list was the one place that never learned the same trick. Part ids now mirror the entity
prefixes (`page-01`, `page-01b`), a lock still resolves to its PAGE, and the richer
page-level labels are merged onto the per-part entries instead of replacing the list.

### 36.7 A lone page can draw several parts too

The only `detect_parts_on_page` call in the product sat inside `if page_count > 1`, so the
splitter could never look at a ONE-page drawing — the commonest shape a customer fax takes.
Two separate questions were being answered by one flag: does this DOCUMENT's pages describe
different parts, and does this PAGE draw several parts? The second is true or false
independently of how many pages there are.

**The sheet's own numbering outranks the geometric guess.** The first cut of this split
every lone page, including ones marking their parts ① ②, replacing `part-01`/`part-02` with
`page-01`/`page-01b` and throwing the naming away; `test_part_crops` caught it. The contour
split is for the sheet that numbers nothing — which is the case it was written for.

### 36.8 Placing a pattern the sheet states, and why the count is the guard

`detect_circles` on KS-452 page 1 returns **`raw_count: 0`** — not found-and-filtered, no
circle candidates at all. Nothing in the ink locates these holes and no CV lane ever could.
What the sheet does carry, through the doc lane, is a complete statement of them:

```
**Width:**  258 mm (center) + 25 mm (left) + 25 mm (right) = **308 mm**
**Arrangement:** 12 holes arranged in a rectangular perimeter pattern.
**Hole Positioning:** Top row: 3 / Bottom row: 3 / Left column: 3 / Right column: 3
  *Note: Corners are not occupied by holes; spacing is measured between hole centers.*
**Top Edge:**    74 | 80 | 80 | 74
**Bottom Edge:** 25 | 258 | 25
```

Two chains, each summing to the 308 mm side, and between them they locate every hole:

```
74 | 80 | 80 | 74  ->  74, 154, 234     where holes sit ALONG an edge
25 | 258 | 25      ->  25, 283          the two lines the rows sit ON
```

Crossed: twelve distinct centres, none on a corner. The numbers are the drawing's own —
this is the chain law the repo already trusts at `chain_sum` rank 5 — so the holes are
LOCATED, not laid out, and they carry `margin_pitch_chain`.

**This was the founder's call, taken deliberately.** Placing holes from a written
description is one inference step removed from the drawing's own notation, and this
codebase has been burned by inventing features from counts before (§28's invented holes; a
`_repair_hole_count` that laid twelve in a row on an 80 × 80 flange). It was put to the
founder with that history stated, and the answer was to place them.

So the guards are where the risk is:

* **THE COUNT IS THE GUARD.** If the chains cannot produce exactly the number of holes the
  description states, nothing is placed at all. A pattern that half-resolves is precisely
  the case that puts cuts where nobody drew them.
* **A perimeter is symmetric** — its two rows stand the same distance in from opposite
  edges. That is a property of the pattern, not a habit of this drawing, and it is what
  tells a chain written in spatial order from one written in any other. Two chains both add
  to 308 here: `25 | 258 | 25` → 25, 283 (symmetric) and `258 (center) + 25 + 25` → 258,
  283 (the same three numbers listed as parts). Taking the first that balanced put the
  bottom row at 258.
* **A chain needs three terms.** `154 | 154` balances and locates nothing.
* **The bore is required.** A hole with no diameter is not a hole.
* **A bare count still places nothing.** `feature_count_underfit` does not open the repair
  gate — admitting it lets `_repair_hole_count` answer the same complaint with an
  evenly-spaced midline row. Measured twice during this work: a drawing that honestly
  reported "4 called out, 1 modelled" became four holes at invented positions reading
  `verify_ok: True`, and `test_pipeline_characterization` caught it both times. The pattern
  is placed because the drawing says WHERE; a bare count never will be.

### 36.9 The description and the bore live in different parts

Four rebuilds went by with the operator declining and the pipeline never saying why. Tracing
the actual run settled it in one pass:

```
[PERI] w=308.0 h=308.0 bore=None          -> decline: no bore
[PERI] w=25.0  h=125.0 bore=(13.0, ...)   -> pattern=None
```

**Each child crop runs its OWN doc lane over its own image.** So the 308 plate's child holds
the perimeter and never states a hole size, while `**Hole:** 13 φ` is written in the child
two pages later. Neither exists while the other is being read, so no amount of threading
text INTO the child loop can put them together. And `_all_page_texts` is not the doc-lane
markdown at all — measured `[421, 425, 392]` characters, the per-page PaddleOCR slices.

The join is too late in the other direction: it caps the document's text and truncates page
1's chain mid-number (`25 | 258 | 2`), so the numbers that locate the holes do not survive
to the other side.

`_place_described_holes` runs **between** the two — every part read, nothing yet joined,
each part's text still whole. Chains stay strictly part-local; only the BORE crosses, because
a neighbouring part's dimensions balancing against this plate's side would put holes where
that part has them.

The warning is a **standing note**, re-derived from `metadata.holes_placed_from_description`
at every commit point. A one-off clarify entry does not survive the rebuild that
`standing_notes` exists for — measured: twelve holes were placed and the shipped job said
nothing about it at all.

Result on KS-452:

```
HOLES : 14   2 × Ø6 (plate A, unchanged) + 12 × Ø13 (plate B)
        plate B corner x=270 -> columns at 25 and 283, along-edge at 74/154/234
provenance : margin_pitch_chain
clarify    : ['bend_dropped_on_join', 'holes_placed_from_description']
```

### 36.10 Two corrections worth keeping

**A diameter is not a count.** The prose hole-counter read the `5` in `φ5穴` — "a φ5 hole",
which `_STATED_HOLE` has read as a size from the start — as "5 holes", and put a warning on
`596-260702-3147-BIN`, a drawing that was right, taking it 1.0 → 0.9. A fax spaces a callout
as readily as not (`φ 5穴`), so the guard looks back a little rather than exactly one
character.

**MH is not a regression.** `590-260625-9253-MH` appeared to drop to 0.3 mid-work. Its
stored job history says otherwise:

| date | entities | t | holes | score |
|---|---|---|---|---|
| 09-11 | rect 50×50 | 12 | 0 | 0.0 |
| 09-12 ×2 | rect 50×50 | 12 | 0 | 0.0 |
| 09-12 | polygon | 5 | 0 | 0.9 |
| 09-13 ×2 | rect 40×50 | 5 | 0 | 1.0 |
| 09-13 | polygon | 12 | 0 | 0.9 |
| 09-14 | rect 50×50 | 12 | 0 | 0.3 |

Its OCR is 217 characters of garbage (`HOT材5七`, not one φ), so its page scores
`drawing_score: 0.0`, is never `selected_for_model`, and the read comes from the VLM on
doc-lane markdown alone. That read is unstable, the 09-14 result is its oldest and commonest
one, and it has never produced a hole in any run. **A single MH score is not a regression
signal** — read `/data/jobs` before concluding otherwise.

### 36.11 Where the corpus stands

| drawing | score | readiness | holes |
|---|---|---|---|
| 4117-260702-1322-NGN | 1.0 | quote_ready | 8 |
| 596-260702-3147-BIN | 1.0 | quote_ready | 1 |
| KS-225 | 0.9 | quote_ready | 2 |
| sketch-6536 | 0.9 | quote_ready | 0 |
| TN-7098 | 0.9 | review_required | 3 |
| RK01-00-002 | 0.65 *(was `None`)* | review_required | 4 |
| 182-NAM | 0.55 | review_required | 12 |
| **452-260702-100-KS-452** | **0.55** *(was `None`)* | review_required | **14** |

**GATES:** kernel **1527** · vision **809** · zero failures. 40 source files changed,
+4195 lines, 29 new test files, one new kernel module (`perimeter_holes.py`). Every fix in
this section is mutation-proven — 21 mutants across the work, each turning its own test red
and restored afterwards.

### 36.12 Not fixed

* **Plate A's seven holes.** Its description is vague — "6 holes … two top corners, two
  bottom corners" — with no chains, so the count guard correctly refuses to place anything.
  `feature_count_underfit` still names the gap.
* **KS-452's page-1 gauges** read 16 and 25 against a sheet stating 3.2, and p3's extrude
  falls to its 64 mm default.
* **`074-NAM`** sits at 0.0 because pages 2–4 are screenshots of a CAD dialog rather than
  drawings. Nothing here addresses that; it is a document-classification problem.
* **Hole ANGLES**, raised as a concern, have no measured case in this corpus yet.
