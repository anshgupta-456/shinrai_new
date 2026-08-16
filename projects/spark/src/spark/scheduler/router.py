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

        # Capability matching: if a capability provider is wired, check the manifest-derived
        # capabilities. If none is wired at all (Phase 1), skip — `NullRunner` has no real
        # capabilities to check, and that deployment made the choice explicitly by not supplying
        # a provider.
        if self._get_capabilities is not None:
            declared = self._get_capabilities(digest)
            if declared is None:
                # **Fail closed.** A wired provider that cannot answer is not the same as no
                # provider: it means a runner is resident whose manifest this process can no
                # longer see, so there is nothing to check the request against. The earlier
                # `declared is not None and ...` skipped the gate entirely in that case, which
                # is reachable — `plugin_registry.clear()` runs on engine loss while runner
                # handles outlive it — and it fails in the expensive direction: a vision or
                # Japanese request routed to a model that never declared either.
                #
                # Reported as NO_READY_RUNNER rather than CAPABILITY_UNMET because no capability
                # was found wanting; the model's declaration is missing, which is a statement
                # about the deployment and not about the request.
                return Err(RoutingError(failure=RoutingFailure.NO_READY_RUNNER, alias=alias))
            if not satisfies(needs, declared):
                return Err(RoutingError(failure=RoutingFailure.CAPABILITY_UNMET, alias=alias))

        return Ok(handle)
