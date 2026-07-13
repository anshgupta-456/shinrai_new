"""Dataset abstraction layer.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from .base import (
    Dataset,
    DatasetUnavailable,
    GoldenAdapter,
    Sample,
    guess_language,
    infer_tier_from_ir,
)
from .registry import (
    EnabledDatasets,
    available_adapters,
    get_dataset,
    load_enabled,
    register,
)

__all__ = [
    "Dataset",
    "DatasetUnavailable",
    "GoldenAdapter",
    "Sample",
    "infer_tier_from_ir",
    "guess_language",
    "register",
    "get_dataset",
    "load_enabled",
    "available_adapters",
    "EnabledDatasets",
]
