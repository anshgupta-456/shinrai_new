"""End-to-end through the real structlog configuration.

Asserting on the emitted line rather than on the processor chain: the chain is easy to
get right in isolation and easy to wire up wrongly, and the wiring is what the privacy
claim depends on. In particular, a third-party log record taking a different path than
ours would defeat redaction entirely, so that case is tested explicitly.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest
import structlog

from spark.common.errors import LimitExceededError
from spark.observability.correlation import request_scope
from spark.observability.logging import configure_logging, get_logger
from tests.fixtures.builders import make_context


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """Logging is process-global; leaving it configured would leak into other tests."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        yield
    finally:
        root.handlers, root.level = saved_handlers, saved_level
        structlog.reset_defaults()


def _emitted(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    out = capsys.readouterr().out.strip()
    return [json.loads(line) for line in out.splitlines() if line]


def test_a_record_carries_level_timestamp_component_and_event(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    get_logger("memory.budget").info("reserved", bytes=1024)

    (record,) = _emitted(capsys)
    assert record["event"] == "reserved"
    assert record["level"] == "info"
    assert record["component"] == "memory.budget"
    assert record["bytes"] == 1024
    assert record["timestamp"].endswith("Z")


def test_the_in_scope_request_appears_without_the_caller_passing_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    ctx = make_context(tenant="tenant-x")

    with request_scope(ctx):
        get_logger("scheduler").info("queued")

    (record,) = _emitted(capsys)
    assert record["request_id"] == ctx.request_id
    assert record["tenant"] == "tenant-x"
    assert record["workload"] == "interactive"


def test_content_never_reaches_the_output(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info", json_output=True)
    get_logger("gateway").info("received", prompt="my salary is 4,000,000 JPY")

    (record,) = _emitted(capsys)
    assert "prompt" not in record
    assert "salary" not in json.dumps(record)
    assert record["redacted"] == ["prompt"]


def test_a_third_party_record_is_redacted_on_the_same_terms(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    # A stdlib logger that has never heard of structlog — uvicorn, asyncio, httpx.
    logging.getLogger("uvicorn.error").warning("connection from %s", "10.0.0.7")

    (record,) = _emitted(capsys)
    assert record["level"] == "warning"
    assert "10.0.0.7" not in json.dumps(record)
    assert record["event"].startswith("connection from")


def test_a_level_below_the_threshold_is_not_emitted(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="warning", json_output=True)
    log = get_logger("c")
    log.info("suppressed")
    log.warning("kept")

    events = [record["event"] for record in _emitted(capsys)]
    assert events == ["kept"]


def test_an_exception_is_reported_by_type_code_and_frames(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    try:
        raise LimitExceededError("queue depth 512 exceeded")
    except LimitExceededError:
        get_logger("scheduler").exception("rejected")

    (record,) = _emitted(capsys)
    assert record["error_type"] == "LimitExceededError"
    assert record["error_code"] == LimitExceededError.code
    assert record["error_frames"]
    assert "512" not in json.dumps(record)


def test_console_format_is_human_readable_and_still_redacted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=False)
    get_logger("c").info("started", prompt="secret")

    out = capsys.readouterr().out
    assert "started" in out
    assert "secret" not in out


def test_an_unknown_level_fails_loudly_at_configuration_time() -> None:
    with pytest.raises(ValueError, match="unknown log level"):
        configure_logging(level="verbose", json_output=True)


def test_reconfiguring_replaces_rather_than_stacks_handlers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info", json_output=True)
    configure_logging(level="info", json_output=True)
    get_logger("c").info("once")

    assert len(_emitted(capsys)) == 1
