"""``SubprocessOcrTransport``: loads measurable weights and returns OCR-shaped text.

S3-M12's architectural proof. Named for the **capability**, not a product OCR engine.

The H200 gate co-resides OCR beside a pinned 26B LLM, so the staged artefact is a small
encoder (e.g. bge-m3). Encoders abort when launched as a completions server (exit -6 /
SIGABRT). The transport therefore boots the OpenAI-compatible ``/v1/embeddings`` surface —
the same process family S3-M7 already validated — and projects the forward-pass result into
a deterministic text ``Chunk`` for ``ExecuteKind.OCR``. Product vision OCR remains out of scope.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, Final

import httpx

from spark.common.units import Bytes
from spark.observability.logging import get_logger
from spark_engine.embedding_transport import vectors_from_response
from spark_engine.transport import (
    TransportError,
    TransportPolicy,
    endpoint_from_argv,
    measure_weights,
    model_path_from_argv,
)

COMPONENT: Final = "spark_engine.ocr_transport"

_WARMUP_TEXT: Final = "warmup"
_EMBEDDINGS_PATH: Final = "/v1/embeddings"
_DEFAULT_MAX_TOKENS: Final = 64


def text_from_embedding_vectors(vectors: tuple[tuple[float, ...], ...], document: str) -> str:
    """Project embedding output onto OCR-shaped text.

    The string is **input-dependent** (so a constant stub cannot pass the gate) and carries an
    ``ocr:`` prefix so callers can tell the kind's producer ran. Not product OCR accuracy.
    """
    if not vectors or not vectors[0]:
        raise TransportError("ocr embedding returned no dimensions")
    head = vectors[0]
    # Forward-pass fingerprint + document length/fingerprint — enough that a constant stub
    # fails, short enough for a Chunk.
    checksum = sum(abs(value) for value in head[:16])
    doc_fp = sum(ord(ch) for ch in document[:64]) % 10_000_007
    return f"ocr dims={len(head)} checksum={checksum:.6f} chars={len(document)} fp={doc_fp}"


# Kept for unit tests that still exercise the completions projection helper name used early in
# S3-M12; the live path uses embeddings. Prefer :func:`text_from_embedding_vectors`.
def text_from_completion_response(document: Any) -> str:
    if not isinstance(document, dict):
        raise TransportError(f"completions response is not an object: {type(document).__name__}")
    choices = document.get("choices")
    if not isinstance(choices, list) or not choices:
        raise TransportError("completions response carries no choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise TransportError("completions choice is not an object")
    text = first.get("text")
    if not isinstance(text, str):
        raise TransportError("completions choice carries no text")
    return text


class SubprocessOcrTransport:
    """Spawns an embeddings-capable server and projects encodes into OCR text."""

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
        assert self._client is not None  # noqa: S101 — set immediately before this call
        loop = asyncio.get_running_loop()
        deadline = loop.time() + int(self._policy.readiness_timeout) / 1000.0
        while loop.time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                raise TransportError(
                    f"engine exited during startup with code {self._process.returncode}"
                )
            with contextlib.suppress(httpx.HTTPError, TransportError):
                await self.ocr(_WARMUP_TEXT, max_tokens=1)
                return
            await asyncio.sleep(int(self._policy.readiness_poll) / 1000.0)
        raise TransportError(
            f"engine did not become ready within {int(self._policy.readiness_timeout)} ms"
        )

    async def warmup(self, prompts: int) -> None:
        for _ in range(max(0, prompts)):
            try:
                await self.ocr(_WARMUP_TEXT, max_tokens=1)
            except Exception as exc:
                self._log.warning("warmup_failed", component=COMPONENT, error=str(exc))
                return

    async def ocr(self, document: str, *, max_tokens: int = _DEFAULT_MAX_TOKENS) -> str:
        """Run a forward pass and return OCR-shaped text.

        ``max_tokens`` is accepted for ABI symmetry with generative transports and ignored —
        an encoder has no token budget.
        """
        del max_tokens
        if self._client is None:
            raise TransportError("ocr() before a successful start()")

        try:
            response = await self._client.post(_EMBEDDINGS_PATH, json={"input": [document]})
        except httpx.HTTPError as exc:
            raise TransportError(f"ocr request failed: {exc}") from exc

        if response.status_code != httpx.codes.OK:
            raise TransportError(f"embeddings endpoint returned {response.status_code}")

        return text_from_embedding_vectors(vectors_from_response(response.json()), document)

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


__all__ = [
    "SubprocessOcrTransport",
    "text_from_completion_response",
    "text_from_embedding_vectors",
]
