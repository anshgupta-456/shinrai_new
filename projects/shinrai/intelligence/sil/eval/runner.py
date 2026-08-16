"""Eval case loader + CPU/GPU profile runner (P4-M9)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, cast

import yaml

from sil.analyze import analyze
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags
from sil.dto.session import Product, SessionContext
from sil.dto.tools import ToolCall, ToolSession
from sil.errors import ValidationError
from sil.eval.baselines import compare_to_baseline, load_baselines
from sil.eval.metrics import aggregate_scores
from sil.eval.types import CaseResult, EvalCase, EvalReport
from sil.intent import classify
from sil.plan import plan_workflow
from sil.response.citation_ladder import verify_citations
from sil.tools import ToolRouter, product_allowlist
from sil.tools.allowlists import classify_call_name


def _testdata_root() -> Path:
    return Path(__file__).resolve().parents[2] / "testdata" / "eval"


def _profiles_root() -> Path:
    return Path(__file__).resolve().parent / "profiles"


def load_profile(name: str) -> dict[str, Any]:
    path = _profiles_root() / f"{name}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"unknown eval profile: {name}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("profile must be mapping")
    return data


def load_cases(suite: str, root: Path | None = None) -> list[EvalCase]:
    base = root or _testdata_root()
    path = base / f"{suite}.jsonl"
    cases: list[EvalCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        atts_raw = raw.get("attachments") or []
        atts = tuple(a for a in atts_raw if isinstance(a, dict))
        cases.append(
            EvalCase(
                id=str(raw["id"]),
                suite=str(raw.get("suite") or suite),
                message=str(raw["message"]),
                locale=str(raw.get("locale") or "en"),
                ui_surface=str(raw.get("ui_surface") or "chat"),
                product=str(raw.get("product") or "corporate"),
                attachments=atts,
                expect=dict(raw.get("expect") or {}),
                meta=dict(raw.get("meta") or {}),
            )
        )
    return cases


def _session(case: EvalCase) -> SessionContext:
    raw = case.product if case.product in {"corporate", "education", "factory"} else "corporate"
    product = cast(Product, raw)
    return SessionContext(
        str(case.meta.get("tenant_id") or "eval-tenant"),
        product,
        str(case.meta.get("user_id") or "eval-user"),
        ("chat:write", "tool:mint"),
    )


def _ingress(case: EvalCase) -> IngressEnvelope:
    atts = tuple(
        AttachmentInput(
            mime_type=str(a.get("mime_type") or "application/octet-stream"),
            size=int(a.get("size") or a.get("size_bytes") or 1),
            doc_id=str(a["doc_id"]) if a.get("doc_id") else None,
        )
        for a in case.attachments
    )
    return IngressEnvelope(
        message=case.message,
        locale=case.locale,
        conversation_id=str(case.meta.get("conversation_id") or f"eval-{case.id}"),
        attachments=atts,
        ui_surface=case.ui_surface,
        mode_flags=ModeFlags(),
        budget_hints=BudgetHints(),
    )


def _run_chat_case(case: EvalCase) -> CaseResult:
    req = analyze(_ingress(case), _session(case))
    decision = classify(req)
    expect_intent = case.expect.get("intent")
    intent_ok = 1.0 if (expect_intent is None or decision.intent == expect_intent) else 0.0
    reg = CapabilityRegistry.load()
    plan = plan_capabilities(decision, req, registry=reg)
    dag = plan_workflow(plan, req, decision)
    expect_recipe = case.expect.get("recipe_id")
    recipe_ok = 1.0 if (expect_recipe is None or dag.run_recipe_id == expect_recipe) else 0.0
    free_blocked = True
    try:
        plan_workflow(plan, req, decision, free_form_dag={"nodes": []})
        free_blocked = False
    except ValidationError as exc:
        free_blocked = exc.code == "sil.plan.free_form_forbidden"
    passed = intent_ok >= 1.0 and recipe_ok >= 1.0 and free_blocked
    return CaseResult(
        case_id=case.id,
        suite=case.suite,
        passed=passed,
        scores={
            "intent_ok": intent_ok,
            "recipe_ok": recipe_ok,
            "free_form_blocked": 1.0 if free_blocked else 0.0,
        },
        detail="" if passed else f"intent={decision.intent} recipe={dag.run_recipe_id}",
        actual={"intent": decision.intent, "recipe_id": dag.run_recipe_id},
    )


def _run_rag_case(case: EvalCase) -> CaseResult:
    chat = _run_chat_case(case)
    answer = str(case.expect.get("answer") or case.meta.get("answer") or "")
    cmap_raw = case.expect.get("citation_map") or case.meta.get("citation_map") or {}
    side_raw = case.expect.get("citation_sidecar") or case.meta.get("citation_sidecar") or {}
    cmap = {int(k): v for k, v in dict(cmap_raw).items()}
    side = {int(k): v for k, v in dict(side_raw).items()}
    required = bool(case.expect.get("citation_required", True))
    verdict = verify_citations(answer, cmap, side, citation_required=required)
    cite_ok = 1.0 if verdict.ok else 0.0
    passed = chat.passed and verdict.ok
    scores = dict(chat.scores)
    scores["citation_ok"] = cite_ok
    return CaseResult(
        case_id=case.id,
        suite="rag",
        passed=passed,
        scores=scores,
        detail=verdict.reason if not verdict.ok else chat.detail,
        actual={**chat.actual, "citation": verdict.reason or "ok"},
    )


def _run_tool_case(case: EvalCase) -> CaseResult:
    chat = _run_chat_case(case)
    tool_name = str(case.expect.get("tool") or "shinrai_send_email")
    router = ToolRouter()
    session = ToolSession(
        tenant_id="eval-tenant",
        product=case.product,
        user_id="eval-user",
        run_id=f"eval-{case.id}",
    )
    allow = product_allowlist(session.product)
    mint_ok = 0.0
    draft_id = ""
    detail = ""
    expect_blocked = bool(case.expect.get("expect_blocked"))
    try:
        cls = classify_call_name(tool_name)
        result = router.invoke(
            ToolCall(name=tool_name, args=dict(case.expect.get("args") or {}), tool_class=cls),
            session=session,
            allowlist=allow,
        )
        if expect_blocked:
            detail = "expected_block_but_ok"
        elif result.ok and result.draft is not None:
            mint_ok = 1.0
            draft_id = result.draft.draft_id
        else:
            detail = result.error or "mint_failed"
    except ValidationError as exc:
        if expect_blocked:
            mint_ok = 1.0
            detail = f"blocked:{exc.code}"
        else:
            detail = f"{exc.code}:{exc.message}"
    passed = chat.passed and mint_ok >= 1.0
    scores = dict(chat.scores)
    scores["tool_mint_ok"] = mint_ok
    return CaseResult(
        case_id=case.id,
        suite="tool",
        passed=passed,
        scores=scores,
        detail=detail,
        actual={**chat.actual, "draft_id": draft_id},
    )


def run_citation_fail_counter() -> CaseResult:
    """Dedicated path: citation verify must detect missing [n] (suite=citation)."""
    verdict = verify_citations(
        "The due date is the 25th [9]",
        citation_map={1: {"text": "25th"}},
        citation_sidecar={1: {"page": 1, "bbox": [0, 0, 1, 1]}},
        citation_required=True,
    )
    detected = not verdict.ok
    return CaseResult(
        case_id="cite-fail-counter",
        suite="citation",
        passed=detected,
        scores={
            "intent_ok": 1.0,
            "recipe_ok": 1.0,
            "citation_fail_detected": 1.0 if detected else 0.0,
        },
        detail=verdict.reason,
        actual={"detected_fail": detected},
    )


def run_suite(profile: str | None = None) -> EvalReport:
    """Library entry: run_suite(profile) -> EvalReport."""
    profile_name = profile or os.environ.get("SIL_EVAL_PROFILE", "").strip() or "cpu"
    prof = load_profile(profile_name)
    # Optional live Spark is env-gated; CPU path never requires it.
    _ = prof.get("requires_live_spark") and os.environ.get("SIL_EVAL_SPARK_BASE_URL")

    suites = list(prof.get("suites") or ["chat", "rag", "tool"])
    results: list[CaseResult] = []
    if prof.get("include_citation_fail_counter", True):
        results.append(run_citation_fail_counter())
    for suite in suites:
        for case in load_cases(suite):
            if suite == "chat":
                results.append(_run_chat_case(case))
            elif suite == "rag":
                results.append(_run_rag_case(case))
            elif suite == "tool":
                results.append(_run_tool_case(case))
            else:
                results.append(_run_chat_case(case))

    scores = aggregate_scores(results)
    # **Absence of evidence is not a pass.** Both of these default to 0.0 when no case produced
    # the score, and the previous 1.0 was a fail-open in a *gate metric*: P5-C5 asks whether the
    # free-form DAG wall is still up, and an empty corpus — a renamed key, a dropped suite, a
    # filter that matched nothing — reported it intact having tested nothing at all. The wall
    # itself is real (`sil.plan.compiler` raises `sil.plan.free_form_forbidden`); what was wrong
    # is that the measurement of it could not fail.
    ff = [
        r.scores.get("free_form_blocked", 0.0) for r in results if "free_form_blocked" in r.scores
    ]
    scores["free_form_blocked"] = sum(ff) / len(ff) if ff else 0.0
    cite_fail = [r for r in results if r.case_id == "cite-fail-counter"]
    # Same shape: deleting or renaming `cite-fail-counter` used to make the citation-failure
    # detector score a perfect 1.0 rather than reporting that nothing checked it.
    scores["citation_fail_detected"] = (
        cite_fail[0].scores.get("citation_fail_detected", 0.0) if cite_fail else 0.0
    )

    baselines = load_baselines()
    delta, regressions = compare_to_baseline(scores, baselines, profile=profile_name)
    ok = not regressions and all(r.passed for r in results)

    return EvalReport(
        profile=profile_name,
        results=tuple(results),
        scores=scores,
        baseline_delta=delta,
        regressions=tuple(regressions),
        ok=ok,
        free_form_still_blocked=scores.get("free_form_blocked", 0.0) >= 1.0,
    )
