"""A conversation lane that cannot answer must say so.

Workspace and semantic both return `degraded_flags` when their store fails. The conversation
lane returned a bare `ConversationWindow`, which has nowhere to carry one — so a backend outage
produced an empty window indistinguishable from a genuinely new conversation, and `recall_all`
only noticed when the store happened to be an `HttpConversationStore` that had survived long
enough to set its own flag.

That is the shape of a memory incident this project has already paid for: history silently
arrives empty and the model answers confidently from nothing rather than reporting it lost the
thread. These tests pin both halves of the fix — the raise path, and the store-agnostic read.
"""

from __future__ import annotations

from typing import Any

from sil.dto.memory import ConversationWindow, MemoryNamespace, MemoryRecallResult
from sil.memory import MemoryService

NS = MemoryNamespace(tenant_id="t1", product="corporate", user_id="u1", conversation_id="c1")


class _Raising:
    """A conversation store whose `get_window` dies before it can flag itself."""

    degraded = False

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        raise RuntimeError("sqlite is gone")

    def append_turn(self, ns: MemoryNamespace, turn: Any) -> None:
        del ns, turn

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=())


class _SelfFlagging:
    """A store that survives, degrades internally, and reports it — like the desktop store.

    Deliberately **not** an `HttpConversationStore`: the previous read was `isinstance`-gated to
    that one class, so any other store could degrade invisibly.
    """

    def __init__(self) -> None:
        self.degraded = True

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=(), summary="")

    def append_turn(self, ns: MemoryNamespace, turn: Any) -> None:
        del ns, turn

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=())


class _Healthy:
    degraded = False

    def get_window(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=(), summary="we spoke about tea")

    def append_turn(self, ns: MemoryNamespace, turn: Any) -> None:
        del ns, turn

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=())


class _Lane:
    """A workspace/semantic stand-in that always succeeds, so flags can only come from
    the conversation lane under test."""

    degraded = False

    def recall(self, ns: MemoryNamespace, **kw: Any) -> MemoryRecallResult:
        del ns, kw
        return MemoryRecallResult(blocks=(), degraded_flags=(), ok=True)


def _service(conversation: Any) -> MemoryService:
    return MemoryService(conversation=conversation, workspace=_Lane(), semantic=_Lane())


def test_a_raising_store_is_recorded_as_degraded() -> None:
    """**The gap.** The window still comes back empty — fail-soft is correct — but the service
    now knows it was a failure rather than an empty history."""
    service = _service(_Raising())

    window = service.recall_conversation(NS)

    assert window.turns == ()
    assert service.conversation_degraded is True


def test_a_raising_store_raises_the_flag_in_recall_all() -> None:
    """What the DAG handler actually reads, and therefore what reaches the run's degrade list."""
    service = _service(_Raising())

    result = service.recall_all(NS, query="tea", lanes=("conversation", "workspace", "semantic"))

    assert "memory_conversation_down" in result.degraded_flags


def test_a_self_flagging_non_http_store_is_believed() -> None:
    """The `isinstance(HttpConversationStore)` narrowing meant the desktop SQLite store could
    set `degraded` and have nobody read it."""
    service = _service(_SelfFlagging())

    result = service.recall_all(NS, query="tea", lanes=("conversation",))

    assert "memory_conversation_down" in result.degraded_flags


def test_a_healthy_store_raises_no_flag() -> None:
    """The other direction: a working lane must not be reported as degraded, or the flag stops
    meaning anything and the operator learns to ignore it."""
    service = _service(_Healthy())

    result = service.recall_all(NS, query="tea", lanes=("conversation",))

    assert service.conversation_degraded is False
    assert "memory_conversation_down" not in result.degraded_flags
    assert any("tea" in b.text for b in result.blocks), "the healthy summary still came through"


def test_the_flag_clears_once_the_store_recovers() -> None:
    """Sticky degradation would outlive the outage and misreport a recovered lane for the rest
    of the service's life."""
    service = _service(_Raising())
    service.recall_conversation(NS)
    assert service.conversation_degraded is True

    service.conversation = _Healthy()
    service.recall_conversation(NS)

    assert service.conversation_degraded is False
