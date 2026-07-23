"""HITL v2 validation persistence — envelope + append-only audit per job.

Design: docs/planning/hitl-v2-design.md §6. Copy-on-write: the envelope is built
from the job's ir.json on first read and persisted only once mutated, so existing
jobs need no migration and the AI-only lane is untouched.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from factory_kernel.engineering_ir import build_envelope

ENVELOPE_FILE = "engineering_ir.json"
EVENTS_FILE = "element_events.jsonl"


def load_or_build_envelope(
    job_dir: Path,
    ir_dict: dict[str, Any],
    *,
    pipeline_sha: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return (envelope, persisted). Persisted envelopes win over fresh builds so
    operator state always survives a re-read."""
    path = job_dir / ENVELOPE_FILE
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), True
    return build_envelope(ir_dict, pipeline_sha=pipeline_sha), False


def save_envelope(job_dir: Path, envelope: dict[str, Any]) -> None:
    path = job_dir / ENVELOPE_FILE
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def append_event(job_dir: Path, event: dict[str, Any]) -> None:
    with (job_dir / EVENTS_FILE).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_events(job_dir: Path) -> list[dict[str, Any]]:
    path = job_dir / EVENTS_FILE
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out
