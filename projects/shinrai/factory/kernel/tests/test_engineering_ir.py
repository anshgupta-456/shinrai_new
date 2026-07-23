"""EngineeringIR v2 envelope — HITL lifecycle tests (hitl-v2-design §3/§5)."""
from __future__ import annotations

import pytest

from factory_kernel.engineering_ir import (
    ADDED,
    JOB_EXTRACTED,
    JOB_IN_REVIEW,
    JOB_VALIDATED,
    MODIFIED,
    PROPOSED,
    REJECTED,
    VERIFIED,
    add_element,
    build_envelope,
    transition,
    validate_job,
    validated_projection,
)


def _ir() -> dict:
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 50.0}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 100.0, "target": "plate.w"},
            {"type": "linear", "id": "ocr_thickness", "value": 3.2, "target": "thickness"},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [30.0, 25.0], "diameter": 10.0},
            {"kind": "hole", "id": "h2", "center": [70.0, 25.0], "diameter": 10.0},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {"material": "SPHC", "sheet_thickness_mm": 3.2, "ocr_text": "SPHC 3.2t"},
    }


def test_build_envelope_all_proposed_with_provenance():
    env = build_envelope(_ir(), pipeline_sha="abc123")
    assert env["schema"] == "engineering-ir/v2"
    assert env["validation"]["state"] == JOB_EXTRACTED
    assert all(e["status"] == PROPOSED for e in env["elements"].values())
    # provenance inference from existing merge conventions
    assert env["elements"]["dimension:ocr_thickness"]["source"] == "ocr"
    assert env["elements"]["dimension:w"]["source"] == "vlm"
    assert env["elements"]["feature:h1"]["source"] == "vlm"
    assert env["elements"]["op:0"]["source"] == "ocr"  # ocr_thickness present
    # history[0] is the AI original
    h0 = env["elements"]["feature:h1"]["history"][0]
    assert h0["action"] == PROPOSED and h0["value"]["diameter"] == 10.0
    assert env["document"]["material"] == "SPHC"
    assert env["validation"]["counts"][PROPOSED] == 6


def test_fabricated_holes_marked_merge_source():
    ir = _ir()
    ir["metadata"]["hole_normalize"] = {"adjusted": 2, "pattern": "linear_midline"}
    env = build_envelope(ir)
    assert env["elements"]["feature:h1"]["source"] == "merge"
    assert env["elements"]["feature:h1"]["confidence"] < 0.5


def test_transition_modify_updates_ir_and_preserves_original():
    env = build_envelope(_ir())
    event = transition(env, "feature:h1", MODIFIED, actor="operator:mrinal",
                       value={"center": [32.0, 25.0], "diameter": 12.0})
    el = env["elements"]["feature:h1"]
    assert el["status"] == MODIFIED and el["modified_by"] == "operator:mrinal"
    # SketchIR item carries the operator value (legacy consumers see it)
    backing = next(f for f in env["sketch_ir"]["features"] if f["id"] == "h1")
    assert backing["diameter"] == 12.0
    # the AI original is untouched in history[0]; event captured before-state
    assert el["history"][0]["value"]["diameter"] == 10.0
    assert event["before"]["diameter"] == 10.0
    assert env["validation"]["state"] == JOB_IN_REVIEW


def test_validate_blocks_while_proposed_then_passes():
    env = build_envelope(_ir())
    with pytest.raises(ValueError, match="proposed"):
        validate_job(env, actor="operator")
    for key in list(env["elements"]):
        transition(env, key, VERIFIED, actor="operator")
    validate_job(env, actor="operator")
    assert env["validation"]["state"] == JOB_VALIDATED
    with pytest.raises(ValueError, match="validated"):
        transition(env, "feature:h1", REJECTED, actor="operator")


def test_projection_excludes_rejected_and_requires_validation():
    env = build_envelope(_ir())
    with pytest.raises(ValueError, match="fail-closed"):
        validated_projection(env)
    transition(env, "feature:h2", REJECTED, actor="op")
    for key, el in env["elements"].items():
        if el["status"] == PROPOSED:
            transition(env, key, VERIFIED, actor="op")
    validate_job(env, actor="op")
    projected = validated_projection(env)
    ids = [f["id"] for f in projected["features"]]
    assert ids == ["h1"]  # h2 rejected → excluded; h1 kept
    assert len(projected["entities"]) == 1


def test_add_element_lands_in_both_layers():
    env = build_envelope(_ir())
    key, event = add_element(
        env, "features",
        {"kind": "hole", "center": [50.0, 25.0], "diameter": 8.0},
        actor="operator",
    )
    assert env["elements"][key]["status"] == ADDED
    assert env["elements"][key]["source"] == "operator"
    assert any(f.get("diameter") == 8.0 for f in env["sketch_ir"]["features"])
    assert event["action"] == ADDED


def test_envelope_does_not_mutate_caller_ir():
    ir = _ir()
    env = build_envelope(ir)
    transition(env, "feature:h1", MODIFIED, actor="op", value={"diameter": 99.0})
    assert ir["features"][0]["diameter"] == 10.0  # caller's dict untouched
