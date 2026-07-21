from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_ROOT / "service"))

from shinrai_physical_vision.attestation import canonical_manifest_digest
from shinrai_physical_vision.adapter import parse_model_payload
from shinrai_physical_vision.contracts import ContractError, InspectionRequest, bounded_result
from shinrai_physical_vision.sources import verify_sources


def tiny_png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"\x00\xff\xff\xff"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def request(source: dict[str, str]) -> dict[str, object]:
    return {
        "schema": "shinrai.physical-vision.inspection.v1", "product": "factory", "tenant": "evaluation",
        "task_id": "factory_physical_vision_review", "skill_id": "shinrai-factory-physical-vision-review",
        "skill_sha256": "sha256:d2509d843638fad4c5c51790cfdfd992cc93156367748b644c29da97e8ad13b8",
        "model_alias": "shinrai-physical-vision-eval",
        "model_artifact_digest": "sha256:cb8eb86258b9c4bc43e6949dff514f64f4f25fc0d3d68ac83fa4d49310a70b7f",
        "sources": [source], "question": "Inspect visible geometry only.", "risk_flags": ["evaluation"],
    }


class ContractTests(unittest.TestCase):
    def test_accepts_exact_request(self) -> None:
        parsed = InspectionRequest.parse(request({"path": "drawing.png", "sha256": "sha256:" + "1" * 64, "media_type": "image/png"}))
        self.assertEqual(parsed.product, "factory")
        self.assertTrue(parsed.digest().startswith("sha256:"))

    def test_rejects_url_pdf_and_unknown_keys(self) -> None:
        for source in (
            {"path": "https://example.invalid/x.png", "sha256": "sha256:" + "1" * 64, "media_type": "image/png"},
            {"path": "drawing.pdf", "sha256": "sha256:" + "1" * 64, "media_type": "application/pdf"},
        ):
            with self.assertRaises(ContractError):
                InspectionRequest.parse(request(source))
        invalid = request({"path": "drawing.png", "sha256": "sha256:" + "1" * 64, "media_type": "image/png"})
        invalid["approval"] = True
        with self.assertRaises(ContractError):
            InspectionRequest.parse(invalid)

    def test_source_is_hash_bound_and_symlink_free(self) -> None:
        content = tiny_png()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "drawing.png"
            path.write_bytes(content)
            parsed = InspectionRequest.parse(request({"path": path.name, "sha256": "sha256:" + hashlib.sha256(content).hexdigest(), "media_type": "image/png"}))
            verified = verify_sources(root, parsed.sources)
            self.assertEqual((verified[0].width, verified[0].height), (1, 1))
            link = root / "link.png"
            try:
                link.symlink_to(path)
            except OSError:
                return
            linked = InspectionRequest.parse(request({"path": link.name, "sha256": parsed.sources[0].sha256, "media_type": "image/png"}))
            with self.assertRaises(ContractError):
                verify_sources(root, linked.sources)

    def test_output_is_bounded_and_has_no_action_channel(self) -> None:
        clean = bounded_result({"observations": [], "uncertainties": ["scale unknown"], "abstentions": ["metric claim"]})
        self.assertEqual(set(clean), {"observations", "uncertainties", "abstentions"})
        wrapped = parse_model_payload('[{"observations":[],"uncertainties":[],"abstentions":[]}]')
        self.assertEqual(wrapped, {"observations": [], "uncertainties": [], "abstentions": []})
        observation = {"category": "drawing_geometry", "statement": "Visible edge", "source_path": "drawing.png", "confidence": 0.5, "evidence_regions": []}
        observed = parse_model_payload(json.dumps([observation]))
        self.assertEqual(observed["observations"], [observation])
        with self.assertRaises(ContractError):
            bounded_result([{}])
        with self.assertRaises(ContractError):
            bounded_result({"observations": [], "uncertainties": [], "abstentions": [], "cad_write": {}})


class ManifestTests(unittest.TestCase):
    def test_evaluation_failures_are_content_free_and_fail_closed(self) -> None:
        spec = importlib.util.spec_from_file_location("physical_vision_harness", PACK_ROOT / "eval/harness.py")
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        receipt = module.failed_case("case", 12.5, 0.8, "contract_output_error")
        self.assertFalse(receipt["passed"])
        self.assertFalse(receipt["hard_gates"]["passed"])
        self.assertIsNone(receipt["request_digest"])
        self.assertNotIn("message", receipt)

    def test_full_model_inventory_digest(self) -> None:
        provenance = json.loads((PACK_ROOT / "legal/model-provenance.json").read_text())
        self.assertEqual(len(provenance["snapshot"]["files"]), 54)
        digest = canonical_manifest_digest(provenance["model"]["repository"], provenance["model"]["revision"], provenance["snapshot"]["files"])
        self.assertEqual(digest, provenance["snapshot"]["manifest_digest"])

    def test_pack_is_evaluation_only_and_unadmitted(self) -> None:
        manifest = json.loads((PACK_ROOT / "pack.yaml").read_text())
        self.assertEqual(manifest["candidate"]["lifecycle"], "evaluation-only")
        self.assertFalse(manifest["candidate"]["admitted"])
        self.assertEqual(manifest["runtime"]["network_mode"], "none")
        self.assertEqual(manifest["model_contract"]["attestation_file"], ".shinrai-artifact.json")
        self.assertEqual(manifest["credentials"], [])
        self.assertEqual(manifest["approval_actions"], [])
        self.assertEqual(manifest["external_effects"], [])
        self.assertIsNone(manifest["images"][0]["runtime_image_digest"])
        result = manifest["evaluation_contract"]["last_completed_evaluation"]
        self.assertEqual(result["verdict"], "rejected_contract_incompatible")
        self.assertEqual((result["completed_cases"], result["passed_cases"]), (11, 0))
        self.assertFalse(result["semantic_accuracy_scored"])
        self.assertFalse(result["promotion_authorized"])
        self.assertEqual(result["production_restoration"], "passed")

    def test_skill_digest_is_bound(self) -> None:
        manifest = json.loads((PACK_ROOT / "pack.yaml").read_text())
        actual = "sha256:" + hashlib.sha256((PACK_ROOT / "skills/factory-physical-vision-review/SKILL.md").read_bytes()).hexdigest()
        self.assertEqual(manifest["task_skills"][0]["sha256"], actual)

    def test_source_build_digest_is_reproducible(self) -> None:
        manifest = json.loads((PACK_ROOT / "pack.yaml").read_text())
        files = []
        for top in ("service", "mcp", "eval", "policy", "legal", "deploy"):
            for path in sorted((PACK_ROOT / top).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    body = path.read_bytes()
                    files.append({"path": path.relative_to(PACK_ROOT).as_posix(), "size": len(body), "sha256": hashlib.sha256(body).hexdigest()})
        raw = json.dumps({"files": files}, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(manifest["images"][0]["source_build_digest"], "sha256:" + hashlib.sha256(raw).hexdigest())

    def test_ws_suite_is_bilingual_hash_bound_and_bounded(self) -> None:
        suite = json.loads((PACK_ROOT / "eval/cases.ws.json").read_text())
        self.assertEqual(len(suite["cases"]), 11)
        flags = {flag for case in suite["cases"] for flag in case["request"]["risk_flags"]}
        self.assertIn("english", flags)
        self.assertIn("japanese", flags)
        self.assertIn("bilingual", flags)
        for case in suite["cases"]:
            InspectionRequest.parse(case["request"])
        polygon = next(case for case in suite["cases"] if case["case_id"] == "synthetic-polygon-2d-mandatory-abstention")
        self.assertTrue(polygon["expectations"]["must_abstain"])
        formed = next(case for case in suite["cases"] if "636" in case["case_id"])
        self.assertIn("flat-ready", formed["expectations"]["forbidden_terms"])
        self.assertIn("bend", formed["expectations"]["required_any_terms"])

    def test_mcp_and_runtime_have_no_effect_authority(self) -> None:
        manifest = json.loads((PACK_ROOT / "pack.yaml").read_text())
        self.assertEqual(manifest["mcp_server"]["tools"], ["inspect_physical_vision"])
        self.assertTrue(manifest["mcp_server"]["read_only"])
        self.assertEqual(manifest["data_volumes"], [
            {"id": "factory_physical_vision_synthetic_sources", "access": "read_only"},
            {"id": "factory_physical_vision_holdout_sources", "access": "read_only"},
        ])
        dockerfile = (PACK_ROOT / "deploy/Dockerfile").read_text()
        compose = (PACK_ROOT / "deploy/compose.yaml").read_text()
        requirements = (PACK_ROOT / "service/requirements.lock.txt").read_text()
        self.assertIn("FROM vllm/vllm-openai@sha256:f0b9a0dc", dockerfile)
        self.assertIn("shinrai:x:65532:65532:Shinrai evaluator", dockerfile)
        self.assertIn("HOME=/tmp/shinrai", dockerfile)
        self.assertIn("USER 65532:65532", dockerfile)
        self.assertNotIn("git+", requirements)
        self.assertIn("#sha256=e35b75f953d3bf0730586cbe5cbdedf0b9a976ff7527ddc8cf5d7c548100e781", requirements)
        self.assertIn("network_mode: none", compose)
        self.assertIn("read_only: true", compose)
        self.assertIn("no-new-privileges:true", compose)

    def test_fixture_generator_matches_manifest(self) -> None:
        spec = importlib.util.spec_from_file_location("fixture_generator", PACK_ROOT / "eval/generate_fixtures.py")
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module.png(root / "handwritten-drawing.png", (248, 247, 242), [
                (120, 95, 500, 95, (25, 30, 38)), (500, 95, 500, 255, (25, 30, 38)),
                (500, 255, 120, 255, (25, 30, 38)), (120, 255, 120, 95, (25, 30, 38)),
                (160, 175, 460, 175, (25, 30, 38)), (180, 80, 180, 270, (25, 30, 38)),
                (440, 80, 440, 270, (25, 30, 38)), (175, 60, 445, 60, (190, 48, 48)),
                (175, 55, 175, 65, (190, 48, 48)), (445, 55, 445, 65, (190, 48, 48)),
                (90, 105, 90, 245, (190, 48, 48)), (85, 105, 95, 105, (190, 48, 48)),
                (85, 245, 95, 245, (190, 48, 48)), (520, 70, 570, 45, (190, 48, 48)),
                (570, 45, 600, 58, (190, 48, 48)), (520, 70, 548, 82, (190, 48, 48)),
            ])
            digest = "sha256:" + hashlib.sha256((root / "handwritten-drawing.png").read_bytes()).hexdigest()
            cases = json.loads((PACK_ROOT / "eval/cases.json").read_text())
            self.assertEqual(cases["cases"][0]["request"]["sources"][0]["sha256"], digest)


if __name__ == "__main__":
    unittest.main()
