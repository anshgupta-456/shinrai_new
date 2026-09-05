# Spec — the loop-candidate lane: propose every closed region, let the callouts decide

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-05** · Status: **BUILT incl. linear binding, default OFF — gate 1 passes; gates 2 and 3 FAIL (§10, §11)**
Replaces the single-answer face for the silhouette lane.
Evidence: `PHASE2-INK-LANE-DIAGNOSIS-2026-09-05.md` (five refuted hypotheses),
`PHASE0-BOX-RUN-2026-09-05.md` (corpus coverage).

---

## 1. Why the current lane cannot be patched

`ink_faces.part_face` answers "where is the part?" with **one** region: the largest
background face the thick strokes enclose. Five attempts to make that work on the real
corpus were measured and refuted — closing, render resolution, opening kernel, stroke-width
filtering, and dropping the weight filter. They fail for one reason:

> **Enclosure alone cannot distinguish a part's outer boundary from its bore.**

Line weight was what made enclosure sufficient — thick edges, thin everything-else — and the
corpus does not follow the convention. Dropping the weight filter therefore returns the
ring's **Ø50 bore** as confidently as it would return the part: a wrong answer a silhouette
check would confirm.

The information that resolves it is not in the ink's topology. It is printed on the drawing
— `Ø61` labels the outer circle, `Ø50` the bore — and the pipeline already reads both. So
the lane should stop guessing which region is the part and instead **propose all of them**
and let the existing evidence resolver bind the callouts.

This also fixes a second thing. The face lane must be right first time; a proposal lane can
be wrong about ranking and still be useful, because the binding is what commits.

---

## 2. The primitive: filled regions, not enclosed faces

A part with internal features has **no single background face**. The ring's interior is
split by its bore, and its annulus is split again by nine holes and a centreline — measured:
without sealing, the ring yields two half-annuli and a title block; the page's largest
background component covers 87 % and touches the page edge, so nothing is enclosed at all.

The primitive that does work is the **filled region**: the solid area a closed curve bounds,
with its interior holes filled in. For the ring that is the Ø61 disc. Its holes — bore and
bolt circle — are recovered separately, as the regions that were filled.

### 2.1 The pipeline, and the two constraints measured on it

```
threshold (Otsu)
  └─ SEAL            close ≈0.4 mm   — a thresholded thin curve has antialiasing pinholes,
  │                                    and ONE pinhole connects the interior to the page
  │                                    exterior, so nothing is enclosed. Measured: without
  │                                    it the ring's bore is part of the 87 % outside region.
  └─ FILL            every background component that does not touch the page border
  └─ BRIDGE          close ≈1.8 mm   — reconnect regions severed by a construction line
  │                                    drawn across the part (centrelines, section lines)
  └─ DESPUR          open  ≈1.2 mm   — remove leaders, dimension lines and text spurs.
  │                                    SAFE here, unlike on strokes: a filled region is a
  │                                    blob, so an opening cannot erode it into dashes.
  └─ COMPONENTS      each = one loop candidate
```

Two constraints are not free parameters:

* **BRIDGE ≥ DESPUR.** Measured: a 0.9 mm bridge under a 1.2 mm open leaves the ring split,
  because the opening erodes the bridge it just built. Enforce `bridge_mm >= open_mm` at
  construction and record both.
* **DESPUR must run on the FILLED mask, never on the strokes.** Opening strokes is what
  eroded the circles into dashes and caused four of the five refuted hypotheses. This is the
  same operator applied where it is safe, and the distinction is the whole point.

### 2.2 What it produced on the ring

The Ø61 boundary, cleanly, with leaders excluded: **949 px diameter, circularity 0.878**,
and the title block as a separate candidate (circularity 0.461) for binding to reject.
See `phase0-2026-09-05/ring-loop-candidate-finds-the-part.png`, and
`ring-unsealed-splits-the-annulus.png` for the same page without the seal.

---

## 3. The candidate record

Deterministic geometry only. **The lane proposes; it never decides, never reads a number,
and never emits a dimension.** One record per candidate:

| field | meaning |
|---|---|
| `id` | stable within the page |
| `polygon` | outer boundary, normalised, top-left origin |
| `bbox`, `px_bbox` | normalised and pixel |
| `area_frac` | of the page |
| `circularity` | `4πA/P²` — 1.0 is a circle |
| `enclosing_d_px` | `minEnclosingCircle` diameter — what a `Ø` callout binds against |
| `centroid` | normalised |
| `holes[]` | the regions filled inside it: each with `centre`, `enclosing_d_px`, `circularity` |
| `parent` / `children` | nesting, so a bore is known to sit inside a boundary |
| `stroke_px` | boundary stroke width, for the centreline correction `InkFace` already makes |
| `source` | `ink_loop` |
| `notes` | `seal_px`, `bridge_px`, `open_px`, `frame_rejected`, … |

Rejected outright, before binding, and each rejection recorded with its reason: components
touching the page border, and components spanning more than `MAX_SPAN_FRAC` of **both** axes
(the sheet frame — measured as a live risk, §7).

**No size floor.** `MIN_FACE_FRAC` is what cuts through the real distribution (accepted faces
start at 0.0125, rejected top out at 0.0096) and it is the wrong instrument here: a small
part on a big sheet is a legitimate candidate, and binding — not area — is what promotes it.
Candidates below `HOLE_MIN_FRAC` stay hole candidates rather than boundaries.

---

## 4. Binding — where the answer is actually decided

This is the point of the lane. The kernel already ranks evidence
(operator 6 › `ocr_callout` = `vlm` = `ink_span` 5 › `ocr_positioned` = `cv` 4 ›
`constraint_graph` 3 › `guess` 1). Loop candidates enter as geometry to bind *against*:

1. **A diameter callout binds to a circular candidate.** `Ø61` with a leader whose far
   endpoint lands on or inside candidate *C*, and `C.circularity ≥ 0.8`, binds `Ø61` to
   `C.enclosing_d_px`. Rank `ocr_callout` (5).
2. **That binding recovers scale.** `61 mm / 949 px = 0.0643 mm/px`, independent of
   dimension lines. This matters: `ink_dimensions` needs extension lines at both ends and
   reaches **≥ 2 spans on only 45 %** of the corpus. A diameter callout needs neither.
3. **The recovered scale cross-checks every other candidate.** With mm/px in hand, `Ø50`
   should bind to a hole of 778 px inside `C`, and `9-Ø4.5` to nine holes of 70 px. Agreement
   is corroboration and is recorded; disagreement beyond tolerance is a `scale_conflict`
   clarify, not a silent average.
4. **Linear callouts bind to bbox extents** the way `dimension_binding` already binds bands
   and spans — unchanged, with candidates as additional targets.
5. **Nesting supplies topology for free.** A bound boundary with bound holes inside it is a
   base profile with cut features; no VLM proposal is needed for that structure. The model
   keeps proposing what the ink cannot show (which view, what operation, thickness).

### 4.1 Abstention is the contract

**A candidate that nothing binds to is not a part.** If no callout binds to any candidate,
the lane returns candidates and *no boundary*, and the job clarifies. It must never fall back
to "the largest one" — that is exactly the failure mode of §5.3 in the diagnosis, where the
largest full-ink region was the bore. Ranking by area is how the wrong answer got produced;
it must not survive into the replacement.

---

## 5. What the silhouette becomes

`reprojection_masks` currently rasterises the single face polygon. With this lane the mask is
**the bound boundary minus its bound holes** — an annulus for the ring, which is the correct
projection of a ring's silhouette and something the current lane cannot represent at all.

Unbound holes are not subtracted, and the mask records that it is approximate, so §6 stays
advisory for that page rather than silently comparing against an incomplete mask.

---

## 6. Gating and switches

| switch | default | meaning |
|---|---|---|
| `FACTORY_INK_LOOPS` | **0** | the lane. Off until measured on goldens. |
| `FACTORY_INK_LOOP_SEAL_MM` | 0.4 | pinhole seal |
| `FACTORY_INK_LOOP_BRIDGE_MM` | 1.8 | reconnect construction-line cuts (≥ open) |
| `FACTORY_INK_LOOP_OPEN_MM` | 1.2 | de-spur the filled region |

Register all four in `ALLOWED_SWITCHES` so a Phase-0 style A/B can move them per job.

**The sketch verdict gates the lane.** `sketch_verdict.page_verdict(...).verdict == "printed"`
is a precondition: on a hand sketch the loops are not to scale and a recovered mm/px is
meaningless. `mixed` runs the lane but marks the scale advisory. This is the dependency the
verdict was built for.

`ink_faces` is **not** removed. It is correct where it fires and cheaper; the loop lane runs
when it declines, and both write candidates so the resolver sees the union.

---

## 7. Risks, each already observed

* **The sheet frame fills into one blob.** Measured on `182-260302`: a single component at
  **0.776** of the page. `MAX_SPAN_FRAC` on both axes should reject it — verify it does before
  trusting any coverage number, because a frame that survives is a candidate that will
  swallow a callout.
* **Merged regions.** `250-260625` yields 0.1915 where the face lane gave 0.1175 — plausibly
  the plate merged with its side view across the bridge. Bridging is the operator most likely
  to over-connect; its size is a measured parameter, not a chosen one.
* **The title block is always a candidate.** By design — it is rejected by binding, not by a
  filter. Verify it never binds a `Ø`.
* **Text.** Glyph counters fill into small blobs. They stay under `HOLE_MIN_FRAC` and never
  bind, but they are volume in the candidate list; cap the list and record the cap.
* **Cost.** One extra fill + two morphology passes per page, all OpenCV. Negligible beside a
  VLM call, but measure it — the ink lane runs on every page.

---

## 8. Acceptance — what must be true before the default flips

1. **Ring class:** the boundary binds `Ø61`, the bore binds `Ø50`, nine holes bind `9-Ø4.5`,
   and the recovered scale agrees within 2 % across all three.
2. **No regression:** on the 21 files where `ink_faces` finds a face today, the loop lane's
   bound boundary agrees with it (IoU ≥ 0.95) or is demonstrably better on inspection.
3. **Coverage:** bound boundaries on the 39 printed files, against today's **41 %**. This is
   the number the lane exists to move.
4. **Zero false boundaries:** no page returns a boundary that binding did not support. This
   gate outranks coverage — §5.3 showed that coverage bought with a wrong answer is a
   regression.
5. **Goldens:** outline IoU ≥ 0.9 against hand-verified outlines (Phase 2's stated gate),
   which needs the ten verified stubs.
6. **STL pairs:** the decisive check, and still blocked on §7 item 1 of the plan.

Gates 1–4 can run now. **5 and 6 cannot**, and until they do, the lane stays default-off:
this spec can show the ring is read correctly; it cannot show the solid is right.

---

## 9. Honest status of this spec

The pipeline in §2.1 was prototyped and **checked on one page** — the ring — where it
recovers Ø61 cleanly. Three further pages produce plausible candidates whose correctness is
**unverified**, and one (`182`) exposes the frame risk in §7. The binding in §4 is **not
built**; it is a design against the resolver's existing ranks. No coverage number is claimed.

The prototype is archived as `phase0-2026-09-05/loop_candidate_proto.py` so §8's gates 1–4
can be run against the same code that produced the picture.

---

## 10. BUILT 2026-09-05 — and gate 2 fails

`vision/engineering_parser/ink_loops.py` (candidates) and `loop_binding.py` (diameter
binding + scale), switches registered, **default OFF**, 13 tests.

### 10.1 What the build changed in the design

* **The frame does not just need rejecting — it swallows the part.** A sheet frame encloses
  the whole drawing, so filling its interior makes one blob and the part disappears into it.
  §7 listed this as a risk; it is real, and the fix is to refuse to FILL a background region
  spanning both axes, not merely to reject the component afterwards. Synthetic test pins it.
* **§3's `holes[]` cannot be reconstructed by morphology.** A centreline across a bore cuts
  it into quadrants, and re-joining them needs a kernel wider than the line — but the line
  separating a bore from its annulus is *exactly as wide*. Measured: a 6 px re-join merged
  the ring's bore into its annulus. Telling them apart needs a line's EXTENT, not its width.
  The existing circle detector was tried as the alternative and finds nothing on these
  drawings. So inner regions are reported **as found, fragments included**, and a fragmented
  bore stays **unbound** — `Ø50` is reported unbound rather than bound to a quadrant. A test
  pins that, because binding a fragment would be a confident wrong diameter.

### 10.2 Gates

| gate | result |
|---|---|
| 1 — ring class binds and recovers scale | **PASS** on the synthetic ring: boundary binds `Ø61`, mm/px within 4 % of truth, `scale_agrees`. The bore does not bind (§10.1). |
| 2 — no regression vs `ink_faces` on the 21 it reads | **FAIL.** Best-of-candidates IoU: median **0.561**, only **3 of 21 ≥ 0.80**, **9 of 21 < 0.50**, max 0.979. |
| 3 — coverage on the 39 printed | a candidate on 38/39, but see below |
| 4 — zero false boundaries | **PASS** by construction: no binding, no boundary; tests pin it |

**Gate 3's 97 % is not a coverage win and must not be quoted as one.** `ink_faces`' 43 % is
"found what it believes is the part"; the loop lane's 97 % is "found at least one closed
region", which is what a proposal lane does by definition. Without binding it is not an
answer. The comparable number needs OCR callouts on every page and linear-dimension binding
(§4 item 4), neither of which is built.

**Gate 2 is the real finding.** Where `ink_faces` does produce an answer, the loop lane's
candidate set often does not contain a region resembling it — not merely ranks it below the
largest, but does not contain it. Two readings, and they need different work:

* candidate generation is losing the part on those pages (the fill/bridge/de-spur reshapes
  it, or it merges with neighbouring geometry), or
* `ink_faces`' answers are not truth and are the wrong reference to gate against.

**Which one is true cannot be settled without hand-verified outlines.** That is Phase 2's
stated gate and §7 item 2 of the plan — ten golden stubs, two hours of an engineer. Until
then the lane stays default-off: it reads the ring correctly, and there is no evidence it
reads the corpus correctly.

### 10.3 Reproducing

`phase0-2026-09-05/loop_gates.py` → `loop_gates2.json` (per-file verdict, face, best-IoU).

---

## 11. Linear binding built (§4 item 4) — and gate 3 is **1 of 39**

`loop_binding.bind_linears` / `choose_boundary`, plus `parse_linears`. 20 tests.

**No new binding logic was written.** The kernel's `bind_plate_extent` already takes the
width from the horizontal band and the height from the vertical one; this offers each loop
candidate to it as an outline. What the lane adds is the check that logic could not make on
its own:

> A binding to a bbox implies a scale on **each** axis, and a drawing is to one scale, so
> the two must agree. `skew = |sx − sy| / mean`, and a candidate over `AXIS_AGREE` (0.08) is
> **not** the thing those numbers dimension.

That is what area ranking could never do: it separates a candidate that genuinely carries
the printed dimensions from one that merely sits near them. It caught an error in its own
first test — 150 mm over 600 px and 90 mm over 400 px are two different scales, so a
600 × 400 px plate 150 mm wide is 100 mm tall, not 90.

`choose_boundary` prefers a diameter-bound circle, falls back to the consistent linear
candidate, and returns **no boundary** when neither holds.

### 11.1 A repo-wide gap found on the way: full-width digits

Japanese OCR returns `２０` and `ｔ=３.0` as readily as `20` and `t=3.0`, and **nothing in
the repo normalises them** — no `NFKC` anywhere in `kernel/` or `vision/`, so every `\d` in
the number path is blind to them. On one sampled page, 12 of 41 OCR items were bare numbers
and several were full-width. `parse_diameters` and `parse_linears` now fold NFKC first.

This is fixed *inside this lane only*. The same gap plausibly affects `merge.py`'s
diameter/linear/gauge readers, which handle a full-width `ｔ` but not full-width digits.
Worth a separate look; not changed here unprompted.

### 11.2 Gate 3, measured end to end with the live OCR server

Every page rendered at 200 dpi, read by the H200 PaddleOCR service, bound by
`choose_boundary`. A file counts only when a callout actually binds:

| verdict | files | `ink_faces` | **bound** | via diameter / linear |
|---|---|---|---|---|
| printed | 39 | 16 (41 %) | **1 (2 %)** | 1 / 0 |
| mixed | 19 | 3 (15 %) | 2 (10 %) | 2 / 0 |
| sketch | 11 | 1 (9 %) | 2 (18 %) | 0 / 2 |

**The lane does not work on real drawings.** Re-running with the NFKC fix changed nothing,
so full-width digits were not the blocker. Of the 38 unbound printed files, **34 report
`no_candidate_with_two_axes`**: no candidate has both a width and a height number in its
bands. Two more report `axes_disagree`.

Diagnosing two of them shows why, and it is not the binder:

* On `143-260702`, the candidates are the title block and small regions; the largest has no
  numbers in its bands at all, and the next binds a width with no height.
* On `182-260302`, there is exactly **one** candidate at 0.776 of the page — the sheet frame
  again. Its span is 0.839 × 0.934, and `MAX_SPAN_FRAC` is 0.85, so it slips under the
  frame guard by 0.011 and swallows the part. The §10.1 fix is correct and its threshold is
  brittle.

### 11.3 What the two failing gates agree on

Gate 2 (best-of-candidates IoU median 0.561) and gate 3 (1 of 39 bound) are the same finding
from opposite ends: **the candidate set frequently does not contain the part**, so no binder
can pick it. The binder is not the weak link — candidate generation is.

Whether that is fixable by tuning (the frame guard, the de-spur size) or is another premise
failure **cannot be told apart without hand-verified outlines**. Every threshold moved
without them is a guess, and this document already records five hypotheses that looked
reasonable and were wrong.

**The lane stays default OFF.** It reads the ring correctly; on the corpus it binds one
drawing in thirty-nine. `§7 item 2 — ten golden stubs, two hours of an engineer` is now the
single blocking dependency for the whole lane, ahead of any further code.

---

## 12. The frame guard, fixed — and what it exposed

`182-260302` is a **部品見積依頼書 quotation-request form**. The lane was outlining the
form's border and calling it the part; the real part is the 80 × 80 flanged plate with a
φ12 bore, 4-M8 and 4-M5 taps and R5 corners, drawn at 1:1.5 inside it. Picture:
`phase0-2026-09-05/182-form-border-read-as-the-part.png`.

**The defect.** The guard required a span over `MAX_SPAN_FRAC` on **both** axes — an AND.
That border spans 0.839 × 0.934 and missed on width by 0.011.

**The fix, and why it is not just a nudged threshold.** Widening `MAX_SPAN_FRAC` would move
one number until this page passed. Instead the guard now also rejects on **bbox coverage**
(`MAX_BBOX_FRAC`, 0.70), which is the structural statement: *a part cannot occupy 78 % of a
sheet that also carries a title block and dimension rows — a frame, a form border or the
table around them can.* One rule, no conjunction to slip through, and it catches the same
object whatever its aspect. Applied at both the fill and the candidate step, and pinned by a
test whose fixture is constructed to slip the old rule and be caught by the new one.

### 12.1 What it exposed: the fix is right and not sufficient

On 182 the lane now returns **no candidate at all** rather than the form border. That is the
contract working — an abstention beats a confident wrong boundary, and gate 4 is stronger
for it — but the part is still not recovered. Filling every enclosed region turns all **305**
of the form's table cells into solid blocks, and the part is joined to that mass through its
own dimension lines, so it is rejected along with the frame. A minimal bridge (1.2 mm,
`bridge = open`) does not separate them either; both settings give zero candidates.

### 12.2 Corpus effect

| | before | after |
|---|---|---|
| printed, **bound** | 1 / 39 (2 %) | **2 / 39 (5 %)** |
| mixed, bound | 2 / 19 | 2 / 19 |
| sketch, bound | 2 / 11 | 2 / 11 |

One more drawing binds, nothing regresses, and one confidently-wrong boundary is gone. The
lane is still at 5 % against `ink_faces`' 41 %, and §11.3 stands unchanged: **candidate
generation, not the binder, is the weak link**, and filling table cells is now a named part
of why. Ten verified goldens remain the blocking dependency.

---

## 13. Table-cell filling, fixed — bound rate doubles again, and the containment problem is named

§12.1 left the lane returning nothing on `182`: filling every enclosed region turned the
form's **305 table cells** into solid mass, and the part joined it through its own
dimension lines.

**The rule is structural, not a size cut-off.** `title_block.py` turned out to be text-only
— it never locates a table geometrically — so there was nothing to reuse. What defines a
cell is that it is a **rectangle whose ruled edges are SHARED with its neighbours**, because
one line draws a whole row or column; a part interior is bounded by its own outline and
lines up with nothing. `_table_cells` marks a region a cell when it is ≥ 0.85 rectangular
**and** shares an edge (within 6 px) with ≥ 3 other rectangles **on both axes**. Those are
not filled. Switch `FACTORY_INK_LOOP_TABLE_GUARD`, default on, registered.

Circles never qualify, which matters: a **hole pattern** is the repeated feature a size or
count rule would confuse with a grid, and a test pins that a 3 × 4 bolt pattern is untouched
and still arrives as twelve inner regions.

### 13.1 Corpus effect — the three fixes today, in order

| | printed files bound |
|---|---|
| as built (§11) | 1 / 39 (2 %) |
| + frame guard by bbox coverage (§12) | 2 / 39 (5 %) |
| + table-cell guard (§13) | **4 / 39 (10 %)** — 3 by diameter, 1 by linear |

`mixed` 2/19 and `sketch` 2/11 are unchanged throughout, and no wrong boundary was
introduced: every gain is a drawing that now binds, not one that now guesses.

### 13.2 What it exposed, one level down: containment is recursive

On `182` the lane now yields 21 candidates instead of none — and **the part is not among
them.** The top candidate is the form's **drawing area**, the empty panel below the title
block, which contains the part and swallowed it when filled. Picture:
`phase0-2026-09-05/182-drawing-area-swallows-the-part.png` (red = drawing area, green =
header row).

That is the same failure as the frame, one level in, and it will not be fixed by a third
guard. **Any enclosed area that contains the part will swallow it when filled** — sheet
frame, form border, drawing panel — and each sheet nests a different number of them, so no
absolute depth or size rule separates a container from a part.

The design answer is already implied by §4's "propose, don't decide": **emit a candidate at
every nesting level** and let binding choose, instead of filling once, globally, and hoping
the right level falls out. That is a change to §2.1's pipeline, not another guard, and it
should be specified before it is built — the same discipline that killed the five
preprocessing hypotheses in the diagnosis.

**Specified: `MULTI-LEVEL-CANDIDATES-SPEC-2026-09-05.md`.** Recursion, not a fourth guard:
each container is cropped and inset so its own boundary becomes the sub-image's border, and
the unchanged lane runs inside it. Feasibility-checked — cropping `182` to its drawing panel
surfaces the **80 × 80 plate** and the **side view** as separate candidates. Raw contour-tree
holes were tried first and rejected: the ring's enclosed region is fragmented (816 × 745 px,
circularity 0.169, against a true 949 px disc at 0.878), so levels must each be filled, not
merely enumerated.

Until then the lane binds 10 % of printed drawings against `ink_faces`' ~40 %, and stays
**default OFF**. Ten verified goldens remain the blocking dependency: three structural fixes
have each doubled a number today with no reference to say whether the answers are right.

---

## 14. Multi-level BUILT — and the STL pairs arrived, so it is finally graded: **0 / 5**

Recursion built to `MULTI-LEVEL-CANDIDATES-SPEC-2026-09-05.md`: `_candidates_in` recurses
into containers, cropping and insetting past the boundary stroke; candidates carry
`level` / `parent` and report **page** coordinates; duplicates across levels are merged at
IoU ≥ 0.9 keeping the deeper; the cap is round-robin by level so deep levels are not
crowded out. 30 tests. Switch `FACTORY_INK_LOOP_MAX_LEVEL` (3), registered.

**Its own gates pass:**

| gate | result |
|---|---|
| 1 — `182`'s plate is a candidate | **PASS** — 686 × 721 px at level 1, `parent=loop1`, and the side view (520 × 90) as a separate candidate |
| 2 — the ring does not regress | **PASS** — 949 × 915 px, circularity 0.88, still level 0 |
| 3 — no new false boundaries | PASS by construction; tests pin it |
| 4 — bound rate, 39 printed | 4 → **5 / 39 (12 %)** |
| 5 — cost | median **1.20 s → 1.68 s** per page (+40 %); CPU-only, negligible beside a VLM call |

### 14.1 Then the ground truth arrived

The five drawing + STL pairs were restored to `cad_drawings/stl/stl/`, stem-matched. Truth
reads back exactly as the plan's §1.1 table (495 × 660 × 6 · 600 × 480 × 15 · 186 × 80 × 8 ·
1150 × 600 × 191 · 220 × 762 × 19), so it is the same corpus.

Binding a boundary on each and converting its pixel extent to mm at the recovered scale:

| pair | bound | implied W × H | truth W × H | error |
|---|---|---|---|---|
| complex_drawing_1 | no | — | 660 × 495 | — |
| complex_drawing_2 | no | — | 600 × 480 | — |
| easy_drawing_1 | no | — | 186 × 80 | — |
| normaldrawing_1 | no | — | 1150 × 600 | — |
| normaldrawing_2 | **yes** | **70.3 × 69.7** | **762 × 220** | **91 %** |

**Bound 1/5. Correct 0/5.**

### 14.2 What that costs a claim made earlier today

§11 introduced the two-axis scale check and said it was *"what area ranking could never do:
it separates a candidate that genuinely carries the printed dimensions from one that merely
sits near them."* On `normaldrawing_2` it bound a **663 × 657 px near-square** region to two
`70` callouts at **skew 0.009** — near-perfect agreement, and the part is 762 × 220.

**Consistency is necessary and nowhere near sufficient.** Two equal numbers around a square
detail view agree perfectly at a scale that has nothing to do with the part. Nothing in the
lane asks whether the bound candidate is *the part* rather than a self-consistent detail, and
that is not a threshold to tune — it is the same class of gap as the five refuted
preprocessing hypotheses.

### 14.3 The honest position

Four structural fixes today moved the bound rate 1 → 2 → 4 → 5 of 39 printed drawings. With
truth now in hand, the lane scores **0 / 5** on the pairs. Every one of those gains measured
**productivity, not correctness**, exactly as §5.3 warned when the full-ink variant found the
ring's bore: *"coverage bought with a wrong answer is a regression."*

The lane stays **default OFF**, and its next step is not another fix. It is the STL gate —
now runnable — telling us what the whole pipeline does on these five, so the lane is judged
against the part rather than against `ink_faces`.
