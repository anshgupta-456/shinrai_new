"""§11.7 `document.step` — every part placed in a nest, never an assembly.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

N parts sit side by side with a gap. No mate, no coincidence, no invented
constraint between them. Quantity does not duplicate a plate: four of the
same part is still one nest instance. No solid is `()`.
"""
from __future__ import annotations

from drawing_pipeline.cad.step import _shape_of, model_step

GAP_MM = 10.0


def nest_step(items=None, path=None, **_k):
    rows = tuple(items or ())
    shapes = tuple((index, row, _shape_of(row.get("cad") or {})) for index, row in enumerate(rows))
    kept = tuple(item for item in shapes if item[2] is not None)
    return {True: lambda: _compound(rows, kept, path), False: lambda: ()}[len(kept) > 0]()


def _width(row):
    return float(row.get("width_mm") or 0.0)


def _height(row):
    return float(row.get("height_mm") or 0.0)


def _dx(index, rows):
    widths = tuple(_width(row) for row in rows)
    cursor = sum(widths[:index]) + GAP_MM * index
    return cursor + widths[index] / 2.0


def _span(rows):
    widths = tuple(_width(row) for row in rows)
    heights = tuple(_height(row) or 0.0 for row in rows)
    span_x = sum(widths) + GAP_MM * max(len(rows) - 1, 0)
    span_y = {True: lambda: max(heights), False: lambda: 0.0}[len(heights) > 0]()
    return (span_x, span_y)


def _move(shape, dx):
    import cadquery as cq

    body = {True: lambda: cq.Shape.cast(shape.wrapped), False: lambda: cq.Shape.cast(shape)}[hasattr(shape, "wrapped")]()
    return body.translate((dx, 0.0, 0.0))


def _compound(rows, kept, path):
    try:
        return _fuse(rows, kept, path)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:120]}


def _fuse(rows, kept, path):
    import cadquery as cq

    moved = tuple(_move(shape, _dx(index, rows)) for index, _row, shape in kept)
    compound = cq.Compound.makeCompound(list(moved))
    blob = model_step(cad={"solids": ({"solid": True, "shape": compound},)}, path=path)
    extra = {
        True: lambda: {
            **blob,
            "placed": tuple(row.get("part_id") for _index, row, _shape in kept),
            "span_mm": _span(rows),
        },
        False: lambda: (),
    }[isinstance(blob, dict)]()
    return extra


__all__ = ["nest_step", "GAP_MM"]
