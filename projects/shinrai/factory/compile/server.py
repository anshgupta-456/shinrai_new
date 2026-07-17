"""CadQuery compile sidecar — POST /compile → STEP (+ optional DXF from script).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import json
import subprocess
import tempfile
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="FACTORY Compile", version="0.1.0")

COMPILE_DIR = Path(os.environ.get("FACTORY_COMPILE_DIR", "/tmp/factory-compile"))
COMPILE_DIR.mkdir(parents=True, exist_ok=True)
TIMEOUT_S = int(os.environ.get("FACTORY_COMPILE_TIMEOUT", "180"))


class CompileRequest(BaseModel):
    cadquery: str = Field(min_length=1)
    dxf: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/compile")
def compile_cad(req: CompileRequest) -> JSONResponse:
    job_id = uuid.uuid4().hex
    job_dir = COMPILE_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    script_path = job_dir / "build.py"
    step_path = job_dir / "model.step"
    dxf_path = job_dir / "profile.dxf"
    metrics_path = job_dir / "metrics.json"

    script_path.write_text(req.cadquery, encoding="utf-8")
    if req.dxf:
        dxf_path.write_text(req.dxf, encoding="utf-8")

    env = os.environ.copy()
    env["OUT_STEP"] = str(step_path)
    env["OUT_DXF"] = str(dxf_path)
    env["OUT_METRICS"] = str(metrics_path)

    try:
        proc = subprocess.run(
            ["python3", str(script_path)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            env=env,
            cwd=str(job_dir),
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=422, detail="cadquery compile timeout") from None

    step_ok = step_path.is_file() and step_path.stat().st_size > 64
    dxf_ok = dxf_path.is_file() and dxf_path.stat().st_size > 32
    ap242 = False
    if step_ok:
        try:
            head = step_path.read_text(encoding="utf-8", errors="ignore")[:4096]
            ap242 = "AP242" in head or "ap242" in head.lower()
        except OSError:
            ap242 = False
    if not step_ok:
        detail = (proc.stderr or proc.stdout or "cadquery compile failed").strip()[:2000]
        raise HTTPException(status_code=422, detail=detail)

    metrics = None
    if metrics_path.is_file():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            metrics = None
    return JSONResponse(
        {
            "job_id": job_id,
            "step_path": str(step_path),
            "dxf_path": str(dxf_path) if dxf_ok else None,
            "step_ok": step_ok,
            "dxf_ok": dxf_ok,
            "ap242": ap242,
            "geometry_metrics": metrics,
            "stderr": (proc.stderr or "").strip()[:500] or None,
        }
    )


@app.get("/step/{job_id}")
def get_step(job_id: str) -> FileResponse:
    path = COMPILE_DIR / job_id / "model.step"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="step not found")
    return FileResponse(path, media_type="application/step", filename="model.step")


@app.get("/dxf/{job_id}")
def get_dxf(job_id: str) -> FileResponse:
    path = COMPILE_DIR / job_id / "profile.dxf"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="dxf not found")
    return FileResponse(path, media_type="application/dxf", filename="profile.dxf")
