from __future__ import annotations

import importlib.util
import base64
import math
import re
import unittest
from pathlib import Path


PATH = Path(__file__).parents[1] / "cad-executor" / "server.py"
SPEC = importlib.util.spec_from_file_location("factory_cad_executor", PATH)
assert SPEC is not None and SPEC.loader is not None
cad = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cad)


def source_semantic(requirement_id: str, geometry_binding: str = "required") -> dict:
    semantic_record = {
        "id": requirement_id,
        "label": requirement_id,
        "verbatim": requirement_id,
        "normalized": requirement_id,
    }
    return {
        "sourceSha256": cad.sha256(cad.canonical_bytes(semantic_record)),
        "geometryBinding": geometry_binding,
    }


def persisted_requirement(value: dict) -> dict:
    return {
        **value,
        "sourceSemantic": source_semantic(
            value["requirementId"],
            "non_geometric" if value["disposition"] == "reference_only" else "required",
        ),
    }


def request() -> dict:
    source = {"intakeSha256": "a" * 64, "reviewSha256": "b" * 64,
              "requirementIds": ["req-width", "req-height", "req-depth", "req-holes"]}
    requirements = [
        {"requirementId": "req-width", "disposition": "modeled", "geometryRefs": ["outer.width"], "corroboratesRequirementId": None},
        {"requirementId": "req-height", "disposition": "modeled", "geometryRefs": ["outer.height"], "corroboratesRequirementId": None},
        {"requirementId": "req-depth", "disposition": "modeled", "geometryRefs": ["depth"], "corroboratesRequirementId": None},
        {"requirementId": "req-holes", "disposition": "modeled", "geometryRefs": ["hole:left", "hole:right"], "corroboratesRequirementId": None},
    ]
    requirements = [persisted_requirement(value) for value in requirements]
    assertions = [
        {"requirementId": "req-width", "kind": "dimensions", "values": [{"geometryRef": "outer.width", "value": 100}]},
        {"requirementId": "req-height", "kind": "dimensions", "values": [{"geometryRef": "outer.height", "value": 60}]},
        {"requirementId": "req-depth", "kind": "dimensions", "values": [{"geometryRef": "depth", "value": 3}]},
        {"requirementId": "req-holes", "kind": "hole_pattern", "face": "unspecified", "count": 2, "diameter": 8,
         "centers": [{"x": -30, "y": 0}, {"x": 30, "y": 0}]},
    ]
    return {
        "schemaVersion": 2, "units": "mm", "partName": "mounting plate",
        "geometry": {"kind": "sketch_extrude_v2", "depth": 3,
                     "outer": {"kind": "rectangle", "width": 100, "height": 60},
                     "holes": [{"id": "left", "x": -30, "y": 0, "diameter": 8},
                               {"id": "right", "x": 30, "y": 0, "diameter": 8}]},
        "sourceBinding": source,
        "coverage": {"requirements": requirements, "assertions": assertions,
                     "coverageSha256": cad.sha256(cad.canonical_bytes({"sourceBinding": source, "requirements": requirements, "assertions": assertions}))},
        "assumptions": [], "unresolvedDecisions": [],
    }


def l_angle_request() -> dict:
    positions = [100 + 440 * index for index in range(6)]
    holes = [
        *[{"id": f"top-{index + 1}", "face": "top", "longitudinal": position,
           "offsetFromBend": 30, "diameter": 5} for index, position in enumerate(positions)],
        *[{"id": f"vertical-{index + 1}", "face": "vertical", "longitudinal": position,
           "offsetFromBend": 60, "diameter": 12} for index, position in enumerate(positions)],
    ]
    ids = ["req-length", "req-legs", "req-thickness", "req-top-holes", "req-vertical-holes", "req-material"]
    source = {"intakeSha256": "c" * 64, "reviewSha256": "d" * 64, "requirementIds": ids}
    requirements = [
        {"requirementId": "req-length", "disposition": "modeled", "geometryRefs": ["length"], "corroboratesRequirementId": None},
        {"requirementId": "req-legs", "disposition": "modeled", "geometryRefs": ["legA", "legB"], "corroboratesRequirementId": None},
        {"requirementId": "req-thickness", "disposition": "modeled", "geometryRefs": ["thickness"], "corroboratesRequirementId": None},
        {"requirementId": "req-top-holes", "disposition": "modeled", "geometryRefs": [f"hole:top-{index + 1}" for index in range(6)], "corroboratesRequirementId": None},
        {"requirementId": "req-vertical-holes", "disposition": "modeled", "geometryRefs": [f"hole:vertical-{index + 1}" for index in range(6)], "corroboratesRequirementId": None},
        {"requirementId": "req-material", "disposition": "reference_only", "geometryRefs": [], "corroboratesRequirementId": None},
    ]
    requirements = [persisted_requirement(value) for value in requirements]
    assertions = [
        {"requirementId": "req-length", "kind": "dimensions", "values": [{"geometryRef": "length", "value": 2400}]},
        {"requirementId": "req-legs", "kind": "dimensions", "values": [{"geometryRef": "legA", "value": 40}, {"geometryRef": "legB", "value": 80}]},
        {"requirementId": "req-thickness", "kind": "dimensions", "values": [{"geometryRef": "thickness", "value": 6}]},
        {"requirementId": "req-top-holes", "kind": "hole_pattern", "face": "top", "count": 6, "diameter": 5,
         "longitudinal": positions, "offsetFromBend": 30},
        {"requirementId": "req-vertical-holes", "kind": "hole_pattern", "face": "vertical", "count": 6, "diameter": 12,
         "longitudinal": positions, "offsetFromBend": 60},
    ]
    return {"schemaVersion": 2, "units": "mm", "partName": "636 L-angle",
            "geometry": {"kind": "l_angle_v1", "length": 2400, "legA": 40, "legB": 80,
                         "thickness": 6, "holes": holes}, "sourceBinding": source,
            "coverage": {"requirements": requirements, "assertions": assertions,
                         "coverageSha256": cad.sha256(cad.canonical_bytes({"sourceBinding": source, "requirements": requirements, "assertions": assertions}))},
            "assumptions": [], "unresolvedDecisions": []}


def redigest_coverage(value: dict) -> dict:
    coverage = value["coverage"]
    coverage["coverageSha256"] = cad.sha256(cad.canonical_bytes({
        "sourceBinding": value["sourceBinding"],
        "requirements": coverage["requirements"],
        "assertions": coverage["assertions"],
    }))
    return value


class CadExecutorTests(unittest.TestCase):
    def test_accepts_bounded_extrude_request(self) -> None:
        normalized = cad.validate_request(request())
        self.assertEqual(normalized["depth"], 3)
        self.assertEqual(len(normalized["holes"]), 2)

    def test_accepts_source_faithful_l_angle_with_two_face_hole_patterns(self) -> None:
        normalized = cad.validate_request(l_angle_request())
        self.assertEqual(normalized["kind"], "l_angle_v1")
        self.assertEqual(len(normalized["holes"]), 12)
        invariants = cad.request_invariants(normalized)
        expected = (6 * 40 + 6 * 80 - 6 * 6) * 2400 - 6 * math.pi * 2.5 ** 2 * 6 - 6 * math.pi * 6 ** 2 * 6
        self.assertAlmostEqual(invariants["volumeMm3"], expected)
        self.assertEqual(invariants["boundingBoxMm"], {"x": 2400.0, "y": 40.0, "z": 80.0})
        self.assertEqual({hole["axis"] for hole in invariants["holes"]}, {"y", "z"})

    def test_rejects_legacy_schema_and_source_hole_count_contradiction(self) -> None:
        legacy = request()
        legacy["schemaVersion"] = 1
        with self.assertRaisesRegex(ValueError, "schemaVersion 2"):
            cad.validate_request(legacy)
        mismatch = l_angle_request()
        next(assertion for assertion in mismatch["coverage"]["assertions"] if assertion["kind"] == "hole_pattern" and assertion["face"] == "top")["count"] = 5
        digest_input = {"sourceBinding": mismatch["sourceBinding"],
                        "requirements": mismatch["coverage"]["requirements"],
                        "assertions": mismatch["coverage"]["assertions"]}
        mismatch["coverage"]["coverageSha256"] = cad.sha256(cad.canonical_bytes(digest_input))
        with self.assertRaisesRegex(ValueError, "source hole count"):
            cad.validate_request(mismatch)
        wrong_station = l_angle_request()
        next(hole for hole in wrong_station["geometry"]["holes"] if hole["id"] == "top-6")["longitudinal"] = 2260
        with self.assertRaisesRegex(ValueError, "source hole stations"):
            cad.validate_request(wrong_station)

    def test_rejects_reference_only_omission_of_geometry_binding_requirements(self) -> None:
        omitted_holes = request()
        omitted_holes["geometry"]["holes"] = []
        hole_mapping = next(
            item for item in omitted_holes["coverage"]["requirements"]
            if item["requirementId"] == "req-holes"
        )
        hole_mapping.update({"disposition": "reference_only", "geometryRefs": []})
        omitted_holes["coverage"]["assertions"] = [
            item for item in omitted_holes["coverage"]["assertions"]
            if item["requirementId"] != "req-holes"
        ]
        with self.assertRaisesRegex(ValueError, "geometry-binding requirement req-holes must be modeled"):
            cad.validate_request(redigest_coverage(omitted_holes))

        for requirement_id in ("req-length", "req-legs", "req-thickness", "req-top-holes"):
            omitted = l_angle_request()
            mapping = next(
                item for item in omitted["coverage"]["requirements"]
                if item["requirementId"] == requirement_id
            )
            mapping.update({"disposition": "reference_only", "geometryRefs": []})
            omitted["coverage"]["assertions"] = [
                item for item in omitted["coverage"]["assertions"]
                if item["requirementId"] != requirement_id
            ]
            with self.subTest(requirement_id=requirement_id):
                with self.assertRaisesRegex(ValueError, f"geometry-binding requirement {requirement_id} must be modeled"):
                    cad.validate_request(redigest_coverage(omitted))

        forged_process_owner = l_angle_request()
        process_mapping = forged_process_owner["coverage"]["requirements"][-1]
        process_mapping.update({"disposition": "modeled", "geometryRefs": ["length"]})
        with self.assertRaisesRegex(ValueError, "non-geometric requirement req-material cannot define CAD geometry"):
            cad.validate_request(redigest_coverage(forged_process_owner))

    def test_requires_one_defining_owner_and_explicit_earlier_corroboration(self) -> None:
        corroborated = l_angle_request()
        corroborated["sourceBinding"]["requirementIds"].insert(1, "req-length-second-view")
        corroborated["coverage"]["requirements"].insert(1, {
            "requirementId": "req-length-second-view",
            "disposition": "modeled",
            "geometryRefs": ["length"],
            "corroboratesRequirementId": "req-length",
            "sourceSemantic": source_semantic("req-length-second-view"),
        })
        corroborated["coverage"]["assertions"].insert(1, {
            "requirementId": "req-length-second-view",
            "kind": "dimensions",
            "values": [{"geometryRef": "length", "value": 2400}],
        })
        self.assertEqual(cad.validate_request(redigest_coverage(corroborated))["kind"], "l_angle_v1")

        duplicate_owner = l_angle_request()
        duplicate_owner["coverage"]["requirements"][1]["geometryRefs"].append("length")
        with self.assertRaisesRegex(ValueError, "more than one defining requirement"):
            cad.validate_request(redigest_coverage(duplicate_owner))

        future_target = l_angle_request()
        future_target["coverage"]["requirements"][0]["corroboratesRequirementId"] = "req-legs"
        with self.assertRaisesRegex(ValueError, "earlier defining requirement"):
            cad.validate_request(redigest_coverage(future_target))

        outside_subset = l_angle_request()
        outside_subset["coverage"]["requirements"][1]["corroboratesRequirementId"] = "req-length"
        with self.assertRaisesRegex(ValueError, "must be a subset"):
            cad.validate_request(redigest_coverage(outside_subset))

        reference_corroboration = l_angle_request()
        reference_corroboration["coverage"]["requirements"][-1]["corroboratesRequirementId"] = "req-length"
        with self.assertRaisesRegex(ValueError, "reference-only requirements cannot corroborate"):
            cad.validate_request(redigest_coverage(reference_corroboration))

    def test_rejects_unresolved_or_outside_geometry(self) -> None:
        unresolved = request()
        unresolved["unresolvedDecisions"] = ["thickness"]
        with self.assertRaisesRegex(ValueError, "unresolvedDecisions"):
            cad.validate_request(unresolved)
        outside = request()
        outside["geometry"]["holes"][0]["x"] = 500
        with self.assertRaisesRegex(ValueError, "does not fit"):
            cad.validate_request(outside)

        clips_edge = request()
        clips_edge["geometry"]["holes"][0] = {"id": "left", "x": 47, "y": 0, "diameter": 8}
        with self.assertRaisesRegex(ValueError, "does not fit"):
            cad.validate_request(clips_edge)

    def test_rejects_every_polygon_profile_and_overlapping_holes(self) -> None:
        simple_polygon = request()
        simple_polygon["geometry"]["outer"] = {
            "kind": "polygon",
            "points": [[-10, -10], [10, -10], [10, 10], [-10, 10]],
        }
        with self.assertRaisesRegex(ValueError, "not source-verifiable"):
            cad.validate_request(simple_polygon)

        crossed_polygon = request()
        crossed_polygon["geometry"]["outer"] = {
            "kind": "polygon",
            "points": [[-10, -10], [10, 10], [-10, 10], [10, -10]],
        }
        with self.assertRaisesRegex(ValueError, "not source-verifiable"):
            cad.validate_request(crossed_polygon)

        overlap = request()
        overlap["geometry"]["holes"] = [
            {"id": "left", "x": 0, "y": 0, "diameter": 10},
            {"id": "right", "x": 8, "y": 0, "diameter": 10},
        ]
        with self.assertRaisesRegex(ValueError, "overlaps"):
            cad.validate_request(overlap)

    def test_rejects_unbounded_or_dishonest_request_metadata(self) -> None:
        extra = request()
        extra["executorOptions"] = {"script": "arbitrary"}
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            cad.validate_request(extra)

        malformed_evidence = request()
        malformed_evidence["sourceBinding"]["pagePath"] = "/tmp/source.pdf"
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            cad.validate_request(malformed_evidence)

        too_many_evidence = request()
        too_many_evidence["sourceBinding"]["requirementIds"] = [f"req-{index}" for index in range(257)]
        with self.assertRaisesRegex(ValueError, "1..256"):
            cad.validate_request(too_many_evidence)

        for assumption in (
            "Omit the two visible holes because their placement is unresolved",
            "目視できる穴を除外する",
        ):
            dishonest = request()
            dishonest["assumptions"] = [assumption]
            with self.assertRaisesRegex(ValueError, "cannot be omitted"):
                cad.validate_request(dishonest)

        contradiction = request()
        contradiction["assumptions"] = ["The 6th top hole and all front holes are not included and treated as unresolved decisions."]
        with self.assertRaisesRegex(ValueError, "cannot be omitted"):
            cad.validate_request(contradiction)

        non_ascii_id = request()
        non_ascii_id["sourceBinding"]["requirementIds"][0] = "要件-1"
        with self.assertRaisesRegex(ValueError, "stable ASCII feature ID"):
            cad.validate_request(non_ascii_id)

        excessive_offset = l_angle_request()
        excessive_offset["geometry"]["holes"][0]["offsetFromBend"] = 1001
        with self.assertRaisesRegex(ValueError, "outside the supported range"):
            cad.validate_request(excessive_offset)

        unicode_bound = request()
        unicode_bound["partName"] = "😀" * 120
        cad.validate_request(unicode_bound)
        unicode_bound["partName"] += "😀"
        with self.assertRaisesRegex(ValueError, "partName must be a bounded"):
            cad.validate_request(unicode_bound)

        id_bound = request()
        eighty_character_id = "r" + "a" * 79
        id_bound["sourceBinding"]["requirementIds"][0] = eighty_character_id
        id_bound["coverage"]["requirements"][0]["requirementId"] = eighty_character_id
        id_bound["coverage"]["assertions"][0]["requirementId"] = eighty_character_id
        cad.validate_request(redigest_coverage(id_bound))
        excessive_id = request()
        eighty_one_character_id = "r" + "a" * 80
        excessive_id["sourceBinding"]["requirementIds"][0] = eighty_one_character_id
        excessive_id["coverage"]["requirements"][0]["requirementId"] = eighty_one_character_id
        excessive_id["coverage"]["assertions"][0]["requirementId"] = eighty_one_character_id
        with self.assertRaisesRegex(ValueError, "bounded non-empty string"):
            cad.validate_request(redigest_coverage(excessive_id))

    def test_pins_read_only_text_to_cad_step_validation(self) -> None:
        source = PATH.read_text(encoding="utf-8")
        self.assertIn('TEXT_TO_CAD_VERSION = "0.3.9"', source)
        self.assertIn("validate_step_with_text_to_cad", source)
        self.assertIn("validate_stl_derivative", source)
        self.assertIn('"engine": "Shinrai CAD"', source)
        self.assertIn('verification["shinraiCadValidation"]', source)
        self.assertIn('"l_angle_v1"', source)
        self.assertIn('cq.Plane(origin=(x, 0, z)', source)
        self.assertNotIn('.faces(">Z").workplane().center(x, y).hole', source)
        self.assertNotIn('"textToCadValidation"', source)
        self.assertNotIn("run_script_generator", source)
        self.assertIn('if self.path != "/v1/generate":', source)
        self.assertNotIn('"/v1/preview"', source)

    def test_request_invariants_are_independent_of_the_kernel(self) -> None:
        normalized = cad.validate_request(request())
        invariants = cad.request_invariants(normalized)
        expected_material_area = 100 * 60 - 2 * math.pi * 4 ** 2
        self.assertAlmostEqual(invariants["profileAreaMm2"], 6000)
        self.assertAlmostEqual(invariants["materialAreaMm2"], expected_material_area)
        self.assertAlmostEqual(invariants["volumeMm3"], expected_material_area * 3)
        self.assertEqual(invariants["boundingBoxMm"], {"x": 100.0, "y": 60.0, "z": 3.0})
        self.assertEqual(invariants["holes"], [
            {"id": "left", "axis": "z", "centerX": -30.0, "centerY": 0.0, "centerZ": 1.5, "radius": 4.0, "span": 3.0},
            {"id": "right", "axis": "z", "centerX": 30.0, "centerY": 0.0, "centerZ": 1.5, "radius": 4.0, "span": 3.0},
        ])

    def test_canonical_hash_is_order_independent(self) -> None:
        first = cad.sha256(cad.canonical_bytes(request()))
        reversed_order = dict(reversed(list(request().items())))
        self.assertEqual(first, cad.sha256(cad.canonical_bytes(reversed_order)))

    def test_uses_exact_cross_language_canonical_request_bytes(self) -> None:
        canonical = '{"large":1e+21,"micro":0.000001,"negativeZero":0,"tiny":1e-7,"unicode":"工場"}'
        request_value = {
            "large": 1e21,
            "micro": 0.000001,
            "negativeZero": 0,
            "tiny": 1e-7,
            "unicode": "工場",
        }
        decoded, digest = cad.decode_canonical_request({
            "request": request_value,
            "requestCanonicalBase64": base64.b64encode(canonical.encode("utf-8")).decode("ascii"),
        })
        self.assertEqual(decoded, request_value)
        self.assertEqual(digest, cad.sha256(canonical.encode("utf-8")))
        with self.assertRaisesRegex(ValueError, "differs from canonical"):
            cad.decode_canonical_request({
                "request": {**request_value, "tiny": 2e-7},
                "requestCanonicalBase64": base64.b64encode(canonical.encode("utf-8")).decode("ascii"),
            })

    def test_preview_culls_hidden_faces_instead_of_drawing_false_cutouts(self) -> None:
        class Vertex:
            def __init__(self, x: float, y: float, z: float) -> None:
                self.x, self.y, self.z = x, y, z

        class Shape:
            def tessellate(self, _tolerance: float) -> tuple[list[Vertex], list[tuple[int, int, int]]]:
                vertices = [Vertex(0, 0, 0), Vertex(1, 0, 0), Vertex(0, 1, 0)]
                return vertices, [(0, 2, 1), (0, 1, 2)]

        preview = cad.build_preview_svg(
            Shape(),
            {"boundingBoxMm": {"x": 1, "y": 1, "z": 1}},
        ).decode("utf-8")
        self.assertEqual(len(re.findall(r"<polygon\b", preview)), 1)
        self.assertIn('data-preview-kind="static-projection"', preview)
        self.assertIn("Static fallback CAD projection", preview)
        self.assertIn("Manufacturing export blocked", preview)


if __name__ == "__main__":
    unittest.main()
