from __future__ import annotations

import asyncio
from typing import Any
import uuid

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import LeaseId
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes
from spark.interfaces.memory import (
    Denial,
    DenialReason,
    MemoryBudgetManager,
    Reservation,
    ReservationRequest,
    Quarantine,
)

class CudaBudgetManager:
    """A minimal mock ledger for the engine process on x86.
    
    Since the engine cannot import ``spark.memory``, this implements a simplified
    ledger to satisfy the contract boundary for tests. On a real DGX Spark, this
    would consult NVML and ``torch.cuda``.
    """
    
    def __init__(self, allocatable_bytes: Bytes, clock: Clock) -> None:
        self._allocatable = allocatable_bytes
        self._clock = clock
        self._leases: dict[LeaseId, Reservation] = {}
        self._used_bytes = Bytes(0)
        self._fence_counter = 0

    def adopt_kv_capacity(self, actual: Bytes) -> None:
        """M5: Adopt the exact pre-allocated KV pool ceiling from the engine."""
        # For the mock ledger, we'll just adjust the allocatable bytes directly
        # or do nothing since we're just checking total capacity.
        # In a real DGX Spark implementation, this would enforce the strict KV pool cap.
        self._allocatable = Bytes(int(self._allocatable) + int(actual))

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        # Oversimplified policy for the mock: just check total bytes
        if self._used_bytes + req.requested > self._allocatable:
            return Err(
                Denial(
                    reason=DenialReason.NO_CAPACITY,
                    retry_after_ms=None,
                    would_need=req.requested,
                )
            )
            
        lease_id = LeaseId(uuid.uuid4().hex)
        self._fence_counter += 1
        
        expires_at = Deadline.after(self._clock, req.ttl)
        reservation = Reservation(
            lease=lease_id,
            bytes=req.requested,
            fence=self._fence_counter,
            expires_at=expires_at,
            pool=req.pool,
        )
        self._leases[lease_id] = reservation
        self._used_bytes = Bytes(int(self._used_bytes) + int(req.requested))
        return Ok(reservation)

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        reservation = self._leases.get(lease)
        if reservation is None:
            return Ok(None)
        
        # Adjust usage
        self._used_bytes = Bytes(int(self._used_bytes) - int(reservation.bytes) + int(actual_bytes))
        self._leases[lease] = Reservation(
            lease=lease,
            bytes=actual_bytes,
            fence=reservation.fence,
            expires_at=reservation.expires_at,
            pool=reservation.pool,
        )
        return Ok(None)

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        reservation = self._leases.pop(lease, None)
        if reservation is not None:
            self._used_bytes = Bytes(int(self._used_bytes) - int(reservation.bytes))

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        reservation = self._leases.get(lease)
        if reservation is None:
            return Err(
                Denial(
                    reason=DenialReason.UNKNOWN_LEASE,
                    retry_after_ms=None,
                    would_need=Bytes(0),
                )
            )
            
        # In a real impl, we'd update expires_at. For the mock, just return it.
        return Ok(reservation)
