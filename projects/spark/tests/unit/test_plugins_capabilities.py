"""The capability matcher — the predicate that decides which model may serve a request.

This module had **no test of any kind** while being wired into the composition root and
consulted on every routed request. `test_shipped_manifests.py` asserts that the genius declares
vision and the probe does not, but it asserts that against `declares()` — it never runs the
predicate, so the thing that actually refuses a mismatch was unverified.

Both failure directions are asserted here, because they fail differently and the module's own
docstring is built around the distinction: too permissive routes a request to a model that
cannot serve it, and too strict hides capacity that exists.
"""

from __future__ import annotations

from spark.common.units import Tokens
from spark.interfaces.runner import (
    DeclaredCapabilities,
    Feature,
    Modality,
    RequiredCapabilities,
)
from spark.plugins.capabilities import Mismatch, match, satisfies


def _declared(
    *,
    modalities: frozenset[Modality] = frozenset({Modality.TEXT}),
    features: frozenset[Feature] = frozenset(),
    languages: frozenset[str] = frozenset({"en"}),
    max_context: int = 8192,
) -> DeclaredCapabilities:
    return DeclaredCapabilities(
        modalities=modalities,
        features=features,
        languages=languages,
        max_context_tokens=Tokens(max_context),
    )


# -- the permissive direction: a mismatch must be refused ---------------------------------------


def test_a_vision_request_is_refused_by_a_text_only_model() -> None:
    """The headline case, and the one the shipped-manifest test only implied."""
    verdict = match(
        RequiredCapabilities(modalities=frozenset({Modality.VISION})),
        _declared(modalities=frozenset({Modality.TEXT})),
    )

    assert not verdict.satisfied
    assert verdict.reason is Mismatch.MODALITY


def test_a_japanese_request_is_refused_by_an_english_only_model() -> None:
    """A bilingual product's central routing rule.

    Refusing is the *correct* outcome even though the model would happily answer: an English
    model given Japanese produces a fluent answer in the wrong language, which is worse than an
    error because nothing downstream can detect it.
    """
    verdict = match(
        RequiredCapabilities(language="ja"),
        _declared(languages=frozenset({"en"})),
    )

    assert not verdict.satisfied
    assert verdict.reason is Mismatch.LANGUAGE


def test_a_request_larger_than_the_window_is_refused() -> None:
    """Refused here rather than truncated later: silently dropping the head of a prompt
    produces a confident answer to a question nobody asked."""
    verdict = match(
        RequiredCapabilities(min_context_tokens=Tokens(16_384)),
        _declared(max_context=8192),
    )

    assert not verdict.satisfied
    assert verdict.reason is Mismatch.CONTEXT


def test_a_missing_feature_is_refused() -> None:
    verdict = match(
        RequiredCapabilities(features=frozenset({Feature.TOOLS})),
        _declared(features=frozenset({Feature.CHAT})),
    )

    assert not verdict.satisfied
    assert verdict.reason is Mismatch.FEATURE


def test_streaming_is_refused_when_the_model_does_not_declare_it() -> None:
    verdict = match(RequiredCapabilities(needs_streaming=True), _declared())

    assert not verdict.satisfied
    assert verdict.reason is Mismatch.STREAMING


# -- the strict direction: a capable model must not be passed over -------------------------------


def test_an_empty_requirement_matches_anything() -> None:
    """Every field defaults to "no requirement", so a caller states only what it depends on.

    An over-specified request is refused by a model that could have served it, which is why the
    defaults matter as much as the checks.
    """
    assert satisfies(RequiredCapabilities(), _declared())


def test_a_model_offering_more_than_is_asked_still_matches() -> None:
    """Modalities and features are subset tests, not equality."""
    assert satisfies(
        RequiredCapabilities(modalities=frozenset({Modality.TEXT})),
        _declared(
            modalities=frozenset({Modality.TEXT, Modality.VISION}),
            features=frozenset({Feature.TOOLS, Feature.CHAT}),
        ),
    )


def test_a_window_exactly_the_size_of_the_request_matches() -> None:
    """The boundary is inclusive. Off-by-one here refuses a request the model can hold."""
    assert satisfies(
        RequiredCapabilities(min_context_tokens=Tokens(8192)), _declared(max_context=8192)
    )


# -- language tag handling, which is where the subtle bugs live ----------------------------------


def test_a_regional_request_is_served_by_the_primary_language() -> None:
    """`ja-JP` is served by a model declaring `ja`: the region qualifies the text, not the
    model's competence. Refusing would leave a bilingual deployment unable to route the locale
    its own clients send."""
    assert satisfies(RequiredCapabilities(language="ja-JP"), _declared(languages=frozenset({"ja"})))


def test_a_primary_request_is_served_by_a_regional_declaration() -> None:
    """The reverse also holds: a declaration narrower than the request is still a declaration
    of that language."""
    assert satisfies(RequiredCapabilities(language="en"), _declared(languages=frozenset({"en-GB"})))


def test_language_matching_ignores_case() -> None:
    assert satisfies(RequiredCapabilities(language="JA"), _declared(languages=frozenset({"ja"})))


def test_a_blank_language_is_no_requirement_rather_than_an_unmatchable_one() -> None:
    """Whitespace and empty string both mean "the caller did not state one".

    Treating a blank tag as a literal language would refuse every model, which is the failure
    mode of a validator that forgets that absent and empty are the same intent here.
    """
    for blank in ("", "   "):
        assert satisfies(RequiredCapabilities(language=blank), _declared())


# -- the report itself ----------------------------------------------------------------------------


def test_every_unmet_requirement_is_reported_not_just_the_first() -> None:
    """A router reports why each candidate was rejected, and a list that stops at the first
    reason makes a model look like it nearly qualified when it missed on four counts."""
    verdict = match(
        RequiredCapabilities(
            modalities=frozenset({Modality.VISION}),
            min_context_tokens=Tokens(999_999),
            needs_streaming=True,
            features=frozenset({Feature.TOOLS}),
            language="ja",
        ),
        _declared(),
    )

    assert {shortfall.mismatch for shortfall in verdict.shortfalls} == {
        Mismatch.MODALITY,
        Mismatch.CONTEXT,
        Mismatch.STREAMING,
        Mismatch.FEATURE,
        Mismatch.LANGUAGE,
    }


def test_a_shortfall_records_both_sides() -> None:
    """ "modality_unsupported" alone cannot be acted on: the operator needs to see that vision
    was asked for and text was offered."""
    verdict = match(
        RequiredCapabilities(modalities=frozenset({Modality.VISION})),
        _declared(modalities=frozenset({Modality.TEXT})),
    )

    shortfall = verdict.shortfalls[0]
    assert shortfall.needed == "vision"
    assert shortfall.declared == "text"


def test_a_satisfied_match_has_no_reason() -> None:
    """Keeps "why was this refused" unanswerable for a request that was not."""
    verdict = match(RequiredCapabilities(), _declared())

    assert verdict.satisfied
    assert verdict.reason is None


def test_names_are_sorted_so_a_failure_is_reproducible() -> None:
    """Set iteration order is deterministic within a process and not across them — exactly the
    kind of variation that makes a failure irreproducible."""
    verdict = match(
        RequiredCapabilities(features=frozenset({Feature.TOOLS})),
        _declared(features=frozenset({Feature.STREAMING, Feature.CHAT, Feature.JSON_MODE})),
    )

    assert verdict.shortfalls[0].declared == "chat,json_mode,streaming"


def test_an_empty_declaration_renders_as_none_rather_than_blank() -> None:
    """A log line reading `declared=` is indistinguishable from a truncated one."""
    verdict = match(RequiredCapabilities(features=frozenset({Feature.TOOLS})), _declared())

    assert verdict.shortfalls[0].declared == "none"
