"""``RemoteBudgetClient``: a ``MemoryBudgetManager`` that is a socket.

The authority lives in the process that calls the allocator (feasibility review B1), so
admission reaches it over a channel. This class is the client half, and it is deliberately
thin: **it contains no decision rules at all.**

That emptiness is the design. Every rule — pool ceilings, the untouchable reserve, the
per-tenant share, the lease limit, the over-run tolerance, expiry, fences — lives in the
engine, beside the memory it governs. A client that duplicated any of them would be
answering a question it cannot answer correctly, which is the advisory-ledger defect
arriving by a new route. The client's only jobs are to serialise the request, honour the
deadline, and translate the reply.

There is no ``free_bytes()`` here either, for the same reason as everywhere else. A caller
that can read free memory and then allocate has begun making the allocator's decision for
it, and in Phase 2 there is a real allocator behind the prohibition.

**An unreachable engine is not a denial.** A ``Denial`` means the authority considered the
request and refused; ``EngineUnavailableError`` means there is no authority. Conflating them
would let admission treat "the engine is gone" as "the pool is full", retry politely, and
keep a desktop waiting on a runtime that cannot answer.
"""

from __future__ import annotations

from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import ComponentId, LeaseId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos
from spark.health import probes
from spark.interfaces.engine import (
    EngineChannel,
    EngineUnavailableError,
    Frame,
    FrameKind,
)
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.memory import (
    Denial,
    DenialReason,
    PoolId,
    Quarantine,
    QuarantineReason,
    Reservation,
    ReservationRequest,
)
from spark.memory.snapshot import MemorySnapshot
from spark.observability.logging import get_logger

COMPONENT: Final = "memory.remote"

DEFAULT_CALL_TIMEOUT: Final = Millis(150)
"""Inside admission's own 200 ms budget, leaving room for the rest of the path."""


class RemoteBudgetClient:
    """A ``MemoryBudgetManager`` backed by the engine process.

    Passes the same contract suite as ``InMemoryBudgetManager``, which is the property
    worth protecting: if the two implementations are behaviourally identical, the process
    boundary is a deployment detail rather than an architectural one.
    """

    def __init__(
        self,
        channel: EngineChannel,
        clock: Clock,
        *,
        call_timeout: Millis = DEFAULT_CALL_TIMEOUT,
        logger: Any | None = None,
    ) -> None:
        self._channel = channel
        self._clock = clock
        self._call_timeout = call_timeout
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._counter = 0
        self._cached_snapshot: MemorySnapshot | None = None

    @property
    def component_id(self) -> ComponentId:
        return ComponentId(COMPONENT)

    async def start(self) -> None:
        """Nothing to start: the channel is opened by the supervisor and injected."""

    async def stop(self, deadline: Deadline) -> None:
        """Nothing to stop, for the same reason. The supervisor owns the socket."""
        del deadline

    async def probe(self, kind: ProbeKind) -> Probe:
        """Health is the supervisor's to report.

        This client holds no state of its own, so a probe here could only restate what
        ``EngineSupervisor`` already says — and two components reporting the same fact is how
        they come to disagree.
        """
        del kind
        return probes.ok(self._clock, probes.READY)

    def snapshot(self) -> MemorySnapshot | None:
        """Last engine ledger view fetched for operators.

        Sync on purpose: ModelManager metrics and status wiring must not await. Returns
        ``None`` until ``refresh_snapshot`` succeeds — never invents figures.
        """
        return self._cached_snapshot

    def clear_snapshot(self) -> None:
        """Drop cached ledger view after engine loss so status does not publish stale bytes."""
        self._cached_snapshot = None

    async def refresh_snapshot(self) -> MemorySnapshot | None:
        """Fetch the engine's ledger snapshot over IPC and update the sync cache.

        An unreachable engine clears the cache so status reports UNAVAILABLE rather than a
        stale number presented as current.
        """
        try:
            reply = await self._channel.call(
                Frame(
                    correlation=self._next("snapshot"),
                    kind=FrameKind.SNAPSHOT,
                    payload={},
                ),
                self._deadline(),
            )
            _raise_on_error(reply, "snapshot")
            self._cached_snapshot = MemorySnapshot.from_wire(reply.payload)
            return self._cached_snapshot
        except EngineUnavailableError:
            self._cached_snapshot = None
            self._log.debug("snapshot_engine_unavailable", component=COMPONENT)
            return None
        except (KeyError, TypeError, ValueError) as exc:
            self._cached_snapshot = None
            self._log.warning(
                "snapshot_decode_failed",
                component=COMPONENT,
                detail=str(exc),
            )
            return None

    def _next(self, kind: str) -> str:
        self._counter += 1
        return f"{kind}-{self._counter}"

    def _deadline(self) -> Deadline:
        """Every call is bounded.

        An unbounded call would make a hung engine indistinguishable from a slow one, and
        the first is much worse than the second: it looks alive.
        """
        return Deadline.after(self._clock, self._call_timeout)

    # -- the authority, proxied ---------------------------------------------------------

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        reply = await self._channel.call(
            Frame(
                correlation=self._next("reserve"),
                kind=FrameKind.RESERVE,
                payload={
                    "tenant": str(req.tenant),
                    "pool": req.pool.value,
                    "requested": int(req.requested),
                    "workload": req.workload.value,
                    "ttl_ms": int(req.ttl),
                },
            ),
            self._deadline(),
        )
        _raise_on_error(reply, "reserve")
        if not bool(reply.payload.get("granted", False)):
            return Err(_denial(reply.payload))
        return Ok(_reservation(reply.payload))

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        reply = await self._channel.call(
            Frame(
                correlation=self._next("commit"),
                kind=FrameKind.COMMIT,
                payload={"lease": str(lease), "actual_bytes": int(actual_bytes)},
            ),
            self._deadline(),
        )
        _raise_on_error(reply, "commit")
        if not bool(reply.payload.get("committed", False)):
            return Err(_quarantine(reply.payload))
        return Ok(None)

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        """Idempotent, and it swallows an unreachable engine.

        Release runs in a ``finally`` on the cleanup path of every request. If the engine
        has gone, the bytes went with it and there is nothing left to release — raising
        here would replace a normal shutdown race with an exception inside a generator's
        teardown, which is how one dead engine becomes a hundred logged tracebacks.
        """
        try:
            await self._channel.call(
                Frame(
                    correlation=self._next("release"),
                    kind=FrameKind.RELEASE,
                    payload={"lease": str(lease), "zeroize": zeroize},
                ),
                self._deadline(),
            )
        except EngineUnavailableError:
            self._log.debug("release_after_engine_lost", component=COMPONENT, lease=str(lease))

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        reply = await self._channel.call(
            Frame(
                correlation=self._next("renew"),
                kind=FrameKind.RENEW,
                payload={"lease": str(lease)},
            ),
            self._deadline(),
        )
        _raise_on_error(reply, "renew")
        if not bool(reply.payload.get("granted", False)):
            return Err(_denial(reply.payload))
        return Ok(_reservation(reply.payload))


def _raise_on_error(reply: Frame, method: str) -> None:
    """An ``ERROR`` frame is a broken engine, not a refusal.

    Raised rather than returned as a ``Denial`` so the two cannot be confused. A denial is
    an answer; this is the absence of one.
    """
    if reply.kind is FrameKind.ERROR:
        raise EngineUnavailableError(f"{method}: {reply.payload.get('detail', 'engine error')}")


def _reservation(payload: dict[str, Any]) -> Reservation:
    return Reservation(
        lease=LeaseId(str(payload["lease"])),
        bytes=Bytes(int(payload["bytes"])),
        fence=int(payload["fence"]),
        expires_at=Deadline(at_ns=Nanos(int(payload["expires_at_ns"]))),
        pool=PoolId(str(payload["pool"])),
    )


def _denial(payload: dict[str, Any]) -> Denial:
    retry = payload.get("retry_after_ms")
    return Denial(
        reason=DenialReason(str(payload["reason"])),
        retry_after_ms=Millis(int(retry)) if retry is not None else None,
        would_need=Bytes(int(payload.get("would_need", 0))),
    )


def _quarantine(payload: dict[str, Any]) -> Quarantine:
    return Quarantine(
        reason=QuarantineReason(str(payload["reason"])),
        declared=Bytes(int(payload.get("declared", 0))),
        actual=Bytes(int(payload.get("actual", 0))),
    )
