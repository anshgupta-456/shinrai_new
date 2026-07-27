"""Structured logging configuration.

Takes primitives rather than a ``Settings`` object, because ``config`` is injected at
the composition root and not importable from here — a rule enforced by import-linter.

Both structlog records and foreign records go through the same processor chain,
including redaction. Uvicorn, asyncio and any library that logs will therefore produce
the same shape, and — more importantly — will be subject to the same allow-list. A
redaction control that covers only our own log calls is a control that the first
third-party dependency defeats.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Final

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from spark.observability.correlation import correlation_fields
from spark.observability.redaction import exception_summary, redact

_LEVELS: Final = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def inject_correlation(logger: WrappedLogger, method_name: str, event_dict: EventDict) -> EventDict:
    """Add the in-scope request's identity, without the caller having to pass it."""
    del logger, method_name
    for key, value in correlation_fields().items():
        event_dict.setdefault(key, value)
    return event_dict


def use_template_for_foreign_events(
    logger: WrappedLogger, method_name: str, event_dict: EventDict
) -> EventDict:
    """For a library's record, keep the format string and drop the interpolated values.

    ``httpx`` logs the URL it fetched; ``uvicorn`` logs the path it served. Those are
    arguments to a fixed template, and the template is the part that carries the
    diagnostic value. Redaction cannot help here — the leak would arrive inside
    ``event``, which must survive — so the substitution happens before it.

    Residual risk, stated rather than hidden: a library that formats its own message
    (an f-string) presents no template to recover, and its text is truncated but
    otherwise preserved. That is why third-party log levels are configured
    conservatively in production.
    """
    del logger, method_name
    record = event_dict.get("_record")
    if record is None or event_dict.get("_from_structlog", False):
        return event_dict
    template = getattr(record, "msg", None)
    if isinstance(template, str):
        event_dict["event"] = template
    return event_dict


def configure_logging(*, level: str, json_output: bool) -> None:
    """Idempotent. Safe to call again in a test that needs a different format."""
    numeric = _LEVELS.get(level.lower())
    if numeric is None:
        raise ValueError(f"unknown log level {level!r}; expected one of {sorted(_LEVELS)}")

    shared: list[Processor] = [
        inject_correlation,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        exception_summary,
        redact,
    ]

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        cache_logger_on_first_use=True,
    )

    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        # Applied to records from libraries that know nothing about structlog. Same
        # chain, so the same redaction applies — preceded by the template substitution,
        # which has to run before redaction rather than inside it.
        foreign_pre_chain=[use_template_for_foreign_events, *shared],
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(numeric)


def get_logger(component: str) -> Any:
    """A logger bound to its component, which is an allow-listed log field."""
    return structlog.get_logger().bind(component=component)
