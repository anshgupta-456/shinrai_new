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
    "schemaVersion", "units", "partName", "geometry", "sourceBinding", "coverage", "assumptions", "unresolvedDecisions",
}
SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")
DISHONEST_OMISSION = re.compile(
    r"(?:exclude|omit|ignore|not\s+include(?:d)?|leave\s+out|unmodel(?:ed|led)|treat(?:ed)?\s+as\s+unresolved|除外|含めない|未反映|モデル化しない)"
    r"[^\n]{0,120}(?:holes?|features?|geometry|穴|孔|キリ|形状)"
    r"|(?:holes?|features?|geometry|穴|孔|キリ|形状)[^\n]{0,120}"
    r"(?:exclude|omit|ignore|not\s+include(?:d)?|leave\s+out|unmodel(?:ed|led)|除外|含めない|未反映|モデル化しない)",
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


def _feature_id(value: object, name: str) -> str:
    result = _bounded_string(value, name, 80)
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", result) is None:
        raise ValueError(f"{name} must be a stable ASCII feature ID")
    return result


def _validate_outer(outer: object) -> list[tuple[float, float]]:
    if not isinstance(outer, dict):
        raise ValueError("geometry.outer is required")
    if outer.get("kind") != "rectangle":
        if outer.get("kind") == "polygon":
            raise ValueError("polygon outer profiles are not source-verifiable in schema v2")
        raise ValueError("outer.kind must be rectangle")
    _exact_keys(outer, {"kind", "width", "height"}, "geometry.outer rectangle")
    width = _number(outer.get("width"), "outer.width", minimum=0.01)
    height = _number(outer.get("height"), "outer.height", minimum=0.01)
    return [(-width / 2, -height / 2), (width / 2, -height / 2),
            (width / 2, height / 2), (-width / 2, height / 2)]


def _validate_geometry(geometry: object) -> tuple[dict[str, object], set[str]]:
    if not isinstance(geometry, dict):
        raise ValueError("geometry must be an object")
    ids: set[str] = set()
    if geometry.get("kind") == "sketch_extrude_v2":
        _exact_keys(geometry, {"kind", "depth", "outer", "holes"}, "geometry")
        depth = _number(geometry.get("depth"), "geometry.depth", minimum=0.01, maximum=1000)
        polygon = _validate_outer(geometry.get("outer"))
        raw_holes = geometry.get("holes")
        if not isinstance(raw_holes, list) or len(raw_holes) > 128:
            raise ValueError("geometry.holes must contain at most 128 holes")
        holes: list[dict[str, object]] = []
        for index, raw in enumerate(raw_holes):
            if not isinstance(raw, dict):
                raise ValueError(f"holes[{index}] must be an object")
            _exact_keys(raw, {"id", "x", "y", "diameter"}, f"holes[{index}]")
            identifier = _feature_id(raw.get("id"), f"holes[{index}].id")
            if identifier in ids:
                raise ValueError("geometry hole IDs must be unique")
            ids.add(identifier)
            x = _number(raw.get("x"), f"holes[{index}].x")
            y = _number(raw.get("y"), f"holes[{index}].y")
            diameter = _number(raw.get("diameter"), f"holes[{index}].diameter", minimum=0.01, maximum=1000)
            if not _circle_inside_polygon((x, y), diameter / 2, polygon):
                raise ValueError(f"holes[{index}] does not fit inside the outer profile")
            if any(math.hypot(x - float(previous["x"]), y - float(previous["y"]))
                   <= (diameter + float(previous["diameter"])) / 2 + 1e-6 for previous in holes):
                raise ValueError(f"holes[{index}] overlaps another hole")
            holes.append({"id": identifier, "x": x, "y": y, "diameter": diameter})
        return ({"kind": "sketch_extrude_v2", "partName": None, "depth": depth,
                 "polygon": polygon, "holes": holes}, {"depth", "outer.width", "outer.height", *(f"hole:{item['id']}" for item in holes)})

    if geometry.get("kind") != "l_angle_v1":
        raise ValueError("geometry.kind is unsupported")
    _exact_keys(geometry, {"kind", "length", "legA", "legB", "thickness", "holes"}, "geometry")
    length = _number(geometry.get("length"), "geometry.length", minimum=0.01)
    leg_a = _number(geometry.get("legA"), "geometry.legA", minimum=0.01, maximum=1000)
    leg_b = _number(geometry.get("legB"), "geometry.legB", minimum=0.01, maximum=1000)
    thickness = _number(geometry.get("thickness"), "geometry.thickness", minimum=0.01, maximum=1000)
    if thickness >= leg_a or thickness >= leg_b:
        raise ValueError("L-angle thickness must be smaller than both outside leg dimensions")
    raw_holes = geometry.get("holes")
    if not isinstance(raw_holes, list) or len(raw_holes) > 128:
        raise ValueError("geometry.holes must contain at most 128 holes")
    holes = []
    accepted: dict[str, list[dict[str, float]]] = {"top": [], "vertical": []}
    for index, raw in enumerate(raw_holes):
        if not isinstance(raw, dict):
            raise ValueError(f"holes[{index}] must be an object")
        _exact_keys(raw, {"id", "face", "longitudinal", "offsetFromBend", "diameter"}, f"holes[{index}]")
        identifier = _feature_id(raw.get("id"), f"holes[{index}].id")
        if identifier in ids:
            raise ValueError("geometry hole IDs must be unique")
        ids.add(identifier)
        face = raw.get("face")
        if face not in {"top", "vertical"}:
            raise ValueError(f"holes[{index}].face must be top or vertical")
        longitudinal = _number(raw.get("longitudinal"), f"holes[{index}].longitudinal", minimum=0)
        offset = _number(raw.get("offsetFromBend"), f"holes[{index}].offsetFromBend", minimum=0, maximum=1000)
        diameter = _number(raw.get("diameter"), f"holes[{index}].diameter", minimum=0.01, maximum=1000)
        radius = diameter / 2
        if longitudinal <= radius + 1e-6 or longitudinal >= length - radius - 1e-6:
            raise ValueError(f"holes[{index}] does not fit along the L-angle length")
        outside_leg = leg_a if face == "top" else leg_b
        if offset <= thickness + radius + 1e-6 or offset >= outside_leg - radius - 1e-6:
            raise ValueError(f"holes[{index}] does not fit on the {face} face away from the bend")
        if any(math.hypot(longitudinal - previous["longitudinal"], offset - previous["offset"])
               <= radius + previous["radius"] + 1e-6 for previous in accepted[face]):
            raise ValueError(f"holes[{index}] overlaps another {face} hole")
        accepted[face].append({"longitudinal": longitudinal, "offset": offset, "radius": radius})
        holes.append({"id": identifier, "face": face, "longitudinal": longitudinal,
                      "offsetFromBend": offset, "diameter": diameter})
    return ({"kind": "l_angle_v1", "partName": None, "length": length, "legA": leg_a,
             "legB": leg_b, "thickness": thickness, "holes": holes},
            {"length", "legA", "legB", "thickness", *(f"hole:{item['id']}" for item in holes)})


def validate_request(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("request must be an object")
    _exact_keys(value, CAD_REQUEST_KEYS, "request")
    if value.get("schemaVersion") != 2 or value.get("units") != "mm":
        raise ValueError("request must use schemaVersion 2 and millimetres")
    part_name = _bounded_string(value.get("partName"), "partName", 120)
    unresolved = value.get("unresolvedDecisions")
    if not isinstance(unresolved, list) or unresolved:
        raise ValueError("unresolvedDecisions must be an empty array")
    assumptions = value.get("assumptions")
    if not isinstance(assumptions, list) or len(assumptions) > 32:
        raise ValueError("assumptions must contain at most 32 strings")
    for index, item in enumerate(assumptions):
        if DISHONEST_OMISSION.search(_bounded_string(item, f"assumptions[{index}]", 2_048)):
            raise ValueError("visible or required geometry cannot be omitted from an accepted CAD request")

    normalized, feature_refs = _validate_geometry(value.get("geometry"))
    source = value.get("sourceBinding")
    if not isinstance(source, dict):
        raise ValueError("sourceBinding must be an object")
    _exact_keys(source, {"intakeSha256", "reviewSha256", "requirementIds"}, "sourceBinding")
    for name in ("intakeSha256", "reviewSha256"):
        digest = source.get(name)
        if not isinstance(digest, str) or SHA256_PATTERN.fullmatch(digest) is None:
            raise ValueError(f"sourceBinding.{name} must be a SHA-256 digest")
    raw_ids = source.get("requirementIds")
    if not isinstance(raw_ids, list) or not 1 <= len(raw_ids) <= 256:
        raise ValueError("sourceBinding.requirementIds must contain 1..256 IDs")
    requirement_ids = [_feature_id(item, f"sourceBinding.requirementIds[{index}]") for index, item in enumerate(raw_ids)]
    if len(set(requirement_ids)) != len(requirement_ids):
        raise ValueError("sourceBinding requirement IDs must be unique")

    coverage = value.get("coverage")
    if not isinstance(coverage, dict):
        raise ValueError("coverage must be an object")
    _exact_keys(coverage, {"requirements", "assertions", "coverageSha256"}, "coverage")
    mappings = coverage.get("requirements")
    if not isinstance(mappings, list) or not 1 <= len(mappings) <= 256:
        raise ValueError("coverage.requirements must contain 1..256 mappings")
    mapped_ids: list[str] = []
    defining_mappings: dict[str, set[str]] = {}
    defining_owner_by_ref: dict[str, str] = {}
    for index, mapping in enumerate(mappings):
        if not isinstance(mapping, dict):
            raise ValueError(f"coverage.requirements[{index}] must be an object")
        _exact_keys(
            mapping,
            {"requirementId", "disposition", "geometryRefs", "corroboratesRequirementId", "sourceSemantic"},
            f"coverage.requirements[{index}]",
        )
        requirement_id = _feature_id(mapping.get("requirementId"), f"coverage.requirements[{index}].requirementId")
        if requirement_id in mapped_ids:
            raise ValueError("each source requirement must be mapped exactly once")
        mapped_ids.append(requirement_id)
        disposition = mapping.get("disposition")
        if disposition not in {"modeled", "reference_only"}:
            raise ValueError(f"coverage.requirements[{index}].disposition is unsupported")
        refs = mapping.get("geometryRefs")
        if not isinstance(refs, list) or len(refs) > 132:
            raise ValueError(f"coverage.requirements[{index}].geometryRefs must be a bounded array")
        validated_refs = [_bounded_string(item, f"coverage.requirements[{index}].geometryRefs[{ref_index}]", 96)
                          for ref_index, item in enumerate(refs)]
        if len(set(validated_refs)) != len(validated_refs):
            raise ValueError("coverage geometry references must be unique per requirement")
        if any(reference not in feature_refs for reference in validated_refs):
            raise ValueError("coverage requirement references unknown geometry")
        corroborates = mapping.get("corroboratesRequirementId")
        if corroborates is not None:
            corroborates = _feature_id(corroborates, f"coverage.requirements[{index}].corroboratesRequirementId")
        semantic = mapping.get("sourceSemantic")
        if not isinstance(semantic, dict):
            raise ValueError(f"coverage.requirements[{index}].sourceSemantic must be an object")
        _exact_keys(semantic, {"sourceSha256", "geometryBinding"}, f"coverage.requirements[{index}].sourceSemantic")
        semantic_digest = semantic.get("sourceSha256")
        if not isinstance(semantic_digest, str) or SHA256_PATTERN.fullmatch(semantic_digest) is None:
            raise ValueError(f"coverage.requirements[{index}].sourceSemantic.sourceSha256 must be a SHA-256 digest")
        geometry_binding = semantic.get("geometryBinding")
        if geometry_binding not in {"required", "non_geometric"}:
            raise ValueError(f"coverage.requirements[{index}].sourceSemantic.geometryBinding is unsupported")
        if geometry_binding == "required" and disposition != "modeled":
            raise ValueError(f"geometry-binding requirement {requirement_id} must be modeled or corroborated")
        if geometry_binding == "non_geometric" and disposition != "reference_only":
            raise ValueError(f"non-geometric requirement {requirement_id} cannot define CAD geometry")
        if disposition == "modeled" and not validated_refs:
            raise ValueError("modeled requirements must reference geometry")
        if disposition == "reference_only":
            if validated_refs:
                raise ValueError("reference-only requirements cannot reference geometry")
            if corroborates is not None:
                raise ValueError("reference-only requirements cannot corroborate geometry")
            continue
        if corroborates is None:
            for reference in validated_refs:
                if reference in defining_owner_by_ref:
                    raise ValueError(f"geometry feature {reference} has more than one defining requirement")
                defining_owner_by_ref[reference] = requirement_id
            defining_mappings[requirement_id] = set(validated_refs)
            continue
        defining_refs = defining_mappings.get(corroborates)
        if defining_refs is None:
            raise ValueError(f"corroborating requirement {requirement_id} must name an earlier defining requirement")
        if any(reference not in defining_refs for reference in validated_refs):
            raise ValueError(f"corroborating requirement {requirement_id} geometryRefs must be a subset of {corroborates}")
    if mapped_ids != requirement_ids:
        raise ValueError("coverage mappings must exactly match the bound source requirements in order")
    missing = feature_refs - set(defining_owner_by_ref)
    if missing:
        raise ValueError(f"geometry feature {sorted(missing)[0]} has no defining source requirement")
    assertions = coverage.get("assertions")
    if not isinstance(assertions, list) or len(assertions) > 256:
        raise ValueError("coverage.assertions must be a bounded array")
    mapping_by_id = {mapping["requirementId"]: mapping for mapping in mappings}
    hole_facts = {hole["id"]: ({"kind": "l_angle", "face": hole["face"], "diameter": float(hole["diameter"]),
                                "longitudinal": float(hole["longitudinal"]), "offsetFromBend": float(hole["offsetFromBend"])}
                               if normalized["kind"] == "l_angle_v1" else
                               {"kind": "sketch", "face": "unspecified", "diameter": float(hole["diameter"]),
                                "x": float(hole["x"]), "y": float(hole["y"])})
                  for hole in normalized["holes"]}
    if normalized["kind"] == "l_angle_v1":
        numeric_facts = {name: float(normalized[name]) for name in ("length", "legA", "legB", "thickness")}
    else:
        numeric_facts = {"depth": float(normalized["depth"])}
        outer = value["geometry"]["outer"]
        if outer.get("kind") == "rectangle":
            numeric_facts.update({"outer.width": float(outer["width"]), "outer.height": float(outer["height"])})
    asserted_holes: set[str] = set()
    asserted_numbers: set[str] = set()
    assertion_kinds: set[tuple[str, str]] = set()
    for index, assertion in enumerate(assertions):
        if not isinstance(assertion, dict):
            raise ValueError(f"coverage.assertions[{index}] must be an object")
        requirement_id = _feature_id(assertion.get("requirementId"), f"coverage.assertions[{index}].requirementId")
        mapping = mapping_by_id.get(requirement_id)
        if not isinstance(mapping, dict) or mapping.get("disposition") != "modeled":
            raise ValueError("source assertions must bind a modeled requirement")
        assertion_kind = assertion.get("kind")
        if not isinstance(assertion_kind, str):
            raise ValueError(f"coverage.assertions[{index}].kind is unsupported")
        assertion_key = (requirement_id, assertion_kind)
        if assertion_key in assertion_kinds:
            raise ValueError(f"source requirement {requirement_id} repeats assertion kind {assertion.get('kind')}")
        assertion_kinds.add(assertion_key)
        if assertion.get("kind") == "dimensions":
            _exact_keys(assertion, {"requirementId", "kind", "values"}, f"coverage.assertions[{index}]")
            values = assertion.get("values")
            if not isinstance(values, list) or not 1 <= len(values) <= 8:
                raise ValueError(f"coverage.assertions[{index}].values is invalid")
            local_refs: set[str] = set()
            for value_index, item in enumerate(values):
                if not isinstance(item, dict):
                    raise ValueError(f"coverage.assertions[{index}].values[{value_index}] is invalid")
                _exact_keys(item, {"geometryRef", "value"}, f"coverage.assertions[{index}].values[{value_index}]")
                geometry_ref = _bounded_string(item.get("geometryRef"), f"coverage.assertions[{index}].values[{value_index}].geometryRef", 96)
                if geometry_ref in local_refs:
                    raise ValueError(f"source requirement {requirement_id} repeats dimension {geometry_ref}")
                local_refs.add(geometry_ref)
                actual_value = _number(item.get("value"), f"coverage.assertions[{index}].values[{value_index}].value")
                if geometry_ref not in numeric_facts or abs(actual_value - numeric_facts[geometry_ref]) > 1e-9:
                    raise ValueError(f"source dimension {geometry_ref} does not match geometry")
                if geometry_ref not in mapping["geometryRefs"]:
                    raise ValueError(f"source dimension {geometry_ref} is not mapped by its requirement")
                if mapping.get("corroboratesRequirementId") is None:
                    if geometry_ref in asserted_numbers:
                        raise ValueError(f"source dimension {geometry_ref} has more than one defining assertion")
                    asserted_numbers.add(geometry_ref)
            continue
        if assertion.get("kind") != "hole_pattern" or assertion.get("face") not in {"top", "vertical", "unspecified"}:
            raise ValueError(f"coverage.assertions[{index}] is unsupported")
        count = assertion.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 128:
            raise ValueError(f"coverage.assertions[{index}].count is invalid")
        diameter = _number(assertion.get("diameter"), f"coverage.assertions[{index}].diameter", minimum=0.01, maximum=1000)
        hole_refs = [reference for reference in mapping["geometryRefs"] if reference.startswith("hole:")]
        if len(hole_refs) != count:
            raise ValueError(f"source hole count for {requirement_id} does not match mapped geometry")
        facts = [hole_facts.get(reference[5:]) for reference in hole_refs]
        if any(hole is None for hole in facts):
            raise ValueError("source hole assertion references missing geometry")
        if all(hole["kind"] == "l_angle" for hole in facts):
            _exact_keys(assertion, {"requirementId", "kind", "face", "count", "diameter", "longitudinal", "offsetFromBend"}, f"coverage.assertions[{index}]")
            stations = assertion.get("longitudinal")
            if assertion["face"] == "unspecified" or not isinstance(stations, list) or len(stations) != count:
                raise ValueError("L-angle source hole stations must match the source count and face")
            stations = [_number(item, f"coverage.assertions[{index}].longitudinal[{station_index}]")
                        for station_index, item in enumerate(stations)]
            if any(stations[station_index] <= stations[station_index - 1] for station_index in range(1, len(stations))):
                raise ValueError("L-angle source hole stations must be unique and strictly ascending")
            expected_stations = sorted(float(hole["longitudinal"]) for hole in facts)
            if any(abs(actual - expected) > 1e-9 for actual, expected in zip(stations, expected_stations)):
                raise ValueError(f"source hole stations for {requirement_id} do not match mapped geometry")
            offset = _number(assertion.get("offsetFromBend"), f"coverage.assertions[{index}].offsetFromBend", maximum=1000)
            if any(abs(float(hole["offsetFromBend"]) - offset) > 1e-9 for hole in facts):
                raise ValueError(f"source hole bend offset for {requirement_id} does not match mapped geometry")
        elif all(hole["kind"] == "sketch" for hole in facts):
            _exact_keys(assertion, {"requirementId", "kind", "face", "count", "diameter", "centers"}, f"coverage.assertions[{index}]")
            centers = assertion.get("centers")
            if assertion["face"] != "unspecified" or not isinstance(centers, list) or len(centers) != count:
                raise ValueError("sketch source hole centers must match the source count")
            validated_centers: list[tuple[float, float]] = []
            for center_index, center in enumerate(centers):
                if not isinstance(center, dict):
                    raise ValueError(f"coverage.assertions[{index}].centers[{center_index}] is invalid")
                _exact_keys(center, {"x", "y"}, f"coverage.assertions[{index}].centers[{center_index}]")
                validated_centers.append((_number(center.get("x"), f"coverage.assertions[{index}].centers[{center_index}].x"),
                                          _number(center.get("y"), f"coverage.assertions[{index}].centers[{center_index}].y")))
            if validated_centers != sorted(set(validated_centers)):
                raise ValueError("sketch source hole centers must be unique and sorted by x then y")
            expected_centers = sorted((float(hole["x"]), float(hole["y"])) for hole in facts)
            if validated_centers != expected_centers:
                raise ValueError(f"source hole centers for {requirement_id} do not match mapped geometry")
        else:
            raise ValueError("one source hole assertion cannot mix geometry kinds")
        for reference in hole_refs:
            hole = hole_facts.get(reference[5:])
            if hole is None or abs(float(hole["diameter"]) - diameter) > 1e-9:
                raise ValueError(f"source hole diameter for {requirement_id} does not match mapped geometry")
            if assertion["face"] != "unspecified" and hole["face"] != assertion["face"]:
                raise ValueError(f"source hole face for {requirement_id} does not match mapped geometry")
            if mapping.get("corroboratesRequirementId") is None:
                asserted_holes.add(reference)
    for identifier in hole_facts:
        if f"hole:{identifier}" not in asserted_holes:
            raise ValueError(f"geometry hole {identifier} has no typed source hole assertion")
    for geometry_ref in numeric_facts:
        if geometry_ref not in asserted_numbers:
            raise ValueError(f"geometry dimension {geometry_ref} has no typed source assertion")
    coverage_digest = coverage.get("coverageSha256")
    if not isinstance(coverage_digest, str) or SHA256_PATTERN.fullmatch(coverage_digest) is None:
        raise ValueError("coverage.coverageSha256 must be a SHA-256 digest")
    expected_digest = sha256(canonical_bytes({"sourceBinding": source, "requirements": mappings, "assertions": assertions}))
    if coverage_digest != expected_digest:
        raise ValueError("coverage digest does not match the bound source requirements")
    if len(canonical_bytes(value)) > MAX_CAD_REQUEST_BYTES:
        raise ValueError("CAD request exceeds the bounded payload size")
    normalized.update({"partName": part_name, "sourceBinding": source,
                       "coverageSha256": coverage_digest, "requirementIds": requirement_ids,
                       "assertionCount": len(assertions)})
    return normalized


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
    holes = normalized["holes"]
    if normalized["kind"] == "sketch_extrude_v2":
        polygon = normalized["polygon"]
        depth = float(normalized["depth"])
        profile_area = abs(sum(
            polygon[index][0] * polygon[(index + 1) % len(polygon)][1]
            - polygon[(index + 1) % len(polygon)][0] * polygon[index][1]
            for index in range(len(polygon))
        )) / 2
        hole_area = sum(math.pi * (float(hole["diameter"]) / 2) ** 2 for hole in holes)
        material_area = profile_area - hole_area
        if material_area <= 1e-9:
            raise ValueError("request does not leave a positive material area")
        minimum_x = min(point[0] for point in polygon)
        maximum_x = max(point[0] for point in polygon)
        minimum_y = min(point[1] for point in polygon)
        maximum_y = max(point[1] for point in polygon)
        return {
            "kind": normalized["kind"], "profileAreaMm2": profile_area, "materialAreaMm2": material_area,
            "volumeMm3": material_area * depth,
            "boundingBoxMm": {"x": maximum_x - minimum_x, "y": maximum_y - minimum_y, "z": depth},
            "holes": [{"id": hole["id"], "axis": "z", "centerX": hole["x"], "centerY": hole["y"],
                       "centerZ": depth / 2, "radius": float(hole["diameter"]) / 2, "span": depth}
                      for hole in holes],
        }

    length = float(normalized["length"])
    leg_a = float(normalized["legA"])
    leg_b = float(normalized["legB"])
    thickness = float(normalized["thickness"])
    section_area = thickness * leg_a + thickness * leg_b - thickness * thickness
    hole_volume = sum(math.pi * (float(hole["diameter"]) / 2) ** 2 * thickness for hole in holes)
    volume = section_area * length - hole_volume
    if volume <= 1e-9:
        raise ValueError("L-angle request does not leave a positive material volume")
    expected_holes = []
    for hole in holes:
        x = -length / 2 + float(hole["longitudinal"])
        radius = float(hole["diameter"]) / 2
        offset = float(hole["offsetFromBend"])
        if hole["face"] == "top":
            expected_holes.append({"id": hole["id"], "face": "top", "axis": "z", "centerX": x,
                                   "centerY": offset, "centerZ": leg_b - thickness / 2,
                                   "radius": radius, "span": thickness})
        else:
            expected_holes.append({"id": hole["id"], "face": "vertical", "axis": "y", "centerX": x,
                                   "centerY": thickness / 2, "centerZ": leg_b - offset,
                                   "radius": radius, "span": thickness})
    return {
        "kind": normalized["kind"], "sectionAreaMm2": section_area, "materialAreaMm2": section_area,
        "volumeMm3": volume, "boundingBoxMm": {"x": length, "y": leg_a, "z": leg_b},
        "holes": expected_holes,
    }


def _assert_close(actual: float, expected: float, tolerance: float, message: str) -> None:
    if not math.isfinite(actual) or abs(actual - expected) > tolerance:
        raise RuntimeError(message)


def validate_cylindrical_features(
    shapes: list[object], expected_holes: list[dict[str, object]], scale: float, label: str,
) -> list[dict[str, object]]:
    """Match every cylindrical face to one typed request hole in the fixed global frame."""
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
                minimum_x, minimum_y, minimum_z, maximum_x, maximum_y, maximum_z = bounds.Get()
                actual.append({
                    "locationX": float(location.X()), "locationY": float(location.Y()), "locationZ": float(location.Z()),
                    "radius": float(cylinder.Radius()),
                    "axisX": float(axis.X()), "axisY": float(axis.Y()), "axisZ": float(axis.Z()),
                    "spanX": float(maximum_x - minimum_x), "spanY": float(maximum_y - minimum_y), "spanZ": float(maximum_z - minimum_z),
                })
            explorer.Next()
    if len(actual) != len(expected_holes):
        raise RuntimeError(f"{label} cylindrical feature count differs from the request")

    tolerance = max(1e-5, scale * 1e-7)
    remaining = list(actual)
    matched: list[dict[str, object]] = []
    for expected in expected_holes:
        axis = str(expected["axis"])
        perpendicular = {
            "x": (("locationY", "centerY"), ("locationZ", "centerZ")),
            "y": (("locationX", "centerX"), ("locationZ", "centerZ")),
            "z": (("locationX", "centerX"), ("locationY", "centerY")),
        }[axis]
        axis_components = {"x": "axisX", "y": "axisY", "z": "axisZ"}
        span_field = {"x": "spanX", "y": "spanY", "z": "spanZ"}[axis]
        match_index = next((
            index for index, candidate in enumerate(remaining)
            if all(abs(float(candidate[actual_name]) - float(expected[expected_name])) <= tolerance
                   for actual_name, expected_name in perpendicular)
            and abs(float(candidate["radius"]) - float(expected["radius"])) <= tolerance
            and abs(abs(float(candidate[axis_components[axis]])) - 1) <= 1e-7
            and all(abs(float(candidate[axis_components[other]])) <= 1e-7 for other in "xyz" if other != axis)
        ), None)
        if match_index is None:
            raise RuntimeError(f"{label} hole position or radius differs from the request")
        candidate = remaining.pop(match_index)
        _assert_close(float(candidate[span_field]), float(expected["span"]), max(1e-4, float(expected["span"]) * 1e-6), f"{label} hole is not through-depth")
        matched.append({
            "id": expected["id"], "axis": axis,
            "centerX": round(float(expected["centerX"]), 6),
            "centerY": round(float(expected["centerY"]), 6),
            "centerZ": round(float(expected["centerZ"]), 6),
            "radius": round(float(candidate["radius"]), 6), "span": round(float(expected["span"]), 6),
        })
    return sorted(matched, key=lambda item: str(item["id"]))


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
    holes = normalized["holes"]
    if normalized["kind"] == "sketch_extrude_v2":
        polygon = normalized["polygon"]
        solid = cq.Workplane("XY").polyline(polygon).close().extrude(normalized["depth"])
        for hole in holes:
            cutter = cq.Workplane("XY").moveTo(hole["x"], hole["y"]).circle(hole["diameter"] / 2).extrude(normalized["depth"])
            solid = solid.cut(cutter)
    else:
        length = float(normalized["length"])
        leg_a = float(normalized["legA"])
        leg_b = float(normalized["legB"])
        thickness = float(normalized["thickness"])
        horizontal = cq.Workplane("XY").box(length, leg_a, thickness, centered=(True, False, False)).translate((0, 0, leg_b - thickness))
        vertical = cq.Workplane("XY").box(length, thickness, leg_b, centered=(True, False, False))
        solid = horizontal.union(vertical)
        for hole in holes:
            x = -length / 2 + float(hole["longitudinal"])
            offset = float(hole["offsetFromBend"])
            if hole["face"] == "top":
                y = offset
                cutter = cq.Workplane("XY").moveTo(x, y).circle(hole["diameter"] / 2).extrude(thickness).translate((0, 0, leg_b - thickness))
            else:
                z = leg_b - offset
                plane = cq.Plane(origin=(x, 0, z), xDir=(1, 0, 0), normal=(0, 1, 0))
                cutter = cq.Workplane(plane).circle(hole["diameter"] / 2).extrude(thickness)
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
    scale = max(float(value) for value in requested_bounds.values())
    hole_features = validate_cylindrical_features([shape.wrapped], invariants["holes"], scale, "CAD kernel")
    profile_area = float(invariants.get("profileAreaMm2", invariants.get("sectionAreaMm2", 0.0)))
    verification = {
        "cadqueryVersion": getattr(cq, "__version__", "unknown"),
        "volumeMm3": round(float(shape.Volume()), 6),
        "boundingBoxMm": {"x": round(bounds.xlen, 6), "y": round(bounds.ylen, 6), "z": round(bounds.zlen, 6)},
        "throughHoleCount": len(holes),
        "requestInvariantValidation": {
            "geometryKind": normalized["kind"],
            "profileAreaMm2": round(profile_area, 6),
            "materialAreaMm2": round(float(invariants["materialAreaMm2"]), 6),
            "expectedVolumeMm3": round(requested_volume, 6),
            "holeFeatures": hole_features,
        },
        "sourceCoverageValidation": {
            "intakeSha256": normalized["sourceBinding"]["intakeSha256"],
            "reviewSha256": normalized["sourceBinding"]["reviewSha256"],
            "coverageSha256": normalized["coverageSha256"],
            "requirementCount": len(normalized["requirementIds"]),
            "assertionCount": normalized["assertionCount"],
            "complete": True,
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
        list(scene.prototype_shapes.values()), invariants["holes"], max(expected_spans), "STEP round-trip",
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
            if evidence_hash != normalized["coverageSha256"]:
                raise ValueError("approval evidence digest must equal the request source-coverage digest")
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
