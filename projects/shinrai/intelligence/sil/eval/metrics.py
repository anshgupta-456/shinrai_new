"""Eval metrics aggregation (P4-M9)."""

from __future__ import annotations

from sil.eval.types import CaseResult


def aggregate_scores(results: list[CaseResult]) -> dict[str, float]:
    if not results:
        return {
            "intent_accuracy": 0.0,
            "recipe_compile_rate": 0.0,
            "citation_pass_rate": 0.0,
            "tool_mint_rate": 0.0,
            "overall_pass_rate": 0.0,
        }

    def _rate(suite: str, key: str = "pass") -> float:
        subset = [r for r in results if r.suite == suite]
        if not subset:
            return 1.0  # vacant suite does not drag
        if key == "pass":
            return sum(1 for r in subset if r.passed) / len(subset)
        vals = [r.scores.get(key, 0.0) for r in subset]
        return sum(vals) / len(vals) if vals else 0.0

    intent_cases = [r for r in results if r.suite in {"chat", "intent", "rag", "tool"}]
    intent_hits = sum(1 for r in intent_cases if r.scores.get("intent_ok", 0.0) >= 1.0)
    intent_acc = intent_hits / len(intent_cases) if intent_cases else 1.0

    compile_cases = [r for r in results if "recipe_ok" in r.scores]
    compile_rate = (
        sum(r.scores["recipe_ok"] for r in compile_cases) / len(compile_cases)
        if compile_cases
        else 1.0
    )

    cite_cases = [r for r in results if r.suite == "rag"]
    cite_rate = (
        sum(1 for r in cite_cases if r.passed) / len(cite_cases) if cite_cases else 1.0
    )

    tool_cases = [r for r in results if r.suite == "tool"]
    tool_rate = (
        sum(1 for r in tool_cases if r.passed) / len(tool_cases) if tool_cases else 1.0
    )

    overall = sum(1 for r in results if r.passed) / len(results)
    return {
        "intent_accuracy": intent_acc,
        "recipe_compile_rate": compile_rate,
        "citation_pass_rate": cite_rate,
        "tool_mint_rate": tool_rate,
        "overall_pass_rate": overall,
    }
