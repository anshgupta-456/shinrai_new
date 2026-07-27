"""Tests for gateway DTOs."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from spark.gateway.dto.requests import GenerateRequest

def test_generate_request_validation():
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

def test_generate_request_forbids_extra():
    with pytest.raises(ValidationError):
        GenerateRequest(
            model="gpt2",
            prompt="hello",
            extra_field="invalid",
        )

def test_generate_request_defaults():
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
