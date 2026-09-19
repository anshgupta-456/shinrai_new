"""§9.1 Test 3 — all 24 treatments recorded; disagreement is never promoted."""
from __future__ import annotations

from drawing_pipeline.ocr.consensus import settle
from drawing_pipeline.ocr.region_refiner import ENGINES, TREATMENTS


def _readings(agree_on: frozenset[str]) -> tuple[dict, ...]:
    rows = []
    for name in TREATMENTS:
        paddle, uocr = _PAIR[name in agree_on]
        rows.append({"treatment": name, "paddle": paddle, "uocr": uocr})
    return tuple(rows)


_AGREE = ("φ12", "φ12")
_DISSENT = ("φ12", "φI2")
_PAIR = {True: _AGREE, False: _DISSENT}


def test_all_twenty_four_treatments_are_recorded() -> None:
    out = settle(_readings(frozenset({"t13_tight_x3", "t17_morph_close", "t21_tight_x3_esrgan"})))
    assert out["treatments_run"] == 24
    assert len(out["readings"]) == len(ENGINES) * len(TREATMENTS)
    assert out["text"] == "φ12"
    assert out["consensus"] is True
    assert out["agreement_support"] == 3
    assert set(out["settled_by"]) == {
        "t13_tight_x3",
        "t17_morph_close",
        "t21_tight_x3_esrgan",
    }
    dissent_names = {row["treatment"] for row in out["dissenting"]}
    assert "t9_tight_native" in dissent_names
    assert len(out["dissenting"]) == 21


def test_unresolved_disagreement_is_not_promoted() -> None:
    out = settle(_readings(frozenset()))
    assert out["consensus"] is False
    assert out["agreement_support"] == 0
    assert out["agreement"] == 0.0
    assert out["text"] == ""
    assert out["treatments_run"] == 24

# --- per-engine self-consistency -------------------------------------------
# Added after the live corpus run showed the cross-engine vote is silent on
# most regions (page 1: 2 settled of 18; page 2: 1 of 7), so all 48 readings
# were being discarded and the region reported `text: ""`.


def _rows(paddle: dict[str, str], uocr: dict[str, str]) -> tuple[dict, ...]:
    """Ladder-shaped rows: one per (treatment, engine), absent = no answer."""
    return tuple(
        {"treatment": name, "engine": engine, "text": text}
        for name in TREATMENTS
        for engine, text in (("paddle", paddle.get(name, "")), ("uocr", uocr.get(name, "")))
    )


def test_an_engine_that_agreed_with_itself_is_not_recorded_as_unreadable():
    """The defect this closes.

    One engine reads "660" on fifteen independent treatments; the other never
    answers. Consensus is correctly false -- but the region is NOT unreadable,
    and before this it was indistinguishable from one.
    """
    fifteen = {name: "660" for name in TREATMENTS[:15]}
    out = settle(_rows(paddle=fifteen, uocr={}))

    assert out["consensus"] is False, "the engines genuinely did not agree"
    assert out["text"] == ""
    assert out["paddle_text"] == "660"
    assert out["paddle_support"] == 15
    assert out["paddle_ran"] == 15
    assert out["uocr_support"] == 0, "an engine that never spoke supports nothing"
    assert out["uocr_text"] == ""


def test_a_region_nobody_could_read_still_reports_nothing():
    """The other side of the same coin -- the distinction is the whole point."""
    out = settle(_rows(paddle={}, uocr={}))
    for engine in ("paddle", "uocr"):
        assert out[f"{engine}_text"] == ""
        assert out[f"{engine}_support"] == 0
        assert out[f"{engine}_ran"] == 0


def test_support_is_counted_over_rungs_the_engine_answered_not_all_24():
    """Confident and merely quiet must be tellable apart.

    An engine that answered twice and agreed with itself twice is 2/2, not a
    unanimous 2/24 -- and not a suspicious 2 out of nothing either.
    """
    twice = {name: "R5" for name in TREATMENTS[:2]}
    out = settle(_rows(paddle=twice, uocr={}))
    assert (out["paddle_support"], out["paddle_ran"]) == (2, 2)


def test_the_engines_own_majority_wins_not_its_last_word():
    """It is an argmax over what the engine said, not a latest-write."""
    mixed = {name: "660" for name in TREATMENTS[:9]}
    mixed.update({name: "GGO" for name in TREATMENTS[9:12]})
    out = settle(_rows(paddle=mixed, uocr={}))
    assert out["paddle_text"] == "660"
    assert out["paddle_support"] == 9
    assert out["paddle_ran"] == 12, "the three dissenting rungs still count as answered"


def test_self_consistency_never_promotes_a_region_to_consensus():
    """The trust boundary: this ranks, it does not decide.

    An engine unanimous with itself on all 24 rungs while the other is silent
    must still report consensus false -- otherwise one engine talking to itself
    becomes indistinguishable from two engines agreeing.
    """
    every = {name: "660" for name in TREATMENTS}
    out = settle(_rows(paddle=every, uocr={}))
    assert out["paddle_support"] == 24
    assert out["consensus"] is False
    assert out["agreement_support"] == 0
    assert out["text"] == ""


def test_a_real_agreement_is_unharmed():
    """The honest case keeps working, and both profiles corroborate it."""
    every = {name: "660" for name in TREATMENTS}
    out = settle(_rows(paddle=every, uocr=every))
    assert out["consensus"] is True
    assert out["text"] == "660"
    assert out["paddle_support"] == 24
    assert out["uocr_support"] == 24


def test_the_profile_is_normalised_like_the_vote_is():
    """Otherwise the two halves of this module would disagree about equality."""
    spaced = {TREATMENTS[0]: "660", TREATMENTS[1]: " 660 ", TREATMENTS[2]: "660"}
    out = settle(_rows(paddle=spaced, uocr={}))
    assert out["paddle_support"] == 3, "whitespace must not split the engine's own vote"
