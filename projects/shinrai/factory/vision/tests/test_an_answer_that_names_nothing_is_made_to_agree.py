"""A model's answer is made to agree with itself, without inventing anything.

MEASURED 2026-09-15 over 40 stored extractions: **29 reference an id they never declared.**
Two shapes, two different answers:

  * `596-260702-3147-BIN` and `182-260302-NAM` returned `{"target": "plate.t"}` with their
    only entity named something else. The shape and the number both exist; only the name is
    wrong, and if exactly ONE entity could carry that attribute there is no other reading.
  * `225-260702-100-KS` dimensioned `h1`..`h4`, wrote four `extrude/cut` ops against them,
    added the `hole_position` clarify -- and emitted `features: []`. The centres were never
    written down, so nothing here may place them.

The line is whether the fix needs a number nobody wrote. Renaming needs none; placing a
hole needs a centre. So this renames and never places -- the rule `perimeter_holes` already
follows when it refuses a pattern it cannot fully resolve.
"""
from __future__ import annotations

from ir_self_consistency import (
    rebind_attribute_targets,
    repair_self_consistency,
    undeclared_reference_ids,
)

#: `225-260702-100-KS` verbatim, trimmed to the shape that matters.
KS225 = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0],
                  "width": 270, "height": 240}],
    "dimensions": [
        {"type": "linear", "id": "w", "value": 270, "target": "plate.w"},
        {"type": "linear", "id": "d1", "value": 180, "target": "h1"},
        {"type": "radius", "id": "r1", "value": 9, "target": "h1"},
        {"type": "linear", "id": "d2", "value": 18, "target": "h2"},
    ],
    "ops": [
        {"kind": "extrude", "profile": "plate", "height": 20, "op": "add"},
        {"kind": "extrude", "profile": "h1", "height": 220, "op": "cut"},
    ],
}


def _one_rect(target):
    return {
        "units": "mm", "view": "front",
        "entities": [{"id": "outline", "kind": "rect", "corner": [0, 0],
                      "width": 30, "height": 10.5}],
        "dimensions": [{"type": "linear", "id": "t", "value": 2.0, "target": target}],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 2.0, "op": "add"}],
    }


# ------------------------------------------------------------------ what is undeclared

def test_both_dimensions_and_ops_are_asked() -> None:
    """They say different things: a dimension means the reader MEASURED it, a cut op
    means it meant to remove material there. ks225 did both."""
    refs = undeclared_reference_ids(KS225)
    assert set(refs) == {"h1", "h2"}, refs
    assert "dimension" in refs["h1"] and any(r.startswith("op:") for r in refs["h1"])
    assert refs["h2"] == {"dimension"}


def test_a_declared_id_is_not_reported() -> None:
    assert "plate" not in undeclared_reference_ids(KS225)


def test_a_pitch_naming_two_holes_asks_about_each() -> None:
    """`h1,h2` is a pitch between two holes. The joined string names nothing; each end
    is a real question."""
    doc = dict(KS225, ops=[], dimensions=[{"type": "linear", "id": "p", "value": 50,
                                          "target": "h7,h8"}])
    assert set(undeclared_reference_ids(doc)) == {"h7", "h8"}


def test_nothing_to_report_on_a_consistent_answer() -> None:
    assert undeclared_reference_ids(_one_rect("outline.t")) == {}
    assert undeclared_reference_ids({}) == {}


# ------------------------------------------------------------------ the rename

def test_the_naming_slip_is_repaired() -> None:
    """596-BIN exactly: `plate.t` against an entity called `outline`."""
    doc, rewrites = rebind_attribute_targets(_one_rect("plate.t"))
    assert doc["dimensions"][0]["target"] == "outline.t", doc["dimensions"][0]
    assert rewrites == ["plate.t -> outline.t"]


def test_extents_rebind_as_well_as_thickness() -> None:
    for attr in ("w", "h"):
        doc, rewrites = rebind_attribute_targets(_one_rect(f"plate.{attr}"))
        assert doc["dimensions"][0]["target"] == f"outline.{attr}", rewrites


def test_two_candidates_are_left_alone() -> None:
    """THE central refusal. With two rectangles `plate.w` could be either, and a guess
    puts one part's width on another."""
    doc = _one_rect("plate.w")
    doc["entities"].append({"id": "second", "kind": "rect", "corner": [0, 0],
                            "width": 9, "height": 9})
    out, rewrites = rebind_attribute_targets(doc)
    assert rewrites == []
    assert out["dimensions"][0]["target"] == "plate.w"


def test_a_target_that_already_resolves_is_untouched() -> None:
    doc, rewrites = rebind_attribute_targets(_one_rect("outline.t"))
    assert rewrites == []
    assert doc["dimensions"][0]["target"] == "outline.t"


def test_a_bare_hole_target_is_never_rebound() -> None:
    """`h1` has no attribute, so there is nothing to say it means the plate. Rebinding it
    would put a hole's measurement on the outline."""
    out, rewrites = rebind_attribute_targets(KS225)
    assert rewrites == []
    assert [d["target"] for d in out["dimensions"]][1] == "h1"


def test_an_unknown_attribute_is_not_rebound() -> None:
    """`resolve` applies `.w`/`.h`/`.t` and nothing else; inventing a binding for
    `.center_x` would move a hole."""
    out, rewrites = rebind_attribute_targets(_one_rect("plate.center_x"))
    assert rewrites == []


def test_thickness_prefers_what_is_actually_extruded() -> None:
    """`.t` belongs to the profile a solid is built from, not to any rectangle lying
    around -- a cutout is a rect too."""
    doc = _one_rect("plate.t")
    doc["entities"].append({"id": "window", "kind": "rect", "corner": [1, 1],
                            "width": 5, "height": 5})
    out, rewrites = rebind_attribute_targets(doc)
    assert out["dimensions"][0]["target"] == "outline.t", rewrites


# ------------------------------------------------------------------ never places

def test_no_feature_is_ever_created() -> None:
    """THE line this module does not cross. ks225's centres were never written down."""
    before = len(KS225.get("features") or [])
    out, notes = repair_self_consistency({k: list(v) if isinstance(v, list) else v
                                          for k, v in KS225.items()})
    assert len(out.get("features") or []) == before == 0
    assert "h1" in notes["undeclared_refs"] and "h2" in notes["undeclared_refs"]
    assert notes["undeclared_ref_count"] == 2


def test_what_it_did_is_recorded() -> None:
    out, notes = repair_self_consistency(_one_rect("plate.t"))
    assert notes["rebound_targets"] == ["plate.t -> outline.t"]
    assert "undeclared_refs" not in notes, "nothing should be left dangling"


def test_a_clean_answer_produces_no_notes() -> None:
    _, notes = repair_self_consistency(_one_rect("outline.t"))
    assert notes == {}


# ------------------------------------------------------------------ the wiring
# The eighth and ninth instances of "registered but unreachable" are recent enough that a
# new operator gets its call site pinned at the source, not just its behaviour tested.

def _extractor_src() -> str:
    import inspect

    import extract_sketch_qwen9b as X

    return inspect.getsource(X)


def test_the_extractor_actually_calls_it() -> None:
    assert "repair_self_consistency(raw_doc)" in _extractor_src(), (
        "the repair exists and the extraction path never reaches it"
    )


def test_it_runs_before_the_ir_is_normalised() -> None:
    """After `_normalize_vision_ir` the dimensions have already been bound, and a rename
    then is a rename of something nothing will read."""
    src = _extractor_src()
    assert src.index("repair_self_consistency(raw_doc)") < src.index(
        "data = _normalize_vision_ir(raw_doc)"
    )


def test_the_resample_predicate_judges_the_repaired_answer() -> None:
    """A naming slip has exactly one reading, so spending another sample on the image to
    be told the same thing again is waste -- 2 of the corpus's 29."""
    src = _extractor_src()
    assert "residual_dangling(d)" in src
    assert "lambda d: dangling_targets(d)" not in src


def test_residual_dangling_does_not_mutate_what_it_is_asked_about() -> None:
    """It is a question, not the repair."""
    from extract_sketch_qwen9b import residual_dangling

    doc = _one_rect("plate.t")
    assert residual_dangling(doc) == []
    assert doc["dimensions"][0]["target"] == "plate.t", "the question rewrote the answer"


def test_a_feature_the_model_dropped_still_costs_a_resample() -> None:
    """The rename must not quietly excuse the serious case: ks225's `h1` is a hole that
    was measured and never emitted, and that IS worth another sample."""
    from extract_sketch_qwen9b import residual_dangling

    assert residual_dangling(KS225), "a dropped feature must still be a reason to retry"
