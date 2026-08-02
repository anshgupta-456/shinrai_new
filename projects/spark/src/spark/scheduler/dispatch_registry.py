"""How an admitted request reaches its runner — one extension point, resolved by lookup.

## The problem this exists to solve

The scheduler used to dispatch every admitted request through ``runner.execute()``. That is
correct for generation and only for generation: an embedding runner's ``execute`` refuses, because
an embedding has nothing to stream and ``Chunk`` describes streamed text. So the first non-LLM
kind would have reached the scheduler and died there.

The three ways through that were available were each worse than this one. Branching on
``req.payload.kind`` in the loop would put model-kind knowledge in the control plane — the thing
`test_no_model_specific_logic.py` exists to prevent, one layer up. Letting a route call the runner
directly would bypass admission, and *"a route that bypasses admission is a route that can exhaust
the machine"*.

## What the scheduler does instead

**It looks up. It does not choose.**

    dispatcher = registry.resolve(req.payload.kind)
    stream = dispatcher.dispatch(handle.runner, req.payload, req.ctx)

There is no ``match`` on ``ExecuteKind``, no family test, no modality test. The scheduler keeps
every responsibility it had — admission, ordering, budgeting, residency, fairness, accounting —
and gains no knowledge of what a model does.

This is the same mechanism as :func:`spark.memory.cost.resolve_cost_model` and the plugin
registry: a closed vocabulary, a table, and a lookup. A future ``OCR`` or ``TRANSCRIBE`` kind
becomes reachable by **registering a dispatcher**, with no change here and none in the loop.

``RERANK`` is that claim, collected. S3-M8 added it as one class and one dict entry below;
``scheduler/loop.py`` was not edited, and neither was anything else in this module beyond those
two additions and one word in the ``ExecutionResult`` union.

## Why every dispatcher yields a stream

Generation is naturally a stream and embedding is naturally one value. Rather than teach the
completion registry two shapes, an embedding is yielded as a **single-item stream** — so
everything downstream of dispatch (the wrapper that releases the session, the registry that
hands the result to a waiting route) stays exactly as it was and knows nothing about kinds.

The route that asked for a kind is the one place that narrows the result, which is correct: it
asked for embeddings, so it knows it will get one.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Final, Protocol

from spark.common.context import RequestContext
from spark.common.errors import ConfigurationError
from spark.interfaces.runner import (
    Chunk,
    EmbeddingResult,
    ExecuteKind,
    ExecuteRequest,
    ModelRunner,
    RerankResult,
)

COMPONENT: Final = "scheduler.dispatch_registry"

type ExecutionResult = Chunk | EmbeddingResult | RerankResult
"""What a dispatched request yields.

A union rather than a common base class: `Chunk`, `EmbeddingResult` and `RerankResult` have
nothing in common except being results, and inventing a shared ancestor to express that would put
a type in the frozen ABI whose only purpose is to satisfy a signature here.

**Widening it is what a new kind costs, and the cost is one word.** Nothing between the dispatcher
and the route narrows this union — the loop, the wrapper and the completion registry carry it
opaquely — so a member added here changes no behaviour anywhere. The route that asked for a kind
is the only place that narrows, which is correct: it asked.
"""


class Dispatcher(Protocol):
    """Turns an admitted request into a stream of results, using the ABI method its kind needs."""

    def dispatch(
        self, runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        """Not ``async def``: the iterator is returned directly, so the caller can attach to the
        stream and close it in a ``finally`` without first awaiting a coroutine that has already
        begun work. That is the same reason ``ModelRunner.execute`` is not ``async def``, and
        keeping the shapes identical is what lets the loop treat both the same.
        """
        ...


class GenerateDispatcher:
    """``ExecuteKind.GENERATE`` → :meth:`ModelRunner.execute`.

    A pass-through, and deliberately so: this is the behaviour the loop had inline, moved behind
    the seam unchanged. If generation had needed adapting to fit the registry, the registry would
    have been the wrong shape.
    """

    def dispatch(
        self, runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        return runner.execute(req, ctx)


class EmbedDispatcher:
    """``ExecuteKind.EMBED`` → :meth:`ModelRunner.embed`, yielded as one item.

    The adaptation lives here rather than in the runner or the loop. The runner returns the
    honest shape — one whole :class:`EmbeddingResult`, because the vectors do not exist until the
    forward pass completes — and the loop consumes the shape it already consumed. A dispatcher is
    exactly the place a mismatch between those two belongs.
    """

    def dispatch(
        self, runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        return self._one(runner, req, ctx)

    @staticmethod
    async def _one(
        runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        yield await runner.embed(req, ctx)


class RerankDispatcher:
    """``ExecuteKind.RERANK`` → :meth:`ModelRunner.rerank`, yielded as one item.

    Identical in shape to :class:`EmbedDispatcher`, and that similarity is the S3-M8 result rather
    than a duplication to be factored away. The second non-generative kind needed **a class and a
    dict entry** — no change to the loop, the wrapper, the completion registry, admission, the
    queues or the router — which is what "addable by registration alone" had to mean and what
    S3-M7 could only promise.

    The two are not merged behind a shared "one-shot dispatcher" generic because the thing that
    differs is the ABI method each reaches for, and a generic parameterised by a method name would
    replace a lookup the type checker verifies with a string the type checker cannot.
    """

    def dispatch(
        self, runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        return self._one(runner, req, ctx)

    @staticmethod
    async def _one(
        runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        yield await runner.rerank(req, ctx)


class OcrDispatcher:
    """``ExecuteKind.OCR`` → :meth:`ModelRunner.execute`.

    OCR returns text, so it reuses the generative ABI surface rather than adding a fourth method.
    That is the S3-M12 proof: a text-returning kind is a registration entry, not an ABI bump.
    Structurally identical to :class:`GenerateDispatcher` on purpose — the kind is what differs.
    """

    def dispatch(
        self, runner: ModelRunner, req: ExecuteRequest, ctx: RequestContext
    ) -> AsyncIterator[ExecutionResult]:
        return runner.execute(req, ctx)


class DispatchRegistry:
    """The table the scheduler looks in. Injected, never imported by the loop.

    Constructed at the composition root, like every other registry: a loop that built its own
    would decide which kinds this deployment serves, which is a wiring decision and not a
    scheduling one.
    """

    __slots__ = ("_by_kind",)

    def __init__(self, dispatchers: dict[ExecuteKind, Dispatcher]) -> None:
        self._by_kind = dict(dispatchers)

    def resolve(self, kind: ExecuteKind) -> Dispatcher:
        """The dispatcher for this kind.

        **Fails closed.** A kind with no registered dispatcher is a `ConfigurationError`, not a
        fallback to generation: dispatching an embedding request through ``execute`` is precisely
        the failure this registry was introduced to remove, and silently reintroducing it because
        a table entry was missing would be worse than the original — it would look configured.
        """
        dispatcher = self._by_kind.get(kind)
        if dispatcher is None:
            raise ConfigurationError(
                f"no dispatcher is registered for {kind.value}; "
                "a kind the deployment cannot serve must be refused, not guessed at"
            )
        return dispatcher

    def kinds(self) -> frozenset[ExecuteKind]:
        """What this deployment can dispatch. For diagnostics and for admission's honesty."""
        return frozenset(self._by_kind)


def default_registry() -> DispatchRegistry:
    """Every kind this build knows how to dispatch.

    A function rather than a module constant so the composition root can build a narrower one —
    a deployment serving no embedding model has no reason to advertise the kind, and
    :meth:`DispatchRegistry.resolve` failing closed is what makes that a real refusal.
    """
    return DispatchRegistry(
        {
            ExecuteKind.GENERATE: GenerateDispatcher(),
            ExecuteKind.EMBED: EmbedDispatcher(),
            ExecuteKind.RERANK: RerankDispatcher(),
            ExecuteKind.OCR: OcrDispatcher(),
        }
    )


__all__ = [
    "DispatchRegistry",
    "Dispatcher",
    "EmbedDispatcher",
    "ExecutionResult",
    "GenerateDispatcher",
    "OcrDispatcher",
    "RerankDispatcher",
    "default_registry",
]
