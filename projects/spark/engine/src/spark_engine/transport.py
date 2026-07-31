"""``SubprocessTransport``: the leaf that actually starts an engine and reads its socket.

This is the file the Phase 2 brief warns about — *"code that can only be verified on the box
will be written faster than it can be verified"* — so it is built to shrink that surface as far
as it will go.

**Everything that can be a pure function is one.** Parsing the endpoint out of argv, finding the
model path, deciding what an SSE line means, and turning a readiness reply into a yes/no are all
module-level functions with no I/O, and every one of them is unit-tested on a machine with no
GPU. What is left — spawn, poll, stream, terminate — is orchestration with almost no branching,
and it is the only part that genuinely needs hardware to exercise.

**Why argv is parsed rather than configured.** The endpoint could have been passed in beside the
argv, and then two sources would describe the same process. They would eventually disagree, and
the failure would be a connect timeout against a server that is running perfectly well on the
other port. `plugins/args.py` resolved this argv from the manifest and the flags gate approved
it, so argv is the authority on how the process was started; anything that must match it is read
from it.

## Two honest limits

**Token counts are inferred, not reported.** An OpenAI-compatible stream carries no per-chunk
token count — `usage` arrives only at the end, if at all. Each streamed event is counted as one
token, which is what llama.cpp emits in practice. The runner's ceiling therefore protects the
*accounting*; the hard guarantee is that ``max_tokens`` is also sent to the engine, so the engine
stops on its own even if our count drifts. Both matter: ours keeps the ledger honest, theirs
keeps the device safe.

**The weight measurement is the artefact's size on disk.** llama.cpp mmaps the GGUF, so resident
weight bytes track the file closely — but it is a proxy, not a reading of device memory, and it
will overstate for a partially-offloaded model. It is a real measurement of a real thing, which
is what reconciliation needs; it is not a claim about VRAM.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import httpx

from spark.common.errors import ConfigurationError, SparkError
from spark.common.units import Bytes, Millis, Tokens
from spark.observability.logging import get_logger
from spark_engine.openai_compat import Completion, CompletionStream

COMPONENT: Final = "spark_engine.transport"

_DONE: Final = "[DONE]"
"""The sentinel an OpenAI-compatible stream ends with. Not JSON, so it is checked first."""

_DATA_PREFIX: Final = "data:"

_DEFAULT_HOST: Final = "127.0.0.1"
_DEFAULT_PORT: Final = 8080
"""Matched to `plugins/args.py`. Only reached if argv omits them, which the resolver never
does — a default that silently differed from the resolver's would connect somewhere else."""


class TransportError(SparkError):
    """The engine could not be started, reached, or read.

    One class because the runner turns every failure into one ``LoadError`` anyway. The
    *message* carries the distinction an operator needs; the type does not have to.
    """

    code = "engine.transport_failed"


# ---------------------------------------------------------------------------
# Pure functions. Everything below this line is testable without a process.
# ---------------------------------------------------------------------------


def endpoint_from_argv(argv: tuple[str, ...]) -> tuple[str, int]:
    """Read the host and port the engine was told to bind.

    Reads argv rather than taking configuration, because argv is what actually started the
    process — see the module docstring. A malformed port is a refusal rather than a fallback:
    silently using 8080 when the engine is on 8081 presents as a connect timeout, which is the
    least diagnosable failure this class can produce.
    """
    host, port = _DEFAULT_HOST, _DEFAULT_PORT
    for index, arg in enumerate(argv):
        following = argv[index + 1] if index + 1 < len(argv) else None
        if arg == "--host" and following is not None:
            host = following
        elif arg == "--port" and following is not None:
            try:
                port = int(following)
            except ValueError as exc:
                raise ConfigurationError(
                    f"engine argv carries a non-numeric port: {following!r}"
                ) from exc
    return host, port


def model_path_from_argv(argv: tuple[str, ...]) -> Path:
    """Find the artefact the engine was pointed at, for the weight measurement.

    ``-m`` and ``--model`` are the two spellings llama.cpp and vLLM use between them. Absent, we
    cannot measure anything, and a runner that cannot measure must refuse rather than guess —
    the same rule the device probe follows.
    """
    for index, arg in enumerate(argv):
        if arg in {"-m", "--model"} and index + 1 < len(argv):
            return Path(argv[index + 1])
    raise ConfigurationError("engine argv names no model path (-m / --model): nothing to measure")


_WARMUP_PROMPT: Final = "warmup"
"""Content-free by construction. A warm-up prompt crosses the same boundary a user's does, and
a realistic one would put invented user text on a path that is never meant to carry any."""


def measure_weights(path: Path) -> Bytes:
    """The artefact's size on disk, as a stand-in for resident weights.

    A proxy with a known bias — see the module docstring. Zero-length or missing is a refusal:
    ``load`` treats a zero measurement as "nothing was loaded", and it is better to say so here,
    where the path is in hand, than to return 0 and have the runner guess why.
    """
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise TransportError(f"cannot measure {path}: {exc}") from exc
    if size <= 0:
        raise TransportError(f"model artefact is empty: {path}")
    return Bytes(size)


@dataclass(frozen=True, slots=True)
class SseFrame:
    """One decoded ``data:`` line: a piece of completion, the end, or neither."""

    completion: Completion | None = None
    done: bool = False


def parse_sse_line(line: str) -> SseFrame:
    """Decode one line of an OpenAI-compatible stream.

    Returns an empty frame for anything that is not a payload — keep-alive newlines, comment
    lines, and the blank line between events. Those are normal traffic, not errors, and a
    parser that raised on them would turn a healthy stream into a failed generation.

    A malformed payload IS an error: it means the engine is speaking a protocol we do not
    understand, and continuing would silently drop tokens the user is being charged for.
    """
    stripped = line.strip()
    if not stripped or stripped.startswith(":") or not stripped.startswith(_DATA_PREFIX):
        return SseFrame()

    payload = stripped[len(_DATA_PREFIX) :].strip()
    if payload == _DONE:
        return SseFrame(done=True)

    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise TransportError(f"engine sent a non-JSON stream payload: {payload[:120]!r}") from exc

    return SseFrame(completion=_completion_from(document))


def _completion_from(document: Any) -> Completion | None:
    """Project one streamed chunk onto :class:`Completion`.

    Handles both shapes seen in the wild: the OpenAI ``choices[].text`` envelope, and the
    ``content``/``stop`` form llama.cpp's native endpoint uses. Accepting both costs a few lines
    and removes a class of "works on my endpoint" failure.
    """
    if not isinstance(document, dict):
        raise TransportError(f"engine sent a stream payload that is not an object: {document!r}")

    text, finished = "", False
    choices = document.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            text = str(first.get("text") or first.get("delta", {}).get("content") or "")
            # `finish_reason` is null until the final chunk, then "stop" or "length". Either
            # means the engine is done; which one it was is the RUNNER's decision, because only
            # the runner knows whether OUR ceiling was the cause.
            finished = first.get("finish_reason") is not None
    else:
        text = str(document.get("content") or "")
        finished = bool(document.get("stop"))

    if not text and not finished:
        # A chunk with neither content nor an ending — a role preamble, a usage-only frame.
        # Not an error, and not something to charge a token for.
        return None
    return Completion(
        text=text,
        # One token per event; see the module docstring for why this is inferred and what
        # actually guarantees the ceiling.
        tokens=Tokens(1 if text else 0),
        stop=finished,
    )


def is_ready(status_code: int, body: str) -> bool:
    """Whether a readiness reply means the engine can serve.

    ``200`` alone is not enough: llama.cpp answers ``/health`` with 200 and
    ``{"status": "loading model"}`` while the weights are still being mapped, and dispatching
    to it then produces a confusing failure on the first real request instead of a clear wait.
    """
    if status_code != httpx.codes.OK:
        return False
    try:
        document = json.loads(body)
    except json.JSONDecodeError:
        # A 200 with a body we cannot read is treated as ready: some servers answer with a bare
        # "OK". The first real request is the backstop.
        return True
    if isinstance(document, dict):
        status = str(document.get("status", "")).lower()
        return "load" not in status
    return True


# ---------------------------------------------------------------------------
# The orchestration. This is the part that needs a box.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransportPolicy:
    """Timeouts, all of them bounded.

    An unbounded wait anywhere here is an engine process that hangs the whole runtime with no
    error to point at.
    """

    readiness_timeout: Millis = Millis(600_000)
    """Ten minutes. A cold 15 GB load off a network mount genuinely takes minutes, and a
    timeout shorter than the honest worst case turns a slow start into a crash loop."""

    readiness_poll: Millis = Millis(250)
    request_timeout: Millis = Millis(300_000)
    terminate_grace: Millis = Millis(10_000)
    """How long SIGTERM gets before SIGKILL. The engine should flush and exit; if it will not,
    it is holding the device and something has to take it back."""


class SubprocessTransport:
    """Spawns an OpenAI-compatible engine and streams from it."""

    __slots__ = ("_client", "_log", "_policy", "_process", "_url")

    def __init__(self, policy: TransportPolicy | None = None, logger: Any | None = None) -> None:
        self._policy = policy if policy is not None else TransportPolicy()
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._process: asyncio.subprocess.Process | None = None
        self._client: httpx.AsyncClient | None = None
        self._url = ""

    @property
    def pid(self) -> int | None:
        """The running engine's PID, or ``None`` when nothing is running.

        Exists so device memory can be ATTRIBUTED. ``nvidia-smi`` reports usage per compute
        process, and on a shared cluster the total is somebody else's job as much as it is
        ours — so a gate that compares the ledger against the card has to name the process it
        means. Without this it would either reach into a private slot or compare against a
        whole-device figure that another tenant can move.

        ``None`` once the process has exited, not just when it was never started: a returncode
        means the PID may already have been reused, and attributing memory to a recycled PID is
        worse than reporting nothing.
        """
        process = self._process
        if process is None or process.returncode is not None:
            return None
        return process.pid

    async def warmup(self, prompts: int) -> None:
        """Generate ``prompts`` times, discarding the output.

        This transport drives a **generating** engine, so it warms by generating — which is the
        whole reason warm-up moved here from `ModelManager`. The manager cannot know that; an
        embedding transport warms by encoding, and neither should have to be special-cased above.

        Never raises. Warm-up buys latency, not correctness: a model that loaded and reconciled
        is serviceable whether or not it warmed, and a warm-up failure that refused the load
        would trade a real capability for an optimisation.
        """
        for _ in range(max(0, prompts)):
            stream = self.complete(_WARMUP_PROMPT, Tokens(1))
            try:
                async for _completion in stream:
                    break
            except Exception as exc:
                self._log.warning("warmup_failed", component=COMPONENT, error=str(exc))
                return
            finally:
                await stream.aclose()

    async def start(self, argv: tuple[str, ...]) -> Bytes:
        """Spawn, wait for readiness, and measure. Cleans up after itself on any failure."""
        if not argv:
            raise ConfigurationError("engine argv is empty: nothing to start")

        host, port = endpoint_from_argv(argv)
        measured = await asyncio.to_thread(measure_weights, model_path_from_argv(argv))
        self._url = f"http://{host}:{port}"

        try:
            # argv is not untrusted input: it was resolved from a signed manifest by
            # `plugins/args.py` and screened against `forbidden_flags` before reaching here,
            # and it is passed as a list so no shell ever interprets it.
            self._process = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.DEVNULL,
                # The engine's own logs are discarded on purpose: they carry prompt text, and
                # the prompt crosses this boundary in one frame and is logged on neither side.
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
            # Including cancellation: a half-started engine left holding the device is worse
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
        """Poll until the engine says it can serve, or the deadline passes.

        Also watches the process: a spawn that exits immediately — a bad flag, a missing
        library — would otherwise be discovered only when the readiness deadline expires ten
        minutes later.
        """
        assert self._client is not None  # noqa: S101 — set immediately before this call
        deadline = asyncio.get_running_loop().time() + int(self._policy.readiness_timeout) / 1000.0
        while asyncio.get_running_loop().time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                raise TransportError(
                    f"engine exited during startup with code {self._process.returncode}"
                )
            try:
                response = await self._client.get("/health")
            except httpx.HTTPError:
                pass  # not listening yet; normal during startup
            else:
                if is_ready(response.status_code, response.text):
                    return
            await asyncio.sleep(int(self._policy.readiness_poll) / 1000.0)
        raise TransportError(
            f"engine did not become ready within {int(self._policy.readiness_timeout)} ms"
        )

    def complete(self, prompt: str, max_tokens: Tokens) -> CompletionStream:
        # An async generator satisfies `CompletionStream` structurally — including `aclose`,
        # which is the method the runner relies on to stop an abandoned generation.
        return self._stream(prompt, max_tokens)

    async def _stream(self, prompt: str, max_tokens: Tokens) -> AsyncGenerator[Completion]:
        """Stream one completion. Closing this generator cancels it at the engine.

        The `async with` around the response is what makes that true: abandoning the generator
        runs its `finally`, which closes the HTTP response, which drops the connection — and a
        dropped connection is how an OpenAI-compatible engine learns to stop decoding.
        """
        if self._client is None:
            raise TransportError("complete() before a successful start()")

        body = {
            "prompt": prompt,
            # Sent as well as enforced locally. Our token count is inferred (module docstring),
            # so this is the guarantee that actually binds the device.
            "max_tokens": int(max_tokens),
            "stream": True,
        }
        async with self._client.stream("POST", "/v1/completions", json=body) as response:
            if response.status_code != httpx.codes.OK:
                raise TransportError(f"engine refused the completion: HTTP {response.status_code}")
            async for line in response.aiter_lines():
                frame = parse_sse_line(line)
                if frame.done:
                    return
                if frame.completion is not None:
                    yield frame.completion

    async def aclose(self) -> None:
        """Stop the engine and release the client. Idempotent."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

        process = self._process
        self._process = None
        if process is None or process.returncode is not None:
            return

        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(
                process.wait(), timeout=int(self._policy.terminate_grace) / 1000.0
            )
        except TimeoutError:
            # It is holding the device and will not give it back politely.
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        self._log.info("engine_stopped", component=COMPONENT, exit_code=process.returncode)
