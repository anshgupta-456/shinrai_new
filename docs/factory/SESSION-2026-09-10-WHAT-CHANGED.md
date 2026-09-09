# One night on the Factory pipeline: what changed, what did not, and why

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-10** · Box: `saveenas@192.168.30.206` · Corpus: the 13 customer pairs

## The headline, stated plainly

**The gate is 2/13, the same as when the night started.** Twelve fixes landed, every one
measured, and the score did not move. That is the honest result and it needs saying before
anything else.

It did not move because the two things standing between this corpus and a higher number
are **not bugs**, and the number itself is **partly measuring the wrong thing**:

* Six or more fixtures are a **flat blank scored against a formed part** — the pipeline is
  right and the comparison is wrong (`complex_drawing_2` answers `t=2.0mm` on a sheet that
  says `t=2.0mm`, and its own truth entry records `stl_matches_sheet: false`).
* **Forming** and **hole recovery** are capability gaps with no evidence in the source to
  drive them: `bend_evidence` returns `None` on all 13, and the Hough lane finds zero holes
  on 4 of 5 drawings while lowering the threshold floods.

## What did change, measured

| | before | after |
|---|---|---|
| OCR text lane | **500 on every read**, `/health` said healthy | working — 71 items / 376 chars on the page that returned 500 |
| `normaldrawing_1` | 10.0 vs 3.2 truth, *wrong size/aspect, 212 % off* | **[1150, 550, 3.2] vs [1150, 550, 3.2]** — exact envelope |
| `3d_4` | NO-CAD in 5.1 s | **PASS** |
| `3d_4_1`, `3d_3_2` | NO-CAD in 5.1 s | emit solids (30–40 s of real work) |
| `normaldrawing_2` | NO-CAD | 4 % volume error on an exact envelope |
| `easy_drawing_1` callout | nothing | **`4-φ5.5` read — count AND diameter** |
| solids emitted | 8/13 | **11/13** |
| kernel tests | 758 pass / 1 fail | **789 / 789** |
| jobs that lie about their state | 3 | 0 |

## The twelve fixes

1. **OCR service returned 500 on every read.** `paddlepaddle` imports `setuptools` at
   runtime without declaring it; a `uv venv` does not ship it. `/health` stayed green
   because the import is deferred to first use, so every readiness probe passed against a
   lane that could not read a character.
2. **A job with no solid reported `status: ready`.** `readiness` fell but `status` did not,
   so operator, API and gate were all told a drawing was done while no model existed.
3. **An impossible arc crashed the job** with an empty clarify list — the operator was told
   nothing. Now a stated blocker.
4. **…and then cost the whole part.** An arc under half its own chord now becomes its
   chord: one square corner instead of a lost 80×80×8 flange.
5. **A registered repair operator was unreachable** — gated correctly inside the loop, whose
   only entry demanded a different code.
6. **`arc_relief` read `chunk["content"]`** where the direct-OCR rescue writes
   `chunk["text"]`. Every job goes through that rescue on this box, so the lane silently
   read nothing on all of them.
7. **…and re-derived its own text at all.** It now takes the text the pipeline already had
   — 264 characters containing the R551/R576 it exists to place.
8. **A bare `3.2t` was not a gauge** unless a material word sat within 40 characters. OCR
   had dropped the word. A proposed 11.0 then snapped to a stock 10.0 and shipped labelled
   `sheet_gauge` — a number the drawing never contained, wearing the label of one that was
   read.
9. **A faxed order sheet with the part drawn on it was classified as a form** and discarded
   before geometry. Cost three fixtures the moment OCR started working.
10. **φ was spelled four different ways in four regexes** across three modules. Now defined
    once, in the two forms the contexts need.
11. **The separator in `4-φ5.5` is not a hyphen** — OCR writes U+30FC, the katakana
    long-vowel mark. One character in a class, and a callout carrying both count and
    diameter was invisible.
12. **A hole detector that crashed looked identical to a plate with no holes.** Both paths
    now report.

## Two places I was wrong, and corrected

**"Nine fixtures are blocked by the gauge lane."** Wrong — exactly one was. Checking
`drawing_truth.json` before touching the gauge showed the rest were flat-blank-versus-formed
comparisons. Had I "fixed" thickness to match those numbers I would have broken correct
readings to make a score go up.

**Adding bare `$` as a φ misread.** It reads `normaldrawing_1`'s `$13` correctly, and it
also invents a φ1 from `$1：+!+77-9` and a φ3 on a sheet whose callout is φ10 — about one
in three. A diameter invented from noise is worse than one missed, because it can be
assigned to a hole and cut. `$` is now admitted only after a count prefix. `O` stays bare:
it produced no false reading anywhere in the corpus, and the repo's own test asks for it.

## What I deliberately did not do

**Lower the hole-detection threshold.** It is the obvious move and it is wrong: the lane
goes from finding nothing to returning 35 against a truth of 9, 46 against 19, 160+ at
acc70. The false candidates are glyphs and arrowheads with complete rings of their own.
Full sweep in `CV-HOLE-DETECTION-2026-09-10.md`.

**Add bend inference.** No fixture carries bend evidence in its OCR. The aggressive
fallback that once existed turned a flat flange into a 160 mm bracket, which is why it was
removed; re-adding it without evidence would regress the two fixtures that pass.

## Next, ranked

1. **Finish `drawing_truth.json` and score against it.** Until flat-blank and formed-part
   truths are separated, the headline measures the corpus, not the pipeline. Worth more
   than any single pipeline change.
2. **Holes from callouts where a callout survives.** `easy_drawing_1` now yields
   `count=4, dia=5.5`; place them, flag `hole_position`, let the operator move them. The
   other twelve have no readable count — this is a small, honest win, not a general fix.
3. **Forming** — the largest geometric gap, needing real new evidence (side views, fold
   lines, or a VLM asked one bounded question).
4. **Audit the remaining silent handlers** on the geometry path. 74 exist; the dangerous
   ones are where "nothing found" is plausible and so never questioned.
5. **`3d_1`** — pixel coordinates escaping as millimetres. One broken read, now honestly
   reported rather than shipped as ready.

## Note on this run's records

The box went unreachable shortly after the final gate completed, so
`phase0-2026-09-10/gate-20260910-014251-all-fixes.log` was captured from the run monitor
rather than copied off the box. The JSON report for that run is still on the box at
`~/temp_data/gate_out_20260910-014251/` and should be collected when it is reachable again.
