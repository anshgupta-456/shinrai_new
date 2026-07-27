"""Cooperative cancellation with linked scopes.

Cancellation is load-bearing rather than cosmetic here: a request whose caller has
gone must release its KV reservation immediately, because that memory is the scarcest
resource in the system and the TTL sweeper is a backstop, not the mechanism.

A token can produce children. Cancelling a parent cancels every descendant, which is
how one disconnect unwinds an entire in-flight fan-out. Cancelling a child never
affects its parent.
"""

from __future__ import annotations

import asyncio
from enum import StrEnum

from spark.common.errors import ProtocolViolationError, RequestCancelledError


class CancelReason(StrEnum):
    CLIENT_GONE = "client_gone"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    SHUTDOWN = "shutdown"
    ADMIN = "admin"
    UPSTREAM_FAILURE = "upstream_failure"


class CancelToken:
    """Observable, idempotent cancellation.

    The ``asyncio.Event`` is created lazily: tokens are constructed while building
    request context, which is not always inside the running loop that will await them.
    """

    __slots__ = ("_children", "_event", "_reason")

    def __init__(self) -> None:
        self._reason: CancelReason | None = None
        self._event: asyncio.Event | None = None
        self._children: list[CancelToken] = []

    @property
    def cancelled(self) -> bool:
        return self._reason is not None

    @property
    def reason(self) -> CancelReason | None:
        return self._reason

    def cancel(self, reason: CancelReason) -> None:
        """Idempotent: the first reason wins, so the original cause survives.

        A later ``SHUTDOWN`` must not overwrite the ``CLIENT_GONE`` that actually
        explains the request's fate in the decision log.
        """
        if self._reason is not None:
            return
        self._reason = reason
        if self._event is not None:
            self._event.set()
        for child in self._children:
            child.cancel(reason)

    def raise_if_cancelled(self) -> None:
        if self._reason is not None:
            raise RequestCancelledError(f"cancelled: {self._reason.value}")

    async def wait(self) -> CancelReason:
        """Block until cancelled, then report why."""
        reason = self._reason
        if reason is not None:
            return reason
        if self._event is None:
            self._event = asyncio.Event()
        await self._event.wait()
        reason = self._reason
        if reason is None:
            # cancel() assigns the reason before signalling the event, so reaching
            # here means the event was set by something other than cancel().
            raise ProtocolViolationError("cancellation signalled without a reason")
        return reason

    def child(self) -> CancelToken:
        """A token cancelled by this one, but which cannot cancel this one."""
        token = CancelToken()
        if self._reason is not None:
            token.cancel(self._reason)
        else:
            self._children.append(token)
        return token


def cancelled_token(reason: CancelReason) -> CancelToken:
    """An already-cancelled token. Convenience for tests and for fail-fast paths."""
    token = CancelToken()
    token.cancel(reason)
    return token
