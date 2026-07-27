"""The processor that makes "content-free logs" a property rather than a promise.

An allow-list, not a deny-list. A deny-list of known-sensitive keys fails the first
time someone logs ``answer=`` or ``page=`` or ``filename=``, and it fails silently —
the log looks fine and the leak is discovered by an auditor, if at all. An allow-list
fails the other way: a new field is dropped and its name recorded, so the omission is
visible in the log itself and the fix is to widen the list deliberately.

Exceptions are handled separately and for a specific reason: a traceback's text is our
own source, which is safe, but an exception *message* from a third-party library can
contain whatever was being parsed at the time. So the message survives only for
:class:`SparkError`, whose taxonomy forbids content by rule.
"""

from __future__ import annotations

import sys
import traceback
from collections.abc import Mapping, MutableMapping
from typing import Any, Final

from spark.common.errors import SparkError

MAX_VALUE_CHARS: Final = 200
MAX_FRAMES: Final = 8
_EXC_INFO_TRIPLE: Final = 3

ALLOWED_KEYS: Final = frozenset(
    {
        # Renderer scaffolding. Dropping these would break the output itself.
        "event",
        "level",
        "timestamp",
        "logger",
        "_record",
        "_from_structlog",
        # Correlation. Every member is an id, an enum, or a number.
        "request_id",
        "tenant",
        "session",
        "workload",
        "attempt",
        # Who is speaking.
        "component",
        "phase",
        # Machine-readable outcomes. The vocabulary the decision log is built from.
        "code",
        "reason",
        "outcome",
        "status",
        "state",
        "failure",
        "kind",
        "enabled",
        # Quantities.
        "bytes",
        "tokens",
        "count",
        "cost",
        "depth",
        "inflight",
        "position",
        "duration_ms",
        "elapsed_ms",
        "predicted_start_ms",
        "retry_after_ms",
        "ttl_ms",
        "deadline_ms",
        # Resource identity. A digest and a lease are ids, not content.
        "model_alias",
        "model_digest",
        "lease",
        "fence",
        "pool",
        "queue",
        "path",
        # Produced by the exception processor below, never by a caller.
        "error_type",
        "error_code",
        "error_frames",
        # The audit trail of this processor's own work.
        "redacted",
    }
)

_SCALARS: Final = (str, int, float, bool)


def exception_summary(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Replace ``exc_info`` with a type, a code, and frame locations.

    Deliberately not structlog's ``format_exc_info``: that renders the message into the
    output, and for a non-Spark exception the message is untrusted text.
    """
    del logger, method_name
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict

    exc = _as_exception(exc_info)
    if exc is None:
        return event_dict

    event_dict["error_type"] = type(exc).__name__
    if isinstance(exc, SparkError):
        event_dict["error_code"] = exc.code
    frames = traceback.extract_tb(exc.__traceback__)[-MAX_FRAMES:]
    event_dict["error_frames"] = [f"{f.filename}:{f.lineno}:{f.name}" for f in frames]
    return event_dict


def redact(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Drop non-allow-listed keys, and reduce surviving values to safe scalars."""
    del logger, method_name
    kept: dict[str, Any] = {}
    dropped: list[str] = []

    for key, value in event_dict.items():
        if key not in ALLOWED_KEYS:
            dropped.append(key)
            continue
        kept[key] = _sanitise(value)

    if dropped:
        # Names only. A value is exactly what must not reach the log.
        kept["redacted"] = sorted(dropped)
    return kept


def _sanitise(value: Any) -> Any:
    if value is None or isinstance(value, _SCALARS):
        return _truncate(value)
    if isinstance(value, (list, tuple)):
        return [_sanitise(item) for item in value]
    if isinstance(value, Mapping):
        return {str(k): _sanitise(v) for k, v in value.items() if k in ALLOWED_KEYS}
    # An object of unknown shape has an unknown __repr__, and a repr is the classic
    # accidental content leak. Report the shape, not the contents.
    return f"<{type(value).__name__}>"


def _truncate(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_VALUE_CHARS:
        return f"{value[:MAX_VALUE_CHARS]}...[{len(value)} chars]"
    return value


def _as_exception(exc_info: object) -> BaseException | None:
    """Accept every shape the ecosystem produces.

    ``log.exception()`` passes ``True``, stdlib handlers pass the ``sys.exc_info()``
    triple, and our own call sites pass the exception. Missing any one of them loses
    the error silently, which is the worst possible failure for an error path.
    """
    if exc_info is True:
        return sys.exc_info()[1]
    if isinstance(exc_info, BaseException):
        return exc_info
    if isinstance(exc_info, tuple) and len(exc_info) == _EXC_INFO_TRIPLE:
        candidate = exc_info[1]
        return candidate if isinstance(candidate, BaseException) else None
    return None
