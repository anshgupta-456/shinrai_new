"""§7A.2 — canary disagreement marks the job SUSPECT."""
from __future__ import annotations

from pathlib import Path

from drawing_pipeline.runtime.cache import ResultCache
from drawing_pipeline.runtime.envelope import run_job


def test_canary_disagreement_marks_suspect(tmp_path: Path) -> None:
    answers = iter([{"text": "3.2t"}, {"text": "PLANE-CHANGED"}])

    def canary() -> dict:
        return next(answers)

    envelope = run_job(
        "job-suspect",
        lambda cache: {"ok": True},
        cache=ResultCache(tmp_path / "cache"),
        probes={"uocr": lambda: {"up": True, "version": "stub", "p50_ms": 0}},
        canary_runner=canary,
        lease_dir=tmp_path / "lease",
    )
    assert envelope["canary_agrees"] is False
    assert envelope["suspect"] is True


def test_matching_canaries_are_not_suspect(tmp_path: Path) -> None:
    envelope = run_job(
        "job-ok",
        lambda cache: {"ok": True},
        cache=ResultCache(tmp_path / "cache"),
        probes={"uocr": lambda: {"up": True, "version": "stub", "p50_ms": 0}},
        canary_runner=lambda: {"text": "3.2t"},
        lease_dir=tmp_path / "lease",
    )
    assert envelope["canary_agrees"] is True
    assert envelope["suspect"] is False
