from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

SCHEMA = "shinrai.physical-vision.inspection.v1"
RESULT_SCHEMA = "shinrai.physical-vision.receipt.v1"
PRODUCT = "factory"
TASK_ID = "factory_physical_vision_review"
SKILL_ID = "shinrai-factory-physical-vision-review"
SKILL_DIGEST = "sha256:d2509d843638fad4c5c51790cfdfd992cc93156367748b644c29da97e8ad13b8"
MODEL_ALIAS = "shinrai-physical-vision-eval"
MODEL_REPOSITORY = "nvidia/Cosmos3-Edge"
MODEL_REVISION = "6f58f6b4c91288838e60b6bcb2cc45d997e961de"
MODEL_DIGEST = "sha256:cb8eb86258b9c4bc43e6949dff514f64f4f25fc0d3d68ac83fa4d49310a70b7f"
ATTRIBUTION = "Built by Shinrai"
ALLOWED_MEDIA_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
MAX_SOURCES = 8
MAX_PROMPT_CHARS = 4_000
MAX_RESULT_BYTES = 65_536
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")
_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")


class ContractError(ValueError):
    pass


def _exact_keys(value: Mapping[str, Any], required: set[str], optional: set[str] = set()) -> None:
    missing = required - set(value)
    unknown = set(value) - required - optional
    if missing or unknown:
        raise ContractError(f"invalid keys: missing={sorted(missing)}, unknown={sorted(unknown)}")


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ContractError(f"{field} is invalid")
    return value


@dataclass(frozen=True)
class SourceRef:
    path: str
    sha256: str
    media_type: str

    @classmethod
    def parse(cls, value: Any) -> "SourceRef":
        if not isinstance(value, Mapping):
            raise ContractError("source reference must be an object")
        _exact_keys(value, {"path", "sha256", "media_type"})
        path = value["path"]
        digest = value["sha256"]
        media_type = value["media_type"]
        if not isinstance(path, str) or not path or len(path) > 512:
            raise ContractError("source path is invalid")
        if "\\" in path or "\x00" in path or "://" in path or path.startswith("/"):
            raise ContractError("source path must be a relative POSIX path")
        parts = path.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ContractError("source path contains an unsafe segment")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ContractError("source sha256 is invalid")
        if media_type not in ALLOWED_MEDIA_TYPES:
            raise ContractError("source media_type is not admitted")
        return cls(path=path, sha256=digest, media_type=media_type)


@dataclass(frozen=True)
class InspectionRequest:
    product: str
    tenant: str
    task_id: str
    skill_id: str
    skill_sha256: str
    model_alias: str
    model_artifact_digest: str
    sources: tuple[SourceRef, ...]
    question: str
    risk_flags: tuple[str, ...]

    @classmethod
    def parse(cls, value: Any) -> "InspectionRequest":
        if not isinstance(value, Mapping):
            raise ContractError("request must be an object")
        _exact_keys(
            value,
            {
                "schema", "product", "tenant", "task_id", "skill_id", "skill_sha256",
                "model_alias", "model_artifact_digest", "sources", "question", "risk_flags",
            },
        )
        if value["schema"] != SCHEMA or value["product"] != PRODUCT:
            raise ContractError("schema or product is not admitted")
        if value["task_id"] != TASK_ID or value["skill_id"] != SKILL_ID:
            raise ContractError("task or skill is not admitted")
        if value["model_alias"] != MODEL_ALIAS or value["model_artifact_digest"] != MODEL_DIGEST:
            raise ContractError("model contract mismatch")
        tenant = _identifier(value["tenant"], "tenant")
        skill_sha256 = value["skill_sha256"]
        if skill_sha256 != SKILL_DIGEST:
            raise ContractError("skill_sha256 does not match the admitted task skill")
        raw_sources = value["sources"]
        if not isinstance(raw_sources, Sequence) or isinstance(raw_sources, (str, bytes)):
            raise ContractError("sources must be an array")
        if not 1 <= len(raw_sources) <= MAX_SOURCES:
            raise ContractError(f"sources must contain 1..{MAX_SOURCES} items")
        sources = tuple(SourceRef.parse(item) for item in raw_sources)
        if len({source.path for source in sources}) != len(sources):
            raise ContractError("duplicate source paths are forbidden")
        question = value["question"]
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_PROMPT_CHARS:
            raise ContractError("question is invalid")
        flags = value["risk_flags"]
        if not isinstance(flags, Sequence) or isinstance(flags, (str, bytes)) or len(flags) > 16:
            raise ContractError("risk_flags must be a bounded array")
        risk_flags = tuple(_identifier(flag, "risk flag") for flag in flags)
        return cls(
            product=PRODUCT,
            tenant=tenant,
            task_id=TASK_ID,
            skill_id=SKILL_ID,
            skill_sha256=skill_sha256,
            model_alias=MODEL_ALIAS,
            model_artifact_digest=MODEL_DIGEST,
            sources=sources,
            question=question.strip(),
            risk_flags=risk_flags,
        )

    def digest(self) -> str:
        payload = {
            "model_artifact_digest": self.model_artifact_digest,
            "product": self.product,
            "question": self.question,
            "risk_flags": list(self.risk_flags),
            "skill_id": self.skill_id,
            "skill_sha256": self.skill_sha256,
            "sources": [source.__dict__ for source in self.sources],
            "task_id": self.task_id,
            "tenant": self.tenant,
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return "sha256:" + hashlib.sha256(raw).hexdigest()


def bounded_result(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ContractError("model result must be an object")
    allowed = {"observations", "uncertainties", "abstentions"}
    if set(payload) - allowed:
        raise ContractError("model result contains undeclared fields")
    observations = payload.get("observations", [])
    uncertainties = payload.get("uncertainties", [])
    abstentions = payload.get("abstentions", [])
    if not isinstance(observations, list) or len(observations) > 64:
        raise ContractError("observations are invalid")
    normalized: list[dict[str, Any]] = []
    categories = {"printed_text", "handwriting", "drawing_geometry", "spatial_relation", "cad_consistency", "other"}
    for item in observations:
        if not isinstance(item, Mapping):
            raise ContractError("observation must be an object")
        _exact_keys(item, {"category", "statement", "source_path", "confidence", "evidence_regions"})
        statement = item["statement"]
        source_path = item["source_path"]
        confidence = item["confidence"]
        regions = item["evidence_regions"]
        if item["category"] not in categories or not isinstance(statement, str) or not 1 <= len(statement) <= 2_000:
            raise ContractError("observation content is invalid")
        if not isinstance(source_path, str) or len(source_path) > 512:
            raise ContractError("observation source_path is invalid")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ContractError("observation confidence is invalid")
        if not isinstance(regions, list) or len(regions) > 16:
            raise ContractError("evidence_regions are invalid")
        clean_regions = []
        for region in regions:
            if not isinstance(region, Mapping):
                raise ContractError("evidence region must be an object")
            _exact_keys(region, {"x", "y", "width", "height"})
            vals = [region[key] for key in ("x", "y", "width", "height")]
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in vals):
                raise ContractError("evidence region values must be normalized")
            if region["x"] + region["width"] > 1.000001 or region["y"] + region["height"] > 1.000001:
                raise ContractError("evidence region exceeds image bounds")
            clean_regions.append({key: float(region[key]) for key in ("x", "y", "width", "height")})
        normalized.append({
            "category": item["category"], "statement": statement, "source_path": source_path,
            "confidence": float(confidence), "evidence_regions": clean_regions,
        })
    def string_list(name: str, value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) > 32 or any(not isinstance(x, str) or len(x) > 1_000 for x in value):
            raise ContractError(f"{name} is invalid")
        return value
    result = {
        "observations": normalized,
        "uncertainties": string_list("uncertainties", uncertainties),
        "abstentions": string_list("abstentions", abstentions),
    }
    if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_RESULT_BYTES:
        raise ContractError("model result exceeds the output bound")
    return result
