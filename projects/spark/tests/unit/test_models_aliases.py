"""The alias table: atomic flips, and a rollback that is not a toggle.

The step-11 gate asks for two properties — *the flip is atomic and reversible* — and both are
easy to have in the happy path and lose under contention. So the tests here are mostly about
two writers: what a reader sees while a flip is in progress, and what the loser of a race is
told. A last-writer-wins alias table passes every single-threaded test in this file.
"""

from __future__ import annotations

import asyncio

import pytest

from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err, Ok, is_err, unwrap
from spark.models.aliases import ABSENT_FENCE, InMemoryAliasTable
from spark.observability.metrics import NullMetricsSink

ALIAS = ModelAlias("shinrai-genius")
OTHER_ALIAS = ModelAlias("shinrai-embed")
V1 = ModelDigest("sha256:" + "11" * 32)
V2 = ModelDigest("sha256:" + "22" * 32)
V3 = ModelDigest("sha256:" + "33" * 32)


def table() -> InMemoryAliasTable:
    return InMemoryAliasTable(NullMetricsSink())


async def bind(aliases: InMemoryAliasTable, alias: ModelAlias, digest: ModelDigest) -> None:
    """Bind through the real compare-and-swap, using the fence the table reports."""
    outcome = await aliases.flip(alias, digest, fence=aliases.fence(alias))
    assert isinstance(outcome, Ok)


# -- binding -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_unbound_alias_resolves_to_nothing() -> None:
    """An error rather than a default model. A router that silently substituted something
    would answer a request for a model this node does not have."""
    aliases = table()

    outcome = await aliases.resolve(ALIAS)

    assert isinstance(outcome, Err)
    assert outcome.error.alias == ALIAS


@pytest.mark.asyncio
async def test_creating_an_alias_uses_the_absent_fence() -> None:
    """Creation and replacement are the same operation, so two operators creating the same
    alias for different digests is a race the table can still catch."""
    aliases = table()

    assert aliases.fence(ALIAS) == ABSENT_FENCE
    assert isinstance(await aliases.flip(ALIAS, V1, fence=ABSENT_FENCE), Ok)
    assert unwrap(await aliases.resolve(ALIAS)) == V1
    assert aliases.fence(ALIAS) == 1


@pytest.mark.asyncio
async def test_a_flip_moves_the_pointer_and_advances_the_fence() -> None:
    aliases = table()
    await bind(aliases, ALIAS, V1)

    assert isinstance(await aliases.flip(ALIAS, V2, fence=1), Ok)

    binding = aliases.binding(ALIAS)
    assert binding is not None
    assert binding.digest == V2
    assert binding.previous == V1
    assert binding.fence == 2


@pytest.mark.asyncio
async def test_rebinding_to_the_same_digest_does_not_advance_the_fence() -> None:
    """An idempotent promotion is a normal thing for a reconciliation loop to attempt, and
    advancing the fence would invalidate every cached runner handle to record that nothing
    changed."""
    aliases = table()
    await bind(aliases, ALIAS, V1)

    assert isinstance(await aliases.flip(ALIAS, V1, fence=1), Ok)
    assert aliases.fence(ALIAS) == 1


@pytest.mark.asyncio
async def test_a_negative_fence_is_a_programming_error_not_a_conflict() -> None:
    """Raised, not returned. A caller presenting a negative fence has computed it wrongly,
    and reporting that as a lost race would hide the bug behind a retry."""
    aliases = table()

    with pytest.raises(Exception, match="fence"):
        await aliases.flip(ALIAS, V1, fence=-1)


# -- the race ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_stale_fence_loses_and_is_told_what_it_lost_to() -> None:
    """The whole reason the fence exists. Two operators promoting different versions is the
    moment supervision is thinnest, and last-writer-wins would settle it silently in favour
    of whoever was slower."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    stale = aliases.fence(ALIAS)
    assert isinstance(await aliases.flip(ALIAS, V2, fence=stale), Ok)

    outcome = await aliases.flip(ALIAS, V3, fence=stale)

    assert isinstance(outcome, Err)
    assert outcome.error.expected_fence == stale
    assert outcome.error.actual_fence == 2
    assert unwrap(await aliases.resolve(ALIAS)) == V2


@pytest.mark.asyncio
async def test_only_one_of_two_concurrent_flips_on_the_same_fence_wins() -> None:
    """Both hold the same fence, so exactly one may land. If both succeeded, one operator's
    promotion would be silently discarded — and they would have no way to know."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    fence = aliases.fence(ALIAS)

    outcomes = await asyncio.gather(
        aliases.flip(ALIAS, V2, fence=fence),
        aliases.flip(ALIAS, V3, fence=fence),
    )

    assert sum(1 for outcome in outcomes if isinstance(outcome, Ok)) == 1
    assert sum(1 for outcome in outcomes if is_err(outcome)) == 1
    assert unwrap(await aliases.resolve(ALIAS)) in (V2, V3)
    assert aliases.fence(ALIAS) == fence + 1


@pytest.mark.asyncio
async def test_a_reader_never_observes_an_unbound_alias_during_a_flip() -> None:
    """Atomicity, stated as the thing a client would notice.

    There must be no instant at which a live alias resolves to nothing, because that instant
    is a 503 for a model that is loaded, healthy and serving. A hundred interleaved reads
    against a flip must every one of them see a digest.
    """
    aliases = table()
    await bind(aliases, ALIAS, V1)
    seen: list[ModelDigest] = []

    async def read_continuously() -> None:
        for _ in range(100):
            outcome = await aliases.resolve(ALIAS)
            assert isinstance(outcome, Ok), "an alias resolved to nothing mid-flip"
            seen.append(outcome.value)
            await asyncio.sleep(0)

    reader = asyncio.ensure_future(read_continuously())
    await asyncio.sleep(0)
    await aliases.flip(ALIAS, V2, fence=aliases.fence(ALIAS))
    await reader

    assert set(seen) <= {V1, V2}
    assert seen[-1] == V2


# -- rollback ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollback_restores_the_previous_digest() -> None:
    aliases = table()
    await bind(aliases, ALIAS, V1)
    await aliases.flip(ALIAS, V2, fence=aliases.fence(ALIAS))

    assert unwrap(await aliases.rollback(ALIAS)) == V1
    assert unwrap(await aliases.resolve(ALIAS)) == V1


@pytest.mark.asyncio
async def test_rollback_advances_the_fence_rather_than_restoring_the_old_one() -> None:
    """The fence is monotonic. Restoring the previous value would make a handle minted
    before the promotion look current again, and it points at a runner that has since been
    through a residency generation."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    await aliases.flip(ALIAS, V2, fence=1)

    await aliases.rollback(ALIAS)

    assert aliases.fence(ALIAS) == 3


@pytest.mark.asyncio
async def test_rollback_is_one_step_and_consumes_its_history() -> None:
    """Deliberately not a toggle.

    An operator who rolls back twice under pressure must not land back on the release they
    were escaping. Going forward again is still possible — it just has to be a flip named
    explicitly, rather than a repeat of the same keystroke.
    """
    aliases = table()
    await bind(aliases, ALIAS, V1)
    await aliases.flip(ALIAS, V2, fence=1)
    assert unwrap(await aliases.rollback(ALIAS)) == V1

    second = await aliases.rollback(ALIAS)

    assert isinstance(second, Err)
    assert unwrap(await aliases.resolve(ALIAS)) == V1


@pytest.mark.asyncio
async def test_a_freshly_created_alias_has_nothing_to_roll_back_to() -> None:
    aliases = table()
    await bind(aliases, ALIAS, V1)

    assert isinstance(await aliases.rollback(ALIAS), Err)


@pytest.mark.asyncio
async def test_rollback_of_an_unknown_alias_is_refused() -> None:
    assert isinstance(await table().rollback(ALIAS), Err)


# -- retirement and inspection -------------------------------------------------------------


@pytest.mark.asyncio
async def test_unbinding_removes_the_alias_and_resets_its_fence() -> None:
    aliases = table()
    await bind(aliases, ALIAS, V1)

    assert unwrap(await aliases.unbind(ALIAS)) == V1
    assert isinstance(await aliases.resolve(ALIAS), Err)
    assert aliases.fence(ALIAS) == ABSENT_FENCE


@pytest.mark.asyncio
async def test_unbinding_an_unknown_alias_is_refused_rather_than_ignored() -> None:
    assert isinstance(await table().unbind(ALIAS), Err)


@pytest.mark.asyncio
async def test_bound_digests_are_reported_for_eviction_decisions() -> None:
    """Residency asks this to answer the question that decides eviction: is anything still
    pointing at this model? A digest no alias resolves to can be unloaded unnoticed."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    await bind(aliases, OTHER_ALIAS, V2)

    assert aliases.digests() == frozenset({V1, V2})
    assert aliases.aliases() == (OTHER_ALIAS, ALIAS)
    assert len(aliases) == 2


@pytest.mark.asyncio
async def test_two_aliases_may_point_at_the_same_digest() -> None:
    """A single loaded model serving two names is the normal state during a rename, and
    costs nothing: residency is keyed by digest, not by alias."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    await bind(aliases, OTHER_ALIAS, V1)

    assert aliases.digests() == frozenset({V1})


@pytest.mark.asyncio
async def test_a_binding_is_immutable_so_a_reader_holding_one_is_unaffected() -> None:
    """The mechanism behind atomicity: a flip replaces the value rather than mutating it."""
    aliases = table()
    await bind(aliases, ALIAS, V1)
    held = aliases.binding(ALIAS)
    assert held is not None

    await aliases.flip(ALIAS, V2, fence=1)

    assert held.digest == V1
    with pytest.raises(AttributeError):
        held.digest = V2  # type: ignore[misc]
