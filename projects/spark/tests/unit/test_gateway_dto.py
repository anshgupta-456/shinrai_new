"""Tests for gateway DTOs."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from spark.gateway.dto.requests import GenerateRequest


def test_generate_request_validation() -> None:
    req = GenerateRequest(
        model="gpt2",
        prompt="hello",
    )
    assert req.model == "gpt2"
    assert req.prompt == "hello"
    assert req.max_tokens == 256
    assert req.stream is True
    assert req.workload_class == "interactive"
    assert req.session_id is None
    assert req.stop == []


def test_generate_request_forbids_extra() -> None:
    with pytest.raises(ValidationError):
        GenerateRequest(
            model="gpt2",
            prompt="hello",
            # The unknown field is the subject of the test: the model sets
            # `extra="forbid"`, so this must raise. mypy is right that the argument
            # does not exist, which is exactly what is being asserted at runtime.
            extra_field="invalid",  # type: ignore[call-arg]
        )


def test_generate_request_defaults() -> None:
    req = GenerateRequest(
        model="gpt2",
        prompt="hello",
        max_tokens=100,
        stream=False,
        workload_class="bulk",
        session_id="session_123",
        stop=["\n"],
    )
    assert req.max_tokens == 100
    assert req.stream is False
    assert req.workload_class == "bulk"
    assert req.session_id == "session_123"
    assert req.stop == ["\n"]
