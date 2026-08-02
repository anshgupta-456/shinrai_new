"""Spark client package."""

from __future__ import annotations

from sil.spark_client.client import SparkClient
from sil.spark_client.types import (
    EmbedResult,
    GenerateResult,
    OcrResult,
    RerankResult,
    SparkError,
    SparkRequestMeta,
)

__all__ = [
    "EmbedResult",
    "GenerateResult",
    "OcrResult",
    "RerankResult",
    "SparkClient",
    "SparkError",
    "SparkRequestMeta",
]
