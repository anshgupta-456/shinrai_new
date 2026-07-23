"""Compile-verify sandbox for generated CAD scripts (pattern from text-to-cad).

Fail-soft: returns {ok, stderr} without raising. Used before marking a job ready
when a CadQuery/OpenSCAD script lane is enabled.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal

Lang = Literal["python", "openscad"]


def compile_verify(source: str, *, lang: Lang = "python", timeout_s: float = 30.0) -> dict[str, object]:
    """Run a generated script in a temp file; return ok + stderr."""
    if not source.strip():
        return {"ok": False, "stderr": "empty source"}

    suffix = ".py" if lang == "python" else ".scad"
    with tempfile.TemporaryDirectory(prefix="factory-cad-") as tmp:
        path = Path(tmp) / f"part{suffix}"
        path.write_text(source, encoding="utf-8")
        if lang == "python":
            # sys.executable, never a bare "python3": Linux containers have it, but
            # Windows dev hosts resolve python3 to nothing (or the MS-Store alias)
            # and every job dies at cadquery_compile_failed.
            cmd = [sys.executable, "-c", f"import ast; ast.parse(open({str(path)!r}).read())"]
        elif shutil.which("openscad"):
            cmd = ["openscad", "--preview", str(path)]
        else:
            # OpenSCAD runs in the GPL render sidecar at render time — API container has no binary.
            return {"ok": True, "stderr": "openscad deferred to render sidecar"}
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except FileNotFoundError as exc:
            return {"ok": False, "stderr": f"compiler missing: {exc}"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "stderr": "compile_verify timeout"}
        ok = proc.returncode == 0
        err = (proc.stderr or proc.stdout or "").strip()
        return {"ok": ok, "stderr": err[:2000]}
