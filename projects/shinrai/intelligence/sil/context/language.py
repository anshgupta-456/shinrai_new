"""JA/EN language policy for context assembly (P4-M6)."""

from __future__ import annotations

import re

from sil.dto.context import LocaleCode

_JA_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def detect_message_language(text: str) -> LocaleCode:
    """Heuristic: presence of JA script → ja, else en."""
    if _JA_RE.search(text):
        return "ja"
    return "en"


def resolve_chat_locale(*, ui_locale: str, user_turn: str) -> LocaleCode:
    """
    Chat mirrors the user's message language when detectable;
    otherwise follow UI locale (existing SHINRAI language policy).
    """
    if user_turn.strip() and _JA_RE.search(user_turn):
        return "ja"
    if (
        user_turn.strip()
        and detect_message_language(user_turn) == "en"
        and any(c.isalpha() for c in user_turn)
    ):
        # Latin-only user turn → en even if UI is ja (mirror message).
        return "en"
    loc = (ui_locale or "en").lower()
    return "ja" if loc.startswith("ja") else "en"


def persona_language_instruction(locale: LocaleCode) -> str:
    if locale == "ja":
        return "応答は日本語で行ってください。敬語は文脈に合わせて適切に。"
    return "Respond in English unless the user explicitly requests otherwise."


def localize_layer_headers(locale: LocaleCode) -> dict[str, str]:
    if locale == "ja":
        return {
            "persona": "## ペルソナ",
            "policy": "## 方針フェンス",
            "workspace": "## ワークスペース記憶",
            "conversation": "## 会話",
            "summary": "## 会話要約",
            "evidence": "## 根拠",
            "tools": "## ツール結果",
            "user": "## ユーザー",
        }
    return {
        "persona": "## Persona",
        "policy": "## Policy fences",
        "workspace": "## Workspace memory",
        "conversation": "## Conversation",
        "summary": "## Conversation summary",
        "evidence": "## Evidence",
        "tools": "## Tool results",
        "user": "## User",
    }
