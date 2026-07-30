"""The concrete engine channel: one connection, many correlated calls.

Lives in ``bootstrap`` because it is the only layer permitted to hold a concrete type and
open a socket. ``spark.memory`` and ``spark.plugins`` both need it and are independent
layers, so neither can own it; they receive it as an ``EngineChannel``.

Three properties are the design, and each closes a specific failure.

**One connection, multiplexed by correlation id.** Admission has a 200 ms budget and makes
a call inside it. A connection per request pays a connect on every call, which is the one
cost that budget cannot absorb.

**A single reader task owns the socket.** Every response arrives on the same stream, so
exactly one coroutine may read it. Waiters register a future against their correlation id
and the reader dispatches. Letting each caller read would mean two callers racing for one
another's replies, which presents as a response arriving for the wrong request — the
hardest class of bug to attribute in a request/response system.

**Cancel is written directly, never queued behind chunk traffic.** A cancel that waits for
the stream it is cancelling is not a cancel.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncIterator
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.units import Millis
from spark.interfaces.engine import (
    LENGTH_PREFIX_BYTES,
    MAX_FRAME_BYTES,
    EngineChannel,
    EngineUnavailableError,
    Frame,
    FrameError,
    FrameKind,
)
from spark.observability.logging import get_logger

COMPONENT: Final = "bootstrap.channel"

_STREAM_QUEUE_LIMIT: Final = 64
"""How many chunks may buffer for a slow consumer before the stream is cancelled.

Bounded on purpose. An unbounded queue is state, and this plane holds none — a client that
stops reading must not be able to grow the engine's memory. Cancelling is the honest
response: the consumer has already stopped caring.
"""


def is_unix_socket_supported() -> bool:
    """Whether this platform can do AF_UNIX through asyncio.

    False on Windows. CPython's asyncio has no ``open_unix_connection`` there even though
    the OS gained AF_UNIX, so the development machine cannot exercise the production
    transport. That is why :func:`connect` and :func:`serve_forever` accept a TCP loopback
    address as well — **so the tests that matter run on the dev machine.** Production is
    always the socket path.
    """
    return sys.platform != "win32" and hasattr(asyncio, "open_unix_connection")


async def _read_frame(reader: asyncio.StreamReader) -> Frame | None:
    """Read one length-prefixed frame, or ``None`` at a clean end of stream.

    The length is validated before the body is read. A prefix is a number the peer
    controls, and allocating whatever it claims is how one malformed frame exhausts the
    process.
    """
    try:
        header = await reader.readexactly(LENGTH_PREFIX_BYTES)
    except (asyncio.IncompleteReadError, ConnectionError):
        return None
    size = int.from_bytes(header, "big")
    if size <= 0 or size > MAX_FRAME_BYTES:
        raise FrameError(f"declared frame size {size} is outside (0, {MAX_FRAME_BYTES}]")
    try:
        body = await reader.readexactly(size)
    except (asyncio.IncompleteReadError, ConnectionError) as exc:
        raise FrameError("stream ended mid-frame") from exc
    return Frame.decode(body)


async def _write_frame(writer: asyncio.StreamWriter, frame: Frame) -> None:
    writer.write(frame.encode())
    await writer.drain()


class UnixChannel:
    """An ``EngineChannel`` over a stream socket.

    Named for the production transport. It also speaks TCP loopback, which is what the dev
    machine and CI use — see :func:`is_unix_socket_supported`.
    """

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        clock: Clock,
        *,
        logger: Any | None = None,
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._clock = clock
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._pending: dict[str, asyncio.Future[Frame]] = {}
        self._streams: dict[str, asyncio.Queue[Frame | None]] = {}
        self._pump: asyncio.Task[None] | None = None
        self._closed = False
        self._write_lock = asyncio.Lock()

    @classmethod
    async def connect(cls, address: str | tuple[str, int], clock: Clock) -> UnixChannel:
        """Open a connection. A path uses AF_UNIX; a host/port pair uses TCP loopback."""
        try:
            if isinstance(address, tuple):
                reader, writer = await asyncio.open_connection(address[0], address[1])
            else:
                # Absent on Windows, which is why `is_unix_socket_supported` exists and why
                # a tuple address is accepted at all. Guarded by the caller, not by this line.
                #
                # `unused-ignore` is listed alongside `attr-defined` because whether the
                # suppression is NEEDED depends on the platform mypy runs on: on Windows the
                # attribute is missing and `attr-defined` fires, on Linux it exists and
                # `warn_unused_ignores` (part of `strict`) then complains that the ignore was
                # pointless. Without both codes, `mypy src` cannot be clean on both platforms
                # — it was clean on the Windows dev machine and failed on the Linux H200,
                # which is how this was found.
                reader, writer = await asyncio.open_unix_connection(  # type: ignore[attr-defined, unused-ignore]
                    address
                )
        except OSError as exc:
            raise EngineUnavailableError(f"cannot reach the engine at {address!r}: {exc}") from exc
        channel = cls(reader, writer, clock)
        channel.start()
        return channel

    def start(self) -> None:
        if self._pump is None:
            self._pump = asyncio.create_task(self._read_loop())

    # -- the EngineChannel surface -----------------------------------------------------

    async def call(self, frame: Frame, deadline: Deadline) -> Frame:
        if self._closed:
            raise EngineUnavailableError("channel is closed")
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Frame] = loop.create_future()
        self._pending[frame.correlation] = future
        try:
            await self._send(frame)
            return await self._await_with_deadline(future, deadline, frame)
        finally:
            self._pending.pop(frame.correlation, None)

    async def _await_with_deadline(
        self, future: asyncio.Future[Frame], deadline: Deadline, frame: Frame
    ) -> Frame:
        """Race the reply against the deadline on the injected clock.

        ``clock.sleep`` rather than ``asyncio.wait_for``: a suite using ``FakeClock`` would
        otherwise either wait in real seconds or expire instantly, and a per-call deadline
        against a 200 ms admission budget is precisely the behaviour worth testing
        deterministically.
        """
        if future.done():
            # Already answered. Racing a zero-length timer against a completed future is a
            # coin toss, and losing it would report a timeout for a call that succeeded.
            return future.result()
        timer = asyncio.ensure_future(self._clock.sleep(deadline.remaining(self._clock)))
        racers: set[asyncio.Future[Any]] = {future, timer}
        try:
            done, _ = await asyncio.wait(racers, return_when=asyncio.FIRST_COMPLETED)
            if future not in done:
                # The engine may still answer later; nobody will be listening. Cancel so it
                # can stop working rather than finishing an answer for a departed caller.
                await self.cancel(frame.correlation)
                raise EngineUnavailableError(f"{frame.kind.value} exceeded its deadline")
            return future.result()
        finally:
            timer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await timer

    def stream(self, frame: Frame, deadline: Deadline) -> AsyncIterator[Frame]:
        return self._stream(frame, deadline)

    async def _stream(self, frame: Frame, deadline: Deadline) -> AsyncIterator[Frame]:
        """Yield frames until ``RESULT`` or ``ERROR``, cancelling on early exit.

        The ``finally`` is what makes a client disconnect free the engine's memory: closing
        the generator sends the cancel, rather than leaving the engine generating for a
        consumer that has gone.
        """
        if self._closed:
            raise EngineUnavailableError("channel is closed")
        queue: asyncio.Queue[Frame | None] = asyncio.Queue(maxsize=_STREAM_QUEUE_LIMIT)
        self._streams[frame.correlation] = queue
        try:
            await self._send(frame)
            while True:
                item = await self._take(queue, deadline, frame)
                if item is None:
                    raise EngineUnavailableError("engine closed the stream without terminating it")
                yield item
                if item.kind in {FrameKind.RESULT, FrameKind.ERROR}:
                    return
        finally:
            self._streams.pop(frame.correlation, None)
            await self.cancel(frame.correlation)

    async def _take(
        self, queue: asyncio.Queue[Frame | None], deadline: Deadline, frame: Frame
    ) -> Frame | None:
        """Deliver what has already arrived before considering the deadline.

        The ordering matters and the test that caught it is worth recording. A request whose
        deadline has already passed still has its frames delivered, because the *engine*
        honours the deadline too and terminates the stream with ``FinishReason.DEADLINE`` —
        that terminal chunk is the ABI's completion signal, and racing a zero-length timer
        against a full queue would discard it and report a transport failure instead.

        So: drain first, time out only when there is genuinely nothing to hand over.
        """
        if not queue.empty():
            return queue.get_nowait()
        getter = asyncio.ensure_future(queue.get())
        timer = asyncio.ensure_future(self._clock.sleep(deadline.remaining(self._clock)))
        racers: set[asyncio.Future[Any]] = {getter, timer}
        try:
            done, _ = await asyncio.wait(racers, return_when=asyncio.FIRST_COMPLETED)
            if getter not in done:
                raise EngineUnavailableError(f"{frame.kind.value} stream exceeded its deadline")
            return getter.result()
        finally:
            for task in (getter, timer):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, asyncio.InvalidStateError):
                    await task

    async def cancel(self, correlation: str) -> None:
        """Best-effort, and never raises.

        A lost cancel is not a leak — the engine's deadline and the lease TTL both reclaim.
        Raising here would turn a normal cleanup path into an error on every disconnect.
        """
        if self._closed:
            return
        with contextlib.suppress(Exception):
            await self._send(Frame(correlation=correlation, kind=FrameKind.CANCEL))

    async def aclose(self) -> None:
        self._closed = True
        if self._pump is not None:
            self._pump.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pump
            self._pump = None
        self._fail_all(EngineUnavailableError("channel closed"))
        self._writer.close()
        with contextlib.suppress(Exception):
            await self._writer.wait_closed()

    # -- internals ---------------------------------------------------------------------

    async def _send(self, frame: Frame) -> None:
        # Serialised: two coroutines interleaving writes would splice one frame's bytes
        # into another's, and the peer would see a length prefix that is not one.
        async with self._write_lock:
            try:
                await _write_frame(self._writer, frame)
            except (OSError, ConnectionError) as exc:
                raise EngineUnavailableError(f"write failed: {exc}") from exc

    async def _read_loop(self) -> None:
        """The single reader. Dispatches every frame to its correlation."""
        try:
            while True:
                frame = await _read_frame(self._reader)
                if frame is None:
                    break
                self._dispatch(frame)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._log.warning("engine_channel_read_failed", component=COMPONENT, error=str(exc))
        finally:
            self._closed = True
            self._fail_all(EngineUnavailableError("engine closed the connection"))

    def _dispatch(self, frame: Frame) -> None:
        queue = self._streams.get(frame.correlation)
        if queue is not None:
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                # A consumer that cannot keep up loses the stream rather than growing it.
                self._log.warning(
                    "engine_stream_consumer_too_slow",
                    component=COMPONENT,
                    correlation=frame.correlation,
                )
                self._streams.pop(frame.correlation, None)
                queue.put_nowait(None) if not queue.full() else None
            return
        future = self._pending.pop(frame.correlation, None)
        if future is not None and not future.done():
            future.set_result(frame)

    def _fail_all(self, error: Exception) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(error)
        self._pending.clear()
        for queue in self._streams.values():
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(None)
        self._streams.clear()


async def serve_forever(
    address: str | tuple[str, int],
    handler: Any,
    clock: Clock,
) -> asyncio.AbstractServer:
    """Bind and serve. Used by the engine process and by the test fake.

    ``handler`` receives a :class:`Frame` and a send callable. It lives on the engine side;
    this function only owns framing, so the same transport serves the real engine and the
    fake without either knowing about the other.
    """
    del clock

    async def _serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        lock = asyncio.Lock()
        # Referenced so the tasks are not garbage-collected mid-flight; discarded on
        # completion. An un-referenced task can be collected while still running, which
        # presents as a frame that was handled on some runs and not on others.
        handlers: set[asyncio.Task[None]] = set()

        async def send(frame: Frame) -> None:
            async with lock:
                with contextlib.suppress(OSError, ConnectionError):
                    await _write_frame(writer, frame)

        try:
            while True:
                frame = await _read_frame(reader)
                if frame is None:
                    break
                # Each frame is handled concurrently so a long EXECUTE stream does not
                # block the CANCEL that stops it. That is the whole reason cancel works.
                task = asyncio.create_task(handler(frame, send))
                handlers.add(task)
                task.add_done_callback(handlers.discard)
        except FrameError:
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    if isinstance(address, tuple):
        return await asyncio.start_server(_serve, address[0], address[1])
    # Both codes, for the same platform-dependence as `UnixChannel.connect` above: missing on
    # Windows so `attr-defined` fires there, present on Linux so `warn_unused_ignores` fires
    # here instead. Listing both is what makes the type gate platform-independent.
    server: asyncio.AbstractServer = await asyncio.start_unix_server(  # type: ignore[attr-defined, unused-ignore]
        _serve, path=address
    )
    return server


_: type[EngineChannel] = UnixChannel  # structural conformance check


def default_deadline(clock: Clock, budget_ms: int) -> Deadline:
    """Convenience for call sites that have a budget in milliseconds and no Deadline."""
    return Deadline.after(clock, Millis(budget_ms))
