"""``alias -> digest``: the indirection that makes a model upgrade a server-side operation.

Clients ask for ``shinrai-genius``. They never name a version, and there is no route on which
they can. That single constraint is what turns a model swap from a coordinated client
migration into one operator command — and it is also what lets a bad version be undone in the
time it takes to write a pointer, instead of the time it takes to redeploy desktops.

Two properties carry the weight, and both are easy to lose:

**The flip is atomic.** A reader either sees the old digest or the new one. There is no
instant at which an alias resolves to nothing, because that instant is a 503 for a model that
is loaded, healthy and ready. Implemented by replacing an immutable binding, so a reader
holding one is unaffected by a writer replacing it.

**The flip is compare-and-swap, not assignment.** Two operators promoting different versions
at once is exactly the moment supervision is thinnest, and last-writer-wins would resolve it
silently in favour of whoever was slower. The fence makes the loser find out.

What this module deliberately does *not* do is decide when a flip is safe. Health, warm-up
and reconciliation belong to :mod:`spark.models.manager`; an alias table that consulted them
would be a second scheduler for model promotion.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Final

from spark.common.errors import ProtocolViolationError
from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import ConflictError, NoPreviousVersion, UnknownAlias
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "models.aliases"

FLIPS: Final = metric_name("plugins", "alias_flips_total")
CONFLICTS: Final = metric_name("plugins", "alias_conflicts_total")
BOUND: Final = metric_name("plugins", "alias_bound")

ABSENT_FENCE: Final = 0
"""The fence a caller presents to create an alias that does not exist yet.

A distinct value rather than an optional argument, so that "create" and "replace" are the
same operation with the same race protection. Two operators both creating the same alias for
different digests is a real race, and an ``if absent`` branch would not catch it."""


@dataclass(frozen=True, slots=True)
class Binding:
    """What an alias points at, as one immutable value.

    A single object rather than parallel dictionaries for digest, fence and history. Parallel
    maps are how a flip becomes observable half-done: a reader between two writes sees a new
    digest with an old fence, and the fence is precisely the thing that is supposed to make
    staleness detectable.
    """

    alias: ModelAlias
    digest: ModelDigest
    fence: int
    previous: ModelDigest | None
    """One step of history, which is all rollback needs and all it is allowed to imply.

    Deeper history would make this a version store; versions live in the registry, which
    knows what exists. This knows only what is current and what to fall back to."""


class InMemoryAliasTable:
    """An ``AliasTable``. Authoritative, in-process, and deliberately not persisted.

    Nothing here survives a restart, which is correct rather than convenient: the compute
    plane holds no durable state, and an alias table read from disk at boot would be a
    decision made by a previous process about which model version should be serving now. On
    restart the manager re-derives bindings from configuration and from what actually loads,
    so the pointer always reflects a model this process proved healthy.
    """

    def __init__(self, metrics: MetricsSink, *, logger: Any | None = None) -> None:
        self._bindings: dict[ModelAlias, Binding] = {}
        self._metrics = metrics
        self._log = logger if logger is not None else get_logger(COMPONENT)
        # Held for every mutation. `resolve` deliberately does not take it: reads must not
        # be able to queue behind a flip, and they do not need to, because a reader either
        # sees the old immutable Binding or the new one.
        self._lock = asyncio.Lock()

    async def resolve(self, alias: ModelAlias) -> Outcome[ModelDigest, UnknownAlias]:
        """The data path. No lock, no await before the read.

        Every inference request passes through here, so it is the one method whose cost
        matters — and a dictionary lookup against an immutable value is as cheap as it gets
        while still being correct.
        """
        binding = self._bindings.get(alias)
        if binding is None:
            return Err(UnknownAlias(alias=alias))
        return Ok(binding.digest)

    async def flip(
        self, alias: ModelAlias, to: ModelDigest, *, fence: int
    ) -> Outcome[None, ConflictError]:
        """Compare-and-swap the pointer. ``fence=0`` creates.

        Re-binding an alias to the digest it already holds succeeds without advancing the
        fence. It is not an error — an idempotent promotion is a normal thing for a
        reconciliation loop to attempt — and advancing the fence would invalidate every
        cached runner handle in the process to record that nothing changed.
        """
        if fence < ABSENT_FENCE:
            raise ProtocolViolationError(f"fence must not be negative, got {fence}")
        async with self._lock:
            current = self._bindings.get(alias)
            observed = current.fence if current is not None else ABSENT_FENCE
            if observed != fence:
                self._metrics.counter(CONFLICTS, {"alias": alias}).inc()
                self._log.warning(
                    "alias_flip_conflict",
                    component=COMPONENT,
                    alias=alias,
                    presented_fence=fence,
                    current_fence=observed,
                )
                return Err(ConflictError(expected_fence=fence, actual_fence=observed))

            if current is not None and current.digest == to:
                return Ok(None)

            self._bindings[alias] = Binding(
                alias=alias,
                digest=to,
                fence=observed + 1,
                previous=current.digest if current is not None else None,
            )
            self._metrics.counter(FLIPS, {"alias": alias, "outcome": "flipped"}).inc()
            self._metrics.gauge(BOUND, {"alias": alias}).set(1)
            self._log.info(
                "alias_flipped",
                component=COMPONENT,
                alias=alias,
                fence=observed + 1,
                # Digests, not names: a digest is a content address, and it is the only
                # identifier that means the same thing in a log as it does on the mount.
                to_digest=to,
                from_digest=current.digest if current is not None else None,
            )
            return Ok(None)

    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, NoPreviousVersion]:
        """One step back, and then no further.

        Rollback consumes the history it uses. A second rollback fails rather than returning
        to the version just abandoned, because the alternative is a toggle: an operator who
        rolls back twice under pressure would land back on the release they were escaping,
        and the command that undid the problem would be the command that restored it.
        Going forward again is still possible — it just has to be a deliberate flip, named
        explicitly, rather than a repeat of the same keystroke.
        """
        async with self._lock:
            current = self._bindings.get(alias)
            if current is None or current.previous is None:
                self._log.warning("alias_rollback_unavailable", component=COMPONENT, alias=alias)
                return Err(NoPreviousVersion(alias=alias))

            restored = current.previous
            self._bindings[alias] = Binding(
                alias=alias,
                digest=restored,
                fence=current.fence + 1,
                previous=None,
            )
            self._metrics.counter(FLIPS, {"alias": alias, "outcome": "rolled_back"}).inc()
            self._log.warning(
                "alias_rolled_back",
                component=COMPONENT,
                alias=alias,
                fence=current.fence + 1,
                to_digest=restored,
                from_digest=current.digest,
            )
            return Ok(restored)

    async def unbind(self, alias: ModelAlias) -> Outcome[ModelDigest, UnknownAlias]:
        """Remove the pointer entirely, for a model being permanently withdrawn.

        Not on the ``AliasTable`` Protocol: retirement is an administrative act, and putting
        it on the interface every router depends on would make "there is no model for this
        name" a state the data path has to be able to cause.
        """
        async with self._lock:
            current = self._bindings.pop(alias, None)
            if current is None:
                return Err(UnknownAlias(alias=alias))
            self._metrics.gauge(BOUND, {"alias": alias}).set(0)
            self._log.info(
                "alias_unbound", component=COMPONENT, alias=alias, was_digest=current.digest
            )
            return Ok(current.digest)

    def fence(self, alias: ModelAlias) -> int:
        """The fence to present to the next ``flip``. ``0`` if the alias is unbound.

        Synchronous and lock-free, so an admin route can read it without competing with the
        data path. It is a hint by nature: between reading it and flipping, another operator
        may have moved it — which is the whole reason ``flip`` re-checks under the lock
        rather than trusting what the caller was told.
        """
        binding = self._bindings.get(alias)
        return binding.fence if binding is not None else ABSENT_FENCE

    def binding(self, alias: ModelAlias) -> Binding | None:
        """The full binding, for admin surfaces and tests."""
        return self._bindings.get(alias)

    def aliases(self) -> tuple[ModelAlias, ...]:
        return tuple(sorted(self._bindings))

    def digests(self) -> frozenset[ModelDigest]:
        """Every digest currently reachable by name.

        Residency uses this to answer the question that decides eviction: is anything still
        pointing at this model? A digest no alias resolves to can be unloaded without any
        client noticing; one that is still bound cannot, however idle it looks.
        """
        return frozenset(binding.digest for binding in self._bindings.values())

    def __len__(self) -> int:
        return len(self._bindings)
