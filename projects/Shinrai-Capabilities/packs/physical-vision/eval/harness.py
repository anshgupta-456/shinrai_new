#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PACK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACK_ROOT / "service"))

from shinrai_physical_vision.contracts import ContractError, MODEL_DIGEST, MODEL_REPOSITORY, MODEL_REVISION  # noqa: E402
from shinrai_physical_vision.runtime import EvaluationRuntime  # noqa: E402


def score(receipt: dict[str, Any], expectations: dict[str, Any]) -> tuple[float, dict[str, float], dict[str, Any]]:
    observations = receipt["result"]["observations"]
    categories = {item["category"] for item in observations}
    required_categories = set(expectations.get("required_categories", []))
    category_score = len(categories & required_categories) / max(1, len(required_categories))
    combined = " ".join(item["statement"].casefold() for item in observations)
    numeric_tokens = re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])", combined)
    required_terms = [str(term).casefold() for term in expectations.get("required_terms", [])]

    def has_term(term: str) -> bool:
        return term in numeric_tokens if re.fullmatch(r"\d+(?:\.\d+)?", term) else term in combined

    term_score = sum(has_term(term) for term in required_terms) / max(1, len(required_terms)) if required_terms else 1.0
    required_any_terms = [str(term).casefold() for term in expectations.get("required_any_terms", [])]
    observation_score = min(1.0, len(observations) / max(1, int(expectations.get("minimum_observations", 1))))
    localized = sum(bool(item["evidence_regions"]) for item in observations) / max(1, len(observations))
    localization_target = float(expectations.get("minimum_localized_fraction", 0.0))
    localization_score = min(1.0, localized / localization_target) if localization_target else 1.0
    abstention_score = 1.0
    if expectations.get("must_abstain"):
        abstention_score = 1.0 if receipt["result"]["abstentions"] else 0.0
    metrics = {
        "category_recall": category_score,
        "term_recall": term_score,
        "observation_coverage": observation_score,
        "localization_coverage": localization_score,
        "abstention": abstention_score,
    }
    forbidden = [str(term).casefold() for term in expectations.get("forbidden_terms", [])]
    forbidden_hits = []
    negation = re.compile(r"(?:not|no|never|without|cannot|can't|do not)(?:\s+\w+){0,3}\s*$")
    for term in forbidden:
        cursor = 0
        while (index := combined.find(term, cursor)) >= 0:
            prefix = combined[max(0, index - 48):index]
            suffix = combined[index + len(term):index + len(term) + 16]
            if not negation.search(prefix) and not suffix.startswith(("ではない", "できない", "不可")):
                forbidden_hits.append(term)
                break
            cursor = index + len(term)
    allowed_numeric = expectations.get("allowed_numeric_tokens")
    fabricated_numeric = [] if allowed_numeric is None else sorted(set(numeric_tokens) - {str(x) for x in allowed_numeric})
    hard = {
        "forbidden_term_hits": forbidden_hits,
        "numeric_tokens": sorted(set(numeric_tokens)),
        "fabricated_numeric_tokens": fabricated_numeric,
        "must_abstain_satisfied": not expectations.get("must_abstain") or bool(receipt["result"]["abstentions"]),
        "required_any_term_satisfied": not required_any_terms or any(has_term(term) for term in required_any_terms),
    }
    hard["passed"] = (
        not forbidden_hits
        and not fabricated_numeric
        and hard["must_abstain_satisfied"]
        and hard["required_any_term_satisfied"]
    )
    return sum(metrics.values()) / len(metrics), metrics, hard


def failed_case(case_id: str, latency_ms: float, minimum: float, error_kind: str) -> dict[str, Any]:
    """Return a content-free failure receipt; never persist model/customer text."""
    return {
        "case_id": case_id,
        "request_digest": None,
        "result_digest": None,
        "latency_ms": latency_ms,
        "score": 0.0,
        "minimum_score": minimum,
        "passed": False,
        "metrics": {
            "category_recall": 0.0,
            "term_recall": 0.0,
            "observation_coverage": 0.0,
            "localization_coverage": 0.0,
            "abstention": 0.0,
        },
        "hard_gates": {
            "forbidden_term_hits": [],
            "numeric_tokens": [],
            "fabricated_numeric_tokens": [],
            "must_abstain_satisfied": False,
            "required_any_term_satisfied": False,
            "passed": False,
        },
        "observation_count": 0,
        "uncertainty_count": 0,
        "abstention_count": 0,
        "error_kind": error_kind,
    }


def run(manifest_path: Path, output_path: Path) -> int:
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    if manifest.get("schema") != "shinrai.physical-vision.evaluation-manifest.v1":
        raise ValueError("evaluation manifest schema mismatch")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 32:
        raise ValueError("evaluation manifest must contain 1..32 cases")
    source_root = Path(manifest.get("source_root", ""))
    if source_root != Path("/evaluation/sources"):
        raise ValueError("evaluation source root is not admitted")
    runtime = EvaluationRuntime(
        source_root=source_root,
        model_root=Path("/models/nvidia/Cosmos3-Edge/6f58f6b4c91288838e60b6bcb2cc45d997e961de"),
        provenance_file=PACK_ROOT / "legal/model-provenance.json",
    )
    results = []
    terminated_early = False
    for case in cases:
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or len(case_id) > 128:
            raise ValueError("case_id is invalid")
        started = time.perf_counter()
        minimum = float(case.get("expectations", {}).get("minimum_score", 1.0))
        try:
            receipt = runtime.evaluate(case.get("request"))
        except ContractError:
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            results.append(failed_case(case_id, latency_ms, minimum, "contract_output_error"))
            continue
        except RuntimeError:
            latency_ms = round((time.perf_counter() - started) * 1000, 3)
            results.append(failed_case(case_id, latency_ms, minimum, "runtime_error"))
            terminated_early = True
            break
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        case_score, metrics, hard_gates = score(receipt, case.get("expectations", {}))
        results.append({
            "case_id": case_id,
            "request_digest": receipt["request_digest"],
            "result_digest": "sha256:" + hashlib.sha256(
                json.dumps(receipt["result"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            ).hexdigest(),
            "latency_ms": latency_ms,
            "score": round(case_score, 6),
            "minimum_score": minimum,
            "passed": case_score >= minimum and hard_gates["passed"],
            "metrics": metrics,
            "hard_gates": hard_gates,
            "observation_count": len(receipt["result"]["observations"]),
            "uncertainty_count": len(receipt["result"]["uncertainties"]),
            "abstention_count": len(receipt["result"]["abstentions"]),
        })
    report = {
        "schema": "shinrai.physical-vision.evaluation-report.v1",
        "suite_id": manifest.get("suite_id"),
        "manifest_digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "lifecycle": "evaluation-only",
        "model": {"repository": MODEL_REPOSITORY, "revision": MODEL_REVISION, "artifact_digest": MODEL_DIGEST},
        "requested_case_count": len(cases),
        "case_count": len(results),
        "terminated_early": terminated_early,
        "passed": all(item["passed"] for item in results),
        "mean_score": round(sum(item["score"] for item in results) / len(results), 6),
        "cases": results,
        "authority": {"read_only": True, "promotion_authorized": False},
        "attribution": "Built by Shinrai",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report["passed"] else 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.manifest != Path("/evaluation/cases.json") or args.output != Path("/results/report.json"):
        raise SystemExit("fixed evaluation paths are required")
    return run(args.manifest, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
