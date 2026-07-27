"""Capability-based routing: resolve an alias to a ready runner.

The router checks three things in order: (1) the alias resolves to a digest,
(2) a runner is resident for that digest, (3) the runner's declared capabilities
satisfy the request's requirements. Getting any one wrong is expensive in different
ways — see ``spark.plugins.capabilities`` for that discussion.
"""

from __future__ import annotations

from collections.abc import Callable

from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.interfaces.model_manager import AliasTable, RunnerHandle
from spark.interfaces.runner import DeclaredCapabilities, RequiredCapabilities
from spark.interfaces.scheduler import RoutingError, RoutingFailure
from spark.plugins.capabilities import satisfies


class CapabilityRouter:
    """Implements :class:`Router`.

    Decoupled from ``ModelManager`` via two callbacks: ``get_runner`` to look up a
    ready runner handle, and ``get_capabilities`` to look up the manifest-derived
    capability declaration. The bootstrap wires both.
    """

    def __init__(
        self,
        aliases: AliasTable,
        get_runner: Callable[[ModelDigest], RunnerHandle | None],
        get_capabilities: Callable[[ModelDigest], DeclaredCapabilities | None] | None = None,
    ) -> None:
        self._aliases = aliases
        self._get_runner = get_runner
        self._get_capabilities = get_capabilities

    async def resolve(
        self, alias: ModelAlias, needs: RequiredCapabilities
    ) -> Outcome[RunnerHandle, RoutingError]:
        alias_outcome = await self._aliases.resolve(alias)
        if isinstance(alias_outcome, Err):
            return Err(RoutingError(failure=RoutingFailure.UNKNOWN_ALIAS, alias=alias))

        digest = alias_outcome.value
        handle = self._get_runner(digest)
        if handle is None:
            return Err(RoutingError(failure=RoutingFailure.NO_READY_RUNNER, alias=alias))

        # Capability matching: if a capability provider is wired, check the
        # manifest-derived capabilities. If not (Phase 1), skip — NullRunner
        # has no real capabilities to check.
        if self._get_capabilities is not None:
            declared = self._get_capabilities(digest)
            if declared is not None and not satisfies(needs, declared):
                return Err(RoutingError(failure=RoutingFailure.CAPABILITY_UNMET, alias=alias))

        return Ok(handle)
