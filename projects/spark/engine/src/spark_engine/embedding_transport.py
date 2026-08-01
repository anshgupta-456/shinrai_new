"""``SubprocessEmbeddingTransport``: starts an embeddings server and reads its socket.

The sibling of :mod:`spark_engine.transport`, and built to the same discipline the Phase 2 brief
demands — *"code that can only be verified on the box will be written faster than it can be
verified"*. Everything that can be a pure function is one: decoding an embeddings response is
module-level and unit-tested with no process, no socket and no GPU. What is left is spawn, poll,
post, terminate.

**Named for the API, not the engine.** ``/v1/embeddings`` is the OpenAI-compatible surface that
llama.cpp, vLLM and text-embeddings-inference all serve, so naming it after the protocol keeps a
second engine from needing a second transport.

## Why it reuses the generation transport's helpers rather than copying them

``endpoint_from_argv``, ``model_path_from_argv`` and ``measure_weights`` are argv and filesystem
arithmetic with nothing generation-specific in them. Importing them is what keeps a bug fixed once
from being fixed once per transport — and the endpoint parser in particular has already earned
its keep: a mis-parsed port presents as a connect timeout against a server running perfectly well
somewhere else.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, Final

import httpx

from spark.common.units import Bytes
from spark.observability.logging import get_logger
from spark_engine.transport import (
    TransportError,
    TransportPolicy,
    endpoint_from_argv,
    measure_weights,
    model_path_from_argv,
)

COMPONENT: Final = "spark_engine.embedding_transport"

_WARMUP_TEXT: Final = "warmup"
"""Content-free by construction. A warm-up input crosses the same boundary a user's does, and a
realistic one would put invented user text on a path that is never meant to carry any."""

_EMBEDDINGS_PATH: Final = "/v1/embeddings"


def vectors_from_response(document: Any) -> tuple[tuple[float, ...], ...]:
    """Project an OpenAI-compatible embeddings body onto plain vectors.

    Handles the two shapes seen in the wild: the ``{"data": [{"embedding": [...]}]}`` envelope,
    and the bare ``{"embedding": [...]}`` some servers return for a single input.

    **Ordered by the server's own ``index`` when it supplies one.** A caller that batches relies
    on position, and a transport that returned vectors in arrival order would silently attach the
    wrong vector to the wrong text — a corruption with no symptom until someone searches.

    A malformed body raises rather than returning what it could parse. Half a batch is worse than
    none: the caller cannot tell which half.
    """
    if not isinstance(document, dict):
        raise TransportError(f"embeddings response is not an object: {type(document).__name__}")

    if "data" in document:
        rows = document["data"]
        if not isinstance(rows, list):
            raise TransportError("embeddings response 'data' is not a list")
        indexed: list[tuple[int, tuple[float, ...]]] = []
        for position, row in enumerate(rows):
            if not isinstance(row, dict):
                raise TransportError("embeddings response row is not an object")
            order = row.get("index")
            indexed.append(
                (order if isinstance(order, int) else position, _vector(row.get("embedding")))
            )
        return tuple(vector for _, vector in sorted(indexed, key=lambda item: item[0]))

    if "embedding" in document:
        return (_vector(document["embedding"]),)

    raise TransportError("embeddings response carries neither 'data' nor 'embedding'")


def _vector(raw: Any) -> tuple[float, ...]:
    if not isinstance(raw, list) or not raw:
        raise TransportError("an embedding must be a non-empty list of numbers")
    try:
        return tuple(float(value) for value in raw)
    except (TypeError, ValueError) as exc:
        raise TransportError(f"an embedding carries a non-numeric value: {exc}") from exc


class SubprocessEmbeddingTransport:
    """Spawns an embeddings server and posts to it."""

    __slots__ = ("_client", "_log", "_policy", "_process", "_url")

    def __init__(self, policy: TransportPolicy | None = None, logger: Any | None = None) -> None:
        self._policy = policy if policy is not None else TransportPolicy()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._process: asyncio.subprocess.Process | None = None
        self._client: httpx.AsyncClient | None = None
        self._url = ""

    @property
    def pid(self) -> int | None:
        """The running engine's PID, for attributing device memory to it.

        ``None`` once the process has exited, not merely when it was never started: a returncode
        means the PID may already have been reused, and attributing memory to a recycled PID is
        worse than reporting nothing.
        """
        process = self._process
        if process is None or process.returncode is not None:
            return None
        return process.pid

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        """Spawn, wait for readiness, and measure. Cleans up after itself on any failure."""
        if not argv:
            raise TransportError("engine argv is empty: nothing to start")

        host, port = endpoint_from_argv(argv)
        measured = await asyncio.to_thread(measure_weights, model_path_from_argv(argv))
        self._url = f"http://{host}:{port}"

        try:
            self._process = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.DEVNULL,
                # Discarded on purpose: engine logs carry input text, and the input crosses this
                # boundary in one request and is logged on neither side.
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as exc:
            raise TransportError(f"cannot start {argv[0]!r}: {exc}") from exc

        self._client = httpx.AsyncClient(
            base_url=self._url,
            timeout=httpx.Timeout(int(self._policy.request_timeout) / 1000.0),
        )
        try:
            await self._await_ready()
        except BaseException:
            # Including cancellation: a half-started engine still holding the device is worse
            # than a failed load, because nothing afterwards knows to reclaim it.
            await self.aclose()
            raise

        self._log.info(
            "engine_started",
            component=COMPONENT,
            endpoint=self._url,
            measured_bytes=int(measured),
        )
        return measured

    async def _await_ready(self) -> None:
        """Poll until the engine answers an embeddings request, not merely until it listens.

        A generation server can be probed with ``/health``; not every embeddings server exposes
        one, and "the socket accepted a connection" is a weaker claim than "the model is loaded
        and will encode". Probing with the real operation makes readiness mean what it says.
        """
        assert self._client is not None  # noqa: S101 — set immediately before this call
        loop = asyncio.get_running_loop()
        deadline = loop.time() + int(self._policy.readiness_timeout) / 1000.0
        while loop.time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                raise TransportError(
                    f"engine exited during startup with code {self._process.returncode}"
                )
            with contextlib.suppress(httpx.HTTPError, TransportError):
                await self.embed((_WARMUP_TEXT,))
                return
            await asyncio.sleep(int(self._policy.readiness_poll) / 1000.0)
        raise TransportError(
            f"engine did not become ready within {int(self._policy.readiness_timeout)} ms"
        )

    async def warmup(self, prompts: int) -> None:
        """Encode ``prompts`` times, discarding the vectors.

        Warming by **encoding**, which is the whole reason warm-up lives behind a transport: the
        manager cannot know that an embedding engine is not warmed by generating.

        Never raises. Warm-up buys latency, not correctness — a model that loaded and reconciled
        is serviceable whether or not it warmed, and refusing a load over a warm-up failure would
        trade a real capability for an optimisation.
        """
        for _ in range(max(0, prompts)):
            try:
                await self.embed((_WARMUP_TEXT,))
            except Exception as exc:
                self._log.warning("warmup_failed", component=COMPONENT, error=str(exc))
                return

    async def embed(self, texts: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        """Encode each input. One vector out per text in, in the same order."""
        if self._client is None:
            raise TransportError("embed() before a successful start()")

        try:
            response = await self._client.post(_EMBEDDINGS_PATH, json={"input": list(texts)})
        except httpx.HTTPError as exc:
            raise TransportError(f"embeddings request failed: {exc}") from exc

        if response.status_code != httpx.codes.OK:
            raise TransportError(f"embeddings endpoint returned {response.status_code}")

        vectors = vectors_from_response(response.json())
        if len(vectors) != len(texts):
            # A silent length mismatch is how the wrong vector ends up attached to the wrong
            # text, which has no symptom until someone searches and gets nonsense.
            raise TransportError(f"engine returned {len(vectors)} vectors for {len(texts)} inputs")
        return vectors

    async def aclose(self) -> None:
        """Shut the engine down. Idempotent."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

        process = self._process
        self._process = None
        if process is None or process.returncode is not None:
            return

        process.terminate()
        try:
            await asyncio.wait_for(
                process.wait(), timeout=int(self._policy.terminate_grace) / 1000.0
            )
        except TimeoutError:
            # It is holding the device and will not give it back on request.
            process.kill()
            with contextlib.suppress(Exception):
                await process.wait()


__all__ = ["SubprocessEmbeddingTransport", "vectors_from_response"]
