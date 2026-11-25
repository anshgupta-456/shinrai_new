"""The reprojection check's reference contour is the one with the shape of what was built.

MEASURED 2026-10-21 on a customer sheet: a correct a plate scored front IoU 0.59
because the unhinted contour detector returned the largest survivor -- the cluster the
morphological close makes of the part plus its dimension and extension lines (2916 x 619 px,
18 corners) -- and `reprojection_mismatch`, an error under the hard gate, fired on the RIGHT
model. The detector already takes `expect_aspect`; the check never passed it.

A WRONG solid must still be caught: with no contour of ITS aspect on the page the check falls
back to the unhinted read, as before.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import reprojection_masks as RM  # noqa: E402
from engineering_parser import geometry_cv  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402


def _outline(w_px: float, h_px: float) -> SimpleNamespace:
    """A rectangle outline as the detector reports it: normalised points + pixel bbox."""
    pw, ph = 3325.0, 2385.0
    x0, y0 = 0.2, 0.5
    pts = [(x0, y0), (x0 + w_px / pw, y0), (x0 + w_px / pw, y0 + h_px / ph), (x0, y0 + h_px / ph)]
    return SimpleNamespace(
        points=pts, bbox=(x0, y0, x0 + w_px / pw, y0 + h_px / ph),
        px_bbox=(x0 * pw, y0 * ph, x0 * pw + w_px, y0 * ph + h_px),
    )


_PLATE = _outline(1554, 249)        # the real plate, aspect 6.24
_CLUSTER = _outline(2916, 619)      # the dimension-line cluster, aspect 4.71


def _ir(w: float, h: float):
    return parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0}],
        "features": [], "clarify": [],
        "dimensions": [
            {"type": "linear", "id": "w", "value": w, "target": "plate.w", "source": "vlm"},
            {"type": "linear", "id": "h", "value": h, "target": "plate.h", "source": "vlm"},
        ],
    }).ir


@pytest.fixture()
def page(tmp_path):
    out = tmp_path / "p.png"
    cv2.imwrite(str(out), np.full((60, 80), 255, dtype=np.uint8))
    RM._front_mask_cached.cache_clear()
    return out


def _fake_detector(calls: list, *, finds_hinted: bool):
    def detect(path, *, expect_aspect=None, prior_bbox=None):
        calls.append(expect_aspect)
        if expect_aspect and finds_hinted:
            return _PLATE, 0, []
        if expect_aspect:
            return None, 0, ["no_outline_candidate"]
        return _CLUSTER, 0, []
    return detect


def test_a_correct_plate_matches_the_contour_with_its_shape(monkeypatch, page) -> None:
    calls: list = []
    monkeypatch.setattr(geometry_cv, "detect_part_outline", _fake_detector(calls, finds_hinted=True))
    report = RM.reprojection_report(_ir(306.0, 50.0), page)
    assert report is not None and report.ok, report.scores
    assert calls and calls[0] == pytest.approx(306.0 / 50.0, rel=0.01)
    assert len(calls) == 1, "the hinted contour was found, so the unhinted read is not needed"


def test_a_wrong_plate_finds_no_contour_of_its_shape_and_is_still_refused(monkeypatch, page) -> None:
    calls: list = []
    monkeypatch.setattr(geometry_cv, "detect_part_outline", _fake_detector(calls, finds_hinted=False))
    report = RM.reprojection_report(_ir(150.0, 100.0), page)     # a plate the page does not hold
    assert report is not None and not report.ok, "a solid with no matching contour must not pass"
    assert calls[0] == pytest.approx(150.0 / 100.0, rel=0.01) and calls[-1] is None


def test_without_a_hint_nothing_changes(monkeypatch, page) -> None:
    calls: list = []
    monkeypatch.setattr(geometry_cv, "detect_part_outline", _fake_detector(calls, finds_hinted=True))
    assert RM.front_mask_from_page(page) is not None
    assert calls == [None]
