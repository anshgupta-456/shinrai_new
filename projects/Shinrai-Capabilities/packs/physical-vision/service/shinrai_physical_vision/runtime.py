from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from .adapter import Cosmos3EdgeAdapter
from .attestation import ModelAttestation, verify_model_snapshot
from .contracts import ATTRIBUTION, MODEL_ALIAS, RESULT_SCHEMA, InspectionRequest
from .sources import VerifiedSource, verify_sources


class Inspector(Protocol):
    def inspect(self, question: str, sources: tuple[VerifiedSource, ...]) -> dict[str, Any]: ...


class EvaluationRuntime:
    def __init__(self, source_root: Path, model_root: Path, provenance_file: Path, inspector: Inspector | None = None) -> None:
        self.source_root = source_root
        self.model_root = model_root
        self.provenance_file = provenance_file
        self.inspector = inspector or Cosmos3EdgeAdapter(model_root)
        self._attestation: ModelAttestation | None = None

    def attest(self) -> ModelAttestation:
        if self._attestation is None:
            self._attestation = verify_model_snapshot(self.model_root, self.provenance_file)
        return self._attestation

    def evaluate(self, raw_request: Any) -> dict[str, Any]:
        request = InspectionRequest.parse(raw_request)
        attestation = self.attest()
        sources = verify_sources(self.source_root, request.sources)
        result = self.inspector.inspect(request.question, sources)
        admitted_paths = {source.ref.path for source in sources}
        if any(item["source_path"] not in admitted_paths for item in result["observations"]):
            raise ValueError("model cited a source outside the admitted request")
        return {
            "schema": RESULT_SCHEMA,
            "status": "evaluated_read_only",
            "attribution": ATTRIBUTION,
            "request_digest": request.digest(),
            "model": {
                "alias": MODEL_ALIAS,
                "repository": attestation.repository,
                "revision": attestation.revision,
                "artifact_digest": attestation.artifact_digest,
            },
            "source_receipts": [
                {"path": item.ref.path, "sha256": item.ref.sha256, "media_type": item.ref.media_type,
                 "width": item.width, "height": item.height}
                for item in sources
            ],
            "result": result,
            "authority": {
                "read_only": True, "writes": False, "approvals": False, "exports": False,
                "release": False, "machine_control": False,
            },
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        }
