"""P4-M10 exit gate orchestrator — hermetic always; live Spark optional."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

# Allow `python scripts/ci_phase4_exit_gate.py` from package root.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sil.analyze import analyze  # noqa: E402
from sil.capabilities import CapabilityRegistry, plan_capabilities  # noqa: E402
from sil.dto.request import AttachmentInput, BudgetHints, IngressEnvelope, ModeFlags  # noqa: E402
from sil.dto.session import SessionContext  # noqa: E402
from sil.dto.tools import ToolCall, ToolSession  # noqa: E402
from sil.errors import ValidationError  # noqa: E402
from sil.exec import Executor  # noqa: E402
from sil.intent import classify  # noqa: E402
from sil.observability.metrics import get_metrics, reset_metrics_for_tests  # noqa: E402
from sil.plan import plan_workflow  # noqa: E402
from sil.retrieval import GBrainRetrievalAdapter  # noqa: E402
from sil.runstore import InMemoryRunStore  # noqa: E402
from sil.tools import MintAdapter, ToolRouter, product_allowlist  # noqa: E402
from tests.helpers.dag_fixtures import fresh_state  # noqa: E402
from tests.helpers.fake_spark import FakeSparkClient  # noqa: E402


def _repo_root() -> Path:
    # scripts/ → intelligence/ → shinrai/ → projects/ → repo
    # parents[] is relative to the *file*, so the repo root is parents[4], not [3].
    # With [3] this resolved to projects/ and the spark-tree check looked for
    # projects/projects/spark, never found it, and silently reported ok=skipped.
    return Path(__file__).resolve().parents[4]


def assert_spark_tree_clean(*, enabled: bool = True) -> dict[str, Any]:
    """Spark-freeze check: the SIL programme must not modify the Spark tree.

    ``enabled=False`` is for hermetic unit tests, which assert orchestration
    behaviour and must not go red because a developer has unrelated uncommitted
    work. CI (the script entrypoint) always runs the real check.
    """
    if not enabled:
        return {"ok": True, "checked": False, "reason": "disabled_for_hermetic_test"}
    spark = _repo_root() / "projects" / "spark"
    if not spark.is_dir():
        return {"ok": True, "skipped": True, "reason": "projects/spark absent"}
    proc = subprocess.run(
        ["git", "diff", "--quiet", "--", "projects/spark"],
        cwd=_repo_root(),
        check=False,
        capture_output=True,
        text=True,
    )
    # Also untracked under spark
    proc2 = subprocess.run(
        ["git", "status", "--porcelain", "--", "projects/spark"],
        cwd=_repo_root(),
        check=False,
        capture_output=True,
        text=True,
    )
    dirty = proc.returncode != 0 or bool(proc2.stdout.strip())
    return {
        "ok": not dirty,
        "diff_exit": proc.returncode,
        "porcelain": proc2.stdout.strip(),
    }


class _FirstTokenClockStore(InMemoryRunStore):
    """RunStore that timestamps the first ``token`` frame, for real TTFT."""

    def __init__(self) -> None:
        super().__init__()
        self._t0: float | None = None
        self.ttft_s: float | None = None

    def mark_start(self, t0: float) -> None:
        self._t0 = t0
        self.ttft_s = None

    def append_event(self, run_id: str, event: dict[str, object]) -> None:
        super().append_event(run_id, event)
        if self.ttft_s is None and self._t0 is not None and event.get("type") == "token":
            self.ttft_s = time.perf_counter() - self._t0


def _session(product: str = "corporate") -> SessionContext:
    return SessionContext("exit-tenant", product, "exit-user", ("chat:write", "tool:mint"))  # type: ignore[arg-type]


def _compile_and_run(
    message: str,
    *,
    ui: str = "chat",
    product: str = "corporate",
    attachments: tuple[AttachmentInput, ...] = (),
    spark: FakeSparkClient | None = None,
    retrieval: GBrainRetrievalAdapter | None = None,
    locale: str = "en",
) -> tuple[Any, float, float]:
    """Return (run_state, ttft_s, e2e_s).

    TTFT is now measured for real — wall clock to the first ``token`` frame —
    because spark.generate streams deltas (design §16). It used to be the
    meaningless proxy ``e2e / node_count``.
    """
    req = analyze(
        IngressEnvelope(
            message=message,
            locale=locale,
            conversation_id="exit-gate",
            attachments=attachments,
            ui_surface=ui,
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        _session(product),
    )
    decision = classify(req)
    plan = plan_capabilities(decision, req, registry=CapabilityRegistry.load())
    dag = plan_workflow(plan, req, decision)
    store = _FirstTokenClockStore()
    state = store.create(fresh_state(f"exit-{dag.run_recipe_id}-{int(time.time() * 1000)}"))
    state.recipe_id = dag.run_recipe_id
    state.intent = decision.intent
    state.product = product
    state.tenant_id = "exit-tenant"
    state.user_id = "exit-user"

    spark_client = spark or FakeSparkClient()
    retr = retrieval or GBrainRetrievalAdapter(
        fixture_hits=[
            {
                "text": "Payment due on the 25th",
                "doc_id": "contract-1",
                "page": 1,
                "bbox": [0, 0, 10, 10],
            }
        ]
    )
    t0 = time.perf_counter()
    store.mark_start(t0)
    out = Executor(store=store, spark=spark_client, retrieval=retr).run(dag, state)
    e2e = time.perf_counter() - t0
    # Recipes with no generate node (e.g. search) emit no token frame; report e2e.
    ttft = store.ttft_s if store.ttft_s is not None else e2e
    return out, ttft, e2e


def case_chat() -> dict[str, Any]:
    spark = FakeSparkClient()
    spark.generate_text = "Hello from SIL exit gate."
    out, ttft, e2e = _compile_and_run("Hello, how are you?", spark=spark)
    return {
        "name": "chat",
        "ok": out.status == "completed" and out.recipe_id == "chat.simple",
        "status": out.status,
        "recipe": out.recipe_id,
        "ttft_s": ttft,
        "e2e_s": e2e,
        "events": [e.get("type") for e in out.events],
    }


def case_rag() -> dict[str, Any]:
    spark = FakeSparkClient()
    spark.generate_text = "Payment is due on the 25th [1]."
    out, ttft, e2e = _compile_and_run(
        "Cite the contract payment terms from our knowledge base",
        spark=spark,
    )
    types = [e.get("type") for e in out.events]
    return {
        "name": "rag",
        "ok": out.status == "completed"
        and out.recipe_id == "rag.hybrid_v1"
        and "citation" in types,
        "status": out.status,
        "recipe": out.recipe_id,
        "ttft_s": ttft,
        "e2e_s": e2e,
        "events": types,
    }


def case_ocr_product() -> dict[str, Any]:
    spark = FakeSparkClient()
    spark.generate_text = "Extracted text summary."
    out, ttft, e2e = _compile_and_run(
        "Extract text from this scan",
        ui="ocr",
        attachments=(AttachmentInput("image/png", 2000),),
        spark=spark,
    )
    stub = any(r == "product_ocr_stub" for r in out.degraded_flags)
    ocr_node = out.node_results.get("product_ocr")
    not_spark = bool(ocr_node and ocr_node.output.get("not_spark_ocr"))
    return {
        "name": "ocr_product",
        "ok": out.status == "completed"
        and out.recipe_id == "ocr.extract_v1"
        and stub
        and not_spark,
        "status": out.status,
        "recipe": out.recipe_id,
        "degraded": list(out.degraded_flags),
        "ttft_s": ttft,
        "e2e_s": e2e,
        "not_spark_ocr": not_spark,
    }


def case_search() -> dict[str, Any]:
    spark = FakeSparkClient()
    spark.generate_text = "Found RFQ emails."
    out, ttft, e2e = _compile_and_run(
        "find RFQ emails from Acme",
        ui="search",
        spark=spark,
    )
    return {
        "name": "search",
        "ok": out.status == "completed" and out.recipe_id == "search.federated_v1",
        "status": out.status,
        "recipe": out.recipe_id,
        "ttft_s": ttft,
        "e2e_s": e2e,
    }


def case_tool_mint() -> dict[str, Any]:
    mint = MintAdapter(endpoint="")
    router = ToolRouter(mint=mint)
    result = router.invoke(
        ToolCall(
            name="shinrai_send_email",
            args={"to": "a@b.c", "subject": "s", "body": "b"},
            tool_class="mint",
        ),
        session=ToolSession(
            tenant_id="exit-tenant",
            product="corporate",
            user_id="exit-user",
            run_id="exit-mint",
        ),
        allowlist=product_allowlist("corporate"),
    )
    land_blocked = False
    try:
        mint.land("x")
    except ValidationError as exc:
        land_blocked = exc.code == "sil.tools.land_forbidden"
    return {
        "name": "tool_mint",
        "ok": bool(result.ok and result.draft and land_blocked),
        "draft_id": result.draft.draft_id if result.draft else "",
        "land_blocked": land_blocked,
    }


def case_edu_corp_wall() -> dict[str, Any]:
    router = ToolRouter(mint=MintAdapter(endpoint=""))
    blocked = False
    try:
        router.invoke(
            ToolCall(
                name="shinrai_send_email",
                args={"to": "x@y.z", "body": "hi"},
                tool_class="mint",
            ),
            session=ToolSession(
                tenant_id="exit-tenant",
                product="education",
                user_id="exit-user",
                run_id="exit-wall",
            ),
            allowlist=product_allowlist("education"),
        )
    except ValidationError as exc:
        blocked = exc.code == "sil.tools.product_wall"
    return {"name": "edu_corp_wall", "ok": blocked}


def case_degrade_embed() -> dict[str, Any]:
    from tests.helpers.dag_fixtures import make_dag, make_node

    store = InMemoryRunStore()
    spark = FakeSparkClient()
    # Exhaust retries then soft-degrade
    spark.fail_embed_times = 99
    dag = make_dag(
        make_node(
            "emb",
            "spark.embed",
            inputs={"text": "q", "model_alias": "embed"},
            degrade_alternate="gbrain.lexical_only",
        ),
        make_node(
            "gen",
            "spark.generate",
            deps=("emb",),
            inputs={"prompt": "hi", "model_alias": "genius"},
        ),
    )
    spark.generate_text = "degraded ok"
    state = store.create(fresh_state("exit-degrade-embed"))
    out = Executor(store=store, spark=spark).run(dag, state)
    return {
        "name": "degrade_embed",
        "ok": out.status == "completed" and "dense_unused" in out.degraded_flags,
        "degraded": list(out.degraded_flags),
        "status": out.status,
    }


def case_degrade_rerank() -> dict[str, Any]:
    from tests.helpers.dag_fixtures import make_dag, make_node

    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_rerank_times = 99
    dag = make_dag(
        make_node(
            "rr",
            "spark.rerank",
            inputs={"query": "q", "passages": ["a", "b"], "model_alias": "rerank"},
            degrade_alternate="skip_rerank",
        ),
        make_node(
            "gen",
            "spark.generate",
            deps=("rr",),
            inputs={"prompt": "hi", "model_alias": "genius"},
        ),
    )
    spark.generate_text = "rerank degraded"
    state = store.create(fresh_state("exit-degrade-rerank"))
    out = Executor(store=store, spark=spark).run(dag, state)
    return {
        "name": "degrade_rerank",
        "ok": out.status == "completed" and "rerank_unused" in out.degraded_flags,
        "degraded": list(out.degraded_flags),
        "status": out.status,
    }


def case_free_form_still_blocked() -> dict[str, Any]:
    req = analyze(
        IngressEnvelope(
            message="hi",
            locale="en",
            conversation_id="c",
            attachments=(),
            ui_surface="chat",
            mode_flags=ModeFlags(),
            budget_hints=BudgetHints(),
        ),
        _session(),
    )
    decision = classify(req)
    plan = plan_capabilities(decision, req, registry=CapabilityRegistry.load())
    blocked = False
    try:
        plan_workflow(plan, req, decision, free_form_dag={"nodes": []})
    except ValidationError as exc:
        blocked = exc.code == "sil.plan.free_form_forbidden"
    return {"name": "free_form_blocked", "ok": blocked}


CASES = {
    "chat": case_chat,
    "rag": case_rag,
    "ocr": case_ocr_product,
    "search": case_search,
    "tool_mint": case_tool_mint,
    "edu_corp_wall": case_edu_corp_wall,
    "degrade_embed": case_degrade_embed,
    "degrade_rerank": case_degrade_rerank,
    "free_form_blocked": case_free_form_still_blocked,
}


def run_exit_gate(*, live: bool = False, check_tree: bool = True) -> dict[str, Any]:
    reset_metrics_for_tests()
    spark_clean = assert_spark_tree_clean(enabled=check_tree)
    selected = os.environ.get("SIL_EXIT_GATE_RECIPES", "").strip()
    names = (
        [n.strip() for n in selected.split(",") if n.strip()]
        if selected
        else list(CASES.keys())
    )
    results = []
    for name in names:
        fn = CASES.get(name)
        if fn is None:
            results.append({"name": name, "ok": False, "error": "unknown_case"})
            continue
        results.append(fn())

    live_note = None
    if live or os.environ.get("SIL_SPARK_BASE_URL"):
        live_note = {
            "attempted": True,
            "message": (
                "Live Spark profile is optional; hermetic cases above are the CI gate. "
                "Set SIL_SPARK_BASE_URL and re-run on H200 for hardware evidence."
            ),
            "spark_base_url_set": bool(os.environ.get("SIL_SPARK_BASE_URL")),
        }

    ok = spark_clean["ok"] and all(r.get("ok") for r in results)
    report = {
        "ok": ok,
        "mode": "hermetic",
        "spark_tree_clean": spark_clean,
        "cases": results,
        "metrics": get_metrics().snapshot(),
        "live": live_note,
        "transport": {
            "primary": "SSE",
            "grpc_dual_support": False,
            "oad_p4_7": (
                "SSE frozen as P4 transport for FE parity; gRPC dual-support "
                "not ratified for this exit — deferred to GPU OS / Phase 5."
            ),
        },
    }
    return report


def _force_utf8_stdout() -> None:
    """Report text carries JA/EN + symbols; a cp1252 console would crash the gate."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()
    parser = argparse.ArgumentParser(description="P4-M10 SIL exit gate")
    parser.add_argument("--live", action="store_true", help="Note live Spark env (optional)")
    parser.add_argument("--json", action="store_true", help="JSON report on stdout")
    args = parser.parse_args(argv)
    report = run_exit_gate(live=args.live)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"ci_phase4_exit_gate [{report['mode']}] {status}")
        print(f"  spark_tree_clean={report['spark_tree_clean']['ok']}")
        for case in report["cases"]:
            mark = "OK" if case.get("ok") else "FAIL"
            detail = {k: v for k, v in case.items() if k != "name"}
            print(f"  [{mark}] {case.get('name')} {detail}")
        primary = report["transport"]["primary"]
        grpc = report["transport"]["grpc_dual_support"]
        print(f"  transport={primary} grpc={grpc}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
