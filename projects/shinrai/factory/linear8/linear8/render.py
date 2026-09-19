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


def raster(
    source: Path,
    out_dir: Path,
    *,
    dpi: float = 200.0,
    orient=None,
    apply_orientation: bool = False,
) -> RasterResult:
    return RasterStage(
        dpi=dpi, orient=orient, apply_orientation=apply_orientation
    ).run(source, out_dir)


class RasterStage:
    def __init__(
        self, dpi: float = 200.0, orient=None, apply_orientation: bool = False
    ) -> None:
        self.dpi = dpi
        #: An optional content-orientation Reader. None means Stage 1 holds no
        #: engine, costs nothing, and keeps the rendered frame.
        self.orient = orient
        #: MEASURE, DON'T ACT -- the default, and deliberately.
        #:
        #: Measured over all 160 pages, the recognition detector turned 37 of
        #: them. The two highest-margin turns were rendered and LOOKED AT: both
        #: were upright landscape drawings that came out on their side. The
        #: median margin on the pages it left alone is 0.142, so the signal is
        #: weak across the board. An ink-statistic design failed the same test
        #: before it (42% wrong), so this gap has now defeated two methods.
        #:
        #: A wrong rotation corrupts every measured span on the sheet, which is
        #: the exact failure the detector exists to prevent. So the angle is
        #: recorded on every page and acted on by nobody, until something
        #: validates it -- the same "recorded, acted on by nobody" posture this
        #: repo already takes for the family and parts-count vetoes.
        self.apply_orientation = apply_orientation

    def run(self, source: Path, out_dir: Path) -> RasterResult:
        started = time.perf_counter()
        digest = _sha256_or_empty(source)
        out_dir.mkdir(parents=True, exist_ok=True)
        handler = _HANDLERS.get(source.suffix.lower(), _pages_from_unknown)
        pages = handler(
            source, out_dir, self.dpi, self.orient, self.apply_orientation
        )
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


def _pages_from_unknown(
    source: Path, out_dir: Path, dpi: float, orient=None, apply_orientation: bool = False
) -> tuple[PageRaster, ...]:
    return ()


def _pages_from_image(
    source: Path, out_dir: Path, dpi: float, orient=None, apply_orientation: bool = False
) -> tuple[PageRaster, ...]:
    try:
        from PIL import Image

        image = Image.open(source)
        image.load()
        rgb = image.convert("RGB")
        path = out_dir / "page_01.png"
        content = _content_orientation(rgb, orient)
        rgb = _upright_image(rgb, content["degrees"], apply_orientation)
        rgb.save(path)
        width, height = rgb.size
        return (
            PageRaster(
                page_id="page_001",
                source_file=source,
                page_number=1,
                image_path=path,
                width_px=width,
                height_px=height,
                dpi=dpi,
                vector_segments=(),
                rendered=True,
                native_dpi_x=_img_dpi(rgb)[0],
                native_dpi_y=_img_dpi(rgb)[1],
                pixel_aspect_source=_aspect(*_img_dpi(rgb)),
                content_rotate=content["degrees"],
                content_margin=content["margin"],
                page_rotate=0,
                upright_applied=content["degrees"] != 0 and apply_orientation,
            ),
        )
    except OSError:
        return ()


def _pages_from_pdf(
    source: Path, out_dir: Path, dpi: float, orient=None, apply_orientation: bool = False
) -> tuple[PageRaster, ...]:
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(source))
    except Exception:
        return ()
    try:
        return tuple(
            chain.from_iterable(
                _render_pdf_page(doc, index, out_dir, dpi, source, orient, apply_orientation)
                for index in range(len(doc))
            )
        )
    finally:
        doc.close()


def _render_pdf_page(
    doc,
    index: int,
    out_dir: Path,
    dpi: float,
    source: Path,
    orient=None,
    apply_orientation: bool = False,
) -> tuple[PageRaster, ...]:
    try:
        page = doc[index]
        bitmap = page.render(scale=dpi / 72.0)
        image = bitmap.to_pil().convert("RGB")
        path = out_dir / f"page_{index + 1:02d}.png"
        content = _content_orientation(image, orient)
        image = _upright_image(image, content["degrees"], apply_orientation)
        image.save(path)
        width, height = image.size
        segments = _path_segments_px(page, width, height)
        native = _native_dpi(page)
        rotation = int(page.get_rotation() or 0) % 360
        bitmap.close()
        page.close()
        return (
            PageRaster(
                page_id=f"page_{index + 1:03d}",
                source_file=source,
                page_number=index + 1,
                image_path=path,
                width_px=width,
                height_px=height,
                dpi=dpi,
                vector_segments=segments,
                rendered=True,
                native_dpi_x=native[0],
                native_dpi_y=native[1],
                pixel_aspect_source=_aspect(*native),
                content_rotate=content["degrees"],
                content_margin=content["margin"],
                page_rotate=rotation,
                upright_applied=rotation != 0
                or (content["degrees"] != 0 and apply_orientation),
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


def _native_dpi(page) -> tuple[float, float]:
    """What the SOURCE scan held, per axis, in the image's own axes.

    Measured from the image object's MATRIX, never its bbox. On a /Rotate page the
    bbox is expressed in a different frame from `srcsize`, and dividing one by the
    other silently transposes the axes -- 61% of this corpus carries /Rotate, so
    that mistake is the common case, not the edge case (spec D3).

    A page with no embedded image -- a vector sheet -- has no scan dpi. It returns
    (0.0, 0.0) rather than a guess, and `_aspect` reads that as 0.0.
    """
    import math

    import pypdfium2.raw as pr

    best = (0.0, 0.0, 0)
    for obj in _image_objects(page):
        meta = obj.get_metadata()
        matrix = obj.get_matrix()
        w_pt = math.hypot(matrix.a, matrix.b)
        h_pt = math.hypot(matrix.c, matrix.d)
        area = int(meta.width) * int(meta.height)
        best = max(
            best,
            _dpi_candidate(meta, w_pt, h_pt, area),
            key=lambda triple: triple[2],
        )
    return best[0], best[1]


def _dpi_candidate(meta, w_pt: float, h_pt: float, area: int) -> tuple[float, float, int]:
    """One image's dpi pair plus its pixel count, or a zero-weight miss."""
    usable = {True: 1, False: 0}[w_pt > 1.0 and h_pt > 1.0 and area > 0]
    return (
        meta.width / (max(w_pt, 1e-6) / 72.0) * usable,
        meta.height / (max(h_pt, 1e-6) / 72.0) * usable,
        area * usable,
    )


def _image_objects(page) -> tuple:
    import pypdfium2.raw as pr

    try:
        return tuple(
            obj for obj in page.get_objects() if obj.type == pr.FPDF_PAGEOBJ_IMAGE
        )
    except Exception:
        return ()


def _img_dpi(image) -> tuple[float, float]:
    """A standalone raster's own dpi, or (0.0, 0.0) when it declares none."""
    pair = image.info.get("dpi") or (0.0, 0.0)
    try:
        return float(pair[0]), float(pair[1])
    except (TypeError, ValueError, IndexError):
        return 0.0, 0.0


def _aspect(dpi_x: float, dpi_y: float) -> float:
    """dpi_x / dpi_y. 0.0 when either axis is unknown -- never a fabricated 1.0.

    > 1 means a circle was an ELLIPSE in the source. Median here is 2.08 (spec D3).
    """
    return dpi_x / max(dpi_y, 1e-6) * {True: 1.0, False: 0.0}[dpi_x > 0 and dpi_y > 0]


def _content_orientation(image, orient) -> dict:
    """What the CONTENT orientation measured, or the empty answer.

    Stage 1 holds no engine by default: with no reader injected this costs
    nothing, returns 0 degrees, and the rendered frame is kept exactly as
    before. A reader is how the 61%-faxed corpus's upside-down sheets get
    straightened before geometry -- which is not orientation-aware -- reads them.
    """
    return _ORIENT[orient is not None](image, orient)


def _measured(image, orient) -> dict:
    import numpy as np

    from linear8.orientation import content_rotation

    return content_rotation(np.asarray(image.convert("L")), orient)


def _unmeasured(image, orient) -> dict:
    return {"degrees": 0, "score": 0.0, "margin": 0.0, "scores": ()}


_ORIENT = {True: _measured, False: _unmeasured}


def _upright_image(image, degrees: int, apply_orientation: bool):
    """Turn the page only when asked. Measured is not the same as trusted."""
    return _TURN[degrees != 0 and apply_orientation](image, degrees)


def _turn_image(image, degrees: int):
    return image.rotate(-degrees, expand=True)


def _keep_image(image, degrees: int):
    return image


_TURN = {True: _turn_image, False: _keep_image}

