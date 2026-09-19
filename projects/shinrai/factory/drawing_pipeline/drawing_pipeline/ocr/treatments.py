"""§4.2 2c — each rung is pixels, drawn from the Stage 1 variant cache.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Page-level treatments ARE preprocess variants. Region-level treatments crop
from those variants (ink-snapped, never bisecting a glyph), upscale, then apply
the extra. An undeployed restore is the empty set — never swapped for gray.

This module is not imported by `ocr/__init__.py`. OpenCV stays off the 0c path.
"""

from __future__ import annotations

from drawing_pipeline.ocr.coords import round_trip, round_trip_rotated
from drawing_pipeline.ocr.region_refiner import (
    TREATMENTS,
    contact_sheet,
    snap_to_clusters,
)

PAGE_SOURCE = {
    "t1_original": "original",
    "t2_clahe": "clahe",
    "t3_denoised": "denoised",
    "t4_deskewed": "deskewed",
    "t5_otsu": "binary",
    "t6_sauvola": "adaptive",
    "t7_esrgan": "restored_esrgan",
    "t8_swinir": "restored_swinir",
}

#: (preprocess variant, scale, pad fraction, extra)
REGION = {
    "t9_tight_native": ("original", 1.0, 0.0, "identity"),
    "t10_padded_native": ("original", 1.0, 0.25, "identity"),
    "t11_tight_x2": ("original", 2.0, 0.0, "identity"),
    "t12_tight_x4": ("original", 4.0, 0.0, "identity"),
    "t13_tight_x3": ("original", 3.0, 0.0, "identity"),
    "t14_tight_x3_clahe": ("original", 3.0, 0.0, "clahe"),
    "t15_tight_x3_otsu": ("original", 3.0, 0.0, "otsu"),
    "t16_tight_x3_sauvola": ("original", 3.0, 0.0, "sauvola"),
    "t17_morph_close": ("original", 3.0, 0.0, "morph_close"),
    "t18_tight_x3_deskew": ("deskewed", 3.0, 0.0, "identity"),
    "t19_rot_m2": ("original", 3.0, 0.0, "rot_m2"),
    "t20_rot_p2": ("original", 3.0, 0.0, "rot_p2"),
    "t21_tight_x3_esrgan": ("restored_esrgan", 3.0, 0.0, "identity"),
    "t22_tight_x3_swinir": ("restored_swinir", 3.0, 0.0, "identity"),
    "t23_padded_x3": ("original", 3.0, 0.25, "identity"),
    "t24_inverted": ("original", 1.0, 0.0, "invert"),
}


def apply(name: str, *, variants, box=None, clusters=()):
    return APPLY[name](variants, box, clusters)


def _page_rung(name, variants, box, clusters):
    return variants.get(PAGE_SOURCE[name])


def _region_rung(name, variants, box, clusters):
    source, scale, pad, extra = REGION[name]
    snapped = snap_to_clusters(box, clusters)
    origin = (float(snapped[0]), float(snapped[1]))
    round_trip(snapped, origin=origin, upscale=scale)
    _SPIN[extra](snapped, origin, scale)
    return EXTRA[extra](
        _scale(_crop(variants.get(source), snapped, pad), scale)
    )


def _bind(name: str):
    def run(variants, box=None, clusters=()):
        return _KIND[name](name, variants, box, clusters)

    return run


_KIND = {**{n: _page_rung for n in PAGE_SOURCE}, **{n: _region_rung for n in REGION}}
APPLY = {name: _bind(name) for name in TREATMENTS}


def _crop(base, box, pad: float):
    """A window into `base`, or an empty array when there is nothing to take.

    SECOND GUARD, DELIBERATELY. `regions._is_a_box` already drops a malformed
    engine rectangle, so a negative-extent box should never arrive -- but an
    empty crop reaching OpenCV is not a wrong answer, it is a HANG: a corpus
    pass spent nine hours at 99.6% CPU inside one
    `cv2.createCLAHE().apply()` on a zero-row array, both GPUs idle, and
    delivered 2 of 160 pages. A failure that cheap to prevent and that expensive
    to suffer is worth checking twice, at the boundary where the image is made.
    """
    return _CROP[base.size == 0 or not _has_extent(box)](base, box, pad)


def _has_extent(box) -> bool:
    x0, y0, x1, y1 = (float(v) for v in box)
    return x1 > x0 and y1 > y0


def _empty_crop(base, box, pad: float):
    import numpy as np

    return np.zeros((0, 0), dtype=base.dtype)


def _window(base, box, pad: float):
    height, width = base.shape[:2]
    x0, y0, x1, y1 = (float(v) for v in box)
    pad_x = (x1 - x0) * pad
    pad_y = (y1 - y0) * pad
    xa = int(round(max(0.0, x0 - pad_x)))
    ya = int(round(max(0.0, y0 - pad_y)))
    xb = int(round(min(float(width), x1 + pad_x)))
    yb = int(round(min(float(height), y1 + pad_y)))
    return _gray(base)[ya : max(yb, ya), xa : max(xb, xa)]


_CROP = {True: _empty_crop, False: _window}


def _scale(image, scale: float):
    """Upscale, but never past what the detector can consume.

    A rung's x3 exists to make SMALL text readable. A crop that is already large
    gains nothing -- the server resizes anything longer than
    `det_limit_side_len` back down before reading it, so the extra pixels are
    built, composited, transmitted and then thrown away.

    Measured on 029-SK page 1 without this clamp: median crop 102x45, but the
    largest reached 3048x4776. Those giants each needed their OWN contact sheet,
    so 101 regions became 25 sheets on one rung, 307 sheets across the grid, and
    614 calls for a page that should cost 96. Clamping is what keeps the sheet
    count near the region count.
    """
    return _RESIZE[scale != 1.0 and image.size > 0](image, _usable(image, scale))


def _usable(image, scale: float) -> float:
    """The requested scale, reduced so the long side lands within the limit."""
    from drawing_pipeline.ocr.region_refiner import MAX_SIDE

    longest = max(image.shape[0], image.shape[1], 1)
    return max(min(scale, MAX_SIDE / longest), 1.0)


def _same(image, scale: float):
    return image


def _lanczos(image, scale: float):
    import cv2

    return cv2.resize(
        image, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4
    )


_RESIZE = {True: _lanczos, False: _same}


def _gray(image):
    import cv2

    return _GRAY[image.ndim](image, cv2)


def _already_gray(image, cv2):
    return image


def _rgb_to_gray(image, cv2):
    return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)


_GRAY = {2: _already_gray, 3: _rgb_to_gray}


def _identity(image):
    return _gray(image)


def _clahe(image):
    import cv2

    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(_gray(image))


def _otsu(image):
    import cv2

    return cv2.threshold(_gray(image), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]


def _sauvola(image):
    import cv2

    return cv2.adaptiveThreshold(
        _gray(image),
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        35,
        11,
    )


def _morph_close(image):
    import cv2
    import numpy as np

    return cv2.morphologyEx(
        _gray(image), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)
    )


def _rotate(image, degrees: float):
    import cv2

    gray = _gray(image)
    height, width = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), degrees, 1.0)
    return cv2.warpAffine(
        gray,
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _rot_m2(image):
    return _rotate(image, -2.0)


def _rot_p2(image):
    return _rotate(image, 2.0)


def _invert(image):
    return 255 - _gray(image)


EXTRA = {
    "identity": _identity,
    "clahe": _clahe,
    "otsu": _otsu,
    "sauvola": _sauvola,
    "morph_close": _morph_close,
    "rot_m2": _rot_m2,
    "rot_p2": _rot_p2,
    "invert": _invert,
}


def _no_spin(_box, _origin, _scale):
    return None


def _spin(box, origin, scale, degrees):
    x0, y0, x1, y1 = box
    round_trip_rotated(
        ((x0, y0), (x1, y0), (x1, y1), (x0, y1)),
        origin=origin,
        upscale=scale,
        degrees=degrees,
        crop_size=((x1 - x0) * scale, (y1 - y0) * scale),
    )
    return None


def _spin_m2(box, origin, scale):
    return _spin(box, origin, scale, -2.0)


def _spin_p2(box, origin, scale):
    return _spin(box, origin, scale, 2.0)


_SPIN = {**{name: _no_spin for name in EXTRA}, "rot_m2": _spin_m2, "rot_p2": _spin_p2}


def compose_contact_sheets(images, *, separator: int = 16, max_side: int = 2880):
    """Shelf-packed sheets, each within the detector's own side limit.

    The single-sheet `compose_contact_sheet` below is kept: it is the layout
    primitive and its tests pin it. This is what the ladder posts, because one
    unbounded row is scaled down by the server before anything is read.
    """
    import numpy as np

    from drawing_pipeline.ocr.region_refiner import contact_sheets

    gray = tuple(_sheet_gray(image) for image in images)
    sizes = tuple(_sheet_size(image) for image in gray)
    return tuple(
        _painted(layout, gray, np)
        for layout in contact_sheets(sizes, separator=separator, max_side=max_side)
    )


def _painted(layout: dict, gray, np) -> dict:
    canvas = np.full(
        (max(layout["height"], 0), max(layout["width"], 0)), 255, dtype=np.uint8
    )
    for tile in layout["tiles"]:
        _paste(canvas, tile, gray[tile["index"]])
    return {**layout, "image": canvas}


def compose_contact_sheet(images, *, separator: int = 16) -> dict:
    import numpy as np

    gray = tuple(_sheet_gray(image) for image in images)
    sizes = tuple(_sheet_size(image) for image in gray)
    layout = contact_sheet(sizes, separator=separator)
    canvas = np.full(
        (max(layout["height"], 0), max(layout["width"], 0)),
        255,
        dtype=np.uint8,
    )
    for tile, image in zip(layout["tiles"], gray, strict=True):
        _paste(canvas, tile, image)
    return {**layout, "image": canvas}


def _sheet_gray(image):
    return _SHEET_GRAY[image.size > 0](image)


def _to_gray(image):
    return _gray(image)


def _keep_empty(image):
    return image


_SHEET_GRAY = {True: _to_gray, False: _keep_empty}


def _sheet_size(image):
    return _SIZE[image.size > 0](image)


def _wh(image):
    return (int(image.shape[1]), int(image.shape[0]))


def _zero_size(image):
    return (0, 0)


_SIZE = {True: _wh, False: _zero_size}


def _paste(canvas, tile: dict, image) -> None:
    _PASTE[image.size > 0](canvas, tile, image)


def _do_paste(canvas, tile: dict, image) -> None:
    y, x, height, width = tile["y"], tile["x"], tile["h"], tile["w"]
    canvas[y : y + height, x : x + width] = image


def _no_paste(canvas, tile: dict, image) -> None:
    return None


_PASTE = {True: _do_paste, False: _no_paste}
