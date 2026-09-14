"""An unverified dimension is not a disagreeing dimension.

`build_tolerance_report` suppresses `ok` on a degraded run so the operator's table shows
no green ticks for geometry nothing checked. The verifier then read `ok is False` as
disagreement and raised `dimension_mismatch` -- "N dimension(s) do not match resolved
geometry" -- at error severity.

MEASURED 2026-09-11 on RK01-00-002: the plate resolved to exactly 38 x 80 and both
dimensions requested exactly 38 and 80, delta 0.0, and the operator was told two of them
did not match. That is a factual claim about the drawing, and it was false; a reader
who is told a number disagrees goes looking for a disagreement that is not there.
"""
from __future__ import annotations

from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir

PLATE = {
    "schema_version": 2,
    "units": "mm",
    "view": "front",
    "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                  "width": 38.0, "height": 80.0}],
    "dimensions": [
        {"type": "linear", "id": "ocr_w", "value": 38.0, "target": "plate.w",
         "source": "ocr_callout"},
        {"type": "linear", "id": "ocr_h", "value": 80.0, "target": "plate.h",
         "source": "ocr_callout"},
    ],
    "features": [],
    "ops": [],
    "metadata": {"vision_degraded": True},
}


def _ir(**over):
    from factory_kernel.ir import SketchIR  # noqa: PLC0415

    data = dict(PLATE)
    data.update(over)
    return SketchIR.model_validate(data)


def test_a_matching_dimension_on_a_degraded_run_is_marked_matched() -> None:
    rows = [r for r in build_tolerance_report(_ir()) if r.get("id") in ("ocr_w", "ocr_h")]
    assert len(rows) == 2
    for row in rows:
        assert row["delta"] == 0.0
        assert row["matched"] is True, row
        assert row["ok"] is False, "a degraded run still shows no green tick"


def test_the_verifier_does_not_call_a_matching_dimension_a_mismatch() -> None:
    report = verify_sketch_ir(_ir(), ocr_text="38 x 80 plate", vision_degraded=True)
    codes = [i.code for i in report.issues]
    assert "dimension_mismatch" not in codes, codes


def test_the_failure_that_can_actually_happen_is_still_reported() -> None:
    """A dimension whose target names nothing still stops the job.

    Worth recording: a dimension can never DISAGREE numerically with a target it can
    resolve against, because `resolve` applies it -- ask for `plate.w = 260` on a 38 mm
    plate and the plate becomes 260. So the failure this gate really catches is the
    dimension that resolves to nothing: a number the reader took off the drawing and
    then attached to no geometry. Such a row has no delta, so it can never be `matched`,
    and the degraded exemption cannot reach it.

    It is reported ONCE, by `dimension_target_missing`, which says what actually
    happened. It used to arrive as that AND as `dimension_mismatch` -- "N dimension(s)
    do not match resolved geometry" -- which describes a number that disagrees, and this
    is a number with nothing to disagree with. `_dimensioned_but_unmodelled`'s docstring
    makes the same complaint about the same message. What matters to the operator, and
    what is asserted here, is that the job does not pass.
    """
    orphan = dict(PLATE)
    orphan["dimensions"] = [
        {"type": "linear", "id": "ocr_w", "value": 38.0, "target": "flange.w",
         "source": "ocr_callout"},
    ]
    rows = build_tolerance_report(_ir(**orphan))
    row = next(r for r in rows if r["id"] == "ocr_w")
    assert row["resolved"] is None
    assert row.get("matched") is not True, "an unresolved row must never read as matched"

    report = verify_sketch_ir(_ir(**orphan), ocr_text="38 x 80", vision_degraded=True)
    codes = {i.code for i in report.issues}
    assert "dimension_target_missing" in codes, codes
    assert not report.ok, "a number bound to nothing may not ship"
    blocking = {i.code for i in report.issues if i.severity == "error"}
    assert "dimension_target_missing" in blocking, report.issues
