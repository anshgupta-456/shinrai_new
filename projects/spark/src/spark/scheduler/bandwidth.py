"""The bandwidth ledger — a consumer for a field that has had none.

## The finding this closes

Arch Rev **C5/O3** observed that ``RunnerStats`` could not feed the bandwidth ledger GPU OS
§3.4 specifies, and gave an instruction with a deadline attached:

> *"The ledger itself can defer to P3, but **the field should be added now**: `NullRunner` is
> the only implementation today, and adding a field to the ABI once real runners exist is an
> `ABI_VERSION` bump."*

The field was added on that advice and has been present, documented and asserted non-zero by
conformance ever since — **read by nothing**. That is precisely the *"declared control with no
consumer"* pattern Arch Rev §15 named as the most valuable observation in the whole review, and
it names the way such controls fail: *"silently, correctly-per-request, and only under load."*

## Why bandwidth and not tokens

GPU OS §1.4 measured what an MoE model does as batch width grows: roughly **2.2 GB/step at
batch 1** rising to about **15 GB/step** once the expert union closes at batch ~32. Seven times
the memory traffic for thirty-two times the work is a throughput win and a per-stream latency
loss, and a scheduler counting requests or tokens cannot see either — both look like "more
work admitted".

The ledger is what lets dispatch see the difference.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from spark.common.units import Bytes

COMPONENT: Final = "scheduler.bandwidth"


@dataclass(frozen=True, slots=True)
class BandwidthSample:
    """One runner's reported traffic for one decode step."""

    bytes_per_step: Bytes
    batch_width: int


class BandwidthLedger:
    """Tracks memory traffic per decode step, per model.

    Deliberately a *ledger* and not an estimator: it records what runners reported rather than
    predicting what they will report. GPU OS §3.4 asks the GRM to keep two ledgers, and the
    property that makes a ledger useful is the one an estimate cannot have — it describes
    something that happened.

    Kept in the control plane rather than the engine because dispatch is what consults it, and
    a ledger on the far side of an IPC boundary from its only reader would be a round trip on
    every tick.
    """

    __slots__ = ("_latest",)

    def __init__(self) -> None:
        self._latest: dict[str, BandwidthSample] = {}

    def record(self, model: str, sample: BandwidthSample) -> None:
        """Record the most recent sample for a model.

        Latest rather than an average, on purpose. A mean over a window smooths exactly the
        signal this exists to catch: the step where batch width crossed the knee and traffic
        jumped. An operator investigating a latency spike needs the value at the spike.
        """
        self._latest[model] = sample

    def latest(self, model: str) -> BandwidthSample | None:
        """The last sample, or ``None`` if this model has never reported one.

        ``None`` rather than a zero sample, because "no data" and "no traffic" are different
        facts and a scheduler that conflated them would treat an unmeasured model as free.
        """
        return self._latest.get(model)

    def forget(self, model: str) -> None:
        """Drop a model's history. Called when it stops being resident.

        Without this, a model evicted at high batch width would leave its last sample behind to
        be read after a reload that has not yet reported anything — the one case where stale
        data is worse than none.
        """
        self._latest.pop(model, None)
