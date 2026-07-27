"""The composition root — the only module that may import a concrete class.

Every other module receives its collaborators; this one chooses them. It assembles;
it does not decide. Its readability is the one piece of architecture documentation
that cannot drift from the system it describes.
"""

from spark.bootstrap.container import SparkRuntime, build_runtime
from spark.bootstrap.shutdown import ComponentShutdownResult, ShutdownReport, ordered_shutdown
from spark.bootstrap.wiring import assert_wiring

__all__ = [
    "ComponentShutdownResult",
    "ShutdownReport",
    "SparkRuntime",
    "assert_wiring",
    "build_runtime",
    "ordered_shutdown",
]
