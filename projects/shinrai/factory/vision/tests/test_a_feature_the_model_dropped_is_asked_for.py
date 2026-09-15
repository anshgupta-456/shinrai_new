"""A feature the model measured and never emitted is asked about, once, with guards.

MEASURED 2026-09-15 on `225-260702-100-KS`: a 270 x 240 plate, four `extrude/cut` ops
against `h1`..`h4`, five dimensions measuring them (including `radius 9 -> h1`), the
`hole_position` clarify the skill asks for -- and `features: []`. The part shipped as an
unbroken plate, and the verifier said so (`feature_count_underfit`) without being able to
do anything about it.

Nothing can COMPUTE those centres: they are not in the OCR, not in the ink
(`detect_circles` raw_count 0 on that fax), not in the model's own answer. So they are
asked for. These tests are about the guards, because a located hole is a cut in metal --
the network call itself is exercised through `accept`, which is where every decision is.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

from undeclared_features import (  # noqa: E402
    accept,
    apply_located,
    askable_ids,
    build_prompt,
    outline_size,
    stated_diameter,
)

#: `225-260702-100-KS` verbatim, trimmed to what matters.
KS225 = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0],
                  "width": 270, "height": 240}],
    "features": [],
    "dimensions": [
        {"type": "linear", "id": "w", "value": 270, "target": "plate.w"},
        {"type": "linear", "id": "d1", "value": 180, "target": "h1"},
        {"type": "radius", "id": "r1", "value": 9, "target": "h1"},
        {"type": "linear", "id": "d2", "value": 18, "target": "h2"},
    ],
    "ops": [
        {"kind": "extrude", "profile": "plate", "height": 20, "op": "add"},
        {"kind": "extrude", "profile": "h1", "height": 220, "op": "cut"},
        {"kind": "extrude", "profile": "h2", "height": 240, "op": "cut"},
    ],
}


def _answer(*features):
    return {"features": list(features)}


def _f(fid, x, y, d):
    return {"id": fid, "center_x": x, "center_y": y, "diameter": d}


# ---------------------------------------------------------------- what gets asked

def test_the_dropped_features_are_what_is_asked_about() -> None:
    assert askable_ids(KS225) == ["h1", "h2"]


def test_a_self_consistent_answer_asks_nothing() -> None:
    """No question, no latency, no risk: the ordinary case must cost nothing."""
    doc = dict(KS225, dimensions=KS225["dimensions"][:1], ops=KS225["ops"][:1])
    assert askable_ids(doc) == []


def test_an_answer_that_dropped_everything_is_not_patched_up(monkeypatch) -> None:
    """Past a point this is not a few dropped features, it is a different reading of the
    sheet, and re-sampling the extraction is the honest response."""
    import undeclared_features as U

    monkeypatch.setattr(U, "MAX_IDS", 1)
    assert U.askable_ids(KS225) == []


def test_the_question_carries_what_the_model_already_said() -> None:
    prompt = build_prompt(KS225, askable_ids(KS225))
    assert "h1" in prompt and "h2" in prompt
    assert "ø18" in prompt, "the size it already measured is not in the question"
    assert "270" in prompt and "240" in prompt, "the part's own extent is missing"
    assert "LEAVE IT OUT" in prompt, "nothing tells it that omitting is allowed"


# ---------------------------------------------------------------- the guards

def test_a_located_hole_is_accepted() -> None:
    out = accept(KS225, ["h1", "h2"], _answer(_f("h1", 40.0, 50.0, 18.0)))
    assert len(out) == 1
    assert out[0]["center"] == [40.0, 50.0]
    assert out[0]["kind"] == "hole" and out[0]["source"] == "vlm"


def test_the_size_the_first_pass_read_wins() -> None:
    """THE re-ask locates; it does not re-size. `radius 9` was read off the drawing."""
    out = accept(KS225, ["h1"], _answer(_f("h1", 40.0, 50.0, 99.0)))
    assert out[0]["diameter"] == 18.0, out


def test_a_size_the_first_pass_never_gave_is_REFUSED() -> None:
    """INVERTED 2026-09-15 after this module did net harm on the corpus.

    It used to accept the re-ask's own diameter when the first pass gave none. MEASURED:
    on 7098-TN the model had dimensioned `h1`..`h8` with LINEAR values only -- never a
    radius, never a diameter -- so nothing had said those were circles, and asking put a
    hole off the plate (0.65 -> 0.0, `holes_off_plate`). A linear dimension on an id is
    ambiguous: a pitch, an offset, a length. Ambiguity is not evidence of a bore.

    The re-ask may supply a POSITION for something already read as round. It may not
    decide that something IS round.
    """
    assert accept(KS225, ["h2"], _answer(_f("h2", 40.0, 50.0, 7.5))) == []


def test_an_id_nobody_referenced_is_refused() -> None:
    """THE central refusal: this can never introduce a feature of its own."""
    assert accept(KS225, ["h1"], _answer(_f("h9", 40.0, 50.0, 6.0))) == []


def test_a_centre_off_the_part_is_refused() -> None:
    for cx, cy in ((400.0, 50.0), (40.0, 500.0), (-1.0, 50.0), (0.0, 50.0)):
        assert accept(KS225, ["h2"], _answer(_f("h2", cx, cy, 6.0))) == [], (cx, cy)


def test_a_hole_bigger_than_the_part_is_refused() -> None:
    assert accept(KS225, ["h2"], _answer(_f("h2", 40.0, 50.0, 240.0))) == []


def test_a_hole_with_no_size_is_refused() -> None:
    assert accept(KS225, ["h2"], _answer(_f("h2", 40.0, 50.0, 0.0))) == []
    assert accept(KS225, ["h2"], _answer(_f("h2", 40.0, 50.0, -3.0))) == []


def test_a_duplicate_id_is_taken_once() -> None:
    out = accept(KS225, ["h1"], _answer(_f("h1", 40.0, 50.0, 18.0),
                                        _f("h1", 90.0, 50.0, 18.0)))
    assert len(out) == 1 and out[0]["center"] == [40.0, 50.0]


def test_rubbish_is_survived() -> None:
    assert accept(KS225, ["h1"], None) == []
    assert accept(KS225, ["h1"], {}) == []
    assert accept(KS225, ["h1"], {"features": "not a list"}) == []
    assert accept(KS225, ["h1"], _answer({"id": "h1"})) == []
    assert accept(KS225, ["h1"], _answer(_f("h1", "x", 50.0, 6.0))) == []


def test_each_feature_stands_on_its_own() -> None:
    """Unlike a perimeter pattern, these are independent measurements: three located
    holes plus an honest underfit beats an unbroken plate."""
    out = accept(KS225, ["h1", "h2"],
                 _answer(_f("h1", 40.0, 50.0, 18.0), _f("h2", 9999.0, 50.0, 6.0)))
    assert [f["id"] for f in out] == ["h1"]


# ---------------------------------------------------------------- applying them

def test_applying_records_what_was_located() -> None:
    doc = {k: (list(v) if isinstance(v, list) else v) for k, v in KS225.items()}
    out = apply_located(doc, accept(KS225, ["h1"], _answer(_f("h1", 40.0, 50.0, 18.0))))
    assert [f["id"] for f in out["features"]] == ["h1"]
    assert out["metadata"]["located_undeclared"] == ["h1"]


def test_applying_nothing_changes_nothing() -> None:
    doc = {k: (list(v) if isinstance(v, list) else v) for k, v in KS225.items()}
    assert apply_located(doc, []) is doc
    assert "metadata" not in doc or "located_undeclared" not in doc.get("metadata", {})


# ---------------------------------------------------------------- helpers + wiring

def test_a_radius_is_half_a_diameter() -> None:
    assert stated_diameter(KS225, "h1") == 18.0
    assert stated_diameter(KS225, "h2") is None
    assert outline_size(KS225) == (270.0, 240.0)


def test_the_extractor_actually_asks() -> None:
    """Ninth instance of registered-but-unreachable is recent enough to pin call sites."""
    import inspect

    import extract_sketch_qwen9b as X

    src = inspect.getsource(X)
    assert "locate_undeclared_features(" in src, "the question is never asked"
    assert "apply_located(raw_doc, _located)" in src
    assert src.index("repair_self_consistency(raw_doc)") < src.index(
        "locate_undeclared_features("
    ), "the rename must run first, or it asks about ids it could have resolved"


def test_it_can_be_turned_off(monkeypatch) -> None:
    import undeclared_features as U

    monkeypatch.setenv("FACTORY_LOCATE_UNDECLARED", "0")
    assert U.locate_enabled() is False

# ------------------------------------------------- the guards the corpus taught (2026-09-15)

def test_a_slot_is_not_a_hole() -> None:
    """MEASURED on 590-260625-9253-MH: the model described `slot.w = 40`, `slot.h = 12`
    -- a 40 x 12 SLOT -- and this module made a round Ø12 hole of it. A `.w`/`.h` pair is
    a rectangle's extents; nothing about it says circle."""
    mh = {
        "entities": [{"kind": "rect", "id": "plate", "width": 50, "height": 50}],
        "dimensions": [{"type": "linear", "target": "slot.w", "value": 40},
                       {"type": "linear", "target": "slot.h", "value": 12},
                       {"type": "linear", "target": "slot.y", "value": 30}],
        "ops": [{"kind": "extrude", "profile": "slot", "op": "cut"}],
    }
    assert askable_ids(mh) == [], "a named shape was offered to a question about holes"


def test_a_path_outline_is_measured_not_ignored() -> None:
    """MEASURED on 7098-TN: its outline is a `path`, so `outline_size` returned None and
    the bounds check SILENTLY did not apply. A guard that quietly does not run is worse
    than no guard."""
    tn = {"entities": [{"kind": "path", "id": "outline", "start": [0, 0],
                        "segments": [{"to": [300, 0]}, {"to": [300, 200]}]}]}
    assert outline_size(tn) == (300.0, 200.0)


def test_with_no_measurable_outline_nothing_is_placed() -> None:
    """Refuse, never wave through."""
    doc = {"entities": [], "dimensions": [{"type": "radius", "target": "h1", "value": 3}]}
    assert accept(doc, ["h1"], _answer(_f("h1", 10.0, 10.0, 6.0))) == []
