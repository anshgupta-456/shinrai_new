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


class EmbedRequest(BaseModel):
    """One text to encode.

    **One input per request, not a batch array.** `ExecuteRequest.prompt` is a single string in
    the frozen ABI, and batching is the scheduler's job — which is exactly why the batch working
    set cost model charges its constant once for a batch rather than once per item. A batch field
    here would put a second batching mechanism above the one admission already runs.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(alias="model")
    input: str
    workload_class: str = "interactive"
    session_id: str | None = None
