"""A hole callout is not evidence of a disk, and an inferred P.C.D. is not a reading.

Audit 2026-09-24, finding E1. Three sites promoted an UNKNOWN part family to `disk` on any
`n-φ` count >= 2 -- at the API, the VLM route never writes `metadata.part_family`, so that
was every VLM job -- and `repair_disk_bolts_from_ocr` accepted any IR carrying one circle
entity. A 150 x 150 plate with corner holes and `4-φ11` therefore received a bolt circle at
0.8 x its width, its holes labelled `read`, the `hole_position` and `pcd_inferred` flags
deleted, and `vision_degraded` popped.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from engineering_parser.cv_live import (  # noqa: E402
    disk_outline_present,
    family_for_bolt_repair,
    repair_disk_bolts_from_ocr,
)
from factory_kernel.standing_notes import standing_notes  # noqa: E402

TEXT = "4-φ11\nt3.2\n"


def _plate() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 150.0, "height": 150.0}],
        "features": [{"kind": "hole", "id": "h1", "center": [75.0, 75.0], "diameter": 11.0,
                      "position_source": "midline_default"}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "clarify": [{"code": "hole_position", "message_en": "laid out", "message_ja": "仮配置"}],
        "metadata": {"ocr_text": TEXT},
    }


def _disk() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": 150.0}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 3.2}],
        "clarify": [],
        "metadata": {"ocr_text": TEXT},
    }


def test_a_plate_with_a_hole_count_is_not_a_disk() -> None:
    assert not disk_outline_present(_plate())
    assert family_for_bolt_repair("unknown", _plate(), TEXT) == "unknown"


def test_a_plate_with_an_inner_circle_is_still_not_a_disk() -> None:
    ir = _plate()
    ir["entities"].append({"kind": "circle", "id": "c1", "center": [75, 75], "diameter": 20})
    assert not disk_outline_present(ir)


def test_a_disk_outline_with_a_hole_count_is_a_disk() -> None:
    assert disk_outline_present(_disk())
    assert family_for_bolt_repair("unknown", _disk(), TEXT) == "disk"
    assert family_for_bolt_repair("plate", _disk(), TEXT) == "plate", "a named family is kept"


def test_the_repair_leaves_a_plate_alone() -> None:
    out, meta = repair_disk_bolts_from_ocr(_plate(), TEXT, part_family="unknown")
    assert meta.get("ocr_bolt_repair") is False
    assert out["features"][0]["position_source"] == "midline_default"


def test_an_inferred_pcd_places_holes_that_say_so() -> None:
    out, meta = repair_disk_bolts_from_ocr(_disk(), TEXT, part_family="disk")
    assert meta.get("ocr_bolt_repair") is True, meta
    assert meta.get("ocr_bolt_pcd_source") == "0.8od"
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 4
    assert {h["position_source"] for h in holes} == {"callout_layout"}
    codes = [n["code"] for n in standing_notes(out)]
    assert "pcd_inferred" in codes and "hole_position" in codes, codes


def test_a_printed_pcd_places_holes_that_are_read() -> None:
    text = "4-φ11 P.C.D 120\nt3.2\n"
    ir = _disk()
    ir["metadata"]["ocr_text"] = text
    out, meta = repair_disk_bolts_from_ocr(ir, text, part_family="disk")
    assert meta.get("ocr_bolt_repair") is True, meta
    assert "ocr_bolt_pcd_source" not in meta
    assert {h["position_source"] for h in out["features"] if h.get("kind") == "hole"} == {"read"}
