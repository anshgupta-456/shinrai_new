"""S3-M7 — the dispatch registry: the scheduler looks up, it does not choose."""

from __future__ import annotations

import pytest

from spark.common.errors import ConfigurationError
from spark.interfaces.runner import ExecuteKind
from spark.scheduler.dispatch_registry import (
    DispatchRegistry,
    EmbedDispatcher,
    GenerateDispatcher,
    OcrDispatcher,
    default_registry,
)

pytestmark = pytest.mark.asyncio


async def test_each_kind_resolves_to_the_dispatcher_that_uses_its_abi_method() -> None:
    registry = default_registry()

    assert isinstance(registry.resolve(ExecuteKind.GENERATE), GenerateDispatcher)
    assert isinstance(registry.resolve(ExecuteKind.EMBED), EmbedDispatcher)
    assert isinstance(registry.resolve(ExecuteKind.OCR), OcrDispatcher)


async def test_the_ocr_dispatcher_reaches_for_execute() -> None:
    """S3-M12: text-returning kinds reuse execute — no ABI method, just a registration."""
    runner = _Runner("ocr-chunk")

    stream = OcrDispatcher().dispatch(runner, None, None)  # type: ignore[arg-type]
    collected = [item async for item in stream]

    assert runner.calls == ["execute"]
    assert collected == ["ocr-chunk"]  # type: ignore[comparison-overlap]


async def test_an_unregistered_kind_fails_closed() -> None:
    """**Not a fallback to generation, and this is the whole point of the registry.**

    Dispatching an embedding request through `execute()` is precisely the failure this exists to
    remove. Reintroducing it silently because a table entry was missing would be worse than the
    original defect — it would look configured.
    """
    registry = DispatchRegistry({ExecuteKind.GENERATE: GenerateDispatcher()})

    with pytest.raises(ConfigurationError, match="no dispatcher"):
        registry.resolve(ExecuteKind.EMBED)


async def test_a_deployment_may_register_a_narrower_set() -> None:
    """A site serving no embedding model has no reason to advertise the kind."""
    registry = DispatchRegistry({ExecuteKind.GENERATE: GenerateDispatcher()})

    assert registry.kinds() == frozenset({ExecuteKind.GENERATE})


async def test_registering_a_new_kind_requires_no_change_to_the_registry() -> None:
    """**The property that makes a future kind a registration rather than an edit.**

    `RERANK` has no dispatcher in this build. Adding one is a dict entry — no change here, and
    none in the scheduler loop, which is what "addable by registration alone" has to mean.
    """
    registry = DispatchRegistry(
        {
            ExecuteKind.GENERATE: GenerateDispatcher(),
            ExecuteKind.RERANK: GenerateDispatcher(),  # a stand-in; the mechanism is the subject
        }
    )

    assert ExecuteKind.RERANK in registry.kinds()


async def test_the_registry_copies_what_it_was_given() -> None:
    """Mutating the caller's dict after construction must not re-wire a running scheduler."""
    from spark.scheduler.dispatch_registry import Dispatcher  # noqa: PLC0415

    supplied: dict[ExecuteKind, Dispatcher] = {ExecuteKind.GENERATE: GenerateDispatcher()}
    registry = DispatchRegistry(supplied)

    supplied[ExecuteKind.EMBED] = EmbedDispatcher()

    assert ExecuteKind.EMBED not in registry.kinds()


# -- the dispatchers themselves ---------------------------------------------------------------


class _Runner:
    """A runner that records which ABI method the dispatcher reached for."""

    def __init__(self, result: object) -> None:
        self.result = result
        self.calls: list[str] = []

    def execute(self, req: object, ctx: object) -> object:
        del req, ctx
        self.calls.append("execute")
        return self._stream()

    from collections.abc import AsyncIterator  # noqa: PLC0415
    from typing import Any  # noqa: PLC0415

    async def _stream(self) -> AsyncIterator[Any]:
        yield self.result

    async def embed(self, req: object, ctx: object) -> object:
        del req, ctx
        self.calls.append("embed")
        return self.result


async def test_the_generate_dispatcher_reaches_for_execute() -> None:
    runner = _Runner("chunk")

    stream = GenerateDispatcher().dispatch(runner, None, None)  # type: ignore[arg-type]
    collected = [item async for item in stream]

    assert runner.calls == ["execute"]
    assert collected == ["chunk"]  # type: ignore[comparison-overlap]


async def test_the_embed_dispatcher_reaches_for_embed_and_yields_one_item() -> None:
    """The adaptation lives in the dispatcher.

    The runner returns the honest shape — one whole result, because the vectors do not exist
    until the forward pass completes — and the loop consumes the shape it always consumed.
    """
    runner = _Runner("vectors")

    stream = EmbedDispatcher().dispatch(runner, None, None)  # type: ignore[arg-type]
    collected = [item async for item in stream]

    assert runner.calls == ["embed"]
    assert collected == ["vectors"], "exactly one item; an embedding is not incremental"  # type: ignore[comparison-overlap]
