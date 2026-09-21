"""P2 — the producers stop reading text as geometry, and a logo stops being the part.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-21 on the real `596-BIN` page — one obround plate with three
holes — run twice, once with no OCR and once with 39 regions from live Paddle,
IDENTICAL both times:

    holes    1327   (3 on the sheet)
    slots     124   (1)
    outline  121x60 px at page_fraction 0.0019  -> the `bero` anvil LOGO

The first holes returned are circles fitted to the strokes of 株式会社かねよし.
Two structural causes, and neither is a missing algorithm:

1. `ocr_regions` never reaches the three producers that need it. `holes`,
   `slots` and `outline` are handed the RAW page; the regions go to `typing`,
   `ordinate`, `scale`, `links`, `annotations` and `views`.
2. The text mask is computed and thrown away. `split_measure` — a
   Fletcher–Kasturi text/graphics separation, the textbook algorithm for
   exactly this — runs at `page.py:248`, is stored at line 306, and is read
   by nothing. Thirteenth registered-but-unreachable.

And `outline.pick` ranks by `coverage / (1 + closure)`, which is scale-free,
so it has neither a floor nor a ceiling: a crisp little logo at 0.19 % and a
sheet border at 79.6 % both beat a real part that is less rectangular.
`page_fraction` is computed on every candidate and never consulted — because
`_with_score` does not even pass `page_shape` to `_score`.
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import call
from drawing_pipeline.geometry.outline import pick


def _sheet():
    """A part, plus a block of text-sized glyphs, plus a crisp little logo.

    Kept small on purpose: `page.measure` runs ~20 producers and several are
    quadratic in component count, so a realistic title block makes this a
    two-minute unit test."""
    import cv2

    page = np.full((300, 400), 255, dtype="uint8")
    cv2.rectangle(page, (120, 90), (280, 215), 0, 3)        # the part
    cv2.circle(page, (165, 150), 14, 0, 2)                  # a real hole
    cv2.circle(page, (235, 150), 14, 0, 2)                  # a real hole
    for row in (20, 42):                                    # a title block
        for col in range(20, 380, 30):
            cv2.rectangle(page, (col, row), (col + 12, row + 14), 0, -1)
    cv2.rectangle(page, (190, 265), (215, 282), 0, -1)      # the logo
    return page


def _boxes_over_the_text():
    return tuple(
        {"id": f"ocr_{i:03d}", "bbox": (float(col), float(row), float(col + 12), float(row + 14))}
        for i, (row, col) in enumerate(
            ((r, c) for r in (20, 42) for c in range(20, 380, 30)), 1
        )
    )


# --- the mask exists and is applied -------------------------------------------

def test_the_text_mask_is_a_named_producer():
    """It must be reachable, not another `split`: computed and discarded."""
    from drawing_pipeline.geometry import FUNCTIONS

    assert "mask.text" in FUNCTIONS


def _masked(page):
    return call("mask.text", page, regions=(), text=call("split.measure", page)["text"],
                components=call("components.measure", page))


def test_masking_erases_the_glyphs_and_keeps_the_part():
    page = _sheet()
    masked = _masked(page)
    assert masked is not page, "must not mutate the caller's pixels"
    assert int((masked[15:60, :] < 128).sum()) < int((page[15:60, :] < 128).sum()), "no glyphs erased"
    assert int((masked[90:215, 120:280] < 128).sum()) > 0, "the part was erased"


def test_masking_without_any_evidence_changes_nothing():
    page = _sheet()
    assert np.array_equal(call("mask.text", page, regions=(), text=(), components=()), page)


def test_glyphs_stop_becoming_holes():
    """The whole point, measured at the producer so nothing else can explain it."""
    page = _sheet()
    raw = call("holes.measure", gray=page)
    masked = call("holes.measure", gray=_masked(page))
    assert len(masked) < len(raw), f"masking changed nothing: {len(raw)} -> {len(masked)}"


def test_the_measure_pool_runs_its_producers_on_the_masked_ink():
    pool = call("page.measure", gray=_sheet(), binary=_sheet(),
                ocr_regions=_boxes_over_the_text(), dpi=200.0)
    assert pool["ink_mask"]["boxes"] > 0
    assert pool["ink_mask"]["erased_fraction"] > 0.0


def test_the_mask_does_not_need_an_ocr_engine():
    """Fletcher–Kasturi covers glyphs no engine read, so a page whose OCR is
    down is still masked. Found by a failing test: with `split` feeding the
    mask, the with-OCR and without-OCR pools came out IDENTICAL."""
    pool = call("page.measure", gray=_sheet(), binary=_sheet(), ocr_regions=(), dpi=200.0)
    assert pool["ink_mask"]["boxes"] > 0, "no OCR meant no mask at all"


# --- the outline gets a sense of scale ----------------------------------------

def _ring(x0, y0, x1, y1):
    return {"points": ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)), "producer": "contour"}


def test_a_logo_no_longer_outranks_the_part():
    """A tiny perfect rectangle beat a large one because the score is
    scale-free. 596-BIN picked a 121x60 px anvil at 0.19 % of the page."""
    pools = {
        "contour": (_ring(190, 265, 215, 282),),      # the logo — 0.4 % of the sheet
        "regionprops": (_ring(120, 90, 280, 215),),  # the part  — 16 %
    }
    chosen = pick(pools, page_shape=(300, 400))
    assert chosen["points"][0] == (120, 90), "the logo still won"


def test_a_sheet_border_no_longer_outranks_the_part():
    """The failure the source anticipated: 'a drawing's border frame is the
    largest ink structure on the sheet' — measured at 79.6 % on 900-TN-YO."""
    pools = {
        "contour": (_ring(6, 6, 394, 294),),          # the frame — 97 %
        "regionprops": (_ring(120, 90, 280, 215),),  # the part
    }
    assert pick(pools, page_shape=(300, 400))["points"][0] == (120, 90)


def test_without_a_page_shape_the_prior_cannot_fire():
    """Backwards compatible: no shape, no opinion, today's ranking."""
    pools = {"contour": (_ring(190, 265, 215, 282),), "regionprops": (_ring(120, 90, 280, 215),)}
    assert pick(pools) is not None


def test_the_prior_is_a_preference_not_a_gate():
    """If EVERY candidate is implausible one must still be returned — a part
    we are unsure of beats no part at all."""
    pools = {"contour": (_ring(190, 265, 196, 271),), "regionprops": (_ring(200, 150, 206, 156),)}
    assert pick(pools, page_shape=(300, 400)) is not None


def test_page_fraction_is_recorded_on_the_choice():
    chosen = pick({"contour": (_ring(120, 90, 280, 215),)}, page_shape=(300, 400))
    assert chosen["page_fraction"] == pytest.approx(0.167, abs=0.02)


def test_an_ocr_box_overlapping_the_part_never_cuts_it():
    """The regression the multi-part golden caught. A ① marker box spans
    y 4-22 while the plate starts at y 20; erasing that RECTANGLE took the
    top edge off the plate and the producers then found a circle where there
    is none. Only components are erased now, and a part edge is one large
    component that can never qualify."""
    import cv2

    page = np.full((160, 320), 255, dtype="uint8")
    cv2.rectangle(page, (20, 20), (140, 100), 0, 2)          # the part
    cv2.rectangle(page, (26, 6), (42, 20), 0, -1)            # the ① marker
    marker = ({"id": "ocr_a", "bbox": (24.0, 4.0, 44.0, 22.0)},)   # a LOOSE box, overlapping

    masked = call("mask.text", page, regions=marker, text=call("split.measure", page)["text"],
                  components=call("components.measure", page))
    top_edge = masked[19:23, 45:139]
    assert int((top_edge < 128).sum()) > 0, "the marker box cut the plate's top edge"


def test_a_readers_rectangle_never_widens_the_erase_set():
    """MEASURED on 596-BIN: the ladder's regions are ink-snapped CLUSTER
    boxes and one spans the drawing, so selecting small components inside
    them erased the ENTIRE hand-drawn plate — 6053 px of ink to zero. The
    size guard did not help, because a hand-drawn outline is dozens of broken
    strokes and every one is small."""
    page = _sheet()
    whole_page = ({"id": "ocr_all", "bbox": (0.0, 0.0, 400.0, 300.0)},)
    split = call("split.measure", page)
    comps = call("components.measure", page)
    with_box = call("mask.text", page, regions=whole_page, text=split["text"], components=comps)
    without = call("mask.text", page, regions=(), text=split["text"], components=comps)
    assert np.array_equal(with_box, without), "an OCR rectangle changed what was erased"
    assert int((with_box[90:215, 120:280] < 128).sum()) > 0, "the part was erased"


def test_a_pre_scored_candidate_still_gets_the_prior():
    """`_with_score` skips `_score` for an item that already carries a score,
    so `page_fraction` was absent for those producers and the multiplier
    silently became 1.0 — a no-op exactly where it was needed. MEASURED on
    596-BIN: a one-pixel-tall vector rule from the PDF footer beat the real
    plate, because that rule is perfectly rectangular and carried no
    fraction."""
    sliver = {"points": ((31, 2313), (190, 2313), (190, 2314), (31, 2314), (31, 2313)),
              "producer": "vector", "score": 1.0}
    part = {"points": ((424, 937), (613, 937), (613, 1337), (424, 1337), (424, 937)),
            "producer": "heavy_ink", "score": 0.236}
    chosen = pick({"vector": (sliver,), "heavy_ink": (part,)}, page_shape=(2315, 1695))
    assert chosen["source"] == "heavy_ink", "a pre-scored sliver still outranks the part"
    assert chosen["page_fraction"] is not None


# --- guards the first mutation sweep proved were missing -----------------------

def test_the_pool_really_measures_the_masked_ink_not_the_raw_page():
    """SURVIVED MUTANT: `inked = page` changed nothing any test could see.
    The pool must find strictly fewer circles than the raw producer does."""
    page = _sheet()
    raw = len(call("holes.measure", gray=page))
    pool = call("page.measure", gray=page, binary=page, ocr_regions=(), dpi=200.0)
    assert len(pool["holes"]) < raw, f"page.measure read the raw page: {raw} -> {len(pool['holes'])}"


def test_every_producer_that_reads_pixels_reads_the_MASKED_pixels():
    """SURVIVED MUTANTS: `inked = page` and `inked_gray = gray` each changed
    nothing any behavioural test could see — the pool still found the part
    on this fixture either way. This is wiring, so it is pinned as wiring:
    the whole point of the repair is WHICH image each producer is handed.

    `holes` takes gray and the others take binary, so both must be masked;
    masking one and not the other is the shape of the original bug."""
    import inspect

    import drawing_pipeline.geometry.page as mod

    src = inspect.getsource(mod)
    for wiring in (
        "inked = text_mask(page,",
        "inked_gray = text_mask(gray,",
        "binary=inked,",                                  # outline
        "holes_measure(gray=inked_gray",                  # holes
        "slots_measure(inked)",                           # slots
        "cutouts_measure(inked,",                         # cutouts
        "page_shape=getattr(page, 'shape', None)",        # the ranking sees the sheet
    ):
        assert wiring in src, f"not wired: {wiring}"


def test_a_large_component_is_never_erased_however_it_is_labelled():
    """SURVIVED MUTANT: MAX_BOX_FRACTION = 1.0 erased whatever it was handed.
    The guard is the last thing between a mislabelled outline and deletion."""
    page = _sheet()
    whole_part = ({"bbox": (120.0, 90.0, 280.0, 215.0)},)      # 17 % of the page
    masked = call("mask.text", page, regions=(), text=whole_part, components=())
    assert int((masked[90:215, 120:280] < 128).sum()) > 0, "a 17 % component was erased"


def test_the_pool_hands_the_page_shape_to_the_ranking():
    """SURVIVED MUTANT: dropping `page_shape=` from the call left the prior
    inert on every real job while every unit test still passed."""
    pool = call("page.measure", gray=_sheet(), binary=_sheet(), ocr_regions=(), dpi=200.0)
    assert pool["outline"] is not None
    assert pool["outline"].get("page_fraction") is not None, "the ranking never saw the sheet size"
    assert pool["outline"].get("plausibility") is not None


def test_an_implausible_candidate_keeps_a_usable_score():
    """SURVIVED MUTANT: OUT_OF_BAND = 0.0 makes the prior a GATE, and the
    'preference not a gate' test still passed because `max()` returns a
    candidate even when every score is zero. Assert the multiplier itself."""
    from drawing_pipeline.geometry.outline import OUT_OF_BAND, _plausible

    assert OUT_OF_BAND > 0.0
    assert _plausible(0.00004) > 0.0, "an out-of-band candidate can never win, even alone"
    assert _plausible(0.02) > _plausible(0.00004), "the prior stopped preferring a plausible part"
