"""P6 — Stage 8 fixes what it can, on every route, and says what it did.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The SKU tree's ninth recorded instance of registered-but-unreachable was
exactly this: `repair_unbuildable_geometry` existed, was tested, and a
joined document reached neither of the two funnels that called it, so a
multi-part IR was "the one geometry in this pipeline that could be told
exactly what was wrong with it and never offered an operator that fixes
it". In THIS tree it is worse — there is no repair at all. Stage 8 builds
a report and Stage 9 writes it to disk.

So repair lives INSIDE Stage 8, which is the one funnel every route passes.
The nine stage names are the spec's (§5) and a tenth is not available;
putting it in `deliver` would make writing files conditional on fixing
them. `verify` becomes: judge, repair what the judgement names, rebuild,
judge again — and record both judgements.

THE RULE A LADDER NEEDS AND A SINGLE PART NEVER DOES. Every operator was
written for ONE part, so on a document of several the cheapest way to
answer a complaint about part three is to stop having part three. A repair
that reduces the body count is REFUSED, whatever it does to the report.

JUDGED BY WHAT IT CHANGED, NOT BY A SCORE. `repair_verifies_better` would
approve the deletion above, because the score goes up. An operator is kept
when the check it claims to answer stops failing and no other check starts.
"""
from __future__ import annotations

from drawing_pipeline.cad import call


def _outline(width=None, height=None, thickness=3.0, bbox=(0.0, 0.0, 400.0, 300.0)):
    params = {"thickness_mm": thickness}
    params.update({k: v for k, v in (("width_mm", width), ("height_mm", height)) if v is not None})
    return {"id": "outline_1", "feature_type": "outline", "params": params, "bbox": bbox}


def _ir(features, dimensions=()):
    return {"features": tuple(features), "dimensions": tuple(dimensions),
            "relationships": (), "constraints": ()}


# --- the ladder is reachable ------------------------------------------------

def test_stage_eight_repairs_and_says_so():
    """A plate the ink sized in pixels but never in millimetres builds no
    solid at all. Stage 8 used to report that and stop."""
    job = {"ir": _ir((_outline(),)), "cad": {"solids": ()}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["repairs"], "no operator ran on a job that built nothing"
    assert out["repairs"][0]["operator"] == "best_estimate_extent"
    assert out["ir"]["features"][0]["params"]["width_mm"] is not None


def test_a_job_that_verifies_is_left_alone():
    job = {"ir": _ir((_outline(width=400.0, height=300.0),)),
           "cad": {"solids": ({"name": "cadquery", "imported": True},)}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["repairs"] == ()
    assert out["ir"] is job["ir"], "an untouched IR must come back as the same object"


def test_the_report_is_the_one_after_repair():
    job = {"ir": _ir((_outline(),)), "cad": {"solids": ()}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["verify_report"]["checks"], "the post-repair judgement is the report"
    assert out["verify_report"].get("before") is not None, "the first judgement is kept"


# --- best estimate: always emit, never silently ------------------------------

def test_a_best_estimate_names_what_is_unproven():
    """`Always emit CAD` is a standing rule: produce a model and flag the
    defects. A size taken from pixels at an ASSUMED 1:1 is a real answer
    about shape and a guess about scale, and it must say which."""
    job = {"ir": _ir((_outline(),)), "cad": {"solids": ()}, "package": {}}
    params = call("cad.verify_and_repair", job)["ir"]["features"][0]["params"]
    assert params["best_estimate"] is True
    assert "scale" in params["unproven"]


def test_a_measured_extent_is_preferred_to_the_pixels():
    """Rank 5 beats rank 4 here exactly as it does in `wire._sized`."""
    job = {"ir": _ir((_outline(),)), "cad": {"solids": ()},
           "package": {"pages": ({"geometry": {"outlines": (
               {"id": "outline_1", "width_mm": 80.0, "height_mm": 50.0,
                "extent_source": "ink_span"},)}},)}}
    params = call("cad.verify_and_repair", job)["ir"]["features"][0]["params"]
    assert params["width_mm"] == 80.0
    assert params["height_mm"] == 50.0
    assert params.get("best_estimate") is not True


def test_an_outline_with_no_pixels_and_no_reading_is_not_invented():
    """There is nothing to estimate FROM. A refusal here is not a silent
    one: `topology` still reports `no_solid` as an error."""
    job = {"ir": _ir((_outline(bbox=None),)), "cad": {"solids": ()}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["ir"]["features"][0]["params"].get("width_mm") is None
    assert "topology" in out["verify_report"]["errors"]


def test_a_part_that_already_has_a_size_is_not_re_estimated():
    job = {"ir": _ir((_outline(width=400.0, height=300.0),)), "cad": {"solids": ()}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert all(row["operator"] != "best_estimate_extent" for row in out["repairs"])


# --- dimension_match --------------------------------------------------------

def test_a_stated_dimension_resizes_the_outline_it_measures():
    """`redimension` is §11.5's strongest check. When it fails, the sheet's
    own number is the better evidence and the geometry moves to it."""
    dims = ({"id": "d1", "value_mm": 250.0, "driving": True,
             "geometry_refs": ("outline_1",), "role": "width"},)
    job = {"ir": _ir((_outline(width=400.0, height=300.0),), dims),
           "cad": {"solids": ({"name": "cadquery", "imported": True},),
                   "solve": {"points": {}}}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["ir"]["features"][0]["params"]["width_mm"] == 250.0
    assert any(row["operator"] == "dimension_match" for row in out["repairs"])


def test_a_dimension_that_agrees_moves_nothing():
    dims = ({"id": "d1", "value_mm": 400.0, "driving": True,
             "geometry_refs": ("outline_1",), "role": "width"},)
    job = {"ir": _ir((_outline(width=400.0, height=300.0),), dims),
           "cad": {"solids": ({"name": "cadquery", "imported": True},),
                   "solve": {"points": {}}}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert out["ir"]["features"][0]["params"]["width_mm"] == 400.0


# --- a repair may not cost a body -------------------------------------------

def test_a_repair_that_loses_a_part_is_refused():
    """The rule a joined document needs. An operator written for one part,
    turned loose on four laid out side by side, answers a complaint about
    part three by deleting part three — and the score goes up."""
    before = _ir((_outline(), {"id": "outline_2", "feature_type": "outline",
                               "params": {"thickness_mm": 3.0}, "bbox": (500.0, 0.0, 900.0, 300.0)}))
    kept = call("cad.repair_keeps_every_body", before, _ir((_outline(width=400.0, height=300.0),)))
    assert kept is False


def test_a_repair_that_keeps_every_part_is_allowed():
    before = _ir((_outline(),))
    after = _ir((_outline(width=400.0, height=300.0),))
    assert call("cad.repair_keeps_every_body", before, after) is True


# --- the ladder is bounded and ordered --------------------------------------

def test_the_loop_is_bounded():
    job = {"ir": _ir((_outline(bbox=None),)), "cad": {"solids": ()}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert len(out["repairs"]) <= 3


def test_every_registered_operator_is_gated_on_a_check_this_tree_emits():
    """The ledger this repo keeps is of operators that were registered and
    could never run. A ladder is the easiest place to add another."""
    from drawing_pipeline.cad.repair import operators
    from drawing_pipeline.cad.validate import CHECKS

    # Imported, not registered: it is introspection, not an operator on the
    # job path, and the reachability guard is right to refuse it a slot.
    names = {name for name, _fn in CHECKS}
    for row in operators():
        assert row["answers"] & names, f"{row['name']} answers no check that exists"


def test_the_ledger_names_the_check_each_repair_answered():
    job = {"ir": _ir((_outline(),)), "cad": {"solids": ()}, "package": {}}
    row = call("cad.verify_and_repair", job)["repairs"][0]
    assert row["answered"] == "topology"
    assert row["changed"]


def test_repair_never_raises_on_rubbish():
    out = call("cad.verify_and_repair", {"ir": None, "cad": None, "package": None})
    assert out["verify_report"]["checks"]


# --- a read diameter beside its own pixels is a scale -----------------------

def _pkg_hole(radius_px, diameter_mm):
    return {"pages": ({"holes": ({"id": "h1", "radius_px": radius_px,
                                  "diameter_mm": diameter_mm},)},)}


def test_a_stated_diameter_gives_the_part_its_scale():
    """MEASURED on the `cad_ink` golden. Sizing the plate from pixels at an
    assumed 1:1 gave 4.826 mm — while the hole cut into it carried a READ
    `φ12`. A 12 mm hole in a 4.8 mm plate is not a best estimate, it is two
    different units in one solid. The hole's 18.44 px against its own 12 mm
    is 3.07 px/mm, and the 38 px outline is 12.37 mm."""
    job = {"ir": _ir((_outline(bbox=(81.0, 81.0, 119.0, 119.0)),)), "cad": {"solids": ()},
           "package": _pkg_hole(18.43637271371249, 12.0)}
    params = call("cad.verify_and_repair", job)["ir"]["features"][0]["params"]
    assert params["extent_source"] == "hole_handshake"
    assert 12.0 < params["width_mm"] < 12.8
    assert "scale" not in params["unproven"], "the scale is no longer a guess"


def test_the_handshake_is_a_median_not_one_pairing():
    """A SURVIVING MUTANT found the first version of this: the liar was
    LAST, so `sorted(...)[len//2]` and `ratios[0]` gave the same answer and
    swapping the median for "take the first" changed nothing. It is first
    here, which is also the realistic case — a misread φ near the top of
    the sheet carries the page if one pairing is allowed to."""
    pkg = {"pages": ({"holes": (
        {"id": "liar", "radius_px": 30.0, "diameter_mm": 1.0},
        {"id": "a", "radius_px": 30.0, "diameter_mm": 10.0},
        {"id": "b", "radius_px": 30.0, "diameter_mm": 10.0},
    )},)}
    assert call("cad.repair_hole_handshake", pkg) == 6.0


def test_no_stated_diameter_falls_back_to_the_nominal_scale():
    job = {"ir": _ir((_outline(bbox=(0.0, 0.0, 400.0, 300.0)),)), "cad": {"solids": ()},
           "package": {"pages": ({"holes": ()},)}}
    params = call("cad.verify_and_repair", job)["ir"]["features"][0]["params"]
    assert params["extent_source"] == "nominal_scale"
    assert "scale" in params["unproven"]


def test_a_read_extent_still_outranks_the_handshake():
    job = {"ir": _ir((_outline(bbox=(81.0, 81.0, 119.0, 119.0)),)), "cad": {"solids": ()},
           "package": {"pages": ({"holes": ({"id": "h1", "radius_px": 18.4, "diameter_mm": 12.0},),
                                  "geometry": {"outlines": ({"id": "outline_1", "width_mm": 80.0,
                                                             "height_mm": 50.0,
                                                             "extent_source": "ink_span"},)}},)}}
    params = call("cad.verify_and_repair", job)["ir"]["features"][0]["params"]
    assert params["width_mm"] == 80.0
    assert params["extent_source"] == "ink_span"


# --- a repair is judged by what it changed ---------------------------------

def test_a_repair_that_did_not_answer_its_check_is_discarded():
    """A SURVIVING MUTANT: `answered_the_check` could return True
    unconditionally and the whole suite stayed green — nothing asked what
    happens when an operator runs and the complaint remains."""
    before = {"errors": ("topology",), "checks": ({"name": "topology", "ok": False},)}
    assert call("cad.repair_answered_the_check", "topology", before, {"errors": ("topology",)}) is False
    assert call("cad.repair_answered_the_check", "topology", before, {"errors": ()}) is True


def test_a_repair_that_breaks_a_passing_check_is_discarded():
    """The second surviving mutant: dropping the "and nothing else broke"
    term changed nothing, because no test had a repair that fixed one
    thing and broke another. That is the shape a plausible-but-wrong
    operator takes."""
    before = {"errors": ("topology",),
              "checks": ({"name": "topology", "ok": False}, {"name": "redimension", "ok": True})}
    after = {"errors": ("redimension",)}
    assert call("cad.repair_answered_the_check", "topology", before, after) is False


def test_a_check_that_could_not_be_asked_before_is_not_damage():
    """`best_estimate_extent` gives an unsized plate a size, `topology`
    goes green, and `redimension` — skipped until now because there was no
    solid to measure — can finally be asked and fails. Refusing the repair
    for that deadlocks the ladder on the commonest case there is."""
    before = {"errors": ("topology",),
              "checks": ({"name": "topology", "ok": False},
                         {"name": "redimension", "ok": None, "skipped": "no_driving_dimensions"})}
    after = {"errors": ("redimension",)}
    assert call("cad.repair_answered_the_check", "topology", before, after) is True


def test_a_check_that_was_already_failing_elsewhere_is_not_held_against_it():
    before = {"errors": ("topology", "mass"),
              "checks": ({"name": "topology", "ok": False}, {"name": "mass", "ok": False})}
    after = {"errors": ("mass",)}
    assert call("cad.repair_answered_the_check", "topology", before, after) is True


def test_two_operators_run_in_two_rounds():
    """A SURVIVING MUTANT: `MAX_ROUNDS` could be 1 and everything passed,
    because no case needed a second operator after the first. A part with
    no size AND a dimension that disagrees needs both — and in that order,
    since a part with no size cannot be re-dimensioned."""
    dims = ({"id": "d1", "value_mm": 250.0, "driving": True,
             "geometry_refs": ("outline_1",), "role": "width"},)
    job = {"ir": _ir((_outline(bbox=(0.0, 0.0, 400.0, 300.0)),), dims),
           "cad": {"solids": (), "solve": {"points": {}}}, "package": {}}
    out = call("cad.verify_and_repair", job)
    assert tuple(row["operator"] for row in out["repairs"]) == (
        "best_estimate_extent", "dimension_match")
    assert out["ir"]["features"][0]["params"]["width_mm"] == 250.0
