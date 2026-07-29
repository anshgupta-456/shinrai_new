"""Incoming HTTP payload validation.

Strict Pydantic models for incoming JSON.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(alias="model")
    prompt: str
    max_tokens: int = 256
    stream: bool = True
    workload_class: str = "interactive"
    session_id: str | None = None
    stop: list[str] = Field(default_factory=list)
