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


def _manifest(*, features: str) -> ModelManifest:
    raw = manifests.valid_bytes().replace(
        b"features: [chat, tools, json_mode, streaming]", features.encode("utf-8")
    )
    return unwrap(ManifestParser().parse(raw))


def test_a_model_that_advertises_chat_counts_against_the_llm_cap() -> None:
    """The discriminator is the routing surface, never the identity.

    `metadata.family` is forbidden on a decision path, and a name test is the model-specific
    logic the architecture test exists to prevent. `Feature.CHAT` is what a generative model
    declares and what makes it pin conversational KV for the life of a turn — which is the
    resource B1's single-engine cap exists to protect.
    """
    assert is_llm_resident(_manifest(features="features: [chat, streaming]"))


def test_a_model_without_chat_is_bounded_separately() -> None:
    """**The regression that would have refused the embedding runner three milestones early.**

    The first implementation classified by `supports(Modality.TEXT)`. An embedding model
    consumes text and would declare it, so it would have counted against a cap of one already
    held by the genius — and S3-M7 would have failed with `max_llm_residents_exceeded` on a
    model that holds no KV at all.
    """
    assert not is_llm_resident(_manifest(features="features: [streaming]"))


def test_the_llm_cap_refuses_a_second_llm() -> None:
    outcome = ResidencyPolicy.can_admit(
        _manifest(features="features: [chat]"),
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
        _manifest(features="features: [streaming]"),
        active_llms=1,
        max_llms=1,
        active_non_llms=0,
        max_non_llms=4,
    )
    assert isinstance(outcome, Ok)


def test_non_llm_residents_have_their_own_ceiling() -> None:
    """Separate does not mean unbounded. Four small residents still cost real device memory."""
    outcome = ResidencyPolicy.can_admit(
        _manifest(features="features: [streaming]"),
        active_llms=0,
        max_llms=1,
        active_non_llms=4,
        max_non_llms=4,
    )
    assert isinstance(outcome, Err)
    assert outcome.error == "max_non_llm_residents_exceeded"
