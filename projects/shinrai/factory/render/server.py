"""OpenSCAD render sidecar — POST /render → PNG and optional STL.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="FACTORY Render", version="0.1.0")

RENDER_DIR = Path(os.environ.get("FACTORY_RENDER_DIR", "/tmp/factory-render"))
RENDER_DIR.mkdir(parents=True, exist_ok=True)
TIMEOUT_S = int(os.environ.get("FACTORY_RENDER_TIMEOUT", "120"))


class RenderRequest(BaseModel):
    scad: str = Field(min_length=1)
    include_stl: bool = False
    camera: str = Field(default="0,0,0,62,0,38,520")


def _run_openscad(scad_path: Path, out_path: Path, *, export_format: str, camera: str) -> None:
    # OpenSCAD PNG preview needs an X display; xvfb-run provides headless GLX.
    cmd = [
        "xvfb-run",
        "-a",
        "openscad",
        "-o",
        str(out_path),
        "--export-format",
        export_format,
        "--viewall",
        "--autocenter",
        "--colorscheme=DeepOcean",
        "--imgsize=800,600",
        f"--camera={camera}",
        str(scad_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "openscad failed")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/render")
def render(req: RenderRequest) -> JSONResponse:
    job_id = uuid.uuid4().hex
    job_dir = RENDER_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    scad_path = job_dir / "model.scad"
    png_path = job_dir / "preview.png"
    stl_path = job_dir / "model.stl"

    scad_path.write_text(req.scad, encoding="utf-8")
    try:
        _run_openscad(scad_path, png_path, export_format="png", camera=req.camera)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    stl_written = False
    if req.include_stl:
        try:
            _run_openscad(scad_path, stl_path, export_format="binstl", camera=req.camera)
            stl_written = stl_path.exists()
        except Exception:
            stl_written = False

    return JSONResponse(
        {
            "job_id": job_id,
            "preview_path": str(png_path),
            "stl_path": str(stl_path) if stl_written else None,
        }
    )


@app.get("/preview/{job_id}")
def preview(job_id: str) -> FileResponse:
    png = RENDER_DIR / job_id / "preview.png"
    if not png.exists():
        raise HTTPException(status_code=404, detail="preview not found")
    return FileResponse(png, media_type="image/png")


@app.get("/stl/{job_id}")
def stl(job_id: str) -> FileResponse:
    path = RENDER_DIR / job_id / "model.stl"
    if not path.exists():
        raise HTTPException(status_code=404, detail="stl not found")
    return FileResponse(path, media_type="model/stl", filename="model.stl")
