"""Plane fingerprint — §7A.2. Recorded before stage 1 and after stage 9."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

PIPELINE_VERSION = "drawing_pipeline-0c"
DEFAULT_SERVICES = ("paddle", "uocr", "qwen", "sam", "mlsd", "rtdetr")


def _probe(fn: Callable[[], dict] | None) -> dict[str, Any]:
    try:
        body = (fn or (lambda: {"up": False, "version": "", "p50_ms": None}))()
        return {
            "up": bool(body.get("up")),
            "version": body.get("version") or "",
            "p50_ms": body.get("p50_ms"),
        }
    except Exception as exc:  # noqa: BLE001 — a down probe is an empty contribution
        return {
            "up": False,
            "version": "",
            "p50_ms": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def fingerprint(
    *,
    probes: dict[str, Callable[[], dict]] | None = None,
    git_sha: str = "",
    tables: dict[str, str] | None = None,
    switches: dict[str, str] | None = None,
    pipeline_version: str = PIPELINE_VERSION,
) -> dict[str, Any]:
    found = probes or {}
    names = tuple(dict.fromkeys((*DEFAULT_SERVICES, *found)))
    plane = {name: _probe(found.get(name)) for name in names}
    plane["tunnel_drops_during_job"] = 0
    return {
        "plane": plane,
        "pipeline_version": pipeline_version,
        "git_sha": git_sha,
        "tables": dict(tables or {}),
        "switches": dict(switches or {}),
    }
