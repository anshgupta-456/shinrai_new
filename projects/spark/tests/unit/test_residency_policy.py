"""Tests for the pure residency policy engine."""

from spark.common.result import Err, Ok, unwrap
from spark.common.units import Nanos
from spark.models.manifest import ManifestParser, ModelManifest, ResidencyTier
from spark.models.residency_policy import ResidencyPolicy, is_llm_resident
from tests.fixtures import manifests


def test_should_evict_pinned_never_evicts() -> None:
    assert not ResidencyPolicy.should_evict(
        tier=ResidencyTier.PINNED,
        idle_timeout_s=0,
        inflight_count=0,
        last_idle_ns=Nanos(100),
        since_ns=Nanos(50),
        now_ns=Nanos(1_000_000_000_000),
    )


def test_should_evict_cold_evicts_immediately_when_idle() -> None:
    assert ResidencyPolicy.should_evict(
        tier=ResidencyTier.COLD,
        idle_timeout_s=0,
        inflight_count=0,
        last_idle_ns=None,
        since_ns=Nanos(100),
        now_ns=Nanos(101),
    )


def test_should_evict_cold_does_not_evict_when_inflight() -> None:
    assert not ResidencyPolicy.should_evict(
        tier=ResidencyTier.COLD,
        idle_timeout_s=0,
        inflight_count=1,
        last_idle_ns=None,
        since_ns=Nanos(100),
        now_ns=Nanos(101),
    )


def test_should_evict_warm_evicts_after_timeout() -> None:
    timeout_ns = 5_000_000_000
    assert ResidencyPolicy.should_evict(
        tier=ResidencyTier.WARM,
        idle_timeout_s=5,
        inflight_count=0,
        last_idle_ns=Nanos(100),
        since_ns=Nanos(50),
        now_ns=Nanos(100 + timeout_ns),
    )


def test_should_evict_warm_does_not_evict_before_timeout() -> None:
    timeout_ns = 5_000_000_000
    assert not ResidencyPolicy.should_evict(
        tier=ResidencyTier.WARM,
        idle_timeout_s=5,
        inflight_count=0,
        last_idle_ns=Nanos(100),
        since_ns=Nanos(50),
        now_ns=Nanos(100 + timeout_ns - 1),
    )


def test_should_evict_warm_falls_back_to_since_ns_when_no_last_idle() -> None:
    timeout_ns = 5_000_000_000
    assert ResidencyPolicy.should_evict(
        tier=ResidencyTier.WARM,
        idle_timeout_s=5,
        inflight_count=0,
        last_idle_ns=None,
        since_ns=Nanos(100),
        now_ns=Nanos(100 + timeout_ns),
    )


# -- classification: which cap a model counts against ---------------------------------------


def _manifest(*, residency: str | None = None) -> ModelManifest:
    """A manifest whose residency class is declared, or absent to exercise the default."""
    raw = manifests.valid_bytes()
    if residency is not None:
        declaration = "  tier: pinned\n  residency_class: " + residency
        raw = raw.replace(b"  tier: pinned", declaration.encode("utf-8"))
    return unwrap(ManifestParser().parse(raw))


def test_a_model_declared_llm_counts_against_the_llm_cap() -> None:
    """Read from the declaration, never inferred — OAD-9."""
    assert is_llm_resident(_manifest(residency="llm"))


def test_an_undeclared_model_counts_against_the_llm_cap() -> None:
    """**The default is the conservative direction, and that is the whole of its safety.**

    A forgotten declaration produces a refusal — `max_llm_residents_exceeded`, loud and
    discoverable — rather than a second LLM admitted onto a device sized for one.
    """
    assert is_llm_resident(_manifest())


def test_a_model_declared_auxiliary_is_bounded_separately() -> None:
    """**The regression that would have refused the embedding runner three milestones early.**

    The first implementation classified by `supports(Modality.TEXT)` — and an embedding model
    consumes text, so it would have counted against a cap of one already held by the genius.
    The second read `Feature.CHAT`, which is closer and still a routing declaration standing in
    for a memory-safety cap. It is now declared.
    """
    assert not is_llm_resident(_manifest(residency="auxiliary"))


def test_the_llm_cap_refuses_a_second_llm() -> None:
    outcome = ResidencyPolicy.can_admit(
        _manifest(residency="llm"),
        active_llms=1,
        max_llms=1,
        active_non_llms=0,
        max_non_llms=4,
    )
    assert isinstance(outcome, Err)
    assert outcome.error == "max_llm_residents_exceeded"


def test_a_non_llm_is_admitted_beside_a_resident_llm() -> None:
    """The whole point of the separation: an embedding model must fit beside the genius."""
    outcome = ResidencyPolicy.can_admit(
        _manifest(residency="auxiliary"),
        active_llms=1,
        max_llms=1,
        active_non_llms=0,
        max_non_llms=4,
    )
    assert isinstance(outcome, Ok)


def test_non_llm_residents_have_their_own_ceiling() -> None:
    """Separate does not mean unbounded. Four small residents still cost real device memory."""
    outcome = ResidencyPolicy.can_admit(
        _manifest(residency="auxiliary"),
        active_llms=0,
        max_llms=1,
        active_non_llms=4,
        max_non_llms=4,
    )
    assert isinstance(outcome, Err)
    assert outcome.error == "max_non_llm_residents_exceeded"
