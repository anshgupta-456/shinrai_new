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
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MAX_BODY_BYTES = 262_144
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_PREVIEW_BYTES = 2 * 1024 * 1024


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _number(value: object, name: str, *, minimum: float = -10_000, maximum: float = 10_000) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if result < minimum or result > maximum:
        raise ValueError(f"{name} is outside the supported range")
    return result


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


def validate_request(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or value.get("schemaVersion") != 1 or value.get("units") != "mm":
        raise ValueError("request must use schemaVersion 1 and millimetres")
    part_name = value.get("partName")
    if not isinstance(part_name, str) or not part_name.strip() or len(part_name) > 120:
        raise ValueError("partName is required")
    unresolved = value.get("unresolvedDecisions")
    if not isinstance(unresolved, list) or unresolved:
        raise ValueError("unresolvedDecisions must be an empty array")
    for field in ("assumptions", "evidence"):
        if not isinstance(value.get(field), list):
            raise ValueError(f"{field} must be an array")
    if not value["evidence"]:
        raise ValueError("at least one evidence reference is required")
    geometry = value.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("kind") != "sketch_extrude_v1":
        raise ValueError("only sketch_extrude_v1 geometry is supported")
    depth = _number(geometry.get("depth"), "geometry.depth", minimum=0.01, maximum=1000)
    outer = geometry.get("outer")
    if not isinstance(outer, dict):
        raise ValueError("geometry.outer is required")
    if outer.get("kind") == "rectangle":
        width = _number(outer.get("width"), "outer.width", minimum=0.01)
        height = _number(outer.get("height"), "outer.height", minimum=0.01)
        polygon = [(-width / 2, -height / 2), (width / 2, -height / 2),
                   (width / 2, height / 2), (-width / 2, height / 2)]
    elif outer.get("kind") == "polygon":
        raw_points = outer.get("points")
        if not isinstance(raw_points, list) or not 3 <= len(raw_points) <= 128:
            raise ValueError("polygon requires 3..128 points")
        polygon = [_point(item, f"outer.points[{index}]") for index, item in enumerate(raw_points)]
        area = abs(sum(
            polygon[index][0] * polygon[(index + 1) % len(polygon)][1]
            - polygon[(index + 1) % len(polygon)][0] * polygon[index][1]
            for index in range(len(polygon))
        )) / 2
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
        x = _number(raw.get("x"), f"holes[{index}].x")
        y = _number(raw.get("y"), f"holes[{index}].y")
        diameter = _number(raw.get("diameter"), f"holes[{index}].diameter", minimum=0.01, maximum=1000)
        if not _circle_inside_polygon((x, y), diameter / 2, polygon):
            raise ValueError(f"holes[{index}] does not fit inside the outer profile")
        holes.append((x, y, diameter))
    return {"partName": part_name.strip(), "depth": depth, "polygon": polygon, "holes": holes}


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
    if holes:
        for x, y, diameter in holes:
            solid = solid.faces(">Z").workplane().center(x, y).hole(diameter)
    shape = solid.val()
    bounds = shape.BoundingBox()
    verification = {
        "cadqueryVersion": getattr(cq, "__version__", "unknown"),
        "volumeMm3": round(float(shape.Volume()), 6),
        "boundingBoxMm": {"x": round(bounds.xlen, 6), "y": round(bounds.ylen, 6), "z": round(bounds.zlen, 6)},
        "throughHoleCount": len(holes),
    }
    return shape, verification


def build_cad(normalized: dict[str, object]) -> tuple[bytes, bytes, bytes, dict[str, object]]:
    shape, verification = build_shape(normalized)
    preview = build_preview_svg(shape, verification)
    with tempfile.TemporaryDirectory() as directory:
        step_path = Path(directory) / "model.step"
        stl_path = Path(directory) / "model.stl"
        shape.exportStep(str(step_path), unit="MM", outputUnit="MM")
        if not shape.exportStl(str(stl_path), tolerance=0.02, angularTolerance=0.1, parallel=False):
            raise RuntimeError("STL exporter failed")
        step = step_path.read_bytes()
        stl = stl_path.read_bytes()
    if not step.startswith(b"ISO-10303-21") or not step or not stl or len(step) > MAX_OUTPUT_BYTES or len(stl) > MAX_OUTPUT_BYTES:
        raise RuntimeError("CAD exporter produced an invalid or oversized result")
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
        self._json(HTTPStatus.OK, {"ok": True}) if self.path == "/health" else self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path not in {"/v1/generate", "/v1/preview"}:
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
            request_value = body.get("request") if isinstance(body, dict) else None
            request_hash = sha256(canonical_bytes(request_value))
            evidence_hash = body.get("evidenceSha256") if isinstance(body, dict) else None
            project_id = body.get("projectId") if isinstance(body, dict) else None
            if body.get("requestSha256") != request_hash:
                raise ValueError("request hash mismatch")
            normalized = validate_request(request_value)
            if self.path == "/v1/preview":
                shape, verification = build_shape(normalized)
                preview = build_preview_svg(shape, verification)
                self._json(HTTPStatus.OK, {"previewSvgBase64": base64.b64encode(preview).decode("ascii")})
                return
            approval = verify_approval({
                "approvalToken": body.get("approvalToken"), "projectId": project_id,
                "requestSha256": request_hash, "evidenceSha256": evidence_hash,
            })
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
