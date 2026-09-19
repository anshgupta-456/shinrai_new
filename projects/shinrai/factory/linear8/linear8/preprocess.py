"""Linear-8 Stage 1b — the preprocessing variant cache.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Spec of record: DRAWING-PIPELINE-SPEC-2026-09-16.md §4.1 "1b — Preprocess variants".

ONE implementation, TWO consumers. Stage 2's treatment grid and Stage 3's geometry
producers both draw from here, which is the whole point of making it a component
rather than letting each lane roll its own greyscale.

COLOUR SURVIVES. `original` stays RGB and is never greyscaled in place. Measured on
this corpus (spec D7): 16% of pages carry highlighter and 8% carry red ink, and on an
RFQ highlighter is the customer pointing at what they want. Greyscale-first destroys
it. Every other variant derives FROM `original`; `original` is not a derivative.

LAZY AND CACHED. Every variant is "always available" and none is computed until it is
asked for. The cache is keyed by (page png path, variant name), so two consumers
asking for `gray` on the same page decode and convert once.

TOTAL FUNCTIONS. No `if` / `elif` / ternary / `while` / `break` / `continue`. Variant
dispatch is a map; an unknown name raises KeyError rather than returning a silent
default, because a typo'd variant name must not read as "nothing there".
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from linear8.restore import restored_esrgan, restored_swinir
from linear8.types import PageRaster

#: Every variant, in the order the spec lists them. `dewarped` and the two
#: learned restores are ADDITIONAL, never replacements. A projective correction
#: that fires on a flat scan would corrupt every span on the page, so nothing is
#: forced to consume it. Real-ESRGAN / SwinIR are the same rule (§6.1.1).
VARIANTS: tuple[str, ...] = (
    "original",
    "gray",
    "clahe",
    "denoised",
    "adaptive",
    "binary",
    "deskewed",
    "upscaled_3x",
    "dewarped",
    "restored_esrgan",
    "restored_swinir",
)

#: Saturation above this is ink someone added, not paper or toner. Used only to
#: REPORT that colour survived preprocessing -- the semantic reading of highlighter
#: and red pen is `annotations.py` (§6.1.1), not this module's business.
_SAT_MIN = 40
_BRIGHT_MIN = 150


@dataclass(frozen=True)
class Preprocessed:
    """Every variant of one page, computed on demand."""

    page: PageRaster

    def get(self, name: str) -> np.ndarray:
        """One named variant. KeyError on an unknown name -- never a silent default."""
        return _variant(str(self.page.image_path), name)

    def names(self) -> tuple[str, ...]:
        return VARIANTS

    def colour(self) -> tuple[int, int, int]:
        """(ink_px, highlighter_px, red_px) on the ORIGINAL, before any greyscale.

        This is the evidence that the colour-before-greyscale rule held. It is a
        count, not an interpretation.
        """
        return _colour_counts(str(self.page.image_path))

    def as_text(self) -> str:
        ink, highlight, red = self.colour()
        shapes = "  ".join(
            f"{name}={_shape_text(self.get(name))}" for name in VARIANTS
        )
        return (
            f"{self.page.page_id}  {self.page.width_px}x{self.page.height_px}px\n"
            f"  colour(before greyscale): ink={ink} highlighter={highlight} red={red}\n"
            f"  variants: {shapes}"
        )


def preprocess(page: PageRaster) -> Preprocessed:
    """A page's variant set. Nothing is computed until a variant is asked for."""
    return Preprocessed(page=page)


def _shape_text(array: np.ndarray) -> str:
    return "x".join(str(n) for n in array.shape[:2])


#: How many (page, variant) results stay resident. MEASURED on a real 3258x2385
#: fax page: the classical variants together are **147.6 MB**, of which
#: `upscaled_3x` alone is 69.9 MB. At the old maxsize of 512 a corpus run could
#: hold ~8 GB and OOM the box, so the cache is sized in PAGES -- enough to keep
#: the page being worked hot for both consumers, and no more.
CACHE_PAGES = 2
_CACHE_ENTRIES = CACHE_PAGES * len(VARIANTS)


@lru_cache(maxsize=_CACHE_ENTRIES)
def _variant(path: str, name: str) -> np.ndarray:
    """One variant, cached and READ-ONLY.

    The array is frozen before it is handed out. This cache has two consumers by
    design -- Stage 2's treatment grid and Stage 3's geometry -- and a numpy array
    is mutable, so an in-place threshold or draw by one of them would silently
    poison the other's view of the same page. Freezing makes that a loud
    ValueError at the moment of the write instead of wrong geometry later. A
    consumer that needs to mutate calls `.copy()` and owns the copy.
    """
    array = _BUILD[name](path)
    array.setflags(write=False)
    return array


def _original(path: str) -> np.ndarray:
    """The page as rendered, in RGB. The only variant that touches disk.

    READ THE BYTES, THEN DECODE. `cv2.imread` takes a path and hands it to the
    C++ runtime as a narrow (ANSI) string on Windows, so a path containing any
    non-ASCII character silently fails to open and returns None. **42 of this
    corpus's 69 drawings have Japanese customer names in their path** -- 有限会社
    秋山特殊鋼 and the like -- so imread could not read 61% of the dataset, and
    every preprocess variant, the whole 24-treatment ladder and all of Stage 3's
    geometry were unreachable for those pages. `np.fromfile` opens it with
    Python's own wide-character handling and `cv2.imdecode` does the decoding,
    which is the same work with no path in it.

    A missing or genuinely undecodable PNG still raises with the path in the
    message -- §7A.4: a failure is recorded, never swallowed, never anonymous.
    """
    return _decoded(_decode(_bytes_of(path)), path)


def _bytes_of(path: str) -> np.ndarray:
    """The file as a byte buffer; an empty one when it is not there at all."""
    try:
        return np.fromfile(path, dtype=np.uint8)
    except OSError:
        return np.empty(0, dtype=np.uint8)


def _decode(buf: np.ndarray):
    """imdecode ASSERTS on an empty buffer rather than returning None, so a
    missing file would die inside OpenCV instead of in `_unreadable`."""
    return _DECODE[buf.size > 0](buf)


def _decode_bytes(buf: np.ndarray):
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def _decode_nothing(buf: np.ndarray):
    return None


_DECODE = {True: _decode_bytes, False: _decode_nothing}


def _decoded(bgr, path: str) -> np.ndarray:
    return {
        False: lambda b: cv2.cvtColor(b, cv2.COLOR_BGR2RGB),
        True: lambda b: _unreadable(path),
    }[bgr is None](bgr)


def _unreadable(path: str) -> np.ndarray:
    raise OSError(f"page image is missing or undecodable: {path}")


def _gray(path: str) -> np.ndarray:
    return cv2.cvtColor(_variant(path, "original"), cv2.COLOR_RGB2GRAY)


def _clahe(path: str) -> np.ndarray:
    """Local contrast. A fax at 98 dpi vertically is exactly what this is for."""
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(
        _variant(path, "gray")
    )


def _denoised(path: str) -> np.ndarray:
    return cv2.fastNlMeansDenoising(_variant(path, "gray"), h=7)


def _adaptive(path: str) -> np.ndarray:
    return cv2.adaptiveThreshold(
        _variant(path, "gray"), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY, 35, 11,
    )


def _binary(path: str) -> np.ndarray:
    return cv2.threshold(
        _variant(path, "gray"), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )[1]


def _deskewed(path: str) -> np.ndarray:
    """Rotate by the ink's own dominant angle.

    The angle is normalised into [-45, 45) by arithmetic, not by a chain of
    comparisons: ((a + 45) % 90) - 45. minAreaRect's own convention changed between
    OpenCV majors, and that one expression is correct under both.
    """
    gray = _variant(path, "gray")
    points = cv2.findNonZero(255 - _variant(path, "binary"))
    angle = ((_rect_angle(points) + 45.0) % 90.0) - 45.0
    height, width = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), angle, 1.0)
    return cv2.warpAffine(
        gray, matrix, (width, height),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )


def _count(points) -> int:
    """len() of an OpenCV point set, 0 when it is None.

    `points or ()` is ambiguous on a numpy array -- numpy raises rather than
    guessing a truth value -- and the obvious repair is a ternary, which this tree
    does not allow. A two-key map on `is None` is both correct and branch-free.
    """
    return {True: lambda p: 0, False: lambda p: len(p)}[points is None](points)


def _rect_angle(points) -> float:
    """The ink's minimum-area-rectangle angle, or 0.0 on a page with no ink."""
    return {True: lambda p: float(cv2.minAreaRect(p)[2]), False: lambda p: 0.0}[
        _count(points) >= 5
    ](points)


def _upscaled_3x(path: str) -> np.ndarray:
    """x3 Lanczos. Spec §4.2: the callout was never small, the PAGE was big."""
    gray = _variant(path, "gray")
    return cv2.resize(gray, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_LANCZOS4)


def _restored_esrgan(path: str) -> np.ndarray:
    """Real-ESRGAN pixels, or the empty set when the model is not deployed."""
    return restored_esrgan(_variant(path, "original"))


def _restored_swinir(path: str) -> np.ndarray:
    """SwinIR pixels, or the empty set when the model is not deployed."""
    return restored_swinir(_variant(path, "original"))


def _dewarped(path: str) -> np.ndarray:
    """Perspective correction, ADDITIONAL and never a replacement.

    Deskew corrects rotation; it does not correct perspective. A page photographed
    at an angle carries a projective distortion that makes every measured span wrong
    by a position-DEPENDENT factor, so no single scale can undo it (spec §9.0.3).

    The quad is the PAPER, not the ink. An earlier draft used the ink mass and was
    wrong in a way worth recording: on an engineering drawing the outermost ink is
    the border frame, so warping it to the image edge stretches every sheet and
    corrupts every span on it -- the exact failure this variant exists to avoid.

    Paper is the bright class. On a scan the sheet fills the frame, the quad is the
    frame, the homography is the identity by construction, and this returns the
    input unchanged -- no special case is needed for the common page, which is why
    it is safe to run on all 160. On a photograph the sheet is a bright quad on a
    darker desk and the homography is real.
    """
    gray = _variant(path, "gray")
    height, width = gray.shape[:2]
    quad = _page_quad(gray, width, height)
    target = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(quad, target)
    return cv2.warpPerspective(
        gray, matrix, (width, height),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )


def _page_quad(gray: np.ndarray, width: int, height: int) -> np.ndarray:
    """The four corners of the PAPER, ordered TL, TR, BR, BL.

    Paper is the bright class after Otsu, closed to swallow the ink sitting on it --
    a drawing is dark marks ON the sheet, and without the close the sheet reads as a
    ring of holes instead of one region.
    """
    paper = cv2.morphologyEx(
        cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
        cv2.MORPH_CLOSE,
        np.ones((25, 25), np.uint8),
    )
    points = cv2.findNonZero(paper)
    frame = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]],
        dtype=np.float32,
    )
    return {True: lambda p, f: _order_quad(cv2.boxPoints(cv2.minAreaRect(p))),
            False: lambda p, f: f}[_count(points) >= 5](points, frame)


def _order_quad(box: np.ndarray) -> np.ndarray:
    """TL, TR, BR, BL by coordinate sums and differences -- no comparison chain."""
    pts = np.asarray(box, dtype=np.float32)
    total = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).ravel()
    return np.array(
        [pts[np.argmin(total)], pts[np.argmin(diff)],
         pts[np.argmax(total)], pts[np.argmax(diff)]],
        dtype=np.float32,
    )


@lru_cache(maxsize=512)
def _colour_counts(path: str) -> tuple[int, int, int]:
    """(ink, highlighter, red) pixel counts on the RGB original."""
    rgb = _variant(path, "original").astype(np.int16)
    high = rgb.max(axis=2)
    saturation = high - rgb.min(axis=2)
    ink = high < 250
    highlighter = (saturation > _SAT_MIN) & (high > _BRIGHT_MIN)
    red = (rgb[:, :, 0] - np.maximum(rgb[:, :, 1], rgb[:, :, 2]) > _SAT_MIN) & ink
    return int(ink.sum()), int(highlighter.sum()), int(red.sum())


_BUILD = {
    "original": _original,
    "gray": _gray,
    "clahe": _clahe,
    "denoised": _denoised,
    "adaptive": _adaptive,
    "binary": _binary,
    "deskewed": _deskewed,
    "upscaled_3x": _upscaled_3x,
    "dewarped": _dewarped,
    "restored_esrgan": _restored_esrgan,
    "restored_swinir": _restored_swinir,
}
