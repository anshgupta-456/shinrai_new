"""§6.9 views — projection method, registration, depth transfer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Three producers always run: a projection-method symbol, OCR text, and a
weak JIS regional prior. Argmax is confidence. View pairing is overlap of
extents. Depth transfer is pixel arithmetic. Millimetres stay None until
a Stage 4 bind.
"""
from __future__ import annotations

import numpy as np

TEXT = {
    "第三角法": "third_angle",
    "第三角": "third_angle",
    "THIRD ANGLE": "third_angle",
    "第一角法": "first_angle",
    "第一角": "first_angle",
    "FIRST ANGLE": "first_angle",
}

SYMBOL_LABELS = {
    "third_angle": "third_angle",
    "first_angle": "first_angle",
    "projection_cone": "third_angle",
}

STACK_ROLES = {
    "third_angle": ("top", "front"),
    "first_angle": ("front", "bottom"),
}

SIDE_ROLES = {
    "third_angle": ("front", "right"),
    "first_angle": ("front", "left"),
}


def _text_of(region):
    return region.get("normalized_text") or region.get("text") or ""


def _from_text(regions):
    joined = " ".join(_text_of(region) for region in regions)
    upper = joined.upper()
    hits = tuple(
        value
        for key, value in TEXT.items()
        if key in joined or key.upper() in upper
    )
    return _TEXT[len(hits) > 0](hits)


def _text_hit(hits):
    return {"value": hits[0], "source": "text", "confidence": 0.95}


def _from_symbol(symbols):
    hits = tuple(SYMBOL_LABELS[item["label"]] for item in symbols if item.get("label") in SYMBOL_LABELS)
    return _SYM[len(hits) > 0](hits)


def _sym_hit(hits):
    return {"value": hits[0], "source": "symbol", "confidence": 0.98}


def _prior(_payload=None):
    return {"value": "third_angle", "source": "regional_prior", "confidence": 0.2}


def _none(_hits=None):
    return None


_TEXT = {True: _text_hit, False: _none}
_SYM = {True: _sym_hit, False: _none}


def _bbox(frame):
    return tuple(map(float, frame["bbox"]))


def _id(frame, index):
    return frame.get("id") or f"view_{index}"


def _as_view(frame, index):
    x0, y0, x1, y1 = _bbox(frame)
    return {
        "id": _id(frame, index),
        "bbox": (x0, y0, x1, y1),
        "role": "front",
    }


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def _axis_of(a, b):
    ax0, ay0, ax1, ay1 = a["bbox"]
    bx0, by0, bx1, by1 = b["bbox"]
    x_ov = _overlap(ax0, ax1, bx0, bx1)
    y_ov = _overlap(ay0, ay1, by0, by1)
    return {True: "x", False: "y"}[x_ov >= y_ov]


def _center(view):
    x0, y0, x1, y1 = view["bbox"]
    return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


def _pair(a, b, method):
    axis = _axis_of(a, b)
    return {True: lambda: _stack(a, b, method), False: lambda: _side(a, b, method)}[axis == "x"]()


def _stack(a, b, method):
    ac, bc = _center(a), _center(b)
    upper, lower = {True: (a, b), False: (b, a)}[ac[1] < bc[1]]
    ru, rl = STACK_ROLES[method]
    return (
        {**upper, "role": ru, "shares_axis_with": lower["id"], "axis": "x"},
        {**lower, "role": rl, "shares_axis_with": upper["id"], "axis": "x"},
    )


def _side(a, b, method):
    ac, bc = _center(a), _center(b)
    left, right = {True: (a, b), False: (b, a)}[ac[0] < bc[0]]
    rl, rr = SIDE_ROLES[method]
    return (
        {**left, "role": rl, "shares_axis_with": right["id"], "axis": "y"},
        {**right, "role": rr, "shares_axis_with": left["id"], "axis": "y"},
    )


def _register(frames, method):
    items = tuple(_as_view(frame, index) for index, frame in enumerate(frames, 1))
    return {True: lambda: _pair(items[0], items[1], method), False: lambda: items}[len(items) >= 2]()


def _ends(span):
    return np.asarray(span["ends"] if isinstance(span, dict) else span[:2], dtype=float)


def _contains(view, point):
    x0, y0, x1, y1 = view["bbox"]
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1


def _host(span, views):
    named = span.get("view") if isinstance(span, dict) else None
    by_id = tuple(view for view in views if view["id"] == named)
    mid = _ends(span).mean(axis=0)
    by_box = tuple(view for view in views if _contains(view, mid))
    found = by_id or by_box
    return (found + (None,))[0]


def _one_xfer(span, views):
    host = _host(span, views)
    return _XFER[host is not None and bool(host.get("shares_axis_with"))](span, host)


def _emit_xfer(span, host):
    ends = _ends(span)
    return {
        "from": host["id"],
        "to": host["shares_axis_with"],
        "span": span.get("id") if isinstance(span, dict) else "span",
        "axis": "z",
        "value_px": float(np.linalg.norm(ends[1] - ends[0])),
        "value_mm": None,
    }


def _skip_xfer(_span=None, _host=None):
    return None


_XFER = {True: _emit_xfer, False: _skip_xfer}


def _transfers(views, spans):
    return tuple(filter(None, (_one_xfer(span, views) for span in spans)))


def measure(ocr_regions=(), frames=(), spans=(), symbols=()):
    candidates = tuple(
        filter(None, (_from_symbol(symbols), _from_text(ocr_regions), _prior()))
    )
    method = max(candidates, key=lambda item: item["confidence"])
    views = _register(frames, method["value"])
    return {
        "projection_method": method,
        "views": views,
        "transfers": _transfers(views, spans),
    }
