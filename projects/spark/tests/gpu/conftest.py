import pytest
from spark_engine.runner import EngineRunner
from spark.common.clock import SystemClock
from spark_engine.memory import CudaBudgetManager
from spark.common.units import Bytes

@pytest.fixture
def runner():
    """Provides a ModelRunner instance for GPU streaming tests."""
    clock = SystemClock()
    budget = CudaBudgetManager(
        allocatable_bytes=Bytes(100_000_000_000),
        clock=clock
    )
    return EngineRunner(clock=clock, budget=budget)
