"""CADIMPROVEMENTPLAN20260828 §6 — the visual closure, and best-of-N.

Verify is text-parity: it asks whether the numbers in the IR agree with the numbers in
the OCR. A solid that is wrong in a way the numbers agree with — a plate where a flange
belongs, a profile of the right size and the wrong shape — passes every one of those
gates and becomes a quote.

So the seeded-mutant tests below are the point of the file: each one is a solid whose
NUMBERS are fine and whose SHAPE is not, and each one has to be caught by the
silhouette. And best-of-N gets the property §11's P3 gate names — sampling must never
lower the verified accuracy — as an assertion rather than a hope.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.best_of_n import Candidate, never_worse_than_first, select_best
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.reproject import (
    MIN_VIEW_IOU,
    ReprojectionReport,
    mask_iou,
    project,
    rasterize,
    score_views,
)
from factory_kernel.resolve import resolve
from factory_kernel.verify import verify_sketch_ir

SIZE = 64


def _model(doc: dict):
    res = parse_sketch_ir(doc)
    assert res.ir is not None, res.errors
    return resolve(res.ir), res.ir


PLATE = {
    "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60}],
    "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
    "features": [{"kind": "hole", "id": "h1", "center": [50, 30], "diameter": 20}],
}


def _mask(doc: dict, view: str = "front"):
    model, _ir = _model(doc)
    silhouette = project(model, view)
    assert silhouette is not None
    return rasterize(silhouette, SIZE)


# ── projection ──────────────────────────────────────────────────────────────

def test_a_plate_projects_to_its_outline_and_its_extrude_height() -> None:
    model, _ir = _model(PLATE)
    assert project(model, "front").principal_dims == (100.0, 60.0)
    assert project(model, "top").principal_dims == (100.0, 10.0)
    assert project(model, "side").principal_dims == (60.0, 10.0)


def test_holes_appear_in_the_front_view_only() -> None:
    """A through-hole seen from the side is hidden by the material around it; drawing
    it would invent a feature into the comparison."""
    model, _ir = _model(PLATE)
    assert len(project(model, "front").holes) == 1
    assert project(model, "top").holes == []


def test_a_turned_part_projects_as_its_mirrored_half_profile() -> None:
    from factory_kernel.view_fusion import ShaftStep, shaft_ir

    model, _ir = _model(shaft_ir([ShaftStep(20, 30), ShaftStep(30, 15)]))
    front = project(model, "front")
    assert front is not None
    width, length = front.principal_dims
    assert width == 30.0, "mirrored about the axis: the Ø30 step"
    assert length == 45.0


def test_a_turned_part_is_round_when_seen_down_the_axis() -> None:
    from factory_kernel.view_fusion import ShaftStep, shaft_ir

    model, _ir = _model(shaft_ir([ShaftStep(20, 30), ShaftStep(30, 15)]))
    top = project(model, "top")
    w, h = top.principal_dims
    assert w == pytest.approx(h, rel=0.01), "a body of revolution is circular from above"


def test_an_unbuildable_model_projects_to_nothing_rather_than_a_guess() -> None:
    model, _ir = _model({"entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 10, "height": 10}]})
    model.extrude_profile = None
    model.extrude_height = None
    assert project(model, "front") is None


def test_an_unknown_view_is_refused() -> None:
    model, _ir = _model(PLATE)
    with pytest.raises(ValueError):
        project(model, "isometric")


# ── rasterisation ───────────────────────────────────────────────────────────

def test_the_mask_is_the_silhouette_with_its_holes_removed() -> None:
    """The frame is SQUARE and the aspect is preserved, so a 100x60 plate fills 60% of
    it — a filled square here would mean the aspect had been normalised away, which is
    the bug that let the wrong-aspect mutant through."""
    mask = _mask(PLATE)
    filled = sum(sum(row) for row in mask)
    total = SIZE * SIZE
    # 0.60 of the frame for the plate, less ~5.2% of the plate for the Ø20 hole
    assert 0.55 < filled / total < 0.60


def test_a_mask_compared_with_itself_is_a_perfect_match() -> None:
    mask = _mask(PLATE)
    assert mask_iou(mask, mask) == 1.0


def test_masks_of_different_sizes_cannot_be_compared() -> None:
    model, _ir = _model(PLATE)
    small = rasterize(project(model, "front"), 32)
    with pytest.raises(ValueError):
        mask_iou(_mask(PLATE), small)


# ── the seeded wrong-solid mutants: right numbers, wrong shape ─────────────

def test_a_flange_read_as_a_plate_is_caught() -> None:
    """The 100x60 rectangle and the Ø100 disc have the same principal dimension and
    the same thickness. Every numeric gate passes; the silhouettes do not overlap."""
    disc = {
        "entities": [{"kind": "circle", "id": "d", "center": [50, 30], "diameter": 100}],
        "ops": [{"kind": "extrude", "profile": "d", "height": 10}],
    }
    assert mask_iou(_mask(PLATE), _mask(disc)) < MIN_VIEW_IOU


def test_a_missing_hole_pattern_is_caught_at_the_silhouette() -> None:
    solid = {**PLATE, "features": []}
    plate_mask, solid_mask = _mask(PLATE), _mask(solid)
    assert mask_iou(plate_mask, solid_mask) < 1.0, "the hole has to show up in the mask"


def test_a_plate_of_the_wrong_aspect_is_caught() -> None:
    """Both are 'a 10mm plate of 6000mm² area' — the numbers do not distinguish them."""
    wide = {
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 200, "height": 30}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
        "features": [{"kind": "hole", "id": "h1", "center": [100, 15], "diameter": 20}],
    }
    assert mask_iou(_mask(PLATE), _mask(wide)) < MIN_VIEW_IOU


def test_a_correct_solid_scores_a_pass() -> None:
    model, _ir = _model(PLATE)
    report = score_views(model, {"front": _mask(PLATE)})
    assert report.ok and report.min_iou == 1.0


# ── the report: unscored is not passed ──────────────────────────────────────

def test_no_source_views_means_unchecked_not_passed() -> None:
    """Absence of evidence reads as absence — a part with no comparable view has NOT
    been checked, and readiness must be able to tell that from a match."""
    model, _ir = _model(PLATE)
    report = score_views(model, {})
    assert report.available is False
    assert report.ok is False


def test_a_view_that_cannot_be_projected_is_a_failure_not_a_skip() -> None:
    model, _ir = _model(PLATE)
    report = score_views(model, {"detail": _mask(PLATE)})
    assert report.ok is False
    assert "could not be projected" in report.scores[0].note


def test_the_report_serialises_for_the_verify_envelope() -> None:
    model, _ir = _model(PLATE)
    payload = score_views(model, {"front": _mask(PLATE)}).to_dict()
    assert payload["ok"] is True
    assert payload["views"][0]["view"] == "front"
    assert payload["views"][0]["projected_dims"] == [100.0, 60.0]


# ── through verify, where readiness reads it ────────────────────────────────

def _report_for(doc: dict, source_doc: dict):
    model, ir = _model(doc)
    return ir, score_views(model, {"front": _mask(source_doc)})


def test_a_mismatch_is_a_hard_verify_error(monkeypatch) -> None:
    """The HARD-mode contract. The default is advisory until MIN_VIEW_IOU is calibrated
    (see test_reprojection_gate_mode.py); this pins what the gate does once it is."""
    monkeypatch.setenv("FACTORY_REPROJECTION_GATE", "hard")
    disc = {
        "entities": [{"kind": "circle", "id": "d", "center": [50, 30], "diameter": 100}],
        "ops": [{"kind": "extrude", "profile": "d", "height": 10}],
    }
    ir, report = _report_for(disc, PLATE)
    verified = verify_sketch_ir(ir, ocr_text="Ø100 t10", reprojection=report)
    codes = {i.code for i in verified.issues}
    assert "reprojection_mismatch" in codes
    assert verified.ok is False


def test_operator_confirmed_does_not_soften_a_shape_mismatch(monkeypatch) -> None:
    """A human confirming the numbers is not a human confirming the shape."""
    monkeypatch.setenv("FACTORY_REPROJECTION_GATE", "hard")
    disc = {
        "entities": [{"kind": "circle", "id": "d", "center": [50, 30], "diameter": 100}],
        "ops": [{"kind": "extrude", "profile": "d", "height": 10}],
    }
    ir, report = _report_for(disc, PLATE)
    verified = verify_sketch_ir(
        ir, ocr_text="Ø100 t10", reprojection=report, operator_confirmed=True
    )
    assert {i.code for i in verified.issues} & {"reprojection_mismatch"}
    assert verified.ok is False


def test_verify_without_a_reprojection_is_exactly_as_it_was() -> None:
    """The gate is additive: a caller that does not project sees no new issue."""
    _model_, ir = _model(PLATE)
    verified = verify_sketch_ir(ir, ocr_text="plate 100 x 60 t10")
    assert "reprojection_mismatch" not in {i.code for i in verified.issues}
    assert verified.reprojection is None


def test_a_matching_solid_adds_the_evidence_and_no_issue() -> None:
    ir, report = _report_for(PLATE, PLATE)
    verified = verify_sketch_ir(ir, ocr_text="plate 100 x 60 t10", reprojection=report)
    assert "reprojection_mismatch" not in {i.code for i in verified.issues}
    assert verified.to_dict()["reprojection"]["ok"] is True


def test_the_mismatch_code_is_quote_critical() -> None:
    """Stated where the readiness gate reads it, not only where it is raised."""
    api = (KERNEL.parent / "api" / "main.py").read_text(encoding="utf-8")
    assert '"reprojection_mismatch",' in api


# ── best-of-N: sampling must never lower accuracy ──────────────────────────

def _c(ok, iou=None, score=0.5, label=""):
    return Candidate(ir={}, verify_ok=ok, verify_score=score, reprojection_iou=iou, label=label)


def test_a_verifying_proposal_beats_one_that_does_not() -> None:
    selection = select_best([_c(False, 0.99), _c(True, 0.72)])
    assert selection.index == 1
    assert "verifies and the first did not" in selection.reason


def test_among_verifying_proposals_the_better_match_wins() -> None:
    selection = select_best([_c(True, 0.75), _c(True, 0.94)])
    assert selection.index == 1
    assert "matches the drawing better" in selection.reason


def test_a_tie_keeps_the_first_so_n_equals_1_is_unchanged() -> None:
    """N=3 on an easy drawing returns bit-for-bit what N=1 would have."""
    selection = select_best([_c(True, 0.9, label="greedy"), _c(True, 0.9), _c(True, 0.9)])
    assert selection.index == 0
    assert selection.winner.label == "greedy"


def test_sampling_never_returns_something_worse_than_the_first() -> None:
    """The §11 P3 property. A worse-but-chosen proposal still produces a solid, so its
    failure would be invisible without this."""
    cases = [
        [_c(True, 0.95), _c(False, 0.99), _c(True, 0.60)],
        [_c(False, 0.10), _c(False, 0.20)],
        [_c(True, None, 0.9), _c(True, None, 0.4)],
        [_c(True, 0.8)],
    ]
    for candidates in cases:
        selection = select_best(candidates)
        assert never_worse_than_first(selection, candidates), candidates


def test_a_candidate_without_a_reprojection_score_does_not_outrank_one_with_it() -> None:
    """Unscored must not win on a missing number — that is the unscored-is-not-passed
    rule again, one layer up."""
    selection = select_best([_c(True, 0.80), _c(True, None)])
    assert selection.index == 0


def test_the_selection_records_what_it_rejected() -> None:
    selection = select_best([_c(False, 0.1, label="a"), _c(True, 0.9, label="b")])
    assert selection.considered == 2
    assert selection.rejected == ["a"]


def test_selecting_from_nothing_is_a_bug_not_a_none() -> None:
    with pytest.raises(ValueError):
        select_best([])
