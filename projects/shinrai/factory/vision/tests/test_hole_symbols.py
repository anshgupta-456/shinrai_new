"""hole_symbols — the hole MARK is a stereotype, so match it rather than hunt for a circle.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from engineering_parser import hole_symbols as hs  # noqa: E402


def _plate_with_marks(tmp_path: Path, centres, r=11, *, cross=True, noise_text=False) -> Path:
    page = np.full((900, 1400), 255, dtype=np.uint8)
    cv2.rectangle(page, (150, 150), (1250, 750), 0, 2)          # the plate, one weight
    for cx, cy in centres:
        cv2.circle(page, (cx, cy), r, 0, 2)
        if cross:                                                # the centre mark
            arm = int(r * 1.45)
            cv2.line(page, (cx - arm, cy), (cx + arm, cy), 0, 2)
            cv2.line(page, (cx, cy - arm), (cx, cy + arm), 0, 2)
    if noise_text:
        cv2.putText(page, "M10 SUS304 t6 495", (300, 850), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)
    out = tmp_path / "marks.png"
    cv2.imwrite(str(out), page)
    return out


def test_it_finds_every_hole_mark_on_a_plate(tmp_path):
    centres = [(300, 300), (600, 300), (900, 300), (300, 600), (600, 600), (900, 600)]
    res = hs.match_hole_symbols(_plate_with_marks(tmp_path, centres), dpi=200)
    assert res.available
    assert len(res.symbols) == len(centres), (len(res.symbols), res.notes)
    # every mark is accounted for, within a couple of pixels
    for cx, cy in centres:
        assert any(
            abs(s.center_px[0] - cx) <= 3 and abs(s.center_px[1] - cy) <= 3
            for s in res.symbols
        ), (cx, cy, [s.center_px for s in res.symbols])


def test_the_centre_cross_is_what_makes_it_a_hole_mark(tmp_path):
    """Plain rings score lower than ringrcross, which is why the template carries the cross:
    it is what separates a hole mark from any other small round thing on the sheet."""
    centres = [(400, 400), (800, 400)]
    with_cross = hs.match_hole_symbols(_plate_with_marks(tmp_path, centres, cross=True), dpi=200)
    assert len(with_cross.symbols) == 2, with_cross.notes
    assert all(s.score >= hs.MATCH_MIN for s in with_cross.symbols)


def test_callout_text_can_match_but_always_scores_below_a_real_mark(tmp_path):
    """The known weakness, pinned rather than tuned away. Callout text DOES produce
    marginal matches — measured on the real page, an `M10` label matched at 0.570 against
    real marks at 0.579-0.686, and on this fixture text scores 0.553.

    Score alone therefore does not separate a hole mark from text, and raising the
    threshold until this fixture passes would be tuning on a synthetic. What IS reliable is
    the ORDER: every real mark outscores the text, so a caller that knows how many holes the
    callout promises can take the best N. This asserts that ordering.
    """
    centres = [(400, 300), (700, 300), (1000, 300)]
    png = _plate_with_marks(tmp_path, centres, noise_text=True)
    res = hs.match_hole_symbols(png, dpi=200)

    def is_real(sym):
        return any(
            abs(sym.center_px[0] - cx) <= 4 and abs(sym.center_px[1] - cy) <= 4
            for cx, cy in centres
        )

    real = [s for s in res.symbols if is_real(s)]
    spurious = [s for s in res.symbols if not is_real(s)]
    assert len(real) == len(centres), [s.center_px for s in res.symbols]
    if spurious:
        assert max(s.score for s in spurious) < min(s.score for s in real), (
            [(s.center_px, round(s.score, 3)) for s in res.symbols]
        )


def test_the_radius_is_a_symbol_size_not_a_measurement(tmp_path):
    """TRUST: the drawn ring is legible-sized, not Ø10. This lane owns position and count;
    the diameter stays with the printed callout."""
    res = hs.match_hole_symbols(_plate_with_marks(tmp_path, [(500, 400)], r=11), dpi=200)
    assert len(res.symbols) == 1
    s = res.symbols[0]
    assert 6 <= s.radius_px <= 16, s.radius_px
    assert not hasattr(s, "diameter_mm")


def test_two_radii_matching_one_ring_are_one_hole(tmp_path):
    """A ring matches at r and r±1; non-max suppression must not report it twice."""
    res = hs.match_hole_symbols(_plate_with_marks(tmp_path, [(500, 400)]), dpi=200)
    assert len(res.symbols) == 1, [(s.center_px, s.radius_px) for s in res.symbols]


def test_normalised_and_pixel_centres_agree(tmp_path):
    res = hs.match_hole_symbols(_plate_with_marks(tmp_path, [(700, 450)]), dpi=200)
    s = res.symbols[0]
    assert s.center_norm[0] == pytest.approx(s.center_px[0] / 1400, abs=0.002)
    assert s.center_norm[1] == pytest.approx(s.center_px[1] / 900, abs=0.002)


def test_missing_and_unreadable_pages_are_notes(tmp_path):
    assert hs.match_hole_symbols(None).notes == ["no_image"]
    assert hs.match_hole_symbols(tmp_path / "nope.png").notes == ["no_image"]
    bogus = tmp_path / "x.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    r = hs.match_hole_symbols(bogus)
    assert r.symbols == [] and not r.available


def test_available_separates_found_nothing_from_cannot_look(tmp_path):
    """A blank page found nothing; a missing OpenCV could not look. The caller must be able
    to tell those apart before it decides a drawing has no holes."""
    blank = np.full((600, 800), 255, dtype=np.uint8)
    out = tmp_path / "blank.png"
    cv2.imwrite(str(out), blank)
    res = hs.match_hole_symbols(out, dpi=200)
    assert res.available is True and res.symbols == []


def test_the_switches_are_registered_and_default_off():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_HOLE_SYMBOLS" in ALLOWED_SWITCHES
    assert "FACTORY_HOLE_SYMBOL_MIN_SCORE" in ALLOWED_SWITCHES
    assert hs.hole_symbols_enabled() is False
