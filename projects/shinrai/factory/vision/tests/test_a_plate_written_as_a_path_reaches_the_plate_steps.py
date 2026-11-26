"""A plate the model wrote as a four-line path still reaches every plate step.

MEASURED 2026-11-26 on 182-260302-1823-NAM page 1, run on 192.168.30.53: the model wrote the 80 x 80 flange
plate as a closed `path` of four lines (on 192.168.30.206 it writes a `rect`), the log said "plate-from-page:
not a lone flat plate (['path'], ['extrude'])", and the stated-hole search, the hole marks and the corner radii
never ran: the plate shipped with 3 of its 7 holes missing and square corners.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bend_look as BL  # noqa: E402
import factory_pipeline as FP  # noqa: E402


def _square_as_path() -> dict:
    return {"units": "mm", "view": "front",
            "entities": [{"kind": "path", "id": "p1_outline", "start": [0.0, 0.0], "closed": True, "segments": [
                {"kind": "line", "to": [80.0, 0.0]}, {"kind": "line", "to": [80.0, 80.0]},
                {"kind": "line", "to": [0.0, 80.0]}, {"kind": "line", "to": [0.0, 0.0]}]}],
            "ops": [{"kind": "extrude", "profile": "p1_outline", "height": 8.0, "op": "add"}],
            "features": [{"kind": "hole", "id": "h1", "center": [40.0, 40.0], "diameter": 12.0}],
            "dimensions": [], "clarify": [], "metadata": {}}


@pytest.fixture()
def page(tmp_path):
    out = tmp_path / "p.png"
    cv2.imwrite(str(out), np.full((200, 300), 255, dtype=np.uint8))
    return out


def test_the_plate_steps_run_on_a_plate_written_as_a_path(monkeypatch, page) -> None:
    seen: list = []

    async def callouts(png):
        return {}

    def stated(ir, **_kw):
        seen.append([e.get("kind") for e in ir.get("entities") or []])
        return ir

    monkeypatch.setattr(BL, "ask_callouts", callouts)
    monkeypatch.setattr(FP, "_apply_extent_and_stated_holes", stated)
    out = asyncio.run(FP._read_plate_from_page(_square_as_path(), page=page, text="φ12 4-φ5"))
    assert seen == [["rect"]]
    assert out["entities"][0]["kind"] == "rect" and out["entities"][0]["width"] == 80.0


def test_the_bend_look_sees_a_plate_written_as_a_path_as_a_plate(monkeypatch, page) -> None:
    asked: list = []

    async def structure(png):
        asked.append(png)
        return None

    async def no_section(png):
        return None

    monkeypatch.setattr(BL, "ask_bend_structure", structure)
    monkeypatch.setattr(BL, "ask_section", no_section)
    asyncio.run(FP._bend_from_look(_square_as_path(), page=page, text="t3.2 L曲げ"))
    assert len(asked) == 1                 # treated as a flat plate and asked about its flanges
