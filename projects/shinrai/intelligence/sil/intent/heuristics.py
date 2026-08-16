"""Heuristic signals — Conductor-style OR-bias for web/ground + light intent."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sil.dto.request import AnalyzedRequest
from sil.intent.rules import PartialIntent


@dataclass(frozen=True, slots=True)
class HeuristicSignals:
    web: bool
    ground: bool
    partial: PartialIntent | None


def web_ground(req: AnalyzedRequest) -> HeuristicSignals:
    """HeuristicSignals.web_ground — never drops true signals under OR-bias."""
    msg = req.message
    web = _detect_web(msg) or (req.features.mode_flags.web_enabled is True)
    ground = _detect_ground(msg) or (req.features.mode_flags.ground_enabled is True)
    partial = _detect_intent_partial(req)
    return HeuristicSignals(web=web, ground=ground, partial=partial)


def _detect_web(message: str) -> bool:
    m = message.lower()
    if re.search(r"\b(search|google|look up|browse|online|internet|web)\b", m):
        return True
    if re.search(r"検索|調べ|ネット|オンライン|ウェブ", message):
        return True
    if re.search(
        r"\b(latest|current|today|todays|right now|live|breaking|news|stock|"
        r"stocks|price|prices|weather|exchange rate|forecast|score|release|"
        r"released|version|recent)\b",
        m,
    ):
        return True
    return bool(re.search(r"最新|現在|今日|ニュース|株価|為替|天気|相場|レート", message))


def _detect_ground(message: str) -> bool:
    m = message.lower()
    if re.search(
        r"\b(summarize|summary|explain|search|find|cite|citation|source|sources|"
        r"document|file|pdf|contract|knowledge|brain|evidence|grounded|reference)\b",
        m,
    ):
        return True
    return bool(
        re.search(
            r"要約|説明|検索|探し|根拠|出典|引用|文書|資料|ファイル|契約|知識|"
            r"ナレッジ|ブレイン",
            message,
        )
    )


def _detect_intent_partial(req: AnalyzedRequest) -> PartialIntent | None:
    msg = req.message
    lower = msg.lower()

    if re.search(r"\b(plan|roadmap|multi-?step|まず計画|計画して|手順)\b", lower) or re.search(
        r"計画して|手順を|まず.*計画", msg
    ):
        return PartialIntent(
            intent="agent_plan",
            confidence=0.7,
            evidence_tags=("heuristic:plan_verbs",),
        )

    if re.search(
        r"\b(send email|reply|calendar|schedule|meeting|approve|draft)\b", lower
    ) or re.search(r"メール|返信|予定|会議|承認|下書き", msg):
        return PartialIntent(
            intent="tool_turn",
            confidence=0.72,
            evidence_tags=("heuristic:tool_verbs",),
        )

    if re.search(r"```|def |class |function |import |console\.log", msg):
        return PartialIntent(
            intent="code_assist",
            confidence=0.75,
            evidence_tags=("heuristic:code_fence",),
        )

    if re.search(r"\b(summarize|summary|tl;dr)\b", lower) or re.search(
        r"まとめ|要約して|要約", msg
    ):
        return PartialIntent(
            intent="summarize",
            confidence=0.72,
            evidence_tags=("heuristic:summarize",),
        )

    if re.search(r"\b(find|search for|look for)\b", lower) or re.search(r"探して|検索して", msg):
        return PartialIntent(
            intent="search",
            confidence=0.7,
            evidence_tags=("heuristic:search",),
        )

    if _detect_ground(msg) and not req.features.has_attachment:
        return PartialIntent(
            intent="rag_qa",
            confidence=0.68,
            evidence_tags=("heuristic:knowledge",),
        )

    if not req.message.strip():
        return PartialIntent(
            intent="unknown",
            confidence=0.99,
            evidence_tags=("heuristic:empty",),
        )

    return PartialIntent(
        intent="chat",
        confidence=0.55,
        evidence_tags=("heuristic:default_chat",),
    )
