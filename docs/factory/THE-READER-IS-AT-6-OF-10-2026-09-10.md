# The pipeline reads 6 of 10 drawings correctly. The gate has been reporting 2 of 13.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-10** · Corpus: the 13 customer pairs · tol 2 %

## The finding

`run_stl_gate` compares our solid with the **customer's STL**. On five of these sheets the
customer's STL is the **formed or welded part**, while the drawing asks for the **flat
blank** — and says so in handwriting at the foot of the sheet:

| sheet | what the drawing says | what the pipeline made | STL truth | STL verdict |
|---|---|---|---|---|
| `3d_3_1` | **9t × 100 × 446** = 2枚 黒皮 | **[446, 100, 9]** | [360, 100, 49] | FAIL, "82 % off" |
| `3d_3_3` | **9t × 100 × 310** = 1枚 黒皮 | **[310, 100, 9]** | [360, 100, 49] | FAIL, "82 % off" |
| `3d_3_2` | 9t × 100 × 360 = 2枚 黒皮 | [360, 100, 12] | [360, 100, 49] | FAIL |
| `3d_4` | 板厚 6 t, φ128 disk | [128, 128, 6] | [128, 128, 6] | PASS |
| `3d_4_1` | rib 70 × 150 × 15 × 15, 板厚 9 | [70, 17, 15] | [70, 150, 9] | FAIL |

**`3d_3_1` and `3d_3_3` are read exactly right and scored as 82 % misses.** Their STLs are
the formed bracket; ours is the blank the sheet orders. No pipeline change makes those two
numbers equal, and trying would mean breaking a correct reader until it matched a body the
drawing does not describe.

## Scored against the drawing instead

| | |
|---|---|
| **STL gate** | **2 / 13** |
| **Sheet** | **6 / 10 judged** (3 unscored — see below) |

Six read correctly: `3d_3_1`, `3d_3_3`, `3d_4`, `complex_drawing_1`, `normaldrawing_1`,
`normaldrawing_2`. Four of those six are scored FAIL by the STL gate.

That is the difference between a reader that mostly works and one that mostly does not,
and the project has been steering by the wrong number — including me, earlier in this same
push, when I wrote that nine fixtures were blocked by the gauge lane.

## What is actually wrong, on the four that miss

* **`3d_3_2`** — [360, 100, **12**] against the sheet's 9. Outline exact; the thickness came
  off the side view's web (12) instead of the handwritten 9t.
* **`3d_4_1`** — [70, **17**, **15**] against 70 × 150 × 9. A genuine miss: the rib's B
  dimension was not read.
* **`complex_drawing_2`** — [**531.6**, 480, 2.0] against 500 × 480 × 2.0. Thickness exactly
  right, width 6 % over.
* **`easy_drawing_1`** — NO-CAD, the impossible-arc path.

Every one of those is a specific, addressable reading error. None of them is "the pipeline
cannot model sheet metal".

## How the truth file was extended

Twelve of thirteen sheets now carry a hand read. Two rules were kept:

1. **`3d_1` has no entry.** Its own read is broken — pixel coordinates escaping as
   millimetres — and no truth was written for a sheet nobody read by hand.
2. **`3d_2` and `3d_5` carry `thickness_mm: null`.** They are the same drawing and its
   material note reads `SUS304 2B` followed by a mark that could be a gauge or a quantity.
   The scan does not settle it, so those pages are skipped rather than guessed. A wrong
   number in the file everything else is measured against is worse than a missing one.

## What this changes about the next steps

The ranking in `ARCHITECTURE-REVIEW-2026-09-10.md` had "finish the truth file" first, and
this is why. The three items under it now read differently:

* **Forming is still the largest gap** — but it is a gap in what we *emit for a quote*, not
  evidence that the reader is failing. A customer wants the formed part; we produce the
  blank correctly and stop there.
* **`3d_3_2`'s thickness and `3d_4_1`'s B dimension** are now the two most valuable single
  fixes in the corpus, because each is one number away from a correct part.
* **The STL gate should keep running** — it is the manufacturing check — but it should be
  quoted alongside the sheet verdict, never alone. `run_stl_gate` now prints both.
