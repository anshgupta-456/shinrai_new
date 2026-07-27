"""Scheduling: the single authority on whether GPU work may proceed.

This package owns admission, fairness, queueing, routing, and dispatch. Nothing
else in the system decides whether a request runs, queues, or is rejected — that
is the point of having a scheduler.

The invariant is enforced by ``import-linter``: no module below this layer may
import a scheduler type, and ``gateway`` interacts only through Protocol
interfaces defined in ``interfaces.scheduler``.
"""

from spark.scheduler.admission import AdmissionController
from spark.scheduler.dispatch import CompletionRegistry
from spark.scheduler.fairness import TokenBucketFairness
from spark.scheduler.loop import SchedulerLoop
from spark.scheduler.queues import BoundedQueuePolicy
from spark.scheduler.request import build_scheduled_request
from spark.scheduler.router import CapabilityRouter

__all__ = [
    "AdmissionController",
    "BoundedQueuePolicy",
    "CapabilityRouter",
    "CompletionRegistry",
    "SchedulerLoop",
    "TokenBucketFairness",
    "build_scheduled_request",
]
