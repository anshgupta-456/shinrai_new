"""pipeline/base.py — the Stage interface + typed failures that map to the taxonomy.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A pipeline is an ordered list of :class:`Stage` objects (OCR → Vision/EUD → …).
Each stage either succeeds (returns a ``PASS`` :class:`StageResult`, mutating the
shared :class:`StageContext.artifacts`) or raises a **typed** failure whose
``.status`` is exactly one :class:`SampleStatus`. This is what keeps infra ≠ model:
an OCR outage raises :class:`OcrError` (infra), a garbled model answer raises
:class:`JsonError` (model), a wedged endpoint raises :class:`StageTimeout` — the
runner never has to guess. Any *unexpected* exception is treated as ``INFRA_ERROR``,
never as a wrong answer, so a benchmark bug can't be misread as a weak model.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Config
from ..datasets.base import Sample
from ..records import StageResult
from ..status import SampleStatus


#: Upload content types. The Factory/ingest APIs route on the declared type, so send
#: the real one — a PNG sketch posted as octet-stream can be rejected or mis-routed
#: (v1 sent "application/pdf" explicitly). Shared by the ocr + factory stages.
_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}


def content_type_for(path: Path) -> str:
    """Best-effort MIME type from the file extension (default: octet-stream)."""
    return _CONTENT_TYPES.get(Path(path).suffix.lower(), "application/octet-stream")


class StageError(Exception):
    """Base for typed stage failures. ``status`` is the taxonomy verdict."""

    status: SampleStatus = SampleStatus.INFRA_ERROR

    def __init__(self, message: str, *, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.detail = detail or {}


class StageTimeout(StageError):
    status = SampleStatus.TIMEOUT


class InfraError(StageError):
    status = SampleStatus.INFRA_ERROR


class OcrError(StageError):
    status = SampleStatus.OCR_ERROR


class ModelError(StageError):
    status = SampleStatus.MODEL_ERROR


class JsonError(StageError):
    status = SampleStatus.JSON_ERROR


class SkipSample(StageError):
    """Not a failure — the sample cannot/should not be scored (missing input,
    unsupported by the mode). Terminal ``SKIPPED``; never retried, never counted."""

    status = SampleStatus.SKIPPED


@dataclass
class StageContext:
    """Everything a stage needs + the artifacts accumulated across stages."""

    sample: Sample
    cfg: Config
    output_dir: Path                 # per-sample artifact dir (under the experiment)
    mode: str                        # offline_pred | vision_eud | full
    logger: Any = None
    artifacts: dict[str, Any] = field(default_factory=dict)

    def budget(self, stage: str) -> float | None:
        v = self.cfg.get(f"run.budgets_s.{stage}")
        return float(v) if v is not None else None


class Stage(ABC):
    """One pipeline step. Subclasses set :attr:`name`, optionally override
    :meth:`applies`, and implement :meth:`run`."""

    name: str = "stage"

    def applies(self, ctx: StageContext) -> bool:
        """False → the stage is recorded ``SKIPPED`` and the pipeline continues
        (e.g. OCR does not apply in ``offline_pred``)."""
        return True

    @abstractmethod
    def run(self, ctx: StageContext) -> StageResult:
        """Do the work; return a ``PASS`` StageResult (latency is set by the runner)
        or raise a typed :class:`StageError`."""

    def ok(self, **detail: Any) -> StageResult:
        """Convenience: a PASS result for this stage."""
        return StageResult(stage=self.name, status=SampleStatus.PASS, detail=detail)
