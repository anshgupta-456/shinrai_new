from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import struct
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from score_636 import FIELD_IDS, ScoreError, ground_truth_digest, score_636

REPORT_SCHEMA = "shinrai.document-ocr-eval.report.v1"
MANIFEST_SCHEMA = "shinrai.document-ocr-eval.manifest.v1"
MODEL_REPOSITORY = "baidu/Unlimited-OCR"
MODEL_REVISION = "2a06ebf2d6f600f95fd2b99f6ccdee18a52e3b8f"
MODEL_DIGEST = "sha256:df50435345a968e4603a579aac9a1e2fd7a25d98f6c06f6b83a2c814597d308a"
MODEL_ALIAS = "shinrai-unlimited-ocr-eval"
RUNTIME_IMAGE_DIGEST = "sha256:b7a7be708c9a325107cdeddeba095e5637617716b3ab469c19d34759ec1afa39"
VLLM_REVISION = "7aaf016a14ef897f6840d70b27a84c2f20fb061e"
SOURCE_PATH = Path("/evaluation/source/page.png")
SOURCE_SHA256 = "sha256:e5ab1994b9c5f4c501f0fbea3bc06debdbe5f187af6e1f112b3cddb122824f59"
PROMPT = "<image>document parsing."
API_URL = "http://127.0.0.1:8080/v1/chat/completions"
MAX_SOURCE_BYTES = 33_554_432
MAX_PIXELS = 50_000_000
MAX_RESPONSE_BYTES = 1_048_576
MAX_REPORT_BYTES = 65_536


class EvaluationError(RuntimeError):
    pass


def _exact_keys(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise EvaluationError(f"{label} contract mismatch")


def load_manifest(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    if len(raw) > 65_536:
        raise EvaluationError("manifest is oversized")
    manifest = json.loads(raw)
    if not isinstance(manifest, dict):
        raise EvaluationError("manifest is invalid")
    _exact_keys(manifest, {"schema", "suite_id", "lifecycle", "repetitions", "report_content", "cases"}, "manifest")
    if manifest["schema"] != MANIFEST_SCHEMA or manifest["lifecycle"] != "evaluation-only":
        raise EvaluationError("manifest identity mismatch")
    if manifest["repetitions"] != 3 or manifest["report_content"] != "digests-and-scores-only":
        raise EvaluationError("manifest repetition or report policy mismatch")
    if not isinstance(manifest["cases"], list) or len(manifest["cases"]) != 1:
        raise EvaluationError("exactly one sealed case is required")
    case = manifest["cases"][0]
    if not isinstance(case, dict):
        raise EvaluationError("case is invalid")
    _exact_keys(case, {"case_id", "source", "request", "ground_truth_digest", "critical_field_ids", "pass_contract"}, "case")
    source = case["source"]
    request = case["request"]
    contract = case["pass_contract"]
    if not isinstance(source, dict) or not isinstance(request, dict) or not isinstance(contract, dict):
        raise EvaluationError("case structure mismatch")
    if source != {"container_path": str(SOURCE_PATH), "sha256": SOURCE_SHA256, "media_type": "image/png", "raster_dpi": 220}:
        raise EvaluationError("source contract mismatch")
    if request != {"prompt": PROMPT, "temperature": 0, "max_tokens": 8192, "skip_special_tokens": False, "ngram_size": 35, "ngram_window": 128}:
        raise EvaluationError("request contract mismatch")
    if case["ground_truth_digest"] != ground_truth_digest() or tuple(case["critical_field_ids"]) != FIELD_IDS:
        raise EvaluationError("ground truth contract mismatch")
    if contract != {"required_runs": 3, "minimum_score_each_run": 1.0, "maximum_conflicts_each_run": 0, "promotion_authorized": False}:
        raise EvaluationError("pass contract mismatch")
    return manifest, raw


def read_source(path: Path) -> tuple[bytes, int, int]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 24 <= info.st_size <= MAX_SOURCE_BYTES:
            raise EvaluationError("source is not a bounded single-link regular file")
        chunks = []
        remaining = info.st_size
        while remaining:
            chunk = os.read(fd, min(1024 * 1024, remaining))
            if not chunk:
                raise EvaluationError("source ended early")
            chunks.append(chunk)
            remaining -= len(chunk)
        body = b"".join(chunks)
    finally:
        os.close(fd)
    if "sha256:" + hashlib.sha256(body).hexdigest() != SOURCE_SHA256:
        raise EvaluationError("source digest mismatch")
    if body[:8] != b"\x89PNG\r\n\x1a\n" or body[12:16] != b"IHDR":
        raise EvaluationError("source is not a canonical PNG")
    width, height = struct.unpack(">II", body[16:24])
    if width < 1 or height < 1 or width > 6000 or height > 6000 or width * height > MAX_PIXELS:
        raise EvaluationError("source decoded-pixel budget exceeded")
    return body, width, height


def request_model(source: bytes) -> str:
    image = base64.b64encode(source).decode("ascii")
    payload = {
        "model": MODEL_ALIAS,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + image}},
        ]}],
        "temperature": 0,
        "max_tokens": 8192,
        "skip_special_tokens": False,
        "vllm_xargs": {"ngram_size": 35, "window_size": 128},
    }
    encoded = json.dumps(payload, separators=(",", ":")).encode()
    request = urllib.request.Request(
        API_URL,
        data=encoded,
        headers={"Authorization": "Bearer EMPTY", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise EvaluationError("local evaluator request failed") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise EvaluationError("local evaluator response is oversized")
    try:
        response_payload = json.loads(raw)
        content = response_payload["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise EvaluationError("local evaluator response contract failed") from exc
    if not isinstance(content, str):
        raise EvaluationError("local evaluator returned non-text content")
    return content


def _safe_write_report(path: Path, report: dict[str, Any]) -> None:
    body = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode()
    if len(body) > MAX_REPORT_BYTES:
        raise EvaluationError("content-free report exceeded its byte limit")
    flags = os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise EvaluationError("report target is not a single-link regular file")
        view = memoryview(body)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fsync(fd)
    finally:
        os.close(fd)


def run(manifest_path: Path, output_path: Path) -> int:
    manifest, manifest_raw = load_manifest(manifest_path)
    source, width, height = read_source(SOURCE_PATH)
    runs: list[dict[str, Any]] = []
    infrastructure_failed = False
    for index in range(1, 4):
        started = time.perf_counter()
        try:
            raw_output = request_model(source)
        except EvaluationError:
            infrastructure_failed = True
            runs.append({
                "run": index,
                "output_sha256": None,
                "output_bytes": 0,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                "passed": False,
                "error_code": "runtime_error",
                "score": 0.0,
                "matched_fields": 0,
                "total_fields": len(FIELD_IDS),
                "conflict_count": 0,
                "grounding_region_count": 0,
                "field_results": [],
            })
            break
        raw_bytes = raw_output.encode("utf-8")
        try:
            metrics = score_636(raw_output)
            runs.append({
                "run": index,
                "output_sha256": "sha256:" + hashlib.sha256(raw_bytes).hexdigest(),
                "output_bytes": len(raw_bytes),
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                **metrics,
            })
        except ScoreError:
            runs.append({
                "run": index,
                "output_sha256": "sha256:" + hashlib.sha256(raw_bytes).hexdigest(),
                "output_bytes": len(raw_bytes),
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                "passed": False,
                "error_code": "strict_output_contract_error",
                "score": 0.0,
                "matched_fields": 0,
                "total_fields": len(FIELD_IDS),
                "conflict_count": 0,
                "grounding_region_count": 0,
                "field_results": [],
            })
    passed_runs = sum(item["passed"] for item in runs)
    passed = len(runs) == 3 and passed_runs == 3 and not infrastructure_failed
    report = {
        "schema": REPORT_SCHEMA,
        "suite_id": manifest["suite_id"],
        "manifest_digest": "sha256:" + hashlib.sha256(manifest_raw).hexdigest(),
        "lifecycle": "evaluation-only",
        "model": {"alias": MODEL_ALIAS, "repository": MODEL_REPOSITORY, "revision": MODEL_REVISION, "artifact_digest": MODEL_DIGEST},
        "runtime": {"image_digest": RUNTIME_IMAGE_DIGEST, "vllm_revision": VLLM_REVISION, "model_impl": "vllm", "trust_remote_code": False, "network_mode": "none"},
        "source": {"sha256": SOURCE_SHA256, "media_type": "image/png", "raster_dpi": 220, "width": width, "height": height},
        "repetition_count": 3,
        "passed": passed,
        "aggregate": {"required_runs": 3, "completed_runs": len(runs), "passed_runs": passed_runs, "critical_field_count": len(FIELD_IDS), "all_runs_exact": passed},
        "runs": runs,
        "authority": {"read_only": True, "product_admitted": False, "promotion_authorized": False, "writes": False, "approvals": False, "exports": False, "cad": False, "release": False},
        "attribution": "Built by Shinrai",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }
    _safe_write_report(output_path, report)
    if infrastructure_failed:
        return 1
    return 0 if passed else 2


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.manifest != Path("/evaluation/cases.json") or args.output != Path("/results/report.json"):
        raise SystemExit("fixed evaluation paths are required")
    return run(args.manifest, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
