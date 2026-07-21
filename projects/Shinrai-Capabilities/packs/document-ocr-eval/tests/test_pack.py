from __future__ import annotations

import hashlib
import importlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


PACK_ROOT = Path(__file__).resolve().parents[1]
EVAL_ROOT = PACK_ROOT / "eval"
sys.path.insert(0, str(EVAL_ROOT))

harness = importlib.import_module("harness")
score_636 = importlib.import_module("score_636")
verify_model = importlib.import_module("verify_model")


ENGLISH_EXACT = """<|ref|>L-angle
Material SUS304 2B
Overall length 2400
40 x 80
Thickness 6
Top face: 6 x φ5; offset from bend 30
Vertical face: 6 x φ12; offset from bend 60
Stations 100 540 980 1420 1860 2300<|/ref|><|det|>[[0,0,1000,1000]]<|/det|>"""

JAPANESE_EXACT = """<|ref|>L形鋼
材質 SUS304 2B
全長 2400
40×80
板厚 6
上面 6×φ5 曲げ基準から オフセット 30
垂直面 6×φ12 曲げ基準から オフセット 60
位置 100 540 980 1420 1860 2300<|/ref|><|det|>[[0,0,1000,1000]]<|/det|>"""


def tiny_png(width: int = 2, height: int = 3) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"


class ScorerTests(unittest.TestCase):
    def test_exact_bilingual_outputs_pass(self) -> None:
        for output in (ENGLISH_EXACT, JAPANESE_EXACT):
            with self.subTest(output=output[:20]):
                result = score_636.score_636(output)
                self.assertTrue(result["passed"])
                self.assertEqual(result["score"], 1.0)
                self.assertEqual(result["conflict_count"], 0)

    def test_strict_detection_regions_reject_python_and_code(self) -> None:
        bad_tokens = (
            "[(0,0,1000,1000)]",
            "__import__('os').system('id')",
            "[[0,0,1001,1000]]",
            "[[100,0,50,1000]]",
        )
        for token in bad_tokens:
            with self.subTest(token=token):
                with self.assertRaises(score_636.ScoreError):
                    score_636.normalize_ocr_output(f"text<|det|>{token}<|/det|>")

    def test_wrong_face_diameter_fails_closed(self) -> None:
        result = score_636.score_636(ENGLISH_EXACT.replace("Top face: 6 x φ5", "Top face: 6 x φ12"))
        self.assertFalse(result["passed"])
        self.assertGreater(result["conflict_count"], 0)


class HarnessTests(unittest.TestCase):
    def test_report_persists_no_ocr_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "page.png"
            source.write_bytes(tiny_png())
            source_digest = "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest()
            manifest = json.loads((EVAL_ROOT / "cases.ws.json").read_text(encoding="utf-8"))
            manifest["cases"][0]["source"]["container_path"] = str(source)
            manifest["cases"][0]["source"]["sha256"] = source_digest
            manifest_path = root / "cases.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            report_path = root / "report.json"
            report_path.touch(mode=0o600)

            with (
                mock.patch.object(harness, "SOURCE_PATH", source),
                mock.patch.object(harness, "SOURCE_SHA256", source_digest),
                mock.patch.object(harness, "request_model", return_value=JAPANESE_EXACT),
            ):
                self.assertEqual(harness.run(manifest_path, report_path), 0)

            report_text = report_path.read_text(encoding="utf-8")
            report = json.loads(report_text)
            self.assertTrue(report["passed"])
            self.assertEqual(len(report["runs"]), 3)
            self.assertNotIn("SUS304", report_text)
            self.assertNotIn("L形鋼", report_text)
            self.assertNotIn("Top face", report_text)
            self.assertNotIn("<|det|>", report_text)
            self.assertFalse(report["authority"]["product_admitted"])
            self.assertFalse(report["authority"]["promotion_authorized"])

    def test_online_request_uses_server_level_extra_args(self) -> None:
        captured: dict[str, object] = {}

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit: int) -> bytes:
                return b'{"choices":[{"message":{"content":"ok"}}]}'

        def fake_urlopen(request, timeout):
            captured["payload"] = json.loads(request.data)
            captured["timeout"] = timeout
            return Response()

        with mock.patch.object(harness.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.assertEqual(harness.request_model(tiny_png()), "ok")
        payload = captured["payload"]
        self.assertNotIn("extra_body", payload)
        self.assertIs(payload["skip_special_tokens"], False)
        self.assertEqual(payload["vllm_xargs"], {"ngram_size": 35, "window_size": 128})


class ModelVerifierTests(unittest.TestCase):
    def test_snapshot_is_streamed_and_attested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_root = root / "model"
            model_root.mkdir()
            files = []
            for index, name in enumerate((
                "LICENSE",
                "config.json",
                "model-00001-of-000001.safetensors",
                "model.safetensors.index.json",
                "processor_config.json",
                "special_tokens_map.json",
                "tokenizer.json",
                "tokenizer_config.json",
            )):
                body = (f"artifact-{index}" * (index + 1)).encode()
                (model_root / name).write_bytes(body)
                files.append({"path": name, "size": len(body), "sha256": hashlib.sha256(body).hexdigest()})
            repository = "baidu/Unlimited-OCR"
            revision = "test-revision"
            digest = verify_model.canonical_manifest_digest(repository, revision, files)
            attestation = {
                "schema": "shinrai.model-artifact-attestation.v1",
                "model_id": repository,
                "revision": revision,
                "artifact_digest": digest,
                "file_count": len(files),
                "total_bytes": sum(item["size"] for item in files),
            }
            (model_root / ".shinrai-artifact.json").write_text(json.dumps(attestation), encoding="utf-8")
            provenance = {
                "schema": "shinrai.document-ocr-eval.model-provenance.v1",
                "model": {"repository": repository, "revision": revision},
                "snapshot": {
                    "manifest_digest": digest,
                    "file_count": len(files),
                    "total_bytes": attestation["total_bytes"],
                    "files": files,
                },
            }
            provenance_path = root / "provenance.json"
            provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
            original_metadata_reader = verify_model._regular_bytes

            def bounded_metadata_only(path: Path, max_size: int) -> bytes:
                self.assertEqual(path.name, ".shinrai-artifact.json")
                return original_metadata_reader(path, max_size)

            with mock.patch.object(verify_model, "_regular_bytes", side_effect=bounded_metadata_only):
                result = verify_model.verify_snapshot(model_root, provenance_path)
            self.assertEqual(result["artifact_digest"], digest)


class StaticContractTests(unittest.TestCase):
    def test_pack_is_unadmitted_and_has_no_product_surface(self) -> None:
        pack = json.loads((PACK_ROOT / "pack.yaml").read_text(encoding="utf-8"))
        self.assertFalse(pack["candidate"]["admitted"])
        self.assertFalse(pack["candidate"]["product_routes_enabled"])
        for key in ("allowed_products", "modules", "tasks", "task_skills", "credentials", "approval_actions", "external_effects"):
            self.assertEqual(pack[key], [])
        self.assertIsNone(pack["native_ui_module"])
        self.assertIsNone(pack["mcp_server"])

    def test_runtime_never_executes_upstream_helpers(self) -> None:
        dockerfile = (PACK_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
        evaluate = (PACK_ROOT / "deploy" / "evaluate.sh").read_text(encoding="utf-8")
        combined = dockerfile + evaluate
        self.assertIn("--model-impl vllm", evaluate)
        self.assertIn("vllm.model_executor.models.unlimited_ocr:NGramPerReqLogitsProcessor", evaluate)
        self.assertNotIn("--trust-remote-code", combined)
        self.assertNotIn("Unlimited-OCR.pdf", combined)
        self.assertNotIn("modeling_unlimitedocr.py", combined)
        self.assertNotIn("eval(", combined)
        self.assertIn("sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39", dockerfile)

    def test_source_build_digest_is_reproducible(self) -> None:
        records = []
        for directory in ("deploy", "eval", "legal", "policy"):
            for path in sorted((PACK_ROOT / directory).rglob("*")):
                if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"} or path.is_dir():
                    continue
                self.assertFalse(path.is_symlink())
                self.assertEqual(path.stat().st_nlink, 1)
                body = path.read_bytes()
                records.append({
                    "path": path.relative_to(PACK_ROOT).as_posix(),
                    "size": len(body),
                    "sha256": hashlib.sha256(body).hexdigest(),
                })
        payload = json.dumps(
            {"files": sorted(records, key=lambda item: item["path"])},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        pack = json.loads((PACK_ROOT / "pack.yaml").read_text(encoding="utf-8"))
        self.assertEqual(digest, pack["images"][0]["source_build_digest"])


if __name__ == "__main__":
    unittest.main()
