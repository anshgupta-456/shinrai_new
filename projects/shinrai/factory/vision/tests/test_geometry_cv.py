"""Tests for the deterministic CV geometry lane.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

These build synthetic drawings with KNOWN geometry, so every assertion is against
ground truth rather than a golden file that could itself be wrong. The cases that
matter most are the negative ones: this lane must never invent a dimension, and an
IR built from CV alone must never be able to claim it is corroborated.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parent.parent
KERNEL = VISION.parent / "kernel"
for _p in (VISION, KERNEL):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

cv2 = pytest.importorskip("cv2", reason="CV geometry lane requires OpenCV")
np = pytest.importorskip("numpy")

from engineering_parser.geometry_cv import (  # noqa: E402
    CVGeometry,
    HoleInPart,
    PartOutline,
    detect_part_outline,
    extract_cv_geometry,
    resolve_scale,
)
from engineering_parser.ir_from_cv import build_cv_ir, corroborates  # noqa: E402


def _draw(
    tmp_path: Path,
    name: str,
    *,
    size: tuple[int, int] = (900, 1200),
    plate: tuple[int, int, int, int] | None = (300, 250, 900, 700),
    holes: list[tuple[int, int, int]] | None = None,
    frame: bool = True,
    title_block: bool = True,
) -> Path:
    """Render a synthetic engineering drawing: sheet frame, part outline, holes."""
    h, w = size
    img = np.full((h, w), 255, dtype=np.uint8)
    if frame:
        cv2.rectangle(img, (20, 20), (w - 20, h - 20), 0, 2)
    if title_block:
        cv2.rectangle(img, (w - 420, h - 120), (w - 30, h - 30), 0, 2)
    if plate is not None:
        x0, y0, x1, y1 = plate
        cv2.rectangle(img, (x0, y0), (x1, y1), 0, 3)
    for cx, cy, r in holes or []:
        cv2.circle(img, (cx, cy), r, 0, 3)
    path = tmp_path / name
    cv2.imwrite(str(path), img)
    return path


class TestOutlineDetection:
    def test_finds_the_plate_not_the_sheet_frame(self, tmp_path: Path) -> None:
        img = _draw(tmp_path, "plate.png", plate=(300, 250, 900, 700))
        outline, _, _ = detect_part_outline(img)
        assert outline is not None, "should detect the plate outline"
        # Normalised bbox should match the drawn rectangle, not the page frame.
        x0, y0, x1, y1 = outline.bbox
        assert x0 == pytest.approx(300 / 1200, abs=0.03)
        assert x1 == pytest.approx(900 / 1200, abs=0.03)
        assert outline.area_frac < 0.82, "must not have latched onto the sheet frame"

    def test_rectangular_plate_is_flagged_rectangular(self, tmp_path: Path) -> None:
        img = _draw(tmp_path, "rect.png", plate=(300, 250, 900, 700))
        outline, _, _ = detect_part_outline(img)
        assert outline is not None
        assert outline.is_rectangular
        assert outline.corner_count == 4

    def test_aspect_ratio_is_measured_correctly(self, tmp_path: Path) -> None:
        # 600 wide x 450 tall in pixels on a 1200x900 page → aspect 1.333
        img = _draw(tmp_path, "aspect.png", plate=(300, 250, 900, 700))
        outline, _, _ = detect_part_outline(img)
        assert outline is not None
        assert outline.aspect == pytest.approx(600 / 450, rel=0.08)

    def test_blank_sheet_yields_no_outline(self, tmp_path: Path) -> None:
        img = _draw(tmp_path, "blank.png", plate=None, title_block=False)
        outline, _, _ = detect_part_outline(img)
        assert outline is None, "an empty sheet must not produce a phantom part"

    def test_missing_file_is_graceful(self) -> None:
        outline, _, notes = detect_part_outline(Path("does-not-exist.png"))
        assert outline is None
        assert "cv_unavailable" in notes

    def test_sheet_frame_alone_is_never_reported_as_a_part(self, tmp_path: Path) -> None:
        """Regression: measured on real drawings, sheet frames occupy 0.76-0.81 of
        the page with an A-series aspect (~1.41) — indistinguishable from a large
        plate by area or aspect alone, and accepting one fabricates a convincing
        part out of the paper itself. Span on BOTH axes is the discriminator.
        """
        img = _draw(tmp_path, "frame_only.png", plate=None, title_block=False, frame=True)
        outline, _, _ = detect_part_outline(img)
        assert outline is None, "the sheet border must never be returned as the part"

    def test_a_wide_part_is_not_mistaken_for_a_frame(self, tmp_path: Path) -> None:
        """The span rule must not reject genuinely wide parts — a part can be
        full-width or full-height, just not both at once.
        """
        img = _draw(tmp_path, "wide.png", plate=(60, 380, 1140, 560))
        outline, _, _ = detect_part_outline(img)
        assert outline is not None, "a wide flat bar is a valid part, not a frame"
        assert outline.aspect > 3.0


class TestHoleExtraction:
    def test_holes_inside_the_plate_are_found_and_positioned(self, tmp_path: Path) -> None:
        img = _draw(
            tmp_path,
            "holes.png",
            plate=(300, 250, 900, 700),
            holes=[(400, 350, 30), (800, 350, 30), (400, 600, 30), (800, 600, 30)],
        )
        geom = extract_cv_geometry(img, circle_accumulator=40.0)
        assert geom.available and geom.outline is not None
        assert len(geom.holes) == 4, f"expected 4 holes, got {len(geom.holes)}"
        # Part-relative coordinates must be inside the unit square.
        for hole in geom.holes:
            assert 0.0 <= hole.u <= 1.0
            assert 0.0 <= hole.v <= 1.0

    def test_hole_positions_are_part_relative_not_page_relative(self, tmp_path: Path) -> None:
        img = _draw(tmp_path, "one_hole.png", plate=(300, 250, 900, 700), holes=[(600, 475, 40)])
        geom = extract_cv_geometry(img, circle_accumulator=40.0)
        assert geom.outline is not None
        assert len(geom.holes) == 1
        # A hole at the plate's centre is (0.5, 0.5) in part space regardless of
        # where the plate sits on the page — this is the property that makes the
        # coordinates usable without a pixel scale.
        assert geom.holes[0].u == pytest.approx(0.5, abs=0.06)
        assert geom.holes[0].v == pytest.approx(0.5, abs=0.06)


class TestScaleResolution:
    """The TRUST boundary: CV supplies shape, never a millimetre."""

    def _outline(self) -> PartOutline:
        return PartOutline(
            points=[(0, 0), (1, 0), (1, 1), (0, 1)],
            bbox=(0.0, 0.0, 1.0, 1.0),
            area_frac=0.3,
            is_rectangular=True,
            corner_count=4,
            px_bbox=(0.0, 0.0, 600.0, 450.0),
        )

    def test_no_reference_yields_no_scale(self) -> None:
        assert resolve_scale(self._outline()) is None, (
            "without an mm reference the lane must refuse to produce a size"
        )

    def test_width_reference_derives_height_from_measured_aspect(self) -> None:
        scale = resolve_scale(self._outline(), width_mm=200.0)
        assert scale is not None
        w, h = scale
        assert w == pytest.approx(200.0)
        assert h == pytest.approx(150.0, rel=0.01)   # 200 * 450/600

    def test_both_references_are_used_verbatim(self) -> None:
        scale = resolve_scale(self._outline(), width_mm=200.0, height_mm=140.0)
        assert scale == (200.0, 140.0)


class TestIRConstruction:
    def _geom(self, holes: int = 0) -> CVGeometry:
        return CVGeometry(
            available=True,
            outline=PartOutline(
                points=[(0, 0), (1, 0), (1, 1), (0, 1)],
                bbox=(0.0, 0.0, 1.0, 1.0),
                area_frac=0.3,
                is_rectangular=True,
                corner_count=4,
                px_bbox=(0.0, 0.0, 600.0, 450.0),
            ),
            holes=[HoleInPart(u=0.25 + 0.5 * i, v=0.5, radius_frac=0.05) for i in range(holes)],
        )

    def test_without_a_dimension_it_clarifies_rather_than_guessing(self) -> None:
        ir = build_cv_ir(self._geom(holes=2))
        assert ir is not None
        assert ir["entities"] == [], "no entity may be emitted without a real size"
        codes = [c["code"] for c in ir["clarify"]]
        assert "dimension_reference_required" in codes
        assert ir["metadata"]["cv_scale_resolved"] is False

    def test_with_a_width_it_builds_a_plate(self) -> None:
        ir = build_cv_ir(self._geom(), width_mm=200.0, thickness_mm=3.0)
        assert ir is not None
        assert len(ir["entities"]) == 1
        entity = ir["entities"][0]
        assert entity["kind"] == "rect"
        assert entity["width"] == pytest.approx(200.0)
        assert entity["height"] == pytest.approx(150.0, rel=0.01)
        assert ir["ops"][0] == {"kind": "extrude", "profile": "plate", "height": 3.0}

    def test_holes_without_a_diameter_clarify_instead_of_inventing_one(self) -> None:
        ir = build_cv_ir(self._geom(holes=2), width_mm=200.0, thickness_mm=3.0)
        assert ir is not None
        assert ir["features"] == [], "a diameter must never be fabricated"
        assert "hole_diameter_required" in [c["code"] for c in ir["clarify"]]

    def test_holes_with_an_ocr_diameter_are_placed(self) -> None:
        ir = build_cv_ir(
            self._geom(holes=2), width_mm=200.0, thickness_mm=3.0, hole_diameter_mm=8.0
        )
        assert ir is not None
        assert len(ir["features"]) == 2
        for feature in ir["features"]:
            assert feature["kind"] == "hole"
            assert feature["diameter"] == 8.0
            cx, cy = feature["center"]
            assert 0.0 < cx < 200.0 and 0.0 < cy < 150.0

    def test_missing_thickness_clarifies(self) -> None:
        ir = build_cv_ir(self._geom(), width_mm=200.0)
        assert ir is not None
        assert "thickness_required" in [c["code"] for c in ir["clarify"]]
        assert ir["ops"] == []

    def test_no_outline_returns_none_so_callers_keep_existing_behaviour(self) -> None:
        assert build_cv_ir(CVGeometry(available=True, outline=None)) is None
        assert build_cv_ir(CVGeometry(available=False)) is None

    def test_ir_is_uncorroborated_by_default(self) -> None:
        """The guard that stops a proposal lane creating false-ready parts."""
        ir = build_cv_ir(self._geom(), width_mm=200.0, thickness_mm=3.0)
        assert ir is not None
        assert ir["metadata"]["geometry_corroborated"] is False
        assert ir["metadata"]["geometry_source"] == "cv"


class TestCorroboration:
    def _geom(self, holes: int, px_bbox: tuple[float, float, float, float]) -> CVGeometry:
        return CVGeometry(
            available=True,
            outline=PartOutline(
                points=[(0, 0), (1, 0), (1, 1), (0, 1)],
                bbox=(0.0, 0.0, 1.0, 1.0),
                area_frac=0.3,
                is_rectangular=True,
                corner_count=4,
                px_bbox=px_bbox,
            ),
            holes=[HoleInPart(u=0.5, v=0.5, radius_frac=0.05) for _ in range(holes)],
        )

    def test_matching_hole_count_corroborates(self) -> None:
        geom = self._geom(4, (0, 0, 600, 450))
        assert corroborates(geom, ocr_hole_count=4, aspect_mm=None) is True

    def test_conflicting_hole_count_is_disqualifying(self) -> None:
        geom = self._geom(4, (0, 0, 600, 450))
        assert corroborates(geom, ocr_hole_count=6, aspect_mm=None) is False

    def test_matching_aspect_corroborates(self) -> None:
        geom = self._geom(0, (0, 0, 600, 450))       # measured aspect 1.333
        assert corroborates(geom, ocr_hole_count=None, aspect_mm=1.33) is True

    def test_conflicting_aspect_is_disqualifying(self) -> None:
        geom = self._geom(0, (0, 0, 600, 450))       # 1.333 vs claimed 2.5
        assert corroborates(geom, ocr_hole_count=None, aspect_mm=2.5) is False

    def test_no_evidence_means_no_corroboration(self) -> None:
        geom = self._geom(0, (0, 0, 600, 450))
        assert corroborates(geom, ocr_hole_count=None, aspect_mm=None) is False


class TestEndToEnd:
    def test_scanned_drawing_with_no_text_still_yields_shape(self, tmp_path: Path) -> None:
        """The whole point: a page whose text is unreadable is no longer a dead end.

        Before this lane, empty OCR meant zero entities in 28 of 28 real samples.
        """
        img = _draw(
            tmp_path,
            "no_text.png",
            plate=(300, 250, 900, 700),
            holes=[(450, 400, 28), (750, 400, 28)],
        )
        geom = extract_cv_geometry(img, circle_accumulator=40.0)
        assert geom.has_geometry, "shape must be recoverable without any OCR text"
        assert len(geom.holes) == 2

        # With no numbers at all → an actionable clarify, never a fabricated part.
        ir_no_dims = build_cv_ir(geom)
        assert ir_no_dims is not None
        assert "dimension_reference_required" in [c["code"] for c in ir_no_dims["clarify"]]

        # Supply one OCR number → a real plate with correctly-placed holes.
        ir = build_cv_ir(geom, width_mm=600.0, thickness_mm=3.0, hole_diameter_mm=10.0)
        assert ir is not None
        assert len(ir["entities"]) == 1
        assert len(ir["features"]) == 2
