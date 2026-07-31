"""Builds a real OCI image layout on disk, for the OCI plugin source tests.

A real layout rather than a mock, for the reason the manager tests give for a real registry:
the subject is whether this code reads the format correctly, and a fake that returns what the
code asked for cannot answer that.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from spark.models.sources.oci import (
    BLOBS_DIR,
    INDEX_FILENAME,
    LAYOUT_MARKER,
    MANIFEST_MEDIA_TYPE,
    REF_NAME_ANNOTATION,
    SIGNATURE_MEDIA_TYPE,
)

ARTIFACT_MEDIA_TYPE = "application/vnd.oci.image.manifest.v1+json"


def _put_blob(root: Path, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()
    blob = root / BLOBS_DIR / "sha256" / digest
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(payload)
    return f"sha256:{digest}"


def build_layout(
    root: Path,
    *,
    name: str = "genius:1.0",
    manifest: bytes,
    signature: bytes | None = None,
    corrupt_manifest_blob: bool = False,
    declared_manifest_size: int | None = None,
    write_marker: bool = True,
) -> str:
    """Write a layout and return the artifact descriptor digest.

    `corrupt_manifest_blob` rewrites the blob after it is addressed, so its content no longer
    hashes to the digest pointing at it — the case content-addressing exists to catch.
    `declared_manifest_size` lets a descriptor lie about size, which is how a too-large blob
    would try to get itself read before being measured.
    """
    root.mkdir(parents=True, exist_ok=True)
    if write_marker:
        (root / LAYOUT_MARKER).write_text(json.dumps({"imageLayoutVersion": "1.0.0"}))

    manifest_digest = _put_blob(root, manifest)
    layers = [
        {
            "mediaType": MANIFEST_MEDIA_TYPE,
            "digest": manifest_digest,
            "size": (
                declared_manifest_size if declared_manifest_size is not None else len(manifest)
            ),
        }
    ]
    if signature is not None:
        layers.append(
            {
                "mediaType": SIGNATURE_MEDIA_TYPE,
                "digest": _put_blob(root, signature),
                "size": len(signature),
            }
        )

    artifact = json.dumps(
        {
            "schemaVersion": 2,
            "mediaType": ARTIFACT_MEDIA_TYPE,
            "artifactType": "application/vnd.shinrai.model.v1+json",
            "config": {"mediaType": "application/vnd.oci.empty.v1+json", "size": 0},
            "layers": layers,
        }
    ).encode("utf-8")
    artifact_digest = _put_blob(root, artifact)

    index_path = root / INDEX_FILENAME
    existing = json.loads(index_path.read_text()) if index_path.is_file() else {"manifests": []}
    existing.setdefault("schemaVersion", 2)
    existing["manifests"].append(
        {
            "mediaType": ARTIFACT_MEDIA_TYPE,
            "digest": artifact_digest,
            "size": len(artifact),
            "annotations": {REF_NAME_ANNOTATION: name},
        }
    )
    index_path.write_text(json.dumps(existing))

    if corrupt_manifest_blob:
        blob = root / BLOBS_DIR / "sha256" / manifest_digest.removeprefix("sha256:")
        blob.write_bytes(manifest + b"\n# tampered")

    return artifact_digest
