"""Mutation-proof: mint ≠ send/land."""

from __future__ import annotations

import pytest
from sil.dto.tools import ToolCall, ToolSession
from sil.errors import ValidationError
from sil.exec import Executor
from sil.exec.retries import should_retry
from sil.runstore import InMemoryRunStore
from sil.tools import MintAdapter, ToolRouter

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node


def _session(product: str = "corporate") -> ToolSession:
    return ToolSession(tenant_id="t1", product=product, user_id="u1", run_id="r1")


def test_mint_returns_draft_never_lands() -> None:
    mint = MintAdapter(endpoint="")  # stub mint
    router = ToolRouter(mint=mint)
    result = router.invoke_mint(
        ToolCall(name="shinrai_send_email", args={"to": "a@b.c", "body": "hi"}, tool_class="mint"),
        session=_session(),
        allowlist=("shinrai_send_email",),
    )
    assert result.ok
    assert result.draft is not None
    assert result.draft.draft_id.startswith("draft-")
    assert "token" not in result.raw_meta
    assert "signature" not in result.raw_meta
    with pytest.raises(ValidationError) as ei:
        mint.land(result.draft.draft_id)
    assert ei.value.code == "sil.tools.land_forbidden"
    assert mint._land_attempts == 1


def test_mint_endpoint_cannot_be_approve_url() -> None:
    with pytest.raises(ValidationError):
        MintAdapter(endpoint="http://core/agent/approve").invoke(
            ToolCall(name="shinrai_send_email", args={}, tool_class="mint"),
            session=_session(),
        )


def test_mint_no_auto_retry_policy() -> None:
    d = should_retry("tool.invoke", attempt=1, http_status=500, mint_tool=True)
    assert d.retry is False


def test_executor_emits_approval_draft_event() -> None:
    store = InMemoryRunStore()
    dag = make_dag(
        make_node(
            "tools",
            "tool.invoke",
            inputs={
                "allowlist": ["shinrai_send_email"],
                "calls": [
                    {
                        "name": "shinrai_send_email",
                        "args": {"to": "x@y.z", "subject": "s", "body": "b"},
                    }
                ],
            },
        ),
    )
    state = store.create(fresh_state("run-mint"))
    out = Executor(store=store).run(dag, state)
    assert out.status == "completed"
    drafts = out.node_results["tools"].output["approval_drafts"]
    assert len(drafts) == 1
    assert "draft_id" in drafts[0]
    assert any(e.get("type") == "approval_draft" for e in out.events)
