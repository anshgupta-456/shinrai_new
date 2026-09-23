"""§4.2 2d / §6.6 — the ink's own account of where text is.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`regions.py` consumed `clusters` and nothing produced them, so the crop-snap
guard, the third region source and threshold-free region identity were all
inert. These pin the producer that closes that.
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.ocr.clusters import MIN_INK_PIXELS, GAP_RATIO, _glyph_scale, ink_clusters


def _sheet(lines, width=400, height=300, glyph=20, gap=6):
    """A synthetic page: each line is a list of word lengths in characters."""
    page = np.full((height, width), 255, dtype=np.uint8)
    for row, words in enumerate(lines):
        y = 20 + row * (glyph * 2)
        x = 20
        for chars in words:
            for _ in range(chars):
                page[y : y + glyph, x : x + glyph // 2] = 0
                x += glyph // 2 + 2
            x += glyph * 3  # a wide gap BETWEEN words
    return page


def test_characters_in_one_word_become_one_cluster():
    """The scale that separates "inside a callout" from "between callouts" is
    the page's own type size, measured -- never a pixel constant."""
    clusters = ink_clusters(_sheet([[4]]))
    assert len(clusters) == 1
    x0, _y0, x1, _y1 = clusters[0]["bbox"]
    assert x1 - x0 > 40, "the whole word, not one glyph"


def test_separate_callouts_stay_separate():
    clusters = ink_clusters(_sheet([[3, 3]]))
    assert len(clusters) == 2, [c["bbox"] for c in clusters]


def test_clusters_come_back_in_raster_order():
    clusters = ink_clusters(_sheet([[2], [2], [2]]))
    tops = [c["bbox"][1] for c in clusters]
    assert tops == sorted(tops)


def test_the_same_page_gives_the_same_ids_every_time():
    """`regions.py` named fallback clusters from `id(item)` -- a memory address,
    so the same input produced different refs on every run. A cluster is where
    it is; that is what it is called."""
    page = _sheet([[3], [2]])
    first = tuple(c["id"] for c in ink_clusters(page))
    second = tuple(c["id"] for c in ink_clusters(page.copy()))
    assert first == second
    assert all(not c["id"].isdigit() for c in ink_clusters(page))


def test_fax_speckle_is_suppressed_without_losing_real_text():
    """A component SHORTER than one stroke of the page's type cannot be a glyph.

    The requirement is deliberately NOT "zero speckle survives". Driving it to
    zero means raising the floor until it also eats small real marks, and the
    spec's own rule is that nothing is filtered -- prose and title blocks cost
    only time. Losing one real callout is far worse than carrying a few speck
    tiles, because the contact sheet batches all regions into ONE call per
    (treatment, engine), so an extra region costs area and never a request.

    So: the real text must survive intact, and speckle must not dominate.
    Measured on a real fax page, 200 dpi: 147 clusters unfiltered -> 55.
    """
    page = _sheet([[3]])
    clean = ink_clusters(page)
    assert len(clean) == 1
    word = clean[0]["bbox"]

    rng = np.random.default_rng(7)
    for _ in range(200):
        page[int(rng.integers(0, 290)), int(rng.integers(0, 390))] = 0
    noisy = ink_clusters(page)

    # CONTAINMENT, not equality. A speck on the word's own rows is joined to it
    # by the closing kernel, so the word's cluster grows outward -- (21,20,55,40)
    # became (0,20,73,40). No ink is lost and the crop still cannot bisect a
    # glyph, which is the property that matters; the spec's own snap is outward
    # for the same reason. Demanding an unchanged box would be demanding that
    # noise never touches text, which no page guarantees.
    covering = [
        c["bbox"]
        for c in noisy
        if c["bbox"][0] <= word[0]
        and c["bbox"][1] <= word[1]
        and c["bbox"][2] >= word[2]
        and c["bbox"][3] >= word[3]
    ]
    assert len(covering) == 1, f"the real word must be covered exactly once: {noisy}"
    assert len(noisy) <= 4, f"speckle must not dominate: {len(noisy)} clusters"
    assert max(c["bbox"][3] - c["bbox"][1] for c in noisy) == word[3] - word[1], (
        "no speck merged into something taller than the type"
    )


def test_a_blank_page_has_no_clusters_and_does_not_crash():
    """Absence is an empty collection, and a median over nothing is not a
    ZeroDivisionError."""
    assert ink_clusters(np.full((100, 100), 255, dtype=np.uint8)) == ()


def test_the_glyph_scale_is_area_weighted_not_component_counted():
    """Speckle is MOST of the components and almost none of the ink.

    The plain median measured 3 px on a real page -- a 3 px closing kernel, so
    nothing joined and every cluster was a speck. Weighting by pixel area asks
    how tall a typical inked PIXEL is, which is the question that was meant.
    """
    import cv2

    page = _sheet([[4]], glyph=30)
    rng = np.random.default_rng(3)
    for _ in range(400):
        page[int(rng.integers(0, 290)), int(rng.integers(0, 390))] = 0
    ink = (page < 128).astype(np.uint8)
    assert _glyph_scale(cv2, ink) > 10, "speckle must not set the type size"


def test_every_cluster_carries_its_source():
    """§2d names three sources; a region records which contributed."""
    assert all(c["source"] == "ink_cluster" for c in ink_clusters(_sheet([[3]])))


def test_clusters_close_the_crop_snap_guard():
    """The point of the whole module: `snap_to_clusters` was a no-op.

    The spec names a clipped crop as THE way this design produces a confident
    wrong number -- a tight box around `660` that cuts the leading `6` makes
    both engines read `60` and agree.
    """
    from drawing_pipeline.ocr.region_refiner import snap_to_clusters

    page = _sheet([[4]])
    clusters = ink_clusters(page)
    whole = clusters[0]["bbox"]
    clipped = (whole[0] + 15.0, whole[1], whole[2], whole[3])

    assert snap_to_clusters(clipped, ()) == clipped, "no clusters -> no guard"
    snapped = snap_to_clusters(clipped, clusters)
    assert snapped[0] <= whole[0], "snapped back out to the whole glyph run"


def test_a_callout_neither_engine_read_still_becomes_a_region():
    """The third source, and the only one that can find what the engines missed."""
    from drawing_pipeline.ocr.regions import form_regions

    clusters = ink_clusters(_sheet([[3]]))
    regions = form_regions(paddle=(), uocr=(), clusters=clusters)
    assert len(regions) == 1
    assert "ink_cluster" in regions[0]["region_sources"]


@pytest.mark.parametrize("scale", [1.0, 2.0, 3.0])
def test_the_result_is_scale_free(scale: float):
    """A fax at 98 dpi and a scanner at 200 dpi must cluster the same way: the
    kernel is a ratio to the MEASURED glyph height, not a pixel count."""
    page = _sheet([[3, 3]], width=int(400 * scale), height=int(300 * scale),
                  glyph=int(20 * scale))
    assert len(ink_clusters(page)) == 2


def test_a_region_carries_the_id_the_ladder_keys_on():
    """`form_regions` -> `run_ladder` is a seam, and it was broken.

    `run_ladder` does `{region["id"]: [] for region in regions}` and regions had
    no `id`, so the first real call raised KeyError. Neither side was red: each
    was tested with its own hand-built fixtures, exactly as ladder <-> settle
    was. Derived from the extent, so it is stable across runs.
    """
    from drawing_pipeline.ocr.regions import form_regions

    clusters = ink_clusters(_sheet([[3], [2]]))
    regions = form_regions(paddle=(), uocr=(), clusters=clusters)
    assert len(regions) == 2
    assert all("id" in r for r in regions)
    assert len({r["id"] for r in regions}) == 2, "ids are unique"

    again = form_regions(paddle=(), uocr=(), clusters=clusters)
    assert [r["id"] for r in regions] == [r["id"] for r in again], "and stable"


def test_regions_feed_the_ladder_end_to_end():
    """The seam, driven: clusters -> regions -> ladder -> settle."""
    from drawing_pipeline.ocr.consensus import settle
    from drawing_pipeline.ocr.region_refiner import run_ladder
    from drawing_pipeline.ocr.regions import form_regions

    regions = form_regions(paddle=(), uocr=(), clusters=ink_clusters(_sheet([[3]])))
    out = run_ladder(
        regions,
        read_page=lambda t, e, i: ({"text": "660", "bbox": regions[0]["final_bbox"]},),
        read_sheet=lambda t, e, s: {0: "660"},
    )
    assert len(out) == 1
    settled = settle(out[0]["readings"])
    assert settled["text"] == "660"
    assert settled["consensus"] is True


def _framed_sheet():
    """A drawing sheet: a border frame around ordinary text, which is what every
    real engineering drawing looks like and what broke the glyph scale."""
    import cv2

    page = np.full((600, 800), 255, dtype=np.uint8)
    cv2.rectangle(page, (10, 10), (789, 589), 0, 3)      # the frame
    cv2.rectangle(page, (40, 40), (760, 560), 0, 2)      # an inner outline
    for row in range(6):
        y = 120 + row * 60
        for col in range(3):
            x = 90 + col * 220
            for ch in range(4):
                page[y : y + 22, x + ch * 14 : x + ch * 14 + 8] = 0
    return page


def test_a_border_frame_does_not_set_the_glyph_scale():
    """The collapse that made a corpus run worthless.

    Area-weighting the median stopped SPECKLE deciding the type size and let the
    FRAME decide instead -- the opposite bias, and worse, because a frame is
    page-sized. Measured on real pages: a 2240 px scale on a 2338 px page, so
    one closing pass merged the whole sheet and 14 of the first 17 pages came
    back as a single cluster with nothing for the ladder to refine.
    """
    import cv2

    page = _framed_sheet()
    ink = (page < 128).astype(np.uint8)
    scale = _glyph_scale(cv2, ink)

    assert scale < page.shape[0] * 0.1, f"the frame set the scale: {scale}"
    assert scale > 5, f"speckle-sized scale: {scale}"

    clusters = ink_clusters(page)
    assert len(clusters) > 5, f"the sheet collapsed into {len(clusters)} cluster(s)"


def test_the_scale_is_stable_across_the_exclusion_fraction():
    """The fraction is a structural fact, not a tuned constant.

    Measured on five real pages at 5%, 10% and 25%: the resulting scale agrees
    within ~20% every time. If that ever stops being true, the number has become
    load-bearing and needs a reason.
    """
    import cv2

    from drawing_pipeline.ocr import clusters as mod

    page = _framed_sheet()
    ink = (page < 128).astype(np.uint8)
    original = mod.MAX_GLYPH_FRACTION
    try:
        scales = []
        for fraction in (0.05, 0.10, 0.25):
            mod.MAX_GLYPH_FRACTION = fraction
            scales.append(mod._glyph_scale(cv2, ink))
    finally:
        mod.MAX_GLYPH_FRACTION = original
    assert max(scales) <= min(scales) * 1.5, scales


def test_gray_and_binary_give_the_same_clusters():
    """`pipeline.py` passes `gray`; Stage 1b's variant is `binary`.

    A hard 128 threshold on a fax is materially worse than Otsu -- measured on
    one real page, gray yielded **2544** clusters against binary's **588**,
    because scanner noise sits above 128 where Otsu correctly excludes it. That
    does not merely add regions, it adds a contact sheet and time to every rung.

    Binarising inside makes the producer total over both inputs rather than
    silently doing the wrong thing for whichever caller passes the other one.
    """
    import cv2

    # A DARK, low-contrast scan -- ink 20, paper 100 -- so Otsu's threshold lands
    # near 60, well BELOW the naive 128. Noise at 90 is then under 128 (the naive
    # cut counts it as ink) and over 60 (Otsu correctly rejects it). A page whose
    # Otsu threshold sits above 128 cannot tell the two paths apart, which is how
    # the first version of this test passed against the fallback removed.
    page = _framed_sheet()
    grey = np.where(page < 128, 20, 100).astype(np.uint8)
    rng = np.random.default_rng(11)
    for _ in range(400):
        y, x = int(rng.integers(0, grey.shape[0])), int(rng.integers(0, grey.shape[1]))
        grey[y, x] = 90

    binary = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    naive = int((grey < 128).sum())
    otsu_ink = int((binary < 128).sum())
    assert naive > otsu_ink * 1.05, "the fixture must actually separate the two"
    assert len(ink_clusters(grey)) == len(ink_clusters(binary))


def test_the_border_frame_is_not_a_glyph_cluster():
    """The rule that decides the SCALE must decide what is a glyph.

    A page-scale component was barred from voting on the type size but still
    emitted as a glyph cluster, which is incoherent -- and ruinous. A drawing's
    frame is one page-spanning component, so it became a region whose crop is
    the whole sheet: measured on 029-SK page 1, ONE region of 6.57 Mpx against a
    7.8 Mpx page. Every region rung then upscaled it x2/x3/x4 -- 105 Mpx for that
    single region on the x4 rung -- and a corpus run sat at 97% CPU for 94
    minutes building those pixels for one page without ever reaching the engines.
    """
    page = _framed_sheet()
    height, width = page.shape
    clusters = ink_clusters(page)

    assert clusters, "the text must still be found"
    biggest = max(
        (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]) for c in clusters
    )
    assert biggest < 0.25 * width * height, (
        f"a page-scale crop survived: {biggest / (width * height):.0%} of the page"
    )

def test_a_tall_but_small_mark_is_still_a_callout():
    """Height and area answer different questions.

    The strict HEIGHT bound that picks the type scale is wrong for emission: a
    36 px mark on a 200 px page is 18% tall but only 2.9% of the area, and is
    obviously a callout. Bounding emission by height dropped it and left the
    pipeline with no regions to read at all.
    """
    import cv2

    page = np.full((200, 220), 255, dtype=np.uint8)
    cv2.circle(page, (100, 100), 18, 0, 2)
    assert len(ink_clusters(page)) >= 1, "a small tall mark must survive"


def test_dropping_the_frame_does_not_drop_the_text():
    """Measured on four real pages the counts barely move -- 102->98, 588->582 --
    because only the handful of page-scale components go."""
    page = _framed_sheet()
    import cv2

    no_frame = page.copy()
    cv2.rectangle(no_frame, (10, 10), (789, 589), 255, 3)
    cv2.rectangle(no_frame, (40, 40), (760, 560), 255, 2)

    with_frame = len(ink_clusters(page))
    without = len(ink_clusters(no_frame))
    assert abs(with_frame - without) <= 2, (with_frame, without)


# --- the absolute speckle floor --------------------------------------------
# `test_fax_speckle_is_suppressed_without_losing_real_text` above pins the
# SCALE-PROPORTIONAL height floor and deliberately tolerates a few survivors.
# These pin the absolute floor that complements it, added after one corpus page
# emitted 13,090 clusters -- 42% of all 31,017 clusters in 160 pages -- with a
# median cluster area of 2 px, on an ordinary 3.62% ink fraction.


def test_grains_survive_the_ratio_floor_when_the_type_is_small():
    """WHY THE EXISTING FLOOR DID NOT CATCH THIS.

    The height floor is 10% of the MEASURED glyph scale. On a page of small
    type that lands at well under a pixel, so a grain clears it and becomes a
    region. This is the pathological corpus page in miniature.
    """
    page = _sheet([[3]], glyph=6)
    clean = len(ink_clusters(page))

    rng = np.random.default_rng(11)
    for _ in range(300):
        page[int(rng.integers(0, 290)), int(rng.integers(0, 390))] = 0
    noisy = len(ink_clusters(page))

    assert clean == 1
    assert noisy <= 4, f"{noisy} clusters from one word plus 300 grains"


def test_a_healthy_page_keeps_every_mark():
    """4 px was chosen BECAUSE it is free on a healthy page.

    Swept over all 160 corpus pages, 4 px is the largest floor that leaves the
    MEDIAN page's cluster count untouched (78 -> 78) while halving the sick one
    (13,090 -> 5,531). At 9 px the median page starts losing real marks
    (78 -> 74), which is the line this must not cross.
    """
    for lines in ([[3]], [[3, 3]], [[2], [2], [2]], [[4], [1, 1]]):
        page = _sheet(lines)
        expected = sum(len(words) for words in lines)
        assert len(ink_clusters(page)) == expected, lines


def test_the_floor_is_absolute_and_not_a_ratio():
    """A grain is a grain whatever the page's type size.

    Two pages, same grains, type differing by 4x: neither may emit them. A
    ratio-only rule cannot do this, which is the whole point of the constant.
    """
    rng = np.random.default_rng(3)
    grains = [
        (int(rng.integers(150, 290)), int(rng.integers(150, 390))) for _ in range(150)
    ]
    for glyph in (6, 24):
        page = _sheet([[3]], glyph=glyph)
        for y, x in grains:
            page[y, x] = 0
        assert len(ink_clusters(page)) <= 3, f"glyph={glyph}"


def test_a_lone_grain_is_dropped_and_a_four_pixel_mark_is_kept():
    """The boundary itself, stated once, away from any other ink."""

    def count(w, h):
        page = _sheet([[3]])  # establishes the glyph scale
        page[200 : 200 + h, 300 : 300 + w] = 0
        return len(ink_clusters(page))

    assert count(1, 2) == 1, "a 2-px grain became a region"
    assert count(2, 2) == 2, "a 4-px mark was discarded"


def test_the_floor_stays_where_the_corpus_put_it():
    """A future reader WILL want to raise this. The corpus says do not.

    Measured over all 160 pages with three engines and 24 treatments, on the 467
    regions that are a single ink cluster: readable clusters start at 4 ink
    pixels, the same bin the unreadable ones start in. Raising the floor to 6
    discards 5.1% of genuinely readable regions to remove 23% of specks; raising
    it to 10 discards 13.9% to remove 59%. The two populations overlap from
    their first bin and are not separable by size -- unread clusters reach 6,078
    ink pixels.

    Pinned as a constant, not as behaviour, because that is exactly what is at
    risk: a one-character edit with no test would look harmless.
    """
    assert MIN_INK_PIXELS == 4, (
        "raising this costs readable regions immediately -- see the measurement "
        "table at the constant before changing it"
    )
