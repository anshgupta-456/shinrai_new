# Hole detection on this corpus, measured — and why lowering the threshold is the wrong fix

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-10** · Box: `saveenas@192.168.30.206`
Detector: `vision/engineering_parser/circles.py` (Hough + ring verification)

## The measurement

Ground-truth hole counts read off the sheets (`eval/corpus/drawing_truth.json`), against
`detect_circles` on the rendered page at four accumulator thresholds and two ring-support
levels. Shipped defaults are **acc 150 / support 0.8**.

| fixture | true holes | **acc150/s0.8 (shipped)** | acc120 | acc90 | acc70 |
|---|---|---|---|---|---|
| `normaldrawing_2` | 3 | **0** | 0 | 0 | 9–12 |
| `normaldrawing_1` | 6 | **0** | 0 | 9–17 | 71–112 |
| `easy_drawing_1` | 9 | **0** | 1 | 35–36 | 160–175 |
| `complex_drawing_1` | 19 | **0** | 0 | 46–47 | 179–195 |
| `complex_drawing_2` | — | 9–10 | 122–126 | 356–384 | 470–536 |

## What it says

**At the shipped settings the lane finds nothing at all on four of five drawings** that
between them carry 3, 6, 9 and 19 holes. `cv_hole_count: 0` and `features: 0` on
`normaldrawing_2` are not a quirk of that sheet; they are the normal result here.

**And the obvious fix is worse than the bug.** There is no threshold that recovers the true
counts. The detector goes from finding nothing to flooding: at acc90 `easy_drawing_1` returns
35 against a truth of 9 and `complex_drawing_1` returns 46 against 19; at acc70 they return
160 and 179. Ring verification barely moves it (support 0.8 → 0.6 changes little), because
the false candidates are not partial rings — they are text glyphs, arrowheads and dimension
circles, which have complete rings of their own.

So lowering the accumulator would trade "no holes" for "invented holes", and an invented hole
is far more damaging: it is a feature nobody drew, placed at coordinates nobody read, in a
part someone may cut. Under-detection leaves a plate a human can correct. Over-detection
produces a wrong part that looks complete.

**The shipped conservatism is correct.** Left as-is deliberately.

## What would actually move it

Not a threshold. The candidates need a discriminator the accumulator does not have:

1. **Scale.** A hole is a known physical size (φ8.2 on a 110 mm plate ≈ 3.7 % of the part).
   Once the sheet's mm/px scale is known — `dimension_chain` already establishes it for the
   arc lane — hole radii can be bounded in MILLIMETRES instead of as a fraction of the page,
   which is what `MIN_RADIUS_FRAC` does today and why glyphs qualify.
2. **Position.** A hole is inside the part outline. Candidates outside the detected outline
   are title-block text by construction, and the outline is already found by `ink_faces`.
3. **The callout.** `3-φ8.2` states both count and diameter. Detection should be asked to
   confirm a count the drawing gives, not to discover one unaided — which is the evidence
   hierarchy this product already runs on everywhere else (OCR owns numbers, CV owns
   position and count).

(3) is the strongest and the cheapest, and it fails safe: no callout, no injected holes.

## Also fixed while measuring this

`_stamp_cv_circles` returned silently on both an exception and an unavailable backend, so
`cv_circle_count` merely stayed unset. `circles.py` states the rule in its own docstring —
"Graceful degradation that says nothing is indistinguishable from a drawing with no holes in
it" — and `cv_backend_status()` exists for exactly this; the call site never asked it. Both
paths now report.
