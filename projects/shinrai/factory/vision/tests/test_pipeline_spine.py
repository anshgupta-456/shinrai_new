"""The post-vision spine helpers — CADIMPROVEMENTPLAN §10.

`run_factory_fugu_pipeline` wrote the verify→stamp→clarify→re-parse tail four times
and the build→verify→keep-if-better repair twice. The copies had already drifted, and
the codebase records what that cost in its own comment above the degraded branch:
"previously this early-return skipped Dimension Assignment and left origin holes."

These helpers are where that sequence now lives once, so this is where it is tested.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from factory_kernel.verify import VerifyIssue, VerifyReport
from factory_pipeline import cv_provenance, finalize_verified, try_verified_repair


def _FakeReport(ok: bool, score: float = 0.5, issues=None) -> VerifyReport:
    """A real ``VerifyReport``, because a fake of one has already cost a green suite.

    This was a hand-rolled stand-in exposing `ok`, `score` and `to_dict()` — enough for
    the tail as it stood. When `finalize_verified` learned to run the repair loop
    (2026-09-12) it began reading `report.issues`, which the real report has and the
    stand-in did not, and two tests died on an AttributeError inside the code under
    test. The same trap is recorded in AGENTS.md for the web-gate fake, where it hid an
    ungated gateway behind twelve passing tests.

    So there is no surface left to drift: the helper builds the real dataclass, and
    anything the production code learns to read is here by construction.
    """
    return VerifyReport(ok=ok, part_family="plate", score=score, issues=list(issues or []))


class _FakeIr:
    def __init__(self, d):
        self._d = d

    def model_dump(self):
        import copy

        return copy.deepcopy(self._d)


def _plate_ir(**over):
    d = {
        "units": "mm",
        "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "width": 80, "height": 50}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
        "features": [],
        "dimensions": [],
        "clarify": [],
        "metadata": {},
    }
    d.update(over)
    return _FakeIr(d)


# ── finalize_verified: the tail that was written out four times ─────────────────

def test_the_verify_report_and_ocr_always_land_on_the_metadata():
    out = finalize_verified(_plate_ir(), _FakeReport(True, 0.91), ocr_text="plate 80x50")
    meta = out.ir.model_dump()["metadata"]
    assert meta["verify_report"]["score"] == 0.91
    assert meta["ocr_text"] == "plate 80x50"


def test_ocr_text_is_bounded_so_a_huge_sheet_cannot_ride_into_the_ir():
    out = finalize_verified(_plate_ir(), _FakeReport(True), ocr_text="x" * 9000)
    assert len(out.ir.model_dump()["metadata"]["ocr_text"]) == 4000


def test_a_failed_verify_raises_clarify_from_its_own_errors():
    report = _FakeReport(
        False, 0.2,
        issues=[VerifyIssue(code="missing_thickness", message_en="no t", severity="error")],
    )
    out = finalize_verified(_plate_ir(), report, ocr_text="plate")
    assert "missing_thickness" in [c.get("code") for c in out.ir.model_dump()["clarify"]]


def test_a_passing_verify_raises_no_clarify():
    out = finalize_verified(_plate_ir(), _FakeReport(True, 0.95), ocr_text="plate")
    assert out.ir.model_dump()["clarify"] == []


def test_apply_clarify_false_is_the_blocking_branch_and_stays_silent():
    """That branch already carries the codes that routed it there; re-deriving them
    from verify would double them. A real difference, kept as a flag, not 'fixed'."""
    report = _FakeReport(False, 0.2, issues=[VerifyIssue(code="x", message_en="m")])
    out = finalize_verified(_plate_ir(), report, ocr_text="p", apply_clarify=False)
    assert out.ir.model_dump()["clarify"] == []


def test_degraded_is_stamped_only_when_asked():
    on = finalize_verified(_plate_ir(), _FakeReport(True), ocr_text="p", vision_degraded=True)
    off = finalize_verified(_plate_ir(), _FakeReport(True), ocr_text="p")
    assert on.ir.model_dump()["metadata"].get("vision_degraded") is True
    assert "vision_degraded" not in off.ir.model_dump()["metadata"]


def test_cv_provenance_rides_along_when_supplied():
    out = finalize_verified(
        _plate_ir(),
        _FakeReport(True),
        ocr_text="p",
        extra_meta=cv_provenance({"cv_circle_count": 4, "ocr_bolt_repair": True, "noise": 1}),
    )
    meta = out.ir.model_dump()["metadata"]
    assert meta["cv_circle_count"] == 4 and meta["ocr_bolt_repair"] is True
    assert "noise" not in meta, "only cv_/ocr_bolt provenance is carried"


# ── try_verified_repair: a repair may never lower the score it was called to raise ──

def test_a_repair_that_verifies_worse_is_refused():
    """The acceptance rule is the whole point of the helper: `report.ok or
    report.score > current.score`. Without it a 'repair' can quietly make things worse."""
    import factory_pipeline as fp

    orig = fp.verify_sketch_ir
    fp.verify_sketch_ir = lambda ir, **kw: _FakeReport(False, 0.10)  # worse than 0.80
    try:
        assert try_verified_repair(
            {"units": "mm", "view": "front", "entities": [{"id": "p", "kind": "rect", "width": 10, "height": 10}]},
            current_report=_FakeReport(False, 0.80),
            ocr_text="",
            payload={},
            merge=False,
        ) is None
    finally:
        fp.verify_sketch_ir = orig


def test_a_repair_that_verifies_better_is_accepted():
    import factory_pipeline as fp

    orig = fp.verify_sketch_ir
    fp.verify_sketch_ir = lambda ir, **kw: _FakeReport(False, 0.90)  # better than 0.30
    try:
        got = try_verified_repair(
            {"units": "mm", "view": "front", "entities": [{"id": "p", "kind": "rect", "width": 10, "height": 10}]},
            current_report=_FakeReport(False, 0.30),
            ocr_text="",
            payload={},
            merge=False,
        )
        assert got is not None and got[1].score == 0.90
    finally:
        fp.verify_sketch_ir = orig


def test_no_candidate_is_not_a_repair():
    assert try_verified_repair(None, current_report=_FakeReport(False), ocr_text="", payload={}) is None
    assert try_verified_repair({}, current_report=_FakeReport(False), ocr_text="", payload={}) is None
