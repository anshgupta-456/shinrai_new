"""§11.7 derived 2D drawing — views + stated dimensions, from the IR / model.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Regenerate the sheet from the numbers already in the IR. A missing solid
does not block this: the CAM record is the model the shop programmes.
A missing outline is `()`, never a blank page that looks like success.
"""
from __future__ import annotations


def drawing(ir=None, cad=None, **_k):
    ir_body = ir or {}
    width, height = size_of(ir_body)
    return {True: lambda: _emit(ir_body, width, height), False: lambda: ()}[width > 0 and height > 0]()


def size_of(ir_body):
    outlines = tuple(
        item for item in tuple((ir_body or {}).get("features") or ())
        if item.get("feature_type") == "outline"
    )
    rights = tuple(_right(item) for item in outlines)
    tops = tuple(_top(item) for item in outlines)
    return (
        {True: lambda: max(rights), False: lambda: 0.0}[len(rights) > 0](),
        {True: lambda: max(tops), False: lambda: 0.0}[len(tops) > 0](),
    )


def marks_of(ir_body):
    feats = tuple((ir_body or {}).get("features") or ())
    drawn = tuple(mark for item in feats for mark in _feature_marks(item))
    width, height = size_of(ir_body)
    labels = (
        {"kind": "text", "x": width / 2.0, "y": -6.0, "value": _fmt(width)},
        {"kind": "text", "x": -8.0, "y": height / 2.0, "value": _fmt(height)},
    )
    stated = tuple(_dim_mark(item, width, height) for item in tuple((ir_body or {}).get("dimensions") or ()))
    return drawn + labels + tuple(item for item in stated if item)


def _emit(ir_body, width, height):
    marks = marks_of(ir_body)
    return {"svg": _svg(width, height, marks), "pdf": _pdf(width, height, marks), "width_mm": width, "height_mm": height}


def _origin(params):
    return float(params.get("origin_x_mm") or 0.0), float(params.get("origin_y_mm") or 0.0)


def _right(item):
    params = item.get("params") or {}
    x0, _y0 = _origin(params)
    return x0 + float(params.get("width_mm") or params.get("XL") or 0.0)


def _top(item):
    params = item.get("params") or {}
    _x0, y0 = _origin(params)
    return y0 + float(params.get("height_mm") or params.get("YL") or 0.0)


def _centres(params):
    count = max(int(params.get("count") or 1), 1)
    pitch = float(params.get("pitch_mm") or 0.0)
    x0, y0 = _origin(params)
    x0 += float(params.get("offset_x_mm") or 0.0)
    y0 += float(params.get("offset_y_mm") or 0.0)
    return tuple((x0 + index * pitch, y0) for index in range(count))


def _outline_marks(item):
    params = item.get("params") or {}
    x0, y0 = _origin(params)
    return (
        {
            "kind": "rect",
            "x": x0,
            "y": y0,
            "w": float(params.get("width_mm") or params.get("XL") or 0.0),
            "h": float(params.get("height_mm") or params.get("YL") or 0.0),
        },
    )


def _round_marks(item):
    params = item.get("params") or {}
    radius = float(params.get("diameter_mm") or 0.0) / 2.0
    return tuple({"kind": "circle", "x": x, "y": y, "r": radius} for x, y in _centres(params) if radius > 0.0)


def _box_marks(item):
    params = item.get("params") or {}
    width = float(params.get("width_mm") or params.get("XL") or 0.0)
    height = float(params.get("height_mm") or params.get("YL") or 0.0)
    return tuple(
        {"kind": "rect", "x": x - width / 2.0, "y": y - height / 2.0, "w": width, "h": height}
        for x, y in _centres(params)
        if width > 0.0
    )


_FEATURE = {
    "outline": _outline_marks,
    "hole": _round_marks,
    "hole_pattern": _round_marks,
    "thread": _round_marks,
    "semicircular_notch": _round_marks,
    "cutout": _box_marks,
    "slot": _box_marks,
}


def _feature_marks(item):
    return _FEATURE.get(item.get("feature_type"), lambda _item: ())(item)


def _dim_mark(item, width, height):
    text = str(item.get("original_text") or item.get("value_mm") or "")
    return {True: lambda: {"kind": "text", "x": width / 2.0, "y": height + 8.0, "value": text}, False: lambda: None}[bool(text)]()


def _fmt(value):
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text


def _escape_svg(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _svg_rect(mark):
    return (
        f'<rect x="{mark["x"]}" y="{mark["y"]}" width="{mark["w"]}" height="{mark["h"]}" '
        f'fill="none" stroke="black" stroke-width="0.4"/>'
    )


def _svg_circle(mark):
    return f'<circle cx="{mark["x"]}" cy="{mark["y"]}" r="{mark["r"]}" fill="none" stroke="black" stroke-width="0.4"/>'


def _svg_text(mark):
    return f'<text x="{mark["x"]}" y="{mark["y"]}" font-size="4" font-family="sans-serif">{_escape_svg(mark["value"])}</text>'


_SVG = {"rect": _svg_rect, "circle": _svg_circle, "text": _svg_text}


def _svg(width, height, marks):
    pad = 20.0
    body = "".join(_SVG[mark["kind"]](mark) for mark in marks)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {-pad} {width + 2 * pad} {height + 2 * pad}" '
        f'width="{width + 2 * pad}mm" height="{height + 2 * pad}mm">{body}</svg>'
    )


def _escape_pdf(text):
    return str(text).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf_rect(mark):
    return f'{mark["x"]:.4f} {mark["y"]:.4f} {mark["w"]:.4f} {mark["h"]:.4f} re S\n'


def _pdf_circle(mark):
    cx, cy, r = mark["x"], mark["y"], mark["r"]
    k = 0.552284749831 * r
    return (
        f"{cx + r:.4f} {cy:.4f} m "
        f"{cx + r:.4f} {cy + k:.4f} {cx + k:.4f} {cy + r:.4f} {cx:.4f} {cy + r:.4f} c "
        f"{cx - k:.4f} {cy + r:.4f} {cx - r:.4f} {cy + k:.4f} {cx - r:.4f} {cy:.4f} c "
        f"{cx - r:.4f} {cy - k:.4f} {cx - k:.4f} {cy - r:.4f} {cx:.4f} {cy - r:.4f} c "
        f"{cx + k:.4f} {cy - r:.4f} {cx + r:.4f} {cy - k:.4f} {cx + r:.4f} {cy:.4f} c S\n"
    )


def _pdf_text(mark):
    return f"BT /F1 4 Tf {mark['x']:.4f} {mark['y']:.4f} Td ({_escape_pdf(mark['value'])}) Tj ET\n"


_PDF = {"rect": _pdf_rect, "circle": _pdf_circle, "text": _pdf_text}


def _pdf(width, height, marks):
    pad = 20.0
    scale = 72.0 / 25.4
    media_w = (width + 2 * pad) * scale
    media_h = (height + 2 * pad) * scale
    body = "".join(_PDF[mark["kind"]](mark) for mark in marks)
    stream = (
        f"q {scale:.6f} 0 0 {scale:.6f} {pad * scale:.6f} {pad * scale:.6f} cm\n"
        "0.35 w\n"
        f"{body}Q\n"
    ).encode("latin-1", "replace")
    return _wrap_pdf(stream, media_w, media_h)


def _wrap_pdf(stream, media_w, media_h):
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {media_w:.2f} {media_h:.2f}] "
            f"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ).encode("ascii"),
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    )
    chunks = [b"%PDF-1.4\n"]
    offsets = [0]
    for index, body in enumerate(objects, 1):
        offsets.append(sum(len(item) for item in chunks))
        chunks.append(str(index).encode("ascii") + b" 0 obj\n" + body + b"\nendobj\n")
    xref_at = sum(len(item) for item in chunks)
    xref = [b"xref\n0 6\n0000000000 65535 f \n"]
    xref.extend(f"{offset:010d} 00000 n \n".encode("ascii") for offset in offsets[1:])
    trailer = (
        f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    ).encode("ascii")
    return b"".join(chunks + xref + [trailer])


__all__ = ["drawing", "marks_of", "size_of"]
