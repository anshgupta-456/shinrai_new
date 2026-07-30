"""The parts of ``SubprocessTransport`` that need no subprocess.

Everything here is a pure function by design, and that design is the point: the transport is the
one file in Phase 2 that genuinely cannot be verified on a machine with no GPU, so as much of it
as possible was pushed out of the orchestration and into functions that can be.

What is left unverified after this file is spawn, poll, stream and terminate — four calls with
almost no branching. Every *decision* the transport makes is tested below.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from spark_engine.transport import (
    TransportError,
    endpoint_from_argv,
    is_ready,
    measure_weights,
    model_path_from_argv,
    parse_sse_line,
)

from spark.common.errors import ConfigurationError
from spark.common.result import unwrap
from spark.models.manifest import ManifestParser
from spark.plugins.args import resolve_engine_argv

PRODUCTION_ARGV = (
    "llama-server",
    "-m",
    "/models/genius/weights.gguf",
    "--host",
    "127.0.0.1",
    "--port",
    "8080",
    "-ngl",
    "999",
    "-c",
    "131072",
    "-np",
    "4",
    "-fa",
    "on",
    "-ctk",
    "q8_0",
    "-ctv",
    "q4_0",
    "--jinja",
    "--reasoning-format",
    "deepseek",
)
"""The real thing: exactly what `plugins/args.py` resolves for the shipped genius manifest."""


# -- the endpoint ---------------------------------------------------------------------------


def test_the_endpoint_comes_from_the_argv_that_started_the_process() -> None:
    """Two sources describing one process eventually disagree, and the failure is a connect
    timeout against a server running perfectly well somewhere else."""
    assert endpoint_from_argv(PRODUCTION_ARGV) == ("127.0.0.1", 8080)


def test_a_non_default_endpoint_is_honoured() -> None:
    """The case that matters: several engines on one box cannot share 8080.

    The host here is a routable address rather than `0.0.0.0` deliberately — the parser must
    return whatever argv said, but a wildcard bind is something this project never wants an
    engine doing, and a test that used one as its example would read as endorsement.
    """
    argv = ("llama-server", "-m", "/m.gguf", "--host", "10.4.0.7", "--port", "9001")
    assert endpoint_from_argv(argv) == ("10.4.0.7", 9001)


def test_a_malformed_port_is_refused_rather_than_defaulted() -> None:
    """Falling back to 8080 when argv said something else would produce the least diagnosable
    failure this class can make: a timeout against a healthy engine on another port."""
    with pytest.raises(ConfigurationError, match="non-numeric port"):
        endpoint_from_argv(("llama-server", "-m", "/m.gguf", "--port", "eighty-eighty"))


def test_a_trailing_flag_with_no_value_does_not_crash() -> None:
    """Truncated argv is malformed input, not a reason to raise IndexError inside a transport."""
    assert endpoint_from_argv(("llama-server", "-m", "/m.gguf", "--port")) == ("127.0.0.1", 8080)


# -- the artefact ---------------------------------------------------------------------------


def test_the_model_path_is_found_under_either_spelling() -> None:
    """`-m` is llama.cpp's, `--model` is vLLM's. One runner drives both."""
    assert model_path_from_argv(PRODUCTION_ARGV) == Path("/models/genius/weights.gguf")
    assert model_path_from_argv(("python", "--model", "/models/x")) == Path("/models/x")


def test_argv_with_no_model_is_refused() -> None:
    """Nothing to measure means nothing to report, and a runner that cannot measure must refuse
    rather than guess — the same rule the device probe follows."""
    with pytest.raises(ConfigurationError, match="no model path"):
        model_path_from_argv(("llama-server", "--port", "8080"))


def test_the_weight_measurement_is_the_artefact_size(tmp_path: Path) -> None:
    """A proxy for resident weights with a known bias, but a real measurement of a real thing —
    which is what reconciliation needs."""
    artefact = tmp_path / "weights.gguf"
    artefact.write_bytes(b"x" * 4096)

    assert int(measure_weights(artefact)) == 4096


def test_a_missing_artefact_is_refused_with_its_path(tmp_path: Path) -> None:
    """The operator needs to know *which* file, because the usual cause is a mount that did not
    arrive."""
    with pytest.raises(TransportError, match="cannot measure"):
        measure_weights(tmp_path / "absent.gguf")


def test_an_empty_artefact_is_refused(tmp_path: Path) -> None:
    """Zero bytes reaches `load` as "nothing was measured". Better to say so here, where the
    path is in hand, than to return 0 and have the runner guess why."""
    artefact = tmp_path / "empty.gguf"
    artefact.touch()

    with pytest.raises(TransportError, match="empty"):
        measure_weights(artefact)


# -- the stream -----------------------------------------------------------------------------


def test_an_openai_chunk_becomes_one_completion() -> None:
    payload = json.dumps({"choices": [{"text": "Hello", "finish_reason": None}]})

    frame = parse_sse_line(f"data: {payload}")

    assert frame.completion is not None
    assert frame.completion.text == "Hello"
    assert int(frame.completion.tokens) == 1
    assert frame.completion.stop is False


def test_a_finish_reason_marks_the_engines_own_stop() -> None:
    """`stop` here means the MODEL finished. Whether that becomes `STOP` or `LENGTH` is the
    runner's decision, because only the runner knows whether our ceiling was the cause."""
    payload = json.dumps({"choices": [{"text": "!", "finish_reason": "stop"}]})

    frame = parse_sse_line(f"data: {payload}")

    assert frame.completion is not None
    assert frame.completion.stop is True


def test_the_native_llamacpp_shape_is_also_accepted() -> None:
    """`content`/`stop` is what llama.cpp's own endpoint emits. Accepting both shapes removes a
    class of "works on my endpoint" failure for a few lines of code."""
    frame = parse_sse_line('data: {"content": " world", "stop": false}')

    assert frame.completion is not None
    assert frame.completion.text == " world"
    assert frame.completion.stop is False


def test_a_chat_delta_is_accepted() -> None:
    """`/v1/chat/completions` nests the text under `delta.content` instead of `text`."""
    payload = json.dumps({"choices": [{"delta": {"content": "hi"}, "finish_reason": None}]})

    frame = parse_sse_line(f"data: {payload}")

    assert frame.completion is not None
    assert frame.completion.text == "hi"


def test_the_done_sentinel_ends_the_stream() -> None:
    """Not JSON, which is why it is checked before parsing."""
    assert parse_sse_line("data: [DONE]").done is True
    assert parse_sse_line("data: [DONE]").completion is None


@pytest.mark.parametrize(
    "line",
    ["", "   ", "\n", ": keep-alive", "event: message", "id: 7"],
    ids=["empty", "blank", "newline", "comment", "event", "id"],
)
def test_non_payload_lines_are_ignored_rather_than_rejected(line: str) -> None:
    """Keep-alives, comments and the blank line between events are normal SSE traffic. A parser
    that raised on them would turn a healthy stream into a failed generation."""
    frame = parse_sse_line(line)

    assert frame.completion is None
    assert frame.done is False


def test_an_empty_chunk_charges_no_token() -> None:
    """Role preambles and usage-only frames carry no text. Counting them would bill a user for
    protocol overhead and consume ceiling that produced nothing."""
    payload = json.dumps({"choices": [{"text": "", "finish_reason": None}]})

    assert parse_sse_line(f"data: {payload}").completion is None


def test_a_malformed_payload_is_an_error_not_a_skip() -> None:
    """Unlike a keep-alive, this means the engine is speaking a protocol we do not understand.
    Skipping it would silently drop tokens the user is being charged for."""
    with pytest.raises(TransportError, match="non-JSON"):
        parse_sse_line("data: {not json at all")


def test_a_payload_that_is_not_an_object_is_an_error() -> None:
    with pytest.raises(TransportError, match="not an object"):
        parse_sse_line("data: [1, 2, 3]")


# -- readiness ------------------------------------------------------------------------------


def test_a_loading_engine_is_not_ready() -> None:
    """**The check that matters.** llama.cpp answers `/health` with 200 while the weights are
    still being mapped, so status code alone would dispatch work at a model that cannot serve
    it — producing a confusing failure on the first real request instead of a clear wait."""
    assert is_ready(200, '{"status": "loading model"}') is False


def test_an_ok_engine_is_ready() -> None:
    assert is_ready(200, '{"status": "ok"}') is True


def test_a_non_200_is_never_ready() -> None:
    assert is_ready(503, '{"status": "ok"}') is False


def test_a_200_with_an_unreadable_body_is_treated_as_ready() -> None:
    """Some servers answer with a bare `OK`. The first real request is the backstop, and
    refusing here would make this transport reject a working engine."""
    assert is_ready(200, "OK") is True


# -- the whole chain ------------------------------------------------------------------------


def test_the_transport_understands_the_argv_the_resolver_actually_emits() -> None:
    """**The seam test.** Four components have to agree on one command line: the manifest
    declares the context and concurrency, `plugins/args.py` resolves them into argv, the
    forbidden-flags gate screens it, and this transport reads the endpoint and artefact back out
    of it.

    Each was tested against its own idea of what argv looks like. This is the only assertion
    that the *real* resolver's output, for the *real* shipped manifest, is something the *real*
    transport can parse — the class of mismatch that unit tests on either side cannot see.
    """
    raw = (
        Path(__file__).parent.parent.parent / "models" / "gemma-4-26b-a4b-qat" / "model.yaml"
    ).read_bytes()
    manifest = unwrap(ManifestParser().parse(raw))

    argv = resolve_engine_argv(
        manifest.runtime.runner,
        "/models/gemma-4-26b-a4b-qat/weights.gguf",
        max_context_per_session=int(manifest.policy.max_context_per_session),
        max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
    )

    assert endpoint_from_argv(argv) == ("127.0.0.1", 8080)
    assert model_path_from_argv(argv).name == "weights.gguf"
    # Loopback only: the engine is an unauthenticated server holding the whole KV pool, so a
    # reachable address here would be a GPU exposed without identity.
    assert endpoint_from_argv(argv)[0] == "127.0.0.1"
