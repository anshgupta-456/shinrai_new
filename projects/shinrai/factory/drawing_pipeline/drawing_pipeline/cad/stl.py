"""§11.7 `model.stl` — cockpit mesh from the kept OCCT solid.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The cockpit still consumes STL / PNG the way the OpenSCAD preview path
always did. The mesh is the B-rep already sitting on the solid row —
ASCII STL, or `()` when there is no body. Never a zero-byte file.
"""
from __future__ import annotations

from drawing_pipeline.cad.step import _shape_of


def model_stl(cad=None, path=None, **_k):
    shape = _shape_of(cad or {})
    return _STL[shape is not None](shape, path)


def _persist(shape, path):
    import cadquery as cq
    from pathlib import Path

    dest = Path(path)
    body = {True: lambda: cq.Shape.cast(shape.wrapped), False: lambda: cq.Shape.cast(shape)}[hasattr(shape, "wrapped")]()
    cq.exporters.export(body, str(dest))
    raw = dest.read_bytes()
    return {"path": str(dest), "ok": dest.exists() and len(raw) > 80, "stl": raw}


def _tmp(shape, _path):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "model.stl"
        blob = _persist(shape, dest)
    return {"ok": blob["ok"], "stl": blob["stl"]}


def _write(shape, path):
    from pathlib import Path

    dest = {True: lambda: Path(path), False: lambda: None}[path is not None]()
    return {True: lambda: _persist(shape, dest), False: lambda: _tmp(shape, None)}[dest is not None]()


def _guarded(shape, path):
    try:
        return _write(shape, path)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:120]}


_STL = {True: _guarded, False: lambda _s, _p: ()}

__all__ = ["model_stl"]
