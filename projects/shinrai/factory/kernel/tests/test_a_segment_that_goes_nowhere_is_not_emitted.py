"""A path segment that goes nowhere is not written into the STEP build script.

MEASURED 2026-09-25 in the full-corpus sweep: 233-260519-9689-TN-YO's outline repeated
(685, 80) and 179-260302-3634-FD's repeated (320, 178) sixty times. OpenCascade refuses a
zero-length line (`BRep_API: command not done`), so both jobs shipped
`step_compile_unavailable` -- no STEP at all -- over points that add nothing.
"""
from __future__ import annotations

import re

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.ir import parse_sketch_ir


def _ir(segments: list[dict]) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
                      "segments": segments}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 6.0}],
    }


def _vertices(script: str) -> list[tuple[float, float]]:
    """Every point the outline's wire visits, in order, as the build script writes it."""
    chain = script[script.index(".moveTo("):]
    chain = chain[: chain.index(".close()")]
    return [(float(a), float(b)) for a, b in re.findall(r"(?:moveTo|lineTo)\(([-\d.e]+), ([-\d.e]+)\)", chain)]


def test_repeated_points_are_not_written() -> None:
    segments = [
        {"kind": "line", "to": [325.0, 0.0]},
        {"kind": "line", "to": [325.0, 80.0]},
        {"kind": "line", "to": [325.0, 80.0]},              # 233-9689-TN-YO
        {"kind": "line", "to": [0.0, 80.0]},
        *[{"kind": "line", "to": [0.0, 80.0]} for _ in range(5)],   # 179-FD, shortened
    ]
    parsed = parse_sketch_ir(_ir(segments))
    assert parsed.ir is not None
    points = _vertices(emit_cadquery(parsed.ir))
    assert all(a != b for a, b in zip(points, points[1:])), points
    assert points == [(0.0, 0.0), (325.0, 0.0), (325.0, 80.0), (0.0, 80.0)]


def test_a_real_short_edge_is_kept() -> None:
    segments = [
        {"kind": "line", "to": [100.0, 0.0]},
        {"kind": "line", "to": [100.0, 0.5]},
        {"kind": "line", "to": [100.0, 50.0]},
        {"kind": "line", "to": [0.0, 50.0]},
    ]
    points = _vertices(emit_cadquery(parse_sketch_ir(_ir(segments)).ir))
    assert (100.0, 0.5) in points
