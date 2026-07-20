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


def request() -> dict:
    return {
        "schemaVersion": 1, "units": "mm", "partName": "mounting plate",
        "geometry": {"kind": "sketch_extrude_v1", "depth": 3,
                     "outer": {"kind": "rectangle", "width": 100, "height": 60},
                     "holes": [{"x": -30, "y": 0, "diameter": 8}, {"x": 30, "y": 0, "diameter": 8}]},
        "evidence": [{"source": "drawing p1", "claim": "100 x 60 x 3, 2x dia 8"}],
        "assumptions": [], "unresolvedDecisions": [],
    }


class CadExecutorTests(unittest.TestCase):
    def test_accepts_bounded_extrude_request(self) -> None:
        normalized = cad.validate_request(request())
        self.assertEqual(normalized["depth"], 3)
        self.assertEqual(len(normalized["holes"]), 2)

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
        clips_edge["geometry"]["holes"][0] = {"x": 47, "y": 0, "diameter": 8}
        with self.assertRaisesRegex(ValueError, "does not fit"):
            cad.validate_request(clips_edge)

    def test_rejects_self_intersecting_profiles_and_overlapping_holes(self) -> None:
        crossed = request()
        crossed["geometry"]["outer"] = {
            "kind": "polygon",
            "points": [[-10, -10], [10, 10], [-10, 10], [10, -10]],
        }
        with self.assertRaisesRegex(ValueError, "non-self-intersecting"):
            cad.validate_request(crossed)

        overlap = request()
        overlap["geometry"]["holes"] = [
            {"x": 0, "y": 0, "diameter": 10},
            {"x": 8, "y": 0, "diameter": 10},
        ]
        with self.assertRaisesRegex(ValueError, "overlaps"):
            cad.validate_request(overlap)

    def test_rejects_unbounded_or_dishonest_request_metadata(self) -> None:
        extra = request()
        extra["executorOptions"] = {"script": "arbitrary"}
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            cad.validate_request(extra)

        malformed_evidence = request()
        malformed_evidence["evidence"][0]["pagePath"] = "/tmp/source.pdf"
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            cad.validate_request(malformed_evidence)

        too_many_evidence = request()
        too_many_evidence["evidence"] = [
            {"source": f"drawing p{index}", "claim": "dimension"} for index in range(33)
        ]
        with self.assertRaisesRegex(ValueError, "1..32"):
            cad.validate_request(too_many_evidence)

        for assumption in (
            "Omit the two visible holes because their placement is unresolved",
            "目視できる穴を除外する",
        ):
            dishonest = request()
            dishonest["assumptions"] = [assumption]
            with self.assertRaisesRegex(ValueError, "visible holes cannot be excluded"):
                cad.validate_request(dishonest)

    def test_pins_read_only_text_to_cad_step_validation(self) -> None:
        source = PATH.read_text(encoding="utf-8")
        self.assertIn('TEXT_TO_CAD_VERSION = "0.3.9"', source)
        self.assertIn("validate_step_with_text_to_cad", source)
        self.assertIn("validate_stl_derivative", source)
        self.assertIn('"engine": "Shinrai CAD"', source)
        self.assertIn('verification["shinraiCadValidation"]', source)
        self.assertIn('.moveTo(x, y).circle(diameter / 2)', source)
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
            {"x": -30.0, "y": 0.0, "radius": 4.0},
            {"x": 30.0, "y": 0.0, "radius": 4.0},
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
