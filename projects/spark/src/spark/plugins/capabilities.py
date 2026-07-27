"""Capability matching: what a request needs against what a model declares.

The predicate the router applies before a request is queued. Getting it wrong in either
direction is expensive, and the two directions fail differently:

*Too permissive* and a request reaches a model that cannot serve it — a vision request to
a text-only model, a Japanese request to an English-only one. The failure surfaces after
admission, after a queue wait, after KV was reserved, as either an error the client
cannot act on or, worse, a fluent answer in the wrong language.

*Too strict* and a model that could have served the request is passed over, which looks
like capacity that does not exist. So a requirement is only ever checked when the caller
states one: every field of ``RequiredCapabilities`` defaults to "no requirement".

**Matching is against the manifest, not against the live runner.** That is safe for one
specific reason: nothing reaches ``READY`` until ``models.reconcile`` has proved the
runner's own ``describe()`` agrees with its manifest. The declaration is therefore a
verified statement about the process rather than a hopeful one, and routing can read the
cheap document instead of interrogating a runner on every request.
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from enum import StrEnum

from spark.interfaces.runner import DeclaredCapabilities, Feature, RequiredCapabilities


class Mismatch(StrEnum):
    """Why a model was passed over, in a form the router can log and count.

    Distinct values rather than one "unsuitable", because the operator's next move
    differs: an unsupported modality means the deployment is missing a model, a context
    shortfall means the request is too large for what is loaded, and a language shortfall
    on a bilingual product usually means a manifest is under-declared.
    """

    MODALITY = "modality_unsupported"
    CONTEXT = "context_too_small"
    STREAMING = "streaming_unsupported"
    FEATURE = "feature_unsupported"
    LANGUAGE = "language_unsupported"


@dataclass(frozen=True, slots=True)
class Shortfall:
    """One unmet requirement, with both sides recorded.

    Both sides, because "modality_unsupported" alone cannot be acted on: the operator
    needs to see that vision was asked for and text was offered.
    """

    mismatch: Mismatch
    needed: str
    declared: str


@dataclass(frozen=True, slots=True)
class Match:
    """The verdict, plus every requirement that was not met.

    Every one rather than the first: a router choosing between candidates reports why
    each was rejected, and a list that stops at the first reason makes a model look like
    it nearly qualified when it missed on four counts.
    """

    shortfalls: tuple[Shortfall, ...]

    @property
    def satisfied(self) -> bool:
        return not self.shortfalls

    @property
    def reason(self) -> Mismatch | None:
        """The first shortfall, for a metric label or a single-line refusal.

        ``None`` when satisfied, which keeps "why was this refused" unanswerable for a
        request that was not.
        """
        return self.shortfalls[0].mismatch if self.shortfalls else None


def match(required: RequiredCapabilities, declared: DeclaredCapabilities) -> Match:
    """Check every dimension. Never short-circuits.

    A table rather than a chain of early returns: the set of things that must agree is
    the interesting content of this module, and a reader adding a sixth dimension sees the
    other five in one place. It also means the caller gets the whole picture from one
    call, which is what makes ``Match.shortfalls`` worth returning at all.
    """
    return Match(
        shortfalls=tuple(
            shortfall
            for shortfall in (
                _modalities(required, declared),
                _context(required, declared),
                _streaming(required, declared),
                _features(required, declared),
                _language(required, declared),
            )
            if shortfall is not None
        )
    )


def satisfies(required: RequiredCapabilities, declared: DeclaredCapabilities) -> bool:
    """The boolean form, for a filter expression that does not report reasons."""
    return match(required, declared).satisfied


def _modalities(
    required: RequiredCapabilities, declared: DeclaredCapabilities
) -> Shortfall | None:
    missing = required.modalities - declared.modalities
    if not missing:
        return None
    return Shortfall(
        mismatch=Mismatch.MODALITY,
        needed=_names(missing),
        declared=_names(declared.modalities),
    )


def _context(required: RequiredCapabilities, declared: DeclaredCapabilities) -> Shortfall | None:
    """The model's window must reach the request, not merely be large.

    Compared against ``max_context`` — the manifest's own ceiling — because that is the
    number the runner reconciled against. A request the window cannot hold is refused
    here rather than truncated later: silently dropping the head of a prompt produces a
    confident answer to a question nobody asked.
    """
    if required.min_context_tokens <= declared.max_context_tokens:
        return None
    return Shortfall(
        mismatch=Mismatch.CONTEXT,
        needed=str(int(required.min_context_tokens)),
        declared=str(int(declared.max_context_tokens)),
    )


def _streaming(required: RequiredCapabilities, declared: DeclaredCapabilities) -> Shortfall | None:
    """Streaming is a declared feature, so it is not a second source of truth.

    It has its own ``needs_streaming`` flag on the request because callers think of it as
    a transport property rather than a model capability, but the answer is read from the
    same set the other features come from.
    """
    if not required.needs_streaming or Feature.STREAMING in declared.features:
        return None
    return Shortfall(
        mismatch=Mismatch.STREAMING,
        needed=Feature.STREAMING.value,
        declared=_names(declared.features),
    )


def _features(required: RequiredCapabilities, declared: DeclaredCapabilities) -> Shortfall | None:
    missing = required.features - declared.features
    if not missing:
        return None
    return Shortfall(
        mismatch=Mismatch.FEATURE,
        needed=_names(missing),
        declared=_names(declared.features),
    )


def _language(required: RequiredCapabilities, declared: DeclaredCapabilities) -> Shortfall | None:
    """Match on the primary subtag, case-insensitively.

    ``ja-JP`` is served by a model declaring ``ja``: the region qualifies the text, not
    the model's competence, and refusing on it would leave a bilingual deployment unable
    to route the locale its own clients send. The reverse also holds — a model declaring
    ``en-GB`` serves an ``en`` request — because a declaration narrower than the request
    is still a declaration of that language.
    """
    wanted = _primary(required.language)
    if wanted is None:
        return None
    if wanted in {_primary(tag) for tag in declared.languages}:
        return None
    return Shortfall(
        mismatch=Mismatch.LANGUAGE,
        needed=wanted,
        declared=_names(declared.languages),
    )


def _primary(tag: str | None) -> str | None:
    """``en-GB`` becomes ``en``. Blank and ``None`` both mean "no requirement"."""
    if tag is None:
        return None
    primary = tag.strip().split("-", 1)[0].casefold()
    return primary or None


def _names(values: AbstractSet[str]) -> str:
    """Sorted, so a log line and a test assertion are both stable.

    Set iteration order is deterministic within a process and not across them, which is
    exactly the kind of variation that makes a failure irreproducible.
    """
    return ",".join(sorted(values)) if values else "none"
