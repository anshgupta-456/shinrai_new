"""§11.7 `flat.dxf` — the blank the laser actually cuts.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This is the one deliverable the shop floor consumes directly, and it was
empty — not unimplemented, DEPENDENCY-BLOCKED: `ezdxf` was not installed
and is not in `pyproject`, so the artifact slot returned `()` forever
while the tests passed on the fail-soft path.

Bend lines go on their own `BEND` layer because that is the shop
convention §11.7 names: the laser cuts the profile layer and ignores
BEND, while the press brake operator reads BEND and ignores the rest.

**A bend with no position is not drawn.** `sheetmetal` returns bends
carrying angle, radius and allowance but no location along the blank, and
a bend line drawn at a guessed position is worse than an absent one — the
operator would fold there. It is counted in `bends_without_position`
instead, so the omission is visible rather than silent.

Missing `ezdxf` still yields `()`, the same shape as every other absent
producer in this tree.
"""
from __future__ import annotations

OUTLINE_LAYER = "OUTLINE"
CUT_LAYER = "CUT"
BEND_LAYER = "BEND"


def _blank_size(ir_body, sheet):
    features = tuple((ir_body or {}).get("features") or ())
    outline = tuple(item for item in features if item.get("feature_type") == "outline")
    params = (outline + ({"params": {}},))[0].get("params") or {}
    height = float(params.get("height_mm") or params.get("YL") or 0.0)
    flat = sheet.get("flat_length_mm")
    stated = float(params.get("width_mm") or params.get("XL") or 0.0)
    length = {True: lambda: float(flat), False: lambda: stated}[
        flat is not None and float(flat) > 0.0
    ]()
    return length, height


def _round_features(ir_body):
    kinds = {"hole", "hole_pattern", "thread", "semicircular_notch"}
    return tuple(
        item
        for item in ((ir_body or {}).get("features") or ())
        if item.get("feature_type") in kinds
        and float((item.get("params") or {}).get("diameter_mm") or 0.0) > 0.0
    )


def _box_features(ir_body):
    kinds = {"cutout", "slot"}
    return tuple(
        item
        for item in ((ir_body or {}).get("features") or ())
        if item.get("feature_type") in kinds
    )


def _centres(params):
    """A linear pattern is `count` copies pitched along X from the offset —
    the same reading `cam.py` gives the identical params."""
    count = max(int(params.get("count") or 1), 1)
    pitch = float(params.get("pitch_mm") or 0.0)
    x0 = float(params.get("offset_x_mm") or 0.0)
    y0 = float(params.get("offset_y_mm") or 0.0)
    return tuple((x0 + index * pitch, y0) for index in range(count))


def _draw_round(msp, item):
    params = item.get("params") or {}
    radius = float(params["diameter_mm"]) / 2.0
    for centre in _centres(params):
        msp.add_circle(centre, radius, dxfattribs={"layer": CUT_LAYER})


def _draw_box(msp, item):
    params = item.get("params") or {}
    width = float(params.get("width_mm") or params.get("XL") or 0.0)
    height = float(params.get("height_mm") or params.get("YL") or 0.0)
    for cx, cy in _centres(params):
        msp.add_lwpolyline(
            (
                (cx - width / 2.0, cy - height / 2.0),
                (cx + width / 2.0, cy - height / 2.0),
                (cx + width / 2.0, cy + height / 2.0),
                (cx - width / 2.0, cy + height / 2.0),
            ),
            close=True,
            dxfattribs={"layer": CUT_LAYER},
        )


def _positioned(bends):
    return tuple(
        item for item in bends if (item.get("position_mm") is not None)
    )


def _build(ir_body, sheet):
    import ezdxf

    doc = ezdxf.new("R2010")
    for name in (OUTLINE_LAYER, CUT_LAYER, BEND_LAYER):
        doc.layers.add(name)
    msp = doc.modelspace()
    length, height = _blank_size(ir_body, sheet)
    msp.add_lwpolyline(
        ((0.0, 0.0), (length, 0.0), (length, height), (0.0, height)),
        close=True,
        dxfattribs={"layer": OUTLINE_LAYER},
    )
    for item in _round_features(ir_body):
        _draw_round(msp, item)
    for item in _box_features(ir_body):
        _draw_box(msp, item)
    bends = tuple(sheet.get("bends") or ())
    placed = _positioned(bends)
    for bend in placed:
        x = float(bend["position_mm"])
        msp.add_line((x, 0.0), (x, height), dxfattribs={"layer": BEND_LAYER})
    return {
        "doc": doc,
        "blank_mm": (length, height),
        "bend_lines": len(placed),
        "bends_without_position": len(bends) - len(placed),
    }


def _absent(_ir, _sheet):
    return ()


def _present(ir_body, sheet):
    return _build(ir_body, sheet)


def _has_ezdxf():
    try:
        import ezdxf  # noqa: F401

        return True
    except ImportError:
        return False


_FLAT = {True: _present, False: _absent}


def flat_dxf(ir=None, sheetmetal=None, **_k):
    return _FLAT[_has_ezdxf()](ir or {}, sheetmetal or {})


def write(result, path):
    """Absent ezdxf means no file, not a broken one."""
    return {True: lambda: _write(result, path), False: lambda: None}[
        isinstance(result, dict) and "doc" in result
    ]()


def _write(result, path):
    result["doc"].saveas(path)
    return path


__all__ = ["flat_dxf", "write", "OUTLINE_LAYER", "CUT_LAYER", "BEND_LAYER"]
