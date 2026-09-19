"""§11.7 `model.step` — AP242 B-rep, the artifact that validates the records.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The slot was empty because no kernel was installed. OCCT is present now and
§11.5's round-trip already proves it can write and re-read a solid, so the
deliverable is the same writer pointed at a real path — or, when deliver
has no job directory, at an in-memory AP242 text.

Absent OCCT or an unbuilt solid is `()`, the same shape as every other
missing producer here — never a zero-byte file that reads as success.
"""
from __future__ import annotations


def _wrapped(shape):
    import cadquery as cq

    body = {True: lambda: cq.Shape.cast(shape.wrapped), False: lambda: cq.Shape.cast(shape)}[hasattr(shape, "wrapped")]()
    return body.wrapped


def _shape_of(cad):
    rows = {True: lambda: tuple(cad.get("solids") or ()), False: lambda: ()}[isinstance(cad, dict)]()
    shapes = tuple(row.get("shape") for row in rows if row.get("shape") is not None)
    return {True: lambda: _wrapped(shapes[0]), False: lambda: None}[len(shapes) > 0]()


def _writer(shape):
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    writer.Transfer(shape, STEPControl_AsIs)
    return writer


def _persist(writer, path):
    from pathlib import Path

    from OCP.IFSelect import IFSelect_RetDone

    dest = str(path)
    ok = writer.Write(dest) == IFSelect_RetDone
    return {
        "path": dest,
        "ok": ok,
        "schema": "AP242",
        "step": Path(dest).read_text(encoding="utf-8", errors="replace"),
    }


def _tmp(writer):
    import tempfile
    from pathlib import Path

    from OCP.IFSelect import IFSelect_RetDone

    with tempfile.TemporaryDirectory() as tmp:
        dest = str(Path(tmp) / "model.step")
        ok = writer.Write(dest) == IFSelect_RetDone
        text = Path(dest).read_text(encoding="utf-8", errors="replace")
    return {"ok": ok, "schema": "AP242", "step": text}


def _write(shape, path):
    writer = _writer(shape)
    return {True: lambda: _persist(writer, path), False: lambda: _tmp(writer)}[path is not None]()


def _guarded(shape, path):
    try:
        return _write(shape, path)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:120]}


_STEP = {True: _guarded, False: lambda _s, _p: ()}


def model_step(cad=None, path=None, **_k):
    shape = _shape_of(cad or {})
    return _STEP[shape is not None](shape, path)


__all__ = ["model_step"]
