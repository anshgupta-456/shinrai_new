"""SparkClient unit tests against mocked HTTP (no Spark internals)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from sil.errors import ConfigError, ValidationError
from sil.spark_client import SparkClient
from sil.spark_client.types import SparkError, SparkRequestMeta


def _resp(body: dict[str, Any], *, content_type: str = "application/json") -> MagicMock:
    mock = MagicMock()
    mock.read.return_value = json.dumps(body).encode("utf-8")
    mock.headers = {"Content-Type": content_type}
    mock.__enter__ = lambda s: s
    mock.__exit__ = MagicMock(return_value=False)
    return mock


def test_requires_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIL_SPARK_BASE_URL", raising=False)
    with pytest.raises(ConfigError):
        SparkClient()


def test_rejects_path_alias() -> None:
    client = SparkClient(base_url="http://127.0.0.1:9")
    with pytest.raises(ValidationError):
        client.embed("x", SparkRequestMeta(alias="/models/x.gguf", idempotency_key="k"))


def test_embed_parses_json() -> None:
    client = SparkClient(base_url="http://127.0.0.1:9")
    payload = {"embeddings": [[1.0, 2.0]], "tokens": 2}
    with patch("urllib.request.urlopen", return_value=_resp(payload)):
        out = client.embed("hi", SparkRequestMeta(alias="embed", idempotency_key="e1"))
    assert out.dimensions == 2
    assert out.embeddings == ((1.0, 2.0),)


def _sse_resp(sse: str) -> MagicMock:
    """Mock an SSE response the way urllib delivers one: iterable by line."""
    mock = MagicMock()
    mock.headers = {"Content-Type": "text/event-stream"}
    mock.__iter__ = lambda s: iter(
        [f"{line}\n".encode() for line in sse.split("\n")]
    )
    mock.__enter__ = lambda s: s
    mock.__exit__ = MagicMock(return_value=False)
    return mock


def test_generate_aggregates_sse() -> None:
    client = SparkClient(base_url="http://127.0.0.1:9")
    # Spark GenerateChunkSSE uses `text`, not OpenAI `delta`.
    sse = 'data: {"request_id":"r1","text":"hel"}\n\ndata: {"text":"lo"}\n\ndata: [DONE]\n'
    mock = _sse_resp(sse)
    captured: dict[str, Any] = {}

    def _capture(req: Any, *args: Any, **kwargs: Any) -> MagicMock:
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return mock

    with patch("urllib.request.urlopen", side_effect=_capture):
        out = client.generate("p", SparkRequestMeta(alias="genius", idempotency_key="g1"))
    assert out.text == "hello"
    assert out.request_id == "r1"
    # Spark GenerateRequest is extra=forbid — no messages/idempotency_key/cancel_token.
    assert captured["body"] == {
        "model": "genius",
        "prompt": "p",
        "max_tokens": 512,
        "stream": True,
        "workload_class": "interactive",
        "session_id": "g1",
        "stop": [],
    }
    assert set(captured["body"]) <= {
        "model",
        "prompt",
        "max_tokens",
        "stream",
        "workload_class",
        "session_id",
        "stop",
    }


def test_http_error_maps_to_spark_error() -> None:
    client = SparkClient(base_url="http://127.0.0.1:9")
    with patch.object(
        client,
        "_json",
        side_effect=SparkError("down", http_status=503, spark_code="busy"),
    ), pytest.raises(SparkError) as ei:
        client.health()
    assert ei.value.http_status == 503
    assert ei.value.spark_code == "busy"


def test_cancel_swallows_404() -> None:
    client = SparkClient(base_url="http://127.0.0.1:9")
    with patch.object(
        client,
        "_json",
        side_effect=SparkError("gone", http_status=404, spark_code="not_found"),
    ):
        client.cancel("req-1")  # no raise
