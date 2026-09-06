"""Vertical dimension text, read the right way up.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A JIS drawing writes the dimension on a vertical dimension line as rotated text, and
the OCR reads that rotation the other way round. Measured 2026-09-05 on the five customer
pairs, whole-page reads at 200 dpi:

    complex_drawing_1   '099'  -> '660'      the plate's true height
                        '991'  -> (nothing)  the value the 2026-09-04 re-score blamed for
                        '0911' -> (nothing)  a 495 x 660 part reading as 991 x 911
    normaldrawing_1     'OGG'  -> '550'      the plate's height
                        'ISć'  -> '551'      R551
                        '00ż'  -> '200'
                        '９ＴＧ' -> '215'

So `991` and `911` were never noise, and the numbers this pipeline has been missing were
never absent from the page: the regions are detected, with correct bounding boxes, and read
upside-down. `550` in particular was written off as "rotated text the OCR never returns",
which sent the height binding to a measurement off the pixels instead.

WHAT. Regions whose box is much taller than it is wide carry rotated text. Each is re-read
from the page rotated 180 degrees, and the rotated read REPLACES the original only when it
is a plausible dimension and the original is not.

That last condition is what keeps this honest, and it is a drafting fact rather than a
tuning knob: **a dimension is never written with a leading zero**. `099` is therefore not a
number a draughtsman wrote, while `660` is — which is exactly the pair that has to be
decided, since both are otherwise well-formed digits. On the measured corpus the rule
accepts every correct recovery and refuses every one that would have LOST a value
(`'991' -> '-'` keeps 991; `'0911' -> '-'` keeps a token that fails to parse downstream
anyway, which is the same outcome by a route that invents nothing).

WHAT IT IS NOT. It does not decide what a number dimensions, and it moves no bounding box:
a region keeps its own box, which is what binds it to an axis later. It reads text only.
"""
from __future__ import annotations

import io
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

from rescue_log import note_rescue_failure

try:
    import httpx
except ImportError:  # pragma: no cover — the reader is optional
    httpx = None  # type: ignore[assignment]

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]

Box = tuple[int, int, int, int]
#: A reader over one pixel box, returning what it says when read 180 degrees round.
RotatedReader = Callable[[Box], str]


def _frac(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: A region taller than this multiple of its width carries rotated text. Measured: the
#: recovered regions run 1.64-3.03; the corpus's horizontal callouts sit well below 1.
TALL_ASPECT = _frac("FACTORY_VERTICAL_ASPECT", 1.6)
#: Grow the crop before rotating so the glyphs are not clipped at their own box edge.
PAD_PX = int(_frac("FACTORY_VERTICAL_PAD_PX", 6))
#: Never re-read more than this many regions on one page — a noisy scan can report
#: hundreds of tall boxes, and each one costs an OCR round trip.
MAX_REREADS = int(_frac("FACTORY_VERTICAL_MAX", 40))

#: A dimension: digits, optionally decimal, and NEVER a leading zero on the whole part.
#: `0.5` is a dimension; `099`, `00` and `0911` are not numbers anyone wrote on a drawing.
_DIMENSION = re.compile(r"^(?:0\.\d+|[1-9]\d*(?:\.\d+)?)$")


def vertical_reread_enabled() -> bool:
    from factory_kernel.switches import switch_on

    # OFF by default, and the reason is a correction to this module's own premise.
    #
    # The measurements that motivated it (`099` for `660`, `OGG` for `550`) were taken with
    # a probe that called the OCR with `language` alone. Production sends
    # `factory_ocr.DIRECT_OCR_ORIENTATIONS` — `"0,90,270"` by default — and WITH that
    # parameter the service reads every one of those correctly on its own: 660, 550, 215
    # and 200 all come back, and `099` never appears. Re-scored on the five customer pairs
    # with the harness fixed, this lane changes nothing at all: the extent gate is
    # byte-identical with it on and off.
    #
    # So it is kept, tested and off. It earns its place only where an OCR endpoint cannot
    # be told to try orientations, and it must never again be defaulted on for a win that
    # a correctly configured service was already delivering.
    return switch_on("FACTORY_VERTICAL_REREAD", default=False)


def is_dimension_token(text: str) -> bool:
    """Is this the whole text of a number a draughtsman would write?

    Full-width digits are folded first — a JIS sheet writes them either way. The leading
    zero is the load-bearing part: it is what separates `099` (an upside-down `660`) from
    `660`, and both are otherwise well-formed.
    """
    t = unicodedata.normalize("NFKC", str(text or "")).strip()
    # a lone unit or the degree sign travels with the number; strip what is not the value
    t = t.replace(" ", "")
    return bool(_DIMENSION.match(t))


def tall_regions(
    regions: list[dict[str, Any]], *, min_aspect: float = TALL_ASPECT
) -> list[dict[str, Any]]:
    """The regions whose box says they carry rotated text."""
    out: list[dict[str, Any]] = []
    for region in regions or []:
        if not isinstance(region, dict):
            continue
        bbox = region.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            continue
        try:
            x0, y0, x1, y1 = (float(v) for v in bbox[:4])
        except (TypeError, ValueError):
            continue
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            continue
        if h / w >= min_aspect:
            out.append(region)
    return out


def reread_vertical_regions(
    regions: list[dict[str, Any]],
    reader: RotatedReader | None,
    *,
    min_aspect: float = TALL_ASPECT,
    pad_px: int = PAD_PX,
    max_rereads: int = MAX_REREADS,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Regions with rotated text read the right way up, plus notes. Never raises.

    A region is replaced only when the rotated read is a dimension and the original is
    not; everything else is returned untouched, so a page with no rotated text — and a
    deployment with no crop-capable OCR — behaves exactly as it did before.
    """
    if not regions:
        return list(regions or []), ["no_regions"]
    if reader is None:
        return list(regions), ["no_reader"]
    tall = tall_regions(regions, min_aspect=min_aspect)
    if not tall:
        return list(regions), ["tall=0"]
    notes = [f"tall={len(tall)}"]
    if len(tall) > max_rereads:
        notes.append(f"capped={max_rereads}")
        tall = tall[:max_rereads]

    replaced: dict[int, str] = {}
    refused = 0
    for region in tall:
        x0, y0, x1, y1 = (float(v) for v in region["bbox"][:4])
        box = (
            int(x0) - pad_px, int(y0) - pad_px, int(x1) + pad_px, int(y1) + pad_px,
        )
        try:
            rotated = reader(box)
        except Exception:  # noqa: BLE001 — one crop's failure is one crop's silence
            continue
        before = str(region.get("text") or "")
        if is_dimension_token(rotated) and not is_dimension_token(before):
            replaced[id(region)] = rotated.strip()
        elif rotated and rotated.strip() != before.strip():
            refused += 1

    out: list[dict[str, Any]] = []
    for region in regions:
        new = replaced.get(id(region)) if isinstance(region, dict) else None
        if new is None:
            out.append(region)
            continue
        out.append({**region, "text": new, "text_before_rotation": region.get("text"),
                    "source": "vertical_reread"})
    notes.append(f"replaced={len(replaced)}")
    notes.append(f"kept={refused}")
    return out, notes


def rotated_crop_reader(
    page: Path,
    *,
    url: str | None = None,
    language: str | None = None,
    timeout: float = 30.0,
) -> RotatedReader | None:
    """A reader over ``page``'s pixels that returns each crop read 180 degrees round.

    ``None`` when there is no OCR endpoint or no Pillow, which is what makes the whole
    lane degrade to today's behaviour rather than to an error.
    """
    from callout_reread import DIRECT_OCR_LANGUAGE, DIRECT_OCR_URL

    base = (url if url is not None else DIRECT_OCR_URL).strip().rstrip("/")
    if not base or Image is None or httpx is None:
        return None
    endpoint = base if base.endswith("/ocr") else base + "/ocr"
    try:
        image = Image.open(page).convert("L")
    except Exception as exc:  # noqa: BLE001 — no reader is better than a broken one,
        # but a page this lane cannot open is worth one line, not none.
        note_rescue_failure("vertical_reread", str(page), exc)
        return None
    width, height = image.size

    def read(box: Box) -> str:
        try:
            x0, y0, x1, y1 = box
            crop = image.crop((max(0, x0), max(0, y0), min(width, x1), min(height, y1)))
            if crop.width < 4 or crop.height < 4:
                return ""
            buf = io.BytesIO()
            crop.rotate(180, expand=True).save(buf, format="PNG")
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    endpoint,
                    data={"language": language or DIRECT_OCR_LANGUAGE},
                    files={"file": ("v.png", buf.getvalue(), "image/png")},
                )
            if resp.status_code >= 400:
                return ""
            items = resp.json().get("results") or []
            for item in items:
                text = str(item.get("text") or "").strip()
                if text:
                    return text
            return ""
        except Exception as exc:  # noqa: BLE001
            note_rescue_failure("vertical_reread", endpoint, exc)
            return ""

    return read


def rewrite_ocr_text(ocr_text: str, regions: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Carry the rotation's corrections into the page TEXT, not just the regions.

    ``parse_dimensions_from_ocr`` reads values out of the whole-page string and uses the
    regions only to attach a bbox afterwards, so a corrected region alone changes nothing:
    `660` has to be IN the text before it can ever be a dimension. Each correction
    replaces its own token in place, which keeps the text's order and spacing — that
    ordering is what several other readers key on — and appends only when the original
    token cannot be found.
    """
    text = str(ocr_text or "")
    replaced = appended = 0
    for region in regions or []:
        if not isinstance(region, dict):
            continue
        before = str(region.get("text_before_rotation") or "")
        after = str(region.get("text") or "")
        if not after or not before or before == after:
            continue
        pattern = re.compile(r"(?<![0-9A-Za-z.])" + re.escape(before) + r"(?![0-9A-Za-z.])")
        text, n = pattern.subn(after, text, count=1)
        if n:
            replaced += 1
        else:
            text = f"{text} {after}"
            appended += 1
    notes = [f"text_replaced={replaced}", f"text_appended={appended}"]
    return text, notes

