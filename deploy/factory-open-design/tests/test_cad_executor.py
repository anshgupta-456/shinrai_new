from __future__ import annotations

import importlib.util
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
        with self.assertRaisesRegex(ValueError, "outside"):
            cad.validate_request(outside)

    def test_canonical_hash_is_order_independent(self) -> None:
        first = cad.sha256(cad.canonical_bytes(request()))
        reversed_order = dict(reversed(list(request().items())))
        self.assertEqual(first, cad.sha256(cad.canonical_bytes(reversed_order)))


if __name__ == "__main__":
    unittest.main()
