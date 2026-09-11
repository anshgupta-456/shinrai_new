"""A drawing may call out more than one kind of hole, and all of them are holes.

MEASURED 2026-09-11 on RK01-00-002: the sheet states `2-Ø6` and `2-M5用皿モミ` -- four
holes. The reader held ONE pattern, emitted the two Ø6, and raised
`feature_count_underfit` telling the operator to trace a hole pattern that it had in
fact already read and then discarded. The count was on the sheet the whole time.

What is read here is the count and the size. The POSITIONS are not: a pitch on the
sheet belongs to one group, so applying it to a row mixing groups would place holes on
evidence that was never about them. The lay-out therefore carries its own provenance,
`callout_layout`, and these tests pin that it never claims to be a reading.
"""
from __future__ import annotations

from factory_kernel.hole_pattern import parse_counted_hole_callouts
from factory_kernel.ir_from_constraints import _holes_from_callouts

RK01 = (
    "*   **Corner Radius:** 4-R3 (4 x R3)\n"
    "*   **Top Hole:** 2-Ø6 (2 x Ø6)\n"
    "*   **Center Hole:** 2-M5用皿モミ\n"
    "*   **Overall Width:** 38 mm\n*   **Overall Height:** 80 mm\n"
)


def test_both_callouts_are_read() -> None:
    groups = parse_counted_hole_callouts(RK01)
    assert [(g.count, g.diameter, g.kind) for g in groups] == [
        (2, 6.0, "hole"),
        (2, 5.0, "thread"),
    ]


def test_a_metric_thread_callout_is_holes() -> None:
    """`n-M<d>` is ordinary JIS/ISO notation, not one sheet's habit."""
    for text, want in (
        ("4-M8 タップ", (4, 8.0)),
        ("2-M5用皿モミ", (2, 5.0)),
        ("2-M5用皿ネジ", (2, 5.0)),
        ("6-M12", (6, 12.0)),
    ):
        got = parse_counted_hole_callouts(text)
        assert [(g.count, g.diameter) for g in got] == [want], text


def test_a_lone_thread_mention_is_not_a_hole_count() -> None:
    """Without a count prefix there is no statement about how many holes exist."""
    assert parse_counted_hole_callouts("M5 screw, SUS304") == []
    assert parse_counted_hole_callouts("tapped M8 thread") == []


def test_an_implausible_thread_size_is_refused() -> None:
    assert parse_counted_hole_callouts("2-M0.5") == []
    assert parse_counted_hole_callouts("2-M900") == []


def test_a_callout_and_its_gloss_are_not_two_callouts() -> None:
    """`2-Ø6 (2 x Ø6)` is one statement; counting it twice doubled the sheet."""
    groups = parse_counted_hole_callouts("2-Ø6 (2 x Ø6)")
    assert len(groups) == 1 and groups[0].count == 2


def test_two_different_sizes_stay_two_callouts() -> None:
    groups = parse_counted_hole_callouts("4-Ø6 and 2-Ø10")
    assert [(g.count, g.diameter) for g in groups] == [(4, 6.0), (2, 10.0)]


def test_every_called_out_hole_reaches_the_model() -> None:
    features, meta = _holes_from_callouts(RK01, 38.0, 80.0)
    assert len(features) == 4, features
    assert meta["hole_callout_count"] == 4
    assert sorted(f["diameter"] for f in features) == [5.0, 5.0, 6.0, 6.0]


def test_every_hole_lands_inside_the_plate() -> None:
    features, _meta = _holes_from_callouts(RK01, 38.0, 80.0)
    for f in features:
        cx, cy = f["center"]
        assert 0 < cx < 38.0 and 0 < cy < 80.0, f


def test_no_two_holes_are_placed_on_top_of_each_other() -> None:
    """Stacking the second group on the first would be worse than omitting it."""
    features, _meta = _holes_from_callouts(RK01, 38.0, 80.0)
    centres = [tuple(f["center"]) for f in features]
    assert len(set(centres)) == len(centres), centres


def test_a_laid_out_hole_never_claims_to_be_a_read_one() -> None:
    features, meta = _holes_from_callouts(RK01, 38.0, 80.0)
    assert meta["holes_placed_from"] == "callout_layout"
    for f in features:
        assert f["position_source"] == "callout_layout", f


def test_a_thread_hole_says_where_its_diameter_came_from() -> None:
    """A tapped M5 is drilled 4.2 and a clearance M5 is 5.5 -- the sheet says neither."""
    features, _meta = _holes_from_callouts(RK01, 38.0, 80.0)
    threads = [f for f in features if f["diameter"] == 5.0]
    assert threads and all(f["diameter_source"] == "thread_nominal" for f in threads)


def test_a_single_callout_still_uses_the_pitch_the_sheet_states() -> None:
    """The mixed-row lay-out must not cost a plain sheet its read positions."""
    features, meta = _holes_from_callouts(
        "2-Ø6\n**Center-to-Center Vertical Spacing:** 65 mm", 38.0, 80.0
    )
    assert [f["center"][1] for f in features] == [7.5, 72.5]
    assert meta["holes_placed_from"] == "pitch_centred"


def test_the_groups_are_recorded_for_the_operator() -> None:
    """What was read has to be inspectable, not just acted on."""
    _features, meta = _holes_from_callouts(RK01, 38.0, 80.0)
    groups = meta["hole_callout_groups"]
    assert {g["kind"] for g in groups} == {"hole", "thread"}
    assert all(g["evidence"] for g in groups)
