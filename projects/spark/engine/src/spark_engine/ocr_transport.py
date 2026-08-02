"""``SubprocessOcrTransport``: starts a completion server and reads OCR-shaped text.

S3-M12's architectural proof. Named for the **capability**, not a product OCR engine: the
transport frames prompts as OCR extraction and posts to an OpenAI-compatible
``/v1/completions`` surface that llama.cpp (and peers) already serve. Weight measurement and
process lifecycle reuse the generation transport's helpers so a bug fixed once stays fixed.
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

COMPONENT: Final = "spark_engine.ocr_transport"

_WARMUP_TEXT: Final = "warmup"
_COMPLETIONS_PATH: Final = "/v1/completions"
_OCR_PREFIX: Final = "Extract the text from the following document:\n\n"
"""Framing owned by this transport. The runner never invents OCR prompt policy."""

_DEFAULT_MAX_TOKENS: Final = 64


def text_from_completion_response(document: Any) -> str:
    """Project a non-streaming OpenAI-compatible completions body onto plain text.

    Handles the usual ``{"choices":[{"text":"..."}]}`` envelope. Malformed bodies raise rather
    than returning a partial guess — half an OCR result is worse than a refusal.
    """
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
    """Spawns a completion server and posts OCR-framed prompts to it."""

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
        if self._client is None:
            raise TransportError("ocr() before a successful start()")

        body = {
            "prompt": _OCR_PREFIX + document,
            "max_tokens": max(1, max_tokens),
            "stream": False,
        }
        try:
            response = await self._client.post(_COMPLETIONS_PATH, json=body)
        except httpx.HTTPError as exc:
            raise TransportError(f"ocr request failed: {exc}") from exc

        if response.status_code != httpx.codes.OK:
            raise TransportError(f"completions endpoint returned {response.status_code}")

        return text_from_completion_response(response.json())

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


__all__ = ["SubprocessOcrTransport", "text_from_completion_response"]
