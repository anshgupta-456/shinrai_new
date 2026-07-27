"""Correlation must survive concurrency, because the failure mode it prevents — two
requests overwriting each other's identity in the log — only appears under load."""

from __future__ import annotations

import asyncio

from spark.common.clock import FakeClock
from spark.common.context import WorkloadClass
from spark.observability.correlation import (
    bind_request,
    correlation_fields,
    current_request,
    request_scope,
    unbind_request,
)
from spark.observability.redaction import ALLOWED_KEYS
from tests.fixtures.builders import make_context


def test_no_request_in_scope_yields_no_fields() -> None:
    assert current_request() is None
    assert correlation_fields() == {}


def test_fields_are_only_identity_and_intent() -> None:
    ctx = make_context(tenant="tenant-b", workload=WorkloadClass.BULK, session="01SESSION")

    with request_scope(ctx):
        fields = correlation_fields()

    assert fields["request_id"] == ctx.request_id
    assert fields["tenant"] == "tenant-b"
    assert fields["workload"] == "bulk"
    assert fields["session"] == "01SESSION"


def test_every_correlation_field_is_allow_listed() -> None:
    # The two controls are written independently; this asserts they agree, so
    # correlation can never emit a field that redaction silently drops.
    with request_scope(make_context(session="01S", attempt=2)):
        assert set(correlation_fields()) <= ALLOWED_KEYS


def test_absent_optional_fields_are_omitted_rather_than_nulled() -> None:
    with request_scope(make_context(session=None, attempt=0)):
        fields = correlation_fields()

    assert "session" not in fields
    assert "attempt" not in fields


def test_the_scope_restores_the_outer_request_rather_than_clearing_it() -> None:
    outer = make_context(tenant="outer")
    inner = make_context(tenant="inner")

    with request_scope(outer):
        with request_scope(inner):
            assert correlation_fields()["tenant"] == "inner"
        assert correlation_fields()["tenant"] == "outer"

    assert current_request() is None


def test_the_scope_unbinds_even_when_the_body_raises() -> None:
    try:
        with request_scope(make_context()):
            raise RuntimeError("boom")
    except RuntimeError:
        pass

    assert current_request() is None


def test_manual_bind_and_unbind_round_trips() -> None:
    ctx = make_context()
    token = bind_request(ctx)
    assert current_request() is ctx
    unbind_request(token)
    assert current_request() is None


def test_concurrent_tasks_do_not_observe_each_others_identity() -> None:
    clock = FakeClock()
    observed: dict[str, str] = {}

    async def serve(tenant: str) -> None:
        with request_scope(make_context(clock, tenant=tenant)):
            # Yield control mid-request: with a thread-local this is exactly where the
            # other task's identity would leak in.
            await asyncio.sleep(0)
            observed[tenant] = correlation_fields()["tenant"]

    async def main() -> None:
        await asyncio.gather(serve("a"), serve("b"), serve("c"))

    asyncio.run(main())

    assert observed == {"a": "a", "b": "b", "c": "c"}
