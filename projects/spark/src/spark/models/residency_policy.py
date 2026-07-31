"""The pure policy engine that dictates model residency transitions.

The residency *machine* has existed since Phase 1. What did not exist — and what the
architecture revision named as an outstanding obligation in §2.3 — is the policy that drives
it: *"`policy.tier` is checked only for internal consistency against `idle_timeout_s`. Nothing
reads it to decide what to load. … The state machine is complete; the policy that drives it is
not yet written, and §7 specifies it."*

This module is that policy, and it is deliberately **pure**: no clock, no lock, no process, no
side effect. Every input is passed in and every output is a decision. That is what lets the
rules be tested exhaustively without a device, and it is why the manager — which owns all four
of those things — calls into here rather than growing the rules itself.
"""

from __future__ import annotations

from typing import Final

from spark.common.result import Err, Ok, Outcome
from spark.common.units import Nanos
from spark.interfaces.runner import Feature
from spark.models.manifest import ModelManifest, ResidencyTier

COMPONENT: Final = "models.residency_policy"

_NANOS_PER_SECOND: Final = 1_000_000_000


def is_llm_resident(manifest: ModelManifest) -> bool:
    """Whether this model counts against ``max_llm_residents``.

    **Read from the manifest's routing surface, never from its identity.** ``metadata.family``
    is forbidden on a decision path (Arch Rev §8.1 C3) and a name-based test is exactly the
    model-specific logic ``test_no_model_specific_logic.py`` exists to prevent.

    The discriminator is :attr:`Feature.CHAT`. The cap exists because
    [B1](../../../../docs/architecture/implementation-feasibility-review-2026-07-26.md) collapses
    the LLM tier to a single engine, and the reason is generative serving: an LLM pins KV for the
    life of a conversation and its weights dominate the device. A model that does not advertise
    chat does neither, so it is bounded separately and far more loosely.

    !!! warning "This is a heuristic, and its limit is known"
        It is exact for every kind Phase 3 builds — a generative LLM advertises `chat`; an
        embedding or reranking model does not. It is **not** obviously right for a future
        transcription or OCR model, which is generative in a sense but holds no conversational
        KV. There is no approved manifest field for a residency class (Arch Rev §8.1 lists
        four additive fields and this is not among them), so inferring it is the only option
        that does not invent schema. Recorded as an open decision rather than hidden here.
    """
    return Feature.CHAT in manifest.capabilities.features


class ResidencyPolicy:
    """A pure decision engine evaluating loading and eviction.

    Encodes exactly the rules Arch Rev §7.1 specifies and nothing else:

    * ``PINNED`` never evicts — the genius is a ~15 GB cold load an interactive request
      cannot absorb.
    * ``WARM`` evicts after ``idle_timeout_s`` of no in-flight work.
    * ``COLD`` evicts as soon as it goes idle.

    Carries no side effects, reads no clock, owns no process.
    """

    @staticmethod
    def can_admit(
        manifest: ModelManifest,
        *,
        active_llms: int,
        max_llms: int,
        active_non_llms: int,
        max_non_llms: int,
    ) -> Outcome[None, str]:
        """Whether admitting this model would violate a residency bound.

        The two bounds are separate on purpose, and the separation is load-bearing rather
        than tidy. ``max_llm_residents`` is 1 because B1's single-engine topology is what
        makes the budget authority able to own the memory it accounts for. Non-LLM residents
        are small, hold no conversational KV, and competing for the same slot would mean an
        embedding model could not be resident beside the genius — which is the entire point
        of the phase that introduces them.

        Refused rather than queued. A caller told "no" can choose what to evict; a caller
        left waiting on a slot that only an operator can free has been told nothing.
        """
        if is_llm_resident(manifest):
            if active_llms >= max_llms:
                return Err("max_llm_residents_exceeded")
            return Ok(None)

        if active_non_llms >= max_non_llms:
            return Err("max_non_llm_residents_exceeded")
        return Ok(None)

    @staticmethod
    def should_evict(
        *,
        tier: ResidencyTier,
        idle_timeout_s: int,
        inflight_count: int,
        last_idle_ns: Nanos | None,
        since_ns: Nanos,
        now_ns: Nanos,
    ) -> bool:
        """Whether a resident model should be evicted now.

        ``inflight_count`` is checked before the tier, so no tier can evict work in progress —
        including ``COLD``, whose whole character is leaving promptly. "Promptly" means as soon
        as it is idle, never as soon as it is asked.

        ``last_idle_ns`` falls back to ``since_ns`` — the moment the model became resident —
        so a model that has never served a request still ages out. Without that fallback a
        ``WARM`` model nobody ever used would be the one thing that never left.
        """
        if tier is ResidencyTier.PINNED:
            return False

        if inflight_count > 0:
            return False

        if tier is ResidencyTier.COLD:
            return True

        idle_start = last_idle_ns if last_idle_ns is not None else since_ns
        idle_duration_ns = int(now_ns) - int(idle_start)
        return idle_duration_ns >= idle_timeout_s * _NANOS_PER_SECOND
