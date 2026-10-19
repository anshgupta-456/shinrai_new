"""Numbers whose commas the page-wide read lost are read again as a close-up, and replaced only by a reading with the same digits."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import PIL.Image
import pytest

_OCR_SERVER_DIR = Path(__file__).resolve().parents[1] / "ocr-server"
if str(_OCR_SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(_OCR_SERVER_DIR))

import numreread  # noqa: E402


def test_a_number_with_a_lost_comma_is_suspicious_and_well_formed_numbers_are_not() -> None:
    assert numreread.suspicious("43,4445,4748.65,66,67")
    for ok in ("1,284,000", "10.00", "3.2", "2026.10.17", "1569", "193194", "43,44,45,47,48", "0.294"):
        assert not numreread.suspicious(ok), ok


def test_the_closeup_reading_wins_only_with_the_same_digits_and_more_separators() -> None:
    original = "43,4445,4748.65,66,67"
    readings = [".43,44,45,47,48,65,66,67,BlockB1,", ".43,4445,474865,66,67BlockB1,", "43,44,45,47,48,65,66,67BlockB1"]
    assert numreread.best_candidate(original, readings) == "43,44,45,47,48,65,66,67"
    assert numreread.best_candidate(original, ["43,44,45,47,48,65,66,68"]) is None  # a digit differs: not the same number
    assert numreread.best_candidate(original, ["43,4445,4748.65,66,67"]) is None    # no gain
    assert numreread.best_candidate(original, []) is None


def test_the_crop_sits_on_the_number_inside_the_image() -> None:
    text = "Ltd.Plot No.43,4445,4748.65,66,67,Block"
    start = text.index("43,")
    box = numreread.crop_box([100.0, 50.0, 1100.0, 80.0], text, (start, start + 21), (1200, 400))
    assert 0 <= box[0] < box[2] <= 1200 and 0 <= box[1] < box[3] <= 400
    assert box[0] > 100 and box[2] < 1100, "a crop of the number, not the whole line"


def _server():
    spec = importlib.util.spec_from_file_location("ocr_server_numbers_under_test", _OCR_SERVER_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_the_server_replaces_a_number_after_a_closeup_and_leaves_good_numbers_alone(monkeypatch) -> None:
    mod = _server()
    seen: list[str] = []

    def fake_closeup(image, lang):
        seen.append(lang)
        return ".43,44,45,47,48,65,66,67,Block"

    monkeypatch.setattr(mod, "_close_up_text", fake_closeup)
    page = PIL.Image.new("RGB", (1200, 300), "white")
    items = [
        {"text": "Ltd.Plot No.43,4445,4748.65,66,67,Block", "bbox": [100, 50, 1100, 80], "confidence": 0.9},
        {"text": "Total 1,284,000 and 10.00%", "bbox": [100, 120, 900, 150], "confidence": 0.95},
    ]
    out = asyncio.run(mod._reread_numbers(items, page, "en"))
    assert out[0]["text"] == "Ltd.Plot No.43,44,45,47,48,65,66,67,Block"
    assert out[1] is items[1], "a well-formed number is never re-read"
    assert set(seen) == {"en"} and len(seen) == 2  # one close-up at 1x and one at 4x, for the one suspicious number


def test_the_number_of_rereads_per_page_is_capped(monkeypatch) -> None:
    mod = _server()
    calls: list[int] = []
    monkeypatch.setattr(mod, "_close_up_text", lambda image, lang: calls.append(1) or "")
    monkeypatch.setattr(mod, "NUMBER_REREAD_MAX", 2)
    page = PIL.Image.new("RGB", (1200, 600), "white")
    items = [{"text": "x 4445,4748.65 y", "bbox": [100, 20 + 40 * k, 1000, 50 + 40 * k], "confidence": 0.9} for k in range(6)]
    asyncio.run(mod._reread_numbers(items, page, "en"))
    assert len(calls) == 4  # 2 numbers x (1x and 4x)


def test_a_closeup_returned_as_two_boxes_is_joined_before_it_is_compared() -> None:
    original = "43,4445,47.48.65,66,67"
    assert numreread.best_candidate(original, ["43,44,45,47, 48,65,66,67"]) == "43,44,45,47,48,65,66,67"
    assert numreread.best_candidate("1,284,000", ["1,284, 000"]) is None  # same separators: nothing gained


def test_a_closeup_that_caught_a_letter_before_the_number_still_wins() -> None:
    # measured on the box: the crop of "Plot No.43,..." came back as "0.43,44,45,47,48,65,66,67," (the "o." of "No." read as "0.")
    assert numreread.best_candidate("43,4445,47.48.65,66,67", ["0.43,44,45,47,48,65,66,67,"]) == "43,44,45,47,48,65,66,67"


def test_dates_and_plain_decimals_are_not_reread() -> None:
    for ok in ("01.09.2023", "18.10.2023", "0.9995", "0.8150"):
        assert not numreread.suspicious(ok), ok
    assert numreread.suspicious("43,4445,47.48.65,66,67")
