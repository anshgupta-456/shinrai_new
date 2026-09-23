"""§4.2 2d / §6.6 — glyph clusters: the ink's own account of where text is.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`regions.py` has always CONSUMED `clusters` and nothing produced them, so three
things the spec relies on were quietly inert:

  1. **Crops never bisect a glyph.** `snap_to_clusters(box, ())` returns the box
     untouched, so the guard was off. The spec names this as *the* way this
     design can produce a confident wrong number: a tight crop around `660` that
     clips the leading `6` makes BOTH engines read `60` and **agree**. Agreement
     is not truth, and that failure is invisible precisely because it looks like
     success.
  2. **The third source.** "Text neither engine read at all" was the source
     worth having — a callout both engines miss at whole-page resolution still
     has ink on the page, so it still becomes a region and still gets the x3
     upscale rungs that make it readable. With no producer this is always empty,
     and the ladder can only improve reads that already exist.
  3. **Region identity without a threshold.** Two engine boxes that resolve to
     the same cluster set ARE the same region — a lookup, not an IoU match.

PAIRWISE DISJOINT BY CONSTRUCTION, WHICH IS THE WHOLE POINT. Clusters are the
connected components of a binary image, and connected components of any binary
image are disjoint by definition. That is what lets region identity be a set
lookup rather than a comparison with a tolerance, so `AGREE_IOU` does not exist
anywhere in this design and cannot be reintroduced by accident.

THE ONLY SCALE IS MEASURED FROM THE PAGE, NOT CHOSEN. Characters in one callout
must join into one cluster while separate callouts stay apart, and the distance
that separates those two cases is a property of the page's own type size. So the
components are measured first, their median height taken as the glyph scale, and
the closing kernel derived from it. A fax at 98 dpi vertical and a 200 dpi
scanner therefore get different kernels from the same code, and no pixel
constant appears anywhere. The one free ratio is horizontal-gap-to-glyph-height,
which is scale-free and a property of writing, not of this corpus.

NOTHING IS FILTERED. Per §2d: prose, the title block and company names all
become regions, descend the ladder, contribute no dimension and cost only time.
Speckle is ink too — and because the ladder composites every region into ONE
contact sheet per (treatment, engine), the number of regions does not multiply
the number of calls.

DETERMINISTIC. Components are emitted in raster order and named from their
position, so the same page yields the same ids in the same order on every run —
the property `runtime/`'s `test_same_input_same_output` exists to hold, and one
that `regions.py` was breaking by naming fallback clusters from `id(item)`.
"""

from __future__ import annotations

import itertools

#: Horizontal gap, as a multiple of the measured glyph height, that still counts
#: as "inside one callout". Scale-free on purpose: it is a fact about writing,
#: not a pixel constant, so it survives 98 dpi and 200 dpi alike.
GAP_RATIO = 1.0

#: A component SHORTER than one stroke of the page's own type cannot be a glyph.
#: Typical type has a stroke about a tenth of its height. This is the fax
#: speckle floor, and like GAP_RATIO it is a ratio to the MEASURED glyph scale,
#: never a pixel count -- so it means the same thing at 98 dpi and at 200 dpi.
STROKE_RATIO = 0.1

#: A component TALLER than this fraction of the page cannot be type, so it does
#: not get a vote on how tall type is. A drawing's border frame and its outline
#: are page-scale by construction; a glyph is not.
#:
#: This is the fix for a measured collapse. Area-weighting the median stopped
#: speckle setting the scale, and let the FRAME set it instead -- the opposite
#: bias, and worse:
#:     192-DUY  tallest component 2338 px = 100% of the page -> scale 2240 px
#:     204-SK   tallest component 1549 px =  91%             -> scale  766 px
#:     029-SK   tallest component 2155 px =  90%             -> scale 1413 px
#: A closing kernel that wide merges the entire sheet, so 14 of the first 17
#: pages of a corpus run came back as ONE cluster and the ladder had nothing to
#: refine. (The docstring below used to claim the median prevented this. It did
#: not.)
#:
#: The exact fraction barely matters, which is the point -- measured at 5%, 10%
#: and 25% the resulting scale agrees within ~20% on every page tried, so this
#: is a structural fact about type, not a tuned constant.
MAX_GLYPH_FRACTION = 0.10

#: A cluster taller than this many MEASURED GLYPH HEIGHTS is not a line of type,
#: so it is not emitted. Relative to the page's own type, never to the page.
#:
#: A page fraction was tried twice and is wrong in both directions, because it
#: assumes an information density that varies wildly:
#:   * 25% kept the giants -- table borders and outlines at 9-20% of the sheet --
#:     and each needed its OWN contact sheet, turning 101 regions into 25 sheets
#:     on one rung, 307 across the grid, 614 calls for a page the design costs
#:     at 96;
#:   * 0.5%, taken from the real distribution (029-SK median 0.00003, p90 0.0011)
#:     broke every small synthetic page, where one legitimate word is 1.2% of a
#:     400x300 sheet.
#:
#: Glyph heights have neither problem. A line of type is one to two glyph heights
#: tall whatever the page; the giants measure ~53. Four is generous enough for a
#: two-line block and still an order of magnitude below them.
MAX_GLYPH_HEIGHTS = 4.0

#: A component with fewer ink pixels than this is a speck, at ANY glyph scale.
#:
#: The height floor above is a RATIO to the measured scale, and on a noisy scan
#: the measured scale is small, so 10% of it lands at about two pixels and every
#: grain of scanner noise clears it. Measured on the corpus: page 1 of
#: `378-260624-5913-SK-378_日憲興業 株式会社` emitted **13,090 clusters -- 42% of
#: all 31,017 clusters in 160 pages** -- with a MEDIAN cluster area of 2.0 px
#: and 98% of them under 200 px. Its ink fraction is an ordinary 3.62%, so the
#: binarisation is fine; the page is simply a dirty scan.
#:
#: That is not a cosmetic count. Extra regions do not cost extra REQUESTS -- the
#: contact sheet batches them into one call per (treatment, engine), and
#: `test_fax_speckle_is_suppressed_without_losing_real_text` is explicit that
#: this is why a few surviving specks are tolerable. They cost AREA, which is
#: the failure already recorded against the page frame a few lines below: the
#: crops are tiled into sheets and every upscale rung rebuilds them at x2/x3/x4,
#: and that run "sat at 97% CPU for 94 minutes ... and never reached the
#: engines". 13,090 crops is that same failure with four more zeroes.
#:
#: FOUR, BECAUSE FOUR IS FREE. Sweeping the floor over all 160 pages, 4 px is
#: the largest value that does not touch a healthy page while still halving the
#: sick one -- the MEDIAN page keeps all 78 of its clusters and the pathological
#: page drops 13,090 -> 5,531. At 9 px the median page starts losing real marks
#: (78 -> 74), which is the line this must not cross. A 1-, 2- or 3-pixel mark
#: is not a glyph at any scale a human drew.
#:
#: It does NOT replace the height floor, it complements it: the height rule
#: catches the 1-px-tall horizontal RUNS that the closing kernel joins along a
#: row (those have plenty of area), and this rule catches isolated grains that
#: are tall enough to clear a small scale floor but contain almost no ink.
#: RE-DECIDED ON THE FULL CORPUS, 2026-09-22, AND DELIBERATELY LEFT AT 4.
#:
#: It was first set from a sweep of cluster COUNTS. That left the real question
#: open: does a bigger floor drop specks without dropping text? Stage 2c has now
#: read all 160 pages with three engines over 24 treatments, so "no engine could
#: read this under any treatment" is available as evidence. Correlating that
#: against each cluster's own ink area, for the 467 regions that ARE a single
#: ink cluster (137 read, 330 unread):
#:
#:     READ    ink px: min 4   p1 4   p5 5   median 45
#:     UNREAD  ink px: min 4   median 8   p95 152   max 6078
#:
#:     floor   unread removed     READ LOST
#:        4      0  ( 0.0%)        0  ( 0.0%)
#:        6     76  (23.0%)        7  ( 5.1%)
#:        8    147  (44.5%)       11  ( 8.0%)
#:       10    194  (58.8%)       19  (13.9%)
#:       16    255  (77.3%)       36  (26.3%)
#:
#: THERE IS NO FREE THRESHOLD. Readable regions START at 4 ink pixels, so every
#: step up costs real text immediately and proportionally -- 5.1% of readable
#: regions to remove 23% of specks, 13.9% to remove 59%. The distributions
#: overlap from their first bin; they are not two separable populations.
#:
#: AND SIZE IS NOT WHAT MAKES A REGION UNREADABLE. Unread clusters run up to
#: 6,078 ink pixels, and only 330 of the corpus's 1,237 unread regions are
#: single ink clusters at all -- the rest carry engine boxes and this floor does
#: not govern them. Raising it would buy a fraction of one quarter of the
#: problem at the price of text nobody else found.
#:
#: The 4-pixel rule stands on what it always stood on: a 1-, 2- or 3-pixel mark
#: is not a glyph at any scale a human drew. Anything above that is a judgement
#: about CONTENT, and belongs to a reader, not to a size filter.
MIN_INK_PIXELS = 4


def ink_clusters(binary) -> tuple[dict, ...]:
    """Glyph clusters for one page, in raster order.

    `binary` is Stage 1b's `binary` variant: Otsu, ink dark on light paper.
    """
    import cv2
    import numpy as np

    ink = _ink(cv2, np, np.asarray(binary))
    scale = _glyph_scale(cv2, ink)
    joined = cv2.morphologyEx(
        ink, cv2.MORPH_CLOSE, np.ones((1, max(int(round(scale * GAP_RATIO)), 1)), np.uint8)
    )
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(joined, 8)
    # HEIGHT, not area. An area floor passes a 1-px-tall horizontal RUN of
    # specks that the closing kernel joined along one row -- measured, 13 such
    # runs survived an area floor on a synthetic page. A component shorter than
    # a single stroke of the page's own type cannot be a glyph, whatever its
    # width, and that catches the runs and the isolated specks with one rule.
    floor = scale * STROKE_RATIO
    # THE SAME RULE THAT DECIDES THE SCALE DECIDES WHAT IS A GLYPH. A component
    # taller than MAX_GLYPH_FRACTION of the page was already barred from voting
    # on the type size -- but it was still EMITTED as a glyph cluster, which is
    # incoherent: if it cannot be type, it is not a glyph run.
    #
    # It is also ruinous. A drawing's border frame is one page-spanning
    # component, so it became a region whose crop is the whole sheet -- measured
    # on 029-SK page 1, ONE region of 6.57 Mpx against a 7.8 Mpx page, 84% of it.
    # Every region rung then upscaled that x2/x3/x4: 105 Mpx for a single region
    # on the x4 rung alone. A corpus run sat at 97% CPU for 94 minutes building
    # those pixels for one page and never reached the engines.
    #
    # The frame is still ink and still matters to the geometry lane -- that lane
    # reads `geometry/components.py`, which is untouched by this.
    tall_enough = scale * MAX_GLYPH_HEIGHTS
    boxes = tuple(
        (
            float(stats[index, cv2.CC_STAT_LEFT]),
            float(stats[index, cv2.CC_STAT_TOP]),
            float(stats[index, cv2.CC_STAT_LEFT] + stats[index, cv2.CC_STAT_WIDTH]),
            float(stats[index, cv2.CC_STAT_TOP] + stats[index, cv2.CC_STAT_HEIGHT]),
        )
        for index in range(1, count)  # 0 is the background
        if floor <= float(stats[index, cv2.CC_STAT_HEIGHT]) <= tall_enough
        and int(stats[index, cv2.CC_STAT_AREA]) >= MIN_INK_PIXELS
    )
    ordered = sorted(boxes, key=lambda box: (box[1], box[0]))
    return tuple(
        {"id": _name(box), "bbox": box, "source": "ink_cluster"} for box in ordered
    )


def _ink(cv2, np, image):
    """1 where there is ink, whatever the caller handed over.

    Stage 1b's `binary` variant is already Otsu, but `pipeline.py` passes
    `gray` -- and a hard 128 threshold on a fax is materially worse: measured on
    one real page, gray yields **2544** clusters against Otsu's **588**, because
    scanner noise sits above 128 in places Otsu correctly excludes. Over-
    fragmenting like that does not merely add regions, it adds contact sheets
    and time to every rung.

    Binarising here makes the function total over both inputs instead of
    silently doing the wrong thing for one of them. An image already reduced to
    two levels is taken as-is; anything else is Otsu'd.
    """
    levels = len(np.unique(image))
    return _BINARISE[levels <= 2](cv2, np, image)


def _as_is(cv2, np, image):
    return (image < 128).astype(np.uint8)


def _otsu(cv2, np, image):
    return (
        cv2.threshold(
            image.astype(np.uint8), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
        )[1]
        > 0
    ).astype(np.uint8)


_BINARISE = {True: _as_is, False: _otsu}


def _glyph_scale(cv2, ink) -> float:
    """The page's own type size: the AREA-WEIGHTED median component height.

    Not the plain median. A fax is covered in speckle, and speckle is most of
    the components but almost none of the ink -- measured on a real page the
    plain median came out at 3 px, which made the closing kernel 3 px wide, so
    nothing joined and every cluster was a speck. Weighting each component's
    height by its own pixel area asks "how tall is a typical inked PIXEL", which
    is the question that was meant, and speckle answers it with almost no vote.

    AND the frame does not get a vote at all. Weighting by area alone simply
    inverted the bias -- speckle stopped deciding and the border frame started,
    which is worse because a frame is page-sized: measured, a scale of 2240 px
    on a 2338 px page, so one closing pass merged the entire sheet. Components
    taller than `MAX_GLYPH_FRACTION` of the page are excluded before the median,
    because a glyph is small relative to its sheet by construction.
    """
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(ink, 8)
    ceiling = ink.shape[0] * MAX_GLYPH_FRACTION
    every = tuple(
        (float(stats[index, cv2.CC_STAT_HEIGHT]), int(stats[index, cv2.CC_STAT_AREA]))
        for index in range(1, count)
    )
    typed = tuple(pair for pair in every if pair[0] <= ceiling)
    # WHEN NOTHING QUALIFIES, THE PAGE'S OWN INK IS THE TYPE. Excluding
    # page-scale components assumes there is smaller ink to measure instead. On
    # a page whose only mark is large -- a lone symbol, a test fixture -- the
    # filter empties the sample, the median fell back to 1.0 px, and then every
    # cluster was "taller than 4 glyph heights" and the page yielded nothing at
    # all. Falling back to the unfiltered sample keeps the function total.
    return _weighted_median(_SAMPLE[len(typed) > 0](typed, every))


def _typed(typed, every):
    return typed


def _everything(typed, every):
    return every


_SAMPLE = {True: _typed, False: _everything}


def _weighted_median(pairs: tuple[tuple[float, int], ...]) -> float:
    """The height at which half the page's INK sits above and half below."""
    ordered = sorted(pairs)
    total = sum(area for _height, area in ordered)
    running = tuple(
        itertools.accumulate(area for _height, area in ordered)
    )
    # The CROSSING point, not the middle of the upper tail: the first height at
    # which cumulative ink reaches half. Taking the median of everything above
    # the crossing overestimated it (69 px on a page whose type is ~25 px).
    picked = tuple(
        height
        for (height, _area), seen in zip(ordered, running)
        if seen * 2 >= total
    )
    return _first(picked)


def _first(values: tuple[float, ...]) -> float:
    return _FIRST[len(values) > 0](values)


def _head(values: tuple[float, ...]) -> float:
    return max(float(values[0]), 1.0)


def _none(values: tuple[float, ...]) -> float:
    return 1.0


_FIRST = {True: _head, False: _none}



def _name(box: tuple[float, float, float, float]) -> str:
    """An id derived from the cluster's own position.

    `regions.py` named its fallback clusters `f"box_{source}_{id(item)}"` -- a
    Python memory address, so the same input produced different ids on every
    run. A cluster is where it is; that is what it should be called.
    """
    return "g%05d_%05d" % (int(box[1]), int(box[0]))
