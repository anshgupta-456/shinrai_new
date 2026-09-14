"""A corner radius is a manufacturing intent applied symmetrically, or it is not one.

MEASURED 2026-09-13 on 590-260625-9253-MH, whose top two corners are drawn round and
whose sheet states no `R` anywhere -- so `corner_radius_mm`, which reads a STATED
radius, has nothing to find and the plate shipped square with four sharp corners.

The radius is in the ink, and it is read off the part's INTERIOR: a sheet runs its
extension and dimension lines along the outline itself (MH's `50.0` and `40.0` sit on
the plate's own edges), so walking the edges measures the dimension, while nothing
outside the part touches its interior. A fillet cuts that interior back from the bbox
corner by exactly r(sqrt(2)-1).

Everything else that cuts a corner looks like a radius to that measurement, which is
why the symmetric-group rule is the real content here. Swept across the corpus, as a
percentage of the part's height -- every threshold but the final sanity cap is relative,
so the decision does not depend on the part's stated size:

  590-MH      10.7 10.7  --   --   top pair       -> R4.84 on a 50 mm plate, against
                                    4.98 from an independent 600 dpi fit of the arc
  4117-NGN     2.6  2.6  2.6  2.6  all four       -> rounded (the drawing draws them)
  074-NAM      --   --   --   +    one corner     -> refused
  sketch6536   a    b    b    a    DIAGONAL pairs -> refused: a rotated scan, whose
                                    corner cut is a straight line; square on the page
  7098-TN      +    --   --   --   one huge value -> refused: the plate's diagonal
  KS-225       no two agree                       -> refused

Two true positives, four true negatives, each checked against the drawing itself.
"""
from __future__ import annotations

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from pathlib import Path  # noqa: E402

from engineering_parser.geometry_cv import (  # noqa: E402
    PartOutline,
    measure_corner_radii,
)

PX = 8.0
W_MM, H_MM = 60.0, 90.0
X0, Y0 = 90, 90


def _outline() -> PartOutline:
    return PartOutline(points=[], bbox=(0, 0, 1, 1), area_frac=0.3, is_rectangular=True,
                       corner_count=4,
                       px_bbox=(float(X0), float(Y0), X0 + W_MM * PX, Y0 + H_MM * PX))


def _page(tmp: Path, radii_mm, *, rotate: float = 0.0, name: str = "p.png") -> Path:
    """A plate with the named corners rounded, drawn as a filled outline."""
    w = int(X0 * 2 + W_MM * PX)
    h = int(Y0 * 2 + H_MM * PX)
    img = np.full((h, w), 255, np.uint8)
    x0, y0 = X0, Y0
    x1, y1 = int(X0 + W_MM * PX), int(Y0 + H_MM * PX)
    tl, tr, br, bl = (int(radii_mm.get(k, 0) * PX)
                      for k in ("top_left", "top_right", "bottom_right", "bottom_left"))
    pts = []
    for (cx, cy, r, a0) in ((x0 + tl, y0 + tl, tl, 180), (x1 - tr, y0 + tr, tr, 270),
                            (x1 - br, y1 - br, br, 0), (x0 + bl, y1 - bl, bl, 90)):
        if r > 0:
            pts += [(int(cx + r * np.cos(np.radians(a0 + t))),
                     int(cy + r * np.sin(np.radians(a0 + t)))) for t in range(0, 91, 2)]
        else:
            corner = {180: (x0, y0), 270: (x1, y0), 0: (x1, y1), 90: (x0, y1)}[a0]
            pts.append(corner)
    cv2.polylines(img, [np.array(pts, np.int32)], True, 0, 2)
    if rotate:
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rotate, 1.0)
        img = cv2.warpAffine(img, m, (w, h), borderValue=255)
    out = tmp / name
    cv2.imwrite(str(out), img)
    return out


def _measure(page: Path):
    return measure_corner_radii(page, _outline(), part_mm=(W_MM, H_MM))


@pytest.mark.parametrize("drawn", [3.0, 6.0, 10.0])
def test_a_drawn_radius_reads_back_as_itself(tmp_path: Path, drawn: float) -> None:
    """The VALUE, not just the rule -- and the value is what got this wrong twice.

    One diagonal step of (1 px, 1 px) covers hypot(mmx, mmy) mm; dividing that by
    sqrt(2) made every radius 1.414x too small. Then anchoring the corner on the
    interior's global min let a stray sliver stretch the diagonal, and `r = d/(sqrt2-1)`
    multiplied the error by 2.41. Neither showed up in a rule the corners merely had to
    AGREE on. A 5% band around a known radius catches both.
    """
    got = _measure(_page(tmp_path, dict.fromkeys(
        ("top_left", "top_right", "bottom_right", "bottom_left"), drawn),
        name=f"r{drawn}.png"))
    assert got is not None and len(got) == 4, got
    tol = max(0.35, drawn * 0.05)
    assert all(abs(v - drawn) <= tol for v in got.values()), (drawn, got)


def test_one_rounded_edge_is_read(tmp_path: Path) -> None:
    """MH's case: the top two rounded, the bottom two square."""
    got = _measure(_page(tmp_path, {"top_left": 6.0, "top_right": 6.0}))
    assert got is not None
    assert set(got) == {"top_left", "top_right"}, got


def test_a_square_plate_has_no_radii(tmp_path: Path) -> None:
    assert _measure(_page(tmp_path, {})) is None


def test_one_odd_corner_is_refused(tmp_path: Path) -> None:
    """074-NAM: three square corners and one cut by a leader. Not an intent."""
    assert _measure(_page(tmp_path, {"top_left": 6.0})) is None


def test_diagonal_agreement_is_a_rotated_scan_not_a_radius(tmp_path: Path) -> None:
    """sketch6536: its corners are square on the page, and a rotation cuts them with a
    STRAIGHT line, equally on the diagonal. Accepting that invents four fillets."""
    assert _measure(_page(tmp_path, {}, rotate=2.0, name="rot.png")) is None


def test_two_corners_that_disagree_are_refused(tmp_path: Path) -> None:
    """KS-225: four different values is noise, not a radius."""
    assert _measure(_page(tmp_path, {"top_left": 3.0, "top_right": 9.0})) is None


def test_a_radius_that_cannot_fit_is_not_a_radius(tmp_path: Path) -> None:
    from factory_kernel.paths import rounded_rect_path

    path = rounded_rect_path(20.0, 20.0, {"top_left": 40.0, "top_right": 40.0})
    assert len(path["segments"]) == 4, "capped away, so a plain rectangle"


def test_a_sliver_of_stray_interior_does_not_stretch_the_radius(
    tmp_path: Path,
) -> None:
    """590-MH's real failure: the corner was anchored on the interior's global min.

    A sheet draws its dimension lines along the part's own edge, and an outline with a
    hairline break lets the flood into the pocket between the two. A few pixels of stray
    interior then moved the corner, and `r = d / (sqrt(2) - 1)` multiplied that by 2.41:
    an arc an independent 600 dpi circle fit puts at 4.98 mm read 5.66.

    Here a sealed pocket rests on the top edge with a break into it, which lifts the
    interior's topmost pixel 10 px above the plate. The answer must not move, and what
    keeps it still is that the radius comes from FITTING the arc's own ~100 boundary
    points rather than from amplifying the single diagonal that the corner anchors.
    """
    radii = dict.fromkeys(
        ("top_left", "top_right", "bottom_right", "bottom_left"), 6.0)
    clean = _measure(_page(tmp_path, radii, name="clean.png"))
    assert clean is not None and len(clean) == 4, clean

    img = cv2.imread(str(_page(tmp_path, radii, name="src.png")), cv2.IMREAD_GRAYSCALE)
    px0, px1, py = X0 + 200, X0 + 260, Y0 - 10
    cv2.line(img, (px0, py), (px1, py), 0, 2)          # the pocket, sealed on three
    cv2.line(img, (px0, py), (px0, Y0), 0, 2)          # sides by its own ink and on
    cv2.line(img, (px1, py), (px1, Y0), 0, 2)          # the fourth by the plate
    img[Y0 - 1:Y0 + 3, px0 + 20:px0 + 30] = 255        # the break into it
    leaked = tmp_path / "sliver.png"
    cv2.imwrite(str(leaked), img)

    got = _measure(leaked)
    assert got is not None and len(got) == 4, got
    assert all(abs(got[k] - clean[k]) <= 0.05 for k in clean), (clean, got)
    assert all(abs(v - 6.0) <= 0.35 for v in got.values()), got


def test_a_rounded_diagonal_pair_is_still_refused(tmp_path: Path) -> None:
    """The rotated-scan guard, on corners that really are round.

    The refusal must come from the PAIRING, not from the corners happening to read as
    square: two opposite corners rounded is not a manufacturing intent applied to a
    part, and accepting it is how a tilted scan becomes four invented fillets.
    """
    page = _page(tmp_path, {"top_left": 6.0, "bottom_right": 6.0}, name="diag.png")
    assert _measure(page) is None


def test_a_chamfer_is_not_a_fillet(tmp_path: Path) -> None:
    """A 45-degree cut cuts the corner back exactly as a radius does.

    Only the shape tells them apart, so the arc fit's residual is what has to refuse
    this -- a straight line through four points on a circle fits nothing.
    """
    w = int(X0 * 2 + W_MM * PX)
    h = int(Y0 * 2 + H_MM * PX)
    img = np.full((h, w), 255, np.uint8)
    x1, y1 = int(X0 + W_MM * PX), int(Y0 + H_MM * PX)
    c = int(6.0 * PX)
    pts = [(X0 + c, Y0), (x1 - c, Y0), (x1, Y0 + c), (x1, y1 - c),
           (x1 - c, y1), (X0 + c, y1), (X0, y1 - c), (X0, Y0 + c)]
    cv2.polylines(img, [np.array(pts, np.int32)], True, 0, 2)
    page = tmp_path / "chamfer.png"
    cv2.imwrite(str(page), img)

    assert _measure(page) is None
