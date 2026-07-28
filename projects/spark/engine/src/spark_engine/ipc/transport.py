"""Socket plumbing for the engine side.

Deliberately duplicated from the client's plumbing in ``spark.bootstrap.channel``, and the
duplication is the point: ``spark_engine`` may import ``spark.interfaces`` and
``spark.common`` and nothing else. Reaching into ``spark.bootstrap`` for a shared reader
would drag the entire control-plane object graph into the engine process, which is exactly
what the two-distribution split exists to prevent.

**What is shared is the format, not the plumbing.** ``Frame.encode`` and ``Frame.decode``
live in ``spark.interfaces.engine`` and are the single definition of the wire, so a change
to the protocol cannot land on one side only. What each side owns is about twenty lines of
``readexactly``, which is the cheaper thing to duplicate.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from spark.interfaces.engine import (
    LENGTH_PREFIX_BYTES,
    MAX_FRAME_BYTES,
    Frame,
    FrameError,
)

Handler = Callable[[Frame, Callable[[Frame], Awaitable[None]]], Coroutine[Any, Any, None]]

async def read_frame(reader: asyncio.StreamReader) -> Frame | None:
    """One length-prefixed frame, or ``None`` at a clean end of stream.

    The declared size is validated before the body is read. A length prefix is a number the
    peer controls, and allocating whatever it claims is how one malformed frame exhausts the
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


async def serve(address: str | tuple[str, int], handler: Handler) -> asyncio.AbstractServer:
    """Bind and dispatch frames concurrently.

    **Concurrently per frame, which is the entire reason cancellation works.** A long
    ``EXECUTE`` handled inline would block the ``CANCEL`` frame that stops it, and a cancel
    that waits for the stream it is cancelling is not a cancel.
    """

    async def _connection(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        write_lock = asyncio.Lock()
        tasks: set[asyncio.Task[None]] = set()

        async def send(frame: Frame) -> None:
            # Serialised: two coroutines interleaving writes would splice one frame's bytes
            # into another's, and the peer would read a length prefix that is not one.
            async with write_lock:
                with contextlib.suppress(OSError, ConnectionError):
                    writer.write(frame.encode())
                    await writer.drain()

        try:
            while True:
                frame = await read_frame(reader)
                if frame is None:
                    break
                task: asyncio.Task[None] = asyncio.create_task(handler(frame, send))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except FrameError:
            # A malformed frame ends this connection and nothing else. The client will
            # reconnect; the process stays up, because one bad peer is not a crash.
            pass
        finally:
            for task in tuple(tasks):
                task.cancel()
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    if isinstance(address, tuple):
        return await asyncio.start_server(_connection, address[0], address[1])
    
    start_unix = getattr(asyncio, "start_unix_server", None)
    if start_unix is None:
        raise NotImplementedError("start_unix_server is not available on this platform")
    
    server: asyncio.AbstractServer = await start_unix(_connection, path=address)
    return server
