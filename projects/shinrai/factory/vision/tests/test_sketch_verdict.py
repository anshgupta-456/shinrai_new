"""sketch_verdict — printed geometry sits on two axes; a hand fills the band around them.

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

from engineering_parser import sketch_verdict as sv  # noqa: E402


def _blank(w=1600, h=1200):
    return np.full((h, w), 255, dtype=np.uint8)


def _plotted(page, *, skew_deg=0.0):
    """A drawing laid out on exactly two axes, as a plotter makes it."""
    rng = np.random.default_rng(7)
    for _ in range(40):
        x0 = int(rng.integers(100, 1200))
        y0 = int(rng.integers(100, 900))
        ln = int(rng.integers(150, 400))
        if rng.integers(0, 2):
            cv2.line(page, (x0, y0), (x0 + ln, y0), 0, 2)
        else:
            cv2.line(page, (x0, y0), (x0, y0 + ln), 0, 2)
    if skew_deg:
        m = cv2.getRotationMatrix2D((page.shape[1] / 2, page.shape[0] / 2), skew_deg, 1.0)
        page = cv2.warpAffine(page, m, (page.shape[1], page.shape[0]), borderValue=255)
    return page


def _by_hand(page):
    """The same drawing ruled by hand: each line lands a degree or three off axis."""
    rng = np.random.default_rng(7)
    for _ in range(40):
        x0 = int(rng.integers(100, 1200))
        y0 = int(rng.integers(100, 900))
        ln = int(rng.integers(150, 400))
        wobble = float(rng.uniform(1.5, 4.0)) * (1 if rng.integers(0, 2) else -1)
        rad = np.radians(wobble)
        if rng.integers(0, 2):
            cv2.line(page, (x0, y0), (x0 + ln, y0 + int(ln * np.tan(rad))), 0, 2)
        else:
            cv2.line(page, (x0, y0), (x0 + int(ln * np.tan(rad)), y0 + ln), 0, 2)
    return page


def _write(tmp_path: Path, page, name: str) -> Path:
    out = tmp_path / name
    cv2.imwrite(str(out), page)
    return out


def test_plotted_geometry_reads_as_printed(tmp_path):
    v = sv.page_verdict(_write(tmp_path, _plotted(_blank()), "p.png"), dpi=200)
    assert v.verdict == "printed", v.as_record()
    assert v.spread <= sv.PRINTED_MAX
    assert v.scale_is_meaningful


def test_hand_ruled_geometry_reads_as_sketch(tmp_path):
    v = sv.page_verdict(_write(tmp_path, _by_hand(_blank()), "h.png"), dpi=200)
    assert v.verdict == "sketch", v.as_record()
    assert v.spread >= sv.SKETCH_MIN
    assert v.is_sketch
    # A sketch is not to scale, so a recovered mm/px must not be trusted from it.
    assert not v.scale_is_meaningful


def test_a_skewed_scan_of_a_printed_page_is_still_printed(tmp_path):
    """Page skew moves the axis; it must not move the verdict. That is why the spread is
    measured around the DOMINANT angle rather than around zero."""
    v = sv.page_verdict(_write(tmp_path, _plotted(_blank(), skew_deg=2.5), "s.png"), dpi=200)
    assert v.verdict == "printed", v.as_record()
    assert v.dominant_deg > 0.5, "the skew should show up in the dominant axis, not the verdict"


def test_the_axis_run_statistic_does_not_separate_them(tmp_path):
    """The refuted statistic, pinned. A hand-ruled line IS axis-aligned over short runs,
    so counting long axis runs cannot tell these two pages apart — measured on the real
    corpus, and reproduced here so nobody reaches for it again."""

    def axis_run_frac(page, min_len):
        _t, ink = cv2.threshold(page, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        b = ink > 0
        total = int(b.sum())
        covered = 0
        for arr in (b, b.T):
            for row in arr:
                if not row.any():
                    continue
                idx = np.flatnonzero(np.diff(np.concatenate(([0], row.view(np.int8), [0]))))
                lens = idx[1::2] - idx[0::2]
                covered += int(lens[lens >= min_len].sum())
        return covered / (2.0 * max(total, 1))

    min_len = int(round(5.0 * 200 / 25.4))  # the 5 mm the prototype used
    printed = axis_run_frac(_plotted(_blank()), min_len)
    hand = axis_run_frac(_by_hand(_blank()), min_len)
    # Both score high: the statistic does not discriminate, which is the point.
    assert hand > 0.20 and printed > 0.20, (printed, hand)

    # while the statistic this module actually uses does separate them
    pv = sv.page_verdict(_write(tmp_path, _plotted(_blank()), "pp.png"), dpi=200)
    hv = sv.page_verdict(_write(tmp_path, _by_hand(_blank()), "hh.png"), dpi=200)
    assert hv.spread > pv.spread * 5


def test_a_page_with_no_geometry_abstains(tmp_path):
    v = sv.page_verdict(_write(tmp_path, _blank(), "empty.png"), dpi=200)
    assert v.verdict == "unknown"
    assert any(n.startswith("too_few_segments") for n in v.notes), v.notes
    assert not v.scale_is_meaningful


def test_missing_and_unreadable_pages_abstain(tmp_path):
    assert sv.page_verdict(None).verdict == "unknown"
    assert sv.page_verdict(tmp_path / "nope.png").notes == ["no_image"]
    bogus = tmp_path / "x.png"
    bogus.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    assert sv.page_verdict(bogus).verdict == "unknown"


def test_the_switch_is_registered_so_an_ab_run_can_move_it():
    from factory_kernel.switches import ALLOWED_SWITCHES

    assert "FACTORY_SKETCH_VERDICT" in ALLOWED_SWITCHES
    assert sv.sketch_verdict_enabled() is True


def test_the_record_is_json_shaped(tmp_path):
    rec = sv.page_verdict(_write(tmp_path, _plotted(_blank()), "r.png"), dpi=200).as_record()
    assert set(rec) == {
        "verdict", "spread", "within_1deg", "within_5deg", "segments", "dominant_deg", "notes",
    }
    import json

    json.dumps(rec)  # must survive the trace
