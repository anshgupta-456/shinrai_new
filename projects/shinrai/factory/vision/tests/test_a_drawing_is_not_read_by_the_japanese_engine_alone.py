"""An engineering drawing is the worst possible page for a Japanese-only OCR engine.

PaddleOCR-japan does not READ Latin text, it TRANSLITERATES it into kana/kanji lookalikes
and still reports high confidence -- the OCR server's own code says so and gives the
examples: `"macro avg"` -> `"MaCrO コVB"`, `"0.608"` -> `"ō.608"`. Nothing downstream can
tell that from a reading, because a confident wrong number looks exactly like a confident
right one. MEASURED on 452-260702-100-KS-452 page 1, `5φ穴` came back `Ｓゃ穴`, and that
sheet ships thicknesses of 16 and 25 against a stated 3.2.

MEASURED AGAINST THE LIVE ENGINE 2026-09-15, same image, both modes:

    language=japan   0.608 | SPHC | 3.2ł | 308 | × | 170 | R5 | 2-13 | ł3.2 | 1:2
    language=auto    0.608 SPHC 3.2t | 308 x170 R5 | 2-13 | t3.2 1:2

**`t` becomes `ł`.** And `t3.2` is the GAUGE callout -- the most load-bearing number on a
sheet-metal drawing, because it becomes the extrude height. No thickness parser matches
`ł3.2`, so the harvester finds nothing and falls back to some other number on the sheet.
That is the likely mechanism behind `452-260702-100-KS-452` shipping thicknesses of 16 and
25 against a stated 3.2.

A drawing is almost entirely digits, Ø, R, t and material codes with a little Japanese
around the edges -- exactly the low-CJK page the server's `prefers_latin_engine` was
written to catch. The server has had the two-engine `auto` path all along, and BOTH of
this product's OCR lanes were still asking for `japan`:

  * the Factory DIRECT lane -- `FACTORY_DIRECT_OCR_LANGUAGE`, code default `japan`, and
    set by no deployment anywhere, so that default applied in all of them. A real gap.
  * the ingest sidecar -- `SHINRAI_OCR_LANGUAGE`, code default `ja`. The deployments had
    already settled this: `h200-ingest-bringup.sh`, `phase0-box/start_ocr_ingest.sh` and
    `shinrai-box-plane-up.sh` all export `auto`. `shinrai-laptop-plane-up.sh` was the one
    that did not -- which is the plane this session's whole corpus sweep ran on, so those
    measurements were taken with the JA-only engine on the always-path.

The sidecar serves Corporate and Education too, so its CODE default is deliberately left
alone; `auto` is a deployment choice and every deployment now makes it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("factory_kernel")

_OCR_SERVER = Path(__file__).resolve().parents[3] / "ingest" / "ocr-server"


def _formatting():
    """The server's own decision function, imported from its tree."""
    if not (_OCR_SERVER / "formatting.py").exists():
        pytest.skip("ocr-server tree not present")
    sys.path.insert(0, str(_OCR_SERVER))
    try:
        import formatting  # noqa: PLC0415
    finally:
        sys.path.pop(0)
    return formatting


def _items(*texts):
    return [{"text": t, "box": [[0, 0], [1, 0], [1, 1], [0, 1]]} for t in texts]


#: What an engineering drawing's text actually looks like.
DRAWING = _items("308", "170", "x 4", "SPHC 3.2t", "R5", "2-13", "t3.2", "1:2",
                 "KS-452", "25", "258", "25", "74", "80", "80", "74")
#: The same drawing with the Japanese notes these sheets carry.
DRAWING_WITH_NOTES = _items("308", "170", "穴は13φ", "SPHC 3.2t",
                            "曲げ", "R5", "t3.2")
#: Page 1 of a real customer RFQ -- a Japanese business letter, no geometry.
LETTER = _items("株式会社かねよし", "制作依頼",
                "担当者様", "お世話になっております",
                "技術設計", "神奈川県相模原市")


def test_a_drawing_page_asks_for_the_latin_engine() -> None:
    """The whole reason for the change: this is the page that gets transliterated."""
    f = _formatting()
    assert f.cjk_ratio(DRAWING) < f.LATIN_PAGE_CJK_MAX
    assert f.prefers_latin_engine(DRAWING) is True


def test_a_drawing_with_japanese_notes_still_asks() -> None:
    """`穴は13φ` and `曲げ` are the notes that matter most, and they are a small part of
    the page -- 0.148 against a 0.30 ceiling."""
    f = _formatting()
    assert f.prefers_latin_engine(DRAWING_WITH_NOTES) is True


def test_a_japanese_letter_is_left_to_the_japanese_engine() -> None:
    """THE guard against the change being a blunt instrument. Page 1 of a customer RFQ is
    often a covering letter, and re-reading that with the Latin engine would be the same
    mistake in reverse."""
    f = _formatting()
    assert f.prefers_latin_engine(LETTER) is False


def test_an_empty_read_asks_for_nothing() -> None:
    f = _formatting()
    assert f.prefers_latin_engine([]) is False
    assert f.prefers_latin_engine(_items("")) is False


def test_a_latin_read_that_does_not_cover_the_page_is_discarded() -> None:
    """Fail-soft in the server: a worse second read never replaces the first."""
    f = _formatting()
    _, used = f.pick_latin_result(_items("a" * 100), _items("x"))
    assert used is False


# ---------------------------------------------------------------- the configuration

def test_the_factory_lane_asks_for_auto() -> None:
    import factory_ocr

    assert factory_ocr.DIRECT_OCR_LANGUAGE == "auto", (
        "the drawing lane is back on the JA-only engine"
    )


def test_auto_is_a_default_not_a_requirement() -> None:
    """A deployment with no Latin model must still work: the server falls back to the
    primary engine, and the env var can pin the old behaviour."""
    import importlib
    import os

    os.environ["FACTORY_DIRECT_OCR_LANGUAGE"] = "japan"
    try:
        import factory_ocr

        importlib.reload(factory_ocr)
        assert factory_ocr.DIRECT_OCR_LANGUAGE == "japan"
    finally:
        del os.environ["FACTORY_DIRECT_OCR_LANGUAGE"]
        import factory_ocr as _f

        importlib.reload(_f)


def test_the_ingest_sidecar_is_told_too() -> None:
    """The sidecar is the ALWAYS path -- the direct lane only runs as a rescue. Setting
    one and not the other would leave every ordinary job on the JA-only engine."""
    plane = Path(__file__).resolve().parents[5] / "ops" / "shinrai-laptop-plane-up.sh"
    if not plane.exists():
        pytest.skip("plane bring-up not present")
    text = plane.read_text(encoding="utf-8")
    assert "SHINRAI_OCR_LANGUAGE=auto" in text, (
        "the ingest sidecar still asks for the Japanese-only engine"
    )
