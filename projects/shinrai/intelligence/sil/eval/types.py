"""Eval DTOs (P4-M9)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class EvalCase:
    id: str
    suite: str  # chat | rag | tool | intent
    message: str
    locale: str = "en"
    ui_surface: str = "chat"
    product: str = "corporate"
    attachments: tuple[dict[str, Any], ...] = ()
    expect: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CaseResult:
    case_id: str
    suite: str
    passed: bool
    scores: dict[str, float]
    detail: str = ""
    actual: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvalReport:
    profile: str
    results: tuple[CaseResult, ...]
    scores: dict[str, float]
    baseline_delta: dict[str, float]
    regressions: tuple[str, ...]
    ok: bool
    free_form_still_blocked: bool = True
