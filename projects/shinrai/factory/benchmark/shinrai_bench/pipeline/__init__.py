"""Pipeline layer — stages + the typed status contract between them.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .base import (
    InfraError,
    JsonError,
    ModelError,
    OcrError,
    SkipSample,
    Stage,
    StageContext,
    StageError,
    StageTimeout,
)
from .stages import STAGE_REGISTRY

__all__ = [
    "Stage",
    "StageContext",
    "StageError",
    "StageTimeout",
    "InfraError",
    "OcrError",
    "ModelError",
    "JsonError",
    "SkipSample",
    "STAGE_REGISTRY",
]
