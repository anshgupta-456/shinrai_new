"""P5-M1 — observability must not retain raw prompt bodies."""

from __future__ import annotations

from sil.observability.tracing import Span


def test_span_end_strips_prompt_like_keys() -> None:
    span = Span(name="sil.node", span_id="s1", parent_id=None, start_mono=0.0)
    span.end(
        prompt="secret prompt",
        message="secret message",
        text="secret text",
        body="secret body",
        content="secret content",
        node_id="n1",
        tokens=12,
    )
    assert "prompt" not in span.attrs
    assert "message" not in span.attrs
    assert "text" not in span.attrs
    assert "body" not in span.attrs
    assert "content" not in span.attrs
    assert span.attrs["node_id"] == "n1"
    assert span.attrs["tokens"] == 12
