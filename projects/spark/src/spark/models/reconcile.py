"""Declared versus actual: the rule that makes a manifest's numbers mean something.

A manifest is a claim, and the whole admission pipeline is arithmetic over claims. If a
runner declares 14 GB and takes 15, the budget granted 14, the scheduler believes 1 GB is
free, and the next reservation is approved against memory that does not exist. Nothing in
the runtime can detect that by looking at itself — the only signal is the runner's own
report of what it actually took, which is why ``load`` is required to measure rather than to
restate the manifest.

**The rule is asymmetric, and that is the point.** Using more than declared is an
out-of-memory kill queued up for whichever tenant arrives next, so it quarantines. Using
*less* than declared is lost capacity: real, worth an alert, and never worth refusing to
serve over. Treating the two symmetrically would mean a conservative plugin — the safe kind
— is punished exactly as hard as a dangerous one.

Reconciliation also covers the runner's self-description. A runner whose ``describe()``
contradicts its manifest is not the artifact the manifest describes, whatever the digest
says, and there is no version of that which is safe to route traffic to.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from spark.common.errors import ConfigurationError
from spark.common.units import Bytes
from spark.interfaces.runner import RunnerDescription
from spark.models.manifest import ModelManifest

TOLERANCE_PCT: Final = 5.0
"""The documented margin (``spark-gpu-os.md`` §4.4). Above this, the plugin is quarantined.

Not zero, because a real allocator rounds to pages, reserves its own bookkeeping, and pads
for alignment — a plugin that declared to the byte would be quarantined for being correct.
Not generous either: 5 % of a 15 GB model is 750 MB, which is already most of a reserve."""

GRACE_BYTES: Final = Bytes(1 << 20)
"""An absolute floor beneath which a proportional rule is meaningless.

A single 4 KiB page of rounding on a 64 KiB declaration is a 6 % over-run, and quarantining
a plugin for page alignment would train operators to ignore quarantines. The floor applies
only in addition to the percentage, so it can excuse a rounding error and never a real one:
1 MiB is invisible against any model this runtime will host."""

_PERCENT: Final = 100.0


class Finding(StrEnum):
    """What reconciliation found. Each value is a distinct operator action.

    Kept separate rather than collapsed into "mismatch" because the responses genuinely
    differ: an over-run is a plugin bug to report upstream, an under-run is a manifest to
    correct, and a capability disagreement means the artifact and its description have been
    mixed up — a supply-chain question, not a tuning one.
    """

    OVER_RUN = "over_run"
    """Actual exceeded declared beyond the tolerance. Quarantines."""

    UNDER_RUN = "under_run"
    """Actual fell materially below declared. Capacity was reserved and wasted; does not
    quarantine, because nothing is at risk except throughput."""

    ABI_MISMATCH = "abi_mismatch"
    DIGEST_MISMATCH = "digest_mismatch"
    """The runner loaded a different artifact than the one that was asked for. Nothing about
    the manifest describes what is now in memory."""

    RUNNER_MISMATCH = "runner_kind_mismatch"
    MODALITY_MISMATCH = "modality_mismatch"
    CONTEXT_MISMATCH = "context_window_mismatch"
    STREAMING_MISMATCH = "streaming_support_mismatch"

    @property
    def quarantines(self) -> bool:
        """Whether this finding makes the plugin ineligible to serve.

        Everything except ``UNDER_RUN``. An under-run is the only finding that leaves the
        runtime's model of memory *safe* — pessimistic, but safe — and safety is the
        property quarantine exists to protect.
        """
        return self is not Finding.UNDER_RUN


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One specific contradiction, in a form a bug report can be written from."""

    finding: Finding
    field: str
    declared: str
    reported: str


@dataclass(frozen=True, slots=True)
class Reconciliation:
    """The verdict, plus every disagreement that produced it.

    All of them rather than the first: unlike a manifest parse — where fourteen errors mean
    one wrong schema version — a runner disagreeing on three fields is three facts, and the
    operator needs all three to work out whether they have the wrong file or a broken build.
    """

    digest: str
    declared: Bytes
    actual: Bytes
    disagreements: tuple[Disagreement, ...]

    @property
    def quarantined(self) -> bool:
        return any(item.finding.quarantines for item in self.disagreements)

    @property
    def clean(self) -> bool:
        return not self.disagreements

    @property
    def ratio(self) -> float:
        """Actual over declared. ``1.0`` is exact agreement."""
        declared = int(self.declared)
        return int(self.actual) / declared if declared > 0 else 0.0

    @property
    def findings(self) -> tuple[Finding, ...]:
        return tuple(item.finding for item in self.disagreements)


@dataclass(frozen=True, slots=True)
class ReconcilePolicy:
    """The margins, injected rather than imported.

    ``spark.models`` may not read the global settings — a module that can is a module that
    needs an environment in order to be tested — so ``bootstrap`` translates configuration
    into this.
    """

    tolerance_pct: float = TOLERANCE_PCT
    grace_bytes: Bytes = GRACE_BYTES

    def __post_init__(self) -> None:
        if not 0.0 <= self.tolerance_pct < _PERCENT:
            raise ConfigurationError("tolerance_pct must be in [0, 100)")
        if self.grace_bytes < 0:
            raise ConfigurationError("grace_bytes must not be negative")

    def over_run_limit(self, declared: Bytes) -> Bytes:
        """The most a runner may actually use before it is quarantined."""
        proportional = int(int(declared) * (1.0 + self.tolerance_pct / _PERCENT))
        return Bytes(max(proportional, int(declared) + int(self.grace_bytes)))

    def under_run_floor(self, declared: Bytes) -> Bytes:
        """Below this, the declaration wasted capacity worth reporting.

        Symmetric in *width* with the over-run limit and deliberately not in consequence:
        the same 5 % that would quarantine an over-run only logs an under-run.
        """
        proportional = int(int(declared) * (1.0 - self.tolerance_pct / _PERCENT))
        return Bytes(max(0, min(proportional, int(declared) - int(self.grace_bytes))))


def reconcile(
    manifest: ModelManifest,
    description: RunnerDescription,
    actual: Bytes,
    policy: ReconcilePolicy | None = None,
) -> Reconciliation:
    """Compare everything the runner reported against everything the manifest declared.

    One function rather than a bytes check and a separate capability check, because a
    caller that can run only half of it will, and the half it skips is the one that catches
    the wrong artifact on the mount.
    """
    rules = policy if policy is not None else ReconcilePolicy()
    declared = manifest.weight_bytes
    disagreements = (
        *_bytes_disagreements(declared, actual, rules),
        *_description_disagreements(manifest, description),
    )
    return Reconciliation(
        digest=description.digest,
        declared=declared,
        actual=actual,
        disagreements=disagreements,
    )


def _bytes_disagreements(
    declared: Bytes, actual: Bytes, policy: ReconcilePolicy
) -> tuple[Disagreement, ...]:
    if actual > policy.over_run_limit(declared):
        return (
            Disagreement(
                finding=Finding.OVER_RUN,
                field="resources.weight_bytes",
                declared=str(int(declared)),
                reported=str(int(actual)),
            ),
        )
    if actual < policy.under_run_floor(declared):
        return (
            Disagreement(
                finding=Finding.UNDER_RUN,
                field="resources.weight_bytes",
                declared=str(int(declared)),
                reported=str(int(actual)),
            ),
        )
    return ()


def _description_disagreements(
    manifest: ModelManifest, description: RunnerDescription
) -> tuple[Disagreement, ...]:
    """Every field on which the runner's self-report can contradict the manifest.

    A table rather than four ``if`` blocks: the set of things a runner must agree about is
    the interesting content, and a table is the form in which someone adding a fifth will
    see the other four.
    """
    declared_modalities = set(manifest.capabilities.modalities)
    reported_modalities = set(description.modalities)
    checks: tuple[tuple[Finding, str, bool, object, object], ...] = (
        (
            Finding.ABI_MISMATCH,
            "runtime.min_abi",
            description.abi_version < manifest.runtime.min_abi,
            manifest.runtime.min_abi,
            description.abi_version,
        ),
        (
            Finding.RUNNER_MISMATCH,
            "runtime.runner",
            description.runner_kind != manifest.runtime.runner.value,
            manifest.runtime.runner.value,
            description.runner_kind,
        ),
        (
            # Superset is fine: a runner may be able to do more than the manifest sells.
            # Missing a declared modality is not, because routing already promised it.
            Finding.MODALITY_MISMATCH,
            "capabilities.modalities",
            not declared_modalities <= reported_modalities,
            sorted(declared_modalities),
            sorted(reported_modalities),
        ),
        (
            Finding.CONTEXT_MISMATCH,
            "capabilities.max_context",
            description.max_context_tokens < manifest.max_context_tokens,
            int(manifest.max_context_tokens),
            int(description.max_context_tokens),
        ),
        (
            Finding.STREAMING_MISMATCH,
            "capabilities.features",
            manifest.streams and not description.supports_streaming,
            manifest.streams,
            description.supports_streaming,
        ),
    )
    return tuple(
        Disagreement(finding=finding, field=field, declared=str(declared), reported=str(reported))
        for finding, field, disagrees, declared, reported in checks
        if disagrees
    )


def digest_disagreement(expected: str, description: RunnerDescription) -> Disagreement | None:
    """Checked separately because it is not a capability question.

    A digest mismatch means the bytes in memory are not the bytes that were verified, so
    every other comparison in this module is being made against the wrong document. The
    caller checks this first and does not bother with the rest.
    """
    if description.digest == expected:
        return None
    return Disagreement(
        finding=Finding.DIGEST_MISMATCH,
        field="digest",
        declared=expected,
        reported=description.digest,
    )
