"""Sample status taxonomy — the reliability core of the benchmark suite.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The single most important design rule of the whole suite:

    An INFRASTRUCTURE failure must never be counted as a MODEL failure,
    and a MODEL failure must never silently become a "0% accuracy" score.

Every evaluated sample terminates in exactly one :class:`SampleStatus`. Accuracy
metrics are computed over ``SCORED`` samples only; every other status is a
first-class, separately-reported outcome. This is precisely what lets the report
answer the question the v1 factory eval could not: *"is the MODEL weak, or is the
STACK broken?"*

v1 failure modes this taxonomy fixes (see docs/ARCHITECTURE.md §2):
  * a job that timed out was scored identically to a wrong answer (``TIMEOUT``),
  * an unparseable model response was scored as a wrong prediction (``JSON_ERROR``),
  * an OCR sidecar / GPU / endpoint outage was folded into "failed" (``OCR_ERROR`` /
    ``INFRA_ERROR``),
  * a filtered / unsupported sample was still counted in the denominator (``SKIPPED``).
"""
from __future__ import annotations

from enum import Enum


class SampleStatus(str, Enum):
    """The terminal outcome of evaluating one sample.

    Values are plain strings (``str`` mixin) so they serialise cleanly into JSONL
    logs and CSV reports without custom encoders.
    """

    #: The stage-under-test produced a valid, parseable prediction that was scored.
    #: Correctness is a *separate* metric — a ``PASS`` sample may still score low.
    PASS = "PASS"

    #: The model was reached but returned an unusable answer: empty content, a
    #: refusal, a truncated stream, or a provider-side inference error. A genuine
    #: model-quality failure — but distinct from a *wrong* answer.
    MODEL_ERROR = "MODEL_ERROR"

    #: A stage (or the whole sample) exceeded its configured time budget. Never
    #: scored as "wrong": reported as its own headline number, because a high
    #: timeout rate is a capacity/latency signal, not a correctness signal.
    TIMEOUT = "TIMEOUT"

    #: The OCR / ingest dependency failed (sidecar down, render error, empty OCR
    #: where OCR was required). Infrastructure, not the model.
    OCR_ERROR = "OCR_ERROR"

    #: The model output was not valid JSON, or did not satisfy the EUD/SketchIR
    #: schema. Attributed to the model, but tracked apart from ``MODEL_ERROR`` and
    #: from a semantically-wrong-but-well-formed prediction so "valid-output rate"
    #: is measurable.
    JSON_ERROR = "JSON_ERROR"

    #: Any infrastructure failure not covered above: endpoint unreachable, HTTP
    #: 5xx, GPU OOM, connection reset, disk/permission error, dependency import
    #: failure. Never attributed to the model.
    INFRA_ERROR = "INFRA_ERROR"

    #: Intentionally not run: filtered out, unsupported by the selected stage,
    #: or missing a required input artifact. Excluded from every denominator.
    SKIPPED = "SKIPPED"


class FailureAttribution(str, Enum):
    """Who/what a status is attributed to, for the report's failure breakdown."""

    OK = "ok"                    #: PASS — a real, scored attempt.
    MODEL = "model"              #: the model produced a bad/unusable/unparseable answer.
    INFRA = "infra"              #: the surrounding stack failed.
    INCONCLUSIVE = "inconclusive"  #: timed out or skipped — no verdict, excluded from rates.


# ── semantic groupings (single source of truth for the reporting layer) ──────

#: Statuses whose samples carry a real prediction and feed the accuracy metrics.
SCORED: frozenset[SampleStatus] = frozenset({SampleStatus.PASS})

#: Genuine model-quality failures. Count against the model, never against infra.
MODEL_FAILURES: frozenset[SampleStatus] = frozenset(
    {SampleStatus.MODEL_ERROR, SampleStatus.JSON_ERROR}
)

#: Infrastructure failures. Count against the stack, never against the model.
INFRA_FAILURES: frozenset[SampleStatus] = frozenset(
    {SampleStatus.OCR_ERROR, SampleStatus.INFRA_ERROR}
)

#: No verdict was reached. Excluded from both accuracy and failure-rate
#: denominators; surfaced as standalone headline numbers.
INCONCLUSIVE: frozenset[SampleStatus] = frozenset(
    {SampleStatus.TIMEOUT, SampleStatus.SKIPPED}
)


_ATTRIBUTION: dict[SampleStatus, FailureAttribution] = {
    SampleStatus.PASS: FailureAttribution.OK,
    SampleStatus.MODEL_ERROR: FailureAttribution.MODEL,
    SampleStatus.JSON_ERROR: FailureAttribution.MODEL,
    SampleStatus.OCR_ERROR: FailureAttribution.INFRA,
    SampleStatus.INFRA_ERROR: FailureAttribution.INFRA,
    SampleStatus.TIMEOUT: FailureAttribution.INCONCLUSIVE,
    SampleStatus.SKIPPED: FailureAttribution.INCONCLUSIVE,
}


def attribution_of(status: SampleStatus) -> FailureAttribution:
    """Map a terminal status to who it is attributed to."""
    return _ATTRIBUTION[status]


def is_scored(status: SampleStatus) -> bool:
    """True when the sample carries a real prediction that accuracy is computed on."""
    return status in SCORED


def counts_toward_model_accuracy(status: SampleStatus) -> bool:
    """Denominator rule for *model quality*: PASS (numerator when correct) plus the
    genuine model failures (always wrong). Infra + inconclusive are excluded so a
    broken stack can never depress the model's measured accuracy."""
    return status in SCORED or status in MODEL_FAILURES


#: Human-readable one-liners for the report's legend.
DESCRIPTIONS: dict[SampleStatus, str] = {
    SampleStatus.PASS: "valid prediction produced and scored",
    SampleStatus.MODEL_ERROR: "model reached but returned an unusable answer",
    SampleStatus.TIMEOUT: "exceeded the configured time budget",
    SampleStatus.OCR_ERROR: "OCR / ingest dependency failed",
    SampleStatus.JSON_ERROR: "model output was not valid JSON / EUD schema",
    SampleStatus.INFRA_ERROR: "infrastructure failure (endpoint, GPU, network, disk)",
    SampleStatus.SKIPPED: "intentionally not run",
}
