"""Retry policy (design §14)."""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass

from sil.dto.dag import NodeOp


@dataclass(frozen=True, slots=True)
class RetryDecision:
    retry: bool
    sleep_s: float
    reason: str


def max_node_retries() -> int:
    return int(os.environ.get("SIL_MAX_NODE_RETRIES", "3"))


def max_attempts_for(op: NodeOp, *, mid_stream: bool = False) -> int:
    if op == "spark.generate":
        return 0 if mid_stream else 2
    if op in {"spark.embed", "spark.rerank", "spark.ocr"}:
        return 3
    if op in {"gbrain.search", "gbrain.index_check"}:
        return 2
    if op == "tool.invoke":
        # Mint tools: 0 auto-retry (design §14).
        return 0
    if op in {"control.clarify", "control.fail"}:
        return 0
    return 1


def should_retry(
    op: NodeOp,
    *,
    attempt: int,
    http_status: int | None,
    mid_stream: bool = False,
    mint_tool: bool = False,
) -> RetryDecision:
    if mint_tool or (op == "tool.invoke"):
        return RetryDecision(False, 0.0, "mint_no_retry")
    if mid_stream and op == "spark.generate":
        return RetryDecision(False, 0.0, "mid_stream_no_retry")
    max_a = max_attempts_for(op, mid_stream=mid_stream)
    # attempt is 1-based completed tries
    if attempt >= max_a:
        return RetryDecision(False, 0.0, "max_attempts")
    if http_status == 429:
        # Honour retry_after via caller; small jittered backoff default.
        return RetryDecision(True, _backoff(attempt, base=0.5), "admission_429")
    if http_status is not None and http_status >= 500:
        return RetryDecision(True, _backoff(attempt), "spark_5xx")
    if http_status is None:
        return RetryDecision(True, _backoff(attempt), "connection")
    # 4xx (except 429) — no retry
    return RetryDecision(False, 0.0, "client_error")


def _backoff(attempt: int, *, base: float = 0.1) -> float:
    # Jittered exponential; cap to avoid thundering herd.
    delay = min(2.0, base * (2 ** max(0, attempt - 1)))
    return float(delay * (0.5 + random.random()))


def sleep_backoff(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)
