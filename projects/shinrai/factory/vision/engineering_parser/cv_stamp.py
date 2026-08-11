"""Stamp OpenCV circle/outline evidence into the ingest payload (honesty lane).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs once on a rendered raster page. Never invents millimetres — only topology
counts for verify cross-checks and downstream ``cv_live`` merge.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .geometry_cv import extract_cv_geometry

CV_DETECT = os.environ.get("FACTORY_CV_DETECT", "1").strip().lower() not in ("0", "off", "false")


def _raster_page(image_path: Path | None, vision_images: list[Path] | None) -> Path | None:
    if vision_images:
        for p in vision_images:
            if p is not None and Path(p).is_file() and Path(p).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}:
                return Path(p)
    if image_path is None:
        return None
    p = Path(image_path)
    if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}:
        return p
    return None


def stamp_cv_circles(
    payload: dict[str, Any],
    image_path: Path | None,
    *,
    vision_images: list[Path] | None = None,
) -> dict[str, Any]:
    """Attach ``metadata.cv_*`` from OpenCV. Fail-soft; never raises."""
    out = dict(payload)
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    if not CV_DETECT:
        meta["cv_detect"] = False
        meta["cv_notes"] = ["disabled"]
        out["metadata"] = meta
        return out

    page = _raster_page(image_path, vision_images)
    if page is None:
        meta["cv_detect"] = False
        meta["cv_notes"] = ["no_raster_page"]
        out["metadata"] = meta
        return out

    try:
        geom = extract_cv_geometry(page)
    except Exception as exc:  # noqa: BLE001
        meta["cv_detect"] = False
        meta["cv_notes"] = [f"cv_error:{type(exc).__name__}"]
        out["metadata"] = meta
        return out

    meta.update(geom.to_metadata())
    meta["cv_detect"] = True
    meta["cv_page"] = page.name
    # Compact circle list for verify / trace (normalised centers, no mm).
    meta["cv_circles"] = [
        {
            "u": round(h.u, 4),
            "v": round(h.v, 4),
            "radius_frac": round(h.radius_frac, 4),
            "page": h.page,
        }
        for h in (geom.holes or [])[:64]
    ]
    meta["cv_circle_count"] = len(geom.holes)
    out["metadata"] = meta
    return out
