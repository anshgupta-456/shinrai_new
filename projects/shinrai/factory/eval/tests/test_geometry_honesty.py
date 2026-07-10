import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_ai_test_eval import geometry_honesty


def _job() -> dict:
    return {
        "status": "ready",
        "readiness": "quote_ready",
        "quote_ready": True,
        "step_available": True,
        "dxf_available": True,
        "blocking_clarify_codes": [],
        "verify_report": {"part_family": "plate", "score": 1.0},
        "ir": {
            "entities": [{"kind": "rect", "id": "p"}],
            "features": [{"kind": "hole", "id": "h1"}],
            "ops": [{"kind": "extrude", "profile": "p", "height": 3}],
            "metadata": {},
        },
    }


def test_geometry_honesty_accepts_matching_quote_ready_job():
    score = geometry_honesty(_job(), {"expected_geometry": {"family": "plate", "hole_count": 1}})
    assert score["pass"]
    assert not score["false_ready"]


def test_geometry_honesty_marks_flat_hopper_false_ready():
    job = _job()
    job["verify_report"]["part_family"] = "hopper"
    score = geometry_honesty(job, {"expected_geometry": {"family": "hopper"}})
    assert not score["pass"]
    assert score["false_ready"]
    assert "formed_part_flat_or_missing" in score["reasons"]


def test_geometry_honesty_rejects_fabricated_dimensions_and_missing_artifacts():
    job = _job()
    job["step_available"] = False
    job["ir"]["metadata"]["fabricated_dimensions"] = ["thickness"]
    score = geometry_honesty(job, {"expected_geometry": {"family": "plate"}})
    assert {"missing_step", "fabricated_dimensions"} <= set(score["reasons"])
