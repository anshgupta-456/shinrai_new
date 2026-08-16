"""SIL ingress rate limiting (design §24).

Spark admission protects the GPU; it does not protect SIL itself. A single
tenant can otherwise open unbounded concurrent runs, each of which pins a
thread, a RunStore transaction and a Spark slot.

Token bucket per (tenant, product) plus a global bucket, both in-process — SIL
is a single local sidecar (OAD-P5-1 Ruled B), so shared state is not required.
Fail-closed on limit; disabled by default so operators opt in deliberately.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

from sil.errors import ValidationError


def _env_float(name: str, default: float) -> float:
    raw = (os.environ.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def rate_limit_enabled() -> bool:
    raw = (os.environ.get("SIL_RATE_LIMIT", "") or "").strip().lower()
    return raw not in {"", "0", "false", "no", "off"}


@dataclass
class _Bucket:
    capacity: float
    refill_per_s: float
    tokens: float
    updated_at: float

    def take(self, now: float) -> bool:
        elapsed = max(0.0, now - self.updated_at)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_s)
        self.updated_at = now
        if self.tokens < 1.0:
            return False
        self.tokens -= 1.0
        return True


@dataclass
class RateLimiter:
    """Token-bucket limiter keyed by namespace, with a global ceiling."""

    per_ns_rps: float = 5.0
    per_ns_burst: float = 10.0
    global_rps: float = 20.0
    global_burst: float = 40.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _buckets: dict[str, _Bucket] = field(default_factory=dict, repr=False)
    _global: _Bucket | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> RateLimiter:
        return cls(
            per_ns_rps=_env_float("SIL_RATE_LIMIT_RPS", 5.0),
            per_ns_burst=_env_float("SIL_RATE_LIMIT_BURST", 10.0),
            global_rps=_env_float("SIL_RATE_LIMIT_GLOBAL_RPS", 20.0),
            global_burst=_env_float("SIL_RATE_LIMIT_GLOBAL_BURST", 40.0),
        )

    def allow(self, tenant_id: str, product: str, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        key = f"{tenant_id}|{product}"
        with self._lock:
            if self._global is None:
                self._global = _Bucket(
                    capacity=self.global_burst,
                    refill_per_s=self.global_rps,
                    tokens=self.global_burst,
                    updated_at=moment,
                )
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(
                    capacity=self.per_ns_burst,
                    refill_per_s=self.per_ns_rps,
                    tokens=self.per_ns_burst,
                    updated_at=moment,
                )
                self._buckets[key] = bucket
            # Charge the namespace first so one tenant cannot drain the global
            # bucket on requests it was never entitled to make.
            if not bucket.take(moment):
                return False
            return self._global.take(moment)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._global = None


_LIMITER = RateLimiter.from_env()
_LIMITER_LOCK = threading.Lock()


def get_rate_limiter() -> RateLimiter:
    return _LIMITER


def reset_rate_limiter_for_tests() -> None:
    global _LIMITER
    with _LIMITER_LOCK:
        _LIMITER = RateLimiter.from_env()


def enforce_ingress_rate_limit(tenant_id: str, product: str) -> None:
    """Raise when the caller is over budget. No-op unless SIL_RATE_LIMIT is set."""
    if not rate_limit_enabled():
        return
    if not get_rate_limiter().allow(tenant_id, product):
        raise ValidationError(
            "sil.ingress.rate_limited",
            "rate limit exceeded for this tenant/product",
            field="session",
        )


__all__ = [
    "RateLimiter",
    "enforce_ingress_rate_limit",
    "get_rate_limiter",
    "rate_limit_enabled",
    "reset_rate_limiter_for_tests",
]
