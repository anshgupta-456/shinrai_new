"""Linear-8 Stage 1b — CONTENT orientation, for the page whose `/Rotate` lies.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Spec of record: DRAWING-PIPELINE-SPEC-2026-09-16.md §4.1 "canonical upright".

`page.render()` honours `/Rotate`, so a page that DECLARES 90/180/270 comes out
upright — 98 of this corpus's 160 pages are corrected that way. What that cannot
fix is a page whose `/Rotate` is 0 and whose **content** was fed into the fax
upside down or sideways. The dataset report names one outright: `F061_p01`,
"Page scanned 180 degrees upside down." Stage 2 covers it for READING with its
0/90/180/270 sweep; the geometry lane has no equivalent, and geometry is not
orientation-aware — `dimension_binding`'s "band above/below the outline" and
§6.9's "a top view shares X" are both simply wrong on a sideways sheet.

WHAT WAS TRIED FIRST, AND WHY IT IS NOT HERE. The obvious design is an ink
statistic: an upright sheet stacks ink into ROWS (text baselines, horizontal
dimension lines, a title block of horizontal rules), so row-profile variance
picks the axis; and JIS puts the title block bottom-right, so the bottom-right
minus top-left ink imbalance breaks 0 from 180. It was built and **measured
against all 160 rendered pages, every one of which is already upright** — so the
correct answer was known to be 0 for essentially all of them:

    axis + polarity : 68 of 160 pages called NOT upright   (42% wrong)
    axis alone      : 27 of 160                            (17% wrong)
    row/col ratio   : p10 = 0.86 — a tenth of KNOWN-upright pages score < 1

Three of the highest-margin "180°" pages were rendered and looked at: all three
were upright and perfectly readable. The reason is specific and worth keeping:
**this corpus is faxed cover sheets and order forms, which are top-heavy** — a
header block at the top and a blank lower half — so the title-block-bottom-right
assumption is inverted on exactly the pages that dominate the corpus. Flipping
the sign would simply move the errors onto the real JIS drawing sheets. Neither
key is a usable statistic here, and a rotation applied on one would have
corrupted every measured span on 17-42% of the corpus to fix one known page.

WHAT IS USED INSTEAD: WHICH ORIENTATION CAN ACTUALLY BE READ. The page is
offered to an OCR engine at each of the four rotations and the winner is the
`argmax` of confidence-weighted character yield. Measured on the two pages the
ink statistic got wrong:

    596-BIN   0deg 195 | 90deg 89 | 180deg 92 | 270deg 134   -> 0, by 45%
    6536-NGN  0deg  87 | 90deg 45 | 180deg 40 | 270deg  63   -> 0, by 38%

THIS DOES NOT CROSS THE TRUST BOUNDARY. The rule is that a model may propose and
may direct attention, but may never be the source of a number. Nothing here
takes a coordinate from the engine: the engine votes among **four discrete
frames** by how much of the page it can read, and the frame is then applied by
deterministic rotation. The number — the angle — comes from `argmax` over a
measurement, and every coordinate still comes from the rotation itself.

DETERMINISTIC. PaddleOCR is classical inference, so the same pixels return the
same characters and the same score every time. Re-running cannot change the
answer, which is the same property that lets §4.2 enumerate its grid instead of
looping.

NO THRESHOLD. One `argmax` over four scores, plus a `margin` recorded beside it
so a page decided by a hair is distinguishable from one decided by a mile.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

#: The four rotations, in degrees counter-clockwise from the rendered page.
ROTATIONS: tuple[int, ...] = (0, 90, 180, 270)

#: (text, confidence) pairs from one read.
Reading = tuple[tuple[str, float], ...]
#: Given PNG bytes, what an engine read. Injected, so this module holds no URL.
Reader = Callable[[bytes], Reading]


def content_rotation(gray: np.ndarray, read: Reader) -> dict:
    """How far the CONTENT is rotated, in degrees counter-clockwise to upright.

    `read` is offered the page four times and its yield decides. A reader that
    fails or finds nothing scores 0, so a page nothing can read stays at 0
    degrees — the rendered frame — rather than being turned on noise.
    """
    scores = tuple(_score(read, _png(_turn(gray, quarter))) for quarter in range(4))
    order = sorted(range(4), key=lambda index: scores[index], reverse=True)
    best, runner = order[0], order[1]
    return {
        "degrees": ROTATIONS[best],
        "score": scores[best],
        "margin": _margin(scores[best], scores[runner]),
        "scores": tuple(
            {"degrees": ROTATIONS[index], "score": scores[index]} for index in range(4)
        ),
    }


def upright(image: np.ndarray, degrees: int) -> np.ndarray:
    """The image turned so its content is upright. 0 returns the input."""
    return _turn(image, (4 - ROTATIONS.index(degrees)) % 4)


def paddle_reader(url: str, post=None) -> Reader:
    """A `Reader` backed by the OCR server, one fixed orientation per call.

    `orientations=0` deliberately: the server's own sweep folds the four passes
    and returns no verdict, so asking it to sweep would hide the very fact being
    measured.
    """
    def read(png: bytes) -> Reading:
        from linear8.dual_ocr import _http_post, _paddle_endpoint

        poster = post or _http_post
        body = poster(_paddle_endpoint(url), {"language": "auto", "orientations": "0"}, png)
        return tuple(
            (str(item.get("text", "")), float(item.get("confidence", 0.0)))
            for item in body.get("results") or ()
        )

    return read


def _score(read: Reader, png: bytes) -> float:
    """Confidence-weighted characters. A failed read is 0, never an exception.

    Weighting by confidence matters on this corpus: the JA engine transliterates
    Latin rather than reading it, so an upside-down page still returns SOME
    characters -- just fewer, and held less confidently.
    """
    try:
        return float(sum(conf * len(text) for text, conf in read(png)))
    except Exception:
        return 0.0


def _turn(image: np.ndarray, quarters: int) -> np.ndarray:
    """`quarters` x 90 degrees counter-clockwise, without a branch."""
    return np.rot90(image, k=quarters)


def _png(image: np.ndarray) -> bytes:
    """PNG bytes, encoded in memory -- never through a path (61% of this
    corpus carries Japanese characters that `cv2.imwrite` cannot write)."""
    import cv2

    return cv2.imencode(".png", image)[1].tobytes()


def _margin(best: float, runner: float) -> float:
    """How decisively the winner won, as a share of its own score."""
    return (best - runner) / max(best, 1e-9)
