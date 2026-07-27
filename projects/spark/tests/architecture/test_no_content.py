"""The privacy invariant: no type threaded through the runtime can hold user content.

``RequestContext`` is bound into the logging context for the lifetime of a request, so
anything it *can* hold, a log record can hold — and a log record outlives the request
that produced it. Rather than auditing every log call forever, the field types are
constrained so that content is structurally impossible.

The second test here checks the checker. An allow-list that has never rejected
anything is indistinguishable from one that accepts everything.
"""

from __future__ import annotations

import dataclasses
import types
import typing

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import RequestId, SessionId, TenantId
from spark.common.units import Nanos

# Ids, enums and numbers only. `str` is deliberately absent: every id is a NewType,
# so a bare `str` field can only be free text.
CONTENT_FREE_TYPES: frozenset[object] = frozenset(
    {RequestId, TenantId, SessionId, WorkloadClass, Deadline, CancelToken, Nanos, int}
)


def _flatten(annotation: object) -> list[object]:
    """Expand `X | None` and `Optional[X]` into their members."""
    if typing.get_origin(annotation) in (types.UnionType, typing.Union):
        return [part for arg in typing.get_args(annotation) for part in _flatten(arg)]
    return [annotation]


def content_capable_fields(cls: type) -> dict[str, object]:
    """Every field whose type is not on the content-free allow-list."""
    hints = typing.get_type_hints(cls)
    offenders: dict[str, object] = {}
    for field in dataclasses.fields(cls):
        for part in _flatten(hints[field.name]):
            if part is type(None):
                continue
            if part not in CONTENT_FREE_TYPES:
                offenders[field.name] = part
    return offenders


def test_request_context_cannot_hold_content() -> None:
    assert content_capable_fields(RequestContext) == {}


def test_the_check_rejects_a_content_field() -> None:
    @dataclasses.dataclass(frozen=True, slots=True)
    class Tempting:
        request_id: RequestId
        prompt: str
        page_text: str | None

    offenders = content_capable_fields(Tempting)
    assert set(offenders) == {"prompt", "page_text"}
