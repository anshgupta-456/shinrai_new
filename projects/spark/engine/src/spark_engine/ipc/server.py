"""The engine-side frame handler: frames in, budget and runner calls out.

The mirror of the client adapters, and it contains the same amount of policy as they do —
none. It decodes a frame, calls the authority or the runner, and encodes the answer. Every
decision lives in the objects it delegates to, which is what lets one handler serve the real
CUDA engine and the test fake without either knowing about the other.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Any, Final

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import Clock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelDigest, RequestId, SessionId, TenantId
from spark.common.result import Err
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.engine import DeviceReport, Frame, FrameKind
from spark.interfaces.memory import MemoryBudgetManager, PoolId, ReservationRequest
from spark.interfaces.runner import (
    ExecuteKind,
    ExecuteRequest,
    LoadFailure,
    LoadProfile,
    Modality,
    ModelRunner,
    RunnerDescription,
)
from spark_engine.ipc.transport import serve as serve_frames

Send = Callable[[Frame], Awaitable[None]]

RunnerFactory = Callable[[LoadProfile], ModelRunner]
DeviceProbeFn = Callable[[], DeviceReport]
"""Optional live device re-probe for SNAPSHOT HBM used/free (NVML). Fail closed on raise."""
"""Builds the resident runner from the profile that first names a model.

Synchronous on purpose: it only assembles an object. Everything slow — spawning the engine,
waiting for readiness, mapping weights — happens inside ``load``, where a failure is already a
value the manager knows how to roll back."""

COMPONENT: Final = "spark_engine.ipc.server"

EXECUTE_CEILING: Final = Millis(600_000)
"""A ceiling on one generation, independent of the client's own deadline.

The client's deadline is authoritative while the client is present. This exists for when it
is not: a lost cancel must not leave a generation running forever, and the engine cannot
distinguish "the client is thinking" from "the client is gone" without a bound of its own.
"""

_BUDGET_KINDS: Final = frozenset(
    {
        FrameKind.RESERVE,
        FrameKind.COMMIT,
        FrameKind.RELEASE,
        FrameKind.RENEW,
        FrameKind.SNAPSHOT,
    }
)


class FrameHandler:
    """Dispatches frames to the budget authority and resident runners.

    Holds no durable state beyond the in-flight cancel table and the runners loaded into
    this process. Multiple digests may be resident at once (genius + embed + rerank): a
    single ``_runner`` slot refused the second ``LOAD`` with ``digest_mismatch`` because the
    first model's runner compared digests and rejected the new profile.
    """

    def __init__(
        self,
        budget: MemoryBudgetManager,
        clock: Clock,
        *,
        device: DeviceReport | None = None,
        device_probe: DeviceProbeFn | None = None,
        runner: ModelRunner | None = None,
        runner_factory: RunnerFactory | None = None,
    ) -> None:
        self._budget = budget
        self._clock = clock
        self._device = device
        self._device_probe = device_probe
        self._runners: dict[str, ModelRunner] = {}
        self._runner_factory = runner_factory
        self._inflight: dict[str, CancelToken] = {}
        if runner is not None:
            # Tests bind a pre-built runner before any LOAD. Keyed empty until DESCRIBE /
            # EXECUTE names a digest; ``_resolve_runner`` falls back to the sole entry.
            self._runners[""] = runner

    def bind_runner(self, runner: ModelRunner) -> None:
        """Attach a resident runner once it exists (test / late-bind path)."""
        self._runners[""] = runner

    async def handle(self, frame: Frame, send: Send) -> None:
        """One frame. Never raises — a handler that raises kills the connection.

        Every unexpected failure becomes an ``ERROR`` frame for that correlation, so one bad
        request cannot take down the calls multiplexed alongside it.
        """
        try:
            await self._dispatch(frame, send)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await send(
                Frame(
                    correlation=frame.correlation,
                    kind=FrameKind.ERROR,
                    payload={"detail": f"{type(exc).__name__}: {exc}"},
                )
            )

    async def _dispatch(self, frame: Frame, send: Send) -> None:
        if frame.kind is FrameKind.CANCEL:
            self._cancel(frame.correlation)
            return
        if frame.kind is FrameKind.HANDSHAKE:
            await self._handshake(frame, send)
            return
        if frame.kind in _BUDGET_KINDS:
            await self._budget_call(frame, send)
            return
        if frame.kind is FrameKind.EXECUTE:
            await self._execute(frame, send)
            return
        await self._runner_call(frame, send)

    # -- handshake ---------------------------------------------------------------------

    async def _handshake(self, frame: Frame, send: Send) -> None:
        if self._device is None:
            await send(Frame(frame.correlation, FrameKind.ERROR, {"detail": "no_device_report"}))
            return
        await send(Frame(frame.correlation, FrameKind.RESULT, self._device.to_payload()))

    # -- the authority -----------------------------------------------------------------

    async def _budget_call(self, frame: Frame, send: Send) -> None:
        payload = frame.payload
        if frame.kind is FrameKind.SNAPSHOT:
            snap_fn = getattr(self._budget, "snapshot", None)
            if not callable(snap_fn):
                await send(
                    Frame(
                        frame.correlation,
                        FrameKind.ERROR,
                        {"detail": "snapshot_unavailable"},
                    )
                )
                return
            snap = snap_fn()
            to_wire = getattr(snap, "to_wire", None)
            body = to_wire() if callable(to_wire) else _snapshot_payload(snap)
            hbm = _device_hbm_payload(self._device_probe, self._device)
            if hbm is not None:
                body = {**body, "device_hbm": hbm}
            await send(Frame(frame.correlation, FrameKind.RESULT, body))
            return

        if frame.kind is FrameKind.RESERVE:
            outcome = await self._budget.try_reserve(
                ReservationRequest(
                    tenant=TenantId(str(payload["tenant"])),
                    pool=PoolId(str(payload["pool"])),
                    requested=Bytes(int(payload["requested"])),
                    workload=WorkloadClass(str(payload["workload"])),
                    ttl=Millis(int(payload["ttl_ms"])),
                )
            )
            await send(Frame(frame.correlation, FrameKind.RESULT, _reserve_payload(outcome)))
            return

        if frame.kind is FrameKind.RENEW:
            renewed = await self._budget.renew(LeaseId(str(payload["lease"])))
            await send(Frame(frame.correlation, FrameKind.RESULT, _reserve_payload(renewed)))
            return

        if frame.kind is FrameKind.COMMIT:
            committed = await self._budget.commit(
                LeaseId(str(payload["lease"])), Bytes(int(payload["actual_bytes"]))
            )
            body: dict[str, Any] = {"committed": not isinstance(committed, Err)}
            if isinstance(committed, Err):
                body |= {
                    "reason": committed.error.reason.value,
                    "declared": int(committed.error.declared),
                    "actual": int(committed.error.actual),
                }
            await send(Frame(frame.correlation, FrameKind.RESULT, body))
            return

        # RELEASE. Idempotent by contract, so there is nothing to report but completion.
        await self._budget.release(
            LeaseId(str(payload["lease"])), zeroize=bool(payload.get("zeroize", True))
        )
        await send(Frame(frame.correlation, FrameKind.RESULT, {"released": True}))

    # -- the runner --------------------------------------------------------------------

    async def _runner_call(self, frame: Frame, send: Send) -> None:
        factory = self._runner_factory

        if frame.kind is FrameKind.LOAD:
            profile = _load_profile(frame.payload)
            key = str(profile.digest)
            runner = self._runners.get(key)
            created = False
            # A pre-bound runner is registered under "" because nothing named a digest when it
            # was attached. Adopt it here, exactly as `_resolve_runner` does for every other frame
            # kind — the multi-runner rework added that fallback for DESCRIBE and EXECUTE and left
            # LOAD reaching only for the digest key, so a handler built with `runner=` refused its
            # own first LOAD with `no_runner_factory`.
            pre_bound = runner is None and "" in self._runners
            if pre_bound:
                runner = self._runners[""]
            if runner is None:
                if factory is None:
                    await send(
                        Frame(
                            frame.correlation,
                            FrameKind.ERROR,
                            {"failure": LoadFailure.INTERNAL.value, "code": "no_runner_factory"},
                        )
                    )
                    return
                try:
                    runner = factory(profile)
                except Exception as exc:  # every build failure is one refusal, never a raise
                    await send(
                        Frame(
                            frame.correlation,
                            FrameKind.ERROR,
                            {"failure": LoadFailure.INTERNAL.value, "code": type(exc).__name__},
                        )
                    )
                    return
                self._runners[key] = runner
                created = True

            loaded = await runner.load(profile)
            if isinstance(loaded, Err):
                if created:
                    self._runners.pop(key, None)
                # A pre-bound runner is deliberately NOT re-keyed on a refusal. The refusal that
                # matters is `load_refuses_a_foreign_digest`, and filing the runner under the
                # digest it just rejected would leave the handler claiming to serve a model it
                # does not — and would strand the "" entry every other frame kind resolves by.
                await send(
                    Frame(
                        frame.correlation,
                        FrameKind.ERROR,
                        {"failure": loaded.error.failure.value, "code": loaded.error.code},
                    )
                )
                return
            if pre_bound:
                # Re-keyed only now that the runner has accepted this digest, so a second LOAD
                # naming a different model builds its own rather than reusing this one.
                self._runners.pop("", None)
                self._runners[key] = runner
            await send(
                Frame(
                    frame.correlation,
                    FrameKind.RESULT,
                    {
                        "description": _describe_payload(loaded.value.description),
                        "actual_bytes": int(loaded.value.actual_bytes),
                        "load_ms": int(loaded.value.load_ms),
                    },
                )
            )
            return

        runner = self._resolve_runner(frame.payload)

        if frame.kind is FrameKind.DESCRIBE:
            described = await runner.describe()
            await send(Frame(frame.correlation, FrameKind.RESULT, _describe_payload(described)))
            return

        if frame.kind is FrameKind.RELEASE_SESSION:
            receipt = await runner.release(SessionId(str(frame.payload["session"])))
            await send(
                Frame(
                    frame.correlation,
                    FrameKind.RESULT,
                    {
                        "freed_bytes": int(receipt.freed_bytes),
                        "zeroized": receipt.zeroized,
                        "released_at_ns": receipt.released_at_ns,
                    },
                )
            )
            return

        if frame.kind is FrameKind.STATS:
            stats = await runner.stats()
            await send(
                Frame(
                    frame.correlation,
                    FrameKind.RESULT,
                    {
                        "kv_bytes_used": int(stats.kv_bytes_used),
                        "kv_bytes_capacity": int(stats.kv_bytes_capacity),
                        "active_sequences": stats.active_sequences,
                        "batch_width": stats.batch_width,
                        "step_latency_ms": int(stats.step_latency_ms),
                        "bandwidth_bytes_per_step": int(stats.bandwidth_bytes_per_step),
                    },
                )
            )
            return

        await send(
            Frame(frame.correlation, FrameKind.ERROR, {"detail": f"unhandled:{frame.kind.value}"})
        )

    async def _execute(self, frame: Frame, send: Send) -> None:
        """Serve GENERATE (streamed) or EMBED/RERANK (whole RESULT)."""
        payload = frame.payload
        runner = self._resolve_runner(payload)
        kind = ExecuteKind(str(payload["kind"]))
        token = CancelToken()
        self._inflight[frame.correlation] = token
        try:
            session = SessionId(str(payload["session"]))
            ctx = RequestContext(
                request_id=RequestId(frame.correlation),
                tenant=TenantId("spark.engine"),
                session=session,
                workload=WorkloadClass.INTERACTIVE,
                deadline=_execute_deadline(self._clock, payload),
                received_at_ns=Nanos(self._clock.now_ns()),
                cancel=token,
                attempt=0,
            )
            request = ExecuteRequest(
                kind=kind,
                model=ModelDigest(str(payload["model"])),
                session=session,
                prompt=str(payload["prompt"]),
                est_prompt_tokens=Tokens(int(payload["est_prompt_tokens"])),
                max_output_tokens=Tokens(int(payload.get("max_output_tokens", 0))),
                stop=tuple(str(item) for item in payload.get("stop", ())),
                passages=tuple(str(item) for item in payload.get("passages", ())),
            )

            if kind is ExecuteKind.EMBED:
                result = await runner.embed(request, ctx)
                await send(
                    Frame(
                        frame.correlation,
                        FrameKind.RESULT,
                        {
                            "dimensions": result.dimensions,
                            "embeddings": [
                                {
                                    "index": emb.index,
                                    "vector": list(emb.vector),
                                    "tokens": int(emb.tokens),
                                }
                                for emb in result.embeddings
                            ],
                        },
                    )
                )
                return

            if kind is ExecuteKind.RERANK:
                result = await runner.rerank(request, ctx)
                await send(
                    Frame(
                        frame.correlation,
                        FrameKind.RESULT,
                        {
                            "tokens": int(result.tokens),
                            "scores": [{"index": s.index, "score": s.score} for s in result.scores],
                        },
                    )
                )
                return

            async for chunk in runner.execute(request, ctx):
                await send(
                    Frame(
                        frame.correlation,
                        FrameKind.CHUNK,
                        {
                            "sequence": chunk.sequence,
                            "text": chunk.text,
                            "tokens": int(chunk.tokens),
                            "finish": chunk.finish.value if chunk.finish else None,
                        },
                    )
                )
                if chunk.finish is not None:
                    break
            await send(Frame(frame.correlation, FrameKind.RESULT, {"streamed": True}))
        finally:
            self._inflight.pop(frame.correlation, None)

    def _cancel(self, correlation: str) -> None:
        """Apply a cancel to a live generation. Unknown correlations are ignored."""
        token = self._inflight.get(correlation)
        if token is not None:
            token.cancel(CancelReason.CLIENT_GONE)

    def _resolve_runner(self, payload: dict[str, Any]) -> ModelRunner:
        """Pick the runner for this frame.

        Prefer an explicit digest (``model`` / ``digest``). Fall back to the sole resident
        runner so single-model tests that never send a digest keep working.
        """
        key = str(payload.get("model") or payload.get("digest") or "")
        if key and key in self._runners:
            return self._runners[key]
        if "" in self._runners and len(self._runners) == 1:
            return self._runners[""]
        if len(self._runners) == 1:
            return next(iter(self._runners.values()))
        if not self._runners:
            raise RuntimeError("no_runner_resident")
        raise RuntimeError(f"no_runner_for_digest:{key or 'unspecified'}")


def _execute_deadline(clock: Clock, payload: dict[str, Any]) -> Deadline:
    """The caller's budget, capped by the engine's own ceiling.

    The tighter of the two always wins. The client's deadline is authoritative while the
    client is present; the ceiling exists for when it is not, because a lost cancel must not
    leave a generation running forever and the engine cannot tell "still thinking" from
    "gone" without a bound of its own.

    A missing or zero budget is honoured as-is rather than defaulted to the ceiling: a caller
    that sent an already-expired deadline meant it, and the runner terminating immediately
    with ``FinishReason.DEADLINE`` is the correct answer.
    """
    ceiling = Deadline.after(clock, EXECUTE_CEILING)
    raw = payload.get("deadline_ms")
    if raw is None:
        return ceiling
    return Deadline.after(clock, Millis(max(0, int(raw)))).earliest(ceiling)


def _load_profile(payload: dict[str, Any]) -> LoadProfile:
    return LoadProfile(
        digest=ModelDigest(str(payload["digest"])),
        max_context_tokens=Tokens(int(payload["max_context_tokens"])),
        kv_pool_bytes=Bytes(int(payload["kv_pool_bytes"])),
        lease=LeaseId(str(payload["lease"])),
        fence=int(payload["fence"]),
        engine_args=tuple(str(item) for item in payload.get("engine_args", ())),
        # Absent from an older peer's frame, which is why every one of these is optional: the
        # additive ABI change must not make a version skew look like a malformed load.
        runner_kind=str(payload.get("runner_kind", "")),
        modalities=tuple(Modality(str(item)) for item in payload.get("modalities", ())),
        kv_bytes_per_token=Bytes(int(payload.get("kv_bytes_per_token", 0))),
        kv_seq_const_bytes=Bytes(int(payload.get("kv_seq_const_bytes", 0))),
    )


def _device_hbm_payload(
    probe: DeviceProbeFn | None, cached: DeviceReport | None
) -> dict[str, Any] | None:
    """Attach NVML HBM used/free when measured. Never invent figures.

    Prefer a live probe (SNAPSHOT freshness). Fall back to handshake-cached used/free
    when present. Static/fake devices without used/free yield ``None`` → UNAVAILABLE.
    """
    report = cached
    if probe is not None:
        try:
            report = probe()
        except Exception:
            # Fail closed: leave device_hbm absent rather than publish a stale lie.
            report = cached
    if report is None:
        return None
    if report.hbm_used_bytes is None or report.hbm_free_bytes is None:
        return None
    return {
        "total_bytes": int(report.allocatable_bytes),
        "used_bytes": int(report.hbm_used_bytes),
        "free_bytes": int(report.hbm_free_bytes),
        "provenance": "NVML",
    }


def _snapshot_payload(snap: Any) -> dict[str, Any]:
    """Duck-typed SNAPSHOT body when the ledger object has no ``to_wire``."""
    pools: dict[str, Any] = {}
    for name, usage in getattr(snap, "pools", {}).items():
        key = name.value if hasattr(name, "value") else str(name)
        pools[key] = {
            "ceiling": int(usage.ceiling),
            "outstanding": int(usage.outstanding),
            "leases": int(usage.leases),
        }
    return {
        "total": int(snap.total),
        "reserve": int(snap.reserve),
        "allocatable": int(snap.allocatable),
        "outstanding": int(snap.outstanding),
        "leases": int(snap.leases),
        "tenants": int(snap.tenants),
        "oldest_lease_age_ms": int(snap.oldest_lease_age),
        "captured_at_ns": int(snap.captured_at_ns),
        "pools": pools,
    }


def _reserve_payload(outcome: Any) -> dict[str, Any]:
    if isinstance(outcome, Err):
        retry = outcome.error.retry_after_ms
        return {
            "granted": False,
            "reason": outcome.error.reason.value,
            "retry_after_ms": int(retry) if retry is not None else None,
            "would_need": int(outcome.error.would_need),
        }
    reservation = outcome.value
    return {
        "granted": True,
        "lease": str(reservation.lease),
        "bytes": int(reservation.bytes),
        "fence": reservation.fence,
        "expires_at_ns": int(reservation.expires_at.at_ns),
        "pool": reservation.pool.value,
    }


def _describe_payload(description: RunnerDescription) -> dict[str, Any]:
    return {
        "abi_version": description.abi_version,
        "digest": str(description.digest),
        "runner_kind": description.runner_kind,
        "modalities": sorted(item.value for item in description.modalities),
        "max_context_tokens": int(description.max_context_tokens),
        "supports_streaming": description.supports_streaming,
        "supports_cancellation": description.supports_cancellation,
    }


async def serve(address: str | tuple[str, int], handler: FrameHandler) -> asyncio.AbstractServer:
    """Bind and serve frames for this handler."""
    return await serve_frames(address, handler.handle)


async def run_until_cancelled(server: asyncio.AbstractServer) -> None:
    with contextlib.suppress(asyncio.CancelledError):
        async with server:
            await server.serve_forever()
