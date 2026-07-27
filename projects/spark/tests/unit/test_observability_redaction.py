"""Redaction is the control that makes the privacy claim auditable, so it is tested
from the outside: what survives, what does not, and what the record says about the
difference."""

from __future__ import annotations

import sys
from typing import override

import pytest

from spark.common.errors import LimitExceededError, ProtocolViolationError
from spark.observability import redaction
from spark.observability.redaction import MAX_VALUE_CHARS, exception_summary, redact


def test_allow_listed_keys_survive() -> None:
    out = redact(None, "info", {"event": "admitted", "reason": "capacity_available", "cost": 12})

    assert out == {"event": "admitted", "reason": "capacity_available", "cost": 12}
    assert "redacted" not in out


def test_an_unknown_key_is_dropped_and_named() -> None:
    out = redact(None, "info", {"event": "parsed", "prompt": "the user's private question"})

    assert out["event"] == "parsed"
    assert "prompt" not in out
    # The name, so the omission is discoverable; never the value.
    assert out["redacted"] == ["prompt"]
    assert "private" not in str(out)


def test_dropped_names_are_sorted_so_records_diff_cleanly() -> None:
    out = redact(None, "info", {"event": "x", "zeta": 1, "alpha": 2, "mid": 3})

    assert out["redacted"] == ["alpha", "mid", "zeta"]


def test_a_long_allowed_string_is_truncated_with_its_true_length() -> None:
    out = redact(None, "info", {"event": "e", "code": "c" * (MAX_VALUE_CHARS + 50)})

    code = out["code"]
    assert isinstance(code, str)
    assert code.endswith(f"...[{MAX_VALUE_CHARS + 50} chars]")
    assert len(code) < MAX_VALUE_CHARS + 50


def test_an_object_of_unknown_shape_becomes_its_type_name() -> None:
    class Secret:
        @override
        def __repr__(self) -> str:  # pragma: no cover — must never be called
            return "hunter2"

    out = redact(None, "info", {"event": "e", "state": Secret()})

    assert out["state"] == "<Secret>"


def test_a_nested_mapping_is_filtered_by_the_same_allow_list() -> None:
    out = redact(None, "info", {"event": "e", "state": {"reason": "queue_full", "prompt": "leak"}})

    assert out["state"] == {"reason": "queue_full"}


def test_a_sequence_is_sanitised_element_by_element() -> None:
    class Opaque:
        pass

    out = redact(None, "info", {"event": "e", "error_frames": ["a.py:1:f", Opaque()]})

    assert out["error_frames"] == ["a.py:1:f", "<Opaque>"]


def test_a_spark_error_keeps_its_code_because_the_taxonomy_forbids_content() -> None:
    try:
        raise LimitExceededError("queue depth 512 exceeded")
    except LimitExceededError as exc:
        out = exception_summary(None, "error", {"event": "failed", "exc_info": exc})

    assert out["error_type"] == "LimitExceededError"
    assert out["error_code"] == LimitExceededError.code
    # The message is never promoted into a field, not even for our own errors.
    assert "512" not in str(out)


def test_a_foreign_exception_message_is_discarded_entirely() -> None:
    try:
        raise ValueError("failed to parse: the patient's diagnosis is ...")
    except ValueError as exc:
        out = exception_summary(None, "error", {"event": "failed", "exc_info": exc})

    assert out["error_type"] == "ValueError"
    assert "error_code" not in out
    assert "diagnosis" not in str(out)


def test_frames_are_kept_because_our_own_source_locations_are_safe() -> None:
    try:
        raise ProtocolViolationError("x")
    except ProtocolViolationError as exc:
        out = exception_summary(None, "error", {"exc_info": exc})

    frames = out["error_frames"]
    assert isinstance(frames, list)
    assert frames
    assert all(frame.count(":") >= 2 for frame in frames)


def test_frames_are_capped_so_one_record_cannot_dominate_the_log() -> None:
    def recurse(depth: int) -> None:
        if depth == 0:
            raise ProtocolViolationError("bottom")
        recurse(depth - 1)

    out: dict[str, object] = {}
    try:
        recurse(redaction.MAX_FRAMES + 10)
    except ProtocolViolationError as exc:
        out = dict(exception_summary(None, "error", {"exc_info": exc}))

    frames = out["error_frames"]
    assert isinstance(frames, list)
    assert len(frames) == redaction.MAX_FRAMES


def test_an_exc_info_triple_is_accepted_because_stdlib_logging_produces_one() -> None:
    out: dict[str, object] = {}
    try:
        raise ValueError("x")
    except ValueError:
        out = dict(exception_summary(None, "error", {"exc_info": sys.exc_info()}))

    assert out["error_type"] == "ValueError"


def test_exc_info_true_is_accepted_because_log_exception_passes_it() -> None:
    out: dict[str, object] = {}
    try:
        raise LimitExceededError("x")
    except LimitExceededError:
        out = dict(exception_summary(None, "error", {"exc_info": True}))

    assert out["error_type"] == "LimitExceededError"
    assert out["error_code"] == LimitExceededError.code


@pytest.mark.parametrize("value", [None, False])
def test_an_absent_exception_leaves_no_error_fields(value: object) -> None:
    out = exception_summary(None, "error", {"event": "e", "exc_info": value})

    assert "error_type" not in out
