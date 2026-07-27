"""Binding the request context to log records, without threading it into every call.

A ``ContextVar`` rather than a thread-local: the runtime is asyncio, and a thread-local
would be shared by every coroutine on the loop, so two concurrent requests would
overwrite each other's identity in the log.

Only ids, enums and numbers are exposed. That is not a policy applied here, it is a
property of ``RequestContext`` — the type has no field that could hold content.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any

from spark.common.context import RequestContext

_CURRENT: ContextVar[RequestContext | None] = ContextVar("spark_request", default=None)


def current_request() -> RequestContext | None:
    return _CURRENT.get()


def bind_request(ctx: RequestContext) -> Token[RequestContext | None]:
    return _CURRENT.set(ctx)


def unbind_request(token: Token[RequestContext | None]) -> None:
    _CURRENT.reset(token)


@contextmanager
def request_scope(ctx: RequestContext) -> Iterator[RequestContext]:
    """Bind for the duration of a block, and restore on the way out.

    Reset by token rather than by setting ``None``: nested scopes exist (a retry inside
    a request), and clearing would lose the outer identity rather than restore it.
    """
    token = bind_request(ctx)
    try:
        yield ctx
    finally:
        unbind_request(token)


def correlation_fields() -> dict[str, Any]:
    """The log fields for the request in scope, or empty when there is none."""
    ctx = _CURRENT.get()
    if ctx is None:
        return {}
    fields: dict[str, Any] = {
        "request_id": ctx.request_id,
        "tenant": ctx.tenant,
        "workload": ctx.workload.value,
    }
    if ctx.session is not None:
        fields["session"] = ctx.session
    if ctx.attempt:
        fields["attempt"] = ctx.attempt
    return fields
