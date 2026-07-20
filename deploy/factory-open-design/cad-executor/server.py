"""Deterministic Factory CAD executor.

The Factory genius may author only the constrained JSON feature request accepted
here.  It cannot supply Python, shell, file paths, or exporter options.  Every
execution additionally requires a hash-bound approval from the isolated Factory
credential authority.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import math
import os
import re
import tempfile
import threading
from collections import defaultdict, deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MAX_BODY_BYTES = 262_144
MAX_CAD_REQUEST_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_PREVIEW_BYTES = 2 * 1024 * 1024
TEXT_TO_CAD_VERSION = "0.3.9"
SHINRAI_CAD_VALIDATOR_CAPSULE_SHA256 = "sha256:5dbb2fab5bc320d5e4cf3bf0057a5f74447122e412a90d1c8dcc14bec1a2c7cb"
SHINRAI_CAD_LEGAL_RECORD_SHA256 = "sha256:5fac4477477093107f0ea2bc5c5dd2410767a4a767e745b6c9ae7e0999604b25"
SHINRAI_CAD_RUNTIME_LOCK_SHA256 = "sha256:2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc"
CAD_KERNEL_LOCK = threading.Lock()
CAD_REQUEST_KEYS = {
    "schemaVersion", "units", "partName", "geometry", "evidence", "assumptions", "unresolvedDecisions",
}
CAD_GEOMETRY_KEYS = {"kind", "depth", "outer", "holes"}
VISIBLE_HOLE_OMISSION = re.compile(
    r"(?:exclude|omit|ignore|除外)[^\n]{0,80}(?:holes?|穴|孔|キリ)"
    r"|(?:holes?|穴|孔|キリ)[^\n]{0,80}(?:exclude|omit|ignore|除外)",
    re.IGNORECASE,
)


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def decode_canonical_request(body: object) -> tuple[object, str]:
    """Hash the daemon's exact canonical bytes; never reserialize across languages."""
    if not isinstance(body, dict):
        raise ValueError("request body must be an object")
    canonical_base64 = body.get("requestCanonicalBase64")
    if not isinstance(canonical_base64, str) or not canonical_base64 or len(canonical_base64) > MAX_BODY_BYTES * 2:
        raise ValueError("canonical request bytes are required")
    try:
        canonical_request = base64.b64decode(canonical_base64, validate=True)
    except (ValueError, TypeError) as error:
        raise ValueError("canonical request bytes are invalid") from error
    if not canonical_request or len(canonical_request) > MAX_BODY_BYTES or base64.b64encode(canonical_request).decode("ascii") != canonical_base64:
        raise ValueError("canonical request bytes are invalid")

    def reject_constant(value: str) -> object:
        raise ValueError(f"unsupported JSON number: {value}")

    try:
        request_value = json.loads(canonical_request.decode("utf-8"), parse_constant=reject_constant)
    except UnicodeDecodeError as error:
        raise ValueError("canonical request bytes are not UTF-8") from error
    if body.get("request") != request_value:
        raise ValueError("request differs from canonical request bytes")
    return request_value, sha256(canonical_request)


def _number(value: object, name: str, *, minimum: float = -10_000, maximum: float = 10_000) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if result < minimum or result > maximum:
        raise ValueError(f"{name} is outside the supported range")
    return result


def _exact_keys(value: dict[str, object], expected: set[str], name: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{name} has unsupported fields")


def _bounded_string(value: object, name: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\0" in value:
        raise ValueError(f"{name} must be a bounded non-empty string")
    return value.strip()


def _point(value: object, name: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{name} must be [x,y]")
    return _number(value[0], f"{name}.x"), _number(value[1], f"{name}.y")


def _inside_polygon(point: tuple[float, float], polygon: list[tuple[float, float]]) -> bool:
    x, y = point
    inside = False
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = previous
        x2, y2 = current
        if ((y1 > y) != (y2 > y)) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        previous = current
    return inside


def _distance_to_segment(point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]) -> float:
    px, py = point
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    length_squared = dx * dx + dy * dy
    if length_squared <= 1e-18:
        return math.hypot(px - sx, py - sy)
    position = max(0.0, min(1.0, ((px - sx) * dx + (py - sy) * dy) / length_squared))
    closest = (sx + position * dx, sy + position * dy)
    return math.hypot(px - closest[0], py - closest[1])


def _circle_inside_polygon(center: tuple[float, float], radius: float, polygon: list[tuple[float, float]]) -> bool:
    if not _inside_polygon(center, polygon):
        return False
    return all(
        _distance_to_segment(center, polygon[index - 1], polygon[index]) > radius + 1e-6
        for index in range(len(polygon))
    )


def _orientation(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: tuple[float, float], b: tuple[float, float], point: tuple[float, float]) -> bool:
    return (
        min(a[0], b[0]) - 1e-9 <= point[0] <= max(a[0], b[0]) + 1e-9
        and min(a[1], b[1]) - 1e-9 <= point[1] <= max(a[1], b[1]) + 1e-9
    )


def _segments_intersect(
    first_start: tuple[float, float],
    first_end: tuple[float, float],
    second_start: tuple[float, float],
    second_end: tuple[float, float],
) -> bool:
    orientations = (
        _orientation(first_start, first_end, second_start),
        _orientation(first_start, first_end, second_end),
        _orientation(second_start, second_end, first_start),
        _orientation(second_start, second_end, first_end),
    )
    if orientations[0] * orientations[1] < -1e-12 and orientations[2] * orientations[3] < -1e-12:
        return True
    return (
        (abs(orientations[0]) <= 1e-9 and _on_segment(first_start, first_end, second_start))
        or (abs(orientations[1]) <= 1e-9 and _on_segment(first_start, first_end, second_end))
        or (abs(orientations[2]) <= 1e-9 and _on_segment(second_start, second_end, first_start))
        or (abs(orientations[3]) <= 1e-9 and _on_segment(second_start, second_end, first_end))
    )


def _simple_polygon(polygon: list[tuple[float, float]]) -> bool:
    edge_count = len(polygon)
    for left in range(edge_count):
        left_start, left_end = polygon[left], polygon[(left + 1) % edge_count]
        if math.dist(left_start, left_end) <= 1e-9:
            return False
        for right in range(left + 1, edge_count):
            if right in {left, (left + 1) % edge_count} or left == (right + 1) % edge_count:
                continue
            if _segments_intersect(left_start, left_end, polygon[right], polygon[(right + 1) % edge_count]):
                return False
    return True


def validate_request(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("request must be an object")
    _exact_keys(value, CAD_REQUEST_KEYS, "request")
    if value.get("schemaVersion") != 1 or value.get("units") != "mm":
        raise ValueError("request must use schemaVersion 1 and millimetres")
    part_name = _bounded_string(value.get("partName"), "partName", 120)
    unresolved = value.get("unresolvedDecisions")
    if not isinstance(unresolved, list) or unresolved:
        raise ValueError("unresolvedDecisions must be an empty array")

    evidence = value.get("evidence")
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 32:
        raise ValueError("evidence must contain 1..32 references")
    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            raise ValueError(f"evidence[{index}] must be an object")
        _exact_keys(item, {"source", "claim"}, f"evidence[{index}]")
        _bounded_string(item.get("source"), f"evidence[{index}].source", 512)
        _bounded_string(item.get("claim"), f"evidence[{index}].claim", 2_048)

    assumptions = value.get("assumptions")
    if not isinstance(assumptions, list) or len(assumptions) > 32:
        raise ValueError("assumptions must contain at most 32 strings")
    for index, item in enumerate(assumptions):
        assumption = _bounded_string(item, f"assumptions[{index}]", 2_048)
        if VISIBLE_HOLE_OMISSION.search(assumption):
            raise ValueError(
                "visible holes cannot be excluded from an accepted CAD request; "
                "resolve their evidence-bound placement or keep the CAD stage blocked"
            )

    geometry = value.get("geometry")
    if not isinstance(geometry, dict):
        raise ValueError("geometry must be an object")
    _exact_keys(geometry, CAD_GEOMETRY_KEYS, "geometry")
    if geometry.get("kind") != "sketch_extrude_v1":
        raise ValueError("only sketch_extrude_v1 geometry is supported")
    depth = _number(geometry.get("depth"), "geometry.depth", minimum=0.01, maximum=1000)
    outer = geometry.get("outer")
    if not isinstance(outer, dict):
        raise ValueError("geometry.outer is required")
    if outer.get("kind") == "rectangle":
        _exact_keys(outer, {"kind", "width", "height"}, "geometry.outer rectangle")
        width = _number(outer.get("width"), "outer.width", minimum=0.01)
        height = _number(outer.get("height"), "outer.height", minimum=0.01)
        polygon = [(-width / 2, -height / 2), (width / 2, -height / 2),
                   (width / 2, height / 2), (-width / 2, height / 2)]
    elif outer.get("kind") == "polygon":
        _exact_keys(outer, {"kind", "points"}, "geometry.outer polygon")
        raw_points = outer.get("points")
        if not isinstance(raw_points, list) or not 3 <= len(raw_points) <= 128:
            raise ValueError("polygon requires 3..128 points")
        polygon = [_point(item, f"outer.points[{index}]") for index, item in enumerate(raw_points)]
        area = abs(sum(
            polygon[index][0] * polygon[(index + 1) % len(polygon)][1]
            - polygon[(index + 1) % len(polygon)][0] * polygon[index][1]
            for index in range(len(polygon))
        )) / 2
        if not _simple_polygon(polygon):
            raise ValueError("polygon must be simple and non-self-intersecting")
        if area < 0.0001:
            raise ValueError("polygon area is zero")
    else:
        raise ValueError("outer.kind must be rectangle or polygon")
    raw_holes = geometry.get("holes", [])
    if not isinstance(raw_holes, list) or len(raw_holes) > 128:
        raise ValueError("geometry.holes must contain at most 128 holes")
    holes: list[tuple[float, float, float]] = []
    for index, raw in enumerate(raw_holes):
        if not isinstance(raw, dict):
            raise ValueError(f"holes[{index}] must be an object")
        _exact_keys(raw, {"x", "y", "diameter"}, f"holes[{index}]")
        x = _number(raw.get("x"), f"holes[{index}].x")
        y = _number(raw.get("y"), f"holes[{index}].y")
        diameter = _number(raw.get("diameter"), f"holes[{index}].diameter", minimum=0.01, maximum=1000)
        if not _circle_inside_polygon((x, y), diameter / 2, polygon):
            raise ValueError(f"holes[{index}] does not fit inside the outer profile")
        for previous_x, previous_y, previous_diameter in holes:
            if math.hypot(x - previous_x, y - previous_y) <= (diameter + previous_diameter) / 2 + 1e-6:
                raise ValueError(f"holes[{index}] overlaps another hole")
        holes.append((x, y, diameter))
    if len(canonical_bytes(value)) > MAX_CAD_REQUEST_BYTES:
        raise ValueError("CAD request exceeds the bounded payload size")
    return {"partName": part_name, "depth": depth, "polygon": polygon, "holes": holes}


def verify_approval(payload: dict[str, object]) -> dict[str, object]:
    request = Request(
        required_env("FACTORY_CAD_AUTH_VERIFY_URL"), method="POST",
        headers={"Content-Type": "application/json", "X-Shinrai-CAD-Verify": required_env("FACTORY_CAD_VERIFY_TOKEN")},
        data=canonical_bytes(payload),
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise PermissionError("CAD approval verification failed") from error
    if not isinstance(result, dict) or result.get("valid") is not True:
        raise PermissionError("CAD approval was not valid")
    return result


def request_invariants(normalized: dict[str, object]) -> dict[str, object]:
    """Derive geometry invariants directly from the admitted JSON request."""
    polygon = normalized["polygon"]
    depth = float(normalized["depth"])
    holes = normalized["holes"]
    profile_area = abs(sum(
        polygon[index][0] * polygon[(index + 1) % len(polygon)][1]
        - polygon[(index + 1) % len(polygon)][0] * polygon[index][1]
        for index in range(len(polygon))
    )) / 2
    hole_area = sum(math.pi * (diameter / 2) ** 2 for _x, _y, diameter in holes)
    material_area = profile_area - hole_area
    if material_area <= 1e-9:
        raise ValueError("request does not leave a positive material area")
    minimum_x = min(point[0] for point in polygon)
    maximum_x = max(point[0] for point in polygon)
    minimum_y = min(point[1] for point in polygon)
    maximum_y = max(point[1] for point in polygon)
    return {
        "profileAreaMm2": profile_area,
        "materialAreaMm2": material_area,
        "volumeMm3": material_area * depth,
        "boundingBoxMm": {"x": maximum_x - minimum_x, "y": maximum_y - minimum_y, "z": depth},
        "holes": [{"x": x, "y": y, "radius": diameter / 2} for x, y, diameter in holes],
    }


def _assert_close(actual: float, expected: float, tolerance: float, message: str) -> None:
    if not math.isfinite(actual) or abs(actual - expected) > tolerance:
        raise RuntimeError(message)


def validate_cylindrical_features(
    shapes: list[object], expected_holes: list[dict[str, float]], depth: float, label: str,
) -> list[dict[str, float]]:
    """Match every cylindrical face to one request hole in the fixed global frame."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    actual: list[dict[str, float]] = []
    for shape in shapes:
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            face = TopoDS.Face_s(explorer.Current())
            surface = BRepAdaptor_Surface(face)
            if surface.GetType() == GeomAbs_Cylinder:
                cylinder = surface.Cylinder()
                location = cylinder.Location()
                axis = cylinder.Axis().Direction()
                bounds = Bnd_Box()
                BRepBndLib.AddOptimal_s(face, bounds, False, False)
                _xmin, _ymin, minimum_z, _xmax, _ymax, maximum_z = bounds.Get()
                actual.append({
                    "x": float(location.X()),
                    "y": float(location.Y()),
                    "radius": float(cylinder.Radius()),
                    "axisX": float(axis.X()),
                    "axisY": float(axis.Y()),
                    "axisZ": float(axis.Z()),
                    "zSpan": float(maximum_z - minimum_z),
                })
            explorer.Next()
    if len(actual) != len(expected_holes):
        raise RuntimeError(f"{label} cylindrical feature count differs from the request")

    tolerance = max(1e-5, depth * 1e-7)
    remaining = list(actual)
    matched: list[dict[str, float]] = []
    for expected in expected_holes:
        match_index = next((
            index for index, candidate in enumerate(remaining)
            if abs(candidate["x"] - expected["x"]) <= tolerance
            and abs(candidate["y"] - expected["y"]) <= tolerance
            and abs(candidate["radius"] - expected["radius"]) <= tolerance
        ), None)
        if match_index is None:
            raise RuntimeError(f"{label} hole position or radius differs from the request")
        candidate = remaining.pop(match_index)
        if abs(candidate["axisX"]) > 1e-7 or abs(candidate["axisY"]) > 1e-7 or abs(abs(candidate["axisZ"]) - 1) > 1e-7:
            raise RuntimeError(f"{label} hole axis is not normal to the extrusion plane")
        _assert_close(candidate["zSpan"], depth, max(1e-4, depth * 1e-6), f"{label} hole is not through-depth")
        matched.append({
            "x": round(candidate["x"], 6),
            "y": round(candidate["y"], 6),
            "radius": round(candidate["radius"], 6),
        })
    return sorted(matched, key=lambda item: (item["x"], item["y"], item["radius"]))


def validate_stl_derivative(
    stl_path: Path, expected: dict[str, object], normalized: dict[str, object],
) -> dict[str, object]:
    """Independently parse and prove the displayed STL is one closed mesh."""
    from OCP.RWStl import RWStl

    triangulation = RWStl.ReadFile_s(str(stl_path))
    if triangulation is None:
        raise RuntimeError("STL derivative could not be parsed")
    node_count = int(triangulation.NbNodes())
    triangle_count = int(triangulation.NbTriangles())
    if not 4 <= node_count <= 250_000 or not 4 <= triangle_count <= 200_000:
        raise RuntimeError("STL derivative has an invalid mesh size")

    nodes: dict[int, tuple[float, float, float]] = {}
    for index in range(1, node_count + 1):
        point = triangulation.Node(index)
        value = (float(point.X()), float(point.Y()), float(point.Z()))
        if not all(math.isfinite(coordinate) for coordinate in value):
            raise RuntimeError("STL derivative contains a non-finite vertex")
        nodes[index] = value

    edge_uses: dict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    signed_volume = 0.0
    reference = nodes[1]
    for triangle_index in range(1, triangle_count + 1):
        indices = tuple(int(value) for value in triangulation.Triangle(triangle_index).Get())
        if len(set(indices)) != 3 or any(index not in nodes for index in indices):
            raise RuntimeError("STL derivative contains an invalid triangle")
        a, b, c = (nodes[index] for index in indices)
        ab = tuple(b[axis] - a[axis] for axis in range(3))
        ac = tuple(c[axis] - a[axis] for axis in range(3))
        cross = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        if math.sqrt(sum(component * component for component in cross)) <= 1e-12:
            raise RuntimeError("STL derivative contains a degenerate triangle")
        relative = [tuple(point[axis] - reference[axis] for axis in range(3)) for point in (a, b, c)]
        signed_volume += (
            relative[0][0] * (relative[1][1] * relative[2][2] - relative[1][2] * relative[2][1])
            + relative[0][1] * (relative[1][2] * relative[2][0] - relative[1][0] * relative[2][2])
            + relative[0][2] * (relative[1][0] * relative[2][1] - relative[1][1] * relative[2][0])
        ) / 6
        for start, end in ((indices[0], indices[1]), (indices[1], indices[2]), (indices[2], indices[0])):
            edge_uses[(min(start, end), max(start, end))].append((start, end, triangle_index))

    adjacency: dict[int, set[int]] = defaultdict(set)
    for uses in edge_uses.values():
        if len(uses) != 2:
            raise RuntimeError("STL derivative is not watertight")
        first, second = uses
        if first[0] != second[1] or first[1] != second[0]:
            raise RuntimeError("STL derivative has inconsistent winding")
        adjacency[first[2]].add(second[2])
        adjacency[second[2]].add(first[2])
    visited = {1}
    pending = deque([1])
    while pending:
        current = pending.popleft()
        for neighbour in adjacency[current]:
            if neighbour not in visited:
                visited.add(neighbour)
                pending.append(neighbour)
    if len(visited) != triangle_count:
        raise RuntimeError("STL derivative contains disconnected mesh components")

    spans = [max(point[axis] for point in nodes.values()) - min(point[axis] for point in nodes.values()) for axis in range(3)]
    invariants = request_invariants(normalized)
    requested_bounds = invariants["boundingBoxMm"]
    expected_spans = [float(requested_bounds[axis]) for axis in ("x", "y", "z")]
    bounds_tolerance = max(1e-4, max(expected_spans) * 1e-6)
    if any(abs(actual - wanted) > bounds_tolerance for actual, wanted in zip(spans, expected_spans)):
        raise RuntimeError("STL derivative bounds differ from the request")
    mesh_volume = abs(signed_volume)
    requested_volume = float(invariants["volumeMm3"])
    _assert_close(mesh_volume, requested_volume, max(0.01, requested_volume * 0.01), "STL derivative volume differs from the request")
    _assert_close(mesh_volume, float(expected["volumeMm3"]), max(0.01, requested_volume * 0.01), "STL derivative volume differs from STEP")

    return {
        "format": "binary_stl",
        "stlSha256": sha256(stl_path.read_bytes()),
        "nodeCount": node_count,
        "triangleCount": triangle_count,
        "connectedComponents": 1,
        "watertight": True,
        "consistentWinding": True,
        "volumeMm3": round(mesh_volume, 6),
        "boundingBoxMm": {"x": round(spans[0], 6), "y": round(spans[1], 6), "z": round(spans[2], 6)},
    }


def build_preview_svg(shape: object, verification: dict[str, object]) -> bytes:
    vertices, triangles = shape.tessellate(0.1)
    if not vertices or not triangles or len(vertices) > 100_000 or len(triangles) > 200_000:
        raise RuntimeError("CAD mesh is invalid or oversized")

    def project(vertex: object) -> tuple[float, float]:
        x, y, z = float(vertex.x), float(vertex.y), float(vertex.z)
        return ((x - y) * 0.8660254, (x + y) * 0.5 - z)

    projected = [project(vertex) for vertex in vertices]
    minimum_x = min(point[0] for point in projected)
    maximum_x = max(point[0] for point in projected)
    minimum_y = min(point[1] for point in projected)
    maximum_y = max(point[1] for point in projected)
    span = max(maximum_x - minimum_x, maximum_y - minimum_y, 0.01)
    scale = 840 / span

    def point(index: int) -> str:
        x, y = projected[index]
        return f"{80 + (x - minimum_x) * scale:.2f},{80 + (y - minimum_y) * scale:.2f}"

    def depth(triangle: tuple[int, int, int]) -> float:
        return sum(float(vertices[index].x) + float(vertices[index].y) + float(vertices[index].z) for index in triangle) / 3

    visible_triangles: list[tuple[int, int, int]] = []
    for triangle in triangles:
        if len(triangle) != 3 or any(not isinstance(index, int) or index < 0 or index >= len(vertices) for index in triangle):
            raise RuntimeError("CAD mesh triangle is invalid")
        a, b, c = (projected[index] for index in triangle)
        signed_area = ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        # CadQuery emits consistently wound closed meshes. Cull rear-facing
        # triangles before painter sorting; rendering both sides made hidden
        # side walls appear as a false dark cut through otherwise solid parts.
        if signed_area > 1e-9:
            visible_triangles.append(triangle)
    if not visible_triangles:
        raise RuntimeError("CAD mesh has no visible faces")

    faces: list[str] = []
    for triangle in sorted(visible_triangles, key=depth):
        a, b, c = (projected[index] for index in triangle)
        signed_area = ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        shade = max(0.3, min(0.92, 0.58 + signed_area / max(span * span, 1)))
        faces.append(f'<polygon points="{point(triangle[0])} {point(triangle[1])} {point(triangle[2])}" fill="hsl(216 71% {shade * 52:.1f}%)"/>')
    bounds = verification["boundingBoxMm"]
    label = f'{bounds["x"]} × {bounds["y"]} × {bounds["z"]} mm'
    svg = ''.join([
        '<svg xmlns="http://www.w3.org/2000/svg" data-shinrai-cad-preview="1" data-preview-kind="static-projection" viewBox="0 0 1000 1040" role="img" aria-label="Static fallback projection of the verified draft CAD">',
        '<rect width="1000" height="1040" fill="#0f172a"/><g stroke="none">',
        ''.join(faces), '</g>',
        '<g fill="#e2e8f0" font-family="ui-sans-serif,system-ui,sans-serif"><text x="80" y="965" font-size="28" font-weight="700">Static fallback CAD projection</text>',
        f'<text x="80" y="1005" font-size="22">{html.escape(label)}</text><text x="920" y="1005" text-anchor="end" font-size="18" fill="#fbbf24">Manufacturing export blocked</text></g></svg>',
    ])
    encoded = svg.encode("utf-8")
    if len(encoded) > MAX_PREVIEW_BYTES:
        raise RuntimeError("CAD preview is oversized")
    return encoded


def build_shape(normalized: dict[str, object]) -> tuple[object, dict[str, object]]:
    import cadquery as cq
    polygon = normalized["polygon"]
    solid = cq.Workplane("XY").polyline(polygon).close().extrude(normalized["depth"])
    holes = normalized["holes"]
    for x, y, diameter in holes:
        cutter = cq.Workplane("XY").moveTo(x, y).circle(diameter / 2).extrude(normalized["depth"])
        solid = solid.cut(cutter)
    shape = solid.val()
    solids = shape.Solids()
    if not shape.isValid() or len(solids) != 1 or float(shape.Volume()) <= 1e-9:
        raise RuntimeError("CAD kernel did not produce exactly one valid positive-volume solid")
    bounds = shape.BoundingBox()
    invariants = request_invariants(normalized)
    requested_bounds = invariants["boundingBoxMm"]
    actual_bounds = {"x": float(bounds.xlen), "y": float(bounds.ylen), "z": float(bounds.zlen)}
    bounds_tolerance = max(1e-5, max(float(value) for value in requested_bounds.values()) * 1e-7)
    for axis in ("x", "y", "z"):
        _assert_close(actual_bounds[axis], float(requested_bounds[axis]), bounds_tolerance, "CAD kernel bounds differ from the request")
    requested_volume = float(invariants["volumeMm3"])
    _assert_close(float(shape.Volume()), requested_volume, max(1e-5, requested_volume * 1e-7), "CAD kernel volume differs from the request")
    hole_features = validate_cylindrical_features(
        [shape.wrapped], invariants["holes"], float(normalized["depth"]), "CAD kernel",
    )
    verification = {
        "cadqueryVersion": getattr(cq, "__version__", "unknown"),
        "volumeMm3": round(float(shape.Volume()), 6),
        "boundingBoxMm": {"x": round(bounds.xlen, 6), "y": round(bounds.ylen, 6), "z": round(bounds.zlen, 6)},
        "throughHoleCount": len(holes),
        "requestInvariantValidation": {
            "profileAreaMm2": round(float(invariants["profileAreaMm2"]), 6),
            "materialAreaMm2": round(float(invariants["materialAreaMm2"]), 6),
            "expectedVolumeMm3": round(requested_volume, 6),
            "holeFeatures": hole_features,
        },
    }
    return shape, verification


def validate_step_with_text_to_cad(
    step_path: Path, expected: dict[str, object], normalized: dict[str, object],
) -> dict[str, object]:
    """Reopen STEP through the pinned, read-only text-to-cad topology reader.

    The agent cannot call this code and the vendored capsule contains no Python
    generator. This is an independent post-export check inside the isolated CAD
    executor, after the one-use human approval has already been verified.
    """
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from cadpy.selector_types import SelectorProfile
    from cadpy.step_scene import extract_selectors_from_scene, load_step_scene

    scene = load_step_scene(step_path)
    topology = extract_selectors_from_scene(scene, profile=SelectorProfile.SUMMARY).manifest
    stats = topology.get("stats")
    bbox = topology.get("bbox")
    if not isinstance(stats, dict) or not isinstance(bbox, dict):
        raise RuntimeError("STEP topology summary is incomplete")
    minimum = bbox.get("min")
    maximum = bbox.get("max")
    if not isinstance(minimum, list) or not isinstance(maximum, list) or len(minimum) != 3 or len(maximum) != 3:
        raise RuntimeError("STEP topology bounds are invalid")
    spans = [float(maximum[index]) - float(minimum[index]) for index in range(3)]
    invariants = request_invariants(normalized)
    requested_bounds = invariants["boundingBoxMm"]
    expected_spans = [float(requested_bounds[axis]) for axis in ("x", "y", "z")]
    tolerance = max(1e-4, max(expected_spans) * 1e-7)
    if any(abs(actual - wanted) > tolerance for actual, wanted in zip(spans, expected_spans)):
        raise RuntimeError("STEP round-trip bounds differ from the generated solid")

    solid_count = 0
    round_trip_volume = 0.0
    for shape in scene.prototype_shapes.values():
        explorer = TopExp_Explorer(shape, TopAbs_SOLID)
        while explorer.More():
            if not BRepCheck_Analyzer(explorer.Current()).IsValid():
                raise RuntimeError("STEP round-trip contains an invalid solid")
            solid_count += 1
            properties = GProp_GProps()
            BRepGProp.VolumeProperties_s(explorer.Current(), properties, False, False, True)
            round_trip_volume += float(properties.Mass())
            explorer.Next()
    shape_count = int(stats.get("shapeCount") or 0)
    face_count = int(stats.get("faceCount") or 0)
    edge_count = int(stats.get("edgeCount") or 0)
    if solid_count != 1 or round_trip_volume <= 1e-9 or shape_count < 1 or face_count < 4 or edge_count < 4:
        raise RuntimeError("STEP round-trip does not contain a valid closed solid")
    requested_volume = float(invariants["volumeMm3"])
    volume_tolerance = max(1e-5, requested_volume * 1e-6)
    if requested_volume <= 0 or abs(round_trip_volume - requested_volume) > volume_tolerance:
        raise RuntimeError("STEP round-trip volume differs from the request")
    _assert_close(round_trip_volume, float(expected.get("volumeMm3") or 0.0), volume_tolerance, "STEP round-trip volume differs from the generated solid")
    hole_features = validate_cylindrical_features(
        list(scene.prototype_shapes.values()), invariants["holes"], float(normalized["depth"]), "STEP round-trip",
    )
    step_hash = sha256(step_path.read_bytes())
    if topology.get("stepHash") != step_hash:
        raise RuntimeError("STEP topology digest mismatch")

    return {
        "engine": "Shinrai CAD",
        "validatorVersion": TEXT_TO_CAD_VERSION,
        "validatorCapsuleSha256": SHINRAI_CAD_VALIDATOR_CAPSULE_SHA256,
        "runtimeLockSha256": SHINRAI_CAD_RUNTIME_LOCK_SHA256,
        "legalRecordId": "shinrai-cad-validator-0.3.9",
        "legalRecordSha256": SHINRAI_CAD_LEGAL_RECORD_SHA256,
        "mode": "read_only_step_round_trip",
        "stepSha256": step_hash,
        "solidCount": solid_count,
        "volumeMm3": round(round_trip_volume, 6),
        "shapeCount": shape_count,
        "faceCount": face_count,
        "edgeCount": edge_count,
        "holeFeatures": hole_features,
        "boundingBoxMm": {
            "x": round(spans[0], 6),
            "y": round(spans[1], 6),
            "z": round(spans[2], 6),
        },
    }


def build_cad(normalized: dict[str, object]) -> tuple[bytes, bytes, bytes, dict[str, object]]:
    shape, verification = build_shape(normalized)
    preview = build_preview_svg(shape, verification)
    with tempfile.TemporaryDirectory() as directory:
        step_path = Path(directory) / "model.step"
        stl_path = Path(directory) / "model.stl"
        shape.exportStep(str(step_path), unit="MM", outputUnit="MM")
        if not shape.exportStl(str(stl_path), tolerance=0.02, angularTolerance=0.1, parallel=False):
            raise RuntimeError("STL exporter failed")
        if step_path.stat().st_size <= 12 or step_path.stat().st_size > MAX_OUTPUT_BYTES:
            raise RuntimeError("STEP exporter produced an invalid or oversized result")
        with step_path.open("rb") as handle:
            if handle.read(12) != b"ISO-10303-21":
                raise RuntimeError("STEP exporter produced an invalid header")
        shinrai_validation = validate_step_with_text_to_cad(step_path, verification, normalized)
        shinrai_validation["stl"] = validate_stl_derivative(stl_path, verification, normalized)
        verification["shinraiCadValidation"] = shinrai_validation
        step = step_path.read_bytes()
        stl = stl_path.read_bytes()
    if not step.startswith(b"ISO-10303-21") or not step or not stl or len(step) > MAX_OUTPUT_BYTES or len(stl) > MAX_OUTPUT_BYTES:
        raise RuntimeError("CAD exporter produced an invalid or oversized result")
    if len(step) + len(stl) + len(preview) > MAX_OUTPUT_BYTES:
        raise RuntimeError("combined CAD artifacts are oversized")
    verification["artifactSha256"] = {
        "step": sha256(step),
        "stl": sha256(stl),
        "staticPreview": sha256(preview),
    }
    return step, stl, preview, verification


class Handler(BaseHTTPRequestHandler):
    server_version = "SHINRAIFactoryCAD/1"

    def log_message(self, message: str, *args: object) -> None:
        print(f"[factory-cad] {self.address_string()} {message % args}", flush=True)

    def _json(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        body = canonical_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._json(HTTPStatus.OK, {
            "ok": True,
            "engine": "Shinrai CAD",
            "validatorVersion": TEXT_TO_CAD_VERSION,
            "validatorCapsuleSha256": SHINRAI_CAD_VALIDATOR_CAPSULE_SHA256,
            "runtimeLockSha256": SHINRAI_CAD_RUNTIME_LOCK_SHA256,
        }) if self.path == "/health" else self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/v1/generate":
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        if not hmac.compare_digest(self.headers.get("X-Shinrai-CAD-Executor", ""), required_env("FACTORY_CAD_EXECUTOR_TOKEN")):
            self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid executor credential"})
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if length < 2 or length > MAX_BODY_BYTES:
                raise ValueError("invalid request size")
            body = json.loads(self.rfile.read(length))
            request_value, request_hash = decode_canonical_request(body)
            evidence_hash = body.get("evidenceSha256") if isinstance(body, dict) else None
            project_id = body.get("projectId") if isinstance(body, dict) else None
            if body.get("requestSha256") != request_hash:
                raise ValueError("request hash mismatch")
            normalized = validate_request(request_value)
            approval = verify_approval({
                "approvalToken": body.get("approvalToken"), "projectId": project_id,
                "requestSha256": request_hash, "evidenceSha256": evidence_hash,
            })
            with CAD_KERNEL_LOCK:
                step, stl, preview, verification = build_cad(normalized)
            self._json(HTTPStatus.OK, {
                "stepBase64": base64.b64encode(step).decode("ascii"),
                "stlBase64": base64.b64encode(stl).decode("ascii"),
                "previewSvgBase64": base64.b64encode(preview).decode("ascii"),
                "verification": {**verification, "approvalId": approval.get("approvalId"),
                                 "operator": approval.get("operator")},
            })
        except PermissionError as error:
            self._json(HTTPStatus.UNAUTHORIZED, {"error": str(error)})
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(error)})
        except Exception:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "CAD generation failed"})


def main() -> None:
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("FACTORY_CAD_PORT", "7470"))), Handler).serve_forever(poll_interval=0.5)


if __name__ == "__main__":
    main()
