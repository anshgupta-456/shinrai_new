"""``SubprocessRerankTransport``: starts a reranking server and reads its socket.

The sibling of :mod:`spark_engine.embedding_transport`, and built to the same discipline.
Everything that can be a pure function is one: decoding a reranking response is module-level
and unit-tested with no process, no socket and no GPU. What is left is spawn, poll, post,
terminate.

**Named for the API, not the engine.** ``/v1/rerank`` is the Jina/Cohere-compatible surface that
llama.cpp, vLLM and text-embeddings-inference all serve behind a ``--reranking`` flag, so naming
it after the protocol keeps a second engine from needing a second transport.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, Final

import httpx

from spark.common.units import Bytes
from spark.interfaces.runner import Score
from spark.observability.logging import get_logger
from spark_engine.transport import (
    TransportError,
    TransportPolicy,
    endpoint_from_argv,
    measure_weights,
    model_path_from_argv,
)

COMPONENT: Final = "spark_engine.rerank_transport"

_WARMUP_QUERY: Final = "warmup"
_WARMUP_PASSAGE: Final = "warmup passage"

_RERANK_PATH: Final = "/v1/rerank"


def scores_from_response(document: Any, expected_count: int) -> tuple[Score, ...]:
    if isinstance(document, (str, bytes)):
        import json  # noqa: PLC0415

        try:
            document = json.loads(document)
        except Exception as exc:
            raise TransportError("unreadable rerank response") from exc

    if not isinstance(document, dict):
        raise TransportError(f"rerank response is not an object: {type(document).__name__}")

    results = document.get("results")
    if not isinstance(results, list):
        raise TransportError("rerank response 'results' is not a list")

    if len(results) != expected_count:
        raise TransportError(f"engine returned {len(results)} scores for {expected_count} passages")

    indexed: list[Score | None] = [None] * expected_count
    for row in results:
        if not isinstance(row, dict):
            raise TransportError("rerank response row is not an object")
        index = row.get("index")
        # `bool` is a subclass of `int`, so the isinstance test alone accepts `"index": true`
        # as position 1. Excluded explicitly here and for the score below.
        if not isinstance(index, int) or isinstance(index, bool):
            raise TransportError("rerank response row missing integer 'index'")
        if index < 0 or index >= expected_count:
            raise TransportError(f"engine returned out-of-bounds index {index}")
        score = row.get("relevance_score")
        if not isinstance(score, (int, float)) or isinstance(score, bool):
            # Without the bool exclusion `"relevance_score": true` becomes 1.0 — a maximal
            # relevance invented from a field the server never meant as a number.
            raise TransportError("rerank response row missing numeric 'relevance_score'")

        if indexed[index] is not None:
            raise TransportError(f"engine returned duplicate score for index {index}")

        indexed[index] = Score(index=index, score=float(score))

    # Every slot is filled by pigeonhole: the row count equals `expected_count`, every index is
    # in range, and duplicates were refused. An "omitted score" pass over the list afterwards
    # could never fire, so it is not written — the three checks above are the guarantee.
    return tuple(score for score in indexed if score is not None)


class SubprocessRerankTransport:
    __slots__ = ("_client", "_log", "_policy", "_process", "_url")

    def __init__(self, policy: TransportPolicy | None = None, logger: Any | None = None) -> None:
        self._policy = policy if policy is not None else TransportPolicy()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._process: asyncio.subprocess.Process | None = None
        self._client: httpx.AsyncClient | None = None
        self._url = ""

    @property
    def pid(self) -> int | None:
        process = self._process
        if process is None or process.returncode is not None:
            return None
        return process.pid

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        if not argv:
            raise TransportError("engine argv is empty: nothing to start")

        host, port = endpoint_from_argv(argv)
        measured = await asyncio.to_thread(measure_weights, model_path_from_argv(argv))
        self._url = f"http://{host}:{port}"

        try:
            self._process = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.DEVNULL,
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
        assert self._client is not None  # noqa: S101
        loop = asyncio.get_running_loop()
        deadline = loop.time() + int(self._policy.readiness_timeout) / 1000.0
        while loop.time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                raise TransportError(
                    f"engine exited during startup with code {self._process.returncode}"
                )
            with contextlib.suppress(httpx.HTTPError, TransportError):
                await self.rerank(_WARMUP_QUERY, (_WARMUP_PASSAGE,))
                return
            await asyncio.sleep(int(self._policy.readiness_poll) / 1000.0)
        raise TransportError(
            f"engine did not become ready within {int(self._policy.readiness_timeout)} ms"
        )

    async def warmup(self, prompts: int) -> None:
        for _ in range(max(0, prompts)):
            try:
                await self.rerank(_WARMUP_QUERY, (_WARMUP_PASSAGE,))
            except Exception as exc:
                self._log.warning("warmup_failed", component=COMPONENT, error=str(exc))
                return

    async def rerank(self, query: str, passages: tuple[str, ...]) -> tuple[Score, ...]:
        if self._client is None:
            raise TransportError("rerank() before a successful start()")

        try:
            # llama.cpp Jina/OpenAI-compatible contract uses ``documents`` (DESIGN-V2 G4).
            # ``texts`` is a TEI alias some builds accept; ``documents`` is the common path.
            response = await self._client.post(
                _RERANK_PATH, json={"query": query, "documents": list(passages)}
            )
        except httpx.HTTPError as exc:
            raise TransportError(f"rerank request failed: {exc}") from exc

        if response.status_code != httpx.codes.OK:
            raise TransportError(f"rerank endpoint returned {response.status_code}")

        return scores_from_response(response.json(), len(passages))

    async def aclose(self) -> None:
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
            process.kill()
            with contextlib.suppress(Exception):
                await process.wait()


__all__ = ["SubprocessRerankTransport", "scores_from_response"]
