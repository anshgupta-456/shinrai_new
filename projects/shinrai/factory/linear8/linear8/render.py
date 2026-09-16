"""Linear-8 Stage 1 — raster one source to page PNGs at 200 dpi.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""

from __future__ import annotations

import ctypes
import hashlib
import time
from itertools import chain
from pathlib import Path

from linear8.types import PageRaster, RasterResult

Point = tuple[float, float]
Segment = tuple[float, float, float, float]


def raster(source: Path, out_dir: Path, *, dpi: float = 200.0) -> RasterResult:
    return RasterStage(dpi=dpi).run(source, out_dir)


class RasterStage:
    def __init__(self, dpi: float = 200.0) -> None:
        self.dpi = dpi

    def run(self, source: Path, out_dir: Path) -> RasterResult:
        started = time.perf_counter()
        digest = _sha256_or_empty(source)
        out_dir.mkdir(parents=True, exist_ok=True)
        handler = _HANDLERS.get(source.suffix.lower(), _pages_from_unknown)
        pages = handler(source, out_dir, self.dpi)
        return RasterResult(
            source=source,
            pages=tuple(pages),
            seconds=time.perf_counter() - started,
            sha256=digest,
        )


def _sha256_or_empty(source: Path) -> str:
    try:
        return hashlib.sha256(source.read_bytes()).hexdigest()
    except OSError:
        return ""


def _pages_from_unknown(source: Path, out_dir: Path, dpi: float) -> tuple[PageRaster, ...]:
    return ()


def _pages_from_image(source: Path, out_dir: Path, dpi: float) -> tuple[PageRaster, ...]:
    try:
        from PIL import Image

        image = Image.open(source)
        image.load()
        rgb = image.convert("RGB")
        path = out_dir / "page_01.png"
        rgb.save(path)
        width, height = rgb.size
        return (
            PageRaster(
                index=1,
                path=path,
                width_px=width,
                height_px=height,
                dpi=dpi,
                vector_segments=(),
                rendered=True,
            ),
        )
    except OSError:
        return ()


def _pages_from_pdf(source: Path, out_dir: Path, dpi: float) -> tuple[PageRaster, ...]:
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(source))
    except Exception:
        return ()
    try:
        return tuple(
            chain.from_iterable(
                _render_pdf_page(doc, index, out_dir, dpi) for index in range(len(doc))
            )
        )
    finally:
        doc.close()


def _render_pdf_page(doc, index: int, out_dir: Path, dpi: float) -> tuple[PageRaster, ...]:
    try:
        page = doc[index]
        bitmap = page.render(scale=dpi / 72.0)
        image = bitmap.to_pil().convert("RGB")
        path = out_dir / f"page_{index + 1:02d}.png"
        image.save(path)
        width, height = image.size
        segments = _path_segments_px(page, width, height)
        bitmap.close()
        page.close()
        return (
            PageRaster(
                index=index + 1,
                path=path,
                width_px=width,
                height_px=height,
                dpi=dpi,
                vector_segments=segments,
                rendered=True,
            ),
        )
    except Exception:
        return ()


def _frac_0(x: float, y: float, w: float, h: float) -> Point:
    return (x / w, (h - y) / h)


def _frac_90(x: float, y: float, w: float, h: float) -> Point:
    return (y / h, x / w)


def _frac_180(x: float, y: float, w: float, h: float) -> Point:
    return ((w - x) / w, y / h)


def _frac_270(x: float, y: float, w: float, h: float) -> Point:
    return ((h - y) / h, (w - x) / w)


_FRAC = {0: _frac_0, 90: _frac_90, 180: _frac_180, 270: _frac_270}


def _path_segments_px(page, width_px: int, height_px: int) -> tuple[Segment, ...]:
    try:
        from pypdfium2 import raw as C

        box = page.get_mediabox() or (0.0, 0.0, 1.0, 1.0)
        w0 = float(box[2] - box[0]) or 1.0
        h0 = float(box[3] - box[1]) or 1.0
        rotation = int(page.get_rotation() or 0) % 360
        to_frac = _FRAC.get(rotation, _frac_0)
        return tuple(
            chain.from_iterable(
                _object_segments(obj, C, to_frac, w0, h0, width_px, height_px)
                for obj in page.get_objects()
            )
        )
    except Exception:
        return ()


def _object_segments(obj, C, to_frac, w0, h0, width_px, height_px) -> tuple[Segment, ...]:
    handlers = {C.FPDF_PAGEOBJ_PATH: _path_object_segments}
    handler = handlers.get(obj.type, _ignore_object)
    return handler(obj, C, to_frac, w0, h0, width_px, height_px)


def _ignore_object(obj, C, to_frac, w0, h0, width_px, height_px) -> tuple[Segment, ...]:
    return ()


def _path_object_segments(obj, C, to_frac, w0, h0, width_px: int, height_px: int) -> tuple[Segment, ...]:
    try:
        a, b, c, d, e, f = obj.get_matrix().get()
    except Exception:
        a, b, c, d, e, f = 1.0, 0.0, 0.0, 1.0, 0.0, 0.0
    count = C.FPDFPath_CountSegments(obj.raw)
    state: dict = {"current": (), "start": (), "bezier": 0, "segs": ()}
    for i in range(count):
        raw_seg = C.FPDFPath_GetPathSegment(obj.raw, i)
        x_c, y_c = ctypes.c_float(), ctypes.c_float()
        C.FPDFPathSegment_GetPoint(raw_seg, ctypes.byref(x_c), ctypes.byref(y_c))
        px = a * x_c.value + c * y_c.value + e
        py = b * x_c.value + d * y_c.value + f
        fx, fy = to_frac(px, py, w0, h0)
        pix = (fx * width_px, fy * height_px)
        kind = int(C.FPDFPathSegment_GetType(raw_seg))
        close = bool(C.FPDFPathSegment_GetClose(raw_seg))
        state = _SEG_OP.get(kind, _seg_line)(state, pix, close)
    return state["segs"]


def _close_yes(state: dict) -> dict:
    extra = tuple(
        (cur[0], cur[1], start[0], start[1])
        for cur in state["current"]
        for start in state["start"]
    )
    return {**state, "segs": state["segs"] + extra, "current": state["start"]}


def _close_no(state: dict) -> dict:
    return state


_CLOSE = {True: _close_yes, False: _close_no}


def _seg_move(state: dict, pix: Point, close: bool) -> dict:
    return _CLOSE[close](
        {
            "current": (pix,),
            "start": (pix,),
            "bezier": 0,
            "segs": state["segs"],
        }
    )


def _seg_line(state: dict, pix: Point, close: bool) -> dict:
    extra = tuple((cur[0], cur[1], pix[0], pix[1]) for cur in state["current"])
    return _CLOSE[close](
        {
            "current": (pix,),
            "start": state["start"] or (pix,),
            "bezier": 0,
            "segs": state["segs"] + extra,
        }
    )


def _bezier_ctrl(segs: tuple, cur: Point, pt: Point) -> tuple[tuple, Point]:
    return segs, cur


def _bezier_end(segs: tuple, cur: Point, pt: Point) -> tuple[tuple, Point]:
    return segs + ((cur[0], cur[1], pt[0], pt[1]),), pt


_BEZIER = {0: _bezier_ctrl, 1: _bezier_ctrl, 2: _bezier_end}


def _seg_bezier(state: dict, pix: Point, close: bool) -> dict:
    current = state["current"] or (pix,)
    segs, new_cur = _BEZIER[state["bezier"] % 3](state["segs"], current[0], pix)
    return _CLOSE[close](
        {
            "current": (new_cur,),
            "start": state["start"] or (new_cur,),
            "bezier": state["bezier"] + 1,
            "segs": segs,
        }
    )


def _seg_unknown(state: dict, pix: Point, close: bool) -> dict:
    return _seg_line(state, pix, close)


_SEG_OP = {
    2: _seg_move,    # FPDF_SEGMENT_MOVETO
    0: _seg_line,    # FPDF_SEGMENT_LINETO
    1: _seg_bezier,  # FPDF_SEGMENT_BEZIERTO
    -1: _seg_unknown,
}


_HANDLERS = {
    ".pdf": _pages_from_pdf,
    ".png": _pages_from_image,
    ".jpg": _pages_from_image,
    ".jpeg": _pages_from_image,
    ".tif": _pages_from_image,
    ".tiff": _pages_from_image,
}
