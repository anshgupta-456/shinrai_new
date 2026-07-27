"""The decision sink.

A Protocol rather than a direct dependency on ``observability`` for one practical
reason: the admission controller is the most test-heavy component in the runtime, and
its tests should not need logging configured to assert on a decision. A fake sink that
collects records makes "was the reason NO_CAPACITY" a direct assertion.
"""

from __future__ import annotations

from typing import Protocol

from spark.interfaces.scheduler import AdmissionDecision, ScheduledRequest


class DecisionSink(Protocol):
    """Records why admission chose what it chose.

    Not optional. A decision without a record cannot be reviewed after an incident,
    and "why was this admitted while the machine was full" is the first question asked.
    """

    def record(self, req: ScheduledRequest, decision: AdmissionDecision) -> None:
        """Must not raise, and must not block.

        Observability failing is never a reason for the request path to fail: a sink
        that can throw turns a logging problem into an outage.
        """
