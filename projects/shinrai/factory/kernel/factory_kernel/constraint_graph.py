"""Constraint graph from OCR + engineering parse results.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from factory_kernel.merge import parse_ocr_dimensions


@dataclass
class ConstraintNode:
    kind: str
    value: float
    unit: str | None
    source: str


@dataclass
class ConstraintGraph:
    part_family: str
    nodes: list[ConstraintNode] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    confidence: float = 0.0
    expected_hole_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def linear_values(self) -> list[float]:
        return sorted({n.value for n in self.nodes if n.kind == "linear"}, reverse=True)

    def thickness(self) -> float | None:
        vals = [n.value for n in self.nodes if n.kind == "thickness"]
        return vals[0] if vals else None

    def diameters(self) -> list[float]:
        return sorted({n.value for n in self.nodes if n.kind == "diameter"})


_MULTI_FEATURE = re.compile(
    r"(\d+)\s*[-xX×]\s*(?:[øØΦφ]|M\d|R\d+)",
)
_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)


def _expected_holes(ocr_text: str) -> int:
    total = 0
    for m in _MULTI_FEATURE.finditer(ocr_text or ""):
        try:
            n = int(m.group(1))
        except (TypeError, ValueError):
            continue
        if 2 <= n <= 64:
            total += n
    return total


def build_constraint_graph(
    ocr_text: str,
    *,
    part_family: str = "unknown",
    bend: dict[str, Any] | None = None,
) -> ConstraintGraph:
    """Build a constraint graph from OCR labels and parse metadata."""
    dims = parse_ocr_dimensions(ocr_text)
    nodes = [
        ConstraintNode(kind=d.kind, value=d.value, unit=d.unit, source=d.source) for d in dims
    ]
    unresolved: list[str] = []
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)

    confidence = 0.35
    family = part_family or "unknown"
    expected_holes = _expected_holes(ocr_text)
    hole_dias = [d.value for d in dims if d.kind == "diameter" and 0.8 <= d.value <= 50]

    if family == "shaft":
        diameters = [d.value for d in dims if d.kind == "diameter"]
        if len(diameters) >= 2 and linears:
            confidence = 0.82
        else:
            unresolved.append("shaft_dims_incomplete")
            confidence = 0.45

    elif family in ("sheet_metal_bend", "l_profile"):
        if bend and bend.get("leg_a") and bend.get("leg_b"):
            confidence = 0.78
        elif len(linears) >= 2:
            confidence = 0.68
        else:
            unresolved.append("bend_legs_missing")
            confidence = 0.42

    elif family == "plate":
        if len(linears) >= 2 or _RE_WXH.search(ocr_text or ""):
            confidence = 0.78
            thickness = [d.value for d in dims if d.kind == "thickness"]
            if thickness:
                confidence += 0.08
            if expected_holes >= 1 and hole_dias:
                confidence = min(1.0, confidence + 0.12)
        elif len(linears) == 1:
            confidence = 0.55
            unresolved.append("second_linear_missing")
        else:
            unresolved.append("plate_dims_missing")
            confidence = 0.38

    elif family == "multi_part_sheet":
        unresolved.append("multi_part_selection_required")
        confidence = 0.25

    else:
        if len(linears) >= 2:
            confidence = 0.58
            family = "plate"
        else:
            unresolved.append("part_family_unknown")

    if expected_holes >= 2 and hole_dias:
        confidence = min(1.0, confidence + 0.1)
    elif expected_holes >= 2 and not hole_dias:
        unresolved.append("hole_diameter_missing")
        confidence = max(0.2, confidence - 0.15)

    return ConstraintGraph(
        part_family=family,
        nodes=nodes,
        unresolved=unresolved,
        confidence=round(min(1.0, max(0.0, confidence)), 3),
        expected_hole_count=expected_holes,
        metadata={"bend": bend} if bend else {},
    )
