"""HTTP classify security tests."""

from __future__ import annotations

import pytest
from sil.api.classify import handle_classify


def test_http_disabled_without_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIL_INTEL_TOKEN", raising=False)
    status, body = handle_classify(
        {
            "session": {
                "tenant_id": "t",
                "product": "corporate",
                "user_id": "u",
                "auth_scopes": [],
            },
            "ingress": {
                "message": "hi",
                "locale": "en",
                "attachments": [],
                "ui_surface": "chat",
                "mode_flags": {},
                "budget_hints": {},
            },
        },
        auth_header="Bearer x",
    )
    assert status == 401
    assert body["ok"] is False
    assert body["error"]["code"] == "sil.auth.not_configured"  # type: ignore[index]


def test_http_rejects_bad_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "secret-token-value")
    status, body = handle_classify(
        {
            "session": {
                "tenant_id": "t",
                "product": "corporate",
                "user_id": "u",
                "auth_scopes": [],
            },
            "ingress": {
                "message": "hi",
                "locale": "en",
                "attachments": [],
                "ui_surface": "chat",
                "mode_flags": {},
                "budget_hints": {},
            },
        },
        auth_header="Bearer wrong",
    )
    assert status == 401
    assert body["error"]["code"] == "sil.auth.denied"  # type: ignore[index]


def test_http_rejects_digest_smuggling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "secret-token-value")
    status, body = handle_classify(
        {
            "session": {
                "tenant_id": "t",
                "product": "corporate",
                "user_id": "u",
                "auth_scopes": [],
            },
            "ingress": {
                "message": "hi",
                "locale": "en",
                "attachments": [],
                "ui_surface": "chat",
                "mode_flags": {},
                "budget_hints": {},
            },
            "model_digest": "abc",
        },
        auth_header="Bearer secret-token-value",
    )
    assert status == 400
    assert body["error"]["code"] == "sil.intent.digest_forbidden"  # type: ignore[index]


def test_http_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "secret-token-value")
    status, body = handle_classify(
        {
            "session": {
                "tenant_id": "t",
                "product": "corporate",
                "user_id": "u",
                "auth_scopes": ["chat:write"],
            },
            "ingress": {
                "message": "Hello",
                "locale": "en",
                "attachments": [],
                "ui_surface": "chat",
                "mode_flags": {},
                "budget_hints": {},
            },
        },
        auth_header="Bearer secret-token-value",
    )
    assert status == 200
    assert body["ok"] is True
    decision = body["decision"]  # type: ignore[index]
    assert "digest" not in decision  # type: ignore[operator]
    assert decision["intent"] in {  # type: ignore[index]
        "chat",
        "unknown",
        "rag_qa",
        "summarize",
        "search",
        "tool_turn",
        "agent_plan",
        "code_assist",
        "doc_qa",
        "ocr_workflow",
        "multi_doc_reason",
    }
