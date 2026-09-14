"""Reading a slot, which no circle detector can ever find.

MEASURED 2026-09-11 on `162-260701-940-BIN-162-CAD-162` — a 注文 order sheet with the part
hand-drawn on it: an 80 x 150 x 4.5 iron plate (鉄 t4.5 酸洗, レーザー) carrying TWO obround
slots, called out as `長穴 (10×20)`.

Three lanes looked at that sheet and none of them saw the slots:

    detect_circles      -> raw_count=0   (a slot is not a circle; there were no
                                          candidates to filter, there were none at all)
    hole_pattern        -> anchored on `n-φd` / `n-dキリ`, so it reads nothing here
    _expected_feature_count -> anchored on φ/M/R, so it expected ZERO features

and because it expected zero, `feature_count_underfit` could not fire either. The job
shipped `features: 0` and said NOTHING about two slots the drawing states in writing —
the silent-loss failure this tree keeps returning to.

The doc lane, meanwhile, wrote: "a rectangular plate with two elongated slots (long
holes) arranged vertically along the centerline". The reading was there. Nothing read it.

This lane owns COUNT and SIZE only. Where the slots sit belongs to the lanes that look at
the page, and a slot placed at a guessed coordinate is a cut nobody drew.
"""
from __future__ import annotations

import pytest

from factory_kernel.hole_pattern import SLOT_MAX_MM, parse_slot_callouts
from factory_kernel.verify import _expected_feature_count


def test_the_callout_this_drawing_prints() -> None:
    (slot,) = parse_slot_callouts("長穴\n(10×20)")
    assert (slot.count, slot.width, slot.length) == (1, 10.0, 20.0)


def test_a_counted_slot_callout() -> None:
    (slot,) = parse_slot_callouts("2-長穴 10×20")
    assert (slot.count, slot.width, slot.length) == (2, 10.0, 20.0)


def test_width_is_the_short_side_whichever_order_it_is_written() -> None:
    """A slot is an obround: the short side is its width, always."""
    a, = parse_slot_callouts("長穴 20×10")
    b, = parse_slot_callouts("長穴 10×20")
    assert (a.width, a.length) == (b.width, b.length) == (10.0, 20.0)


@pytest.mark.parametrize("text", [
    "長孔 8x25",
    "slot 8 x 25",
    "obround 8×25",
    "SLOT 8*25",
])
def test_the_words_a_sheet_actually_uses(text: str) -> None:
    (slot,) = parse_slot_callouts(text)
    assert (slot.width, slot.length) == (8.0, 25.0)


def test_a_fax_comma_is_a_decimal_point() -> None:
    (slot,) = parse_slot_callouts("長穴 6,5×20")
    assert slot.width == 6.5


def test_several_slot_callouts_are_all_read() -> None:
    slots = parse_slot_callouts("2-長穴 10×20 ... elsewhere 4-長穴 6×12")
    assert [(s.count, s.width, s.length) for s in slots] == [
        (2, 10.0, 20.0), (4, 6.0, 12.0),
    ]


# --- the refusals ------------------------------------------------------------------

def test_a_slot_word_with_no_size_is_not_a_reading() -> None:
    """Knowing a slot exists without knowing how big is not something to cut."""
    assert parse_slot_callouts("長穴あり") == []


def test_a_bare_pair_is_not_a_slot() -> None:
    """Sheets are full of `10x20`; only the word makes it a slot."""
    assert parse_slot_callouts("10×20") == []
    assert parse_slot_callouts("plate 80 x 150") == []


def test_an_absurd_slot_is_refused() -> None:
    assert parse_slot_callouts("長穴 %s×%s" % (SLOT_MAX_MM + 1, SLOT_MAX_MM + 2)) == []
    assert parse_slot_callouts("長穴 0.1×0.2") == []


def test_an_absurd_count_is_refused() -> None:
    assert parse_slot_callouts("999-長穴 10×20") == []


# --- the count the operator is warned with ------------------------------------------

def test_slots_now_reach_the_feature_count() -> None:
    """Zero expected meant `feature_count_underfit` could never fire, so a sheet whose
    only features are slots reported no problem at all."""
    assert _expected_feature_count("長穴\n(10×20)") == 1
    assert _expected_feature_count("2-長穴 10×20") == 2


def test_holes_and_slots_are_both_counted() -> None:
    assert _expected_feature_count("4-φ13 and 2-長穴 10×20") == 6


def test_a_sheet_with_neither_still_expects_nothing() -> None:
    assert _expected_feature_count("SUS304 2B 4t 1394 x 654") == 0


# --- a sheet that names a cut feature or a process is not a bare order form ----------

def test_a_slot_callout_vetoes_the_form_verdict() -> None:
    """MEASURED 2026-09-11: on a THIN doc-lane read (1,210 chars) of
    162-260701-940-BIN-162-CAD-162 the detector still answered "order form", and the
    part — two 長穴 in an 80 x 150 x 4.5 plate — was discarded. A sheet that calls out a
    SLOT is a sheet someone will cut."""
    from factory_kernel.document_context import form_without_drawing_geometry

    assert form_without_drawing_geometry(
        "注文 毎度お世話になっております 製作をお願い申し上げます 長穴 (10×20)"
    ) is False


def test_the_process_words_on_that_sheet_veto_it_too() -> None:
    """鉄 t4.5 酸洗 / レーザー — a material, a finish and a cutting process. None of them
    appear on a cover letter."""
    from factory_kernel.document_context import form_without_drawing_geometry

    for note in ("酸洗", "レーザー", "タップ", "ザグリ", "バーリング"):
        assert form_without_drawing_geometry("注文書 御中 %s" % note) is False, note


def test_a_genuine_cover_letter_is_still_a_form() -> None:
    """The veto must not swallow the detector it guards."""
    from factory_kernel.document_context import form_without_drawing_geometry

    assert form_without_drawing_geometry(
        "㈱かねよし 御中 注文 毎度お世話になっております 製作をお願い申し上げます "
        "いつ引取り可能でしょうか？ 納期・単価 ご連絡ください TEL FAX"
    ) is True


# --- placing them, so the solid actually has the cuts ------------------------------

def test_slots_are_placed_and_are_realizable() -> None:
    """`slot` is in REALIZED_FEATURE_TYPES — the emitter cuts one given a centre and
    length/width — and nothing was building them, so the plate shipped unbroken."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    feats, meta = _slots_from_callouts("2-長穴 10×20", 80.0, 150.0)
    assert len(feats) == 2
    for f in feats:
        assert f["feature_type"] == "slot"
        assert (f["params"]["length"], f["params"]["width"]) == (20.0, 10.0)
        # Spaced down a tall plate, the slot runs down the plate. The emitters cut
        # along +X unless told otherwise, so the angle has to travel with the size.
        assert f["params"]["angle"] == 90.0
        assert f["center"] is not None
    assert meta["slots_placed_from"] in ("midline_default", "pitch_centred",
                                        "margin_pitch_chain")


def test_a_placed_slot_is_marked_as_placed_not_located() -> None:
    """The drawing does not state where they are. The mark is what stops a downstream
    reader treating a laid-out slot as a measured one."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    feats, _ = _slots_from_callouts("2-長穴 10×20", 80.0, 150.0)
    assert all(f["position_source"] == "midline_default" for f in feats)
    assert all(f["status"] == "proposed" for f in feats)


def test_slots_land_inside_the_plate() -> None:
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    feats, _ = _slots_from_callouts("3-長穴 8×25", 400.0, 120.0)
    for f in feats:
        x, y = f["center"]
        assert 0 < x < 400.0 and 0 < y < 120.0


def test_they_run_along_the_long_axis() -> None:
    """A row of slots follows the part, not its short side."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    tall, _ = _slots_from_callouts("2-長穴 10×20", 80.0, 150.0)
    assert tall[0]["center"][0] == tall[1]["center"][0], "a tall plate spaces them in Y"
    wide, _ = _slots_from_callouts("2-長穴 10×20", 400.0, 80.0)
    assert wide[0]["center"][1] == wide[1]["center"][1], "a wide plate spaces them in X"


def test_a_slot_bigger_than_the_plate_is_refused() -> None:
    """A cut larger than the part is a misreading, not a feature."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    assert _slots_from_callouts("長穴 10×500", 80.0, 150.0) == ([], {})
    assert _slots_from_callouts("長穴 200×20", 80.0, 150.0) == ([], {})


def test_no_callout_places_nothing() -> None:
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    assert _slots_from_callouts("SUS304 4t 80 x 150", 80.0, 150.0) == ([], {})


# --- one slot described three ways is one slot --------------------------------------

def test_the_same_slot_written_three_ways_is_not_three_slots() -> None:
    """MEASURED 2026-09-11: the doc lane wrote `長穴 (10x20)`, `**Slot Dimensions:**
    10 x 20 mm` and `slot 10x20` for ONE feature, and three slots were cut on top of
    each other at a single point."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    text = "長穴 (10x20)\n**Slot Dimensions:** 10 x 20 mm\nslot 10x20"
    feats, _ = _slots_from_callouts(text, 80.0, 150.0)
    centres = {tuple(f["center"]) for f in feats}
    assert len(centres) == len(feats), "two slots must not share a centre"
    assert len(feats) <= 2


def test_a_centre_to_centre_distance_implies_a_pair() -> None:
    """A centre-to-centre distance cannot exist for ONE feature. The spacing is the
    drawing's; the centring is ours, and the mark says so."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    text = "長穴 10x20\n**Center-to-Center Distance:** 100 mm"
    feats, meta = _slots_from_callouts(text, 80.0, 150.0)
    assert len(feats) == 2
    ys = sorted(f["center"][1] for f in feats)
    assert ys == [25.0, 125.0], ys
    assert all(f["position_source"] == "pitch_centred" for f in feats)
    assert meta["slots_placed_from"] == "pitch_centred"


def test_margins_plus_pitch_locate_them_outright() -> None:
    """When the chain BALANCES the span it is a statement, not a guess — and only then
    is the position marked `read`."""
    from factory_kernel.ir_from_constraints import _slots_from_callouts

    text = ("長穴 10x20\n**Top Margin:** 25 mm\n**Bottom Margin:** 25 mm\n"
            "**Center-to-Center Distance:** 100 mm")
    feats, meta = _slots_from_callouts(text, 80.0, 150.0)
    assert sorted(f["center"][1] for f in feats) == [25.0, 125.0]
    assert all(f["position_source"] == "read" for f in feats)
    assert meta["slots_placed_from"] == "margin_pitch_chain"


def test_a_chain_that_does_not_balance_does_not_locate() -> None:
    """25 + 100 + 40 != 150. A position that does not add up is how a cut lands where
    nobody drew one."""
    from factory_kernel.ir_from_constraints import _margin_pitch_chain

    assert _margin_pitch_chain(
        "Top Margin: 25 mm Bottom Margin: 40 mm Center-to-Center: 100 mm", 150.0
    ) is None


def test_the_units_and_parenthetical_form_the_doc_lane_uses() -> None:
    """MEASURED 2026-09-11: `**Slot Dimensions:** 10 mm (width) x 20 mm (height)`. The
    unit and the parenthetical sit BETWEEN the number and the separator, and a pattern
    expecting `10 x 20` reads nothing — on a run whose text was otherwise complete,
    carrying the count, the size AND both positions."""
    (slot,) = parse_slot_callouts("**Slot Dimensions:** 10 mm (width) x 20 mm (height)")
    assert (slot.width, slot.length) == (10.0, 20.0)


def test_a_plate_extent_is_still_not_a_slot() -> None:
    """The widened pattern must not start reading outlines as features."""
    assert parse_slot_callouts("**Overall:** 80 mm (width) x 150 mm (height)") == []


# --- holes get the same ladder, on the lane that used to place exactly one ----------

def test_a_counted_hole_callout_places_them_all() -> None:
    """MEASURED 2026-09-11 on RK01-00-002 — a 38 x 80 plate calling out `2-Ø6` and
    `2-M5用皿モミ` with 65 mm centre-to-centre. The degraded lane placed ONE hole, dead
    centre, and reported twelve missing."""
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, meta = _holes_from_callouts("2-Ø6", 38.0, 80.0)
    assert len(feats) == 2
    assert {f["diameter"] for f in feats} == {6.0}
    assert meta["hole_callout_count"] == 2


def test_a_stated_centre_to_centre_positions_them() -> None:
    """65 c-to-c on an 80 span puts them at 7.5 and 72.5, not at a guessed spacing."""
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, meta = _holes_from_callouts(
        "2-Ø6\n**Center-to-Center Vertical Spacing:** 65 mm", 38.0, 80.0
    )
    ys = sorted(f["center"][1] for f in feats)
    assert ys == [7.5, 72.5], ys
    assert meta["holes_placed_from"] == "pitch_centred"


def test_every_placed_hole_lands_inside_the_plate() -> None:
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, _ = _holes_from_callouts("4-φ13", 400.0, 120.0)
    for f in feats:
        x, y = f["center"]
        assert 0 < x < 400.0 and 0 < y < 120.0


def test_a_hole_bigger_than_the_plate_is_refused() -> None:
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    assert _holes_from_callouts("2-φ100", 38.0, 80.0) == ([], {})


def test_no_callout_places_no_holes() -> None:
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    assert _holes_from_callouts("SUS304 3t 38 x 80", 38.0, 80.0) == ([], {})


def test_a_size_note_is_not_a_hole_count() -> None:
    """`穴は 13φ` / `5φ穴` name the bore. They do not say there is one hole.

    `parse_hole_pattern` used to set count=1 so a blank plate still got a
    bore (`_holes_from_callouts` below). That 1 then became the feature-cap
    ceiling and deleted the holes the model had already named.
    """
    from factory_kernel.hole_pattern import parse_hole_pattern

    stated = parse_hole_pattern("発注 KEYTEC t3.2 切板 (ミガキ) 穴は 13φ")
    assert stated.diameter == 13.0
    assert stated.count == 0
    percent = parse_hole_pattern("MAIL SHEET t3.2 切板 穴は13％")
    assert percent.diameter == 13.0
    assert percent.count == 0
    phi_holes = parse_hole_pattern("t3.2 L曲げ 5φ穴 ℓ=2582")
    assert phi_holes.diameter == 5.0
    assert phi_holes.count == 0
    counted = parse_hole_pattern("4-φ13")
    assert counted.count == 4
    assert counted.diameter == 13.0


def test_a_fax_note_that_says_the_holes_are_is_a_hole() -> None:
    """`n-φd` needs a count. A mail-sheet writes `穴は 13φ` — the holes ARE 13φ,
    and the count is whatever the ink shows. Without this, a FAX with no `n-`
    shipped a plate and no bores (Metalman 452-260702). A bare φ on a shaft
    drawing still is not a hole: the word 穴は is the statement."""
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, meta = _holes_from_callouts(
        "発注 KEYTEC t3.2 切板 (ミガキ) 穴は 13φ", 145.0, 25.0
    )
    assert len(feats) == 1
    assert feats[0]["diameter"] == 13.0
    assert meta["hole_callout_count"] == 1
    assert _holes_from_callouts("シャフト φ13 長さ 80", 13.0, 80.0) == ([], {})


def test_ocr_percent_after_the_holes_are_is_still_a_phi() -> None:
    """Metalman page 1, direct OCR 2026-09-13: the note prints ``穴は 13φ`` and
    the detector writes ``穴は13％``. ``％`` is not a diameter in general (it is a
    percent), but after 穴は it can only be the ring of the φ."""
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, _ = _holes_from_callouts("MAIL SHEET t3.2 切板 穴は13％", 308.0, 145.0)
    assert len(feats) == 1
    assert feats[0]["diameter"] == 13.0
    assert _holes_from_callouts("割引 13％ OFF", 80.0, 80.0) == ([], {})


def test_a_fax_note_that_says_phi_holes_is_a_hole() -> None:
    """``5φ穴`` is the same statement as ``穴は 5φ``: the holes ARE φ5."""
    from factory_kernel.ir_from_constraints import _holes_from_callouts

    feats, _ = _holes_from_callouts("t3.2 L曲げ 5φ穴 ℓ=2582", 258.0, 53.5)
    assert len(feats) == 1
    assert feats[0]["diameter"] == 5.0
    assert _holes_from_callouts("シャフト φ13 長さ 80", 13.0, 80.0) == ([], {})


# --- the count the operator is warned with, corrected -------------------------------

def test_a_corner_radius_is_not_a_hole() -> None:
    """`4-R3` is four corners, not four holes. This count is compared against a count of
    HOLE features, so every radius on the sheet made an underfit no correct model could
    satisfy — RK01-00-002 expected 12 against a true 4."""
    assert _expected_feature_count("**Corner Radius:** 4-R3 (4 corners, R3)") == 0


def test_the_same_callout_twice_is_still_one_callout() -> None:
    """The doc lane writes a structured section AND dumps the raw title block, so a
    callout reaches this text more than once."""
    assert _expected_feature_count("2-Ø6 ... later raw dump ... 2-Ø6") == 2


def test_the_real_sheet_now_counts_four() -> None:
    text = ("**Corner Radius:** 4-R3 (4 corners, R3) **Top/Bottom:** 2-Ø6 "
            "**Middle:** 2-M5用皿モミ  raw: 2-Ø6 A 38 3 8 B B 2-M5用皿モミ 12.5")
    assert _expected_feature_count(text) == 4
