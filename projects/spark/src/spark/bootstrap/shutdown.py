"""Ordered component teardown.

Shuts down components in reverse construction order, each bounded by the remaining
overall deadline. A component failing or timing out does not prevent teardown of
subsequent components — clean shutdown is an optimization, never a blocking requirement.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import ComponentId
from spark.interfaces.lifecycle import Component
from spark.observability.logging import get_logger

_log = get_logger("bootstrap.shutdown")


@dataclass(frozen=True, slots=True)
class ComponentShutdownResult:
    component_id: ComponentId
    clean: bool
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ShutdownReport:
    clean: bool
    results: tuple[ComponentShutdownResult, ...]


async def ordered_shutdown(
    components: Sequence[Component],
    deadline: Deadline,
    clock: Clock,
) -> ShutdownReport:
    """Shut down components in reverse order.

    Never aborts teardown on error: every component gets its shutdown attempt.
    """
    results: list[ComponentShutdownResult] = []

    for comp in reversed(components):
        rem_ms = deadline.remaining(clock)
        sub_deadline = Deadline.after(clock, rem_ms)
        comp_id = comp.component_id

        try:
            # Enforce max timeout per component as remaining budget
            timeout_sec = max(0.0, float(int(rem_ms)) / 1000.0)
            await asyncio.wait_for(comp.stop(sub_deadline), timeout=timeout_sec)
            results.append(ComponentShutdownResult(component_id=comp_id, clean=True))
            _log.info("component_stopped", component_id=str(comp_id))
        except TimeoutError:
            err_msg = "shutdown_timeout"
            _log.error("component_shutdown_timeout", component_id=str(comp_id))
            results.append(
                ComponentShutdownResult(component_id=comp_id, clean=False, error=err_msg)
            )
        except Exception as exc:
            err_msg = str(exc)
            _log.error("component_shutdown_failed", component_id=str(comp_id), error=err_msg)
            results.append(
                ComponentShutdownResult(component_id=comp_id, clean=False, error=err_msg)
            )

    all_clean = all(r.clean for r in results)
    return ShutdownReport(clean=all_clean, results=tuple(results))
