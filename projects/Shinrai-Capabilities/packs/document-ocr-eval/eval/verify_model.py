from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any


class VerificationError(ValueError):
    pass


def canonical_manifest_digest(repository: str, revision: str, files: list[dict[str, Any]]) -> str:
    payload = {"files": sorted(files, key=lambda item: item["path"]), "model_id": repository, "revision": revision}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _open_regular(path: Path, expected_size: int | None = None) -> int:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise VerificationError("artifact is not a single-link regular file")
        if expected_size is not None and info.st_size != expected_size:
            raise VerificationError("artifact size mismatch")
        return fd
    except Exception:
        os.close(fd)
        raise


def _regular_digest(path: Path, expected_size: int) -> str:
    fd = _open_regular(path, expected_size)
    try:
        digest = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        return digest.hexdigest()
    finally:
        os.close(fd)


def _regular_bytes(path: Path, max_size: int) -> bytes:
    fd = _open_regular(path)
    try:
        info = os.fstat(fd)
        if info.st_size > max_size:
            raise VerificationError("metadata file is oversized")
        chunks = []
        remaining = info.st_size
        while remaining:
            chunk = os.read(fd, min(64 * 1024, remaining))
            if not chunk:
                raise VerificationError("metadata file ended early")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def verify_snapshot(model_root: Path, provenance_path: Path) -> dict[str, Any]:
    root_info = os.lstat(model_root)
    if not stat.S_ISDIR(root_info.st_mode) or stat.S_ISLNK(root_info.st_mode):
        raise VerificationError("model root is not a plain directory")
    provenance_info = os.lstat(provenance_path)
    if not stat.S_ISREG(provenance_info.st_mode) or stat.S_ISLNK(provenance_info.st_mode):
        raise VerificationError("provenance is not a plain file")
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if provenance.get("schema") != "shinrai.document-ocr-eval.model-provenance.v1":
        raise VerificationError("provenance schema mismatch")
    model = provenance.get("model")
    snapshot = provenance.get("snapshot")
    if not isinstance(model, dict) or not isinstance(snapshot, dict):
        raise VerificationError("provenance structure mismatch")
    repository = model.get("repository")
    revision = model.get("revision")
    files = snapshot.get("files")
    if not isinstance(repository, str) or not isinstance(revision, str) or not isinstance(files, list) or not files:
        raise VerificationError("provenance identity is invalid")
    expected_names = set()
    verified_files = []
    total_bytes = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {"path", "size", "sha256"}:
            raise VerificationError("inventory entry is invalid")
        relative = item["path"]
        size = item["size"]
        digest = item["sha256"]
        if not isinstance(relative, str) or "/" in relative or "\\" in relative or relative in {"", ".", ".."}:
            raise VerificationError("runtime inventory must contain root-level allowlisted files only")
        if relative.endswith((".py", ".pyc", ".whl", ".pdf")):
            raise VerificationError("executable or document helper entered the runtime snapshot")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise VerificationError("inventory size is invalid")
        if not isinstance(digest, str) or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise VerificationError("inventory digest is invalid")
        if relative in expected_names:
            raise VerificationError("duplicate inventory path")
        expected_names.add(relative)
        if _regular_digest(model_root / relative, size) != digest:
            raise VerificationError("artifact digest mismatch")
        verified_files.append({"path": relative, "size": size, "sha256": digest})
        total_bytes += size

    actual_names = set()
    with os.scandir(model_root) as entries:
        for entry in entries:
            if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                raise VerificationError("model snapshot contains a non-regular entry")
            actual_names.add(entry.name)
    if actual_names != expected_names | {".shinrai-artifact.json"}:
        raise VerificationError("model snapshot contains missing or undeclared files")

    computed = canonical_manifest_digest(repository, revision, verified_files)
    if computed != snapshot.get("manifest_digest"):
        raise VerificationError("canonical snapshot digest mismatch")
    if snapshot.get("file_count") != len(verified_files) or snapshot.get("total_bytes") != total_bytes:
        raise VerificationError("snapshot count or byte total mismatch")

    attestation = json.loads(_regular_bytes(model_root / ".shinrai-artifact.json", 65_536).decode("utf-8"))
    expected_attestation = {
        "schema": "shinrai.model-artifact-attestation.v1",
        "model_id": repository,
        "revision": revision,
        "artifact_digest": computed,
        "file_count": len(verified_files),
        "total_bytes": total_bytes,
    }
    if any(attestation.get(key) != value for key, value in expected_attestation.items()):
        raise VerificationError("artifact attestation mismatch")
    return expected_attestation


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    args = parser.parse_args()
    result = verify_snapshot(args.model_root, args.provenance)
    print(json.dumps({"status": "verified", "artifact_digest": result["artifact_digest"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
