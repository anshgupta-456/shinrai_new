# Phase 2 — why the ink face is not found, and why stroke closure is not the fix

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **three hypotheses tested and refuted; the premise restated**
Supersedes: the "stroke closure before the face pass" recommendation in
`PHASE0-BOX-RUN-2026-09-05.md` §3.1, written earlier the same day.
Corpus: the 69 customer drawings in `cad_drawings/`. Zero GPU throughout.

---

## 0. BLUF

The Phase-0 report inferred, from the fact that `no_thick_ink` never fires while
`no_part_face` fires on 48 of 69 files, that the outline strokes must be *breaking* on
scans — and recommended bounded morphological closing. **That inference was wrong.**

Closing does not recover a single face at any kernel up to 13 px. Neither does rendering at
up to 600 dpi. Neither does any opening kernel from 3 to 14 px. Looking at the pages
explains why: on the failures the outline is not broken, and the ink is not too coarse. The
part's **interior is cut open by solid construction geometry drawn across it** — leaders
landing inside, angular dimensions crossing a rim, dimension lines ruled straight through a
sketched plate — and on scans there is no line-weight difference left to filter that
geometry out with.

Separately and importantly: a share of the 48 "misses" are **hand-drawn fax sketches, which
this lane is designed to decline.** Its own docstring says so. So the Phase-0 figure of
"30 % coverage" conflates in-scope failures with correct refusals.

**That is now measured.** The plan's straightness statistic does not separate print from
hand (§4) — but **angle concentration** does, and it shipped as `sketch_verdict.py` (§4.1).
Against the honest denominator, coverage on definitely-printed drawings is **41 %**, not
30 %. Better, and still a minority: the premise fails on printed drawings too — the ring
above is one. **41 % is the number Phase 2 has to move.**

**Five preprocessing hypotheses have now been measured and refuted** — closing, render
resolution, opening kernel, stroke-width filtering, and dropping the weight filter (§2, §5.2,
§5.3). The last one *raises* coverage and returns the ring's **bore instead of the ring**,
which is a confident wrong answer a silhouette check would confirm. It was not shipped.

They fail for one reason: **enclosure alone cannot tell a part's outer boundary from its
bore.** Line weight was what made enclosure sufficient, and this corpus does not follow the
convention — so the information is not in the ink's topology at all. It is in the callouts,
which the pipeline already reads (§5.4).

**What shipped** is what the evidence supports: the sketch verdict and the honest
denominator (§4.1, §4.2), and a refusal that now says *which* failure it is (§6).

---

## 1. The hypothesis, and why it was reasonable

`ink_faces` filters by line weight: JIS draws visible edges thick (≈0.5–0.7 mm) and
dimension, extension, leader and centre lines thin (≈0.25 mm), so an opening at 0.35 mm
should leave only the outline, and what that outline *encloses* is the part. The module
already carries a deliberate one-pixel dilation, commented:

> One pixel of dilation makes a watertight loop out of strokes that met corner to corner;
> it cannot close a real gap, which is what keeps a broken sketch honest.

Given that `no_thick_ink` never fired on the corpus — thick ink is always found — a broken
loop was the natural remaining explanation, and closing is its natural fix.

---

## 2. Three experiments, three refutations

### 2.1 Closing does not recover the face

Morphological closing applied to the thick mask before the background pass, kernel swept
0 · 1 · 2 · 3 · 5 · 7 · 9 · 13 px, on 16 failing files:

| first kernel that yields an in-band face | files |
|---|---|
| none, up to 13 px | **15** |
| 13 px | 1 |

If the loops were breaking at scan-artefact scale, a 3–5 px close would have shut them.
Nothing happens at any size. *(`closure_diag.py`)*

### 2.2 Render resolution is not the cause

The weight premise needs the two line classes to be resolvable. At 200 dpi, 0.5 mm and
0.25 mm are 3.9 px and 2.0 px, which blur and JPEG can merge — a real concern. Rendering the
same pages at 200 / 300 / 400 / 600 dpi and re-running `part_face`:

| render | opening kernel | faces found (n = 12) |
|---|---|---|
| 200 dpi | 3 px | 0 |
| 300 dpi | 4 px | 1 |
| 400 dpi | 6 px | 0 |
| 600 dpi | 8 px | 0 |

Measured stroke widths do scale as expected (median 2.0 px → 4.4 px, p99 6.0 px → 14.0 px),
so the resolution is real — it just does not produce faces. *(`dpi_probe.py`)*

### 2.3 The opening kernel is not merely mistuned

Sweeping the opening itself, k = 3 … 14 px at 200 dpi, on 18 failing files: **zero faces at
every kernel.** There is no threshold between "keeps the construction lines" and "destroys
the outline" — because on these pages the two are the same weight. *(`kernel_sweep.py`)*

---

## 3. What the pages actually show

Statistics said what was *not* happening; the pages said what was.

**A failure that is a proper CAD drawing** — `233-260402-9654-NGN` (easy tier), a ring:
MH24リング, SUS304 2B, t-1, Ø61 outer, Ø50 inner, 9-Ø4.5 on PCD56. Every line on the sheet
is drawn at one weight. The part is an annulus, and that annulus is crossed by the Ø61 and
Ø50 leaders, by nine hole circles sitting on the band, by the 23° angular dimensions and by
the centre lines. Its background decomposition is decisive:

```
total background components: 43
largest: 0.97969 of the page, touches the page edge   <- the outside, flooding straight through
next:    0.00007                                       <- a glyph counter
```

There is no enclosed part face to find, at any kernel, because the ring's interior is
connected to the outside through the gaps its own dimensioning cuts in it.

**Two more failures are hand-drawn faxes** — `013-260303-4586-HT` (a 連絡書 with two
sketched plates) and `008-260702-3095-SK-MH` (five sketched plates on one sheet). Outlines
ruled by hand, dimension lines drawn straight through the parts, heavy annotation.
**`ink_faces` is documented to decline these:** *"Hand sketches drawn at one weight leave no
thick ink, or an outline that is not watertight, and both come back `None` — the caller
keeps the contour lane."*

**A success, for contrast** — `250-260625-969-BIN` (easy): a printed rectangular plate,
120 × 70, SS ミガキ 2.3, with handwritten notes around it. The outline is closed, the
dimension rows sit outside it, and the centre lines that do cross the interior are
**dash-dot** — a dashed line cannot separate a region, because the background flows through
its gaps. That is why this one works and the ring does not, and it is the sharpest statement
of what the premise actually requires.

---

## 4. The separator that would make the number honest — tried, does not work

If most misses are hand sketches the lane is right to refuse, then coverage should be
reported over *printed* drawings only. The plan already asks for this (§6, Risks): a
`dispatch` "sketch" verdict from *"the absence of a title block and straightness
statistics"*.

Straightness was tried first, as the fraction of ink lying in perfectly axis-aligned runs of
≥ 5 mm:

| page | axis-run fraction |
|---|---|
| CAD ring (printed) | 0.168 |
| hand fax 013 | 0.206 |
| hand fax 008 | 0.145 |
| printed plate + handwriting (250) | 0.205 |
| printed 054 | 0.016 |
| vector CAD sheet (570 p2) | 0.265 |

**No separation.** The reason is visible in the pages: these are not freehand sketches, they
are drawn with a straightedge on a fax form, so their lines are as axis-aligned as a
plotter's. The printed drawing with the *lowest* score (0.016) is a curved part, and the
printed sheet with the highest (0.265) is a frame-heavy CAD export. The statistic is
measuring how rectilinear the *subject* is, not how it was drawn.

Raising the minimum run length does not rescue it either — it only sharpens the same
confusion, because a longer run threshold measures how **large the part is drawn**. At a
60 mm minimum, a printed drawing of a small part scores 0.000 while a hand-drawn sheet of a
large one scores 0.025.

### 4.1 What does work: angle concentration

Printed geometry is laid out on exactly two perpendicular axes. Nearly all of its line mass
sits within **1°** of the dominant axis, and widening the tolerance to **5°** adds almost
nothing. A hand fills that 1–5° band even when it is using a ruler. So the discriminator is
the **spread** — mass within 5° minus mass within 1° — measured around the axis actually
found on the page, which makes it invariant to scan skew *and* to how large the part is
drawn. Both properties the run-length statistic lacked.

On nine hand-labelled pages:

| page | what it is | spread |
|---|---|---|
| 054-260302, 570 p2 (vector CAD) | plotted | 0.000 |
| 074-260302 | plotted | 0.008 |
| 233-260402 (the ring) | plotted | 0.011 |
| 179-260302 p2 (AIKI 安全カバー, full title block) | plotted, hand-annotated | 0.032 |
| 250-260625 | printed plate under handwriting | 0.085 |
| 008-260702 (five sketched plates) | freehand | 0.245 |
| 013-260303 (連絡書) | freehand | 0.362 |
| 590-260702-9315 (isometric channel) | freehand | 0.451 |

Thresholds follow the gap: **printed ≤ 0.05**, **sketch ≥ 0.15**, and the band between is
reported as `mixed` rather than forced to a side — which is where the one genuinely mixed
sheet landed. Nine labels is a starting point, not a calibration, and the module says so.

Shipped as `vision/engineering_parser/sketch_verdict.py`, switch `FACTORY_SKETCH_VERDICT`
(registered in `ALLOWED_SWITCHES`, so an A/B run can move it). It reads **geometry, not
intent**: a printed drawing covered in handwritten notes is `printed`, which is the right
answer for the ink lane. Eight tests, including the run-length statistic pinned as a
counter-example so it is not re-derived.

### 4.2 The honest denominator, at last

Ink-lane coverage over the corpus, split by the verdict (67 files — two filenames collide
across tiers):

| verdict | files | face found | coverage | ≥2 dimension lines |
|---|---|---|---|---|
| printed | 39 | 16 | **41 %** | 19 |
| mixed | 18 | 3 | 16 % | 9 |
| sketch | 10 | 1 | 10 % | 1 |
| all | 67 | 20 | 29 % | 29 |

Two things follow, and the second matters more.

**The verdict validates itself.** Coverage falls monotonically — 41 % → 16 % → 10 % — across
a classifier that never saw `ink_faces`. The lane works exactly where the verdict says the
geometry was plotted, which is independent evidence that the statistic measures what it
claims to.

**And the denominator correction does not rescue the lane.** On drawings that are definitely
printed, where the JIS line-weight premise is supposed to hold, the face is still found only
**41 %** of the time. So the earlier "30 %" was pessimistic, but the premise failure is real
on printed drawings too — the ring is a printed drawing. 41 % is the number Phase 2 has to
improve, and §5's options are still the way to do it.

---

## 5. What this leaves standing

The premise — *the part is the face its thick lines enclose* — holds only when the part's
silhouette is a closed region that no **solid** stroke crosses. That is true of a printed
plate whose dimensions sit outside it. It is false for a rimmed or annular part dimensioned
across the rim, and false for any sheet where leaders land inside the outline. Line weight
was supposed to guarantee it, and on scans and faxes there is not enough weight separation
left to do so.

Three directions follow, and they are genuinely different bets:

1. **Suppress crossing geometry instead of relying on weight.** Detect long straight strokes
   that continue past the silhouette and erase them before the face pass. Attacks the actual
   mechanism; risks erasing real edges of rectilinear parts, which is the dangerous failure.
2. **Change the primitive from "enclosed face" to "closed contour".** Take the largest closed
   loop in the thick ink rather than a background component. Survives interior crossings by
   construction. Inherits the appendage problem `geometry_cv` already has — leaders touching
   the outline join the contour — which is what the face approach was invented to escape.
3. **Scope the lane honestly and lean on the other lanes.** Keep the face for the printed
   sheets where it works, get the sketch verdict working (§4) so coverage is reported against
   the right denominator, and let the contour and CV lanes own the rest.
   **Done — §4.1, §4.2.** The denominator now exists, and it says 41 %.

These are not exclusive, and (3) was a prerequisite for evaluating (1) or (2): without a
sketch verdict, any before/after coverage number is measured against a denominator that
includes drawings nobody claims this lane should read. **That is now in place**, so (1) and
(2) can be tried and measured against 41 % on the 39 printed files rather than against a
mixed 29 %.

Both were then tried. **Both fail, and the second fails dangerously.**

### 5.2 Why the outline is broken: our own opening — and why fixing that is not enough

Rendering the ring's *thick mask* settles the mechanism the statistics could not. The
circles come back as **dashed arcs**. A 3×3 square structuring element cannot fit inside a
locally diagonal 3 px stroke, so the opening erodes curved and diagonal strokes in patches.
The outline is broken by the filter, not by the scan — which is why closing at any kernel
never helped: it was closing gaps that morphology had just made, in a stroke that was about
to be classified thin anyway.

The principled repair is to filter by **measured stroke width** rather than by a square
opening: distance-transform the ink, seed on `dist ≥ k/2` (a disc fits inside a diagonal
stroke where a square does not), then geodesically regrow the seeds inside the ink. Built
and measured on six pages:

| page | square opening | stroke-width filter |
|---|---|---|
| ring 233 (fails today) | 0.0000 | 0.0000 |
| 054, 074, 179 p2 (fail today) | 0.0000 | 0.0000 |
| 250 (works today) | 0.1175 | 0.1196 |
| 182 (works today) | 0.0636 | 0.0657 |

**No recovery.** Curved strokes are preserved better, and it changes nothing, because on
these sheets the outline is genuinely *thin* — below the 0.35 mm threshold. No weight-based
filter can keep a line the drawing did not draw heavy. Option (1) dies here too: there is no
outline in the thick mask to protect from crossing geometry.

### 5.3 Dropping the weight filter raises coverage and destroys correctness

Option (2), in its simplest form: take the enclosed faces of the **full ink**, no weight
filter. Coverage rises immediately — the ring yields a 0.113 face where the thick lane
yielded none, and so do 074 and 179 p2.

Then look at what it found. Overlaid on the ring, the recovered face is the **bore (Ø50)**,
traced as arcs between the centrelines — **not the part (Ø61)**. The lane would report a
solid Ø50 disc for a Ø61/Ø50 ring: not a refusal, not a near miss, but a confident wrong
answer that a silhouette check would then happily confirm, because the solid and the mask
would agree with each other and both be wrong.

**Higher coverage with lower correctness is a regression**, and on a manufacturing surface it
is the worst regression available. Nothing from §5.2 or §5.3 was shipped.

### 5.4 What this actually establishes

Five preprocessing hypotheses have now been measured and refuted: closing, resolution,
opening kernel, stroke-width filtering, and dropping the weight filter. They fail for one
reason, and it is not a tuning problem:

**Enclosure alone cannot tell a part's outer boundary from its bore, or from the region
between two dimension lines.** The line-weight convention was the thing that made enclosure
sufficient, and this corpus does not follow it. So no amount of morphology recovers the
answer — the information is not in the ink's topology.

It *is* in the drawing: `Ø61` labels the outer circle and `Ø50` the bore, and the pipeline
already reads both. That points the work back at the architecture the plan already has —
rank ink geometry against positioned callouts (`ocr_callout` = rank 5, `ink_span` = rank 5)
and let the evidence decide which circle is the boundary — rather than at a better filter.
Concretely, the next thing worth building is a **circle/loop candidate lane** that proposes
*all* closed loops with their radii and lets the resolver bind `Ø61` to one and `Ø50` to the
other, instead of a single-answer face that must guess.

That is a design change, not a patch, and it should be specified before it is built.
**Specified: `LOOP-CANDIDATE-LANE-SPEC-2026-09-05.md`**, with the pipeline feasibility-checked
on the ring — sealing the antialiasing pinholes, filling, bridging construction-line cuts and
de-spurring the **filled** region (safe where opening strokes was not) recovers Ø61 at
circularity 0.878, leaders excluded.

**What should not happen** is a stroke-closure patch. It has been measured; it recovers
nothing.

---

## 5.1 The refusal split, read from the module itself

With the reason now recorded (§6), the whole corpus re-run — every page up to six per file,
each file taking its most optimistic page verdict:

| tier | face found | encloses nothing | face rejected by the band |
|---|---|---|---|
| easy (30) | 11 | 15 | 4 |
| standard (26) | 6 | 10 | 10 |
| complex (13) | 4 | 3 | 6 |
| **total (69)** | **21** | **28** | **20** |

This **supersedes the 35 / 13 split** in the Phase-0 report, which came from an external
re-implementation that scanned only three pages per file and judged per page. The real split
is 28 premise failures and 20 threshold rejections.

**The 20 are not 20 free wins.** Their best candidates run min 0.00020, **median 0.00124**,
max 0.00961 against a 0.012 floor — and `HOLE_MIN_FRAC`, the glyph-counter cutoff, is
0.0002. A median only 6× above glyph scale means much of that group is text counters and
speckle, not small parts on big sheets. Lowering the floor to catch them would promote noise
to "the part", which is a worse failure than refusing. Twenty is the **upper bound** on what
any floor change could recover, and the real number needs the candidates looked at, not just
counted.

---

## 6. What shipped

One change, the only one this evidence supports: `part_face` now records **which** refusal
it is. `no_part_face` is kept, because callers and tests read it, and the reason rides
beside it:

* `no_enclosed_candidate` — the ink encloses nothing. A premise failure.
* `below_band(best=0.00374)` — a real face was found and the band rejected it. A threshold,
  and the note carries the number the floor would have to move to.
* `above_band(best=…)` — the converse.

That distinction is what made this diagnosis possible, and it had to be re-implemented
outside the module to get it. Now the trace carries it, so the next person reads it off the
record instead. Two tests pin the two branches.

And `sketch_verdict.py` (§4.1) with its switch registered.

**Gates.** `vision/tests api/tests eval/tests` — **423 passed, 3 failed**, against a
stashed-change baseline of **414 passed, 3 failed**: the same three
(`test_repair_disk_bolts_center_origin_frame`, two Spark auto-warm tests), pre-existing and
untouched here. The nine added tests are one for the refusal split and eight for the sketch
verdict. Kernel **617 passed / 1 failed** (`test_parse_ocr_phi_misread_as_o_space`), which
is the pre-existing 617/1 recorded in AGENTS.md §0 — the switch registration is clean.
`git diff --check` clean.

---

## 7. Reproducing

Instruments in `docs/factory/phase0-2026-09-05/`, all CPU-only against `cad_drawings/`:

* `closure_diag.py` — the closing sweep, and the thick/ink ratio that started this
* `dpi_probe.py` — stroke-width distribution and `part_face` success by render resolution
* `kernel_sweep.py` — opening-kernel sweep
* `sketch_proto.py` · `runlen_sweep.py` — the axis-run separator that does not separate
* `angle_conc.py` · `spread_corpus.py` — the separator that does, and its corpus distribution
* `reason_tally.py` — the refusal split, now read from the module's own notes
* `stroke_proto.py` — the distance-transform stroke filter (§5.2)
* `fullink_proto.py` · `overlay.py` — dropping the weight filter, and what it finds (§5.3)

Two images are worth more than the tables:

* `ring-thick-mask-dashed-arcs.png` — the ring's thick mask, circles eroded into dashes by
  the square opening. This is the mechanism §2 could not see.
* `ring-fullink-finds-the-bore.png` — the full-ink face overlaid in red on the ring: it
  traces **Ø50**, the bore, not **Ø61**, the part. This is why §5.3 was not shipped.
