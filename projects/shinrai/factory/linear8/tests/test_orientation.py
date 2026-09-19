"""Stage 1b — the content-orientation gap `/Rotate` cannot close."""

from pathlib import Path

import numpy as np
import pytest

from linear8.orientation import ROTATIONS, content_rotation, paddle_reader, upright


def _page(mark_top_left: bool = True) -> np.ndarray:
    """A page with an unmistakable corner mark, so a turn is detectable."""
    page = np.full((60, 40), 255, dtype=np.uint8)
    page[2:10, 2:14] = 0
    return page


def _reader_favouring(degrees: int):
    """A stub engine that reads a lot only when the page is at `degrees`.

    It keys off the turned image's own content, not a call counter, so the test
    cannot pass by accident of ordering.
    """
    import cv2

    def read(png: bytes):
        image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        dark = int((image < 128).sum())
        corner = int((image[: image.shape[0] // 2, : image.shape[1] // 2] < 128).sum())
        # "readable" == the mark landed in the corner this stub calls upright
        wanted = {0: corner, 180: dark - corner}[degrees if degrees in (0, 180) else 0]
        return (("x" * max(wanted // 10, 0), 0.9),)

    return read


def test_an_upright_page_is_left_alone():
    page = _page()
    out = content_rotation(page, _reader_favouring(0))
    assert out["degrees"] == 0
    assert np.array_equal(upright(page, out["degrees"]), page)


def test_every_rotation_is_offered_to_the_reader():
    """Four frames, always -- the same uniformity §4.2 requires of its grid."""
    seen = []

    def read(png: bytes):
        seen.append(len(png))
        return (("abc", 0.5),)

    out = content_rotation(_page(), read)
    assert len(seen) == 4
    assert tuple(row["degrees"] for row in out["scores"]) == ROTATIONS


def test_upright_undoes_the_measured_turn():
    """The whole point: the angle must map back to the original frame."""
    page = _page()
    for degrees in ROTATIONS:
        quarters = ROTATIONS.index(degrees)
        turned = np.rot90(page, k=quarters)
        assert np.array_equal(upright(turned, degrees), page), degrees


def test_a_reader_that_fails_leaves_the_page_in_its_rendered_frame():
    """A page nothing can read must not be turned on noise. §7A.4: a failure is
    recorded as an absence, never as a confident answer."""

    def broken(png: bytes):
        raise ConnectionError("ocr down")

    out = content_rotation(_page(), broken)
    assert out["degrees"] == 0
    assert out["score"] == 0.0
    assert out["margin"] == 0.0


def test_the_margin_says_how_close_it_was():
    def decisive(png: bytes):
        import cv2

        image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
        top_left = int((image[: image.shape[0] // 2, : image.shape[1] // 2] < 128).sum())
        return (("x" * top_left, 1.0),)

    out = content_rotation(_page(), decisive)
    assert 0.0 <= out["margin"] <= 1.0
    assert out["margin"] > 0.5, "an unambiguous page reports a wide margin"


def test_a_tie_is_reported_as_a_zero_margin():
    """Every frame equally readable -> no evidence -> margin 0, and the
    rendered frame wins because it is first."""
    out = content_rotation(_page(), lambda png: (("same", 0.5),))
    assert out["margin"] == 0.0
    assert out["degrees"] == 0


def test_the_reader_holds_no_url_of_its_own():
    """`paddle_reader` is injected, so this module never hard-codes a host and
    the detector is testable without a plane."""
    posted = {}

    def post(url, fields, png):
        posted["url"], posted["fields"] = url, fields
        return {"results": [{"text": "660", "confidence": 0.9}]}

    reader = paddle_reader("http://ocr.test", post=post)
    assert reader(b"png") == (("660", 0.9),)
    assert posted["url"].endswith("/ocr")
    assert posted["fields"]["orientations"] == "0", (
        "the server's own sweep folds the passes and returns no verdict, so "
        "asking it to sweep would hide the fact being measured"
    )
