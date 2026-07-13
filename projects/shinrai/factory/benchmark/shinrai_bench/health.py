"""health.py — low-level health probes (mechanisms, not policy).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Dependency-light on purpose: stdlib only (``urllib`` / ``subprocess`` / ``shutil``).
Preflight must be able to validate a machine *before* the heavy model/OCR/vision
dependencies are importable, so nothing here imports ``httpx``/``requests``/torch.

Each probe returns a plain dict so the policy layer (``preflight.py``) can compose
them into typed :class:`~shinrai_bench.preflight.CheckResult` objects, and so the
same probes double as runtime telemetry (e.g. GPU memory captured per sample).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit


def _candidate_urls(base: str, candidates: list[str] | None) -> list[str]:
    """Ordered, de-duplicated probe URLs for a service base.

    Works for both OpenAI-compatible VLM servers (answer ``/models``) and the
    ingest/OCR sidecars (answer ``/health`` or ``/``)."""
    base = base.rstrip("/")
    parts = urlsplit(base)
    origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
    if candidates:
        urls = [(base + c) if c.startswith("/") else f"{base}/{c}" for c in candidates]
    else:
        urls = [f"{base}/models", base, f"{base}/health", f"{origin}/health", f"{origin}/"]
    return list(dict.fromkeys(u for u in urls if u))


def http_reachable(base_url: str, *, timeout: float = 5.0,
                   candidates: list[str] | None = None) -> dict[str, Any]:
    """Is an HTTP service answering at ``base_url``?

    "Reachable" means the server returned *any* HTTP response — even a 404 — since
    that proves the process is up and bound. Only connection-level failures
    (refused / DNS / timeout) count as unreachable. Never raises."""
    if not base_url:
        return {"ok": False, "url": base_url, "status": None, "error": "no url configured"}
    last_err: str | None = None
    for url in _candidate_urls(base_url, candidates):
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (trusted on-prem hosts)
                return {"ok": True, "url": url, "status": getattr(resp, "status", None)}
        except urllib.error.HTTPError as exc:      # server responded → reachable
            return {"ok": True, "url": url, "status": exc.code}
        except Exception as exc:                    # noqa: BLE001 — try the next candidate
            last_err = f"{type(exc).__name__}: {exc}"
            continue
    return {"ok": False, "url": base_url, "status": None, "error": last_err or "unreachable"}


def gpu_info() -> dict[str, Any] | None:
    """GPU telemetry via ``nvidia-smi``; ``None`` when no NVIDIA GPU / tool present.

    Returns the first GPU's name + memory (MB) + utilization. Used both by the
    preflight ``gpu_available`` check and as per-sample telemetry on the WS."""
    try:
        out = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=name,memory.total,memory.used,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    line = out.stdout.strip().splitlines()[0]
    fields = [f.strip() for f in line.split(",")]
    if len(fields) < 4:
        return None
    name, total, used, util = fields[:4]

    def _num(v: str) -> float | None:
        try:
            return float(v)
        except ValueError:
            return None

    return {"name": name, "mem_total_mb": _num(total), "mem_used_mb": _num(used),
            "util_pct": _num(util)}


def disk_free_mb(path: Path) -> float:
    """Free space (MB) on the volume holding ``path`` — walking up to the nearest
    existing parent so the probe works before the dir is created."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / (1024 * 1024)
    except OSError:
        return 0.0


def can_write(path: Path, *, create: bool = True) -> dict[str, Any]:
    """Can we create ``path`` (a dir) and write+delete a file inside it? Never raises."""
    p = Path(path)
    try:
        if create:
            p.mkdir(parents=True, exist_ok=True)
        if not p.is_dir():
            return {"ok": False, "error": f"not a directory: {p}"}
        with tempfile.NamedTemporaryFile(dir=p, prefix=".preflight-", delete=True):
            pass
        return {"ok": True}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def load_json_schema(path: Path) -> dict[str, Any]:
    """Load + sanity-check a JSON Schema file. Never raises."""
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": f"schema file missing: {p}"}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {"ok": False, "error": f"schema not parseable: {exc}"}
    if not isinstance(data, dict) or not ({"type", "$schema", "properties"} & set(data)):
        return {"ok": False, "error": "file is not a JSON Schema (no type/$schema/properties)"}
    return {"ok": True, "detail": {"title": data.get("title"), "keys": len(data.get("properties") or {})}}
