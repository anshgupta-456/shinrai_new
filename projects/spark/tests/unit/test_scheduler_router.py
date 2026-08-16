"""``CapabilityRouter`` — alias to digest to a ready runner, or a refusal that says why.

Untested until now, while being the component every dispatched request passes through. The gap
hid a **fail-open**: when a capability provider was wired but could not answer for a digest, the
router skipped the capability gate entirely and returned the handle. That is reachable —
`plugin_registry.clear()` runs on engine loss while runner handles outlive it — and it fails in
the expensive direction, routing a vision or Japanese request to a model that declared neither.
`test_an_unanswerable_capability_provider_fails_closed` is that regression.
"""

from __future__ import annotations

import pytest

from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, Outcome, is_ok
from spark.common.units import Bytes, Tokens
from spark.interfaces.model_manager import (
    ConflictError,
    NoPreviousVersion,
    RunnerHandle,
    UnknownAlias,
)
from spark.interfaces.runner import (
    DeclaredCapabilities,
    Feature,
    Modality,
    RequiredCapabilities,
)
from spark.interfaces.scheduler import RoutingFailure
from spark.scheduler.router import CapabilityRouter
from tests.fixtures import runners

pytestmark = pytest.mark.asyncio

ALIAS = ModelAlias("genius")
DIGEST = ModelDigest("sha256:" + "a" * 64)


class _Aliases:
    """An alias table that resolves one name, or nothing."""

    def __init__(self, *, resolves: bool = True) -> None:
        self._resolves = resolves

    async def resolve(self, alias: ModelAlias) -> Outcome[ModelDigest, UnknownAlias]:
        if not self._resolves:
            return Err(UnknownAlias(alias=alias))
        return Ok(DIGEST)

    async def flip(
        self, alias: ModelAlias, to: ModelDigest, *, fence: int
    ) -> Outcome[None, ConflictError]:
        raise NotImplementedError

    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, NoPreviousVersion]:
        raise NotImplementedError


def _handle() -> RunnerHandle:
    return RunnerHandle(
        digest=DIGEST,
        runner=runners.honest(DIGEST, Bytes(4096)),
        fence=1,
        max_concurrent_sequences=4,
    )


def _declared(
    *,
    modalities: frozenset[Modality] = frozenset({Modality.TEXT}),
    languages: frozenset[str] = frozenset({"en"}),
) -> DeclaredCapabilities:
    return DeclaredCapabilities(
        modalities=modalities,
        features=frozenset({Feature.STREAMING}),
        languages=languages,
        max_context_tokens=Tokens(8192),
    )


# -- the three ordered checks --------------------------------------------------------------------


async def test_an_unknown_alias_is_refused_as_such() -> None:
    router = CapabilityRouter(_Aliases(resolves=False), lambda _d: _handle())

    outcome = await router.resolve(ALIAS, RequiredCapabilities())

    assert isinstance(outcome, Err)
    assert outcome.error.failure is RoutingFailure.UNKNOWN_ALIAS
    assert outcome.error.alias == ALIAS


async def test_a_resolvable_alias_with_no_resident_runner_is_refused() -> None:
    """Distinct from an unknown alias: the model exists, it is simply not loaded. The
    operator's next move differs, which is why the vocabulary has two members."""
    router = CapabilityRouter(_Aliases(), lambda _d: None)

    outcome = await router.resolve(ALIAS, RequiredCapabilities())

    assert isinstance(outcome, Err)
    assert outcome.error.failure is RoutingFailure.NO_READY_RUNNER


async def test_a_ready_runner_meeting_the_requirements_is_returned() -> None:
    router = CapabilityRouter(_Aliases(), lambda _d: _handle(), lambda _d: _declared())

    outcome = await router.resolve(ALIAS, RequiredCapabilities())

    assert is_ok(outcome)
    assert outcome.value.digest == DIGEST


async def test_a_capability_shortfall_is_refused() -> None:
    """The gate the router exists for, end to end through the real matcher."""
    router = CapabilityRouter(_Aliases(), lambda _d: _handle(), lambda _d: _declared())

    outcome = await router.resolve(
        ALIAS, RequiredCapabilities(modalities=frozenset({Modality.VISION}))
    )

    assert isinstance(outcome, Err)
    assert outcome.error.failure is RoutingFailure.CAPABILITY_UNMET


# -- the fail-open regression ---------------------------------------------------------------------


async def test_an_unanswerable_capability_provider_fails_closed() -> None:
    """**The defect this file was written to pin.**

    A wired provider returning ``None`` means a runner is resident whose manifest this process
    can no longer see — so there is nothing to check the request against. The router used to
    treat that as "no objection" and hand back the handle, which would route a vision request to
    a model that never declared vision.

    Refused as ``NO_READY_RUNNER`` rather than ``CAPABILITY_UNMET``: no capability was found
    wanting, the declaration is missing, and that is a statement about the deployment.
    """
    router = CapabilityRouter(_Aliases(), lambda _d: _handle(), lambda _d: None)

    outcome = await router.resolve(
        ALIAS, RequiredCapabilities(modalities=frozenset({Modality.VISION}))
    )

    assert isinstance(outcome, Err), "a runner with no readable declaration must not be routed to"
    assert outcome.error.failure is RoutingFailure.NO_READY_RUNNER


async def test_an_unanswerable_provider_is_refused_even_for_an_empty_requirement() -> None:
    """Fail-closed does not depend on the request being demanding.

    Checking only when a requirement was stated would make the gate depend on the caller, and a
    request with no stated needs is exactly the one that would slip through.
    """
    router = CapabilityRouter(_Aliases(), lambda _d: _handle(), lambda _d: None)

    assert isinstance(await router.resolve(ALIAS, RequiredCapabilities()), Err)


async def test_no_capability_provider_at_all_skips_the_gate() -> None:
    """The Phase 1 path, and the one case where skipping is correct.

    A deployment that supplies no provider has said it has nothing to match against — the null
    runner has no real capabilities. That is a wiring decision made explicitly, unlike a wired
    provider that cannot answer.
    """
    router = CapabilityRouter(_Aliases(), lambda _d: _handle())

    outcome = await router.resolve(
        ALIAS, RequiredCapabilities(modalities=frozenset({Modality.VISION}))
    )

    assert is_ok(outcome)


# -- ordering ---------------------------------------------------------------------------------


async def test_the_alias_is_checked_before_the_runner_is_looked_up() -> None:
    """Order is observable and worth pinning: an unknown alias must not call `get_runner`,
    which in production reaches into the model manager."""
    calls: list[ModelDigest] = []

    def _get_runner(digest: ModelDigest) -> RunnerHandle | None:
        calls.append(digest)
        return _handle()

    router = CapabilityRouter(_Aliases(resolves=False), _get_runner)

    await router.resolve(ALIAS, RequiredCapabilities())

    assert calls == []
