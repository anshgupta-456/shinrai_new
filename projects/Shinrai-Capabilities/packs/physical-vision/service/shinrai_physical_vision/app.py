from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from .contracts import ContractError
from .runtime import EvaluationRuntime

PACK_ROOT = Path(__file__).resolve().parents[2]


def create_app(runtime: EvaluationRuntime | None = None) -> FastAPI:
    app = FastAPI(title="Shinrai Physical Vision Evaluator", version="0.1.0", docs_url=None, redoc_url=None)
    active = runtime or EvaluationRuntime(
        source_root=Path(os.environ["SHINRAI_EVAL_SOURCE_ROOT"]),
        model_root=Path(os.environ.get("SHINRAI_PHYSICAL_VISION_MODEL_PATH", "/models/nvidia/Cosmos3-Edge/6f58f6b4c91288838e60b6bcb2cc45d997e961de")),
        provenance_file=PACK_ROOT / "legal/model-provenance.json",
    )

    @app.get("/healthz")
    def health() -> dict[str, object]:
        try:
            attestation = active.attest()
        except (OSError, ValueError, ContractError) as exc:
            raise HTTPException(status_code=503, detail="model_attestation_failed") from exc
        return {"status": "healthy", "lifecycle": "evaluation-only", "artifact_digest": attestation.artifact_digest,
                "attribution": "Built by Shinrai"}

    @app.post("/v1/evaluate")
    async def evaluate(request: Request) -> dict[str, object]:
        try:
            payload = await request.json()
            return active.evaluate(payload)
        except (ContractError, ValueError, OSError) as exc:
            raise HTTPException(status_code=422, detail="evaluation_contract_rejected") from exc

    return app


app = create_app()
