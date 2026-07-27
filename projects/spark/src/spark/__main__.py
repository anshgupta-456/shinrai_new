"""The runtime entrypoint.

Parses environment configuration, builds the runtime object graph, starts components,
installs signal handlers for graceful teardown, and starts the uvicorn server.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys

import uvicorn

from spark.bootstrap.container import build_runtime
from spark.bootstrap.shutdown import ordered_shutdown
from spark.common.context import Deadline
from spark.common.errors import HostInvariantError, StartupError
from spark.common.units import Millis
from spark.config.loader import load_settings
from spark.observability.logging import configure_logging, get_logger

_log = get_logger("spark.main")


async def main() -> None:
    try:
        settings = load_settings()
    except StartupError as err:
        sys.stderr.write(f"Startup configuration error: {err}\n")
        sys.exit(78)  # EX_CONFIG

    configure_logging(
        level=settings.observability.log_level.value,
        json_output=settings.observability.log_format.is_json,
    )

    _log.info("starting_spark_runtime", env=settings.environment.value)

    try:
        runtime = build_runtime(settings)
    except HostInvariantError as err:
        _log.error("host_invariant_violation", error=str(err))
        sys.exit(1)
    except StartupError as err:
        _log.error("startup_failed", error=str(err))
        sys.exit(78)

    # Start all components
    for comp in runtime.components:
        try:
            await comp.start()
        except HostInvariantError as err:
            _log.error("host_invariant_violation_on_start", error=str(err))
            sys.exit(1)
        except StartupError as err:
            _log.error("component_start_failed", error=str(err))
            sys.exit(78)

    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _on_signal() -> None:
        _log.info("shutdown_signal_received")
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, _on_signal)

    server_config = uvicorn.Config(
        app=runtime.app,
        host=str(settings.server.host),
        port=settings.server.gateway_port,
        log_config=None,
    )
    server = uvicorn.Server(server_config)

    server_task = asyncio.create_task(server.serve())
    wait_task = asyncio.create_task(stop_event.wait())

    _done, _ = await asyncio.wait(
        [server_task, wait_task], return_when=asyncio.FIRST_COMPLETED
    )

    if stop_event.is_set():
        server.should_exit = True
        await server_task

    # Graceful component shutdown
    _log.info("initiating_component_shutdown")
    grace_ms = Millis(settings.server.shutdown_grace_ms)
    shutdown_deadline = Deadline.after(runtime.clock, grace_ms)
    report = await ordered_shutdown(runtime.components, shutdown_deadline, runtime.clock)

    if not report.clean:
        _log.warning("shutdown_completed_with_warnings", clean=False)
    else:
        _log.info("shutdown_completed_cleanly")


if __name__ == "__main__":
    asyncio.run(main())
