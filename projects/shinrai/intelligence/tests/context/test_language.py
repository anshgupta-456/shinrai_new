"""JA/EN language policy tests."""

from __future__ import annotations

from sil.context import assemble_context, resolve_chat_locale
from sil.context.language import persona_language_instruction
from sil.dto.context import ContextParts, ContextPolicy, TokenBudget


def test_resolve_mirrors_japanese_message() -> None:
    assert resolve_chat_locale(ui_locale="en", user_turn="会議の要約をお願いします") == "ja"


def test_resolve_mirrors_english_message_over_ja_ui() -> None:
    assert resolve_chat_locale(ui_locale="ja", user_turn="Please summarize the meeting") == "en"


def test_assemble_ja_headers_and_instruction() -> None:
    parts = ContextParts(
        persona="SHINRAI",
        workspace_memory="",
        conversation_window=(),
        evidence=(),
        tool_results=(),
        user_turn="今日の予定は？",
    )
    assembled = assemble_context(
        parts,
        TokenBudget(max_tokens=2000),
        ContextPolicy(citation_required=False, locale="en", product="corporate"),
    )
    assert assembled.locale == "ja"
    assert "ペルソナ" in assembled.text or "ユーザー" in assembled.text
    assert persona_language_instruction("ja") in assembled.text


def test_assemble_en_headers() -> None:
    parts = ContextParts(
        persona="SHINRAI",
        workspace_memory="",
        conversation_window=(),
        evidence=(),
        tool_results=(),
        user_turn="What is on my calendar today?",
    )
    assembled = assemble_context(
        parts,
        TokenBudget(max_tokens=2000),
        ContextPolicy(citation_required=False, locale="ja", product="corporate"),
    )
    assert assembled.locale == "en"
    assert "## Persona" in assembled.text or "## User" in assembled.text
