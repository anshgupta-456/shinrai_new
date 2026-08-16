"""Edu ⊥ Corp tool walls."""

from __future__ import annotations

import pytest
from sil.dto.tools import ToolCall, ToolSession
from sil.errors import ValidationError
from sil.tools import ToolRouter, product_allowlist


def test_education_cannot_mint_email() -> None:
    router = ToolRouter()
    allow = product_allowlist("education")
    assert "shinrai_send_email" not in allow
    with pytest.raises(ValidationError) as ei:
        router.invoke(
            ToolCall(name="shinrai_send_email", args={}, tool_class="mint"),
            session=ToolSession("t", "education", "u", "r"),
            allowlist=allow + ("shinrai_send_email",),  # model tries to add
        )
    assert ei.value.code in {"sil.tools.product_wall", "sil.tools.not_allowlisted"}


def test_corporate_has_email_mint() -> None:
    assert "shinrai_send_email" in product_allowlist("corporate")


def test_education_can_grade_draft() -> None:
    router = ToolRouter()
    result = router.invoke(
        ToolCall(name="shinrai_grading_draft", args={"score": 80}, tool_class="mint"),
        session=ToolSession("t", "education", "u", "r"),
        allowlist=product_allowlist("education"),
    )
    assert result.ok
    assert result.draft is not None


def test_factory_read_only_wall() -> None:
    router = ToolRouter()
    with pytest.raises(ValidationError):
        router.invoke(
            ToolCall(name="shinrai_grading_draft", args={}, tool_class="mint"),
            session=ToolSession("t", "factory", "u", "r"),
            allowlist=("shinrai_grading_draft",),
        )
