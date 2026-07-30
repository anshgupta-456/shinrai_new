"""Fake ``EngineTransport`` implementations.

The runner's whole design rests on this file being possible: if a credible transport double can
be written, then every decision rule in ``OpenAICompatRunner`` is testable on a machine with no
GPU, and only the leaf that opens a socket is not. The Phase 2 brief states the target as *"the
untestable-here surface should be a few hundred lines, not a few thousand"* — these fakes are
what make that true rather than aspirational.

They are **honest** fakes: they stream, they count tokens, they signal their own stop condition,
and closing them stops generation. Misbehaviour lives in the dedicated doubles at the bottom,
where lying is the declared purpose.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from spark_engine.openai_compat import Completion

from spark.common.units import Bytes, Tokens


@dataclass
class FakeTransport:
    """Streams a fixed script, then stops the way a finished model does.

    ``pieces`` is what the engine "generates". One token each by default, because the
    conformance suite reasons in whole tokens and a fractional accounting would obscure which
    ceiling arithmetic was under test.
    """

    measured_bytes: Bytes
    pieces: Sequence[str] = ("Spark", " runs", " the", " model", ".")
    tokens_each: Tokens = Tokens(1)

    stop_at_end: bool = True
    """Whether the last piece carries the engine's own stop signal.

    ``False`` models an engine whose stream simply ends — a truncated upstream, a closed
    connection — which the runner must still terminate cleanly rather than hang on.
    """

    started_with: tuple[str, ...] | None = None
    """The argv the runner passed to ``start``. Recorded so a test can assert the resolved
    manifest argv actually reached the process boundary, rather than assuming it did."""

    starts: int = 0
    closed: bool = False
    streams_opened: int = 0
    streams_closed: int = 0
    """``streams_opened == streams_closed`` is the leak assertion: a generation the runner
    abandoned without closing is a decode slot the engine keeps spending."""

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        self.starts += 1
        self.started_with = argv
        return self.measured_bytes

    def complete(self, prompt: str, max_tokens: Tokens) -> AsyncIterator[Completion]:
        del prompt, max_tokens  # a real engine reads both; the script does not depend on them
        return self._stream()

    async def _stream(self) -> AsyncIterator[Completion]:
        self.streams_opened += 1
        try:
            for index, text in enumerate(self.pieces):
                last = index == len(self.pieces) - 1
                yield Completion(
                    text=text,
                    tokens=self.tokens_each,
                    stop=last and self.stop_at_end,
                )
        finally:
            # Runs on exhaustion AND on `aclose()`, which is exactly the property the runner
            # depends on to stop an abandoned generation.
            self.streams_closed += 1

    async def aclose(self) -> None:
        self.closed = True


@dataclass
class RefusingTransport:
    """Raises on ``start``. Models a spawn failure, a timeout, a refused connection.

    The runner must turn any of those into one ``LoadError`` — an exception escaping ``load``
    would take down the engine process because a manifest was wrong.
    """

    error: Exception = field(default_factory=lambda: OSError("no such executable"))

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        raise self.error

    def complete(self, prompt: str, max_tokens: Tokens) -> AsyncIterator[Completion]:
        del prompt, max_tokens
        raise AssertionError("complete() must not be reachable after start() failed")

    async def aclose(self) -> None:
        return None


@dataclass
class UnmeasuringTransport:
    """Reports zero bytes from ``start``.

    A transport that measured nothing has not loaded anything, and the runner must refuse
    rather than publish a model whose footprint the ledger believes is free.
    """

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return Bytes(0)

    def complete(self, prompt: str, max_tokens: Tokens) -> AsyncIterator[Completion]:
        del prompt, max_tokens
        raise AssertionError("complete() must not be reachable after a zero measurement")

    async def aclose(self) -> None:
        return None


@dataclass
class OverProducingTransport:
    """Emits far more tokens per piece than the ceiling allows.

    The dangerous transport: KV was reserved for the admitted length, so output beyond it is
    memory nobody granted. The runner must clamp rather than trust.
    """

    measured_bytes: Bytes
    tokens_each: Tokens = Tokens(1_000)
    pieces: int = 5

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return self.measured_bytes

    def complete(self, prompt: str, max_tokens: Tokens) -> AsyncIterator[Completion]:
        del prompt, max_tokens
        return self._stream()

    async def _stream(self) -> AsyncIterator[Completion]:
        for _ in range(self.pieces):
            yield Completion(text="flood", tokens=self.tokens_each, stop=False)

    async def aclose(self) -> None:
        return None


@dataclass
class NeverEndingTransport:
    """Generates without ever stopping.

    Models the case the ceiling exists for, and the case a cancel has to interrupt: without an
    external limit this stream would run forever, so any test using it also proves the runner —
    not the engine — is what ends a generation.
    """

    measured_bytes: Bytes
    tokens_each: Tokens = Tokens(1)
    streams_closed: int = 0

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        del argv
        return self.measured_bytes

    def complete(self, prompt: str, max_tokens: Tokens) -> AsyncIterator[Completion]:
        del prompt, max_tokens
        return self._stream()

    async def _stream(self) -> AsyncIterator[Completion]:
        try:
            index = 0
            while True:
                yield Completion(text=f"tok{index}", tokens=self.tokens_each, stop=False)
                index += 1
        finally:
            self.streams_closed += 1

    async def aclose(self) -> None:
        return None
