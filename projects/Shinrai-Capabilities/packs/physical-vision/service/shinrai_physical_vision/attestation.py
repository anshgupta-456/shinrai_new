from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contracts import ContractError, MODEL_DIGEST, MODEL_REPOSITORY, MODEL_REVISION


@dataclass(frozen=True)
class ModelAttestation:
    repository: str
    revision: str
    artifact_digest: str
    file_count: int
    total_bytes: int


def canonical_manifest_digest(repository: str, revision: str, files: list[dict[str, Any]]) -> str:
    ordered = sorted(files, key=lambda item: item["path"])
    body = json.dumps(
        {"files": ordered, "model_id": repository, "revision": revision},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def verify_model_snapshot(model_root: Path, provenance_file: Path) -> ModelAttestation:
    provenance = json.loads(provenance_file.read_text(encoding="utf-8"))
    model = provenance.get("model", {})
    snapshot = provenance.get("snapshot", {})
    if model.get("repository") != MODEL_REPOSITORY or model.get("revision") != MODEL_REVISION:
        raise ContractError("model provenance identity mismatch")
    files = snapshot.get("files")
    if not isinstance(files, list) or not files:
        raise ContractError("model provenance inventory is absent")
    if canonical_manifest_digest(MODEL_REPOSITORY, MODEL_REVISION, files) != MODEL_DIGEST:
        raise ContractError("model provenance digest mismatch")
    if snapshot.get("manifest_digest") != MODEL_DIGEST:
        raise ContractError("declared model digest mismatch")
    root = model_root.resolve(strict=True)
    total = 0
    seen: set[str] = set()
    for item in files:
        if set(item) != {"path", "size", "sha256"} or item["path"] in seen:
            raise ContractError("invalid model inventory entry")
        seen.add(item["path"])
        path = root.joinpath(*item["path"].split("/")).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file() or path.is_symlink():
            raise ContractError("unsafe model artifact path")
        if path.stat().st_size != item["size"]:
            raise ContractError(f"model artifact size mismatch: {item['path']}")
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != item["sha256"]:
            raise ContractError(f"model artifact digest mismatch: {item['path']}")
        total += item["size"]
    if len(files) != snapshot.get("file_count") or total != snapshot.get("total_bytes"):
        raise ContractError("model snapshot totals mismatch")
    return ModelAttestation(MODEL_REPOSITORY, MODEL_REVISION, MODEL_DIGEST, len(files), total)
