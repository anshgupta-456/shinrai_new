"""Model cannot escalate allowlist beyond product wall."""

from __future__ import annotations

import pytest
from sil.dto.tools import ToolCall, ToolSession
from sil.errors import ValidationError
from sil.tools import ToolRouter, intersect_allowlist, product_allowlist
from sil.tools.allowlists import assert_safe_tool_name


def test_intersect_drops_escalation() -> None:
    # Model requests corp email on education product → dropped from effective set
    effective = intersect_allowlist("education", ["shinrai_send_email", "shinrai_files_read"])
    assert "shinrai_send_email" not in effective
    assert "shinrai_files_read" in effective


def test_router_rejects_non_allowlisted_even_if_known() -> None:
    router = ToolRouter()
    # Corporate product but node allowlist omits email
    with pytest.raises(ValidationError) as ei:
        router.invoke(
            ToolCall(name="shinrai_send_email", args={}, tool_class="mint"),
            session=ToolSession("t", "corporate", "u", "r"),
            allowlist=("shinrai_files_read",),
        )
    assert ei.value.code == "sil.tools.not_allowlisted"


def test_forbidden_land_names() -> None:
    with pytest.raises(ValidationError) as ei:
        assert_safe_tool_name("shinrai_approve")
    assert ei.value.code == "sil.tools.forbidden"


def test_session_smuggle_rejected() -> None:
    router = ToolRouter()
    with pytest.raises(ValidationError) as ei:
        router.invoke(
            ToolCall(
                name="shinrai_files_read",
                args={"tenant_id": "other"},
                tool_class="read",
            ),
            session=ToolSession("t", "corporate", "u", "r"),
            allowlist=product_allowlist("corporate"),
        )
    assert ei.value.code == "sil.tools.session_smuggle"


def test_read_result_is_fenced() -> None:
    from sil.context.fences import UNTRUSTED_OPEN

    router = ToolRouter()
    result = router.invoke_read(
        ToolCall(name="shinrai_files_read", args={"path": "a"}, tool_class="read"),
        session=ToolSession("t", "corporate", "u", "r"),
        allowlist=product_allowlist("corporate"),
    )
    assert result.ok
    assert UNTRUSTED_OPEN in result.fenced_payload
