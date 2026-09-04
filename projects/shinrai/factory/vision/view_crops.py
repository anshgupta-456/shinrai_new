"""Per-view crops for the vision lane — §5.2 wired, gated.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. The extractor reads the WHOLE sheet: an A3 rendered at 200 DPI, handed to a 9B
vision model whose encoder resamples it to its own budget. A drawing is three or four
pictures and a title block sharing that page, so most of the budget is spent on white
space and dimension rails, and the callouts that decide the part — ``t6``, ``4-φ9``, a
``0911`` on a rotated scan — arrive as a few pixels each. ``view_segment`` already finds
the views. This hands each one to the model at the page's native resolution.

WHAT. For every page the extractor will see, ask ``view_segment`` for the views, crop
each at native resolution (padded, clamped), write it beside the page, and append the
crops AFTER the pages in the image list with a label that says what it is. The label is
the whole contract with the model: a crop is a zoomed region of the SAME sheet — never a
second part, never a second copy of a feature. ``feature_cap`` stands behind that
promise (a duplicate is one hole), but the label is what keeps the model from making
the duplicate in the first place.

WHAT IT IS NOT. No numbers, no geometry, no view names beyond ``view_segment``'s
position roles (it refuses, on purpose, to say which is top and which is side).
Nothing downstream — CV, the re-projection mask, the part catalog — reads a crop: they
keep reading the page, which is why crops travel in ``extract_input`` and never in
``vision_images``.

DEFAULT OFF. This is unmeasured on the corpus. ``FACTORY_VIEW_CROPS=1`` turns it on;
the STL re-score runs twice, off and on, and the record says per attempt how many crops
each reading saw. A crop that cannot be made (no OpenCV, an unreadable page, a view the
size of the page) is a note, never a failure: the page is still read whole.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from engineering_parser.view_segment import Box, ViewRegion, crop_box_pixels, segment_views
from factory_kernel.switches import switch, switch_on

try:
    from PIL import Image
except ImportError:  # pragma: no cover — fail-soft: no crops
    Image = None  # type: ignore[assignment]

CROP_MARK = ".viewcrop-"
_CROP_RE = re.compile(r"\.viewcrop-p(\d+)-v(\d+)-([a-z]+)\.png$")


def view_crops_enabled() -> bool:
    return switch_on("FACTORY_VIEW_CROPS", default=False)


def max_view_crops() -> int:
    try:
        return max(0, int(switch("FACTORY_VIEW_CROPS_MAX", "4")))
    except (TypeError, ValueError):
        return 4


def crop_max_area() -> float:
    """A view covering more of the page than this is not cropped: the crop would be
    the page again, and the model would see the same pixels twice."""
    try:
        return float(os.environ.get("FACTORY_VIEW_CROP_MAX_AREA", "0.6"))
    except (TypeError, ValueError):
        return 0.6


@dataclass(frozen=True)
class ViewCrop:
    path: Path
    page: int
    view_id: str
    role: str
    bbox: Box
    area: float


def crop_path(out_dir: Path, page_path: Path, page: int, region: ViewRegion) -> Path:
    n = re.sub(r"\D", "", region.id) or "0"
    return out_dir / f"{page_path.stem}{CROP_MARK}p{page}-v{n}-{region.role}.png"


def is_view_crop(path: Path | str) -> bool:
    return _CROP_RE.search(str(path).replace("\\", "/")) is not None


def crop_label(path: Path | str) -> str | None:
    """The text the model sees before a crop — or ``None`` for a page."""
    m = _CROP_RE.search(str(path).replace("\\", "/"))
    if m is None:
        return None
    page, view, role = m.group(1), m.group(2), m.group(3)
    return (
        f"View crop {view} of drawing page {page} (position role: {role}) — a ZOOMED REGION "
        "of the same sheet, not a separate part. Use it to read small callouts at full "
        "resolution; fuse it with the page, and do not list a feature twice because it "
        "appears both here and on the page."
    )


def image_labels(paths: list[Path] | list[str]) -> list[str]:
    """One label per image: pages are numbered among themselves, crops say what they are."""
    labels: list[str] = []
    page_n = 0
    for p in paths:
        label = crop_label(p)
        if label is None:
            page_n += 1
            label = f"Drawing page {page_n}"
        labels.append(label)
    return labels


def count_view_crops(paths: list[Path] | list[str]) -> int:
    return sum(1 for p in paths if is_view_crop(p))


def build_view_crops(
    pages: list[Path],
    *,
    out_dir: Path | None = None,
    max_crops: int | None = None,
) -> tuple[list[ViewCrop], list[str]]:
    """Crop every view on every page, primary first. Returns ``(crops, notes)``.

    Never raises. ``out_dir`` defaults to a ``view-crops`` folder beside the first page.
    """
    notes: list[str] = []
    limit = max_view_crops() if max_crops is None else max(0, int(max_crops))
    if not pages or limit == 0:
        return [], ["no_pages" if not pages else "max_crops_zero"]
    if Image is None:
        return [], ["pil_unavailable"]
    max_area = crop_max_area()
    crops: list[ViewCrop] = []
    for page_index, page in enumerate(pages, start=1):
        if len(crops) >= limit:
            notes.append("max_crops_reached")
            break
        try:
            regions, seg_notes = segment_views(Path(page))
        except Exception as exc:  # noqa: BLE001 — a page we cannot segment is read whole
            notes.append(f"p{page_index}:segment_failed:{type(exc).__name__}")
            continue
        notes.extend(f"p{page_index}:{n}" for n in seg_notes)
        if not regions:
            continue
        try:
            with Image.open(page) as im:
                width, height = im.size
                target_dir = out_dir or (Path(page).parent / "view-crops")
                target_dir.mkdir(parents=True, exist_ok=True)
                for region in regions:  # already primary-first (largest area)
                    if len(crops) >= limit:
                        notes.append("max_crops_reached")
                        break
                    if region.area >= max_area:
                        notes.append(f"p{page_index}:{region.id}:no_gain")
                        continue
                    x0, y0, x1, y1 = crop_box_pixels(region.bbox, width, height)
                    if (x0, y0, x1, y1) == (0, 0, width, height):
                        notes.append(f"p{page_index}:{region.id}:degenerate")
                        continue
                    dest = crop_path(target_dir, Path(page), page_index, region)
                    im.crop((x0, y0, x1, y1)).save(dest, format="PNG")
                    crops.append(
                        ViewCrop(
                            path=dest, page=page_index, view_id=region.id,
                            role=region.role, bbox=region.bbox, area=region.area,
                        )
                    )
        except Exception as exc:  # noqa: BLE001 — never fail the job over a crop
            notes.append(f"p{page_index}:crop_failed:{type(exc).__name__}")
            continue
    notes.append(f"crops={len(crops)}")
    return crops, notes


def with_view_crops(pages: list[Path], crops: list[ViewCrop]) -> list[Path]:
    """The extractor's image list: every page first, then every crop."""
    return [*pages, *[c.path for c in crops]]
