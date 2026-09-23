"""P5 ④ — §5.2, and the one rule that keeps a reader from overwriting a ruler.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

    operator 6 › ocr_callout = vlm = ink_span 5 › ocr_positioned = cv 4 ›
    constraint_graph 3 › guess 1

Until P4 there was never more than one candidate for anything, so the rank
existed only as prose in the plan and as `extent_source` strings that
nothing compared. Now the reader answers the same question as the ink, and
the interesting case is not who outranks whom — it is what happens when
NEITHER does.

**A tie does not move the field.** `vlm` sits LEVEL with `ink_span`, so a
model reading `30` cannot displace a span measured at 29.8. The caller
lists the deterministic lane first and `sorted` is stable. That is the
difference between the reader FILLING a field nothing else could supply —
the whole point of S4 — and the reader OVERWRITING a measurement, which is
how a lane that scores IoU≈0 on positions gets to decide a dimension.
"""
from __future__ import annotations

from drawing_pipeline.bind import call
from drawing_pipeline.bind.rank import RANK


def _ink(value):
    return {"value": value, "source": "ink_span"}


def _read(value):
    return {"value": value, "source": "vlm"}


# --- the ladder -------------------------------------------------------------

def test_the_reader_is_level_with_the_ink_never_above_it():
    assert RANK["vlm"] == RANK["ink_span"] == RANK["ocr_callout"]
    assert RANK["operator"] > RANK["vlm"] > RANK["cv"] > RANK["constraint_graph"] > RANK["guess"]


def test_an_unnamed_source_ranks_below_a_guess():
    """It may not outrank a lane that declared itself."""
    assert call("bind.rank_of", None) < RANK["guess"]
    assert call("bind.rank_of", "something_new") < RANK["guess"]


def test_a_joined_stamp_ranks_at_its_WORSE_half():
    """`ink_span+ocr_positioned` means one axis was measured and one was
    merely sitting beside an edge. Ranking the pair at the better of the
    two lends the weaker axis authority it never earned."""
    assert call("bind.rank_of", "ink_span+ocr_positioned") == RANK["ocr_positioned"]
    assert call("bind.rank_of", "ink_span") == RANK["ink_span"]


# --- the tie ----------------------------------------------------------------

def test_a_tie_keeps_the_deterministic_lane():
    out = call("bind.merge", (_ink(29.8), _read(30.0)))
    assert out["value"] == 29.8
    assert out["source"] == "ink_span"


def test_a_tie_that_moves_the_field_is_a_mutant():
    """If the reader ever wins a tie, this is the test that says so."""
    reversed_order = call("bind.merge", (_read(30.0), _ink(29.8)))
    assert reversed_order["value"] == 30.0, "order decides a tie — so the caller's order is load-bearing"


def test_the_reader_fills_what_the_ink_never_measured():
    """The case P4 exists for: no span, so no ink candidate at all."""
    out = call("bind.merge", (_read(2.0),))
    assert out["value"] == 2.0
    assert out["source"] == "vlm"


def test_an_operator_outranks_everything():
    out = call("bind.merge", (_ink(29.8), _read(30.0), {"value": 31.0, "source": "operator"}))
    assert out["value"] == 31.0


def test_a_higher_rank_wins_regardless_of_order():
    out = call("bind.merge", (_ink(29.8), {"value": 31.0, "source": "operator"}))
    assert out["source"] == "operator"


# --- the disagreement -------------------------------------------------------

def test_a_loser_that_disagrees_is_recorded():
    """A field that had two answers must not read like a field that had one."""
    out = call("bind.merge", (_ink(29.8), _read(45.0)))
    assert out["conflicts"] == ({"value": 45.0, "source": "vlm", "rank": RANK["vlm"]},)


def test_a_loser_that_agrees_is_not_a_conflict():
    assert call("bind.merge", (_ink(29.8), _read(30.0)))["conflicts"] == ()


def test_agreement_is_not_granted_for_being_small():
    """3.2 and 3.0 are two different gauges, not one rounded twice."""
    assert not call("bind.agree", 3.2, 3.0)
    assert call("bind.agree", 300.0, 301.0)


# --- absence ----------------------------------------------------------------

def test_nothing_offered_is_an_answer_and_it_is_None():
    """A zero or a fallback here is how an unknown becomes a silent wrong
    number in the solid. The repair ladder can act on absence."""
    assert call("bind.merge", ()) is None
    assert call("bind.merge", ({"source": "vlm"}, {"value": None, "source": "ink_span"})) is None


def test_an_unreadable_value_does_not_agree_with_anything():
    assert not call("bind.agree", "thirty", 30.0)
    assert not call("bind.agree", None, None)
