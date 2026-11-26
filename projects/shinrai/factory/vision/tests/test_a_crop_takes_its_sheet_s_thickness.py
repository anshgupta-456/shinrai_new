"""A part crop that read no thickness of its own takes the one its sheet's note states for its parts.

MEASURED 2026-11-26 on KS-452 page 1: `・t3.2 切板 (ミガキ) 穴は13φ` is written once above both plates and is in neither
crop; the plates shipped at 16 and 25 mm, two numbers of their dimension chains.
"""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path

import factory_pipeline as FP
import note_reread


def _plate(t: float, *, dims=(), meta=None) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 308, "height": 170}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
        "features": [],
        "dimensions": [{"type": "linear", "id": "t", "value": t, "target": "plate.t", "source": "vlm"}, *dims],
        "metadata": dict(meta or {}),
    }


def _run(ir, monkeypatch, note=None, cache=None):
    calls = []

    def fake(path, ask=None):
        calls.append(Path(path).name)
        return {"thickness_mm": 3.2} if note is None else note

    monkeypatch.setattr(note_reread, "read_size_note", fake)
    monkeypatch.setattr(note_reread, "note_reread_enabled", lambda: True)
    out = asyncio.run(FP._thickness_from_sheet_note(ir, sheet=Path("sheet.png"),
                                                    cache={} if cache is None else cache))
    return out, calls


def test_the_plate_takes_the_sheet_s_gauge(monkeypatch) -> None:
    out, calls = _run(_plate(16.0), monkeypatch)
    assert out["ops"][0]["height"] == 3.2 and calls == ["sheet.png"]
    t = [d for d in out["dimensions"] if d["target"] == "plate.t"]
    assert [d["value"] for d in t] == [3.2]
    assert out["metadata"]["size_note_reread"]["from"] == "sheet"
    assert [c["code"] for c in out["clarify"]] == ["thickness_from_size_note"]


def test_the_sheet_is_asked_once_for_all_its_parts(monkeypatch) -> None:
    cache: dict = {}
    _out, first = _run(_plate(16.0), monkeypatch, cache=cache)
    _out, second = _run(_plate(25.0), monkeypatch, cache=cache)
    assert first == ["sheet.png"] and second == []


def test_a_part_s_own_note_wins(monkeypatch) -> None:
    """4586-HT: each plate's crop holds its own `6ᵗ` / `4ᵗ`, read by the part's own note re-read."""
    ir = _plate(4.0, meta={"size_note_reread": {"thickness_mm": 4.0, "was": 25.0}})
    out, calls = _run(ir, monkeypatch)
    assert out is ir and calls == []


def test_a_gauge_the_text_printed_is_not_argued_with(monkeypatch) -> None:
    ir = _plate(2.3, dims=[{"type": "linear", "id": "ocr_thickness", "value": 2.3, "target": "thickness",
                            "source": "ocr_callout"}])
    out, _calls = _run(ir, monkeypatch)
    assert out is ir


def test_a_plate_already_at_the_sheet_s_gauge_is_left_alone(monkeypatch) -> None:
    """7013: the sheet note said 4.5 for a plate already at 4.5 -- no change, so no note to the operator."""
    ir = _plate(3.2)
    out, _calls = _run(ir, monkeypatch)
    assert out is ir


def test_an_unread_note_changes_nothing(monkeypatch) -> None:
    ir = _plate(16.0)
    out, _calls = _run(ir, monkeypatch, note={})
    assert out is ir


def test_a_formed_part_is_left_alone(monkeypatch) -> None:
    ir = _plate(16.0)
    ir["entities"] = [{"kind": "polygon", "id": "plate", "points": [[0, 0], [70, 0], [70, 3], [3, 3], [3, 60], [0, 60]]}]
    out, _calls = _run(ir, monkeypatch)
    assert out is ir


def test_the_input_is_not_changed(monkeypatch) -> None:
    ir = _plate(16.0)
    before = copy.deepcopy(ir)
    _run(ir, monkeypatch)
    assert ir == before


def test_the_child_loop_asks_only_for_crops() -> None:
    src = Path(FP.__file__).read_text(encoding="utf-8")
    assert "if page_img in _crop_on:" in src and "_thickness_from_sheet_note(" in src


def _chamfered(t: float, *, ours: bool) -> dict:
    ir = _plate(t)
    ir["entities"] = [{"kind": "polygon", "id": "plate", "points": [[90, 110], [0, 110], [0, 0], [110, 0], [110, 90]]}]
    if ours:
        ir["metadata"]["plate_from_chains"] = {"outline": "polygon", "to": [110.0, 110.0]}
    return ir


def test_a_cut_corner_plate_takes_the_sheet_s_gauge_too(monkeypatch) -> None:
    """normaldrawing_2 ③: a chamfered plate the chain lane built as a polygon, its sheet note t3.2."""
    out, calls = _run(_chamfered(1.0, ours=True), monkeypatch)
    assert out["ops"][0]["height"] == 3.2 and calls == ["sheet.png"]


def test_a_polygon_that_is_a_bent_section_is_left_alone(monkeypatch) -> None:
    """A polygon the chain lane did not build is a section, whose extrude is a length (KS-452's 2582 mm bars)."""
    ir = _chamfered(2582.0, ours=False)
    out, calls = _run(ir, monkeypatch)
    assert out is ir and calls == []
