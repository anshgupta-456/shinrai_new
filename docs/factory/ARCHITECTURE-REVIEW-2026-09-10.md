# What is actually wrong with the Factory CAD pipeline

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-10** · Written from a day of measured runs on the Phase-0 box
Corpus: the 13 customer pairs · Gate: `eval/run_stl_gate.py` at tol 2 %

> **Superseded 2026-09-14.** Qwen runs on every drawing. The confidence skip named below
> no longer exists, and the skip-score (`FACTORY_PIPELINE_A_MIN_CONF`, `combined_conf`)
> is gone too. Live map: [`FACTORY-END-TO-END-PIPELINE.md`](FACTORY-END-TO-END-PIPELINE.md).

## 0. The short answer

**The CAD kernel is not the problem.** Constraint graph → SketchIR → verify →
CadQuery/STEP does exactly what it is told, deterministically, and every fixture whose IR
is right comes out right. Where a sheet was read correctly the solid matches the
customer's own STL to within tolerance.

**The reader is weak on these faxes, and under it sits a worse problem: the pipeline could
not tell when a lane had stopped working.** Every capability failure found today had been
in place for days or weeks and none of them raised anything. Not one was a wrong
algorithm. They were an unread key, an unreachable branch, a missing package, a symbol one
module knew and another did not.

## 1. The failure class that dominates: silent degradation

Six distinct capability outages found in one day, each invisible from outside:

| What was broken | How it looked | Cost |
|---|---|---|
| OCR service 500 on every read (`setuptools` missing) | `/health` said `healthy` — the import is deferred | **the whole text lane, every job** |
| `arc_relief` read `chunk["content"]`; the rescue writes `chunk["text"]` | nothing; the lane truthfully said "no radius found" | the R551/R576 arc = 64 % of `normaldrawing_1` |
| `apply_sheet_corrections` re-derived its own `ocr_text` and got `""` | same | same lane, second cause |
| `arc_to_chord` registered, but its only entry demanded `bend_geometry` | `cad_j_repair: None`, if you knew to look | `easy_drawing_1` NO-CAD |
| φ spelled four different ways in four regexes | a hole became an outline number | holes on every fax |
| A job with **no solid** reported `status: ready` | operator, API and gate all told it was done | `3d_1` |

The common shape: **a lane that cannot report its own failure is indistinguishable from a
drawing that had nothing for it to do.** `circles.py` states this in its own docstring —
"Graceful degradation that says nothing is indistinguishable from a drawing with no holes
in it" — and then three other lanes did exactly that.

There are **74 `except Exception:` handlers** in vision + kernel that return a default
without a word. Most are legitimately fail-soft. The dangerous subset is on the geometry
path, where "nothing found" is a *plausible* answer and therefore never questioned.

**The rule this suggests:** fail-soft is right; fail-soft **and silent** is not. Every
rescue path should be able to say that it did not run.

## 2. The second class: the same knowledge written down twice

The φ alphabet existed in four regexes across three modules, no two alike. `⌀` was a
diameter to `reasoner` and a stray character to everyone else; `の` the reverse. Nothing
fails when these disagree — a callout is a hole in one place and a bare number in the next,
and the hole simply disappears.

Also of this class: `ocr_text_from_ingest` reads `content` **or** `text`, and one call site
open-coded `content` alone. And `arc_to_chord` was gated correctly *inside* the repair loop
while being unreachable *outside* it.

**The rule this suggests:** where two readers must agree, they share the definition, not a
copy of it. `factory_kernel/ocr_alphabet.py` now holds that one.

## 3. What the gate can and cannot tell you

The gate scores against the **customer STLs**, not `drawing_truth.json`. On several
fixtures those are the **formed** part while the pipeline correctly emits the **flat
blank** — one or two axes match exactly, ours' Z is a stock gauge (3.2, 9, 12, 2), truth's
Z is a formed depth (45.5, 49, 15). `complex_drawing_2` is scored a failure for answering
`t=2.0mm` on a sheet that says `t=2.0mm`; its own truth entry records
`stl_matches_sheet: false`.

**So "N/13" understates the reader by an unknown amount**, and chasing it directly leads to
the wrong fix — it invites making the pipeline match a body the drawing does not describe.
Finishing `drawing_truth.json` and scoring against it is worth more than any single
pipeline change below.

## 4. What is a genuine capability gap, not a bug

**Forming.** No fixture in the corpus has bend evidence in its OCR — all 13 tested,
`bend_evidence` returns `None` on every one. The bend lane cannot fire from text here, and
six or more fixtures are a flat development scored against a folded part. The aggressive
fallback that once existed turned a flat 80×80×8 flange into a 160 mm bracket, which is why
it was removed; re-adding inference without new evidence would regress the fixtures that
currently pass.

**Holes.** Measured sweep (`CV-HOLE-DETECTION-2026-09-10.md`): at shipped thresholds the
Hough lane finds **zero** on 4 of 5 drawings carrying 3, 6, 9 and 19 holes — and lowering
the threshold floods (35 against 9 true, 46 against 19, 160+ at acc70). No threshold
recovers the counts, because the false candidates are glyphs and arrowheads with complete
rings of their own. **Do not lower it.** An invented hole is a feature nobody drew, at
coordinates nobody read, in a part someone may cut.

The way in is not sensitivity. It is to stop asking detection to *discover* a count the
drawing already *states*: `3-φ8.2` gives both count and diameter, and the evidence
hierarchy this product runs on everywhere else says OCR owns numbers while CV owns
position. Confirming a stated count fails safe — no callout, no injected holes.

## 5. Ranked, for whoever picks this up

1. **Finish `drawing_truth.json` and score against it.** Until flat-blank and formed-part
   truths are separated, the headline number measures the corpus, not the pipeline.
2. **Holes from callouts, not from sensitivity.** `n-φd` is already parsed by
   `hole_pattern`; place that many holes, flag `hole_position`, let the operator move them.
3. **Forming.** The largest geometric gap, and the one needing real new evidence — side
   views, fold lines, or a VLM asked one bounded question. Not a threshold.
4. **Audit the remaining silent handlers** on the geometry path specifically.
5. **`3d_1`** — pixel coordinates escaping as millimetres (Ø9710 mm entities, a 29 640 mm
   dimension). One fixture, one broken read, now honestly reported rather than shipped.


---

## 6. Addendum, same day: nineteen switches the deploy could not set

Every switch read through `switches.switch_on` was missing from
`deploy/product/docker-compose.factory-cad.yml`. All nineteen. The code could turn a lane
on and the deploy could not, so each ran at its coded default with no way to change it
short of rebuilding the image.

That covered **`FACTORY_ALWAYS_EMIT`**, the founder's standing directive, and the entire
ink lane — `ink_faces`, `ink_holes`, `ink_dimensions` — built for this corpus. It also
covered `callout_reread` and `view_crops`, both documented as "OFF", which in practice
meant unturnable-on.

Fixed, wired with EMPTY defaults so `switch_on` keeps its coded default and there is no
second copy to drift. A test pins reachability and the empty form, and both mutations are
proven.

### And what it let me measure

With `callout_reread` finally switchable, I ran it on `3d_4_1` — the fixture whose rib
table reads `７ｏＸＳｏゝiＳぇiぱ` on the whole page but **70 / C25 / x15 correctly from a
full-resolution crop**. It changed nothing: same `[70, 17.0, 15]`, same 30 s.

The reason is in the log — `pipeline_a_miss`. `callout_reread` lives inside Pipeline A
(`pipeline_a.py:421`, and it *is* called in production — I claimed otherwise for a few
minutes on the strength of a `head -8` that happened to list only test files, and that was
wrong). Pipeline A misses its confidence gate on this drawing, so its dimensions are
discarded and the VLM's read wins regardless of how well the callouts were re-read.

So the lane is fine and the switch now works; the fixture is blocked upstream of both, at
`FACTORY_PIPELINE_A_MIN_CONF`. Improving a lane whose output is thrown away is the kind of
work that measures as zero, and it is worth knowing that before spending a day on it.

### Where 3d_4_1 and 3d_3_2 actually stand

Neither is a parsing bug:

* **`3d_4_1`** — "150" is not in the OCR (`Ｓｏ`), and the page is 1695 x 1137, the lowest
  resolution in the corpus. A full-res crop recovers 70, C25 and 15 but reads 150 as
  "1.5" — a hallucinated decimal, which is worse than a miss because it is plausible.
* **`3d_3_2`** — the `9t` is handwritten and not machine-readable at all; the thickness the
  harvest *does* find is 6.0 out of the noise `ヨーł6`.

Both need the VLM asked one bounded question about one region, which is the recommendation
already standing at item 2. Neither needs a parser change.
