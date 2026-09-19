"""§4.2 2e — the ONE crop ↔ page conversion.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every region-level treatment crops and upscales, so an engine reply arrives
in crop pixels. Nothing crosses a module boundary in crop space: `to_page`
is the only way out, keyed by `space`. An unknown space is KeyError.

page_xy = crop_origin_px + returned_xy / upscale_factor
"""

from __future__ import annotations

Box = tuple[float, float, float, float]
Origin = tuple[float, float]


def to_page(
    box: Box, *, space: str, origin: Origin, upscale: float
) -> Box:
    return MAP[space](box, origin, upscale)


def round_trip(box: Box, *, origin: Origin, upscale: float) -> Box:
    return to_page(
        _page_to_crop(box, origin, upscale),
        space="crop",
        origin=origin,
        upscale=upscale,
    )


def _page(box: Box, origin: Origin, upscale: float) -> Box:
    return box


def _crop(box: Box, origin: Origin, upscale: float) -> Box:
    x0, y0, x1, y1 = box
    ox, oy = origin
    scale = float(upscale)
    return (ox + x0 / scale, oy + y0 / scale, ox + x1 / scale, oy + y1 / scale)


def _page_to_crop(box: Box, origin: Origin, upscale: float) -> Box:
    x0, y0, x1, y1 = box
    ox, oy = origin
    scale = float(upscale)
    return ((x0 - ox) * scale, (y0 - oy) * scale, (x1 - ox) * scale, (y1 - oy) * scale)


MAP = {
    "page": _page,
    "crop": _crop,
}


def round_trip_rotated(
    quad: tuple[tuple[float, float], ...],
    *,
    origin: Origin,
    upscale: float,
    degrees: float,
    crop_size: tuple[float, float],
) -> tuple[tuple[float, float], ...]:
    """Invert a rotation on the polygon. Never rotate the AABB."""
    import math

    center = (crop_size[0] / 2.0, crop_size[1] / 2.0)
    crop = tuple(_pt_to_crop(point, origin, upscale) for point in quad)
    spun = tuple(_rotate(point, degrees, center, math) for point in crop)
    back = tuple(_rotate(point, -degrees, center, math) for point in spun)
    return tuple(_pt_to_page(point, origin, upscale) for point in back)


def _pt_to_crop(
    point: tuple[float, float], origin: Origin, upscale: float
) -> tuple[float, float]:
    return ((point[0] - origin[0]) * upscale, (point[1] - origin[1]) * upscale)


def _pt_to_page(
    point: tuple[float, float], origin: Origin, upscale: float
) -> tuple[float, float]:
    return (origin[0] + point[0] / upscale, origin[1] + point[1] / upscale)


def _rotate(point, degrees, center, math):
    rad = math.radians(degrees)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    x, y = point[0] - center[0], point[1] - center[1]
    return (center[0] + x * cos_a - y * sin_a, center[1] + x * sin_a + y * cos_a)
