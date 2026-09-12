"""Constraint graph from OCR + engineering parse results.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions
from factory_kernel.hole_pattern import parse_hole_pattern


@dataclass
class ConstraintEdge:
    """Relational constraint between two node values.

    edge types: parallel, perpendicular, equal_length, concentric,
    distance_between, offset_from, pitch, angle_between, hole_pattern
    """

    kind: str
    a: float
    b: float
    value: float | None = None
    unit: str | None = None
    source: str = ""


@dataclass
class ConstraintNode:
    kind: str
    value: float
    unit: str | None
    source: str
    region_id: str | None = None
    page: int = 1
    bbox: list[float] | None = None
    view_id: str | None = None


@dataclass
class ConstraintGraph:
    part_family: str
    nodes: list[ConstraintNode] = field(default_factory=list)
    edges: list[ConstraintEdge] = field(default_factory=list)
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

    def distinct_linear_candidates(self) -> list[float]:
        """Return linear candidates grouped within 0.6 mm tolerance (common plates)."""
        vals = sorted({n.value for n in self.nodes if n.kind == "linear"}, reverse=True)
        if not vals:
            return []
        groups: list[list[float]] = []
        for v in vals:
            if not groups:
                groups.append([v])
                continue
            if abs(groups[-1][0] - v) <= 0.6:
                groups[-1].append(v)
            else:
                groups.append([v])
        return [g[0] for g in groups]

    def to_metadata(self) -> dict[str, Any]:
        return {
            "part_family": self.part_family,
            "nodes": [
                {
                    "kind": n.kind,
                    "value": n.value,
                    "unit": n.unit,
                    "source": n.source,
                    "region_id": n.region_id,
                    "page": n.page,
                    "bbox": n.bbox,
                    "view_id": n.view_id,
                }
                for n in self.nodes
            ],
            "edges": [
                {
                    "kind": e.kind,
                    "a": e.a,
                    "b": e.b,
                    "value": e.value,
                    "unit": e.unit,
                    "source": e.source,
                }
                for e in self.edges
            ],
            "unresolved": list(self.unresolved),
            "confidence": self.confidence,
            "expected_hole_count": self.expected_hole_count,
            "metadata": self.metadata,
        }


_MULTI_FEATURE = re.compile(
    r"(\d+)\s*[-xX×]\s*(?:[øØΦφ]|M\d|R\d+)",
)
_RE_WXH = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm|in|\"|″)?",
    re.IGNORECASE,
)
_RE_PITCH = re.compile(
    r"(?:ピッチ|pitch|P)\s*[:＝=]?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_OFFSET = re.compile(
    r"(?:C\s*=\s*|辺から|edge\s*from|offset)\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_RE_EQUAL_HOLES = re.compile(
    r"(?:等間隔|equal\s*pitch|eq\s*spacing)",
    re.IGNORECASE,
)


def _expected_holes(ocr_text: str) -> int:
    """How many holes the sheet STATES -- asked through the one counter that decides.

    This was a THIRD copy of "sum the n- callouts", and it had learned neither rule the
    other two carry: a callout is a STATEMENT about the part rather than an occurrence in
    a string, and a radius is not a hole. The doc lane writes a structured section and
    then glosses it, so `4-M8` and `4-M5` appear on several lines each.

    MEASURED 2026-09-12 on an 80 x 80 flange: this returned 12 where
    `verify._expected_feature_count` and `feature_cap.expected_hole_count` both returned
    8, and `_repair_hole_count` -- which exists to satisfy the VERIFIER's count -- laid
    out twelve holes in a row to meet a number the verifier never asked for.

    `feature_cap.expected_hole_count` records the same fix for the second copy ("asked
    here through the same helpers so the two counters cannot drift apart again"); this is
    the third, and now there is one. Deferred import: `verify` is a heavier module and
    imports nothing from here, so the dependency only runs one way.
    """
    from factory_kernel.verify import _expected_feature_count

    return _expected_feature_count(ocr_text or "")


def _build_edges(
    nodes: list[ConstraintNode], ocr_text: str, expected_holes: int, linears: list[float]
) -> list[ConstraintEdge]:
    """Heuristic relational edges from OCR labels and dimension nodes."""
    edges: list[ConstraintEdge] = []
    diameters = sorted({n.value for n in nodes if n.kind == "diameter"})
    hole_dias = [d for d in diameters if 0.8 <= d <= 50]
    thicknesses = [n.value for n in nodes if n.kind == "thickness"]

    # Equal-hole-diameter edge (e.g. 4-φ7 means 4 holes all same diameter)
    if len(hole_dias) >= 1 and expected_holes >= 2:
        edges.append(
            ConstraintEdge(
                kind="equal_diameter",
                a=hole_dias[0],
                b=hole_dias[0],
                value=expected_holes,
                source="hole_callout",
            )
        )

    # Pitch / equal-spacing edges
    pitch_match = _RE_PITCH.search(ocr_text or "")
    if pitch_match and len(hole_dias) >= 1:
        edges.append(
            ConstraintEdge(
                kind="pitch",
                a=hole_dias[0],
                b=hole_dias[0],
                value=float(pitch_match.group(1)),
                unit="mm",
                source="pitch_callout",
            )
        )
    elif _RE_EQUAL_HOLES.search(ocr_text or "") and len(hole_dias) >= 1:
        edges.append(
            ConstraintEdge(
                kind="pitch",
                a=hole_dias[0],
                b=hole_dias[0],
                value=None,
                unit="mm",
                source="equal_spacing_note",
            )
        )

    # Hole-to-edge offset (first hole from nearest edge)
    offset_match = _RE_OFFSET.search(ocr_text or "")
    if offset_match and linears and hole_dias:
        edges.append(
            ConstraintEdge(
                kind="offset_from",
                a=hole_dias[0],
                b=linears[0] if linears else 0,
                value=float(offset_match.group(1)),
                unit="mm",
                source="offset_callout",
            )
        )

    # Plate thickness relates to the smallest linear dimension (edge case: t often near width)
    if thicknesses and linears:
        edges.append(
            ConstraintEdge(
                kind="thickness_to_part",
                a=thicknesses[0],
                b=linears[-1] if linears[-1] < thicknesses[0] * 5 else linears[0],
                source="thickness_node",
            )
        )

    return edges


def build_constraint_graph(
    ocr_text: str,
    *,
    part_family: str = "unknown",
    bend: dict[str, Any] | None = None,
    parsed_dimensions: list[Any] | None = None,
    drawn_holes: int = 0,
) -> ConstraintGraph:
    """Build a constraint graph from OCR labels and parse metadata.

    ``drawn_holes`` is how many holes the ink lane placed from the sheet's own drawing
    (``ink_holes``). A pattern the TEXT cannot place — no pitch, no offset — is not
    unresolved when the sheet drew it; those codes are replaced by a note, and CAD
    planning is not blocked on a number the draughtsman never wrote.
    """
    dims = parse_ocr_dimensions(ocr_text)
    source_dims = parsed_dimensions if parsed_dimensions is not None else dims
    nodes = [
        ConstraintNode(
            kind=d.kind,
            value=d.value,
            unit=d.unit,
            source=d.source,
            region_id=getattr(d, "region_id", None),
            page=max(1, int(getattr(d, "page", 1) or 1)),
            bbox=getattr(d, "bbox", None),
            view_id=getattr(d, "view_id", None),
        )
        for d in source_dims
    ]
    unresolved: list[str] = []
    linears = sorted({d.value for d in dims if d.kind == "linear"}, reverse=True)

    confidence = 0.35
    family = part_family or "unknown"
    expected_holes = _expected_holes(ocr_text)
    hole_pattern = parse_hole_pattern(ocr_text)
    if hole_pattern.count:
        expected_holes = hole_pattern.count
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

    elif family in ("hopper", "tray"):
        if len(linears) >= 3 and (graph_t := next((d.value for d in dims if d.kind == "thickness"), None)):
            confidence = 0.74
        else:
            unresolved.append(f"{family}_constraints_missing")
            confidence = 0.4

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

    elif family in ("disk", "flange"):
        profile = [d.value for d in dims if d.kind == "diameter" and d.value > 50]
        if not profile:
            profile = sorted({d.value for d in dims if d.kind == "diameter"}, reverse=True)[:1]
        if profile:
            confidence = 0.8
            if any(d.kind == "thickness" for d in dims) or harvest_sheet_thickness(ocr_text or "") is not None:
                confidence += 0.06
            if expected_holes >= 2 and (hole_dias or hole_pattern.diameter):
                confidence = min(1.0, confidence + 0.1)
            if hole_pattern.pcd or len(profile) >= 2:
                confidence = min(1.0, confidence + 0.04)
        else:
            unresolved.append("disk_diameter_missing")
            confidence = 0.4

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

    edges = _build_edges(nodes, ocr_text, expected_holes, linears)
    placed_by_ink = drawn_holes >= 1
    if hole_pattern.count and not hole_pattern.pcd and not hole_pattern.coordinates and not placed_by_ink:
        if hole_pattern.cols > 1 and hole_pattern.pitch_x is None:
            unresolved.append("hole_pitch_x_missing")
        if hole_pattern.rows > 1 and hole_pattern.pitch_y is None:
            unresolved.append("hole_pitch_y_missing")
        if hole_pattern.offset_x is None and not hole_pattern.centered_x:
            unresolved.append("hole_offset_x_missing")
        if hole_pattern.offset_y is None and not hole_pattern.centered_y:
            unresolved.append("hole_offset_y_missing")

    return ConstraintGraph(
        part_family=family,
        nodes=nodes,
        edges=edges,
        unresolved=unresolved,
        confidence=round(min(1.0, max(0.0, confidence)), 3),
        expected_hole_count=expected_holes,
        metadata={
            **({"bend": bend} if bend else {}),
            **({"hole_positions_from_ink": drawn_holes} if placed_by_ink else {}),
            "hole_pattern": {
                "diameter": hole_pattern.diameter,
                "count": hole_pattern.count,
                "rows": hole_pattern.rows,
                "cols": hole_pattern.cols,
                "pitch_x": hole_pattern.pitch_x,
                "pitch_y": hole_pattern.pitch_y,
                "offset_x": hole_pattern.offset_x,
                "offset_y": hole_pattern.offset_y,
                "centered_x": hole_pattern.centered_x,
                "centered_y": hole_pattern.centered_y,
                "coordinates": hole_pattern.coordinates,
                "evidence": hole_pattern.evidence,
            },
        },
    )
