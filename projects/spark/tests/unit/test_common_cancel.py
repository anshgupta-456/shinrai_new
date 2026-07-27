"""Cancellation: idempotence, first-reason-wins, and downward-only propagation."""

from __future__ import annotations

import asyncio

import pytest

from spark.common.cancel import CancelReason, CancelToken, cancelled_token
from spark.common.errors import RequestCancelledError


def test_a_fresh_token_is_not_cancelled() -> None:
    token = CancelToken()
    assert not token.cancelled
    assert token.reason is None
    token.raise_if_cancelled()


def test_the_first_reason_wins() -> None:
    """Shutdown must not overwrite the reason that actually explains the outcome."""
    token = CancelToken()
    token.cancel(CancelReason.CLIENT_GONE)
    token.cancel(CancelReason.SHUTDOWN)
    assert token.reason is CancelReason.CLIENT_GONE


def test_raise_if_cancelled_reports_the_reason() -> None:
    token = cancelled_token(CancelReason.DEADLINE_EXCEEDED)
    with pytest.raises(RequestCancelledError, match="deadline_exceeded"):
        token.raise_if_cancelled()


def test_cancelling_a_parent_cancels_its_children() -> None:
    parent = CancelToken()
    child, grandchild = parent.child(), parent.child().child()

    parent.cancel(CancelReason.CLIENT_GONE)

    assert child.reason is CancelReason.CLIENT_GONE
    assert grandchild.reason is CancelReason.CLIENT_GONE


def test_cancelling_a_child_leaves_the_parent_running() -> None:
    parent = CancelToken()
    child = parent.child()

    child.cancel(CancelReason.UPSTREAM_FAILURE)

    assert child.cancelled
    assert not parent.cancelled


def test_a_child_of_an_already_cancelled_token_is_born_cancelled() -> None:
    """Otherwise a fan-out started during teardown would run unsupervised."""
    parent = cancelled_token(CancelReason.SHUTDOWN)
    assert parent.child().reason is CancelReason.SHUTDOWN


async def test_wait_returns_immediately_when_already_cancelled() -> None:
    token = cancelled_token(CancelReason.ADMIN)
    assert await asyncio.wait_for(token.wait(), timeout=1) is CancelReason.ADMIN


async def test_wait_wakes_on_cancellation() -> None:
    token = CancelToken()
    waiter = asyncio.create_task(token.wait())
    await asyncio.sleep(0)
    assert not waiter.done()

    token.cancel(CancelReason.CLIENT_GONE)
    assert await asyncio.wait_for(waiter, timeout=1) is CancelReason.CLIENT_GONE


async def test_multiple_waiters_all_wake() -> None:
    token = CancelToken()
    waiters = [asyncio.create_task(token.wait()) for _ in range(5)]
    await asyncio.sleep(0)

    token.cancel(CancelReason.SHUTDOWN)
    results = await asyncio.wait_for(asyncio.gather(*waiters), timeout=1)
    assert results == [CancelReason.SHUTDOWN] * 5
