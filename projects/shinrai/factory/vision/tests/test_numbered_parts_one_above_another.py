"""Parts the sheet numbers, one above another: where the page is cut between them (`stacked_parts`, on by default).

MEASURED 2026-11-26 on normaldrawing_2: the model reads the circled numbers and their order, but put ⑤ in the white
between ④'s header line and ④'s drawing; the photo's own page edge ran down every row, so no row was white at all.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import stacked_parts as SP  # noqa: E402


def _page(tmp_path: Path, *, edges: bool = True) -> Path:
    """Page 2 of the sketch, drawn with the real page's gaps: ③ a plate (rows 160-1090), ④ a header line
    (~1202-1252) above a small square (1340-1500), ⑤ two lines of text (~1580-1690) -- and the photo's dark page edge
    down both sides. As on the real page (112 / 85 / 81 px), the white under ④'s header is a little wider than the
    white above ⑤, so the most white alone would cut ④'s header off on its own."""
    img = np.full((2339, 1654), 255, np.uint8)
    cv2.putText(img, "3 t3.2 x16", (120, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4)
    cv2.rectangle(img, (220, 300), (900, 1090), 0, 3)
    cv2.putText(img, "4 t3.2 x16", (120, 1245), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4)
    cv2.rectangle(img, (240, 1340), (420, 1500), 0, 3)
    cv2.putText(img, "5 pipe t1.6 x 16 x 16 x 760", (120, 1625), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4)
    cv2.putText(img, "note", (120, 1685), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4)
    if edges:
        img[:, :20] = 60
        img[:, -20:] = 60
    path = tmp_path / "page.png"
    cv2.imwrite(str(path), img)
    return path


def test_the_photo_s_page_edge_does_not_hide_the_white_between_parts(tmp_path) -> None:
    bands = SP.white_bands(SP._gray(_page(tmp_path)))
    assert any(y0 <= 1150 <= y1 for y0, y1 in bands) and any(y0 <= 1540 <= y1 for y0, y1 in bands)


def test_three_parts_are_cut_between_them_not_under_a_header(tmp_path) -> None:
    gray = SP._gray(_page(tmp_path))
    cuts = SP.cuts_between(gray, 3, SP.white_bands(gray))
    assert cuts is not None and 1090 < cuts[0] < 1202 and 1500 < cuts[1] < 1580


def test_a_page_that_cannot_hold_that_many_parts_is_not_cut(tmp_path) -> None:
    gray = SP._gray(_page(tmp_path))
    assert SP.cuts_between(gray, 6, SP.white_bands(gray)) is None


def test_the_numbers_are_taken_in_page_order() -> None:
    ans = {"parts": [{"number": 4, "down": 0.55}, {"number": 3, "down": 0.08}, {"number": 5, "down": 0.6},
                     {"number": 0, "down": 0.9}, {"number": 6, "down": 1.4}]}
    assert SP.part_numbers(ans) == [3, 4, 5]
    assert SP.part_numbers(None) == []


def _ask(answer):
    async def fake(png, prompt, schema, name, max_tokens, *, image_b64=None):
        return answer
    return fake


def test_numbered_parts_cut_the_page(tmp_path, monkeypatch) -> None:
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _ask({"parts": [{"number": 3, "down": 0.08}, {"number": 4, "down": 0.55},
                                                          {"number": 5, "down": 0.6}]}))
    bands, why = asyncio.run(SP.numbered_stacked_parts(_page(tmp_path)))
    assert len(bands) == 3 and bands[0][0] == 0.0 and bands[-1][1] == 1.0 and "[3, 4, 5]" in why


@pytest.mark.parametrize("answer", [{"parts": []}, {"parts": [{"number": 1, "down": 0.1}]},
                                    {"parts": [{"number": 1, "down": 0.1}, {"number": 1, "down": 0.6}]}, None])
def test_a_page_without_two_numbered_parts_is_not_cut(tmp_path, monkeypatch, answer) -> None:
    """KS-452 page 2 draws a bracket above a Z bar with no numbers: never split this way."""
    import bend_look as BL

    monkeypatch.setattr(BL, "_ask_json", _ask(answer))
    assert asyncio.run(SP.numbered_stacked_parts(_page(tmp_path)))[0] == []


def test_it_is_on_unless_switched_off(monkeypatch) -> None:
    """Measured 2026-11-27 on every corpus drawing, split on against split off (see `stacked_parts_enabled`)."""
    monkeypatch.delenv("FACTORY_STACKED_PARTS", raising=False)
    assert SP.stacked_parts_enabled() is True
    monkeypatch.setenv("FACTORY_STACKED_PARTS", "0")
    assert SP.stacked_parts_enabled() is False
