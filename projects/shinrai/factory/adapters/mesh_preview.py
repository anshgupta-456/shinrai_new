"""Mesh preview client — calls factory-mesh sidecar (:8422) when GPU eval window is open.

Production CAD truth stays SketchIR → CadQuery/OpenSCAD → STEP.
Neural mesh is an optional operator viewport hint only.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx

MESH_URL = os.environ.get("FACTORY_MESH_URL", "").rstrip("/")
MESH_TIMEOUT_S = float(os.environ.get("FACTORY_MESH_TIMEOUT", "600"))


async def request_mesh_preview(image_path: Path, *, out_glb: Path) -> dict[str, object]:
    """POST sketch PNG to mesh sidecar; write GLB on success. Fail-soft dict."""
    if not MESH_URL:
        return {"ok": False, "stderr": "mesh_preview_disabled: FACTORY_MESH_URL unset"}

    image_path = Path(image_path)
    out_glb = Path(out_glb)
    if not image_path.is_file():
        return {"ok": False, "stderr": f"mesh_preview_no_image: {image_path}"}

    try:
        async with httpx.AsyncClient(timeout=MESH_TIMEOUT_S) as client:
            data = image_path.read_bytes()
            resp = await client.post(
                f"{MESH_URL}/generate",
                files={"file": (image_path.name, data, "image/png")},
            )
            if resp.status_code == 503:
                return {"ok": False, "stderr": f"mesh_preview_skipped: {resp.text[:300]}"}
            if resp.status_code >= 400:
                return {"ok": False, "stderr": f"mesh_preview_failed: {resp.status_code} {resp.text[:500]}"}
            out_glb.parent.mkdir(parents=True, exist_ok=True)
            out_glb.write_bytes(resp.content)
    except httpx.TimeoutException:
        return {"ok": False, "stderr": f"mesh_preview_timeout after {MESH_TIMEOUT_S}s"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "stderr": f"mesh_preview_failed: {exc}"}

    if not out_glb.is_file() or out_glb.stat().st_size == 0:
        return {"ok": False, "stderr": "mesh_preview_failed: empty GLB"}

    return {"ok": True, "glb_path": str(out_glb), "stderr": ""}
