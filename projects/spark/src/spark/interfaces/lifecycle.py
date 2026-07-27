"""Component lifecycle.

Two methods, and the shape of the second one is the design decision: ``stop`` takes a
deadline, so an unbounded shutdown is not expressible. A teardown that can block
forever is how a container becomes un-restartable, and a restart that cannot happen is
how a compute node stays broken.
"""

from __future__ import annotations

from typing import Protocol

from spark.common.context import Deadline
from spark.common.ids import ComponentId


class Component(Protocol):
    """Anything with a start/stop lifecycle that ``bootstrap`` owns."""

    @property
    def component_id(self) -> ComponentId:
        """Stable across restarts. Used as the health-registry key and log field."""

    async def start(self) -> None:
        """Idempotent. Raises StartupError to abort boot — fail closed.

        Aborting the boot is the correct response to a component that cannot
        initialise: a process that listens while unable to serve safely is worse than
        one that never listened.
        """

    async def stop(self, deadline: Deadline) -> None:
        """MUST return by ``deadline``. Unbounded shutdown is not expressible.

        Every stage of teardown must be individually survivable if skipped: clean
        shutdown is an optimisation, never a correctness requirement.
        """
