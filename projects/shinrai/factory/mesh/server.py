"""FACTORY mesh sidecar — TRELLIS.2 image→GLB on WS GPU (:8422).

Mutually exclusive with llm-genius (:8003): needs ~24GB free VRAM.
Start via: bash ops/ws-gpu-mesh-window.sh start
Stop + restore product genius: bash ops/ws-gpu-mesh-window.sh stop

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response

app = FastAPI(title="FACTORY Mesh", version="0.1.0")

TRELLIS_REPO = Path(os.environ.get("FACTORY_TRELLIS_REPO", "/mnt/e/models/trellis2/TRELLIS.2"))
TRELLIS_MODEL = os.environ.get("FACTORY_TRELLIS_MODEL", "microsoft/TRELLIS.2-4B")
TRELLIS_LOCAL = Path(os.environ.get("FACTORY_TRELLIS_WEIGHTS", "/mnt/e/models/trellis2/TRELLIS.2-4B"))
MIN_FREE_MIB = int(os.environ.get("FACTORY_MESH_MIN_FREE_MIB", "22000"))
_PIPELINE: object | None = None


def _gpu_free_mib() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True,
        )
        return int(out.strip().splitlines()[0])
    except Exception:  # noqa: BLE001
        return 0


def _gpu_used_mib() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
        )
        return int(out.strip().splitlines()[0])
    except Exception:  # noqa: BLE001
        return 999999


def _load_pipeline():
    global _PIPELINE
    if _PIPELINE is not None:
        return _PIPELINE
    if not (TRELLIS_REPO / "trellis2").is_dir():
        raise RuntimeError(f"TRELLIS repo missing at {TRELLIS_REPO}")
    import sys

    if str(TRELLIS_REPO) not in sys.path:
        sys.path.insert(0, str(TRELLIS_REPO))
    from PIL import Image
    from trellis2.pipelines import Trellis2ImageTo3DPipeline

    model_id = str(TRELLIS_LOCAL) if TRELLIS_LOCAL.is_dir() else TRELLIS_MODEL
    _PIPELINE = Trellis2ImageTo3DPipeline.from_pretrained(model_id)
    _PIPELINE.cuda()
    return _PIPELINE


@app.get("/health")
def health() -> dict[str, object]:
    free = _gpu_free_mib()
    used = _gpu_used_mib()
    ready = free >= MIN_FREE_MIB and (TRELLIS_REPO / "trellis2").is_dir()
    return {
        "status": "ok" if ready else "degraded",
        "gpu_free_mib": free,
        "gpu_used_mib": used,
        "min_free_mib": MIN_FREE_MIB,
        "model_loaded": _PIPELINE is not None,
        "trellis_repo": str(TRELLIS_REPO),
        "weights": str(TRELLIS_LOCAL) if TRELLIS_LOCAL.is_dir() else TRELLIS_MODEL,
    }


@app.post("/generate")
async def generate(file: UploadFile = File(...)) -> Response:
    free = _gpu_free_mib()
    if free < MIN_FREE_MIB:
        raise HTTPException(
            status_code=503,
            detail=f"gpu_busy: {free} MiB free (need {MIN_FREE_MIB}); stop llm-genius first",
        )
    suffix = Path(file.filename or "sketch.png").suffix or ".png"
    with tempfile.TemporaryDirectory(prefix="factory-mesh-") as tmp:
        inp = Path(tmp) / f"input{suffix}"
        out = Path(tmp) / "preview_mesh.glb"
        inp.write_bytes(await file.read())
        try:
            from PIL import Image

            pipeline = _load_pipeline()
            image = Image.open(inp).convert("RGB")
            mesh = pipeline.run(image)[0]
            mesh.simplify(16777216)
            mesh.export(str(out))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=f"mesh_generate_failed: {exc}") from exc
        if not out.is_file():
            raise HTTPException(status_code=500, detail="mesh_generate_failed: no output")
        return Response(content=out.read_bytes(), media_type="model/gltf-binary")
