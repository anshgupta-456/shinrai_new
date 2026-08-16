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

from dataclasses import dataclass
from typing import Final

from spark.common.ids import ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Bytes, Nanos
from spark.interfaces.model_manager import ResidencyState
from spark.models.manifest import ModelManifest, ResidencyClass, ResidencyTier

COMPONENT: Final = "models.residency_policy"

_NANOS_PER_SECOND: Final = 1_000_000_000

# States that must never be pressure-evicted mid-transition.
_PROTECTED_STATES: Final = frozenset(
    {
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.DRAINING,
        ResidencyState.RESERVED,
        ResidencyState.VALIDATING,
    }
)


@dataclass(frozen=True, slots=True)
class EvictionCandidate:
    """One resident considered for pressure eviction (demand make-room)."""

    digest: ModelDigest
    tier: ResidencyTier
    state: ResidencyState
    weight_bytes: Bytes
    inflight_count: int
    idle_duration_ns: Nanos
    eviction_priority: int
    minimum_residency: bool


def is_llm_resident(manifest: ModelManifest) -> bool:
    """Whether this model counts against ``max_llm_residents``.

    **Read from the declaration, never inferred** — OAD-9. Two earlier versions inferred it and
    both were correct only by coincidence of the models that existed at the time:

    * `Modality.TEXT` — an embedding model *consumes* text and declares it, so this would have
      refused the S3-M7 runner as a second LLM.
    * `Feature.CHAT` — closer, and still a routing declaration standing in for a memory-safety
      cap. A transcription model generates without holding conversational KV; a completion-only
      model may not advertise chat at all.

    The cap exists because B1 collapses the LLM tier to one engine, and what makes that
    necessary is holding KV for the life of a conversation. That is a property of the model the
    manifest should state, not one the runtime should deduce from what the model routes on.
    """
    return manifest.policy.residency_class is ResidencyClass.LLM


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
        minimum_residency: bool = False,
    ) -> bool:
        """Whether a resident model should be evicted now.

        ``inflight_count`` is checked before the tier, so no tier can evict work in progress —
        including ``COLD``, whose whole character is leaving promptly. "Promptly" means as soon
        as it is idle, never as soon as it is asked.

        ``last_idle_ns`` falls back to ``since_ns`` — the moment the model became resident —
        so a model that has never served a request still ages out. Without that fallback a
        ``WARM`` model nobody ever used would be the one thing that never left.

        ``minimum_residency`` blocks automatic idle eviction the same way PINNED does, without
        changing the declared tier (operator disable still works).
        """
        if tier is ResidencyTier.PINNED:
            return False

        if minimum_residency:
            return False

        if inflight_count > 0:
            return False

        if tier is ResidencyTier.COLD:
            return True

        idle_start = last_idle_ns if last_idle_ns is not None else since_ns
        idle_duration_ns = int(now_ns) - int(idle_start)
        return idle_duration_ns >= idle_timeout_s * _NANOS_PER_SECOND

    @staticmethod
    def eviction_blocked_reason(
        *,
        tier: ResidencyTier,
        state: ResidencyState,
        inflight_count: int,
        minimum_residency: bool,
    ) -> str | None:
        """Why a resident must not be pressure-evicted, or ``None`` if eligible."""
        if tier is ResidencyTier.PINNED:
            return "pinned"
        if minimum_residency:
            return "minimum_residency"
        if inflight_count > 0:
            return "inflight"
        if state in _PROTECTED_STATES:
            return f"state_{state.value}"
        if state is not ResidencyState.READY:
            return f"state_{state.value}"
        return None

    @staticmethod
    def pick_pressure_victims(
        candidates: tuple[EvictionCandidate, ...],
        *,
        needed_bytes: Bytes,
    ) -> tuple[ModelDigest, ...]:
        """Select idle WARM/COLD residents to free at least ``needed_bytes`` of weights.

        Ordering: lower ``eviction_priority`` first, then longer idle first. PINNED /
        inflight / transitioning / ``minimum_residency`` are skipped (caller should have
        filtered, but belt-and-suspenders).
        """
        needed = int(needed_bytes)
        if needed <= 0:
            return ()

        eligible: list[EvictionCandidate] = []
        for item in candidates:
            blocked = ResidencyPolicy.eviction_blocked_reason(
                tier=item.tier,
                state=item.state,
                inflight_count=item.inflight_count,
                minimum_residency=item.minimum_residency,
            )
            if blocked is not None:
                continue
            if item.tier is ResidencyTier.PINNED:
                continue
            eligible.append(item)

        eligible.sort(
            key=lambda c: (int(c.eviction_priority), -int(c.idle_duration_ns), str(c.digest))
        )

        chosen: list[ModelDigest] = []
        freed = 0
        for item in eligible:
            chosen.append(item.digest)
            freed += int(item.weight_bytes)
            if freed >= needed:
                break
        return tuple(chosen)
