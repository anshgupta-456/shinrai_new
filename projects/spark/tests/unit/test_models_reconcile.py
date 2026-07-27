"""Declared versus actual: the asymmetric rule, and the exit-gate number.

The design's step-11 gate is one sentence — *a plugin over-running its declaration by 6 % is
quarantined* — so the first test in this file is that sentence, spelled as arithmetic. The rest
exist because the rule has two edges (5 % and 1 MiB) and an asymmetry (an under-run is a
warning, not a refusal), and an edge that is not tested is a number someone will tune.
"""

from __future__ import annotations

import pytest

from spark.common.ids import ModelDigest
from spark.common.result import unwrap
from spark.common.units import Bytes, gib, mib
from spark.interfaces.runner import Modality, RunnerDescription
from spark.models.manifest import ManifestParser, ModelManifest
from spark.models.reconcile import (
    Finding,
    ReconcilePolicy,
    Reconciliation,
    digest_disagreement,
    reconcile,
)
from tests.fixtures import manifests
from tests.fixtures.runners import describe_as

DIGEST = ModelDigest(manifests.DIGEST)


@pytest.fixture
def manifest() -> ModelManifest:
    return unwrap(ManifestParser().parse(manifests.valid_bytes()))


def declared(manifest: ModelManifest) -> Bytes:
    return manifest.weight_bytes


def over_by(manifest: ModelManifest, pct: float) -> Bytes:
    return Bytes(int(int(declared(manifest)) * (1.0 + pct / 100.0)))


def findings(manifest: ModelManifest, reported: RunnerDescription) -> tuple[Finding, ...]:
    """Reconcile an honest byte count against a description the test has bent."""
    return reconcile(manifest, reported, declared(manifest)).findings


# -- the documented rule -----------------------------------------------------------------


def test_a_plugin_over_running_by_six_percent_is_quarantined(manifest: ModelManifest) -> None:
    """The step-11 exit criterion, verbatim."""
    result = reconcile(manifest, describe_as(DIGEST), over_by(manifest, 6.0))

    assert result.findings == (Finding.OVER_RUN,)
    assert result.quarantined
    assert result.ratio == pytest.approx(1.06, abs=1e-3)


def test_a_plugin_within_the_five_percent_margin_is_clean(manifest: ModelManifest) -> None:
    """4 % is inside the tolerance, and the tolerance exists because a real allocator rounds."""
    result = reconcile(manifest, describe_as(DIGEST), over_by(manifest, 4.0))

    assert result.clean
    assert not result.quarantined


def test_exact_agreement_is_clean(manifest: ModelManifest) -> None:
    assert reconcile(manifest, describe_as(DIGEST), declared(manifest)).clean


def test_the_boundary_itself_is_permitted(manifest: ModelManifest) -> None:
    """At exactly the limit, not over it. A rule written with ``>=`` would quarantine the
    plugin that declared precisely 5 % of headroom, which is the plugin that read the spec."""
    policy = ReconcilePolicy()
    at_limit = policy.over_run_limit(declared(manifest))

    assert reconcile(manifest, describe_as(DIGEST), at_limit, policy).clean
    assert reconcile(manifest, describe_as(DIGEST), Bytes(int(at_limit) + 1), policy).quarantined


# -- the asymmetry -----------------------------------------------------------------------


def test_an_under_run_is_reported_but_does_not_quarantine(manifest: ModelManifest) -> None:
    """The property the module exists to protect.

    An under-running plugin left the runtime's picture of memory pessimistic, which is safe.
    Refusing to serve over it would punish the conservative plugin exactly as hard as the
    dangerous one, and the dangerous one is the only one that can cause an out-of-memory kill.
    """
    result = reconcile(manifest, describe_as(DIGEST), over_by(manifest, -20.0))

    assert result.findings == (Finding.UNDER_RUN,)
    assert not result.quarantined
    assert not result.clean


def test_only_under_run_is_survivable() -> None:
    """Stated over the enum rather than per-case, so a new finding has to choose.

    A ``Finding`` added without a decision about quarantine would default to whatever the
    ``quarantines`` property happens to do, and this is the test that makes that a choice.
    """
    survivable = {finding for finding in Finding if not finding.quarantines}

    assert survivable == {Finding.UNDER_RUN}


# -- the absolute floor ------------------------------------------------------------------


def test_a_tiny_declaration_is_not_quarantined_for_page_rounding() -> None:
    """One page of alignment on a small declaration is a large percentage and not a fault.

    Without the grace floor, a 64 KiB declaration that took one extra 4 KiB page would be a
    6 % over-run — quarantined for being off by a page, which is how operators learn to
    ignore quarantines.
    """
    policy = ReconcilePolicy()
    tiny = Bytes(64 * 1024)

    assert policy.over_run_limit(tiny) == Bytes(int(tiny) + int(mib(1)))


def test_the_grace_floor_is_irrelevant_at_model_scale() -> None:
    """The floor must never widen the margin on anything real. 5 % of 15 GB is 750 MB, so
    the proportional term dominates and 1 MiB of grace changes nothing."""
    policy = ReconcilePolicy()
    real = gib(14)

    assert policy.over_run_limit(real) > Bytes(int(real) + int(mib(1)))


def test_a_zero_tolerance_policy_still_honours_the_floor() -> None:
    """Tolerance is configurable and the floor is the backstop: an operator who sets 0 % gets
    exact accounting, not a runtime that quarantines every plugin on its first page fault."""
    policy = ReconcilePolicy(tolerance_pct=0.0)

    assert policy.over_run_limit(Bytes(1024)) == Bytes(1024 + int(mib(1)))


# -- self-description ---------------------------------------------------------------------


def test_a_runner_below_the_declared_abi_is_a_mismatch(manifest: ModelManifest) -> None:
    assert findings(manifest, describe_as(DIGEST, abi=0)) == (Finding.ABI_MISMATCH,)


def test_a_runner_of_the_wrong_kind_is_a_mismatch(manifest: ModelManifest) -> None:
    assert findings(manifest, describe_as(DIGEST, kind="vllm")) == (Finding.RUNNER_MISMATCH,)


def test_a_runner_missing_a_declared_modality_is_a_mismatch(manifest: ModelManifest) -> None:
    """Routing already promised vision to whoever asked for this alias."""
    reported = describe_as(DIGEST, modalities=frozenset({Modality.TEXT}))

    assert findings(manifest, reported) == (Finding.MODALITY_MISMATCH,)


def test_a_runner_offering_more_modalities_than_declared_is_fine(
    manifest: ModelManifest,
) -> None:
    """A superset is not a contradiction. The manifest sells a subset of what the runner can
    do, and nothing routes on the difference."""
    reported = describe_as(
        DIGEST, modalities=frozenset({Modality.TEXT, Modality.VISION, Modality.AUDIO})
    )

    assert findings(manifest, reported) == ()


def test_a_shorter_context_than_declared_is_a_mismatch(manifest: ModelManifest) -> None:
    """Admission sizes the KV pool from the manifest's context window. A runner with less is
    an out-of-memory failure scheduled for whichever request first uses the full window."""
    reported = describe_as(DIGEST, max_context=1024)

    assert findings(manifest, reported) == (Finding.CONTEXT_MISMATCH,)


def test_a_longer_context_than_declared_is_fine(manifest: ModelManifest) -> None:
    assert findings(manifest, describe_as(DIGEST, max_context=1_000_000)) == ()


def test_a_runner_that_cannot_stream_a_streaming_manifest_is_a_mismatch(
    manifest: ModelManifest,
) -> None:
    assert manifest.streams
    assert findings(manifest, describe_as(DIGEST, streaming=False)) == (Finding.STREAMING_MISMATCH,)


def test_every_disagreement_is_reported_not_just_the_first(manifest: ModelManifest) -> None:
    """Unlike a manifest parse, where fourteen errors mean one wrong schema version, three
    contradictions here are three facts — and the operator needs all three to tell a wrong
    file from a broken build."""
    result = reconcile(
        manifest,
        describe_as(DIGEST, abi=0, kind="vllm", streaming=False),
        over_by(manifest, 40.0),
    )

    assert set(result.findings) == {
        Finding.OVER_RUN,
        Finding.ABI_MISMATCH,
        Finding.RUNNER_MISMATCH,
        Finding.STREAMING_MISMATCH,
    }


def test_a_disagreement_carries_both_numbers(manifest: ModelManifest) -> None:
    """A finding without the two values is a bug report nobody can act on."""
    result = reconcile(manifest, describe_as(DIGEST), over_by(manifest, 6.0))
    (item,) = result.disagreements

    assert item.field == "resources.weight_bytes"
    assert item.declared == str(int(declared(manifest)))
    assert item.reported == str(int(over_by(manifest, 6.0)))


# -- identity ----------------------------------------------------------------------------


def test_a_matching_digest_produces_no_disagreement() -> None:
    assert digest_disagreement(DIGEST, describe_as(DIGEST)) is None


def test_a_different_digest_is_reported_as_such() -> None:
    """Checked first and separately by the caller: if the runner loaded another artifact,
    every other comparison is being made against the wrong document."""
    other = ModelDigest("sha256:" + "b2" * 32)
    mismatch = digest_disagreement(DIGEST, describe_as(other))

    assert mismatch is not None
    assert mismatch.finding is Finding.DIGEST_MISMATCH
    assert mismatch.finding.quarantines


# -- policy validation --------------------------------------------------------------------


@pytest.mark.parametrize("tolerance", [-1.0, 100.0, 250.0])
def test_an_impossible_tolerance_is_refused_at_construction(tolerance: float) -> None:
    """A 100 % tolerance means "twice the declaration is fine", which is not a tolerance."""
    with pytest.raises(Exception, match="tolerance_pct"):
        ReconcilePolicy(tolerance_pct=tolerance)


def test_a_negative_grace_is_refused_at_construction() -> None:
    with pytest.raises(Exception, match="grace_bytes"):
        ReconcilePolicy(grace_bytes=Bytes(-1))


def test_the_ratio_of_a_zero_declaration_does_not_divide_by_zero() -> None:
    """Unreachable through the schema — ``weight_bytes`` is a positive integer — and still
    worth holding, because ``ratio`` reaches a metric label and an exception raised from
    inside an observability call would take down the request that was being observed.
    """
    result = Reconciliation(digest=DIGEST, declared=Bytes(0), actual=Bytes(4096), disagreements=())

    assert result.ratio == 0.0
